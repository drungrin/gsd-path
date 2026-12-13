"""Owner-ruled member port adoption.

When a member's default branch was restructured so that no exact replay of the
bound branch exists, the owner may rule one port merge commit with parents
[bound tip, default-branch commit], built outside the pipeline. The helper
proves its shape, binds a passing review to its tree, moves only the local bound
branch, and records a receipt; recorded landings keep proving on the first
parent, and close-members later advances the open member PR by fast-forward.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

from scripts import build_state, integration, isolation, members, pipeline_undo, review_findings
from tests import test_member_rebase_adoption as adoption
from tests.test_member_rebase_adoption import BOUND, ISOLATION, TASKS, MemberRebaseFixture, git, task_text

RULING = "Adopt the reviewed port of the web milestone onto the restructured main."


class PortFixture:
    """Mixin: build a port merge in a private clone, outside the member checkout."""

    def build_port(self, onto=None, parent=None, conflict_marker: bool = False, message: str = None) -> str:
        clone = self.root / f"port-{len(list(self.root.glob('port-*')))}"
        git(self.root, "clone", "-q", "--no-local", str(self.member), str(clone))
        git(clone, "fetch", "-q", str(self.remote), "+refs/heads/*:refs/remotes/team/*")
        git(clone, "checkout", "-q", "-b", "port", parent or self.old_tip)
        onto = onto or self.onto
        git(clone, "fetch", "-q", str(self.remote), onto)
        git(clone, "-c", "user.name=t", "-c", "user.email=t@example.test", "merge", "-q", "--no-ff",
            "--no-commit", onto)
        (clone / "app.py").write_text("v2 ported\n" + ("<<<<<<< ours\n" if conflict_marker else ""),
                                      encoding="utf-8")
        git(clone, "add", "-A")
        git(clone, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "-m",
            message or f"merge: port milestone onto main {onto[:12]}")
        self.clone = clone
        port = git(clone, "rev-parse", "HEAD")
        self.clones = {**getattr(self, "clones", {}), port: clone}
        return port

    def review(self, port: str, tree: str = None, verdict: str = "Verdict: pass") -> Path:
        tree = tree or git(self.clones.get(port, self.clone), "rev-parse", f"{port}^{{tree}}")
        path = self.coordinator / ".project" / isolation.member_port_review_path("web", port)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# Port review\n\nResolution-Tree: {tree}\n{verdict}\n", encoding="utf-8")
        return path

    def adopt_port(self, port: str, ruling: str = RULING, **options) -> dict:
        options.setdefault("source", str(self.clones.get(port, self.clone)))
        return isolation.adopt_member_port(self.coordinator, "web", port, ruling, **options)

    def port_receipt(self, root: Path = None) -> dict:
        root = root or self.coordinator / ".project"
        return json.loads((root / isolation.MEMBER_PORT_RECEIPT).read_text(encoding="utf-8"))


class MemberPortAdoptionTests(PortFixture, MemberRebaseFixture):
    def test_dry_run_is_read_only_and_names_the_review_it_needs(self) -> None:
        port = self.build_port()
        before = self.snapshot()
        preview = self.adopt_port(port, dry_run=True)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual((preview["verdict"], preview["onto"], preview["old_tip"]),
                         ("needs-review", self.onto, self.old_tip))
        self.assertEqual(preview["milestone_diff"], f"{self.onto}..{port}")
        self.assertEqual(preview["replaced_diff"], f"{self.locked_base}..{self.old_tip}")
        self.assertEqual(git(self.member, "cat-file", "-t", port, check=False), "")
        self.review(port)
        self.assertEqual(self.adopt_port(port, dry_run=True)["verdict"], "ready")

    def test_apply_moves_only_the_local_bound_branch_and_records_the_port(self) -> None:
        port = self.build_port()
        self.review(port)
        result = self.adopt_port(port)
        self.assertEqual(result["verdict"], "adopted")
        self.assertEqual(self.bound_tip(), port)
        self.assertEqual(git(self.bound, "rev-parse", "HEAD"), port)
        self.assertEqual(git(self.bound, "status", "--porcelain"), "")
        # Nothing is published, and the lock base is unchanged.
        self.assertEqual(self.remote_ref(f"refs/heads/{BOUND}"), "")
        self.assertEqual(self.lock()["members"][0]["base"], self.locked_base)
        adoption = self.port_receipt()["adoptions"][0]
        self.assertEqual((adoption["old_tip"], adoption["onto"], adoption["port"], adoption["ruling"]),
                         (self.old_tip, self.onto, port, RULING))
        head = git(self.coordinator, "rev-parse", "HEAD")
        self.assertEqual(result["coordinator_commit"], head)
        self.assertEqual(sorted(git(self.coordinator, "diff-tree", "--no-commit-id", "--name-only", "-r", head).split()),
                         sorted([isolation.MEMBER_PORT_PATH,
                                 ".project/" + isolation.member_port_review_path("web", port)]))
        message = git(self.coordinator, "log", "-1", "--format=%B")
        self.assertTrue(message.startswith(f"chore: adopt port merge for member web onto {self.onto[:12]}\n"))
        # Every recorded landing still proves on the first parent, without a replay mapping.
        for verdict, task_id in zip(self.verify(), TASKS):
            self.assertEqual(verdict["verdict"], "recovered", verdict)
            self.assertEqual(verdict["landing"], self.landings[task_id]["landing"])
            self.assertNotIn("provenance", verdict)
        proof = build_state.verify_landed_tasks(str(self.coordinator), ".project", head)
        self.assertEqual(proof["member_port"]["adoptions"][0]["port"], port)
        self.assertEqual(isolation.validate_member_port(self.coordinator)["status"], "verified")
        self.assertEqual(self.adopt_port(port)["status"], "already-recorded")

    def test_a_port_already_in_the_member_needs_no_source(self) -> None:
        port = self.build_port()
        git(self.member, "fetch", "-q", str(self.clone), port)
        self.review(port)
        self.assertEqual(self.adopt_port(port, source=None)["verdict"], "adopted")

    def test_resume_after_the_local_advance_records_the_same_port(self) -> None:
        port = self.build_port()
        self.review(port)
        git(self.member, "fetch", "-q", str(self.clone), port)
        git(self.bound, "merge", "-q", "--ff-only", port)
        result = self.adopt_port(port)
        self.assertEqual((result["verdict"], result["old_tip"]), ("adopted", self.old_tip))
        self.assertEqual(self.port_receipt()["adoptions"][0]["old_tip"], self.old_tip)

    def test_resume_after_the_ref_moved_under_a_stale_checkout(self) -> None:
        port = self.build_port()
        self.review(port)
        git(self.member, "fetch", "-q", str(self.clone), port)
        git(self.member, "update-ref", f"refs/heads/{BOUND}", port, self.old_tip)
        self.assertNotEqual(git(self.bound, "status", "--porcelain"), "")
        self.assertEqual(self.adopt_port(port)["verdict"], "adopted")
        self.assertEqual(git(self.bound, "rev-parse", "HEAD"), port)
        self.assertEqual(git(self.bound, "status", "--porcelain"), "")

    def test_resume_after_a_written_but_uncommitted_receipt(self) -> None:
        port = self.build_port()
        self.review(port)
        real = isolation.run_git

        def failing_commit(repo, *arguments, **options):
            if arguments[:1] == ("commit",) and Path(repo) == self.coordinator:
                return subprocess.CompletedProcess(arguments, 1, "", "simulated crash")
            return real(repo, *arguments, **options)

        with mock.patch.object(isolation, "run_git", side_effect=failing_commit):
            with self.assertRaises(isolation.MemberRebaseError):
                self.adopt_port(port)
        self.assertEqual(self.bound_tip(), port)
        self.assertTrue((self.coordinator / isolation.MEMBER_PORT_PATH).exists())
        result = self.adopt_port(port)
        self.assertEqual((result["verdict"], result["old_tip"]), ("adopted", self.old_tip))
        self.assertEqual(isolation.validate_member_port(self.coordinator)["status"], "verified")

    def test_contradictory_verdicts_and_relative_source(self) -> None:
        port = self.build_port()
        path = self.review(port)
        path.write_text(path.read_text(encoding="utf-8") + "Verdict: fail\n", encoding="utf-8")
        with self.assertRaises(isolation.MemberRebaseError) as raised:
            self.adopt_port(port)
        self.assertEqual(raised.exception.code, "review-required")
        self.review(port)
        cwd = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, cwd)
        self.assertEqual(self.adopt_port(port, source=self.clone.name)["verdict"], "adopted")

    def test_a_second_port_continues_the_first(self) -> None:
        first = self.build_port()
        self.review(first)
        self.adopt_port(first)
        later = self.advance_main("later.txt", "later\n")
        second = self.build_port(onto=later, parent=first)
        preview = self.adopt_port(second, dry_run=True)
        self.assertEqual(preview["replaced_diff"], f"{self.onto}..{first}")
        self.review(second)
        self.assertEqual(self.adopt_port(second)["verdict"], "adopted")
        self.assertEqual([item["port"] for item in self.port_receipt()["adoptions"]], [first, second])
        self.assertEqual(isolation.validate_member_port(self.coordinator)["status"], "verified")

    def test_an_interrupted_port_cannot_be_absorbed_by_a_second_one(self) -> None:
        first = self.build_port()
        git(self.member, "fetch", "-q", str(self.clone), first)
        git(self.bound, "merge", "-q", "--ff-only", first)  # moved, never recorded
        later = self.advance_main("later.txt", "later\n")
        second = self.build_port(onto=later, parent=first)
        self.review(second)
        with self.assertRaises(isolation.MemberRebaseError) as raised:
            self.adopt_port(second)
        self.assertEqual(raised.exception.code, "history-unrecorded-merge")

    def test_an_edited_earlier_review_blocks_the_next_port(self) -> None:
        first = self.build_port()
        review = self.review(first)
        self.adopt_port(first)
        review.write_text(review.read_text(encoding="utf-8") + "edited\n", encoding="utf-8")
        later = self.advance_main("later.txt", "later\n")
        second = self.build_port(onto=later, parent=first)
        self.review(second)
        with self.assertRaises(isolation.MemberRebaseError) as raised:
            self.adopt_port(second)
        self.assertEqual(raised.exception.code, "review-mismatch")
        self.assertEqual(self.bound_tip(), first)

    def test_markers_in_a_quoted_path_are_found(self) -> None:
        clone = self.root / "port-accent"
        git(self.root, "clone", "-q", "--no-local", str(self.member), str(clone))
        git(clone, "fetch", "-q", str(self.remote), self.onto)
        git(clone, "checkout", "-q", "-b", "port", self.old_tip)
        git(clone, "-c", "user.name=t", "-c", "user.email=t@example.test", "merge", "-q", "--no-ff",
            "--no-commit", self.onto)
        (clone / 'Fluxo "legado".md').write_text("<<<<<<< ours\nx\n", encoding="utf-8")
        git(clone, "add", "-A")
        git(clone, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "-m", "merge: port")
        port = git(clone, "rev-parse", "HEAD")
        self.clone, self.clones = clone, {**getattr(self, "clones", {}), port: clone}
        self.review(port)
        with self.assertRaises(isolation.MemberRebaseError) as raised:
            self.adopt_port(port)
        self.assertEqual(raised.exception.code, "port-unresolved")

    def test_wrong_shapes_are_refused_without_mutation(self) -> None:
        single = self.build_port()
        git(self.clone, "checkout", "-q", "-b", "flat", self.old_tip)
        (self.clone / "app.py").write_text("flat\n", encoding="utf-8")
        git(self.clone, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-qam", "flat")
        flat = git(self.clone, "rev-parse", "HEAD")
        self.clones[flat] = self.clone
        side = self.advance_main("side.txt", "side\n")
        git(self.remote, "update-ref", "refs/heads/main", self.onto)  # side commit is off origin/main
        off_default = self.build_port(onto=side)
        before = self.snapshot()
        cases = [
            (flat, "port-parents"),
            (self.build_port(parent=self.landings["T001"]["landing"]), "port-parents"),
            (off_default, "onto-not-default"),
            (self.build_port(conflict_marker=True), "port-unresolved"),
            (self.build_port(message="merge: port\n\nCo-Authored-By: Claude <noreply@anthropic.com>"), "metadata"),
        ]
        for port, code in cases:
            with self.subTest(code=code):
                self.review(port)
                with self.assertRaises(isolation.MemberRebaseError) as raised:
                    self.adopt_port(port)
                self.assertEqual(raised.exception.code, code)
        self.assertEqual(self.bound_tip(), self.old_tip)
        self.assertEqual(self.snapshot()["head"], before["head"])
        self.assertFalse((self.coordinator / isolation.MEMBER_PORT_PATH).exists())
        del single

    def test_review_ruling_and_state_gates(self) -> None:
        port = self.build_port()
        with self.assertRaises(isolation.MemberRebaseError) as raised:
            self.adopt_port(port)
        self.assertEqual(raised.exception.code, "review-required")
        self.review(port, tree="0" * 40)
        with self.assertRaises(isolation.MemberRebaseError) as raised:
            self.adopt_port(port)
        self.assertEqual(raised.exception.code, "review-required")
        self.review(port, verdict="Verdict: fail")
        with self.assertRaises(isolation.MemberRebaseError):
            self.adopt_port(port)
        self.review(port)
        with self.assertRaises(isolation.MemberRebaseError) as raised:
            self.adopt_port(port, ruling="  ")
        self.assertEqual(raised.exception.code, "ruling-required")
        self.set_state("define", "active")
        with self.assertRaises(isolation.MemberRebaseError) as raised:
            self.adopt_port(port)
        self.assertEqual(raised.exception.code, "illegal-state")
        self.set_state("build", "blocked")  # also commits the review early
        with self.assertRaises(isolation.MemberRebaseError) as raised:
            self.adopt_port(port)
        self.assertEqual(raised.exception.code, "review-committed")
        self.assertEqual(self.bound_tip(), self.old_tip)

    def test_tampered_receipt_review_or_reset_bound_is_rejected(self) -> None:
        port = self.build_port()
        review = self.review(port)
        self.adopt_port(port)
        head = git(self.coordinator, "rev-parse", "HEAD")
        receipt = self.coordinator / isolation.MEMBER_PORT_PATH
        original = receipt.read_text(encoding="utf-8")
        receipt.write_text(original.replace(RULING, "Another ruling."), encoding="utf-8")
        isolation._ADOPTION_MEMO.clear()
        with self.assertRaisesRegex(isolation.IsolationError, "committed owner adoption record"):
            isolation.validate_member_port(self.coordinator)
        with self.assertRaises(build_state.BuildStateError):
            build_state.verify_landed_tasks(str(self.coordinator), ".project", head)
        receipt.write_text(original, encoding="utf-8")
        text = review.read_text(encoding="utf-8")
        review.write_text(text + "edited\n", encoding="utf-8")
        isolation._ADOPTION_MEMO.clear()
        with self.assertRaisesRegex(isolation.IsolationError, "digest"):
            isolation.validate_member_port(self.coordinator)
        review.write_text(text, encoding="utf-8")
        git(self.bound, "reset", "-q", "--hard", self.old_tip)
        isolation._ADOPTION_MEMO.clear()
        with self.assertRaisesRegex(isolation.IsolationError, "first parent"):
            isolation.validate_member_port(self.coordinator)

    def test_undo_refuses_the_adoption_commit(self) -> None:
        port = self.build_port()
        self.review(port)
        self.adopt_port(port)
        target = pipeline_undo.classify_undo(self.coordinator)
        self.assertIsNone(target["kind"])
        self.assertIn("member port adoption", " ".join(target["blocked"]))

    def test_rebase_adoption_after_a_port_is_refused(self) -> None:
        port = self.build_port()
        self.review(port)
        self.adopt_port(port)
        newer = self.advance_main("later.txt", "later\n")
        with self.assertRaises(isolation.MemberRebaseError) as raised:
            isolation.adopt_member_rebase(self.coordinator, "web", newer, "Rebase again.")
        self.assertEqual(raised.exception.code, "history-not-linear")

    def test_review_snapshot_follows_the_port_and_later_landings(self) -> None:
        port = self.build_port()
        self.review(port)
        self.adopt_port(port)
        git_reader, commit = review_findings._git_reader()
        base = git(self.coordinator, "rev-parse", "HEAD")
        roots, missing = review_findings.review_snapshots(self.coordinator, ".project", base, None, git_reader, commit)
        self.assertEqual(missing, [])
        self.assertEqual(dict((name, sha) for name, _, sha in roots if name), {"web": port})

    def test_landing_range_admits_only_the_recorded_port(self) -> None:
        port = self.build_port()
        git(self.member, "fetch", "-q", str(self.clone), port)
        ports = {port: [self.old_tip, self.onto]}
        self.assertEqual(isolation.member_landing_range(self.member, self.old_tip, port, ports), ([], [port]))
        self.assertEqual(isolation.member_landing_range(self.member, self.locked_base, port, ports)[1], [port])
        with self.assertRaisesRegex(isolation.IsolationError, "adopted port merge"):
            isolation.member_landing_range(self.member, self.old_tip, port, {})
        with self.assertRaisesRegex(isolation.IsolationError, "adopted port merge"):
            isolation.member_landing_range(self.member, self.old_tip, port, {port: [self.old_tip, self.locked_base]})

    def test_cli_preview_apply_and_typed_refusal(self) -> None:
        port = self.build_port()
        command = [sys.executable, str(ISOLATION), "adopt-member-port", "--repo", str(self.coordinator),
                   "--member", "web", "--port", port, "--ruling", RULING, "--source", str(self.clone)]
        refused = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(json.loads(refused.stderr)["code"], "review-required")
        preview = subprocess.run(command + ["--dry-run"], capture_output=True, text=True)
        self.assertEqual(json.loads(preview.stdout)["verdict"], "needs-review", preview.stderr)
        self.review(port)
        applied = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(json.loads(applied.stdout)["port"], port)


class SquashLandedPortReceiptTests(adoption.SquashLandedReceiptCases, PortFixture, MemberRebaseFixture):
    """The archived port receipt proves through the squash source tag, like the rebase receipt."""

    receipt_file = isolation.MEMBER_PORT_RECEIPT

    def record(self) -> None:
        port = self.build_port()
        self.review(port)
        self.adopt_port(port)

    def validate(self, project_dir: str = ".project") -> dict:
        return isolation.validate_member_port(self.coordinator, project_dir)


class PendingMemberPortCloseTests(PortFixture, adoption.PendingOpenMemberCloseTests):
    """After an undone archive, the open PR advances over the port by fast-forward."""

    def port_and_archive(self, repair: bool = False) -> tuple:
        if "phase: plan\nstatus: active" not in (self.coordinator / ".project/STATE.md").read_text(encoding="utf-8"):
            self.set_state("plan", "active")
        port = self.build_port()
        self.review(port)
        self.adopt_port(port)
        head = port
        if repair:
            extra = {"T003": (".project/tasks/T003-repair.md", "Repair member", "repair.py", "repaired\n")}
            with mock.patch.dict(TASKS, extra):
                (self.coordinator / extra["T003"][0]).write_text(task_text("T003"), encoding="utf-8")
                self.set_state("build", "active")
                head = self.land("T003")["landing"]
        self.set_state("ship", "active")
        archive = ".project/archive/001-demo"
        root = self.coordinator / archive
        root.mkdir(parents=True)
        for name in ("build", "tasks", "review", "plan"):
            (self.coordinator / ".project" / name).rename(root / name)
        (root / "review/FINAL.md").write_text(
            f"Reviewed HEAD: {git(self.coordinator, 'rev-parse', 'HEAD')}\n"
            f"Member reviewed HEAD: web {head}\n", encoding="utf-8")
        return archive, port, head

    def advance(self, repair: bool) -> None:
        from tests._editorial_fixtures import publication_fixture
        archive, port, head = self.port_and_archive(repair)
        with self.assertRaises(integration.ArchiveError):
            self.close(archive)  # no fresh editorial publication for the new head yet
        self.assertEqual(self.remote_ref("refs/heads/" + BOUND), self.old_tip)
        publication_fixture(self.coordinator, archive, "web", head, self.azure_url)
        with mock.patch.object(integration, "_push_member_ref", wraps=integration._push_member_ref) as publish:
            waiting = self.close(archive)
            self.assertEqual((waiting["status"], waiting["pull_request"]), ("awaiting-merge", self.pr_url))
            self.assertEqual(publish.call_count, 1)
            self.assertEqual(publish.call_args.args[-1], self.old_tip)
        self.assertEqual(self.remote_ref("refs/heads/" + BOUND), head)
        self.assertEqual(git(self.remote, "rev-parse", f"{head}^1" if not repair else f"{head}^^1"), self.old_tip)
        closed = members.read_member_close(isolation.common_git_dir(self.coordinator), "001-demo")[0]
        self.assertEqual((closed["reviewed_head"], closed["previous_reviewed_head"], closed["pull_request"]),
                         (head, self.old_tip, self.pr_url))
        self.assertFalse(any(call[:3] == ("repos", "pr", "create") for call in self.calls))
        self.assertEqual(self.port_receipt(self.coordinator / archive)["adoptions"][0]["port"], port)

    def test_close_fast_forwards_the_same_pr_over_the_port(self) -> None:
        self.advance(repair=False)

    def test_close_fast_forwards_over_the_port_and_a_later_repair(self) -> None:
        self.advance(repair=True)

    def test_an_unrecorded_merge_cannot_ride_the_advance(self) -> None:
        from tests._editorial_fixtures import publication_fixture
        archive, port, head = self.port_and_archive()
        receipt = self.coordinator / archive / isolation.MEMBER_PORT_RECEIPT
        receipt.unlink()
        publication_fixture(self.coordinator, archive, "web", head, self.azure_url)
        with self.assertRaises(integration.ArchiveError):
            self.close(archive)
        self.assertEqual(self.remote_ref("refs/heads/" + BOUND), self.old_tip)

    def test_a_missing_pr_after_the_push_is_not_replaced(self) -> None:
        from tests._editorial_fixtures import publication_fixture
        archive, port, head = self.port_and_archive()
        publication_fixture(self.coordinator, archive, "web", head, self.azure_url)
        self.close(archive)
        self.assertEqual(self.remote_ref("refs/heads/" + BOUND), port)
        self.pr["targetRefName"] = "refs/heads/other"  # the forge no longer lists it for this pair
        with self.assertRaisesRegex(integration.ArchiveError, "missing or changed"):
            self.close(archive)
        self.assertFalse(any(call[:3] == ("repos", "pr", "create") for call in self.calls))

    def test_a_port_after_a_rebase_adoption_advances_the_same_pr(self) -> None:
        from tests._editorial_fixtures import publication_fixture
        rebased = self.enter_plan_and_adopt()["new_tip"]
        self.old_tip = rebased
        self.onto = self.advance_main("second.txt", "second\n")
        archive, port, head = self.port_and_archive()
        publication_fixture(self.coordinator, archive, "web", head, self.azure_url)
        waiting = self.close(archive)
        self.assertEqual((waiting["status"], waiting["pull_request"]), ("awaiting-merge", self.pr_url))
        self.assertEqual(self.remote_ref("refs/heads/" + BOUND), port)

    def test_a_reviewed_head_without_the_port_is_refused(self) -> None:
        archive, port, head = self.port_and_archive()
        final = self.coordinator / archive / "review/FINAL.md"
        final.write_text(final.read_text(encoding="utf-8").replace(port, self.old_tip), encoding="utf-8")
        with self.assertRaisesRegex(integration.ArchiveError, "adopted port"):
            self.close(archive)
        self.assertEqual(self.close_path.read_bytes(), self.close_before)


# Reuse the pending-close fixture without running its own tests a second time.
for _name in dir(adoption.PendingOpenMemberCloseTests):
    if _name.startswith("test_") and _name not in PendingMemberPortCloseTests.__dict__:
        setattr(PendingMemberPortCloseTests, _name, None)
