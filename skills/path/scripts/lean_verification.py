# gsd-path project runtime
"""Reuse complete review evidence without another model review."""

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
sys.dont_write_bytecode = True
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

if __package__:
    from scripts import _common
    from scripts import check_handoffs as contracts
    from scripts import build_state, isolation, program
else:
    import _common
    import check_handoffs as contracts
    import build_state
    import isolation
    import program


def _git(repo, *arguments):
    return subprocess.run(["git", "-C", str(repo), *arguments], capture_output=True,
                          encoding="utf-8", errors="surrogateescape", check=True).stdout.strip()


def _reusable_wave(repo, expected_head):
    contracts._require_state(repo, "ship", "active", ".project")
    if _git(repo, "rev-parse", "HEAD") != expected_head:
        raise contracts.HandoffError("primary HEAD changed")
    intent = contracts._read(repo, ".project/intent/INTENT.md")
    if contracts._line_value(intent, "Lane:") != "quick":
        raise contracts.HandoffError("only a complete quick-lane wave can replace final review")
    plan = contracts._read(repo, ".project/plan/PLAN.md")
    depths, _ = contracts._plan_waves(plan)
    if depths != {1: "full"}:
        raise contracts.HandoffError("reuse requires one independently reviewed full wave")
    candidates = []
    for path in (repo / ".project/review").glob("wave-1.cycle*.md"):
        match = re.fullmatch(r"wave-1\.cycle([1-9]\d*)\.md", path.name)
        if match:
            candidates.append((int(match[1]), path))
    if not candidates:
        raise contracts.HandoffError("full wave review is missing")
    _, path = max(candidates)
    relative = path.relative_to(repo).as_posix()
    text = contracts._read(repo, relative)
    if contracts._line_value(text, "Review scope:") != "final":
        raise contracts.HandoffError("wave reviewer did not assess final scope")
    reviewed = contracts._reviewed_head(text, relative)
    _git(repo, "merge-base", "--is-ancestor", reviewed, expected_head)
    if _git(repo, "show", f"{expected_head}:{relative}") != text.strip():
        raise contracts.HandoffError("wave evidence differs from its committed version")
    bookkeeping = {
        ".project/STATE.md", relative, ".project/build/verify-ledger.jsonl",
        ".project/build/evidence.json", _common.PROJECT_VERIFY_STEPS_PATH,
    }
    changed = set(_git(repo, "diff", "--name-only", reviewed, expected_head).splitlines())
    if changed - bookkeeping:
        raise contracts.HandoffError("product or approved contracts changed after review")
    dirty = isolation.uncommitted_paths(repo)
    current_outputs = bookkeeping | {".project/review/FINAL.md", ".project/review/final-gap-1.md"}
    if dirty - current_outputs:
        raise contracts.HandoffError("review inputs have uncommitted changes")
    wave = contracts.validate_wave_evidence(repo, review=relative)
    criteria = contracts._success_criteria(intent)
    if wave["verdict"] != "pass" or set(wave["owned"]) != set(criteria):
        raise contracts.HandoffError("wave does not prove every success criterion")
    return relative, text, criteria, reviewed


def _surface_name(value, expected):
    """The surface a wave review's Surface field names, without the reviewer's detail.

    Reviewers write the PLAN surface name and often a note after it
    ("count.py CLI — entry `python count.py`, run from the root"). Keep exactly
    the expected name when the field starts with it and the detail is set off by
    a comma, dash, colon, semicolon, or parenthesis; otherwise keep the text before
    the first comma, which FINAL.md validation then compares with the plan.
    """
    named = " ".join(contracts._unquoted(value).split())
    if expected:
        name = " ".join(expected.split())
        rest = named[len(name):] if named.casefold().startswith(name.casefold()) else None
        if rest is not None and (not rest or re.match(r"\s*[,;:(]|\s+[—–-]\s", rest)):
            return expected
    return named.partition(",")[0]


