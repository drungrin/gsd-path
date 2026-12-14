import json
import subprocess
import sys
import unittest
from pathlib import Path

import tests.test_member_landing as landing
from tests.test_dispatch_driver import tree_state

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
git = landing.git


def call(script: str, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *arguments], text=True,
                          capture_output=True)


def run(script: str, *arguments: str) -> dict:
    result = call(script, *arguments)
    if result.returncode != 0:
        raise AssertionError(f"{script} {arguments}: {result.stdout}{result.stderr}")
    return json.loads(result.stdout)


class NativeMemberDispatchTests(unittest.TestCase):
    """Hosts that dispatch coders with native child tools build member tasks through the CLIs."""

    def setUp(self) -> None:
        landing.MemberLandingTests.setUp(self)
        # MemberLandingTests isolates and activates T001 through the API; start from a clean slate.
        from scripts import isolation
        isolation.deactivate_member_task(self.coordinator, "web", "T001")
        isolation.retire_member_task(self.coordinator, "web", "T001")
        task = self.coordinator / landing.TASK_FILE
        task.write_text(task.read_text(encoding="utf-8").replace(
            "## Log", "## Verify\n\n```bash\ngrep -q v2 app.py\n```\n\n## Log").replace(
            "repo: web", 'repo: "web"'), encoding="utf-8")
        git(self.coordinator, "add", "-A")
        git(self.coordinator, "commit", "-q", "-m", "plan: T001 Verify")
        self.base = git(self.coordinator, "rev-parse", "HEAD")

    tearDown = landing.MemberLandingTests.tearDown

    def test_native_prepare_activate_and_finish_land_a_member_task(self) -> None:
        prepared = run("workflow_run.py", "prepare-task", "--repo", str(self.coordinator),
                       "--expected-head", self.base, "--task-id", "T001", "--round-size", "1")
        isolate = prepared["steps"][0]["result"]
        self.assertEqual((isolate["mode"], isolate["member"]), ("member", "web"))
        self.assertEqual(len(prepared["steps"]), 1)
        active = run("isolation.py", "activate-member-task", "--repo", str(self.coordinator), "--member", "web",
                     "--task-id", "T001", "--agent", "build_t001", "--task-file", landing.TASK_FILE,
                     "--base", self.base)
        sidecar = Path(active["worktree"])
        (sidecar / "app.py").write_text("v2\n", encoding="utf-8")
        with Path(active["copy"]).open("a", encoding="utf-8") as copy:
            copy.write("- coder: changed app.py\n")
        finished = run("dispatch_driver.py", "finish", "--repo", str(self.coordinator), "--task-id", "T001")
        self.assertEqual(finished["landed"][0]["mode"], "member")
        bound = git(self.member, "rev-parse", "feature/acme-milestone-001")
        self.assertEqual(git(self.member, "show", f"{bound}:app.py"), "v2")
        self.assertIn("Member: web", git(self.coordinator, "log", "-1", "--format=%B"))

    def test_finish_reports_a_landed_member_task_when_sidecar_removal_fails(self) -> None:
        import contextlib
        import io
        from unittest import mock
        from scripts import dispatch_driver
        active = self.attempt("v2\n")
        sidecar = Path(active["worktree"])
        removal = dispatch_driver.isolation.IsolationError(
            "fatal: working trees containing submodules cannot be moved or removed")
        output = io.StringIO()

        with mock.patch.object(dispatch_driver.isolation, "_remove_worktree", side_effect=removal), \
                contextlib.redirect_stdout(output):
            code = dispatch_driver.main(["finish", "--repo", str(self.coordinator), "--task-id", "T001"])

        receipt = json.loads(output.getvalue())
        self.assertEqual((code, receipt["status"]), (0, "landed"), receipt)
        self.assertEqual(receipt["landed"][0]["mode"], "member")
        self.assertIn("cannot be moved or removed", receipt["landed"][0]["cleanup_warning"])
        self.assertEqual(git(self.member, "show", "feature/acme-milestone-001:app.py"), "v2")
        self.assertIn("status: done", git(self.coordinator, "show", f"HEAD:{landing.TASK_FILE}"))
        self.assertTrue(sidecar.is_dir())

        # The next finish retires the sidecar that the failed removal left.
        again = run("dispatch_driver.py", "finish", "--repo", str(self.coordinator), "--task-id", "T001")
        self.assertEqual(again["status"], "landed", again)
        self.assertFalse(sidecar.exists())
        self.assertEqual(git(self.member, "branch", "--list", "chore/task-acme-t001"), "")

    def test_next_finish_names_only_the_leftover_sidecar_of_a_landed_member_task(self) -> None:
        import contextlib
        import io
        import shutil
        from unittest import mock
        from scripts import dispatch_driver
        sidecar = Path(self.attempt("v2\n")["worktree"])

        def partial_removal(checkout: Path, destination: Path, force: bool) -> None:
            (destination / "app.py").unlink()
            raise dispatch_driver.isolation.IsolationError(
                f"could not delete {destination}: [WinError 145] The directory is not empty")

        output = io.StringIO()
        with mock.patch.object(dispatch_driver.isolation, "_remove_worktree", side_effect=partial_removal), \
                contextlib.redirect_stdout(output):
            code = dispatch_driver.main(["finish", "--repo", str(self.coordinator), "--task-id", "T001"])
        receipt = json.loads(output.getvalue())
        self.assertEqual((code, receipt["status"]), (0, "landed"), receipt)
        self.assertIn("its isolate was not removed", receipt["landed"][0]["cleanup_warning"])

        finish = ("dispatch_driver.py", "finish", "--repo", str(self.coordinator), "--task-id", "T001")
        leftover = f"task T001 is landed; remove its leftover isolate: {sidecar}"

        # The live task copy is a gitignored file that Git does not have: Git's refusal stays, and
        # nothing says to remove the sidecar.
        copy = sidecar / ".gsd-path-coordinator"
        self.assertEqual(git(sidecar, "status", "--porcelain", "--untracked-files=all"), "D app.py")
        refused = call(*finish).stdout
        self.assertIn("contains modified or untracked files", json.loads(refused)["reason"])
        self.assertNotIn("remove", refused)
        self.assertTrue((copy / landing.TASK_FILE).is_file())

        # Without it, only a landed file is missing: the stop names the path.
        copy.rename(sidecar.parent / "copy-aside")
        self.assertEqual(json.loads(call(*finish).stdout)["reason"], leftover)
        (sidecar.parent / "copy-aside").rename(copy)

        # Content that Git does not have is not a leftover: Git's refusal stays.
        (sidecar / "unknown.txt").write_bytes(b"not landed\n")
        self.assertIn("contains modified or untracked files", json.loads(call(*finish).stdout)["reason"])
        (sidecar / "unknown.txt").unlink()

        # The removal also deleted the Git link, and Git no longer lists the sidecar. The live task copy
        # is not in the landing commit, so the path is not named for removal and nothing deletes it.
        (sidecar / ".git").unlink()
        git(self.member, "worktree", "prune")
        again = run(*finish)
        self.assertEqual(again["status"], "landed", again)
        self.assertNotIn("remove", json.dumps(again))
        self.assertTrue((sidecar / ".gsd-path-coordinator" / landing.TASK_FILE).is_file())
        self.assertEqual(git(self.member, "branch", "--list", "chore/task-acme-t001"), "")

        # With only landed files left, the stop names the path.
        shutil.rmtree(sidecar / ".gsd-path-coordinator")
        # The same write as attempt(), so the bytes are the landed blob on Windows too.
        (sidecar / "app.py").write_text("v2\n", encoding="utf-8")
        self.assertEqual(json.loads(call(*finish).stdout)["reason"], leftover)

        shutil.rmtree(sidecar)
        self.assertEqual(run(*finish)["status"], "landed")

    def activate(self) -> dict:
        head = git(self.coordinator, "rev-parse", "HEAD")
        run("workflow_run.py", "prepare-task", "--repo", str(self.coordinator),
            "--expected-head", head, "--task-id", "T001", "--round-size", "1")
        return run("isolation.py", "activate-member-task", "--repo", str(self.coordinator), "--member", "web",
                   "--task-id", "T001", "--agent", "build_t001", "--task-file", landing.TASK_FILE,
                   "--base", head)

    def attempt(self, content: str) -> dict:
        active = self.activate()
        (Path(active["worktree"]) / "app.py").write_text(content, encoding="utf-8")
        with Path(active["copy"]).open("a", encoding="utf-8") as copy:
            copy.write(f"- coder: wrote {content.strip()}\n")
        return active

    def test_verify_refuses_a_host_dispatched_member_task_before_it_changes_anything(self) -> None:
        ran = self.coordinator.parent / "verify-ran"
        task = self.coordinator / landing.TASK_FILE
        task.write_text(task.read_text(encoding="utf-8").replace(
            "grep -q v2 app.py", f"touch '{ran.as_posix()}' made.txt\ngrep -q v2 app.py"), encoding="utf-8")
        git(self.coordinator, "commit", "-qam", "plan: T001 Verify writes files")
        verify = ("dispatch_driver.py", "verify", "--repo", str(self.coordinator), "--task-id", "T001")

        def refused(*trees: Path) -> None:
            for extra in ((), ("--with-regressions",)):
                before = tree_state(*trees)
                result = call(*verify, *extra)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("is a member task; verify does not run member tasks", json.loads(result.stdout)["reason"])
                self.assertEqual(tree_state(*trees), before)
                self.assertFalse(ran.exists())

        refused(self.coordinator, self.member)  # before the activation
        sidecar = Path(self.attempt("v2\n")["worktree"])
        refused(self.coordinator, self.member, sidecar)

    def retire(self, *extra: str) -> subprocess.CompletedProcess:
        return call("isolation.py", "retire-member-task", "--repo", str(self.coordinator), "--member", "web",
                    "--task-id", "T001", "--task-file", landing.TASK_FILE, *extra)

    def record_rejection(self, active: dict) -> None:
        """The parent copies the failed attempt's Log delta into the pending coordinator task and checkpoints."""
        task = self.coordinator / landing.TASK_FILE
        contract = git(self.coordinator, "show", f"HEAD:{landing.TASK_FILE}") + "\n"
        delta = Path(active["copy"]).read_text(encoding="utf-8")[len(contract):]
        task.write_text(task.read_text(encoding="utf-8") + delta, encoding="utf-8")
        git(self.coordinator, "add", "-A")
        git(self.coordinator, "commit", "-q", "-m", "build: record T001 rejection")

    def test_failed_native_member_task_retries_in_a_fresh_sidecar(self) -> None:
        first = self.attempt("wrong\n")
        failed = call("dispatch_driver.py", "finish", "--repo", str(self.coordinator), "--task-id", "T001")
        self.assertNotEqual(failed.returncode, 0, failed.stdout)
        sidecar = Path(first["worktree"])
        self.assertTrue((sidecar / "app.py").read_text(encoding="utf-8") == "wrong\n")
        # The rejected dirty sidecar blocks a new prepare until the parent retires it.
        self.assertNotEqual(call("workflow_run.py", "prepare-task", "--repo", str(self.coordinator),
                                 "--expected-head", git(self.coordinator, "rev-parse", "HEAD"),
                                 "--task-id", "T001", "--round-size", "1").returncode, 0)
        self.assertEqual(self.retire().returncode, 1)  # dirty: never without --force
        self.record_rejection(first)
        retired = self.retire("--force")
        self.assertEqual(retired.returncode, 0, retired.stderr)
        self.assertFalse(sidecar.exists())
        self.assertEqual(git(self.member, "branch", "--list", "chore/task-acme-t001"), "")
        second = self.attempt("v2\n")
        self.assertNotIn("wrong", Path(second["worktree"]).joinpath("app.py").read_text(encoding="utf-8"))
        finished = run("dispatch_driver.py", "finish", "--repo", str(self.coordinator), "--task-id", "T001")
        self.assertEqual(finished["landed"][0]["mode"], "member")
        bound = git(self.member, "rev-parse", "feature/acme-milestone-001")
        self.assertEqual(git(self.member, "show", f"{bound}:app.py"), "v2")
        record = git(self.coordinator, "show", f"HEAD:{landing.TASK_FILE}")
        self.assertIn("coder: wrote wrong", record)
        self.assertIn("orchestrator Verify (isolate chore/task-acme-t001): fail", record)

    def test_retry_preserves_the_record_of_a_member_attempt_retired_before_finish(self) -> None:
        from scripts import dispatch_ledger

        first = self.attempt("wrong\n")
        records = dispatch_ledger.records_root(self.coordinator) / "T001"

        def attempts() -> list[Path]:
            return sorted(records.glob("attempt-*/state.json"),
                          key=lambda path: dispatch_ledger.attempt_number(path.parent))

        previous = attempts()[-1]
        original = dispatch_ledger.read_attempt(previous)
        self.assertEqual(original["base"], first["base"])
        self.assertIsNone(original["outcome"])  # Native handback without a finish.

        self.record_rejection(first)
        retired = self.retire("--force")
        self.assertEqual(retired.returncode, 0, retired.stdout + retired.stderr)
        self.assertFalse(Path(first["worktree"]).exists())
        self.assertEqual(dispatch_ledger.read_attempt(previous)["outcome"], "resolved")
        retired_record = previous.read_bytes()
        prior_count = len(attempts())

        second = self.attempt("v2\n")
        self.assertNotEqual(second["base"], first["base"])
        history = attempts()
        self.assertEqual(len(history), prior_count + 1,
                         "the retry must not reuse the retired native attempt's record")
        preserved = dispatch_ledger.read_attempt(previous)
        for key in ("attempt", "base", "member_base", "task_branch", "dispatched_at"):
            self.assertEqual(preserved[key], original[key], key)
        self.assertEqual(dispatch_ledger.read_attempt(history[-1])["base"], second["base"])

        finished = run(*self.finish_command())
        self.assertEqual(finished["status"], "landed", finished)
        self.assertEqual(previous.read_bytes(), retired_record)

    def test_retry_at_the_same_base_gets_a_new_record_only_after_retirement(self) -> None:
        from scripts import dispatch_ledger

        active = self.activate()
        records = dispatch_ledger.records_root(self.coordinator) / "T001"
        path = next(records.glob("attempt-*/state.json"))
        run("isolation.py", "activate-member-task", "--repo", str(self.coordinator), "--member", "web",
            "--task-id", "T001", "--agent", active["agent"], "--task-file", landing.TASK_FILE,
            "--base", active["base"])
        self.assertEqual(list(records.glob("attempt-*/state.json")), [path])
        self.assertIsNone(dispatch_ledger.read_attempt(path)["outcome"])

        before = path.read_bytes()
        with dispatch_ledger.acquire_lock(self.coordinator):
            denied = self.retire("--force")
        self.assertNotEqual(denied.returncode, 0, denied.stdout)
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue(Path(active["worktree"]).is_dir())

        retired = self.retire("--force")  # No Log delta or new coordinator commit.
        self.assertEqual(retired.returncode, 0, retired.stderr)
        self.assertEqual(dispatch_ledger.read_attempt(path)["outcome"], "resolved")
        again = self.activate()
        self.assertEqual(again["base"], active["base"])
        fresh = records / "attempt-2/state.json"
        self.assertIsNone(dispatch_ledger.read_attempt(fresh)["outcome"])
        self.assertEqual(dispatch_ledger.read_attempt(path)["outcome"], "resolved")

    def test_finish_settles_the_legacy_record_of_a_retired_member_sidecar(self) -> None:
        from scripts import build_recovery

        first = self.attempt("wrong\n")
        self.record_rejection(first)
        records = build_recovery.records_root(self.coordinator)
        path = next(records.rglob("attempt-*/state.json"))
        opened = path.read_bytes()
        retired = self.retire("--force")
        self.assertEqual(retired.returncode, 0, retired.stderr)
        path.write_bytes(opened)  # Simulate a retirement with an older runtime.

        refused = call(*self.finish_command())
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("has no activated live copy", refused.stdout + refused.stderr)
        record = json.loads(next(records.rglob("attempt-*/state.json")).read_text(encoding="utf-8"))
        self.assertEqual(record["outcome"], "blocked")
        self.assertIn("has no activated live copy", record["reason"])
        build_recovery._settle_build_dispatch(self.coordinator)

        second = self.attempt("v2\n")
        self.assertTrue(Path(second["worktree"]).is_dir())
        finished = run(*self.finish_command())
        self.assertEqual(finished["status"], "landed", finished)

    def test_recovery_settles_the_record_of_a_member_sidecar_retired_without_finish(self) -> None:
        from scripts import build_recovery, dispatch_ledger

        first = self.attempt("wrong\n")
        self.record_rejection(first)
        records = build_recovery.records_root(self.coordinator)
        path = next(records.rglob("attempt-*/state.json"))
        live = path.read_bytes()
        with self.assertRaisesRegex(Exception, "settle dispatch records before recovery"):
            build_recovery._settle_build_dispatch(self.coordinator)  # the sidecar is live
        self.assertEqual(path.read_bytes(), live)
        retired = self.retire("--force")
        self.assertEqual(retired.returncode, 0, retired.stderr)
        path.write_bytes(live)  # A legacy retirement, or an interruption before recording its outcome.
        opened = json.loads(path.read_text(encoding="utf-8"))

        # An interrupted finish after the member cherry-pick, and a retire interrupted before it
        # deleted the task branch, leave something to recover: the record stays open.
        from scripts import isolation
        journal = isolation._member_journal_path(self.coordinator, "T001")
        branch = isolation.member_task_branch_name("acme", "T001")
        for label, leave, clear in (
            ("pending landing journal",
             lambda: (journal.parent.mkdir(parents=True, exist_ok=True), journal.write_text("{}\n")),
             journal.unlink),
            ("retained member task branch", lambda: git(self.member, "branch", branch),
             lambda: git(self.member, "branch", "-D", branch)),
        ):
            with self.subTest(label):
                leave()
                before = path.read_bytes()
                with self.assertRaisesRegex(Exception, "settle dispatch records before recovery"):
                    build_recovery._settle_build_dispatch(self.coordinator)
                self.assertEqual(path.read_bytes(), before)
                clear()

        build_recovery._settle_build_dispatch(self.coordinator)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")),
                         {**opened, "outcome": "blocked", "reason": dispatch_ledger.ORPHANED})

        second = self.attempt("v2\n")
        self.assertTrue(Path(second["worktree"]).is_dir())
        finished = run(*self.finish_command())
        self.assertEqual(finished["status"], "landed", finished)

    AUTH_REF = "refs/gsd-path/task-authorizations/acme-T001"

    def finish_command(self) -> tuple:
        return ("dispatch_driver.py", "finish", "--repo", str(self.coordinator), "--task-id", "T001")

    def test_reauthorized_member_task_finish_lands_after_a_failed_verify(self) -> None:
        first = self.attempt("wrong\n")
        finish = self.finish_command()
        failed = call(*finish)
        self.assertNotEqual(failed.returncode, 0, failed.stdout)
        self.assertIn("Verify failed in the isolate", failed.stdout + failed.stderr)
        self.assertEqual(git(self.member, "for-each-ref", self.AUTH_REF), "")

        # The environment fixed inside the retained isolate: every Verify now
        # passes, but the rerun still cannot land (#461).
        (Path(first["worktree"]) / "app.py").write_text("v2\n", encoding="utf-8")
        with Path(first["copy"]).open("a", encoding="utf-8") as copy:
            copy.write("- coder: fixed the environment\n")
        blocked = call(*finish)
        self.assertNotEqual(blocked.returncode, 0, blocked.stdout)
        self.assertIn("is not authorized at its member base", blocked.stdout + blocked.stderr)
        self.assertEqual(git(self.member, "for-each-ref", self.AUTH_REF), "")

        reauthorized = run("isolation.py", "activate-member-task", "--repo", str(self.coordinator),
                           "--member", "web", "--task-id", "T001", "--reauthorize")
        self.assertIs(reauthorized["reauthorized"], True)
        self.assertEqual(git(self.member, "rev-parse", self.AUTH_REF),
                         reauthorized["member_base"])

        finished = run(*finish)
        self.assertEqual(finished["status"], "landed", finished)
        bound = git(self.member, "rev-parse", "feature/acme-milestone-001")
        self.assertEqual(git(self.member, "show", f"{bound}:app.py"), "v2")

    def test_reauthorize_refuses_a_changed_activation(self) -> None:
        first = self.attempt("wrong\n")
        self.assertNotEqual(call(*self.finish_command()).returncode, 0)
        copy = Path(first["copy"])
        fields = copy.read_text(encoding="utf-8")
        fields = fields.replace("title: Change app", "title: changed contract")
        copy.write_text(fields, encoding="utf-8")
        refused = call("isolation.py", "activate-member-task", "--repo", str(self.coordinator),
                       "--member", "web", "--task-id", "T001", "--reauthorize")
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("changes contract fields", refused.stdout + refused.stderr)
        self.assertEqual(git(self.member, "for-each-ref", self.AUTH_REF), "")

    def test_reauthorize_refuses_a_moved_task_branch(self) -> None:
        first = self.attempt("wrong\n")
        self.assertNotEqual(call(*self.finish_command()).returncode, 0)
        sidecar = Path(first["worktree"])
        (sidecar / "extra.txt").write_text("drift\n", encoding="utf-8")
        git(sidecar, "add", "extra.txt")
        git(sidecar, "commit", "-q", "-m", "drift off the member base")
        refused = call("isolation.py", "activate-member-task", "--repo", str(self.coordinator),
                       "--member", "web", "--task-id", "T001", "--reauthorize")
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("moved off its member base", refused.stdout + refused.stderr)

    def test_reauthorize_refuses_a_forged_activation_base(self) -> None:
        # The live copy is coder-writable; a rewritten base must not select a
        # weaker contract than the orchestrator-recorded activation (#461).
        first = self.attempt("wrong\n")
        self.assertNotEqual(call(*self.finish_command()).returncode, 0)
        older = git(self.coordinator, "rev-parse", "HEAD~1")
        copy = Path(first["copy"])
        copy.write_text(copy.read_text(encoding="utf-8").replace(
            f"base: {self.base}", f"base: {older}"), encoding="utf-8")
        refused = call("isolation.py", "activate-member-task", "--repo", str(self.coordinator),
                       "--member", "web", "--task-id", "T001", "--reauthorize")
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("differ from its recorded activation", refused.stdout + refused.stderr)
        self.assertEqual(git(self.member, "for-each-ref", self.AUTH_REF), "")

    def test_reauthorize_refuses_a_swapped_agent(self) -> None:
        first = self.attempt("wrong\n")
        self.assertNotEqual(call(*self.finish_command()).returncode, 0)
        copy = Path(first["copy"])
        copy.write_text(copy.read_text(encoding="utf-8").replace(
            "agent: build_t001", "agent: someone_else"), encoding="utf-8")
        refused = call("isolation.py", "activate-member-task", "--repo", str(self.coordinator),
                       "--member", "web", "--task-id", "T001", "--reauthorize")
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("differ from its recorded activation", refused.stdout + refused.stderr)
        self.assertEqual(git(self.member, "for-each-ref", self.AUTH_REF), "")

    def test_reauthorize_refuses_a_settled_coordinator_task(self) -> None:
        first = self.attempt("wrong\n")
        self.assertNotEqual(call(*self.finish_command()).returncode, 0)
        task = self.coordinator / landing.TASK_FILE
        task.write_text(task.read_text(encoding="utf-8").replace(
            "status: pending", "status: done"), encoding="utf-8")
        git(self.coordinator, "add", "-A")
        git(self.coordinator, "commit", "-q", "-m", "task settled")
        refused = call("isolation.py", "activate-member-task", "--repo", str(self.coordinator),
                       "--member", "web", "--task-id", "T001", "--reauthorize")
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("nothing to reauthorize", refused.stdout + refused.stderr)
        self.assertEqual(git(self.member, "for-each-ref", self.AUTH_REF), "")

    def test_reauthorize_refuses_while_the_driver_lock_is_held(self) -> None:
        from scripts import dispatch_driver
        self.attempt("wrong\n")
        self.assertNotEqual(call(*self.finish_command()).returncode, 0)
        with dispatch_driver.acquire_lock(self.coordinator):
            refused = call("isolation.py", "activate-member-task", "--repo", str(self.coordinator),
                           "--member", "web", "--task-id", "T001", "--reauthorize")
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertEqual([line for line in refused.stderr.splitlines() if not line.startswith("GSD-RECEIPT v1 ")],
                         ["another dispatch_driver invocation holds the lock"])
        self.assertEqual(git(self.member, "for-each-ref", self.AUTH_REF), "")

    def test_reauthorize_reads_only_the_live_copy(self) -> None:
        first = self.attempt("wrong\n")
        self.assertNotEqual(call(*self.finish_command()).returncode, 0)
        mixed = call("isolation.py", "activate-member-task", "--repo", str(self.coordinator),
                     "--member", "web", "--task-id", "T001", "--reauthorize",
                     "--agent", "build_t001")
        self.assertEqual(mixed.returncode, 2)
        # A second reauthorize over an armed authorization is a no-op.
        run("isolation.py", "activate-member-task", "--repo", str(self.coordinator),
            "--member", "web", "--task-id", "T001", "--reauthorize")
        again = run("isolation.py", "activate-member-task", "--repo", str(self.coordinator),
                    "--member", "web", "--task-id", "T001", "--reauthorize")
        self.assertIs(again["reauthorized"], False)

    def test_forced_retire_reports_a_copy_rewritten_in_place_and_retry_lands(self) -> None:
        active = self.attempt("wrong\n")
        copy = Path(active["copy"])
        copy.write_text(copy.read_text(encoding="utf-8").replace("## Log", "## Log (rewritten)"), encoding="utf-8")
        failed = call("dispatch_driver.py", "finish", "--repo", str(self.coordinator), "--task-id", "T001")
        self.assertNotEqual(failed.returncode, 0, failed.stdout)
        task = self.coordinator / landing.TASK_FILE
        task.write_text(task.read_text(encoding="utf-8") + "- parent: rejected T001, copy Log rewritten\n",
                        encoding="utf-8")
        git(self.coordinator, "commit", "-q", "-am", "build: record T001 rejection")
        retired = self.retire("--force")
        self.assertEqual(retired.returncode, 0, retired.stderr)
        self.assertIn("append-only", json.loads(retired.stdout)["copy_rejected"])
        self.assertFalse(Path(active["worktree"]).exists())
        self.attempt("v2\n")
        finished = run("dispatch_driver.py", "finish", "--repo", str(self.coordinator), "--task-id", "T001")
        self.assertEqual(finished["landed"][0]["mode"], "member")
        self.assertEqual(git(self.member, "show", "feature/acme-milestone-001:app.py"), "v2")
        self.assertIn("parent: rejected T001", git(self.coordinator, "show", f"HEAD:{landing.TASK_FILE}"))

    def test_forced_retire_refuses_until_the_rejection_is_recorded(self) -> None:
        active = self.attempt("wrong\n")
        call("dispatch_driver.py", "finish", "--repo", str(self.coordinator), "--task-id", "T001")
        sidecar = Path(active["worktree"])
        refused = self.retire("--force")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("Log", refused.stderr)
        self.assertEqual((sidecar / "app.py").read_text(encoding="utf-8"), "wrong\n")
        self.record_rejection(active)
        task = self.coordinator / landing.TASK_FILE
        task.write_text(task.read_text(encoding="utf-8").replace("status: pending", "status: failed"),
                        encoding="utf-8")
        git(self.coordinator, "commit", "-q", "-am", "build: mark failed")
        refused = self.retire("--force")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("pending", refused.stderr)
        self.assertTrue(sidecar.is_dir())


if __name__ == "__main__":
    unittest.main()
