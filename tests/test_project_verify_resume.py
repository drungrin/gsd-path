"""Project Verify steps: the record of each `&&` step and `prepare-final --resume`."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import _common, check_handoffs, lean_verification, workflow_run
import tests.test_lean_verification as lean_tests
import tests.test_member_project_verify as member_tests
from tests.test_handoffs import git, git_output

BROKEN = "VERIFY_HOST_BROKEN"


def counted(counter: Path, label: str) -> str:
    """A check step that appends its label to a counter file outside the repository."""
    return (f"python3 -c \"open({str(counter)!r}, 'a').write({label!r} + chr(10))\"")


def host_check() -> str:
    return f"python3 -c \"import os, sys; sys.exit(1 if os.environ.get('{BROKEN}') else 0)\""


class VerifyStepsTests(unittest.TestCase):
    def test_a_plain_chain_splits_into_its_steps(self):
        command = ("cd ../code && unset $(env | sed -n 's/^\\(P_[A-Z]*\\)=.*/\\1/p') && "
                   "export GOFLAGS=-mod=readonly && go vet ./... 2>&1 && "
                   "(cd console && pnpm install && pnpm run build) && echo \"a && b\" && "
                   "X=1 bash x.sh >out 2>&1")
        self.assertEqual(lean_verification.verify_steps(command), [
            "cd ../code",
            "unset $(env | sed -n 's/^\\(P_[A-Z]*\\)=.*/\\1/p')",
            "export GOFLAGS=-mod=readonly",
            "go vet ./... 2>&1",
            "(cd console && pnpm install && pnpm run build)",
            "echo \"a && b\"",
            "X=1 bash x.sh >out 2>&1",
        ])

    def test_anything_but_a_top_level_and_chain_does_not_split(self):
        for command in ("a; b", "a || b", "a | b", "a & b", "a && b # note", "a && cat <<EOF\nx\nEOF",
                        "a && b\nc", "a && (b", "a && b)", "a && && b", "single command",
                        "true && [[ -n a && -n b ]] && true"):
            with self.subTest(command=command):
                self.assertIsNone(lean_verification.verify_steps(command))

    def test_only_steps_that_cannot_change_the_shell_are_checks(self):
        for step in ("cd ../code", "export A=1 B=2", "unset $(env | sed -n 's/x//p')", "A=1",
                     "set -o pipefail", "source env.sh", "command cd app", "builtin cd app",
                     "exec >log.txt", "read value", "f() { cd app; }", "function f { :; }",
                     "{ cd app; }", "time go test ./...", "printf -v suite %s integration",
                     "./verify.sh \"${suite:=integration}\"", "(( n++ ))"):
            with self.subTest(step=step):
                self.assertTrue(lean_verification.state_step(step))
        for step in ("(cd console && pnpm run build)", "bash x.sh", "A=1 bash x.sh", "go test ./...",
                     "test -s file", "[ -f file ]", "echo done"):
            with self.subTest(step=step):
                self.assertFalse(lean_verification.state_step(step))

    def test_a_chain_that_defines_a_function_credits_nothing(self):
        self.assertFalse(lean_verification.creditable_chain(["f() { cd app; }", "f", "./verify.sh"]))
        self.assertTrue(lean_verification.creditable_chain(["cd app", "./verify.sh"]))

    def test_the_instrumented_chain_behaves_like_the_command(self):
        commands = (
            "true && echo one && echo two >&2",
            "echo one && false && echo never",
            "trap 'exit 0' ERR && false && true",
            "set -e && (false; true) && echo ok",
            "set -e && false && echo hi",
            "cd sub && export V=1 && test \"$V\" = 1 && pwd",
            "echo before && exit 0 && echo never",
            "true && sh -c 'exit 3' && true",
            "printf %s foo && test \"$_\" != foo",
            "cd sub && test -d \"${_}\"",
            "true\u00a0&& true",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sub").mkdir()
            for command in commands:
                with self.subTest(command=command):
                    steps = lean_verification.verify_steps(command)
                    self.assertIsNotNone(steps)
                    raw = subprocess.run(["bash", "-c", command], cwd=root, capture_output=True, text=True)
                    completed, results = lean_verification._run_steps(command, steps, {}, root)
                    self.assertEqual((completed.returncode, completed.stdout, completed.stderr),
                                     (raw.returncode, raw.stdout, raw.stderr))
                    failed = [row for row in results if row["result"] == "fail"]
                    self.assertEqual(bool(failed), raw.returncode != 0)

    def test_steps_share_one_shell_and_stop_at_the_first_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sub").mkdir()
            steps = ["cd sub", "export V=1", "test \"$V\" = 1 && test \"$(basename \"$PWD\")\" = sub",
                     "false", "touch never"]
            completed, results = lean_verification._run_steps(" && ".join(steps), steps, {}, root)
            self.assertEqual(completed.returncode, 1)
            self.assertEqual([(row["kind"], row["result"]) for row in results], [
                ("state", "pass"), ("state", "pass"), ("check", "pass"), ("check", "fail"),
                ("check", "not-run")])
            self.assertFalse((root / "sub" / "never").exists())

    def test_credited_steps_do_not_run_and_a_step_that_exits_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            steps = ["touch first", "exit 7", "touch never"]
            completed, results = lean_verification._run_steps(
                " && ".join(steps), steps, {0: "2026-01-01T00:00:00+00:00"}, root)
            self.assertEqual(completed.returncode, 7)
            self.assertFalse((root / "first").exists())
            self.assertEqual([row["result"] for row in results], ["credited", "fail", "not-run"])
            self.assertEqual(results[1]["exit_code"], 7)


class ProjectVerifyResumeTests(unittest.TestCase):
    fixture = lean_tests.LeanVerificationTests.fixture

    def chain_fixture(self, root, counter):
        head, _ = self.fixture(root)
        command = " && ".join(["export RESUME_DEMO=1", counted(counter, "first"), host_check(),
                               counted(counter, "last")])
        plan = root / ".project/plan/PLAN.md"
        plan.write_bytes(plan.read_text(encoding="utf-8").replace(
            "python3 -m unittest discover", command).encode("utf-8"))
        git(root, "add", ".")
        git(root, "commit", "-qm", "chained verify")
        return git_output(root, "rev-parse", "HEAD")

    def records(self, root):
        path = root / _common.PROJECT_VERIFY_STEPS_PATH
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def test_resume_runs_only_the_steps_that_did_not_pass(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            root = Path(tmp)
            counter = Path(outside) / "counter"
            head = self.chain_fixture(root, counter)
            with mock.patch.dict(os.environ, {BROKEN: "1"}):
                failed = lean_verification.verify_project(root, head)
            self.assertFalse(failed["passed"])
            self.assertEqual(counter.read_text(encoding="utf-8"), "first\n")
            first = self.records(root)[0]
            self.assertEqual([row["result"] for row in first["steps"]], ["pass", "pass", "fail", "not-run"])
            self.assertEqual(first["members"], {})
            self.assertIs(first["resumed"], False)

            resumed = lean_verification.verify_project(root, head, resume=True)
            self.assertTrue(resumed["passed"])
            self.assertTrue(resumed["rerun"])
            # The passed check step was credited; the state step ran again.
            self.assertEqual(counter.read_text(encoding="utf-8"), "first\nlast\n")
            second = self.records(root)[1]
            self.assertIs(second["resumed"], True)
            self.assertEqual([row["result"] for row in second["steps"]], ["pass", "credited", "pass", "pass"])
            self.assertEqual(second["steps"][1]["credited_from"], first["recorded_at"])

            ledger = root / ".project/build/verify-ledger.jsonl"
            rows = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([row["result"] for row in rows], ["fail", "pass"])
            self.assertIs(rows[1]["rerun"], True)
            self.assertEqual(rows[1]["execution"]["credited"], {"1": first["recorded_at"]})

            gap = (root / ".project/review/final-gap-1.md").read_text(encoding="utf-8")
            self.assertIn("Gap verdict: pass", gap)
            self.assertIn("resumed: 1 of 3 check steps credited", gap)
            self.assertIn(f"- Step 2 — passed in the execution recorded at {first['recorded_at']}", gap)

    def test_a_chained_resume_still_credits_the_execution_that_ran_the_step(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            root = Path(tmp)
            counter = Path(outside) / "counter"
            head = self.chain_fixture(root, counter)
            with mock.patch.dict(os.environ, {BROKEN: "1"}):
                lean_verification.verify_project(root, head)
                again = lean_verification.verify_project(root, head, resume=True)
            self.assertFalse(again["passed"])
            lean_verification.verify_project(root, head, resume=True)
            first, second, third = self.records(root)
            self.assertEqual(counter.read_text(encoding="utf-8"), "first\nlast\n")
            self.assertEqual(second["steps"][1]["credited_from"], first["recorded_at"])
            self.assertEqual(third["steps"][1]["credited_from"], first["recorded_at"])
            self.assertEqual([row["result"] for row in third["steps"]], ["pass", "credited", "pass", "pass"])

    def test_a_later_actual_failure_revokes_an_earlier_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            steps = ["cd app", "./api.sh", "./browser.sh"]
            command = " && ".join(steps)
            head, members = "a" * 40, {"web": "b" * 40}

            def record(at, api, browser):
                rows = [{"index": 0, "kind": "state", "result": "pass", "exit_code": 0},
                        {"index": 1, "kind": "check", "result": api},
                        {"index": 2, "kind": "check", "result": browser}]
                return json.dumps({"schema": _common.PROJECT_VERIFY_STEPS_SCHEMA, "command": command,
                                   "head": head, "members": members, "recorded_at": at,
                                   "steps": rows})

            path = root / _common.PROJECT_VERIFY_STEPS_PATH
            path.parent.mkdir(parents=True)
            path.write_text(record("A", "pass", "fail") + "\n", encoding="utf-8")
            self.assertEqual(lean_verification._credited_steps(root, command, head, members, steps), {1: "A"})
            path.write_text(path.read_text(encoding="utf-8") + record("B", "fail", "not-run") + "\n",
                            encoding="utf-8")
            self.assertEqual(lean_verification._credited_steps(root, command, head, members, steps), {})
            path.write_text(path.read_text(encoding="utf-8") + record("C", "credited", "pass") + "\n",
                            encoding="utf-8")
            self.assertEqual(lean_verification._credited_steps(root, command, head, members, steps), {2: "C"})
            # A record whose rows do not match the current steps credits nothing.
            path.write_text(record("D", "pass", "pass").replace('"index": 2', '"index": 1') + "\n",
                            encoding="utf-8")
            self.assertEqual(lean_verification._credited_steps(root, command, head, members, steps), {})

    def test_a_failed_step_record_write_retires_the_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            root = Path(tmp)
            head = self.chain_fixture(root, Path(outside) / "counter")
            with mock.patch.object(lean_verification, "_record_steps", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(OSError, "disk full"):
                    lean_verification.verify_project(root, head)
            # The sidecar is gone, so the next attempt can create it again.
            self.assertTrue(lean_verification.verify_project(root, head)["passed"])

    def test_resume_credits_nothing_at_another_commit(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            root = Path(tmp)
            counter = Path(outside) / "counter"
            head = self.chain_fixture(root, counter)
            with mock.patch.dict(os.environ, {BROKEN: "1"}):
                lean_verification.verify_project(root, head)
            steps = lean_verification.verify_steps(self.records(root)[0]["command"])
            command = self.records(root)[0]["command"]
            self.assertEqual(lean_verification._credited_steps(root, command, head, {}, steps), {1: self.records(root)[0]["recorded_at"]})
            other = "0" * 40
            self.assertEqual(lean_verification._credited_steps(root, command, other, {}, steps), {})
            self.assertEqual(lean_verification._credited_steps(root, command, head, {"web": other}, steps), {})
            self.assertEqual(lean_verification._credited_steps(root, command + " && true", head, {}, steps + ["true"]), {})

    def test_resume_refuses_a_command_that_is_not_a_plain_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            head, _ = self.fixture(root)
            plan = root / ".project/plan/PLAN.md"
            plan.write_bytes(plan.read_text(encoding="utf-8").replace(
                "python3 -m unittest discover", "true; python3 -m unittest discover").encode("utf-8"))
            git(root, "add", ".")
            git(root, "commit", "-qm", "sequenced verify")
            head = git_output(root, "rev-parse", "HEAD")
            with self.assertRaisesRegex(check_handoffs.HandoffError, "plain top-level && chain"):
                lean_verification.verify_project(root, head, resume=True)
            # Without --resume the command runs whole, and no step record is written.
            self.assertTrue(lean_verification.verify_project(root, head)["passed"])
            self.assertFalse((root / _common.PROJECT_VERIFY_STEPS_PATH).exists())

    def test_resume_flag_is_only_for_prepare_final(self):
        with mock.patch.object(sys, "stderr"), self.assertRaises(SystemExit):
            workflow_run.main(["build-evidence", "--repo", "/tmp/none", "--expected-head", "0" * 40, "--resume"])


class MemberProjectVerifyResumeTests(unittest.TestCase):
    fixture = lean_tests.LeanVerificationTests.fixture
    setUp = member_tests.MemberProjectVerifyTests.setUp

    def use_command(self, command):
        plan = self.root / ".project" / "plan" / "PLAN.md"
        text = plan.read_text(encoding="utf-8")
        start = text.index("Project verify:")
        end = text.index("\n", start)
        plan.write_bytes((text[:start] + f"Project verify: {command}" + text[end:]).encode("utf-8"))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "chained member verify")
        self.head = git_output(self.root, "rev-parse", "HEAD")

    def test_member_resume_credits_only_the_same_member_heads(self):
        with tempfile.TemporaryDirectory() as outside:
            counter = Path(outside) / "counter"
            self.use_command(" && ".join(["test -f ../web/lib.py", counted(counter, "member"), host_check()]))
            with mock.patch.dict(os.environ, {BROKEN: "1"}):
                failed = lean_verification.verify_project(self.root, self.head)
            self.assertFalse(failed["passed"])
            record = json.loads((self.root / _common.PROJECT_VERIFY_STEPS_PATH).read_text(encoding="utf-8"))
            self.assertEqual(record["members"], {"web": self.member_tip})
            self.assertIn("stdout", record)

            resumed = lean_verification.verify_project(self.root, self.head, resume=True)
            self.assertTrue(resumed["passed"])
            self.assertEqual(counter.read_text(encoding="utf-8"), "member\n")
            gap = (self.root / ".project/review/final-gap-1.md").read_text(encoding="utf-8")
            self.assertIn("Gap verdict: pass", gap)
            self.assertIn("## Credited steps", gap)

            # A new member tip is a different key: nothing is credited.
            git(self.member, "checkout", "-q", "feature/demo-milestone-001")
            (self.member / "more.py").write_bytes(b"more = True\n")
            git(self.member, "add", "-A")
            git(self.member, "commit", "-q", "-m", "another member landing")
            git(self.member, "checkout", "-q", "main")
            lean_verification.verify_project(self.root, self.head, resume=True)
            self.assertEqual(counter.read_text(encoding="utf-8"), "member\nmember\n")


if __name__ == "__main__":
    unittest.main()