def _final_view(relative, text, criteria, reviewed, head, surfaces=None):
    coverage = contracts._section(text, "Intent coverage")
    headings = list(re.finditer(r"(?m)^### (SC[1-9]\d*) — (.+): pass\s*$", coverage))
    blocks = {}
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(coverage)
        blocks[heading[1]] = coverage[heading.end():end]
    lines = ["# Final Review — reused full wave", "", f"Reviewed HEAD: {head}",
             "Overall verdict: pass", f"Source review: {relative}",
             f"Source commit: {reviewed}", "", "## Success criteria", ""]
    for criterion, title in criteria.items():
        block = blocks[criterion]
        evidence = " ".join(re.findall(r"(?m)^- ✅ (.+)$", block))
        fields = {}
        for field in ("Surface", "Check", "Observed"):
            if f"- **{field}**:" in block:
                fields[field] = contracts._raw_source_field(block, field, relative)
        if "Surface" in fields and not {"Check", "Observed"}.issubset(fields):
            raise contracts.HandoffError(f"{criterion} lacks its recorded surface walkthrough")
        reference = f"{relative} — {criterion}"
        if "Observed" in fields and evidence:
            # The reviewer may cite held-out and judgment ids on the evidence line.
            reference += f"; evidence: {evidence}"
        lines += [f"### {criterion} — {title}", "", "- **Verdict**: met",
                  f"- **Check**: {fields.get('Check', 'none')}",
                  f"- **Observed**: {fields.get('Observed', evidence)}",
                  f"- **Reference**: {reference}",
                  "- **Finding**: none", "- **Fix direction**: none"]
        if "Surface" in fields:
            expected = (surfaces or {}).get(criterion)
            lines.append(f"- **Surface**: {_surface_name(fields['Surface'], expected)}")
        lines.append("")
    return "\n".join(lines)


def _locked_members(repo):
    lock = repo / ".project/build/members.json"
    return json.loads(lock.read_text(encoding="utf-8"))["members"] if lock.is_file() else []


def reuse_final(repo, expected_head):
    """Materialize a final view only when the existing proof still covers it."""
    repo = Path(repo).resolve()
    try:
        # Wave reviews name only the coordinator head, so a member milestone needs its own final review.
        if _locked_members(repo):
            raise contracts.HandoffError("member milestone needs a final review of the member heads")
        relative, text, criteria, reviewed = _reusable_wave(repo, expected_head)
        final = _final_view(relative, text, criteria, reviewed, expected_head,
                            contracts.criterion_surfaces(repo))
        contracts.validate_final(repo, final_text=final)
        destination = repo / ".project/review/FINAL.md"
        if destination.is_symlink():
            raise contracts.HandoffError("FINAL.md must be a real file")
        if destination.exists() and destination.read_text(encoding="utf-8") != final:
            raise contracts.HandoffError("existing final evidence needs explicit reconciliation")
        if not destination.exists():
            _common.atomic_write(destination, final)
        return {"reused": True, "path": str(destination), "source": relative,
                "source_commit": reviewed, "reviewed_head": expected_head}
    except (contracts.HandoffError, subprocess.CalledProcessError, OSError, KeyError) as error:
        return {"reused": False, "reason": str(error)}


