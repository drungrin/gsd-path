"""Owner deferral of a blocked final gap finding (`archive_milestone.py defer-gap`)."""

import hashlib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import archive_milestone, check_handoffs, discussion_validate, parking, pipeline_state, pipeline_undo
from tests import test_archive_milestone as fixtures

ARCHIVE_SCRIPT = fixtures.ARCHIVE_SCRIPT
PROJECT_ROOT = fixtures.PROJECT_ROOT

RISK = "ERP route needs one more OAuth scope than the approved list"
RULING = 'Adiar: o escopo extra fica para o marco que liga a chave "erp" (fora do contrato).'


class FinalDeferralTests(unittest.TestCase):
    run_command = fixtures.ArchiveMilestoneTests.run_command
    git = fixtures.ArchiveMilestoneTests.git
    make_repo = fixtures.ArchiveMilestoneTests.make_repo
    prepare_archive = fixtures.ArchiveMilestoneTests.prepare_archive
    render_manifest = fixtures.ArchiveMilestoneTests.render_manifest
    preflight = fixtures.ArchiveMilestoneTests.preflight

    # --- fixture ---------------------------------------------------------------------

    def head(self, repo: Path) -> str:
        return self.git(repo, "rev-parse", "HEAD").stdout.strip()

    def gap_text(self, head: str, *, number: int = 2, risk: str = RISK, verdict: str = "blocked",
                 found: str = "The ERP route asks for scope erp.read, which the approved scope list omits.",
                 extra: str = "") -> str:
        fix = "Add erp.read to the auth member's scope list." if verdict == "blocked" else "none"
        return f"""# Gap Review — {number}: {risk}

Reviewed HEAD: {head}
Gap verdict: {verdict}
Risk: {risk}
Waves checked: 1
{extra}
## Checked evidence

- **Check**: `grep -n scope src/demo.py`
- **Observed**: the route requests erp.read
- **Reference**: `src/demo.py:1`

## Finding

- **Found**: {found}
- **Fix direction**: {fix}
"""

    def block_final(self, repo: Path, *, record_step_six: bool = True, sc_verdict: str = "met") -> None:
        """The real case: gap 2 blocks with valid evidence; ship step 6 may already have run."""
        review = repo / ".project" / "review"
        head = self.head(repo)
        (review / "final-gap-2.md").write_bytes(self.gap_text(head).encode("utf-8"))
        final = review / "FINAL.md"
        text = final.read_text(encoding="utf-8").replace("Overall verdict: pass", "Overall verdict: blocked")
        if sc_verdict != "met":
            text = text.replace("- **Verdict**: met", f"- **Verdict**: {sc_verdict}").replace(
                "- **Finding**: none", "- **Finding**: demo is broken").replace(
                "- **Fix direction**: none", "- **Fix direction**: repair demo")
        final.write_bytes(text.encode("utf-8"))
        if not record_step_six:
            return
        (review / "PATCH-FINDINGS.md").write_bytes(f"""# Patch Findings

Reviewed HEAD: {head}
State: ship/blocked

## Findings

### P001 — ERP scope

- **Source**: `.project/review/final-gap-2.md`
- **Locator**: Risk: {RISK}
- **Evidence**: The ERP route asks for scope erp.read, which the approved scope list omits.
- **Fix direction**: Add erp.read to the auth member's scope list.
""".encode("utf-8"))
        pipeline_state.transition_state(
            repo, {"phase": "ship", "status": "active", "branch": "feature/milestone-001", "archive": None},
            {"status": "blocked"}, "final review blocked: final-gap-2")

    def shown(self, number: int = 2) -> str:
        return hashlib.sha256((self.repo / f".project/review/final-gap-{number}.md").read_bytes()).hexdigest()

    def ruling(self, directory: Path, verbatim: str = RULING, *, number: int = 2, **row) -> Path:
        path = directory / f"ruling-{number}.json"
        payload = {"verbatim": verbatim,
                   "gaps": [{"gap": number, "class": "correctness", "sha256": self.shown(number), **row}]}
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def defer(self, repo: Path, ruling: Path):
        return self.run_command(sys.executable, str(ARCHIVE_SCRIPT), "defer-gap", "--repo", str(repo),
                                "--ruling", str(ruling), cwd=PROJECT_ROOT)

    def contracts(self, repo: Path) -> dict:
        project = repo / ".project"
        paths = [project / "intent/INTENT.md", project / "plan/PLAN.md", *sorted((project / "tasks").glob("*.md")),
                 *sorted((project / "review").glob("wave-*.md"))]
        return {path.relative_to(repo).as_posix(): path.read_bytes() for path in paths}

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        self.repo = base / "repo"
        self.repo.mkdir()
        self.outside = base / "owner"
        self.outside.mkdir()
        self.make_repo(self.repo)
        intent = self.repo / ".project/intent/INTENT.md"
        intent.write_bytes(intent.read_bytes().replace(b"## Success criteria", b"Surfaces: none\n\n## Success criteria"))
        self.git(self.repo, "add", ".project/intent/INTENT.md")
        self.git(self.repo, "commit", "-q", "-m", "chore: name the milestone surfaces")
        fixtures.ArchiveMilestoneTests.restamp_final_review(self, self.repo)

    # --- the real scenario -------------------------------------------------------------

    def test_owner_defers_a_blocked_gap_and_the_milestone_archives_with_it(self) -> None:
        repo = self.repo
        self.block_final(repo)
        before = self.contracts(repo)
        self.assertEqual(pipeline_state.route_state(repo)["route"]["mode"], "patch")

        result = self.defer(repo, self.ruling(self.outside))

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["deferrals"], ["D001"])
        review = repo / ".project" / "review"
        self.assertFalse((review / "PATCH-FINDINGS.md").exists())
        self.assertIn("Overall verdict: pass", (review / "FINAL.md").read_text(encoding="utf-8"))
        record = json.loads((review / "deferred-gaps.json").read_text(encoding="utf-8"))
        entry = record["deferrals"][0]
        self.assertEqual((entry["id"], entry["status"], entry["gap"], entry["ruling"]),
                         ("D001", "recorded", 2, RULING))
        self.assertEqual(entry["gap_text"], (review / "final-gap-2.md").read_text(encoding="utf-8"))
        state = pipeline_state.load_state(repo)[0]
        self.assertEqual((state.phase, state.status), ("ship", "active"))
        self.assertEqual(self.contracts(repo), before, "INTENT, PLAN, tasks and wave reviews stay byte-identical")
        gate = check_handoffs.validate_final(repo)
        self.assertEqual((gate["verdict"], gate["deferred"]), ("pass", {"final-gap-2": "D001"}))

        # A retried command changes nothing and logs nothing twice.
        record_bytes = (review / "deferred-gaps.json").read_bytes()
        state_bytes = (repo / ".project/STATE.md").read_bytes()
        again = self.defer(repo, self.ruling(self.outside))
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual((review / "deferred-gaps.json").read_bytes(), record_bytes)
        self.assertEqual((repo / ".project/STATE.md").read_bytes(), state_bytes)

        archive = self.prepare_archive(repo)
        rendered = self.render_manifest(repo)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        manifest = (archive / "MANIFEST.md").read_text(encoding="utf-8")
        self.assertIn(f"- Deferred D001 (final-gap-2, class correctness): {RISK}; owner ruling: \"{RULING}\"",
                      manifest)
        self.assertIn("- review/deferred-gaps.json", manifest)
        checked = self.preflight(repo)
        self.assertEqual(checked.returncode, 0, checked.stderr)

        # The next milestone's define imports the deferral into the parking lot.
        self.next_milestone(repo)
        self.assertIn("001-demo/final-gap-2/D001", " ".join(parking.define_errors(repo)))
        self.assertEqual(parking.status(repo)["unparked"][0]["source"], "001-demo/final-gap-2/D001")
        synced = parking.sync(repo)
        self.assertEqual(synced["imported"], ["K001"])
        item = parking.load(repo)[0]
        self.assertEqual((item["status"], item["class"], item["source"], item["title"]),
                         ("open", "correctness", "001-demo/final-gap-2/D001", RISK))
        self.assertIn(RULING, item["decisions"][0])
        self.assertEqual(parking.define_errors(repo), ["K001 is open; decide it (planned, scheduled, or dropped)"])
        self.assertEqual(parking.sync(repo)["imported"], [], "a second sync imports nothing twice")
        self.restore_ship(repo)

        # The manifest may not drop the deferral.
        (archive / "MANIFEST.md").write_bytes(
            manifest.replace(manifest.split("## Notes\n\n", 1)[1], "- none\n").encode("utf-8"))
        dropped = self.preflight(repo)
        self.assertNotEqual(dropped.returncode, 0)
        self.assertIn("owner-deferred", dropped.stderr)

    def next_milestone(self, repo: Path) -> None:
        state = repo / ".project/STATE.md"
        self._ship_state = state.read_bytes()
        next_state = re.sub(rb"(?m)^archive: .*$", b"archive: null", self._ship_state)
        state.write_bytes(next_state.replace(b"phase: ship", b"phase: define").replace(
            b"feature/milestone-001", b"feature/milestone-002"))

    def restore_ship(self, repo: Path) -> None:
        (repo / ".project/STATE.md").write_bytes(self._ship_state)
        (repo / ".project/PARKING.md").unlink()

    def test_defers_from_ship_active_before_step_six(self) -> None:
        self.block_final(self.repo, record_step_six=False)
        result = self.defer(self.repo, self.ruling(self.outside))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(check_handoffs.validate_final(self.repo)["verdict"], "pass")
        self.assertIn(archive_milestone.DEFER_EVENT_PREFIX + "D001 final-gap-2",
                      (self.repo / ".project/STATE.md").read_text(encoding="utf-8"))

    def test_an_interrupted_deferral_routes_to_its_rerun_never_to_patch(self) -> None:
        self.block_final(self.repo)
        with mock.patch.object(archive_milestone, "transition_state", side_effect=OSError("crash")):
            with self.assertRaises(OSError):
                archive_milestone.defer_gaps(self.repo, self.ruling(self.outside))
        route = pipeline_state.route_state(self.repo)["route"]
        self.assertEqual(route["action"], "block")
        self.assertIn("defer-gap", route["reason"])
        with self.assertRaises(check_handoffs.HandoffError):
            check_handoffs.validate_final_content(
                check_handoffs.final_contract(self.repo),
                (self.repo / ".project/review/FINAL.md").read_text(encoding="utf-8"),
                check_handoffs.final_gap_texts(self.repo),
                deferrals=check_handoffs.read_deferrals(self.repo / ".project/review"))
        # Another ruling cannot hijack the unfinished one.
        other = self.defer(self.repo, self.ruling(self.outside, verbatim="outra coisa"))
        self.assertNotEqual(other.returncode, 0)
        self.assertIn("already deferred as D001", other.stderr)

        finished = self.defer(self.repo, self.ruling(self.outside))

        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(pipeline_state.route_state(self.repo)["route"]["mode"], "final")
        self.assertEqual(check_handoffs.validate_final(self.repo)["verdict"], "pass")

    # --- a re-review at a new head (R6) --------------------------------------------------

    def move_head(self) -> str:
        repo = self.repo
        (repo / "src" / "demo.py").write_bytes(b"value = 'rebased'\n")
        self.git(repo, "add", "src/demo.py")
        self.git(repo, "commit", "-q", "-m", "chore: simulate a member rebase adoption")
        head = self.head(repo)
        review = repo / ".project" / "review"
        for name in ("FINAL.md", "final-gap-1.md"):
            path = review / name
            text = path.read_text(encoding="utf-8")
            old = text.split("Reviewed HEAD: ", 1)[1].splitlines()[0]
            path.write_bytes(text.replace(old, head).encode("utf-8"))
        return head

    def test_the_same_finding_stays_deferred_after_a_re_review_at_a_new_head(self) -> None:
        self.block_final(self.repo)
        self.assertEqual(self.defer(self.repo, self.ruling(self.outside)).returncode, 0)
        head = self.move_head()
        gap = self.repo / ".project/review/final-gap-2.md"
        gap.write_bytes(self.gap_text(
            head, found="At the new head the ERP route still needs erp.read.",
            extra="Deferred finding: D001\n").encode("utf-8"))

        self.assertEqual(check_handoffs.validate_final(self.repo)["deferred"], {"final-gap-2": "D001"})

        # A different finding (no declaration) blocks, as before.
        gap.write_bytes(self.gap_text(head, found="The route also leaks a token.").encode("utf-8"))
        with self.assertRaisesRegex(check_handoffs.HandoffError, "while a final gap is blocked"):
            check_handoffs.validate_final(self.repo)

    def test_an_archive_undo_keeps_the_deferral_for_the_next_final_review(self) -> None:
        self.block_final(self.repo, record_step_six=False)
        self.assertEqual(self.defer(self.repo, self.ruling(self.outside)).returncode, 0)
        record = (self.repo / ".project/review/deferred-gaps.json").read_bytes()
        self.prepare_archive(self.repo)
        previewed = pipeline_undo.preview(self.repo)
        self.assertEqual(previewed["target"]["kind"], "uncommitted-archive", previewed)
        pipeline_undo.apply_undo(self.repo, "uncommitted-archive", previewed["target"]["head"])
        self.assertEqual((self.repo / ".project/review/deferred-gaps.json").read_bytes(), record)
        self.assertIsNone(pipeline_state.load_state(self.repo)[0].archive)

    def test_a_declaration_for_another_risk_an_unknown_id_or_a_pass_is_invalid(self) -> None:
        self.block_final(self.repo)
        self.assertEqual(self.defer(self.repo, self.ruling(self.outside)).returncode, 0)
        head = self.move_head()
        gap = self.repo / ".project/review/final-gap-2.md"
        cases = (
            (self.gap_text(head, risk="Another integration risk", extra="Deferred finding: D001\n"), "another risk"),
            (self.gap_text(head, extra="Deferred finding: D009\n"), "does not record"),
            (self.gap_text(head, verdict="pass", extra="Deferred finding: D001\n"), "Gap verdict is pass"),
            (self.gap_text(head, extra="Deferred finding: D001\n").replace(
                "Add erp.read to the auth member's scope list.", "Rotate the leaked token."), "Fix direction differs"),
        )
        for text, message in cases:
            with self.subTest(message=message):
                gap.write_bytes(text.encode("utf-8"))
                with self.assertRaisesRegex(check_handoffs.HandoffError, message):
                    check_handoffs.validate_final(self.repo)

    def test_a_changed_gap_at_the_same_head_is_no_longer_bound(self) -> None:
        self.block_final(self.repo)
        self.assertEqual(self.defer(self.repo, self.ruling(self.outside)).returncode, 0)
        gap = self.repo / ".project/review/final-gap-2.md"
        gap.write_bytes(self.gap_text(self.head(self.repo), found="A different defect.").encode("utf-8"))
        with self.assertRaisesRegex(check_handoffs.HandoffError, "while a final gap is blocked"):
            check_handoffs.validate_final(self.repo)

    # --- refusals --------------------------------------------------------------------

    def assert_refused(self, ruling: Path, message: str) -> None:
        before = {path: path.read_bytes() for path in sorted((self.repo / ".project").rglob("*")) if path.is_file()}
        result = self.defer(self.repo, ruling)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        after = {path: path.read_bytes() for path in sorted((self.repo / ".project").rglob("*")) if path.is_file()}
        self.assertEqual(after, before, "a refusal writes nothing")

    def test_refuses_without_the_owners_words(self) -> None:
        self.block_final(self.repo)
        self.assert_refused(self.ruling(self.outside, verbatim="  "), "owner's words verbatim")

    def test_refuses_a_success_criterion_verdict(self) -> None:
        self.block_final(self.repo, sc_verdict="not-met")
        self.assert_refused(self.ruling(self.outside), "Only $gsd-path-define")

    def test_refuses_the_project_verify_gap(self) -> None:
        self.block_final(self.repo)
        self.assert_refused(self.ruling(self.outside, number=1), "never deferred")

    def test_refuses_a_passing_gap_and_another_unbound_blocking_gap(self) -> None:
        self.block_final(self.repo, record_step_six=False)
        head = self.head(self.repo)
        review = self.repo / ".project/review"
        (review / "final-gap-3.md").write_bytes(self.gap_text(head, number=3, risk="Another risk").encode("utf-8"))
        self.assert_refused(self.ruling(self.outside), "final-gap-3 still blocks")
        (review / "final-gap-3.md").write_bytes(
            self.gap_text(head, number=3, risk="Another risk", verdict="pass").encode("utf-8"))
        self.assert_refused(self.ruling(self.outside, number=3), "does not block")

    def test_refuses_a_security_finding_without_accept_risk(self) -> None:
        self.block_final(self.repo)
        self.assert_refused(self.ruling(self.outside, **{"class": "security"}), "accept_risk")
        accepted = self.ruling(self.outside, accept_risk=True, **{"class": "security"})
        result = self.defer(self.repo, accepted)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_refuses_a_gap_that_changed_since_the_owner_saw_it(self) -> None:
        self.block_final(self.repo)
        ruling = self.ruling(self.outside)
        gap = self.repo / ".project/review/final-gap-2.md"
        gap.write_bytes(self.gap_text(self.head(self.repo), found="A republished report.").encode("utf-8"))
        self.assert_refused(ruling, "changed since the owner was shown it")

    def test_owner_words_with_angle_brackets_reach_the_manifest(self) -> None:
        self.block_final(self.repo, record_step_six=False)
        words = "Adiar <tenant> scope;\nfica para o marco seguinte"
        self.assertEqual(self.defer(self.repo, self.ruling(self.outside, verbatim=words)).returncode, 0)
        self.prepare_archive(self.repo)
        rendered = self.render_manifest(self.repo)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        self.assertEqual(self.preflight(self.repo).returncode, 0)

    def test_enforced_lenses_gate_a_new_deferral_but_not_its_rerun(self) -> None:
        self.block_final(self.repo)
        intent = self.repo / ".project/intent/INTENT.md"
        intent.write_bytes(intent.read_bytes().replace(b"Surfaces: none", b"Surfaces: none\nDecision lenses: enforced"))
        self.git(self.repo, "add", ".project/intent/INTENT.md")
        self.assert_refused(self.ruling(self.outside), "lenses defer")
        pipeline_state.transition_state(
            self.repo, {"phase": "ship", "status": "blocked", "branch": "feature/milestone-001", "archive": None},
            {"status": "blocked"}, "lenses defer: fired none; blocked none; no-signal L1, L3, L9, L11")
        with mock.patch.object(archive_milestone, "transition_state", side_effect=OSError("crash")):
            with self.assertRaises(OSError):
                archive_milestone.defer_gaps(self.repo, self.ruling(self.outside))
        finished = self.defer(self.repo, self.ruling(self.outside))
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(self.defer(self.repo, self.ruling(self.outside)).returncode, 0)

    def test_refuses_outside_ship_and_after_the_archive_started(self) -> None:
        self.block_final(self.repo, record_step_six=False)
        ruling = self.ruling(self.outside)
        self.prepare_archive(self.repo)
        self.assert_refused(ruling, "before the archive transaction")

    def test_refuses_a_patch_findings_file_with_another_finding(self) -> None:
        self.block_final(self.repo)
        findings = self.repo / ".project/review/PATCH-FINDINGS.md"
        findings.write_bytes(findings.read_text(encoding="utf-8").replace(
            "Locator**: Risk: ", "Locator**: Risk: other ").encode("utf-8"))
        self.assert_refused(self.ruling(self.outside), "does not defer")

    # --- code panel cases --------------------------------------------------------------

    def test_an_identical_ruling_of_an_earlier_milestone_does_not_skip_the_state_change(self) -> None:
        self.block_final(self.repo)
        state = self.repo / ".project/STATE.md"
        earlier = (f"- 2026-11-01 — ship — {archive_milestone.DEFER_EVENT_PREFIX}D001 final-gap-2; "
                   f"ruling: {RULING}\n- 2026-11-02 — ship — archive preflight passed; shipment recorded\n")
        text = state.read_text(encoding="utf-8")
        state.write_bytes(text.replace("## Log\n", "## Log\n" + earlier, 1).encode("utf-8"))
        result = self.defer(self.repo, self.ruling(self.outside))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(pipeline_state.load_state(self.repo)[0].status, "active")

    def test_refuses_a_patch_findings_row_for_another_defect_of_the_same_risk(self) -> None:
        self.block_final(self.repo)
        findings = self.repo / ".project/review/PATCH-FINDINGS.md"
        findings.write_bytes(findings.read_text(encoding="utf-8").replace(
            "- **Evidence**: The ERP route", "- **Evidence**: An earlier report: the ERP route").encode("utf-8"))
        self.assert_refused(self.ruling(self.outside), "does not defer")

    def test_keeps_the_owners_words_as_written_and_refuses_non_text(self) -> None:
        self.block_final(self.repo, record_step_six=False)
        path = self.outside / "bad.json"
        path.write_text(json.dumps({"verbatim": True, "gaps": [{"gap": 2, "class": "other", "sha256": self.shown()}]}),
                        encoding="utf-8")
        self.assert_refused(path, "owner's words verbatim")
        words = "Adiar.\n\nFica para o marco seguinte."
        self.assertEqual(self.defer(self.repo, self.ruling(self.outside, verbatim=words)).returncode, 0)
        record = json.loads((self.repo / ".project/review/deferred-gaps.json").read_text(encoding="utf-8"))
        self.assertEqual(record["deferrals"][0]["ruling"], words)
        self.assertIn("ruling: Adiar. Fica para o marco seguinte.",
                      (self.repo / ".project/STATE.md").read_text(encoding="utf-8"))

    def test_a_new_blocking_gap_at_a_new_head_is_deferred_without_duplicating_a_bound_one(self) -> None:
        self.block_final(self.repo)
        self.assertEqual(self.defer(self.repo, self.ruling(self.outside)).returncode, 0)
        head = self.move_head()
        review = self.repo / ".project/review"
        (review / "final-gap-2.md").write_bytes(self.gap_text(
            head, found="Still needs erp.read.", extra="Deferred finding: D001\n").encode("utf-8"))
        (review / "final-gap-3.md").write_bytes(self.gap_text(head, number=3, risk="Report export").encode("utf-8"))
        final = review / "FINAL.md"
        final.write_bytes(final.read_bytes().replace(b"Overall verdict: pass", b"Overall verdict: `blocked`"))
        self.assert_refused(self.ruling(self.outside), "already deferred as D001")
        result = self.defer(self.repo, self.ruling(self.outside, number=3))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["deferrals"], ["D002"])
        self.assertEqual(check_handoffs.validate_final(self.repo)["deferred"],
                         {"final-gap-2": "D001", "final-gap-3": "D002"})

    # --- archive validation ----------------------------------------------------------

    def test_the_archive_refuses_a_blocked_gap_without_a_deferral(self) -> None:
        self.block_final(self.repo, record_step_six=False)
        self.assertEqual(self.defer(self.repo, self.ruling(self.outside)).returncode, 0)
        archive = self.prepare_archive(self.repo)
        (archive / "review" / "deferred-gaps.json").unlink()
        with self.assertRaisesRegex(archive_milestone.ArchiveError, "final-gap-2.md gap review did not pass"):
            discussion_validate.validate_gap_reviews(archive, self.head(self.repo))


if __name__ == "__main__":
    unittest.main()