def _gap_view(command, head, execution, waves):
    passed = execution["exit_code"] == 0
    members = execution.get("members")
    output = ""
    if members:
        observed = "exact stdout and stderr are in the Output section; member heads are not in the ledger key"
        reference = "project Verify at " + head + " with members " + ", ".join(
            f"{name} {tip}" for name, tip in members.items())
        stdout, stderr = execution["stdout"], execution["stderr"]
        fence = "`" * max([3] + [len(run) + 1 for run in re.findall(r"`+", stdout + "\n" + stderr)])
        stdout_end = "" if not stdout or stdout.endswith("\n") else "\n"
        stderr_end = "" if not stderr or stderr.endswith("\n") else "\n"
        output = f"""

## Output

### stdout

{fence}
{stdout}{stdout_end}{fence}

### stderr

{fence}
{stderr}{stderr_end}{fence}"""
    else:
        members = {}
        observed = "exact stdout and stderr are in the command/commit ledger entry"
        reference = f".project/build/verify-ledger.jsonl — {head}, command above"
    credited = execution.get("credited") or {}
    credit_section = ""
    if execution.get("resumed"):
        steps = verify_steps(command) or []
        checks = sum(1 for step in steps if not state_step(step))
        observed += (f"; resumed: {len(credited)} of {checks} check steps credited from earlier "
                     f"executions at this commit and member heads, recorded in "
                     f"{_common.PROJECT_VERIFY_STEPS_PATH}")
        rows = [f"- Step {int(index) + 1} — passed in the execution recorded at {source}: "
                f"`{steps[int(index)] if int(index) < len(steps) else 'unknown step'}`"
                for index, source in credited.items()]
        credit_section = "\n\n## Credited steps\n\n" + ("\n".join(rows) if rows else "- none")
    return f"""# Gap Review — 1: project Verify

Reviewed HEAD: {head}{"".join(f"{chr(10)}Member reviewed HEAD: {name} {tip}" for name, tip in members.items())}
Gap verdict: {'pass' if passed else 'blocked'}
Risk: project Verify
Waves checked: {', '.join(str(wave) for wave in waves)}

## Checked evidence

- **Check**: `{command}`
- **Observed**: Exit {execution['exit_code']}; {observed}.
- **Reference**: {reference}

## Finding

- **Found**: Project Verify {'passed' if passed else 'failed'} at the reviewed commit.
- **Fix direction**: {'none' if passed else 'Resolve the recorded command failure before shipping.'}{credit_section}{output}
"""


# Bash builtins and reserved words. A step that starts with one runs in the
# chain's own shell and may change what later steps see (directory,
# variables, options, traps, functions), so a resumed execution replays it
# and never credits it. Only an external command, a pure test builtin, or a
# `( )` subshell is a creditable check step.
SHELL_WORDS = frozenset({
    "alias", "bg", "bind", "break", "builtin", "caller", "cd", "command", "compgen", "complete",
    "compopt", "continue", "declare", "dirs", "disown", "enable", "eval", "exec", "exit", "export",
    "fc", "fg", "getopts", "hash", "help", "history", "jobs", "kill", "let", "local", "logout",
    "mapfile", "popd", "printf", "pushd", "pwd", "read", "readarray", "readonly", "return", "set", "shift",
    "shopt", "source", "suspend", "times", "trap", "type", "typeset", "ulimit", "umask", "unalias",
    "unset", "wait", ".",
    "if", "then", "else", "elif", "fi", "case", "esac", "for", "select", "while", "until", "do",
    "done", "in", "function", "time", "{", "}", "!", "[[", "]]", "coproc",
})
PURE_BUILTINS = frozenset({"test", "[", "true", "false", "echo", ":"})
# Expansions that assign in the shell that evaluates them: `${x:=v}`, `${x=v}`
# and arithmetic. Outside a `( )` subshell they change later steps' variables.
_ASSIGNING_EXPANSION = re.compile(r"\$\{[^}]*?=|\(\(")
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\[[^\]]*\])?\+?=")
_FUNCTION_DEFINITION = re.compile(r"^\s*(function\s+\S+|[A-Za-z_][\w.:-]*\s*\(\s*\))")


def verify_steps(command):
    """Split a project Verify into its top-level `&&` steps, or None.

    Only a plain `a && b && c` chain of at least two steps splits: quotes,
    `$( )`, backticks, `${ }` and `( )` groups stay inside one step. Any
    top-level `;`, `|`, `||`, `&`, newline, heredoc, comment or `[[` returns
    None, and the command then runs whole, exactly as written.
    """
    steps, start, stack, index = [], 0, [], 0
    length = len(command)
    word_start = True
    while index < length:
        char = command[index]
        top = stack[-1] if stack else None
        pair = command[index:index + 2]
        if top == "'":
            if char == "'":
                stack.pop()
            index += 1
            word_start = False
            continue
        if top == "`":
            if char == "\\":
                index += 2
            else:
                if char == "`":
                    stack.pop()
                index += 1
            word_start = False
            continue
        if char == "\\":
            index += 2
            word_start = False
            continue
        if top == '"':
            if char == '"':
                stack.pop()
            elif pair in ("$(", "${"):
                stack.append(pair[1])
                index += 1
            elif char == "`":
                stack.append("`")
            index += 1
            word_start = False
            continue
        if word_start and (char == "#" or pair == "[["):
            return None
        if pair == "<<":
            return None
        if char == "'":
            stack.append("'")
        elif char == '"':
            stack.append('"')
        elif char == "`":
            stack.append("`")
        elif pair in ("$(", "${"):
            stack.append(pair[1])
            index += 2
            word_start = pair == "$("
            continue
        elif char == "(":
            stack.append("(")
        elif char == ")":
            if top != "(":
                return None
            stack.pop()
        elif char == "}" and top == "{":
            stack.pop()
        elif not stack:
            if pair == "&&":
                # Only Bash's own separators: other whitespace is part of a word.
                steps.append(command[start:index].strip(" \t"))
                index += 2
                start = index
                word_start = True
                continue
            redirect = char == "&" and (
                (index > 0 and command[index - 1] in "<>") or command[index + 1:index + 2] == ">")
            if char in ";|&\n\r" and not redirect:
                return None
        word_start = char.isspace() or char in ";&|()"
        index += 1
    if stack:
        return None
    steps.append(command[start:].strip(" \t"))
    if len(steps) < 2 or any(not step for step in steps):
        return None
    return steps


def state_step(step):
    """True unless the step provably leaves the chain's shell unchanged."""
    if step.startswith("(") and not step.startswith("(("):
        return False
    if _ASSIGNING_EXPANSION.search(step):
        return True
    try:
        words = shlex.split(step, posix=True)
    except ValueError:
        return True
    while words and _ASSIGNMENT.match(words[0]):
        words.pop(0)
    if not words:
        return True
    if words[0] in PURE_BUILTINS:
        return False
    return words[0] in SHELL_WORDS or bool(_FUNCTION_DEFINITION.match(step))


def creditable_chain(steps):
    """A chain that defines a function may change any later step's meaning: credit nothing."""
    return not any(_FUNCTION_DEFINITION.match(step) for step in steps)


def _steps_path(repo):
    path = repo.joinpath(*PurePosixPath(_common.PROJECT_VERIFY_STEPS_PATH).parts)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise contracts.HandoffError(f"project Verify step record is not a regular file: {path}")
    return path


def _step_records(repo):
    path = _steps_path(repo)
    if not path.exists():
        return []
    try:
        return _common.parse_project_verify_steps(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise contracts.HandoffError(str(error)) from error


def _credited_steps(repo, command, head, members, steps):
    """Check steps whose latest actual run, at this command, commit and member heads, passed.

    A later actual failure revokes an earlier pass; a credit is never
    re-credited, so every credited step points at the execution whose output
    proves it.
    """
    if not creditable_chain(steps):
        return {}
    kinds = ["state" if state_step(step) else "check" for step in steps]
    latest = {}
    for record in _step_records(repo):
        rows = record["steps"]
        if (record.get("command") != command or record.get("head") != head
                or record.get("members") != members
                or [row.get("index") for row in rows] != list(range(len(steps)))
                or [row.get("kind") for row in rows] != kinds):
            continue
        for row in rows:
            if row["kind"] == "check" and row.get("result") in ("pass", "fail"):
                latest[row["index"]] = (row["result"], record["recorded_at"])
    return {index: source for index, (result, source) in latest.items() if result == "pass"}


def _step_script(steps, credited, log):
    """The chain itself, with a status marker after each step that is not its last.

    Steps keep their own text and their place in one `&&` list, so errexit,
    ERR traps, `cd` and `export` behave exactly as in the original command.
    The original last step stays the list's last operand; its result is the
    process exit status. Each marker ends with the current `$_`, which keeps
    `$_` as the previous step left it.
    """
    marker = shlex.quote(log)
    parts = []
    for index, step in enumerate(steps):
        if index in credited:
            continue
        parts.append(step)
        if index < len(steps) - 1:
            # The marker's last argument is the current `$_`, so the next step
            # still sees the previous step's last argument there.
            parts.append(f"printf '%s\\n%.0s' {index} \"$_\" >> {marker}")
    return " && ".join(parts) if parts else ":"


def _step_results(steps, credited, log_text, exit_code):
    passed = {int(line) for line in log_text.splitlines() if line.strip().isdigit()}
    results, ended = [], False
    last = len(steps) - 1
    for index, step in enumerate(steps):
        kind = "state" if state_step(step) else "check"
        if index in credited:
            results.append({"index": index, "kind": kind, "result": "credited",
                            "credited_from": credited[index]})
        elif ended:
            results.append({"index": index, "kind": kind, "result": "not-run"})
        elif index in passed or (index == last and exit_code == 0):
            results.append({"index": index, "kind": kind, "exit_code": 0, "result": "pass"})
        elif exit_code != 0:
            results.append({"index": index, "kind": kind, "exit_code": exit_code, "result": "fail"})
            ended = True
        else:
            # The shell ended with status 0 before this step (an `exit 0` in an
            # earlier step): the chain passes as written, but this step never ran.
            results.append({"index": index, "kind": kind, "result": "not-run"})
            ended = True
    return results


def _run_steps(command, steps, credited, cwd):
    descriptor, log = tempfile.mkstemp(prefix="gsd-path-verify-steps-", suffix=".log")
    os.close(descriptor)
    try:
        completed = subprocess.run(_common.bash_argv(_step_script(steps, credited, Path(log).as_posix())),
                                   cwd=cwd, encoding="utf-8", errors="replace", capture_output=True)
        log_text = Path(log).read_text(encoding="utf-8", errors="replace")
    finally:
        Path(log).unlink(missing_ok=True)
    return completed, _step_results(steps, credited, log_text, completed.returncode)


def _require_step_record(repo):
    """Refuse an unusable step record before a long command runs, not after."""
    ignore_error = _common.project_ignore_error(repo)
    if ignore_error:
        raise contracts.HandoffError(ignore_error)
    _step_records(repo)


def _record_steps(repo, command, head, members, results, execution, resumed):
    _require_step_record(repo)
    path = _steps_path(repo)
    record = {
        "schema": _common.PROJECT_VERIFY_STEPS_SCHEMA,
        "command": command,
        "head": head,
        "members": members,
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
        "resumed": resumed,
        "exit_code": execution["exit_code"],
        "steps": results,
        "stdout": execution["stdout"],
        "stderr": execution["stderr"],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = path.read_text(encoding="utf-8") if path.exists() else ""
    _common.atomic_write(path, previous + json.dumps(record, sort_keys=True) + "\n")
    return record


def _require_ship_inputs(repo, expected_head):
    contracts._require_state(repo, "ship", "active", ".project")
    isolation.require_no_member_rebase(repo, "")
    if _git(repo, "rev-parse", "HEAD") != expected_head:
        raise contracts.HandoffError("primary HEAD changed")
    try:
        program.gate(repo, "ship")
    except program.Error as error:
        raise contracts.HandoffError(str(error)) from error
    isolation.prune_host_scratch(repo / ".project")
    # Ignored, untracked entries (.DS_Store) never ship, so they are not artifacts.
    visible = _common.git_visible_entries(repo / ".project")
    unexpected = sorted(path.name for path in (repo / ".project").iterdir()
                        if path.name not in isolation.PROJECT_ENTRIES and path.name in visible)
    if unexpected:
        raise contracts.HandoffError("unsupported .project artifacts: " + ", ".join(unexpected))
    dirty = isolation.uncommitted_paths(repo)
    outputs = {".project/STATE.md", ".project/build/verify-ledger.jsonl",
               ".project/build/evidence.json", _common.PROJECT_VERIFY_STEPS_PATH}
    adoption_path = isolation.REBASE_ADOPTION_PATH
    if adoption_path in dirty:
        build_state.verify_landed_tasks(str(repo), ".project", expected_head)
        outputs.add(adoption_path)
    # A member rebase receipt is always committed by its helper and must still prove.
    isolation.validate_member_rebase(repo, ".project")
    if any(path not in outputs and not path.startswith(".project/review/") for path in dirty):
        raise contracts.HandoffError("verification inputs have uncommitted changes")


def _retire_execution(repo, head, execution):
    worktree = Path(execution["worktree"])
    if worktree.exists():
        isolation.clean_verify(repo, worktree, head, execution["branch"])
    isolation.retire(repo, worktree, execution["branch"], force=False)


def verify_project(repo, expected_head, *, rerun: bool = False, resume: bool = False):
    """Execute project Verify in isolation, retaining output for retry reuse.

    With ``rerun`` (the owner's explicit ``prepare-final --rerun`` after a
    host-caused failure diagnosed through the forensics contract), a recorded
    execution at the same command and commit is retired and the command runs
    again, appending a second ledger entry; the failed entry stays as history.

    A command that is a plain top-level ``&&`` chain runs step by step in one
    shell, and each execution appends its step results and output to
    PROJECT_VERIFY_STEPS_PATH. ``resume`` (the owner's ``prepare-final
    --resume``) is a rerun that skips every check step an earlier execution
    passed at the same command, commit and member heads; shell-state steps
    (``cd``, ``export``, ``unset`` ...) always run again.
    """
    repo = Path(repo).resolve()
    _require_ship_inputs(repo, expected_head)
    plan = contracts._read(repo, ".project/plan/PLAN.md")
    command = contracts._line_value(plan, "Project verify:")
    _, waves = contracts._plan_waves(plan)
    steps = verify_steps(command)
    if resume and steps is None:
        raise contracts.HandoffError(
            "--resume needs a project Verify that is a plain top-level && chain; use --rerun")
    rerun = rerun or resume
    # Member heads are not in the ledger key, so a member milestone always runs again.
    members = _locked_members(repo)
    if members:
        isolation.check_member_verify_collision(members, "project-verify")
    entry = None if members else build_state.verify_lookup(str(repo), command, expected_head)["entry"]
    relative = ".project/review/final-gap-1.md"
    destination = repo / relative
    if destination.is_symlink():
        raise contracts.HandoffError("project verification evidence must be a real file")
    execution = entry.get("execution") if entry else None
    if entry and execution is None:
        raise contracts.HandoffError("recorded verification lacks output; preserve and reconcile its evidence")
    if execution is not None:
        for journal in isolation.collect_artifact_recoveries(repo):
            if (journal["source_worktree"] == execution["worktree"]
                    and journal["branch"] == execution["branch"]
                    and journal["base"] == expected_head
                    and journal["source"] == relative
                    and journal["destination"] == relative):
                isolation.collect_artifact(
                    repo, Path(execution["worktree"]), expected_head, execution["branch"],
                    relative, relative, journal["expected_destination"],
                )
        _retire_execution(repo, expected_head, execution)
        if not rerun:
            view = _gap_view(command, expected_head, execution, waves)
            if not destination.exists() or destination.read_text(encoding="utf-8") != view:
                _common.atomic_write(destination, view)
            return {"passed": entry["result"] == "pass", "reused": True,
                    "path": str(destination), "execution": execution}
    # Hash after any prior execution's recovery: a rerun's old-collection
    # recovery can rewrite the gap view, and the fresh collection must expect
    # the file as it stands now, not before the recovery (#454).
    expected_destination = hashlib.sha256(destination.read_bytes()).hexdigest() if destination.exists() else None
    sidecar = isolation.isolate_verify(repo, expected_head, "project-verify")
    worktree = Path(sidecar["worktree"])
    try:
        sidecars = isolation.isolate_member_verify(repo, worktree) if members else None
    except BaseException:
        isolation.retire(repo, worktree, sidecar["branch"], force=False)
        raise
    member_heads = {name: record["tip"] for name, record in sidecars.items()} if sidecars else {}
    try:
        try:
            if steps is not None:
                _require_step_record(repo)
            credited = (_credited_steps(repo, command, expected_head, member_heads, steps)
                        if resume else {})
            if steps is None:
                completed = subprocess.run(_common.bash_argv(command), cwd=worktree,
                                           encoding="utf-8", errors="replace", capture_output=True)
            else:
                completed, results = _run_steps(command, steps, credited, worktree)
            if sidecars:
                isolation.check_member_verify(sidecars)
        finally:
            if sidecars:
                isolation.retire_member_verify(sidecars)
    except BaseException:
        isolation.clean_verify(repo, worktree, expected_head, sidecar["branch"])
        isolation.retire(repo, worktree, sidecar["branch"], force=False)
        raise
    execution = {"exit_code": completed.returncode, "stdout": completed.stdout,
                 "stderr": completed.stderr, "worktree": str(worktree), "branch": sidecar["branch"]}
    passed = completed.returncode == 0
    if steps is not None:
        try:
            record = _record_steps(repo, command, expected_head, member_heads, results, execution, resume)
        except BaseException:
            isolation.clean_verify(repo, worktree, expected_head, sidecar["branch"])
            isolation.retire(repo, worktree, sidecar["branch"], force=False)
            raise
        execution["steps_recorded_at"] = record["recorded_at"]
        if resume:
            execution["resumed"] = True
            execution["credited"] = {str(index): source for index, source in sorted(credited.items())}
    if members:
        execution["members"] = member_heads
    else:
        build_state.verify_record(str(repo), command, expected_head,
                                  "pass" if passed else "fail", execution=execution,
                                  rerun=rerun)
    isolation.clean_verify(repo, worktree, expected_head, sidecar["branch"])
    _common.atomic_write(worktree / relative, _gap_view(command, expected_head, execution, waves))
    collection = isolation.collect_artifact(repo, worktree, expected_head, sidecar["branch"],
                                            relative, relative, expected_destination)
    isolation.retire(repo, worktree, sidecar["branch"], force=False)
    return {"passed": passed, "reused": False, "path": str(destination),
            "execution": execution, "collection": collection,
            **({"rerun": True} if rerun else {})}


def _lane_final(repo, expected_head):
    """ADR 0006: generate FINAL.md and gap views for an open PR fix lane round, or fall back."""
    if __package__:
        from scripts import pr_fix_lane
    else:
        import pr_fix_lane
    record = pr_fix_lane.lane_round(repo)
    if record is None or record.get("stage") not in {"opened", "viewed"}:
        return None
    try:
        result = pr_fix_lane.views(repo, expected_head)
    except (pr_fix_lane.LaneError, contracts.HandoffError, build_state.BuildStateError) as error:
        # The lane tasks are ordinary tasks: the ordinary final review re-reviews them, and a
        # blocked final continues on the ordinary patch route (the delta waves become history).
        kind = getattr(error, "kind", "content")
        pr_fix_lane.fall_back(repo, str(error), kind)
        return {"reused": False, "lane": "fallback", "kind": kind, "reason": f"PR fix lane fell back: {error}"}
    return {"reused": True, "lane": "views", "path": str(repo / ".project/review/FINAL.md"),
            "reviewed_head": expected_head, "source": result["provenance"]}


def prepare_final(repo, expected_head, *, rerun: bool = False, resume: bool = False):
    verification = verify_project(repo, expected_head, rerun=rerun, resume=resume)
    if not verification["passed"]:
        return {"status": "blocked", "verification": verification,
                "reason": "project Verify failed; use its recorded output"}
    lane = _lane_final(Path(repo), expected_head)
    if lane is not None:
        return {"status": "complete", "verification": verification, "final": lane,
                "next": "final-gate" if lane["reused"] else "review-final"}
    final = reuse_final(repo, expected_head)
    if not _locked_members(Path(repo)) and not final["reused"] and (Path(repo) / ".project/review/FINAL.md").exists():
        try:
            valid = contracts.validate_final(Path(repo))
            if valid["verdict"] == "pass":
                final = {"reused": True, "path": str(Path(repo) / ".project/review/FINAL.md"),
                         "reviewed_head": expected_head, "source": "existing final review"}
        except contracts.HandoffError:
            pass
    return {"status": "complete", "verification": verification, "final": final,
            "next": "final-gate" if final["reused"] else "review-final"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--rerun", action="store_true",
                        help="re-execute project Verify at the same head after a host-caused "
                             "failure, appending a new ledger entry")
    parser.add_argument("--resume", action="store_true",
                        help="like --rerun, but skip every check step an earlier execution passed "
                             "at the same command, commit and member heads")
    args = parser.parse_args(argv)
    try:
        result = prepare_final(args.repo.resolve(), args.expected_head, rerun=args.rerun,
                               resume=args.resume)
    except (contracts.HandoffError, isolation.IsolationError, build_state.BuildStateError,
            OSError, subprocess.CalledProcessError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "complete" else 1


if __name__ == "__main__":
    from _common import cli_receipt

    raise SystemExit(cli_receipt(main))
