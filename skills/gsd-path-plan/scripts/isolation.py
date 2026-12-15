#!/usr/bin/env python3
# gsd-path project runtime
"""Named checkouts for task isolation, verify sidecars, and task landing.

The orchestrator calls this helper instead of inventing git worktree, commit,
or cherry-pick commands. Every checkout this module creates is a named branch;
it never detaches HEAD.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import shlex
import shutil
import os
import re
import stat
import subprocess
import sys
from datetime import datetime, timezone

# Runtime helpers must not modify their immutable installation.
sys.dont_write_bytecode = True
import tempfile
from pathlib import Path, PurePosixPath
from typing import Dict, Iterator, List, Mapping, Optional, Sequence, Set, Tuple

if __package__:
    from .pipeline_git import (
        attest_commit_body,
        attest_commit_subject,
        is_bound_branch,
        ship_commit_body,
        ship_subject,
        task_commit_body,
        task_commit_subject,
    )
    from . import _common
    from . import worktree_paths
else:
    try:
        from pipeline_git import (
            attest_commit_body,
            attest_commit_subject,
            is_bound_branch,
            ship_commit_body,
            ship_subject,
            task_commit_body,
            task_commit_subject,
        )
        import _common
        import worktree_paths
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts.pipeline_git import (
            attest_commit_body,
            attest_commit_subject,
            is_bound_branch,
            ship_commit_body,
            ship_subject,
            task_commit_body,
            task_commit_subject,
        )
        from scripts import _common
        from scripts import worktree_paths


TASK_BRANCH_PREFIX = "chore/task-"
TASK_AUTHORIZATION_PREFIX = "refs/gsd-path/task-authorizations/"
VERIFY_BRANCH_PREFIX = "chore/verify-"
LEGACY_VERIFY_BRANCH_PREFIX = "gsd-path-verify/"
DISCUSSION_PATHS = frozenset(
    {".project/discuss/DIALOGUE.md", ".project/discuss/ANSWERS.md"}
)
VERIFY_LEDGER_PATH = _common.VERIFY_LEDGER_PATH
# recover verdicts that count as a landed task
LANDED_VERDICTS = frozenset({"recovered", "attested"})
# The withdrawn-tombstone citation rule is shared through _common (#483).
withdrawn_citations = _common.withdrawn_citations
# Orchestrator bookkeeping that may stay uncommitted in the primary while a
# parallel task lands; the next `.project` checkpoint commits it.
BOOKKEEPING_PATHS = DISCUSSION_PATHS | {
    VERIFY_LEDGER_PATH, _common.PROJECT_VERIFY_STEPS_PATH, ".project/config.json", ".project/model-policy.json",
}
# Bookkeeping path prefixes: pipeline records plus the guard's own install
# artifacts. git_guard and the post-adoption proof share this one definition.
BOOKKEEPING_PREFIXES = (
    ".project/",
    ".gsd-path/",
    ".claude/settings.json",
    ".codex/hooks.json",
    ".cursor/hooks.json",
)
TASK_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]*$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
FIELD_PATTERN = _common.FIELD_PATTERN
INLINE_LIST_PATTERN = _common.INLINE_LIST_PATTERN
LIST_ITEM_PATTERN = _common.LIST_ITEM_PATTERN
COLLECT_JOURNAL_SCHEMA = "gsd-path/collect-artifact/v1"
NULL_SHA = "0" * 40
RETIRE_HINT = (
    " A stale isolate or sidecar from an earlier attempt may be there; retire it first:"
    " `python3 -B <absolute isolation.py> retire --repo <absolute primary>"
    " --worktree <path> --branch <branch> --force` (retire --force exists for exactly"
    " this; a stale review sidecar must be hash-compared against its archived copy"
    " before retiring)"
)


class IsolationError(RuntimeError):
    """Raised when isolation, landing, or retirement cannot proceed."""


# The dispatch ledger imports isolation; a CLI run must share this module and
# its IsolationError instead of loading a second copy.
if __name__ == "__main__":
    sys.modules.setdefault("isolation", sys.modules[__name__])


class RemovalError(IsolationError):
    """Raised when the removal of a sidecar worktree fails."""


run_git = _common.run_git


def git_output(repo: Path, *arguments: str) -> str:
    result = run_git(repo, *arguments)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip() or "git command failed"
        raise IsolationError(detail)
    return result.stdout.strip()


def require_directory(path: Path, label: str) -> Path:
    resolved = path.resolve()
    if not resolved.is_dir():
        raise IsolationError(f"{label} is not a directory: {resolved}")
    return resolved


def require_attached(repo: Path) -> str:
    branch = git_output(repo, "branch", "--show-current")
    if not branch:
        raise IsolationError(f"HEAD is detached in {repo}; expected a named branch")
    return branch


def require_bound(repo: Path) -> str:
    branch = require_attached(repo)
    if not is_bound_branch(branch):
        raise IsolationError(
            f"primary branch must be canonical feature/milestone-00n, found {branch}"
        )
    return branch


def require_commit(repo: Path, value: str) -> str:
    result = run_git(repo, "rev-parse", "--verify", "--quiet", f"{value}^{{commit}}")
    if result.returncode != 0:
        raise IsolationError(f"does not resolve to a commit: {value}")
    return result.stdout.strip()


def require_full_sha(value: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        raise IsolationError(
            f"base must be a full 40-character SHA: {value}; "
            "resolve a ref or a short SHA with git rev-parse first"
        )
    return value


def current_sha(repo: Path) -> str:
    return git_output(repo, "rev-parse", "HEAD")


def worktree_root(repo: Path) -> Path:
    return Path(git_output(repo, "rev-parse", "--show-toplevel")).resolve()


def common_git_dir(repo: Path) -> Path:
    raw = Path(git_output(repo, "rev-parse", "--git-common-dir"))
    if raw.is_absolute():
        return raw.resolve()
    return (repo / raw).resolve()


def sidecar_root(primary: Path, kind: str, name: str, *, pin: bool = False) -> Path:
    # Recovery resolves the same placements per task; each resolution lists
    # every worktree. Within one read-only run the answer cannot change, so
    # the entrypoint-cleared memo answers repeats (#469).
    key = ("sidecar-root", str(primary), kind, name)
    run_active = ("head-sha", str(primary)) in _RECOVERY_MEMO
    try:
        if run_active and not pin and key in _RECOVERY_MEMO:
            return _RECOVERY_MEMO[key]  # type: ignore[return-value]
        resolved = worktree_paths.worktree_path(
            primary, kind, _common.branch_slug(name) if kind in {"task", "verify"} else name, pin=pin)
        if run_active and not pin:
            # Only a read-only recovery run memoizes; pinning writes a
            # placement receipt and must always run for real (#469).
            _RECOVERY_MEMO[key] = resolved
        return resolved
    except (ValueError, OSError) as error:
        raise IsolationError(str(error)) from error


def release_workspace_quietly(primary: Path) -> None:
    """Best-effort placement hygiene after a sidecar retires; never blocks landing."""
    with contextlib.suppress(ValueError, OSError):
        worktree_paths.release_workspace(primary)


def validate_task_id(task_id: str) -> str:
    if not TASK_ID_RE.fullmatch(task_id):
        raise IsolationError(f"invalid task id: {task_id}")
    return task_id


def validate_name(name: str, label: str) -> str:
    if not NAME_RE.fullmatch(name):
        raise IsolationError(f"invalid {label}: {name}")
    return name


def task_branch_name(task_id: str) -> str:
    return f"{TASK_BRANCH_PREFIX}{_common.branch_slug(validate_task_id(task_id))}"


def member_task_branch_name(project: str, task_id: str) -> str:
    return TASK_BRANCH_PREFIX + _common.branch_slug(project + "-" + validate_task_id(task_id))


def task_authorization_ref(task_id: str) -> str:
    return f"{TASK_AUTHORIZATION_PREFIX}{validate_task_id(task_id)}"


def _delete_task_authorization(primary: Path, branch: str) -> None:
    if branch.startswith(TASK_BRANCH_PREFIX):
        slug = branch.removeprefix(TASK_BRANCH_PREFIX)
        refs = git_output(primary, "for-each-ref", "--format=%(refname)",
                          TASK_AUTHORIZATION_PREFIX + "*").splitlines()
        matches = [ref for ref in refs
                   if _common.branch_slug(ref.removeprefix(TASK_AUTHORIZATION_PREFIX)) == slug]
        if len(matches) > 1:
            raise IsolationError("task branch has ambiguous authorizations")
        if not matches:
            return
        deleted = run_git(primary, "update-ref", "-d", matches[0])
        if deleted.returncode != 0:
            detail = deleted.stderr.strip() or deleted.stdout.strip()
            raise IsolationError(
                detail or f"could not clear task authorization for {slug}"
            )


def authorized_task_worktree(worktree: Path, bound_branch: str) -> bool:
    try:
        worktree = require_directory(worktree, "task worktree")
        branch = require_attached(worktree)
        if not branch.startswith(TASK_BRANCH_PREFIX):
            return False
        task_id = validate_task_id(branch.removeprefix(TASK_BRANCH_PREFIX))
        records = _registered_worktrees(worktree)
        primary_matches = [
            path
            for path, record_branch in records.items()
            if record_branch == f"refs/heads/{bound_branch}"
        ]
        if len(primary_matches) != 1:
            return False
        primary = primary_matches[0]
        if (
            worktree != sidecar_root(primary, "task", task_id).resolve()
            or common_git_dir(worktree) != common_git_dir(primary)
        ):
            return False
        head = current_sha(worktree)
        matches = []
        tasks_dir = worktree / ".project" / "tasks"
        if tasks_dir.is_symlink() or tasks_dir.resolve() != tasks_dir:
            return False
        for task_path in tasks_dir.glob("*.md") if tasks_dir.is_dir() else ():
            if task_path.is_symlink() or not task_path.is_file():
                return False
            fields, error = task_frontmatter(task_path.read_text(encoding="utf-8"))
            if error is None and fields is not None:
                candidate = fields.get("id")
                if (isinstance(candidate, str) and TASK_ID_RE.fullmatch(candidate)
                        and _common.branch_slug(candidate) == task_id):
                    matches.append(fields)
        if len(matches) != 1:
            return False
        fields = matches[0]
        authorization = run_git(
            worktree, "rev-parse", "--verify", task_authorization_ref(str(fields["id"]))
        )
        if authorization.returncode != 0 or authorization.stdout.strip() != head:
            return False
        agent = fields.get("agent")
        return (
            fields.get("status") == "in-progress"
            and fields.get("base") == head
            and fields.get("task_branch") == branch
            and Path(str(fields.get("worktree", ""))).resolve() == worktree
            and isinstance(agent, str)
            and agent not in {"", "null"}
        )
    except (IsolationError, OSError, UnicodeError):
        return False


def verify_branch_name(name: str) -> str:
    return f"{VERIFY_BRANCH_PREFIX}{_common.branch_slug(validate_name(name, 'verify name'))}"


def relative_posix(path: str) -> str:
    if os.name == "nt":
        # A native Windows relative path; backslash cannot occur in a name there.
        path = path.replace("\\", "/")
    parsed = PurePosixPath(path)
    if parsed.is_absolute() or ".." in parsed.parts:
        raise IsolationError(f"path must be relative without '..': {path}")
    return parsed.as_posix()


def _real_file(root: Path, relative: str, label: str) -> Path:
    normalized = relative_posix(relative)
    if normalized in {"", "."}:
        raise IsolationError(f"{label} must name a file")
    path = root / normalized
    if not path.is_file() or path.is_symlink():
        raise IsolationError(f"{label} is not a real file: {normalized}")
    try:
        path.resolve().relative_to(root)
    except ValueError as error:
        raise IsolationError(f"{label} escapes its worktree: {normalized}") from error
    return path


def _safe_destination(root: Path, relative: str) -> Path:
    normalized = relative_posix(relative)
    if normalized in {"", "."} or not normalized.startswith(".project/"):
        raise IsolationError("artifact destination must be a file under .project/")
    current = root
    parts = PurePosixPath(normalized).parts
    for part in parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise IsolationError(f"artifact destination has a symlink parent: {normalized}")
    destination = root / normalized
    if destination.is_symlink() or (destination.exists() and not destination.is_file()):
        raise IsolationError(f"artifact destination is not a real file: {normalized}")
    return destination


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _collect_journal_path(primary: Path, request: Dict[str, object]) -> Path:
    key = hashlib.sha256(
        json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return common_git_dir(primary) / "gsd-path" / "collect-artifact" / f"{key}.json"


def _write_collect_journal(path: Path, payload: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_name: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".collect-artifact-",
            delete=False,
        ) as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
            temporary_name = handle.name
        os.replace(temporary_name, path)
        temporary_name = None
    finally:
        if temporary_name:
            Path(temporary_name).unlink(missing_ok=True)


def _read_collect_journal(path: Path) -> Dict[str, object]:
    if path.is_symlink() or not path.is_file():
        raise IsolationError(f"artifact collection journal is not a real file: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise IsolationError(f"artifact collection journal is unreadable: {path}") from error
    if not isinstance(payload, dict):
        raise IsolationError("artifact collection journal must contain an object")
    return payload


def _valid_expected_destination(value: object) -> bool:
    """None, the literal ``base``, or the SHA-256 of an existing destination."""
    return value is None or value == "base" or bool(
        isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
    )


def _validated_collect_journal(
    primary: Path,
    path: Path,
    *,
    allow_complete_from_other_worktree: bool = False,
) -> Dict[str, object]:
    journal = _read_collect_journal(path)
    request_fields = {
        "schema",
        "primary_worktree",
        "source_worktree",
        "base",
        "branch",
        "source",
        "destination",
        "expected_destination",
    }
    expected_fields = request_fields | {
        "bytes", "previous_sha256", "replaced", "sha256", "stage",
    } | ({"publication_head"} & set(journal))  # only a late wave panel records its publication HEAD
    if set(journal) != expected_fields:
        raise IsolationError("artifact collection journal has invalid fields")
    if journal.get("schema") != COLLECT_JOURNAL_SCHEMA:
        raise IsolationError("artifact collection journal has invalid schema")
    string_fields = request_fields - {"schema", "expected_destination"}
    if any(not isinstance(journal.get(field), str) for field in string_fields):
        raise IsolationError("artifact collection journal has invalid request fields")
    try:
        require_full_sha(str(journal["base"]))
        if "publication_head" in journal:
            require_full_sha(str(journal["publication_head"]))
        relative_posix(str(journal["source"]))
        relative_posix(str(journal["destination"]))
    except IsolationError as error:
        raise IsolationError(
            f"artifact collection journal has an invalid request: {error}"
        ) from error
    if not Path(str(journal["primary_worktree"])).is_absolute():
        raise IsolationError("artifact collection primary worktree must be absolute")
    source_worktree = Path(str(journal["source_worktree"]))
    if not source_worktree.is_absolute():
        raise IsolationError("artifact collection source worktree must be absolute")
    branch = str(journal["branch"])
    # A finished record from before conventional branch names is inert history.
    legacy_complete = (
        journal.get("stage") == "complete" and branch.startswith(LEGACY_VERIFY_BRANCH_PREFIX)
    )
    if not branch.startswith(VERIFY_BRANCH_PREFIX) and not legacy_complete:
        raise IsolationError("artifact collection journal has an invalid verify branch")
    if journal.get("stage") not in {"prepared", "collected", "complete"}:
        raise IsolationError("artifact collection journal has an invalid stage")
    count = journal.get("bytes")
    if not isinstance(count, int) or isinstance(count, bool):
        raise IsolationError("artifact collection journal has invalid byte count")
    if not isinstance(journal.get("replaced"), bool):
        raise IsolationError("artifact collection journal has invalid replacement state")
    if not re.fullmatch(r"[0-9a-f]{64}", str(journal.get("sha256", ""))):
        raise IsolationError("artifact collection journal has invalid content hash")
    previous = journal.get("previous_sha256")
    if previous is not None and not re.fullmatch(r"[0-9a-f]{64}", str(previous)):
        raise IsolationError("artifact collection journal has invalid previous hash")
    # A finished record written before the request was validated is inert history.
    if not _valid_expected_destination(journal.get("expected_destination")) and journal.get(
        "stage"
    ) != "complete":
        raise IsolationError("artifact collection journal has invalid expected destination")
    if journal.get("primary_worktree") != str(primary) and not (
        allow_complete_from_other_worktree and journal["stage"] == "complete"
    ):
        raise IsolationError("artifact collection journal belongs to another worktree")
    return journal


def collect_artifact_recoveries(primary: Path) -> list[Dict[str, object]]:
    """Return validated incomplete artifact collection transactions."""
    primary = require_directory(primary, "primary worktree")
    root = common_git_dir(primary) / "gsd-path" / "collect-artifact"
    if not root.exists() and not root.is_symlink():
        return []
    if root.is_symlink() or not root.is_dir():
        raise IsolationError(f"artifact collection journal root is unsafe: {root}")
    recoveries = []
    for path in sorted(root.iterdir()):
        if path.suffix != ".json" or path.is_symlink() or not path.is_file():
            raise IsolationError(f"artifact collection journal entry is unsafe: {path}")
        journal = _validated_collect_journal(
            primary, path, allow_complete_from_other_worktree=True
        )
        if journal["stage"] != "complete":
            recoveries.append({**journal, "journal": str(path)})
    return recoveries


def _git_file(repo: Path, revision: str, path: str) -> bytes:
    git_path = PurePosixPath(path.replace("\\", "/")).as_posix()
    result = subprocess.run(
        ("git", "-C", str(repo), "show", f"{revision}:{git_path}"),
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise IsolationError(f"file is missing at {revision}: {path}")
    return result.stdout


def _registered_worktrees(primary: Path) -> Dict[Path, Optional[str]]:
    result = run_git(primary, "worktree", "list", "--porcelain")
    if result.returncode != 0:
        raise IsolationError(
            (result.stderr or result.stdout).strip() or "could not list worktrees"
        )
    records: Dict[Path, Optional[str]] = {}
    for block in result.stdout.strip().split("\n\n"):
        fields = block.splitlines()
        if not fields or not fields[0].startswith("worktree "):
            continue
        path = Path(fields[0].removeprefix("worktree ")).resolve()
        branch = next(
            (
                line.removeprefix("branch ")
                for line in fields[1:]
                if line.startswith("branch ")
            ),
            None,
        )
        records[path] = branch
    return records


def _same_directory(path: Path, expected: os.stat_result) -> bool:
    try:
        current = path.lstat()
    except OSError:
        return False
    return stat.S_ISDIR(current.st_mode) and os.path.samestat(current, expected)


def _long_path(absolute: str) -> str:
    if absolute.startswith("\\\\?\\"):
        return absolute
    if absolute.startswith("\\\\"):
        return "\\\\?\\UNC\\" + absolute[2:]
    return "\\\\?\\" + absolute


def _is_link_like(status: os.stat_result) -> bool:
    """A symlink, or on Windows any name-surrogate reparse point such as a junction.

    Path.is_symlink() is false for a junction, which still redirects the
    path; the reparse name-surrogate bit covers junctions and symlinks on
    every supported Python (3.9+) without os.path.isjunction (3.12+). The
    same classification is used by guard_hook and detect_project.
    """
    return stat.S_ISLNK(status.st_mode) or bool(
        getattr(status, "st_reparse_tag", 0) & 0x20000000  # IO_REPARSE_TAG name surrogate
    )


def _tracked_symlinks(tree: Path, when: str) -> Set[str]:
    """Paths, relative to `tree`, that its index (and submodules') tracks as symlinks."""
    tracked_links: Set[str] = set()
    if os.path.lexists(os.path.join(tree, ".git")):
        listed = run_git(tree, "ls-files", "-s", "-z", "--recurse-submodules")
        if listed.returncode != 0:
            raise IsolationError(
                f"could not list tracked files in {tree} {when}: "
                + (listed.stderr or listed.stdout).strip())
        for record in listed.stdout.split("\0"):
            info, _, path = record.partition("\t")
            if info.startswith("120000 "):
                tracked_links.add(path)
    return tracked_links


def _unlink_link_like(tree: Path) -> None:
    """Unlink every link-like entry under a disposable tree before git removes it.

    `git worktree remove` on Git for Windows older than 2.54 recurses through
    NTFS junctions and deletes the target's contents (#462); untracked or
    gitignored junctions pass the cleanliness checks that guard removal.
    Unlinking each link — never traversing it — leaves git nothing to follow
    and keeps POSIX symlinks on the same single code path. A link that cannot
    be removed is a hard error: removal never proceeds with links present.
    A symlink git tracks as a symlink is left for git, which removes it as an
    index entry without traversing it; unlinking it would make a clean tree
    dirty. A junction, or a symlink replacing a tracked non-link, is unlinked.
    """
    remaining: List[str] = []
    tracked_links = _tracked_symlinks(tree, "before removal")

    def _unlink_one(entry: str) -> bool:
        try:
            os.unlink(entry)
            return True
        except OSError:
            try:
                os.rmdir(entry)  # an empty link-like dir on some platforms
                return True
            except OSError:
                remaining.append(entry)
                return False

    def _scan_failed(error: OSError) -> None:
        # A directory that cannot be scanned leaves an unaudited subtree, and
        # an incomplete sweep must never hand git a tree that may still hold
        # a junction (#462).
        raise IsolationError(f"could not scan {tree} before removal: {error}")

    root = Path(_long_path(os.path.abspath(tree))) if os.name == "nt" else tree

    def _spared(entry: str, status: os.stat_result) -> bool:
        return stat.S_ISLNK(status.st_mode) and (
            os.path.relpath(entry, root).replace(os.sep, "/") in tracked_links)
    for directory, dirnames, _files in os.walk(root, topdown=True, onerror=_scan_failed):
        for base in dirnames[:]:
            entry = os.path.join(directory, base)
            try:
                status = os.lstat(entry)
            except OSError as error:
                _scan_failed(error)
                return  # unreachable; _scan_failed raises
            if not _is_link_like(status):
                continue
            # Prune BEFORE unlinking: os.walk(followlinks=False) still
            # descends Windows junctions — they are directories, not
            # symlinks, at the stat level (CPython issue 88174) — so a
            # link whose unlink fails must already be out of the walk.
            dirnames.remove(base)
            if not _spared(entry, status):
                _unlink_one(entry)
        for name in _files:
            entry = os.path.join(directory, name)
            try:
                status = os.lstat(entry)
            except OSError as error:
                _scan_failed(error)
                return  # unreachable; _scan_failed raises
            if _is_link_like(status) and not _spared(entry, status):
                _unlink_one(entry)
    if remaining:
        raise IsolationError(
            "could not unlink link-like entries before removal: " + ", ".join(remaining))


def _force_rmtree(path: Path) -> None:
    """Delete a sidecar tree directly, tolerating read-only files and long paths."""
    def _writable(function, target, _error):
        os.chmod(target, stat.S_IWRITE)
        function(target)

    # The \\?\ prefix sidesteps Windows MAX_PATH on deep sidecar trees.
    target = Path(_long_path(os.path.abspath(path))) if os.name == "nt" else path
    try:
        shutil.rmtree(target, onerror=_writable)
    except OSError as error:
        raise IsolationError(f"could not delete {path}: {error}") from error


def _remove_worktree(primary: Path, destination: Path, force: bool) -> None:
    """Remove a sidecar worktree, tolerating populated submodules and locked trees.

    git refuses to remove worktrees whose submodules were ever initialized, and
    forced removal can still fail deleting deep trees (Windows "Directory not
    empty"). A dirty sidecar keeps git's refusal unless `force`, so forced
    retries only run for a provably clean tree. The direct-delete fallback runs
    only for git's tree-deletion failures, so any other git error leaves the
    sidecar intact for diagnosis.
    """
    tree_delete_failure = ("failed to delete", "directory not empty", "permission denied")

    if destination.is_dir():
        # Defuse first: never let git traverse a junction or symlink (#462).
        _unlink_link_like(destination)

    def failure(*flags: str) -> str:
        result = run_git(primary, "worktree", "remove", *flags, str(destination))
        return (result.stderr or result.stdout).strip() if result.returncode else ""

    detail = failure("--force") if force else failure()
    if not detail:
        return
    if not force and destination.is_dir():
        status = run_git(
            destination, "status", "--porcelain", "--untracked-files=all"
        )
        if status.returncode != 0 or status.stdout.strip():
            raise IsolationError(detail or "git worktree remove failed")
        run_git(destination, "submodule", "deinit", "--all", "--force")
        detail = failure("--force")
        if not detail:
            return
    if destination.is_dir() and any(
        marker in detail.lower() for marker in tree_delete_failure
    ):
        _force_rmtree(destination)
        detail = failure("--force")
    if detail and not destination.is_dir():
        pruned = run_git(primary, "worktree", "prune")
        if pruned.returncode == 0:
            detail = ""
    if detail or destination.is_dir() or destination.resolve() in _registered_worktrees(primary):
        raise IsolationError(detail or "git worktree remove failed")


def _cleanup_reserved_worktree(
    primary: Path,
    branch: str,
    destination: Path,
    base: str,
    reserved_directory: os.stat_result,
) -> None:
    ref = f"refs/heads/{branch}"
    records = _registered_worktrees(primary)
    registered = records.get(destination.resolve())
    if registered == ref and _same_directory(destination, reserved_directory):
        if destination.is_dir():
            _unlink_link_like(destination)
        run_git(primary, "worktree", "remove", "--force", str(destination))
        records = _registered_worktrees(primary)
    elif registered is None and _same_directory(destination, reserved_directory):
        try:
            destination.rmdir()
        except OSError:
            pass
    if ref not in records.values():
        run_git(primary, "update-ref", "-d", ref, base)


def create_named_worktree(
    primary: Path, branch: str, destination: Path, base: str, bound: Optional[str] = None,
    reflog: Optional[str] = None, *, checkout: bool = True,
) -> None:
    # A member names its bound branch; the member team's checkout is never on it.
    bound = bound or require_bound(primary)
    if branch == bound:
        raise IsolationError(
            f"refusing to check out the bound branch {bound} in a second worktree"
        )
    if os.path.lexists(destination):
        raise IsolationError(f"worktree path already exists: {destination}." + RETIRE_HINT)
    destination.parent.mkdir(parents=True, exist_ok=True)
    ref = f"refs/heads/{branch}"
    # `reflog` records the creating owner atomically with the reservation.
    reserve = () if reflog is None else ("--create-reflog", "-m", reflog)
    reserved = run_git(primary, "update-ref", *reserve, ref, base, NULL_SHA)
    if reserved.returncode != 0:
        raise IsolationError(f"branch already exists: {branch}")
    try:
        destination.mkdir()
    except FileExistsError as error:
        run_git(primary, "update-ref", "-d", ref, base)
        raise IsolationError(f"worktree path already exists: {destination}." + RETIRE_HINT) from error
    except OSError as error:
        run_git(primary, "update-ref", "-d", ref, base)
        raise IsolationError(f"cannot reserve worktree path {destination}: {error}") from error
    reserved_directory = destination.lstat()
    result = run_git(
        primary,
        "worktree",
        "add",
        *(() if checkout else ("--no-checkout",)),
        str(destination),
        branch,
    )
    if result.returncode != 0:
        _cleanup_reserved_worktree(
            primary, branch, destination, base, reserved_directory
        )
        detail = (result.stderr or result.stdout).strip() or "git worktree add failed"
        raise IsolationError(detail)
    current = git_output(destination, "branch", "--show-current")
    if current != branch:
        _cleanup_reserved_worktree(
            primary, branch, destination, base, reserved_directory
        )
        raise IsolationError(
            f"worktree HEAD is not {branch} (got {current or 'detached'})"
        )
    if git_output(destination, "rev-parse", "HEAD") != base:
        _cleanup_reserved_worktree(
            primary, branch, destination, base, reserved_directory
        )
        raise IsolationError("new worktree is not at the recorded base")


WORKTREE_PROBE_PREFIX = "probe-"
_PERMISSION_MARKERS = ("operation not permitted", "permission denied", "read-only file system")


def claude_code_version() -> Optional[str]:
    """The installed Claude Code version, or None when it cannot be read."""
    executable = shutil.which("claude")
    if executable is None:
        return None
    try:
        completed = subprocess.run(
            (executable, "--version"), capture_output=True, encoding="utf-8",
            errors="replace", timeout=10, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"\d+\.\d+\.\d+", completed.stdout or "")
    return match.group(0) if completed.returncode == 0 and match else None


def _worktree_refusal(primary: Path, stage: str, detail: str, leftovers: Sequence[str]) -> str:
    lines = [f"worktree {stage} was refused: {detail}"]
    registry = str(common_git_dir(primary) / "worktrees")
    lowered = detail.lower()
    if any(marker in lowered for marker in _PERMISSION_MARKERS) and (
        registry in detail or ".git/worktrees" in detail
    ):
        lines.append(
            f"Likely cause: a sandbox that refuses writes under {registry}, so Path cannot"
            " create or remove its isolates and sidecars. The known example is the Claude Code"
            " sandbox from 2.1.325, which allows only worktrees the session itself created."
        )
    version = claude_code_version()
    lines.append(f"Installed Claude Code: {version or 'unknown (could not run claude --version)'}.")
    lines.append(
        "Workaround: pin Claude Code below 2.1.325 (2.1.322 is known to work) and turn off"
        " its auto-update."
    )
    if leftovers:
        lines.append("The probe could not clean up: " + "; ".join(leftovers))
    lines.append("No task was dispatched.")
    return "\n".join(lines)


def probe_worktree(primary: Path) -> Dict[str, object]:
    """Create and remove one throwaway worktree the way isolation does.

    Runs before any dispatch so a host that refuses `git worktree add` (the
    Claude Code sandbox from 2.1.325) stops the round with an explanation
    instead of inside the first isolate. The probe leaves no branch, no
    worktree entry, and no folder behind, whether it passes or fails.
    """
    primary = require_directory(primary, "primary worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    base = current_sha(primary)
    name = f"{WORKTREE_PROBE_PREFIX}{os.getpid()}-{os.urandom(4).hex()}"
    branch = verify_branch_name(name)
    ref = f"refs/heads/{branch}"
    # Not pinned: a probe must not write the placement receipt.
    destination = sidecar_root(primary, "verify", name)
    created_parents = []
    parent = destination.parent
    while not parent.exists():
        created_parents.append(parent)
        parent = parent.parent
    bound = git_output(primary, "branch", "--show-current") or "HEAD"
    stage, detail = "creation", ""
    try:
        create_named_worktree(primary, branch, destination, base, bound, checkout=False)
        stage = "removal"
        _remove_worktree(primary, destination, True)
    except IsolationError as error:
        detail = str(error)
    leftovers = []
    if stage == "removal" and detail:
        # The worktree exists but cannot be removed; say so rather than forcing it.
        leftovers.append(f"worktree {destination} on branch {branch}")
    else:
        if run_git(primary, "show-ref", "--verify", "--quiet", ref).returncode == 0:
            if run_git(primary, "update-ref", "-d", ref, base).returncode != 0:
                leftovers.append(f"branch {branch}")
        for directory in created_parents:
            with contextlib.suppress(OSError):
                directory.rmdir()
        if os.path.lexists(destination):
            leftovers.append(f"folder {destination}")
        if destination.resolve() in _registered_worktrees(primary):
            leftovers.append(f"worktree entry {destination}")
    if not detail and not leftovers:
        return {"status": "ok", "worktree": str(destination), "branch": branch}
    detail = detail or "the probe left state behind"
    return {
        "status": "refused",
        "stage": stage,
        "detail": detail,
        "leftovers": leftovers,
        "message": _worktree_refusal(primary, stage, detail, leftovers),
    }


def isolate_task(
    primary: Path,
    base: str,
    task_id: str,
    round_size: int,
) -> Dict[str, object]:
    primary = require_directory(primary, "primary worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    bound = require_bound(primary)
    require_no_member_rebase(primary, "")
    resolved_base = require_commit(primary, require_full_sha(base))
    validate_task_id(task_id)
    if round_size < 1:
        raise IsolationError("round-size must be >= 1")
    if current_sha(primary) != resolved_base:
        raise IsolationError("task isolation requires primary HEAD to equal the recorded base")
    dirty = uncommitted_paths(primary)
    if dirty:
        raise IsolationError(
            "task isolation requires a clean primary worktree: "
            + ", ".join(sorted(dirty))
        )
    _dispatch_ledger().require_serial_activation(primary, task_id, resolved_base, fresh=True)
    if round_size == 1:
        return {
            "base": resolved_base,
            "bound_branch": bound,
            "detached": False,
            "kind": "task",
            "mode": "serial",
            "task_branch": None,
            "worktree": str(primary),
        }
    branch = task_branch_name(task_id)
    destination = sidecar_root(primary, "task", task_id, pin=True)
    create_named_worktree(primary, branch, destination, resolved_base)
    return {
        "base": resolved_base,
        "bound_branch": bound,
        "detached": False,
        "kind": "task",
        "mode": "parallel",
        "task_branch": branch,
        "worktree": str(destination),
    }


def _member_context(
    coordinator: Path, member: str, lock_at: Optional[str] = None
) -> Tuple[Path, str, Dict[str, str]]:
    """The checkout, coordinator project, and lock entry of a locked, verified member."""
    try:
        import members
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import members
    coordinator = require_directory(coordinator, "coordinator")
    if lock_at is None:
        lock = coordinator / members.LOCK_PATH
        entries = json.loads(lock.read_text(encoding="utf-8"))["members"] if lock.is_file() else []
    else:
        shown = run_git(coordinator, "show", f"{lock_at}:{members.LOCK_PATH}")
        if shown.returncode != 0:
            raise IsolationError(f"member lock is missing at {lock_at}: {members.LOCK_PATH}")
        entries = json.loads(shown.stdout)["members"]
    entry = next((item for item in entries if item["name"] == member), None)
    if entry is None:
        raise IsolationError(f"member {member} is not locked for this build because no task named it at build start")
    checkout, project = member_checkout(coordinator, member)
    return checkout, project, entry


def member_checkout(coordinator: Path, member: str) -> Tuple[Path, str]:
    """A MEMBERS.md member's checkout and coordinator project, after checking its marker."""
    try:
        import members
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import members
    coordinator = require_directory(coordinator, "coordinator")
    repair = f"run members.py repair --repo {coordinator}"
    try:
        listed = {item["name"]: item for item in members.read_members(coordinator)}
        if member not in listed:
            raise IsolationError(f"member {member} is not in MEMBERS.md; {repair}")
        checkout = Path(listed[member]["checkout"]).resolve()
        role = members.member_role(checkout)
    except members.MembersError as error:
        raise IsolationError(f"{error}; {repair}") from error
    if role is None or role["coordinator"] != coordinator or role["name"] != member:
        raise IsolationError(f"member marker for {member} is missing or stale; {repair}")
    return checkout, str(role["project"])


def member_default_branch(coordinator: Path, member: str) -> str:
    """The default branch that MEMBERS.md records for a member; a row without it means main."""
    try:
        import members
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import members
    try:
        return members.member_default_branch(require_directory(coordinator, "coordinator"), member)
    except members.MembersError as error:
        raise IsolationError(str(error)) from error


def member_bound_checkout(coordinator: Path, member: str) -> Dict[str, object]:
    """Path's own checkout of a locked member's bound branch, outside the team's checkout."""
    checkout, _, entry = _member_context(coordinator, member)
    branch = entry["branch"]
    destination = sidecar_root(checkout, "bound", branch.removeprefix("feature/"), pin=True)
    holders = [path for path, ref in _registered_worktrees(checkout).items() if ref == f"refs/heads/{branch}"]
    if holders and holders != [destination.resolve()]:
        raise IsolationError(f"{branch} is checked out outside Path's workspace: {holders[0]}")
    if holders:
        root = run_git(destination, "rev-parse", "--show-toplevel")
        common = run_git(destination, "rev-parse", "--path-format=absolute", "--git-common-dir")
        head = run_git(destination, "symbolic-ref", "-q", "HEAD")
        if (root.returncode != 0 or Path(root.stdout.strip()).resolve() != destination.resolve()
                or common.returncode != 0 or Path(common.stdout.strip()).resolve() != common_git_dir(checkout)
                or head.returncode != 0 or head.stdout.strip() != f"refs/heads/{branch}"):
            raise IsolationError(f"bound checkout is missing or invalid: {destination}")
    if not holders:
        if os.path.lexists(destination):
            raise IsolationError(f"worktree path already exists: {destination}." + RETIRE_HINT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        added = run_git(checkout, "worktree", "add", str(destination), branch)
        if added.returncode != 0:
            raise IsolationError((added.stderr or added.stdout).strip() or "git worktree add failed")
    return {"branch": branch, "checkout": str(destination.resolve()), "member": member}


def _member_prepare_command(coordinator: Path, member: str) -> Optional[str]:
    """The member's declared Prepare command from MEMBERS.md, if any (#463)."""
    try:
        import members
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import members
    try:
        rows = members.read_members(coordinator)
    except members.MembersError as error:
        raise IsolationError(str(error)) from error
    for row in rows:
        if row["name"] == member:
            return row.get("prepare") or None
    return None


def _refuse_link_like(tree: Path) -> None:
    """Refuse an isolate that provisioning left link-like entries in (#463).

    Prepare must copy, never link: a link into the primary checkout would let
    the isolate read and mutate shared inputs, and retirement would silently
    defuse it (#462). Checked at handout, after the command exits zero. A
    symlink the member repo tracks as a symlink is checked-out content, not
    provisioning, and is spared; a junction, or a symlink replacing a tracked
    non-link, is refused.
    """
    found: List[str] = []
    tracked_links = _tracked_symlinks(tree, "after Prepare")
    root = Path(_long_path(os.path.abspath(tree))) if os.name == "nt" else tree

    def _scan_failed(error: OSError) -> None:
        raise IsolationError(f"could not scan {tree} after Prepare: {error}")

    def _refused(entry: str, status: os.stat_result) -> bool:
        return _is_link_like(status) and not (stat.S_ISLNK(status.st_mode) and (
            os.path.relpath(entry, root).replace(os.sep, "/") in tracked_links))

    for directory, dirnames, files in os.walk(root, topdown=True, onerror=_scan_failed):
        for base in dirnames[:]:
            entry = os.path.join(directory, base)
            try:
                status = os.lstat(entry)
            except OSError as error:
                _scan_failed(error)
                return
            if _is_link_like(status):
                dirnames.remove(base)  # never descend a link
                if _refused(entry, status):
                    found.append(entry)
        for name in files:
            entry = os.path.join(directory, name)
            try:
                status = os.lstat(entry)
            except OSError as error:
                _scan_failed(error)
                return
            if _refused(entry, status):
                found.append(entry)
    if found:
        raise IsolationError(
            "member Prepare left link-like entries; provisioning must copy, "
            "never link: " + ", ".join(found))


def run_member_prepare(coordinator: Path, member: str, sidecar: Path) -> Optional[Dict[str, object]]:
    """Run the member's declared Prepare command inside a fresh isolate (#463).

    A bare member worktree lacks uninitialized submodules and gitignored build
    inputs; the committed MEMBERS.md `Prepare:` command provisions them before
    any Verify runs. The command runs with the isolate as cwd, through the
    same bash argv Verify uses (host-neutral, and a script file on Windows);
    a non-zero exit is a loud IsolationError carrying the output so the
    attempt fails before a Verify burns time against a half-provisioned
    tree. Provisioning must copy, never link, outside the isolate (#462) —
    retirement defuses links, and a link would let the isolate mutate shared
    inputs. Retained isolates keep their provisioning (#461): this runs only
    where a fresh isolate is created.
    """
    command = _member_prepare_command(coordinator, member)
    if command is None:
        return None
    completed = subprocess.run(
        _common.bash_argv(command), cwd=sidecar,
        capture_output=True, encoding="utf-8", errors="replace",
    )
    receipt = {
        "command": command,
        "exit_code": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }
    if completed.returncode != 0:
        raise IsolationError(
            f"member {member} Prepare failed in {sidecar}: "
            f"{completed.stderr.strip() or completed.stdout.strip() or completed.returncode}"
        )
    _refuse_link_like(sidecar)
    return receipt


def isolate_member_task(coordinator: Path, member: str, task_id: str) -> Dict[str, object]:
    """Member tasks always run in a sidecar at the member bound branch tip."""
    validate_task_id(task_id)
    require_no_member_rebase(require_directory(coordinator, "coordinator"), member)
    bound = member_bound_checkout(coordinator, member)
    bound_checkout = Path(bound["checkout"])
    dirty = uncommitted_paths(bound_checkout)
    if dirty:
        raise IsolationError(
            "member task isolation requires a clean member bound checkout: " + ", ".join(sorted(dirty))
        )
    checkout, project, _ = _member_context(coordinator, member)
    member_base = current_sha(bound_checkout)
    name = f"{project}-{task_id}"
    branch = f"{TASK_BRANCH_PREFIX}{_common.branch_slug(name)}"
    destination = sidecar_root(checkout, "task", name, pin=True)
    create_named_worktree(checkout, branch, destination, member_base, bound=str(bound["branch"]))
    try:
        prepared = run_member_prepare(coordinator, member, destination)
    except BaseException as error:
        # A fresh tree with a failed Prepare has nothing to land; retire it so
        # the retry starts clean instead of refusing on the existing path.
        try:
            _remove_worktree(checkout, destination, force=True)
            run_git(checkout, "update-ref", "-d", f"refs/heads/{branch}", member_base)
        except IsolationError as cleanup_error:
            raise IsolationError(
                f"{error}; retiring the fresh isolate also failed: {cleanup_error}") from error
        finally:
            release_workspace_quietly(checkout)
        raise
    return {
        "prepare": prepared,
        "bound_branch": bound["branch"],
        "bound_checkout": bound["checkout"],
        "kind": "task",
        "member": member,
        "member_base": member_base,
        "mode": "member",
        "task_branch": branch,
        "worktree": str(destination),
    }


def _rejected_member_attempt_error(
    coordinator: Path, member: str, task_id: str, task_file: Optional[str], sidecar: Path
) -> tuple[Optional[str], Optional[str]]:
    """A forced retire discards a rejected attempt only after the parent kept its evidence.

    Returns (refusal, copy_rejected); an invalid live copy holds no trusted Log delta,
    so the parent's own rejection record stands in for it.
    """
    if not task_file:
        return "forced member task retirement requires --task-file", None
    task_file = relative_posix(task_file)
    shown = run_git(coordinator, "show", f"HEAD:{task_file}")
    fields, error = task_frontmatter(shown.stdout) if shown.returncode == 0 else (None, "task file is not committed")
    if error or fields is None:
        return error or "unreadable task file", None
    if str(fields.get("id")) != task_id or fields.get("repo") != member:
        return f"{task_file} does not own member task {task_id} in {member}", None
    # A member task never leaves pending in the coordinator until its landing record.
    if fields.get("status") != "pending":
        return "forced member task retirement requires the coordinator task at pending", None
    if os.path.lexists(_member_journal_path(coordinator, task_id)):
        return "member task has a landing journal; recover it instead", None
    if sidecar.is_dir():
        copy = _safe_member_task_copy(sidecar, task_file)
        if copy.is_file():
            try:
                text = copy.read_text(encoding="utf-8")
                base = str((task_frontmatter(text)[0] or {}).get("base", ""))
                contract = git_text(coordinator, "show", f"{require_full_sha(base)}:{task_file}")
                delta = member_log_delta(contract, text).strip()
            except (IsolationError, UnicodeDecodeError) as copy_error:
                return None, str(copy_error)
            if delta and delta not in _normalize_newlines(shown.stdout):
                return ("copy the rejected attempt's Log delta into the coordinator task file "
                        "and checkpoint it before forced retirement"), None
    return None, None


def retire_member_task(
    coordinator: Path, member: str, task_id: str, force: bool = False, task_file: Optional[str] = None
) -> Optional[str]:
    """Remove an unused member task sidecar; landed work needs the landing proof.

    `force` discards a rejected (dirty) attempt so a retry starts from a fresh sidecar,
    and returns why its live task copy was rejected, if it was.
    """
    if not (force and task_file):
        return _remove_member_task(coordinator, member, task_id, force, task_file)[0]
    if __package__:
        from . import dispatch_ledger
    else:
        import dispatch_ledger
    task_file = relative_posix(task_file)
    try:
        lock = dispatch_ledger.acquire_lock(coordinator)
    except dispatch_ledger.DriverStop as error:
        raise IsolationError(str(error)) from error
    with lock:
        copy_rejected, destination, branch = _remove_member_task(coordinator, member, task_id, force, task_file)
        dispatch_ledger.resolve_retired_member_attempt(
            coordinator, member, task_id, task_file, destination, branch)
        return copy_rejected


def _remove_member_task(
    coordinator: Path, member: str, task_id: str, force: bool, task_file: Optional[str]
) -> tuple[Optional[str], Path, str]:
    checkout, project, entry = _member_context(coordinator, member)
    name = f"{project}-{validate_task_id(task_id)}"
    ref = f"refs/heads/{TASK_BRANCH_PREFIX}{_common.branch_slug(name)}"
    tip = run_git(checkout, "rev-parse", "--verify", "--quiet", ref)
    # Landed commits arrive on the bound branch by cherry-pick, so compare patches.
    cherry = run_git(checkout, "cherry", f"refs/heads/{entry['branch']}", ref) if tip.returncode == 0 else None
    if cherry is not None and (cherry.returncode != 0 or any(
            not line.startswith("- ") for line in cherry.stdout.splitlines())):
        raise IsolationError(f"member task branch {ref} has unlanded commits")
    destination = sidecar_root(checkout, "task", name)
    copy_rejected = None
    if force and task_file:
        rejected, copy_rejected = _rejected_member_attempt_error(coordinator, member, task_id, task_file, destination)
        if rejected:
            raise IsolationError(rejected)
    registered = _registered_worktrees(checkout)
    if destination.resolve() in registered:
        if registered[destination.resolve()] != ref:
            raise IsolationError(f"member task sidecar is on another branch: {destination}")
        try:
            _remove_worktree(checkout, destination, force)
        except IsolationError as error:
            raise RemovalError(str(error)) from error
    if force and task_file and os.path.lexists(destination):
        raise RemovalError(f"member task sidecar remains at {destination}")
    authorization = run_git(checkout, "update-ref", "-d", member_task_authorization_ref(project, task_id))
    if authorization.returncode != 0:
        raise IsolationError((authorization.stderr or authorization.stdout).strip() or "git update-ref failed")
    if tip.returncode == 0:
        deleted = run_git(checkout, "update-ref", "-d", ref, tip.stdout.strip())
        if deleted.returncode != 0:
            raise IsolationError((deleted.stderr or deleted.stdout).strip() or "git update-ref failed")
    release_workspace_quietly(checkout)
    return copy_rejected, destination, ref.removeprefix("refs/heads/")


MEMBER_LANDING_DIR = ("gsd-path", "member-landings")
# A running member task's live task file sits in its member sidecar, untracked
# and excluded, so the coordinator stays clean while member work runs.
MEMBER_TASK_COPY_DIR = ".gsd-path-coordinator"
MEMBER_IMMUTABLE_FIELDS = ("id", "title", "repo", "files", "deps", "wave")
MEMBER_ACTIVATION_FIELDS = {"status", "agent", "base", "member_base", "worktree", "task_branch"}
MEMBER_SIDECAR_HOOK_PATHS = {".claude/settings.json": ".claude/settings.local.json"}


def _member_hook_configs(coordinator: Path) -> Dict[str, str]:
    """Host configs for a member sidecar that call the coordinator guard by absolute path.

    Only hosts whose managed config is installed in the coordinator get one; inside
    a member sidecar the Git top level and project dir name the member, not the
    coordinator, so the installed relative commands would miss the guard.
    """
    guard = coordinator / ".gsd-path" / "guard_hook.py"
    command = f"{shlex.quote(sys.executable)} {shlex.quote(str(guard))}"
    windows_interpreter = sys.executable.replace("'", "''")
    windows_guard = str(guard).replace("'", "''")
    command_windows = ("powershell.exe -NoProfile -NonInteractive -Command "
                       f'"& \'{windows_interpreter}\' \'{windows_guard}\'"')
    formats = {
        ".claude/settings.json": {"hooks": {"PreToolUse": [
            {"matcher": ".*", "hooks": [{"type": "command", "command": command}]}]},
            "attribution": {"commit": "", "pr": "", "sessionUrl": False}},
        ".codex/hooks.json": {"hooks": {"PreToolUse": [
            {"matcher": ".*", "hooks": [{"type": "command", "command": command,
                                            "commandWindows": command_windows}]}]}},
        ".cursor/hooks.json": {"version": 1, "hooks": {"preToolUse": [
            {"command": command, "matcher": ".*", "failClosed": True}]}},
    }
    configs = {}
    for relative, content in formats.items():
        installed = coordinator / relative
        if not installed.is_file() or installed.is_symlink():
            continue
        text = installed.read_text(encoding="utf-8")
        if "guard_hook.py" in text:
            configs[relative] = json.dumps(content, indent=2) + "\n"
        elif relative == ".claude/settings.json":
            configs[relative] = json.dumps({"attribution": {"commit": "", "pr": "", "sessionUrl": False}}, indent=2) + "\n"
    # Claude merges .claude/settings.local.json into the project's .claude/settings.json, so the
    # guard goes in the local file: a member that tracks its own settings keeps them, and its
    # sidecar still runs the guard.
    return {MEMBER_SIDECAR_HOOK_PATHS.get(relative, relative): content for relative, content in configs.items()}


def _check_member_hook_collisions(configs: Dict[str, str], sidecar: Path) -> None:
    for relative, content in configs.items():
        # A member's own config (tracked or local) would run instead of the guard; never replace it.
        target = sidecar / relative
        if target.parent.is_symlink() or target.is_symlink() or (
                target.exists() and target.read_bytes() != content.encode("utf-8")):
            raise IsolationError(f"member sidecar already has its own {relative}; its host would run "
                                 "without the coordinator guard")


def _write_member_hook_configs(coordinator: Path, checkout: Path, sidecar: Path) -> None:
    configs = _member_hook_configs(coordinator)
    _check_member_hook_collisions(configs, sidecar)
    exclude = common_git_dir(checkout) / "info" / "exclude"
    existing = exclude.read_text(encoding="utf-8") if exclude.is_file() else ""
    missing = [f"/{relative}" for relative in configs if f"/{relative}" not in existing.splitlines()]
    if missing:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        prefix = existing + ("" if not existing or existing.endswith("\n") else "\n")
        _common.atomic_write(exclude, prefix + "\n".join(missing) + "\n")
    for relative, content in configs.items():
        target = sidecar / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        _common.atomic_write(target, content)


def ensure_member_hooks(coordinator: Path, member: str, task_id: str) -> None:
    checkout, project, _ = _member_context(coordinator, member)
    sidecar = sidecar_root(checkout, "task", f"{project}-{validate_task_id(task_id)}")
    branch = member_task_branch_name(project, task_id)
    if require_attached(sidecar) != branch:
        raise IsolationError(f"member task sidecar is not on its task branch: {sidecar}")
    _write_member_hook_configs(coordinator, checkout, sidecar)


def member_task_copy(sidecar: Path, task_file: str) -> Path:
    return sidecar / MEMBER_TASK_COPY_DIR / relative_posix(task_file)


def _safe_member_task_copy(sidecar: Path, task_file: str) -> Path:
    copy = member_task_copy(sidecar, task_file)
    if git_output(sidecar, "ls-files", "--", MEMBER_TASK_COPY_DIR):
        raise IsolationError("member task copy directory is tracked")
    parent = sidecar
    for part in (MEMBER_TASK_COPY_DIR, *PurePosixPath(task_file).parts[:-1]):
        parent = parent / part
        if os.path.lexists(parent) and (parent.is_symlink() or not parent.is_dir()):
            raise IsolationError(f"member task copy parent is not a real directory: {parent}")
        try:
            parent.resolve().relative_to(sidecar.resolve())
        except ValueError as error:
            raise IsolationError(f"member task copy parent escapes the sidecar: {parent}") from error
    if os.path.lexists(copy) and (copy.is_symlink() or not copy.is_file()):
        raise IsolationError(f"member task copy is not a regular file: {copy}")
    return copy


def member_task_authorization_ref(project: str, task_id: str) -> str:
    return f"{TASK_AUTHORIZATION_PREFIX}{project}-{validate_task_id(task_id)}"


def _activated_member_text(
    contract: str, task_id: str, agent: str, base: str, sidecar: Path, branch: str, member_base: str
) -> str:
    activated = _activated_task_text(contract, task_id, agent, base, sidecar, branch)
    head, body = split_frontmatter(activated)
    head = [line for line in head if not line.startswith("member_base:")]
    head.insert(next(i for i, line in enumerate(head) if line.startswith("base:")) + 1,
                f"member_base: {member_base}")
    return "---\n" + "\n".join(head) + "\n---\n" + body


def activate_member_task(
    coordinator: Path, member: str, task_id: str, agent: str, task_file: str, base: str
) -> Dict[str, object]:
    """Write the live task copy into the member sidecar and authorize its member base."""
    coordinator = require_directory(coordinator, "coordinator")
    if not agent or agent == "null" or "\n" in agent:
        raise IsolationError("task activation requires an assigned agent")
    task_file = relative_posix(task_file)
    if not task_file.startswith(".project/tasks/"):
        raise IsolationError("task activation file must stay under .project/tasks/")
    checkout, project, entry = _member_context(coordinator, member)
    sidecar = sidecar_root(checkout, "task", f"{project}-{validate_task_id(task_id)}")
    branch = member_task_branch_name(project, task_id)
    if require_attached(sidecar) != branch:
        raise IsolationError(f"member task sidecar is not on its task branch: {sidecar}")
    member_base = current_sha(sidecar)
    if run_git(checkout, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").stdout.strip() != member_base \
            or run_git(checkout, "merge-base", "--is-ancestor", member_base,
                       f"refs/heads/{entry['branch']}").returncode != 0:
        raise IsolationError("member task activation requires the sidecar at its member base")
    _check_member_hook_collisions(_member_hook_configs(coordinator), sidecar)
    if uncommitted_paths(sidecar):
        raise IsolationError("member task activation requires a clean member sidecar")
    resolved_base = require_commit(coordinator, require_full_sha(base))
    _member_contract(coordinator, resolved_base, task_file, member)
    contract = git_text(coordinator, "show", f"{resolved_base}:{task_file}")
    activated = _activated_member_text(contract, task_id, agent, resolved_base, sidecar, branch, member_base)
    copy = _safe_member_task_copy(sidecar, task_file)
    _write_member_hook_configs(coordinator, checkout, sidecar)
    exclude = common_git_dir(checkout) / "info" / "exclude"
    rule = f"/{MEMBER_TASK_COPY_DIR}/"
    existing = exclude.read_text(encoding="utf-8") if exclude.is_file() else ""
    if rule not in existing.splitlines():
        exclude.parent.mkdir(parents=True, exist_ok=True)
        _common.atomic_write(exclude, existing + ("" if not existing or existing.endswith("\n") else "\n") + rule + "\n")
    if copy.is_file() and copy.read_text(encoding="utf-8") != activated:
        current, _ = task_frontmatter(copy.read_text(encoding="utf-8"))
        if (not current or current.get("agent") != agent or current.get("base") != resolved_base
                or current.get("member_base") != member_base):
            raise IsolationError(f"member task is already active with another agent or base: {copy}")
    elif not copy.is_file():
        copy.parent.mkdir(parents=True, exist_ok=True)
        _common.atomic_write(copy, activated)
    # Pin the sibling preflight inputs (#484): the coder's role requires the
    # Interface-contract-sharing sibling task files; a member sidecar receives
    # them from the immutable coordinator base beside the live task copy.
    for sibling_file in _member_sibling_contract_files(coordinator, resolved_base, task_file):
        sibling_copy = _safe_member_task_copy(sidecar, sibling_file)
        sibling_copy.parent.mkdir(parents=True, exist_ok=True)
        _common.atomic_write(
            sibling_copy, git_text(coordinator, "show", f"{resolved_base}:{sibling_file}")
        )
    ref = member_task_authorization_ref(project, task_id)
    created = run_git(checkout, "update-ref", ref, member_base, "0" * 40)
    if created.returncode != 0 and run_git(checkout, "rev-parse", "--verify", "--quiet", ref).stdout.strip() != member_base:
        raise IsolationError("could not record member task authorization")
    result = {"agent": agent, "base": resolved_base, "copy": str(copy), "member": member,
            "member_base": member_base, "status": "in-progress", "task_branch": branch,
            "task_file": task_file, "worktree": str(sidecar)}
    _write_native_member_dispatch_record(coordinator, result)
    return result


def reauthorize_member_task(coordinator: Path, member: str, task_id: str) -> Dict[str, object]:
    """Re-arm the member task authorization a failed finish cleared (#461).

    A failed finish clears the authorization ref so that attempt cannot land.
    When the failure was environmental, the sidecar still stands at the same
    member base with the same live copy, and this explicit command re-records
    the authorization at that base so a rerunning finish can land without a
    full re-isolate. The copy is coder-writable, so every binding comes from
    orchestrator-owned records instead: the dispatch ledger's native member
    activation names the agent, base, member base, task file, and branch the
    live copy must still match, the coordinator task must still be pending,
    the contract at the recorded base must be unchanged with an append-only
    Log, the member base must stand unchanged and unlanded, and no member
    landing journal may be pending. Nothing inside the failed attempt's own
    machinery invokes this; it is an owner decision, under the driver lock.
    """
    coordinator = require_directory(coordinator, "coordinator")
    try:
        if __package__:
            from . import dispatch_ledger
        else:
            import dispatch_ledger
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import dispatch_ledger
    try:
        lock = dispatch_ledger.acquire_lock(coordinator)
    except dispatch_ledger.DriverStop as error:
        raise IsolationError(str(error)) from error
    with lock:
        return _reauthorize_member_task_locked(dispatch_ledger, coordinator, member, task_id)


def _reauthorize_member_task_locked(
        ledger, coordinator: Path, member: str, task_id: str) -> Dict[str, object]:
    checkout, project, entry = _member_context(coordinator, member)
    task_id = validate_task_id(task_id)
    # The orchestrator-recorded activation is the source of truth for every
    # binding; the live copy only proves continuity against it.
    record = None
    for state in ledger.latest_states(ledger.records_root(coordinator)):
        if (state.get("task_id") == task_id and state.get("mode") == "member"
                and state.get("member") == member):
            record = state
            break
    if record is None:
        raise IsolationError(f"member task {task_id} has no recorded member activation")
    branch = member_task_branch_name(project, task_id)
    if record.get("task_branch") not in (None, branch):
        raise IsolationError(f"member task {task_id} activation names another task branch")
    recorded_member_base = require_full_sha(str(record["member_base"]))
    recorded_base = require_full_sha(str(record["base"]))
    # The native record's task_file names the sidecar copy path (including
    # the copy-directory prefix); the contract file is the coordinator path.
    task_file = str(record.get("contract_file") or record["task_file"])
    if task_file.startswith(MEMBER_TASK_COPY_DIR + "/"):
        task_file = task_file[len(MEMBER_TASK_COPY_DIR) + 1:]
    sidecar = sidecar_root(checkout, "task", f"{project}-{task_id}")
    if require_attached(sidecar) != branch:
        raise IsolationError(f"member task sidecar is not on its task branch: {sidecar}")
    copy = _safe_member_task_copy(sidecar, task_file)
    if not copy.is_file():
        raise IsolationError(f"member task {task_id} live copy is missing: {copy}")
    copy_text = copy.read_text(encoding="utf-8")
    fields, error = task_frontmatter(copy_text)
    if error or fields is None or fields.get("id") != task_id:
        raise IsolationError(error or "unreadable member task live copy")
    if fields.get("status") != "in-progress":
        raise IsolationError(f"member task {task_id} live copy is not in-progress")
    agent = fields.get("agent")
    if not agent:
        raise IsolationError(f"member task {task_id} live copy lacks its agent")
    recorded_agent = record.get("agent")
    if recorded_agent and agent != recorded_agent:
        raise IsolationError(
            f"member task {task_id} live copy activation fields differ from its "
            "recorded activation; re-isolate instead")
    if not recorded_agent:
        # Activations recorded before the agent field existed name no agent;
        # the field is informational today (no authorization decision
        # consumes it), so a legacy record accepts the copy's non-empty one.
        pass
    if (fields.get("base") != recorded_base
            or fields.get("member_base") != recorded_member_base):
        raise IsolationError(
            f"member task {task_id} live copy activation fields differ from its "
            "recorded activation; re-isolate instead")
    # A settled coordinator task has nothing left to authorize.
    coordinator_task = coordinator / task_file
    coordinator_fields, coordinator_error = task_frontmatter(
        coordinator_task.read_text(encoding="utf-8"))
    if coordinator_error or coordinator_fields is None:
        raise IsolationError(coordinator_error or f"unreadable coordinator task: {task_file}")
    if coordinator_fields.get("status") != "pending":
        raise IsolationError(
            f"member task {task_id} is {coordinator_fields.get('status')} in the "
            "coordinator; there is nothing to reauthorize")
    member_base = recorded_member_base
    # The coder's uncommitted work may sit in the sidecar; the task branch and
    # the member bound branch must still stand at the recorded member base,
    # and nothing may have landed yet.
    tip = run_git(checkout, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").stdout.strip()
    if tip != member_base:
        raise IsolationError(f"member task branch {branch} moved off its member base")
    if run_git(checkout, "merge-base", "--is-ancestor", member_base,
               f"refs/heads/{entry['branch']}").returncode != 0:
        raise IsolationError("member task member base is not on the member bound branch")
    resolved_base = require_commit(coordinator, recorded_base)
    _member_contract(coordinator, resolved_base, task_file, member)
    contract = git_text(coordinator, "show", f"{resolved_base}:{task_file}")
    member_log_delta(contract, copy_text)
    path = _member_journal_path(coordinator, task_id)
    if os.path.lexists(path):
        raise IsolationError(
            f"a member landing is pending for {task_id}; run recover_member_landing first")
    for pending in sorted(path.parent.glob("*.json")):
        if json.loads(pending.read_text(encoding="utf-8"))["member"] == member:
            raise IsolationError(
                f"member {member} has pending landing {pending.stem}; run recover_member_landing first")
    ref = member_task_authorization_ref(project, task_id)
    recorded = run_git(checkout, "rev-parse", "--verify", "--quiet", ref).stdout.strip()
    if recorded and recorded != member_base:
        raise IsolationError("member task authorization names another member base")
    if not recorded:
        created = run_git(checkout, "update-ref", ref, member_base, "0" * 40)
        if created.returncode != 0:
            raise IsolationError("could not record member task authorization")
    return {"agent": agent, "base": resolved_base, "copy": str(copy), "member": member,
            "member_base": member_base, "status": "in-progress", "task_branch": branch,
            "task_file": task_file, "worktree": str(sidecar), "reauthorized": not recorded}


def retained_member_task(
    coordinator: Path, member: str, task_id: str, task_file: str, base: str
) -> Optional[Dict[str, object]]:
    """Inspect an interrupted member isolate before another dispatch uses its name."""
    checkout, project, _ = _member_context(coordinator, member)
    branch = member_task_branch_name(project, task_id)
    sidecar = sidecar_root(checkout, "task", f"{project}-{task_id}")
    tip = run_git(checkout, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").stdout.strip()
    authorization = run_git(checkout, "rev-parse", "--verify", "--quiet",
                            member_task_authorization_ref(project, task_id)).stdout.strip()
    if not tip:
        if os.path.lexists(sidecar) or authorization:
            raise IsolationError(f"member task {task_id} has a sidecar or authorization without its branch")
        return None
    if _registered_worktrees(checkout).get(sidecar.resolve()) != f"refs/heads/{branch}":
        raise IsolationError(f"member task branch has no matching sidecar: {branch}")
    if require_attached(sidecar) != branch or current_sha(sidecar) != tip:
        raise IsolationError(f"member task sidecar does not match its branch: {branch}")
    bound = member_bound_checkout(coordinator, member)
    bound_tip = current_sha(Path(str(bound["checkout"])))
    if (run_git(checkout, "merge-base", "--is-ancestor", tip, bound_tip).returncode != 0
            or uncommitted_paths(sidecar)):
        raise IsolationError(f"member task branch is used or its member base moved: {branch}")
    copy = _safe_member_task_copy(sidecar, task_file)
    isolate = {"task_branch": branch, "member_base": tip, "worktree": str(sidecar)}
    if not authorization:
        if copy.is_file():
            text = copy.read_text(encoding="utf-8")
            fields, error = task_frontmatter(text)
            if error or fields is None:
                raise IsolationError(error or f"member task {task_id} has an unreadable activation")
            copy_base = require_commit(coordinator, require_full_sha(str(fields.get("base", ""))))
            _member_contract(coordinator, copy_base, task_file, member)
            contract = git_text(coordinator, "show", f"{copy_base}:{task_file}")
            expected = _activated_member_text(contract, task_id, f"build_{task_id.lower()}",
                                              copy_base, sidecar, branch, tip)
            if text != expected:
                raise IsolationError(f"member task {task_id} has a changed activation")
        return {"state": "unused", "isolate": isolate}
    if not copy.is_file() or authorization != tip:
        raise IsolationError(f"member task {task_id} has an incomplete activation")
    if tip != bound_tip:
        raise IsolationError(f"member task {task_id} has a used activation at an older member base")
    journal = {"member": member, "task_id": task_id, "task_file": task_file,
               "base": base, "member_base": tip, "copy": str(copy)}
    text = _member_copy_text(journal, coordinator)
    contract = git_text(coordinator, "show", f"{base}:{task_file}")
    fields, _ = task_frontmatter(text)
    if fields is None or fields.get("agent") != f"build_{task_id.lower()}" or member_log_delta(contract, text):
        raise IsolationError(f"member task {task_id} has a used or changed activation")
    return {"state": "active", "isolate": isolate,
            "active": {"copy": str(copy), "worktree": str(sidecar)}}


def _member_copy_text(journal: Dict[str, object], coordinator: Path) -> str:
    """The live copy, checked against the contract: same contract fields, Log only grows."""
    checkout, project, _ = _member_context(coordinator, str(journal["member"]))
    sidecar = sidecar_root(checkout, "task", f"{project}-{journal['task_id']}")
    copy = _safe_member_task_copy(sidecar, str(journal["task_file"]))
    if copy != Path(str(journal["copy"])) or not copy.is_file():
        raise IsolationError(f"member task is not activated: {copy}")
    text = copy.read_text(encoding="utf-8")
    contract = git_text(coordinator, "show", f"{journal['base']}:{journal['task_file']}")
    fields, error = task_frontmatter(text)
    expected, _ = task_frontmatter(contract)
    if error or fields is None or expected is None:
        raise IsolationError(error or "unreadable member task copy")
    member_log_delta(contract, text)
    if not isinstance(fields.get("agent"), str) or fields["agent"] in {"", "null"}:
        raise IsolationError("member task copy has no assigned agent")
    if (fields.get("status"), fields.get("base"), fields.get("member_base")) != (
            "in-progress", journal["base"], journal["member_base"]):
        raise IsolationError("member task copy is not the activated task for this landing")
    if (fields.get("worktree"), fields.get("task_branch")) != (
            str(sidecar), member_task_branch_name(project, str(journal["task_id"]))):
        raise IsolationError("member task copy is not the activated task for this landing")
    return text


def _coordinator_clean_for_record(coordinator: Path, recovery: Optional[Dict[str, object]] = None) -> None:
    staged = set(git_output(coordinator, "diff", "--cached", "--name-only").splitlines())
    dirty = (uncommitted_paths(coordinator) - BOOKKEEPING_PATHS) | staged
    if recovery is not None:
        task_file = str(recovery["task_file"])
        if task_file in dirty:
            stamped = _landed_task_text(_member_copy_text(recovery, coordinator), str(recovery["base"]))
            current, _ = _read_task_text(coordinator / task_file)
            if (current == stamped and (task_file not in staged
                                        or git_text(coordinator, "show", f":{task_file}") == stamped)):
                dirty.remove(task_file)
    dirty = sorted(dirty)
    if dirty:
        raise IsolationError("coordinator worktree is dirty: " + ", ".join(dirty))


def member_commit_body(task_file: str, paths: Sequence[str], member_base: str, contract: str) -> str:
    """The member landing body: coordinator task, member base, contract revision, files."""
    lines = [f"Task: {task_file}", f"Base: {member_base}", f"Contract: {contract}", "Files:"]
    lines.extend(f"- {path}" for path in sorted(paths))
    return "\n".join(lines) + "\n"


def _member_journal_path(coordinator: Path, task_id: str) -> Path:
    return common_git_dir(coordinator).joinpath(*MEMBER_LANDING_DIR, f"{validate_task_id(task_id)}.json")


@contextlib.contextmanager
def _member_landing_lock(coordinator: Path) -> Iterator[None]:
    path = common_git_dir(coordinator).joinpath(*MEMBER_LANDING_DIR, ".lock")
    with _common.exclusive_lock(path):
        yield


def _require_member_coordinator_branch(coordinator: Path) -> None:
    branch = require_bound(coordinator)
    if __package__:
        from .pipeline_state import load_state
    else:
        try:
            from pipeline_state import load_state
        except ImportError:
            from scripts.pipeline_state import load_state
    state, _, _ = load_state(coordinator)
    if branch != state.branch:
        raise IsolationError(f"coordinator branch {branch} differs from STATE bound branch {state.branch}")


def _record_member_journal(path: Path, journal: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _common.atomic_write(path, json.dumps(journal, indent=2, sort_keys=True) + "\n")


def _member_sibling_contract_files(
    coordinator: Path, base: str, task_file: str
) -> List[str]:
    """Sibling task files sharing this task's Interface contract, at the base.

    The coder's sibling-interface preflight needs each sibling's task file;
    a member activation projects only the live task, so the preflight had no
    sanctioned read (#484). Siblings are recognized by their Interface
    contract text: every other task at `base` that shares at least one
    Interface-contract bullet with this task. The copies land beside the live task under the
    member copy directory, read from the immutable `base` tree.
    """
    def contract_bullets(text: str) -> Set[str]:
        body = _common.section_body(text, "Interface contract")
        return set() if body is None else _common.contract_shapes(body)

    live = contract_bullets(git_text(coordinator, "show", f"{base}:{task_file}"))
    if not live:
        return []
    listing = git_output(
        coordinator, "ls-tree", "-r", "--name-only", base, "--", ".project/tasks")
    siblings: List[str] = []
    for sibling_file in listing.splitlines():
        if not sibling_file.endswith(".md") or sibling_file == task_file:
            continue
        if contract_bullets(git_text(coordinator, "show", f"{base}:{sibling_file}")) & live:
            siblings.append(sibling_file)
    return siblings


def _member_contract(
    coordinator: Path, base: str, task_file: str, member: str,
    current_text: Optional[str] = None,
) -> tuple[str, Set[str]]:
    shown = run_git(coordinator, "show", f"{base}:{task_file}")
    if shown.returncode != 0:
        raise IsolationError(f"task contract is missing at {base}: {task_file}")
    fields, error = task_frontmatter(shown.stdout)
    if error or fields is None:
        raise IsolationError(error or f"unreadable task contract: {task_file}")
    current = current_text
    if current is None:
        current, _ = _read_task_text(coordinator / task_file)
    current_fields, current_error = task_frontmatter(current)
    if current_error or current_fields is None:
        raise IsolationError(current_error or f"unreadable current task: {task_file}")
    if any(current_fields.get(key) != fields.get(key) for key in MEMBER_IMMUTABLE_FIELDS):
        raise IsolationError(f"current task contract differs from {base}: {task_file}")
    if fields.get("repo") != member:
        raise IsolationError(f"{task_file} is not a task for member {member}")
    files = fields.get("files")
    if not isinstance(files, list) or not files:
        raise IsolationError(f"{task_file} declares no files")
    return str(fields.get("title", "")), {relative_posix(str(path)) for path in files}


def _prove_member_commit(
    repo: Path, commit: str, parent: str, subject: str, body: str, allowed: Set[str]
) -> Optional[str]:
    found_parent, error = _single_parent(repo, commit)
    if error or found_parent != parent:
        return error or f"commit parent is not {parent}"
    changed = set(git_output(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", "--no-renames",
                             parent, commit).splitlines())
    if not changed:
        return "commit changes nothing"
    undeclared = undeclared_paths(repo, parent, changed, allowed)
    if undeclared:
        return "undeclared paths: " + ", ".join(undeclared)
    if git_output(repo, "log", "-1", "--format=%s", commit) != subject:
        return f"subject is not {subject!r}"
    if git_output(repo, "log", "-1", "--format=%b", commit) != body.strip():
        return "body is not the member landing block"
    return None


def _commit_member_source(sidecar: Path, journal: Dict[str, object], allowed: Set[str]) -> str:
    member_base = str(journal["member_base"])
    pending = uncommitted_paths(sidecar)
    if pending:
        if current_sha(sidecar) != member_base:
            raise IsolationError("dirty member source HEAD must equal the member base")
        undeclared = undeclared_paths(sidecar, member_base, pending, allowed)
        if undeclared:
            raise IsolationError("undeclared paths: " + ", ".join(undeclared))
        body = member_commit_body(str(journal["task_file"]), sorted(pending), member_base, str(journal["base"]))
        # The paths and the body grow with the change set, so both go through
        # stdin: a Windows command line holds about 32 KiB.
        for arguments, text in (
            (("add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul"),
             "".join(f"{path}\0" for path in sorted(pending))),
            (("commit", "-q", "-F", "-"), _commit_message(str(journal["subject"]), body)),
        ):
            result = run_git(sidecar, *arguments, input=text)
            if result.returncode != 0:
                raise IsolationError((result.stderr or result.stdout).strip() or "git command failed")
    source = current_sha(sidecar)
    if source == member_base:
        raise IsolationError("no changes to land")
    paths = git_output(sidecar, "diff-tree", "--no-commit-id", "--name-only", "-r", "--no-renames",
                       member_base, source).splitlines()
    body = member_commit_body(str(journal["task_file"]), paths, member_base, str(journal["base"]))
    error = _prove_member_commit(sidecar, source, member_base, str(journal["subject"]), body, allowed)
    if error:
        raise IsolationError(f"member source commit proof failed: {error}")
    return source


def _pick_member_landing(bound: Path, journal: Dict[str, object]) -> str:
    if current_sha(bound) != journal["expected_parent"] or uncommitted_paths(bound):
        raise IsolationError("member bound checkout moved or is dirty before landing")
    picked = run_git(bound, "cherry-pick", str(journal["source"]))
    if picked.returncode != 0:
        run_git(bound, "cherry-pick", "--abort")
        detail = (picked.stderr or picked.stdout).strip() or "cherry-pick conflict"
        raise IsolationError(f"conflict: {detail}")
    return current_sha(bound)


def _prove_member_landing(bound: Path, journal: Dict[str, object], landing: str, allowed: Set[str]) -> Optional[str]:
    source = str(journal["source"])
    body = git_output(bound, "log", "-1", "--format=%b", source) + "\n"
    error = _prove_member_commit(bound, landing, str(journal["expected_parent"]),
                                 str(journal["subject"]), body, allowed)
    if error:
        return error
    if _tree_delta(bound, str(journal["expected_parent"]), landing) != _tree_delta(
            bound, str(journal["member_base"]), source):
        return "landing changes differ from the source commit"
    return None


def _write_member_record(coordinator: Path, journal: Dict[str, object]) -> str:
    task_file = str(journal["task_file"])
    task_path = coordinator / task_file
    _, mode = _read_task_text(task_path)
    stamped = _landed_task_text(_member_copy_text(journal, coordinator), str(journal["base"]))
    _replace_regular_file(task_path, stamped.encode("utf-8"), mode)
    record = (f"Task: {task_file}\nBase: {journal['base']}\n"
              f"Member: {journal['member']} {journal['landing']} {journal['member_base']}")
    git_output(coordinator, "add", "--", task_file)
    git_output(coordinator, "commit", "-q", "-m", str(journal["subject"]), "-m", record)
    return current_sha(coordinator)


def _existing_member_record(coordinator: Path, journal: Dict[str, object]) -> Optional[str]:
    task_file = str(journal["task_file"])
    body = (f"Task: {task_file}\nBase: {journal['base']}\n"
            f"Member: {journal['member']} {journal['landing']} {journal['member_base']}")
    for sha, subject, found_body in _first_parent_records(coordinator, "HEAD"):
        if subject != journal["subject"] or found_body != body:
            continue
        parent, error = _single_parent(coordinator, sha)
        if error or parent is None:
            continue
        changed = set(git_output(coordinator, "diff-tree", "--no-commit-id", "--name-only", "-r",
                                 "--no-renames", parent, sha).splitlines())
        if changed == {task_file}:
            return sha
    return None


def _finish_member_landing(
    coordinator: Path, path: Path, journal: Dict[str, object], *, recovery: bool = False
) -> Dict[str, object]:
    _coordinator_clean_for_record(coordinator, journal if recovery else None)
    record = _write_member_record(coordinator, journal)
    path.unlink()
    return {"commit": record, "landing": journal["landing"], "member": journal["member"],
            "mode": "member", "source_commit": journal["source"], "state": "landed"}


def land_member(
    coordinator: Path, member: str, task_id: str, title: str, task_file: str, base: str, member_base: str
) -> Dict[str, object]:
    """Land a member task: member product commit first, then the coordinator record.

    A journal in the coordinator Git directory is written before the member
    branch moves, so recover_member_landing never lands the same work twice.
    A conflict keeps the source commit on its task sidecar for retry; the bound
    member branch and coordinator stay unchanged.
    """
    coordinator = require_directory(coordinator, "coordinator")
    _require_member_coordinator_branch(coordinator)
    task_file = relative_posix(task_file)
    with _member_landing_lock(coordinator):
        path = _member_journal_path(coordinator, task_id)
        if os.path.lexists(path):
            raise IsolationError(f"a member landing is pending for {task_id}; run recover_member_landing first")
        for pending in sorted(path.parent.glob("*.json")):
            if json.loads(pending.read_text(encoding="utf-8"))["member"] == member:
                raise IsolationError(
                    f"member {member} has pending landing {pending.stem}; run recover_member_landing first"
                )
        require_no_member_rebase(coordinator, member)
        checkout, project, _ = _member_context(coordinator, member)
        bound = Path(member_bound_checkout(coordinator, member)["checkout"])
        sidecar = sidecar_root(checkout, "task", f"{project}-{task_id}")
        if require_attached(sidecar) != member_task_branch_name(project, task_id):
            raise IsolationError(f"member task sidecar is not on its task branch: {sidecar}")
        resolved_base = require_commit(coordinator, require_full_sha(base))
        contract_title, allowed = _member_contract(coordinator, resolved_base, task_file, member)
        if title != contract_title:
            raise IsolationError(f"title does not match the task contract: {contract_title!r}")
        _coordinator_clean_for_record(coordinator)
        member_base = require_full_sha(member_base)
        authorization = run_git(checkout, "rev-parse", "--verify", "--quiet",
                                member_task_authorization_ref(project, task_id)).stdout.strip()
        if authorization != member_base:
            raise IsolationError(f"member task {task_id} is not authorized at its member base")
        journal: Dict[str, object] = {
            "base": resolved_base, "copy": str(member_task_copy(sidecar, task_file)), "member": member,
            "member_base": member_base, "subject": task_commit_subject(task_id, title),
            "task_file": task_file, "task_id": task_id,
        }
        _member_copy_text(journal, coordinator)
        journal["source"] = _commit_member_source(sidecar, journal, allowed)
        journal["expected_parent"] = current_sha(bound)
        journal["landing"] = None
        _record_member_journal(path, journal)
        try:
            landing = _pick_member_landing(bound, journal)
        except IsolationError:
            path.unlink()
            raise
        error = _prove_member_landing(bound, journal, landing, allowed)
        if error:
            raise IsolationError(f"member landing proof failed: {error}; the journal keeps it for recovery")
        journal["landing"] = landing
        _record_member_journal(path, journal)
        return _finish_member_landing(coordinator, path, journal)


def recover_member_landing(coordinator: Path, task_id: str) -> Dict[str, object]:
    """Finish an interrupted member landing from its journal, never picking twice."""
    coordinator = require_directory(coordinator, "coordinator")
    path = _member_journal_path(coordinator, task_id)
    if not os.path.lexists(path):
        return {"state": "none"}
    _require_member_coordinator_branch(coordinator)
    with _member_landing_lock(coordinator):
        if not os.path.lexists(path):
            return {"state": "none"}
        journal = json.loads(path.read_text(encoding="utf-8"))
        member = str(journal["member"])
        bound = Path(member_bound_checkout(coordinator, member)["checkout"])
        _, allowed = _member_contract(coordinator, str(journal["base"]), str(journal["task_file"]), member)
        if journal.get("landing"):
            record = _existing_member_record(coordinator, journal)
            if record:
                path.unlink()
                return {"commit": record, "landing": journal["landing"], "member": member,
                        "mode": "member", "source_commit": journal["source"], "state": "landed"}
            if current_sha(bound) != journal["landing"]:
                raise IsolationError("the member bound branch moved after the landing journal was written")
            _require_first_parent_commit(bound, current_sha(bound), str(journal["landing"]))
            error = _prove_member_landing(bound, journal, str(journal["landing"]), allowed)
            if error:
                raise IsolationError(f"member landing proof failed: {error}")
        if not journal.get("landing"):
            tip = current_sha(bound)
            if tip == journal["expected_parent"]:
                landing = _pick_member_landing(bound, journal)
            elif _prove_member_landing(bound, journal, tip, allowed) is None:
                landing = tip
            else:
                raise IsolationError("the member bound branch moved after the landing journal was written")
            error = _prove_member_landing(bound, journal, landing, allowed)
            if error:
                raise IsolationError(f"member landing proof failed: {error}")
            journal["landing"] = landing
            _record_member_journal(path, journal)
        return _finish_member_landing(coordinator, path, journal, recovery=True)


LATE_PANEL_BRANCH = re.compile(r"chore/verify-wave-([1-9][0-9]*)-cycle-([1-9][0-9]*)-panel-([a-z][a-z0-9]*)")


_LATE_STATUS_LINE = re.compile(rb"(?m)^status: (?:active|blocked)(?:[ \t]+#[^\n]*)?[ \t]*$")


def _late_state_header(header: bytes) -> Tuple[bytes, ...]:
    """The STATE text before its Log, split around a single active or blocked status line.

    Stopping to ask the owner records build/blocked and resuming records build/active again, and the
    transition rewrites the whole line. Any other status value, more than one status line, or a status
    line the STATE parser would split further stays whole, so the comparison with the review base
    refuses it."""
    found = list(_LATE_STATUS_LINE.finditer(header))
    if len(found) != 1 or len(found[0].group().decode("utf-8", "replace").splitlines()) != 1:
        return (header,)
    return header[:found[0].start()], header[found[0].end():]


def late_wave_panel_publication(primary: Path, base: str, head: str, wave: int, cycle: int) -> Dict[str, object]:
    """Prove a named full wave panel can still review its original snapshot at a later HEAD.

    The commits after ``base`` may only append the STATE Log (moving the build status between
    active and blocked while the owner is asked), append this cycle's repair wave to
    PLAN.md, add its pending repair tasks, commit the cycle's canonical review exactly as its
    native reviewer published it, and pin the project runtime in a commit of its own. Product, member locks, task contracts and review inputs stay as
    reviewed, so the panel still reviews ``base`` while its outputs publish at ``head``."""
    if __package__:
        from . import archive_milestone
    else:
        import archive_milestone

    wave, cycle = str(int(wave)), str(int(cycle))
    base = require_commit(primary, require_full_sha(base))
    require_bound(primary)
    if current_sha(primary) != require_full_sha(head) or base == head:
        raise IsolationError("late panel requires the exact later primary HEAD")
    if run_git(primary, "merge-base", "--is-ancestor", base, head).returncode != 0:
        raise IsolationError("late panel review base is not an ancestor of the primary HEAD")
    plan_path, state_path = ".project/plan/PLAN.md", ".project/STATE.md"
    original_plan = _git_file(primary, base, plan_path).decode("utf-8")
    config = archive_milestone.plan_review_panel_config(original_plan)
    _, depths = archive_milestone.plan_wave_depths(original_plan)
    if depths.get(int(wave)) != "full" or config.get("mode") != "named":
        raise IsolationError("late panel requires a named panel on an original full wave")
    prefix = f".project/review/wave-{wave}.cycle{cycle}"
    canonical = prefix + ".md"
    panel_paths = {f"{prefix}.panel.{name}.md" for name in config["families"]} | {f"{prefix}.panel.md"}
    if uncommitted_paths(primary) - panel_paths:
        raise IsolationError("late panel found uncommitted primary paths outside its panel outputs")

    original_state, log, _ = _git_file(primary, base, state_path).partition(b"\n## Log\n")
    if not log:
        raise IsolationError("late panel could not identify the original STATE Log")
    state, _, _ = _pipeline_state_module().load_state(primary)
    if (state.phase, state.status) != ("build", "active"):
        raise IsolationError("late panel requires build/active")
    repair_suffix = f"-fix-wave-{wave}-cycle-{cycle}.md"
    repair_section = re.compile(rf"(?m)^## Wave ([1-9][0-9]*) — fix wave {wave} cycle {cycle} review findings\n"
                                r"(?:(?!^## ).)*", re.S)
    repair_waves: Set[int] = set()
    canonical_commits = 0
    parent = base
    for commit in git_output(primary, "rev-list", "--reverse", "--first-parent", f"{base}..{head}").splitlines():
        if git_output(primary, "show", "-s", "--format=%P", commit) != parent:
            raise IsolationError("late panel requires linear bookkeeping history after the review base")
        changed = _git_paths(primary, "diff", "--no-renames", "--name-only", "-z", parent, commit, "--")
        for path in changed:
            if path == state_path:
                revised_head, revised_log, revised_tail = _git_file(primary, commit, path).partition(b"\n## Log\n")
                parent_tail = _git_file(primary, parent, path).partition(b"\n## Log\n")[2]
                if (revised_log != log or not revised_tail.startswith(parent_tail)
                        or _late_state_header(revised_head) != _late_state_header(original_state)):
                    raise IsolationError("late panel only permits appended STATE Log entries "
                                         "and a build status between active and blocked")
            elif path == plan_path:
                revised = _git_file(primary, commit, path).decode("utf-8")
                if revised != original_plan:
                    restored, count = repair_section.subn("", revised)
                    added = [int(found) for found in repair_section.findall(revised)]
                    if count != 1 or restored != original_plan or added[0] in depths:
                        raise IsolationError("late panel refuses changes to the original review plan")
                    repair_waves.add(added[0])
            elif path == canonical:
                canonical_commits += 1  # published once; its exact bytes are proven below
            elif re.fullmatch(r"\.project/tasks/T[0-9]{3}" + re.escape(repair_suffix), path):
                if run_git(primary, "cat-file", "-e", f"{parent}:{path}").returncode == 0:
                    raise IsolationError("late panel refuses changes to a recorded repair task")
                task, _ = task_frontmatter(_git_file(primary, commit, path).decode("utf-8"))
                repair_wave = str(task.get("wave")) if task is not None else ""
                if (task is None or task.get("status") != "pending" or not repair_wave.isdigit()
                        or int(repair_wave) in depths):
                    raise IsolationError("late panel only permits creation of a pending repair from this cycle")
                repair_waves.add(int(repair_wave))
            elif path == ".gsd-path/runtime.json" and changed == {path}:
                continue  # a pin-only commit selects the runtime that runs this recovery
            else:
                raise IsolationError(f"late panel refuses intervening change to {path}")
        parent = commit
    if canonical_commits != 1 or len(repair_waves) > 1:
        raise IsolationError("late panel requires one publication of the canonical review and one repair wave")
    report = _git_file(primary, head, canonical)
    if _real_file(primary, canonical, "canonical wave review").read_bytes() != report:
        raise IsolationError("late panel canonical review differs from the publication HEAD")
    digest = _sha256(report)
    receipts = common_git_dir(primary) / "gsd-path" / "staged-review"
    identity = {"schema": "gsd-path/staged-review/v1", "stage": "staged", "publisher": "parent", "base": base,
                "assignment": f"review_wave_{wave}_cycle_{cycle}", "branch": verify_branch_name(f"wave-{wave}-cycle-{cycle}"),
                "source": canonical, "sha256": digest}
    staged = any(all(receipt.get(k) == v for k, v in identity.items())
                 for receipt in (_read_collect_journal(path) for path in sorted(receipts.glob("*.json"))))
    collections = common_git_dir(primary) / "gsd-path" / "collect-artifact"
    collected = staged or any(
        journal.get("stage") == "complete" and journal.get("primary_worktree") == str(primary)
        and journal.get("base") == base and journal.get("destination") == canonical
        and journal.get("sha256") == digest and "publication_head" not in journal
        for journal in (_validated_collect_journal(primary, path, allow_complete_from_other_worktree=True)
                        for path in sorted(collections.glob("*.json"))))
    if not collected:
        raise IsolationError("late panel requires the original stage or collection receipt of the exact committed review")
    return {"publication_head": head, "review_sha256": digest, "families": list(config["families"]),
            "panel": f"{prefix}.panel.md", "prefix": prefix}


def _late_wave_panel(primary: Path, base: str, head: str, branch: str) -> Dict[str, str]:
    """The late publication proof for one named family sidecar branch."""
    match = LATE_PANEL_BRANCH.fullmatch(branch)
    if match is None:
        raise IsolationError("late publication is only for named wave panel sidecars")
    wave, cycle, family = match.groups()
    proof = late_wave_panel_publication(primary, base, head, int(wave), int(cycle))
    if family not in proof["families"]:
        raise IsolationError("late panel requires a family named by the original plan")
    return {"publication_head": head, "review_sha256": str(proof["review_sha256"]),
            "source": f"{proof['prefix']}.panel.{family}.md",
            "assignment": f"review_wave_{wave}_cycle_{cycle}_panel_{family}"}


def isolate_verify(primary: Path, base: str, name: str, historical_task: Optional[str] = None,
                   *, publication_head: Optional[str] = None) -> Dict[str, object]:
    primary = require_directory(primary, "primary worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    bound = require_bound(primary)
    resolved_base = require_commit(primary, require_full_sha(base))
    branch = verify_branch_name(name)
    late_panel = {}
    if publication_head is not None:
        if historical_task is not None:
            raise IsolationError("late wave panel and historical task Verify are distinct")
        late_panel = _late_wave_panel(primary, resolved_base, publication_head, branch)
    elif historical_task is not None:
        reports = recover(primary, Path(".project/tasks"))["tasks"]
        matches = [report for report in reports if report.get("task_id") == historical_task]
        if (len(matches) != 1 or matches[0].get("verdict") != "recovered"
                or matches[0].get("commit") != resolved_base):
            raise IsolationError("historical verification requires this task's recovery-proven landing")
    elif current_sha(primary) != resolved_base:
        raise IsolationError("verify isolation requires primary HEAD to equal the recorded base")
    product_dirt = sorted(
        path for path in uncommitted_paths(primary) if not path.startswith(".project/")
    )
    if product_dirt:
        raise IsolationError(
            "verify isolation refuses non-.project primary changes: "
            + ", ".join(product_dirt)
        )
    destination = sidecar_root(primary, "verify", name, pin=True)
    create_named_worktree(primary, branch, destination, resolved_base)
    return {
        **late_panel,
        "base": resolved_base,
        "bound_branch": bound,
        "branch": branch,
        "detached": False,
        "kind": "verify",
        "mode": "sidecar",
        "worktree": str(destination),
    }


def check_member_verify_collision(entries: Sequence[Dict[str, str]], sidecar_name: str) -> None:
    if any(item["name"] == sidecar_name for item in entries):
        raise IsolationError(
            f"locked member {sidecar_name} collides with coordinator Verify sidecar folder {sidecar_name}"
        )


def isolate_member_verify(coordinator: Path, sidecar: Path) -> Dict[str, Dict[str, str]]:
    """Check out each locked member's bound tip beside the coordinator verify sidecar."""
    try:
        import members
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import members
    lock = coordinator / members.LOCK_PATH
    entries = json.loads(lock.read_text(encoding="utf-8"))["members"] if lock.is_file() else []
    check_member_verify_collision(entries, sidecar.name)
    for item in entries:
        _require_no_member_inspection(coordinator, str(item["name"]), sidecar.parent / str(item["name"]))
    created: Dict[str, Dict[str, str]] = {}
    try:
        for item in entries:
            checkout, project, entry = _member_context(coordinator, item["name"])
            tip = git_output(checkout, "rev-parse", "--verify", f"refs/heads/{entry['branch']}^{{commit}}")
            branch = verify_branch_name(project + "-" + str(entry["name"]))
            destination = sidecar.parent / entry["name"]
            create_named_worktree(checkout, branch, destination, tip, bound=entry["branch"])
            # Registered before Prepare so a failed provisioning retires with
            # the loop's existing cleanup (#463).
            created[entry["name"]] = {"checkout": str(checkout), "worktree": str(destination),
                                     "branch": branch, "tip": tip}
            run_member_prepare(coordinator, entry["name"], destination)
    except BaseException:
        retire_member_verify(created)
        raise
    return created


def _require_no_member_inspection(coordinator: Path, member: str, destination: Path) -> None:
    """Refuse project Verify while a member inspection still holds the member's ../<member> sibling.

    Both layouts share that folder. The inspect branch's creation reflog names
    its assignment, so the message gives the exact retirement; nothing is removed."""
    coordinator = require_directory(coordinator, "coordinator")
    checkout, project, _ = _member_context(coordinator, member)
    branch = member_inspect_branch_name(project, member)
    owner = _member_inspect_owner(checkout, branch)
    if owner is None or owner["owner"] is None:
        return
    registered = _registered_worktrees(checkout)
    held = next((path for path, ref in registered.items() if ref == f"refs/heads/{branch}"), destination)
    command = " ".join(shlex.quote(part) for part in (
        "python3", "-B", str(Path(__file__).resolve()), "retire-member-inspect",
        "--repo", str(coordinator), "--member", member, "--name", str(owner["owner"]),
    ))
    raise IsolationError(
        f"member {member} is still held by inspection {owner['owner']} on {branch} at {held}; "
        f"finish that inspection, or retire it with: {command}"
    )


def _member_verify_sidecar(record: Dict[str, str]) -> Tuple[Path, Path, str]:
    checkout = Path(record["checkout"])
    destination = Path(record["worktree"])
    branch = record["branch"]
    registered = _registered_worktrees(checkout)
    if (destination.is_symlink() or not destination.is_dir()
            or destination.resolve() not in registered
            or worktree_root(destination) != destination.resolve()
            or common_git_dir(destination) != common_git_dir(checkout)):
        raise IsolationError(f"member Verify sidecar ownership changed: {destination}")
    return checkout, destination, branch


def retire_member_verify(created: Dict[str, Dict[str, str]]) -> None:
    """Remove the member siblings of a coordinator verify sidecar; they hold no output."""
    for record in reversed(list(created.values())):
        checkout, destination, branch = _member_verify_sidecar(record)
        _remove_worktree(checkout, destination, True)
        git_output(checkout, "branch", "-D", branch)
        release_workspace_quietly(checkout)


def check_member_verify(created: Dict[str, Dict[str, str]]) -> None:
    for record in created.values():
        _, destination, _ = _member_verify_sidecar(record)
        if require_attached(destination) != record["branch"]:
            raise IsolationError(f"member Verify sidecar branch changed: {destination}")
        if current_sha(destination) != record["tip"]:
            raise IsolationError(f"member Verify sidecar HEAD changed: {destination}")


# Member inspection pairs one coordinator artifact sidecar per assignment
# (isolate_verify) with a read-only member checkout at its sibling ../<member>,
# pinned at the frozen member commit. The fixed member branch admits one owner
# at a time; its reflog creation entry names that owner, so retirement and
# recovery need no other receipt.
MEMBER_INSPECT_REFLOG = "member inspect "
# Folders that project Verify already claims beside its sidecar.
MEMBER_INSPECT_RESERVED = frozenset({"project-verify"})


def member_inspect_branch_name(project: str, member: str) -> str:
    """The member's fixed inspect branch, distinct from project Verify's chore/verify-<project>-<member>."""
    return VERIFY_BRANCH_PREFIX + _common.branch_slug(
        f"{project}-inspect-{validate_name(member, 'member name')}"
    )


def check_member_inspect_layout(members: Sequence[str], names: Sequence[str]) -> None:
    """Refuse artifact sidecar names and member folders that would share one verify folder."""
    folders: Dict[str, str] = {}
    for name in names:
        folder = _common.branch_slug(validate_name(name, "inspect sidecar name"))
        if folder in folders or folder in MEMBER_INSPECT_RESERVED:
            raise IsolationError(f"inspect sidecar {name} collides with sidecar folder {folder}")
        folders[folder] = name
    seen: Set[str] = set()
    for member in members:
        validate_name(member, "member name")
        if member in seen:
            raise IsolationError(f"member {member} is named twice")
        if member in folders or member in MEMBER_INSPECT_RESERVED:
            raise IsolationError(f"member {member} collides with coordinator sidecar folder {member}")
        seen.add(member)


def _member_inspect_checkout(coordinator: Path, member: str) -> Tuple[Path, str]:
    """The registered member checkout and project; the team's own tree may be dirty."""
    checkout, project = member_checkout(coordinator, member)
    if worktree_root(checkout) != checkout:
        raise IsolationError(f"member checkout must be its Git root: {checkout}")
    return checkout, project


def _member_inspect_pin(checkout: Path, member: str, pin: str, *, exists: bool = True) -> str:
    if not re.fullmatch(r"[0-9a-f]{40}", pin):
        raise IsolationError(f"member {member} inspection pin must be a full 40-character SHA: {pin}")
    if exists:
        resolved = run_git(checkout, "rev-parse", "--verify", "--quiet", f"{pin}^{{commit}}")
        if resolved.returncode != 0 or resolved.stdout.strip() != pin:
            raise IsolationError(f"member {member} inspection pin is not a commit in {checkout}: {pin}")
    return pin


def _member_inspect_owner(checkout: Path, branch: str) -> Optional[Dict[str, object]]:
    """The fixed branch's tip, creating owner, and creation commit; None when it is absent."""
    ref = f"refs/heads/{branch}"
    tip = _optional_ref(checkout, ref)
    if tip is None:
        return None
    shown = run_git(checkout, "reflog", "show", "--format=%H%x09%gs", ref)
    entries = [line.split("\t", 1) for line in shown.stdout.splitlines()] if shown.returncode == 0 else []
    created = entries[-1] if entries else []
    owned = len(created) == 2 and created[1].startswith(MEMBER_INSPECT_REFLOG)
    return {
        "created": created[0] if owned else None,
        "moved": len(entries) != 1 or created[0] != tip,
        "owner": created[1][len(MEMBER_INSPECT_REFLOG):] if owned else None,
        "tip": tip,
    }


def _require_member_inspect_owner(
    owner: Dict[str, object], member: str, branch: str, name: str, pin: Optional[str]
) -> str:
    if owner["owner"] is None:
        raise IsolationError(f"member {member} branch {branch} has no inspect creation record; preserving it")
    if owner["owner"] != name:
        raise IsolationError(f"member {member} inspect sidecar is held by {owner['owner']}, not {name}")
    if owner["moved"]:
        raise IsolationError(f"member {member} inspect branch {branch} moved after its creation; preserving it")
    if pin is not None and owner["created"] != pin:
        raise IsolationError(
            f"member {member} inspect sidecar is pinned at {owner['created']}, not {pin}; preserving it"
        )
    return str(owner["created"])


def _require_inspect_sidecar(repo: Path, path: Path, branch: str, head: str, label: str) -> None:
    """`path` is `repo`'s own linked worktree, attached to `branch` at `head`."""
    if path.is_symlink() or not path.is_dir():
        raise IsolationError(f"{label} is missing or not a real directory: {path}")
    registered = _registered_worktrees(repo)
    if (path.resolve() not in registered or worktree_root(path) != path.resolve()
            or common_git_dir(path) != common_git_dir(repo)):
        raise IsolationError(f"{label} ownership changed: {path}")
    if registered[path.resolve()] != f"refs/heads/{branch}" or require_attached(path) != branch:
        raise IsolationError(f"{label} branch changed: {path}")
    if current_sha(path) != head:
        raise IsolationError(f"{label} HEAD changed: {path}")


def _member_inspect_record(
    artifact: Dict[str, object], name: str, member: str, pin: str,
    checkout: Path, destination: Path, branch: str,
) -> Dict[str, object]:
    # Top-level fields are isolate_verify's artifact sidecar; member_sidecar keeps
    # the member Verify record shape for the read-only command checkout.
    return {
        **artifact, "member": member, "name": name, "pin": pin,
        "member_sidecar": {"branch": branch, "checkout": str(checkout), "tip": pin,
                           "worktree": str(destination)},
    }


def isolate_member_inspect(coordinator: Path, member: str, base: str, pin: str, name: str) -> Dict[str, object]:
    """Create one inspection assignment: its artifact sidecar and the pinned member sibling.

    No member lock, bound branch, fetch, or push. A second assignment of the
    same member waits until the first one's sibling is retired."""
    coordinator = require_directory(coordinator, "coordinator")
    check_member_inspect_layout([member], [name])
    checkout, project = _member_inspect_checkout(coordinator, member)
    pin = _member_inspect_pin(checkout, member, pin)
    branch = member_inspect_branch_name(project, member)
    default = member_default_branch(coordinator, member)
    owner = _member_inspect_owner(checkout, branch)
    if owner is not None and owner["owner"] is None:
        raise IsolationError(f"member {member} branch {branch} has no inspect creation record; preserving it")
    if owner is not None:
        raise IsolationError(f"member {member} inspect sidecar is already held by {owner['owner']}; retire it first")
    artifact = isolate_verify(coordinator, base, name)
    destination = Path(str(artifact["worktree"])).parent.resolve() / member
    try:
        holder = _registered_worktrees(checkout).get(destination)
        if holder is not None or os.path.lexists(destination):
            held = f" by {holder}" if holder else ""
            raise IsolationError(f"member {member} inspect path is already in use{held}: {destination}")
        create_named_worktree(checkout, branch, destination, pin, bound=default,
                              reflog=MEMBER_INSPECT_REFLOG + name)
    except BaseException as error:
        try:
            retire_unused_verify(coordinator, Path(str(artifact["worktree"])),
                                 str(artifact["base"]), str(artifact["branch"]))
        except IsolationError as cleanup:
            raise IsolationError(f"{error}; inspect artifact sidecar kept: {cleanup}") from error
        raise
    return _member_inspect_record(artifact, name, member, pin, checkout, destination, branch)


def _held_member_inspect(coordinator: Path, member: str, base: str, pin: str, name: str) -> Dict[str, object]:
    """One assignment's exact base, pin, branches, and owner; the member sibling's tree is not judged."""
    coordinator = require_directory(coordinator, "coordinator")
    if worktree_root(coordinator) != coordinator:
        raise IsolationError(f"primary is not its Git root: {coordinator}")
    check_member_inspect_layout([member], [name])
    checkout, project = _member_inspect_checkout(coordinator, member)
    pin = _member_inspect_pin(checkout, member, pin)
    resolved_base = require_commit(coordinator, require_full_sha(base))
    bound = require_bound(coordinator)
    if current_sha(coordinator) != resolved_base:
        raise IsolationError("member inspection requires coordinator HEAD to equal the recorded base")
    artifact_branch = verify_branch_name(name)
    artifact = sidecar_root(coordinator, "verify", name)
    _require_inspect_sidecar(coordinator, artifact, artifact_branch, resolved_base,
                             f"inspect artifact sidecar {name}")
    branch = member_inspect_branch_name(project, member)
    owner = _member_inspect_owner(checkout, branch)
    if owner is None:
        raise IsolationError(f"member {member} inspect sidecar is missing: {branch}")
    _require_member_inspect_owner(owner, member, branch, name, pin)
    destination = artifact.parent.resolve() / member
    _require_inspect_sidecar(checkout, destination, branch, pin, f"member {member} inspect sidecar")
    artifact_record: Dict[str, object] = {
        "base": resolved_base, "bound_branch": bound, "branch": artifact_branch, "detached": False,
        "kind": "verify", "mode": "sidecar", "worktree": str(artifact),
    }
    return {"coordinator": coordinator,
            "record": _member_inspect_record(artifact_record, name, member, pin, checkout, destination, branch)}


def check_member_inspect(coordinator: Path, member: str, base: str, pin: str, name: str) -> Dict[str, object]:
    """Prove one assignment still holds its exact base, pin, branches, owner, and no unknown changes."""
    record = _held_member_inspect(coordinator, member, base, pin, name)["record"]
    dirt = uncommitted_paths(Path(record["member_sidecar"]["worktree"]))
    if dirt:
        raise IsolationError(f"member {member} inspect sidecar has unknown changes: " + ", ".join(sorted(dirt)))
    return record


def discard_member_inspect_output(
    coordinator: Path, member: str, base: str, pin: str, name: str, paths: Sequence[str], reason: str
) -> Dict[str, object]:
    """Delete a reviewed, exact list of command output from one assignment's pinned member sibling.

    The sibling holds no artifact, so every tracked, staged, or .project/ change is refused.
    """
    held = _held_member_inspect(coordinator, member, base, pin, name)
    sibling = held["record"]["member_sidecar"]
    result = _discard_untracked(held["coordinator"], Path(sibling["worktree"]), sibling["branch"],
                                sibling["tip"], paths, reason, artifacts=False)
    return {**result, "member": member, "name": name}


def _retire_member_inspect_sidecar(
    checkout: Path, member: str, branch: str, destination: Path, name: str, pin: Optional[str]
) -> Dict[str, object]:
    record: Dict[str, object] = {"branch": branch, "worktree": str(destination)}
    owner = _member_inspect_owner(checkout, branch)
    if owner is None or owner["owner"] != name:
        # Absent, another assignment's, or foreign: never touch it.
        return {**record, "owner": None if owner is None else owner["owner"],
                "reason": "already-absent" if owner is None else "not-owned"}
    pin = _require_member_inspect_owner(owner, member, branch, name, pin)
    ref = f"refs/heads/{branch}"
    registered = _registered_worktrees(checkout)
    holders = [path for path, held in registered.items() if held == ref]
    if holders and holders != [destination]:
        raise IsolationError(f"member {member} inspect branch is checked out outside its sidecar: {holders[0]}")
    if registered.get(destination, ref) != ref:
        raise IsolationError(f"member {member} inspect sidecar branch changed; preserving it: {destination}")
    label = f"member {member} inspect sidecar"
    if holders:
        if os.path.lexists(destination):
            _require_inspect_sidecar(checkout, destination, branch, pin, label)
            dirt = uncommitted_paths(destination)
            if dirt:
                raise IsolationError(f"{label} has unknown changes; preserving it: " + ", ".join(sorted(dirt)))
        _remove_worktree(checkout, destination, False)
    elif destination.is_dir() and not destination.is_symlink():
        with contextlib.suppress(OSError):
            destination.rmdir()  # only the empty folder an interrupted reservation leaves
    deleted = run_git(checkout, "update-ref", "-d", ref, pin)
    if deleted.returncode != 0:
        raise IsolationError((deleted.stderr or deleted.stdout).strip() or f"could not delete {branch}")
    release_workspace_quietly(checkout)
    return {**record, "owner": name, "pin": pin, "reason": "removed"}


def _retire_member_inspect_artifact(coordinator: Path, path: Path, name: str, base: Optional[str]) -> Dict[str, object]:
    branch = verify_branch_name(name)
    if base is not None:
        return retire_unused_verify(coordinator, path, base, branch)
    if _optional_ref(coordinator, f"refs/heads/{branch}") is None:
        if os.path.lexists(path):
            raise IsolationError(f"inspect artifact path is not an owned sidecar: {path}")
        return {"bound_branch": require_attached(coordinator), "branch": branch, "retired": True,
                "reason": "already-absent", "worktree": str(path)}
    # Without a receipt the branch's creation reflog proves the base.
    return retire_stale_verify(coordinator, path, branch)


def retire_member_inspect(
    coordinator: Path, member: str, name: str, base: Optional[str] = None,
    pin: Optional[str] = None, keep_artifact: bool = False,
) -> Dict[str, object]:
    """Retire one assignment's member sibling, then its artifact sidecar unless kept for collection.

    Base and pin default to the branches' creation records, so a lost receipt
    still retires deterministically. Another owner's sidecar is left alone;
    moved refs and unknown changes are kept and refused, never forced."""
    coordinator = require_directory(coordinator, "coordinator")
    if worktree_root(coordinator) != coordinator:
        raise IsolationError(f"primary is not its Git root: {coordinator}")
    check_member_inspect_layout([member], [name])
    checkout, project = _member_inspect_checkout(coordinator, member)
    if pin is not None:
        pin = _member_inspect_pin(checkout, member, pin, exists=False)
    artifact = sidecar_root(coordinator, "verify", name)
    sidecar = _retire_member_inspect_sidecar(
        checkout, member, member_inspect_branch_name(project, member),
        artifact.parent.resolve() / member, name, pin,
    )
    if keep_artifact:
        retired: Dict[str, object] = {"branch": verify_branch_name(name), "reason": "kept",
                                      "retired": False, "worktree": str(artifact)}
    else:
        retired = _retire_member_inspect_artifact(coordinator, artifact, name, base)
    return {"artifact": retired, "member": member, "member_sidecar": sidecar, "name": name}


def clean_verify(primary: Path, worktree: Path, base: str, branch: str) -> Dict[str, object]:
    """Discard command-created files only in the named verification sidecar."""
    primary = require_directory(primary, "primary worktree")
    worktree = require_directory(worktree, "verification worktree")
    if worktree == primary or not branch.startswith(VERIFY_BRANCH_PREFIX):
        raise IsolationError("verification cleanup requires a sidecar branch")
    if worktree != _sidecar_path_for_branch(primary, branch):
        raise IsolationError("verification cleanup path differs from its branch")
    if worktree_root(worktree) != worktree or common_git_dir(worktree) != common_git_dir(primary):
        raise IsolationError("verification cleanup requires the primary repository's sidecar")
    if require_attached(worktree) != branch:
        raise IsolationError("verification cleanup branch changed")
    expected = require_commit(primary, require_full_sha(base))
    if current_sha(primary) != expected or current_sha(worktree) != expected:
        raise IsolationError("verification cleanup HEAD changed")
    git_output(worktree, "restore", "--source=HEAD", "--staged", "--worktree", "--", ".")
    removed = git_output(worktree, "clean", "-fdx", "--", ".")
    return {"worktree": str(worktree), "branch": branch, "base": expected, "removed": removed}


# Inspect children run project commands themselves, so their sidecars get no
# clean_verify: an untracked file may be an input the child measured, not only
# output. Extra paths are refused; an exact, reviewed list of command output may
# be discarded. Paths under .project/ are pipeline artifacts and never discarded.
INSPECT_BRANCH_PREFIX = VERIFY_BRANCH_PREFIX + "inspect-"
INSPECT_DISCARD_SCHEMA = "gsd-path/inspect-discard/v1"
PROJECT_PREFIX = ".project/"


def _git_paths(repo: Path, *arguments: str) -> Set[str]:
    """NUL-separated paths from git, unquoted and unstripped."""
    result = run_git(repo, *arguments)
    if result.returncode != 0:
        raise IsolationError((result.stderr or result.stdout).strip() or "git command failed")
    return {path for path in result.stdout.split("\0") if path}


def _sidecar_changes(worktree: Path) -> Tuple[Set[str], Set[str]]:
    """(tracked or staged changes, untracked files) of a worktree; ignored files never count."""
    tracked = _git_paths(worktree, "diff", "-z", "--no-renames", "--name-only", "HEAD")
    tracked |= _git_paths(worktree, "diff", "-z", "--no-renames", "--name-only", "--cached")
    untracked = _git_paths(worktree, "ls-files", "-z", "--others", "--exclude-standard")
    return tracked, untracked


def _require_inspect_output_sidecar(primary: Path, worktree: Path, branch: str, base: str) -> Tuple[Path, Path, str]:
    """The primary's own inspect sidecar for `branch`, attached at the recorded base."""
    primary = require_directory(primary, "primary worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    if not branch.startswith(INSPECT_BRANCH_PREFIX):
        raise IsolationError(f"not an inspect sidecar branch: {branch}")
    expected = require_commit(primary, require_full_sha(base))
    if current_sha(primary) != expected:
        raise IsolationError("primary worktree HEAD differs from the recorded base")
    if worktree.is_symlink() or not worktree.is_dir():
        raise IsolationError(f"inspect sidecar is missing or not a real directory: {worktree}")
    resolved = worktree.resolve()
    if resolved != _sidecar_path_for_branch(primary, branch):
        raise IsolationError("inspect sidecar path differs from its branch")
    if worktree_root(resolved) != resolved or common_git_dir(resolved) != common_git_dir(primary):
        raise IsolationError("inspect sidecar is not the primary repository's own worktree")
    if _registered_worktrees(primary).get(resolved) != f"refs/heads/{branch}" or require_attached(resolved) != branch:
        raise IsolationError("inspect sidecar branch changed")
    if current_sha(resolved) != expected:
        raise IsolationError("inspect sidecar HEAD differs from the recorded base")
    return primary, resolved, expected


def check_inspect_output(primary: Path, worktree: Path, branch: str, base: str, artifact: str) -> Dict[str, object]:
    """Prove an inspect sidecar changed nothing but its assigned artifact, before any collection."""
    primary, worktree, expected = _require_inspect_output_sidecar(primary, worktree, branch, base)
    artifact = relative_posix(artifact)
    if not artifact.startswith(PROJECT_PREFIX):
        raise IsolationError(f"inspect artifact must be under {PROJECT_PREFIX}: {artifact}")
    tracked, untracked = _sidecar_changes(worktree)
    extra = sorted((tracked | untracked) - {artifact})
    if extra:
        raise IsolationError(
            f"inspect sidecar {branch} has paths beyond its artifact: {', '.join(extra)}; review them, "
            "and discard only pure command output with isolation.py discard-inspect-output"
        )
    return {"artifact": artifact, "base": expected, "branch": branch, "worktree": str(worktree)}


def _discard_journal(path: Path, request: Dict[str, object]) -> Optional[Dict[str, object]]:
    if not os.path.lexists(path):
        return None
    if path.is_symlink() or not path.is_file():
        raise IsolationError(f"inspect discard journal is not a real file: {path}")
    try:
        journal = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise IsolationError(f"inspect discard journal is unreadable: {path}") from error
    if (not isinstance(journal, dict) or any(journal.get(key) != value for key, value in request.items())
            or journal.get("stage") not in {"prepared", "complete"}):
        raise IsolationError(f"inspect discard journal does not match its request: {path}")
    return journal


def _require_discardable_file(worktree: Path, relative: str) -> Path:
    current = worktree
    for part in PurePosixPath(relative).parts[:-1]:
        current = current / part
        if current.is_symlink() or not current.is_dir():
            raise IsolationError(f"discard path has a symlinked or missing parent: {relative}")
    path = worktree / relative
    try:
        mode = os.lstat(path).st_mode
    except OSError as error:
        raise IsolationError(f"discard path cannot be read: {relative}: {error}") from error
    if not stat.S_ISREG(mode):
        raise IsolationError(f"discard path is not a regular file: {relative}")
    return path


def _discard_untracked(
    record_repo: Path, worktree: Path, branch: str, head: str, paths: Sequence[str], reason: str,
    *, artifacts: bool,
) -> Dict[str, object]:
    """Delete exactly `paths`, which must equal the worktree's untracked files outside .project/.

    Tracked or staged changes are refused, outside .project/ when the worktree
    holds pipeline `artifacts`, everywhere otherwise. A journal under
    `record_repo`'s common Git directory records the request before the first
    deletion, so only that exact request resumes an interrupted discard.
    """
    reason = reason.strip()
    if not reason:
        raise IsolationError("discard requires the reason these files cannot change the evidence")
    requested: List[str] = []
    for raw in paths:
        normalized = relative_posix(raw)
        if normalized in {"", "."} or raw.endswith("/"):
            raise IsolationError(f"discard path must name a file: {raw}")
        if normalized == ".project" or normalized.startswith(PROJECT_PREFIX):
            raise IsolationError(f"pipeline artifacts are never discarded: {normalized}")
        requested.append(normalized)
    if not requested:
        raise IsolationError("discard requires at least one --path")
    if len(set(requested)) != len(requested):
        raise IsolationError("discard names a path twice")
    wanted = set(requested)
    tracked, untracked = _sidecar_changes(worktree)
    kept = sorted(path for path in tracked if not (artifacts and path.startswith(PROJECT_PREFIX)))
    if kept:
        raise IsolationError("tracked or staged changes are never discarded; preserving them: " + ", ".join(kept))
    protected = sorted(path for path in untracked if path.startswith(PROJECT_PREFIX))
    if protected and not artifacts:
        raise IsolationError("untracked .project/ paths are never discarded; preserving them: " + ", ".join(protected))
    present = untracked - set(protected)
    request = {"schema": INSPECT_DISCARD_SCHEMA, "worktree": str(worktree), "branch": branch,
               "head": head, "paths": sorted(wanted)}
    key = hashlib.sha256(json.dumps(request, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    journal_path = common_git_dir(record_repo) / "gsd-path" / "inspect-discard" / f"{key}.json"
    journal = _discard_journal(journal_path, request)
    unlisted = sorted(present - wanted)
    if unlisted or (present != wanted and journal is None):
        absent = sorted(wanted - present)
        detail = "; ".join(part for part in (
            "untracked but not listed: " + ", ".join(unlisted) if unlisted else "",
            "listed but not untracked: " + ", ".join(absent) if absent else "",
        ) if part)
        raise IsolationError(f"discard list differs from the sidecar's untracked files ({detail}); nothing deleted")
    targets = sorted(present)
    files = [_require_discardable_file(worktree, target) for target in targets]
    if journal is None:
        journal_path.parent.mkdir(parents=True, exist_ok=True)
        _common.atomic_write(journal_path, json.dumps(
            {**request, "reason": reason, "stage": "prepared"}, sort_keys=True) + "\n")
    for target, path in zip(targets, files):
        try:
            path.unlink()
        except OSError as error:
            raise IsolationError(f"could not delete {target}: {error}; rerun the same discard") from error
        parent = path.parent
        while parent != worktree:
            try:
                parent.rmdir()  # only a folder the command created and this discard emptied
            except OSError:
                break
            parent = parent.parent
    after_tracked, after_untracked = _sidecar_changes(worktree)
    left = sorted(after_untracked - set(protected))
    if after_tracked != tracked or left:
        raise IsolationError("sidecar changed during discard: " + ", ".join(left or sorted(after_tracked ^ tracked)))
    _common.atomic_write(journal_path, json.dumps(
        {**request, "reason": reason, "stage": "complete"}, sort_keys=True) + "\n")
    return {"base": head, "branch": branch, "deleted": targets, "journal": str(journal_path),
            "reason": reason, "removed": sorted(wanted), "worktree": str(worktree)}


def discard_inspect_output(
    primary: Path, worktree: Path, branch: str, base: str, paths: Sequence[str], reason: str
) -> Dict[str, object]:
    """Delete a reviewed, exact list of command output from an inspect sidecar; its artifact stays."""
    primary, worktree, expected = _require_inspect_output_sidecar(primary, worktree, branch, base)
    return _discard_untracked(primary, worktree, branch, expected, paths, reason, artifacts=True)


def ensure_verify_sidecar(primary: Path, base: str, branch: str) -> Dict[str, object]:
    """Return the named verify sidecar, recreating it when it is missing.

    Finish needs the sidecar prepare-task created. A deleted sidecar must be
    rebuildable from the recorded base without a clean primary: the serial
    task's own product changes are exactly the tree finish reproduces next,
    so this must not reuse isolate_verify's clean-tree gate.
    """
    primary = require_directory(primary, "primary worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    resolved_base = require_commit(primary, require_full_sha(base))
    if not branch.startswith(VERIFY_BRANCH_PREFIX):
        raise IsolationError("verify sidecar reproduction requires a verify branch")
    destination = _sidecar_path_for_branch(primary, branch)
    ref = f"refs/heads/{branch}"
    registered = _registered_worktrees(primary)
    if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
        raise IsolationError(f"worktree path already exists: {destination}." + RETIRE_HINT)
    if destination.is_dir():
        try:
            # A leftover empty directory (a half-deleted sidecar) clears;
            # anything non-empty must be the sidecar itself.
            destination.rmdir()
        except OSError:
            try:
                same = (
                    worktree_root(destination) == destination
                    and destination.resolve() in registered
                    and registered[destination.resolve()] == ref
                    and common_git_dir(destination) == common_git_dir(primary)
                )
            except IsolationError:
                same = False
            if not same:
                raise IsolationError(
                    f"verify sidecar ownership changed: {destination}"
                ) from None
            if (
                require_attached(destination) != branch
                or current_sha(destination) != resolved_base
            ):
                raise IsolationError(f"verify sidecar HEAD changed: {destination}")
            return {
                "base": resolved_base,
                "branch": branch,
                "kind": "verify",
                "mode": "sidecar",
                "worktree": str(destination),
            }
    if destination.resolve() in registered:
        if destination.is_dir():
            _unlink_link_like(destination)
        cleared = run_git(primary, "worktree", "remove", str(destination))
        if cleared.returncode != 0:
            run_git(primary, "worktree", "prune")
            if destination.resolve() in _registered_worktrees(primary):
                raise IsolationError(
                    (cleared.stderr or cleared.stdout).strip()
                    or "could not clear stale worktree registration"
                )
    existing = run_git(primary, "show-ref", "--verify", "--quiet", ref)
    if existing.returncode == 0:
        deleted = run_git(primary, "update-ref", "-d", ref)
        if deleted.returncode != 0:
            raise IsolationError(
                (deleted.stderr or deleted.stdout).strip() or "git update-ref failed"
            )
    create_named_worktree(primary, branch, destination, resolved_base)
    return {
        "base": resolved_base,
        "branch": branch,
        "kind": "verify",
        "mode": "sidecar",
        "worktree": str(destination),
    }


def reproduce_verify_sidecar(sidecar_path: Path, tree: str) -> None:
    """Copy the primary's current task tree into the verify sidecar (clean_verify's inverse)."""
    git_output(sidecar_path, "read-tree", "-u", "--reset", tree)
    if git_output(sidecar_path, "write-tree") != tree:
        raise IsolationError("sidecar reproduction differs from the primary task diff")


def _split_paths(block: str) -> Set[str]:
    return {line.strip() for line in block.splitlines() if line.strip()}


# Top-level .project entries the pipeline owns; ship checks filter other entries by Git visibility.
PROJECT_ENTRIES = frozenset({
    "STATE.md", "LESSONS.md", "PARKING.md", "REPOSITORY.md", "MEMBERS.md", "CHARTER.md", "ROADMAP.md",
    "SYNTHESIS.md", "config.json", "model-policy.json", "program",
    "intent", "research", "plan", "tasks", "review", "build", "discuss", "archive", "next", "publications",
})


def prune_host_scratch(project: Path, archive: Optional[Path] = None) -> list:
    """Remove file-free `.claude` dirs a host left under .project.

    Claude Code's Bash sandbox creates `<cwd>/.claude/.cc-writes` as an atomic-write staging dir each
    time it initializes, and adds `**/.claude/.cc-writes/` to the global gitignore. Git cannot ship
    empty dirs, so removal loses nothing. A `.claude` that holds any file or symlink is kept, and the
    caller checks retained entries against Git visibility at the .project top level. Archives stay
    untouched except `archive`, the current uncommitted one.
    """
    roots = [path for path in project.iterdir() if path.name != "archive"]
    if archive is not None:
        roots.append(archive)
    hosts = []
    for root in roots:
        if root.is_symlink() or not root.is_dir():
            continue
        if root.name == ".claude":
            hosts.append(root)
        for directory, names, _ in os.walk(root):
            hosts.extend(Path(directory, name) for name in names if name == ".claude")
    removed = []
    for host in hosts:
        if host.is_symlink() or not host.is_dir():
            continue  # a symlink, or already removed with an outer `.claude`
        tree = list(os.walk(host, topdown=False))
        if any(files or any(Path(directory, name).is_symlink() for name in names)
               for directory, names, files in tree):
            continue
        for directory, _, _ in tree:
            os.rmdir(directory)
        removed.append(host.relative_to(project).as_posix())
    return removed


def uncommitted_paths(repo: Path) -> Set[str]:
    tracked = git_output(
        repo, "diff", "--no-renames", "--name-only", "--relative", "HEAD"
    )
    cached = git_output(
        repo, "diff", "--no-renames", "--name-only", "--cached", "--relative"
    )
    untracked = git_output(repo, "ls-files", "--others", "--exclude-standard")
    return _split_paths(tracked) | _split_paths(cached) | _split_paths(untracked)


def committed_paths_since(repo: Path, base: str) -> Set[str]:
    if current_sha(repo) == base:
        return set()
    return _split_paths(
        git_output(
            repo, "diff", "--no-renames", "--name-only", "--relative", base, "HEAD"
        )
    )


def _stage_paths(repo: Path, mode: str, paths: Set[str]) -> None:
    """Stage `paths` with one `git add`.

    One call for each path fails when a file replaces a tracked directory: the
    first call drops the files below the directory from the index, and then
    their pathspecs match no file. The `./` prefix stops pathspec magic, so a
    name such as `:!b` cannot exclude another path of the set. Git names the
    path in its error text.
    """
    if not paths:
        return
    added = run_git(
        repo, "add", mode, "--pathspec-from-file=-", "--pathspec-file-nul",
        input="".join(f"./{path}\0" for path in sorted(paths)),
    )
    if added.returncode != 0:
        raise IsolationError(f"could not stage the change set: {added.stderr.strip()}")


def ignored_legacy_ledger(repo: Path) -> bool:
    """True when a verify ledger absent from HEAD is hidden by an ignore rule.

    Only milestones started before verify-record refused ignored ledgers reach
    this state. A build checkpoint commits the file so a task that anchors the
    rule does not expose it as a task change.
    """
    path = repo.joinpath(*PurePosixPath(VERIFY_LEDGER_PATH).parts)
    if path.is_symlink() or not path.is_file():
        return False
    if run_git(repo, "cat-file", "-e", f"HEAD:{VERIFY_LEDGER_PATH}").returncode == 0:
        return False
    return run_git(repo, "check-ignore", "-q", "--no-index", "--", VERIFY_LEDGER_PATH).returncode == 0


def _commit_message(subject: str, body: str) -> str:
    """The message for `git commit -F -`.

    A landing body lists every changed path. As a `-m` argument it can exceed
    the Windows command-line limit, so the message goes through stdin. Like
    `-m`, the message ends its last line.
    """
    message = f"{subject}\n\n{body}"
    return message if message.endswith("\n") else message + "\n"


def _commit_pending(
    repo: Path, pending: Set[str], subject: str, body: str, forced: Set[str] = frozenset()
) -> str:
    reset = run_git(repo, "reset", "-q", "HEAD")
    if reset.returncode != 0:
        raise IsolationError("could not clear the index before commit")
    _stage_paths(repo, "-A", pending - forced)
    _stage_paths(repo, "-f", pending & forced)
    staged = _split_paths(
        git_output(
            repo,
            "diff",
            "--no-renames",
            "--cached",
            "--name-only",
            "--relative",
        )
    )
    if staged != pending:
        raise IsolationError("staged paths do not match the uncommitted change set")
    committed = run_git(repo, "commit", "-q", "-F", "-", input=_commit_message(subject, body))
    if committed.returncode != 0:
        raise IsolationError((committed.stderr or committed.stdout).strip() or "commit failed")
    return current_sha(repo)


# Run-scoped memo for read-only recovery queries (#469): recovery re-proves
# every task against the same immutable commits, so shared-base lookups (tree
# kinds, blob listings, serial bookkeeping, the primary worktree report) answer
# once per run. Each public recovery entrypoint clears it, so a process that
# mutates between runs never reads a stale entry, and only immutable inputs —
# full commit shas or per-run constants — are ever keyed.
_RECOVERY_MEMO: Dict[tuple, object] = {}
_FULL_SHA = re.compile(r"[0-9a-f]{40}")


def undeclared_paths(
    repo: Path, base: str, paths: Set[str], declared: Set[str]
) -> list[str]:
    """Return the sorted paths that the declared entries do not cover.

    An entry covers itself and, as a declared directory, the files below it.
    An entry that is a file at `base` covers only itself: the task-brief lint
    rejects a path below a base file.
    """
    cacheable = _FULL_SHA.fullmatch(base) is not None

    def directory(entry: str) -> bool:
        key = ("tree-kind", str(repo), base, entry)
        if cacheable and key in _RECOVERY_MEMO:
            return _RECOVERY_MEMO[key]  # type: ignore[index]
        kind = run_git(repo, "cat-file", "-t", f"{base}:{entry}")
        covering = kind.returncode != 0 or kind.stdout.strip() == "tree"
        if cacheable:
            _RECOVERY_MEMO[key] = covering
        return covering

    return sorted(
        path
        for path in paths
        if path not in declared
        and not any(
            str(parent) in declared and directory(str(parent))
            for parent in list(PurePosixPath(path).parents)[:-1]
        )
    )


RUNTIME_HOTFIX_MARKER = " — runtime-hotfix: "
RUNTIME_PIN = ".gsd-path/runtime.json"


def _runtime_hotfix_receipts(task_text: str, task_file: str) -> List[Dict[str, str]]:
    """The runtime-hotfix receipts recorded in a task Log (#480).

    Each receipt line is
    `- <date> — runtime-hotfix: task <id> base <sha> runtime <old> -> <new> authorized by <ruling>`.
    The orchestrator's own command writes it; a hand-written line without
    matching digests authorizes nothing.
    """
    receipts: List[Dict[str, str]] = []
    for line in task_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("- ") or RUNTIME_HOTFIX_MARKER not in stripped:
            continue
        match = re.fullmatch(
            r"- (?P<date>\d{4}-\d{2}-\d{2}) — runtime-hotfix: task (?P<task>T\d{3}) "
            r"base (?P<base>[0-9a-f]{40}) runtime (?P<old>[0-9a-f]{16,64}) "
            r"-> (?P<new>[0-9a-f]{16,64}) authorized by (?P<authority>.+)",
            stripped,
        )
        if match is not None:
            receipts.append(match.groupdict())
    return receipts


def runtime_hotfix_ref(task_id: str, base: str) -> str:
    """The orchestrator-owned ref recording a runtime-hotfix receipt (#480).

    The task Log is coder-writable, so a Log line alone proves nothing: the
    runtime-hotfix command also stores the receipt as a blob behind this ref,
    and refs/gsd-path/ is guard-owned — an agent cannot write it. A landing
    admits the pin path only when the Log line and the ref record match
    verbatim.
    """
    return f"refs/gsd-path/runtime-hotfix/{task_id}-{base}"


RUNTIME_SCHEMA_VALUE = "gsd-path/runtime/v1"


def runtime_hotfix_allowed_paths(
    repo: Path, task_text: str, task_file: str, base: str,
    pin_text: Optional[str] = None,
) -> Set[str]:
    """The runtime pin path a task's receipts authorize at this base (#480).

    Authorization needs BOTH records: the receipt line in the task Log —
    matched against the task's own frontmatter id and this landing's base —
    and the same line stored verbatim behind the orchestrator-owned
    runtime-hotfix ref. A Log line without the ref is a bare mention and
    authorizes nothing; a receipt for any other task or base authorizes
    nothing.
    """
    fields, error = task_frontmatter(task_text)
    if error or fields is None:
        return set()
    task_id = str(fields.get("id", ""))
    if not task_id:
        return set()
    ref = runtime_hotfix_ref(task_id, base)
    recorded = run_git(repo, "cat-file", "blob", ref)
    if recorded.returncode != 0:
        return set()
    recorded_lines = recorded.stdout.splitlines()
    # The exact pin bytes under admission — from the working tree, the index,
    # or a commit — supplied by the caller that knows which state it gates.
    if pin_text is None:
        try:
            pin_text = (repo / RUNTIME_PIN).read_text(encoding="utf-8")
        except OSError:
            return set()
    try:
        landed_pin = json.loads(pin_text)
    except json.JSONDecodeError:
        return set()
    if not isinstance(landed_pin, dict):
        return set()
    allowed: Set[str] = set()
    for receipt in _runtime_hotfix_receipts(task_text, task_file):
        if (receipt["task"] == task_id and receipt["base"] == base
                and receipt_line(receipt) in recorded_lines
                and _pin_is_receipt_runtime(landed_pin, receipt["new"])):
            allowed.add(RUNTIME_PIN)
    return allowed


def _pin_is_receipt_runtime(pin: Dict[str, object], digest: str) -> bool:
    """Whether a pin declaration names exactly the receipt's replacement runtime.

    Digest alone is not enough: the guard's loader needs schema and version
    too, so a receipt must not admit a declaration those checks would refuse.
    """
    if pin.get("digest") != digest or str(pin.get("schema", "")) != RUNTIME_SCHEMA_VALUE:
        return False
    try:
        import status_runtime
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import status_runtime
    manifest_path = status_runtime.runtime_home() / digest / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return pin.get("version") == manifest.get("version")


def receipt_line(receipt: Dict[str, str]) -> str:
    """The canonical Log text of a parsed receipt, without its list marker."""
    return (
        f"{receipt['date']} — runtime-hotfix: task {receipt['task']} base "
        f"{receipt['base']} runtime {receipt['old']} -> {receipt['new']} "
        f"authorized by {receipt['authority']}"
    )


def validate_allowed_changes(
    repo: Path,
    base: str,
    pending: Set[str],
    allowed: Set[str],
    tolerated: Set[str] = frozenset(),
) -> None:
    # Tolerated paths (primary bookkeeping) may stay uncommitted; the next
    # `.project` checkpoint commits them.
    landing = pending - tolerated
    if not landing:
        raise IsolationError("no changes to land")
    since_base = committed_paths_since(repo, base) | landing
    unexpected = undeclared_paths(repo, base, since_base, allowed)
    if unexpected:
        raise IsolationError(
            "unexpected paths: " + ", ".join(unexpected)
            + "; landing allows only the task file and its declared files"
        )
def _clean_blob_oid(repo: Path, path: str, text: str, *, write: bool) -> str:
    arguments = ["hash-object"]
    if write:
        arguments.append("-w")
    arguments.extend((f"--path={path}", "--stdin"))
    result = run_git(repo, *arguments, input=text)
    oid = result.stdout.strip()
    if result.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40,64}", oid):
        detail = (result.stderr or result.stdout).strip() or "clean filter failed"
        raise IsolationError(detail)
    return oid


def commit_allowed_changes(
    repo: Path,
    base: str,
    subject: str,
    allowed: Set[str],
    body: str,
    tolerated: Set[str] = frozenset(),
) -> tuple[str, str, Dict[str, Optional[tuple[str, str]]]]:
    require_attached(repo)
    pending = uncommitted_paths(repo)
    validate_allowed_changes(repo, base, pending, allowed, tolerated)
    staging = pending - tolerated
    reset = run_git(repo, "reset", "-q", "HEAD")
    if reset.returncode != 0:
        raise IsolationError("could not clear the index before landing")
    _stage_paths(repo, "-A", staging)
    staged = _split_paths(
        git_output(repo, "diff", "--no-renames", "--cached", "--name-only", "--relative")
    )
    if staged != staging:
        raise IsolationError("staged paths do not match the uncommitted change set")
    verified_tree = git_output(repo, "write-tree")
    verified_delta = _tree_delta(repo, base, verified_tree)
    committed = run_git(repo, "commit", "-q", "-F", "-", input=_commit_message(subject, body))
    if committed.returncode != 0:
        raise IsolationError(
            (committed.stderr or committed.stdout).strip() or "commit failed"
        )
    return current_sha(repo), verified_tree, verified_delta


def split_frontmatter(text: str) -> tuple[list[str], str]:
    """Return (frontmatter lines without the --- fences, body text)."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        raise IsolationError("task file has no frontmatter")
    for index in range(1, len(lines)):
        if lines[index].rstrip("\r\n") == "---":
            return [line.rstrip("\r\n") for line in lines[1:index]], "".join(lines[index + 1 :])
    raise IsolationError("task file frontmatter is not closed")


_strip_yaml_comment = _common.strip_yaml_comment
_unquote = _common.unquote


def task_frontmatter(text: str) -> tuple[Optional[Dict[str, object]], Optional[str]]:
    try:
        lines, _ = split_frontmatter(text)
    except IsolationError as error:
        return None, str(error)
    fields: Dict[str, object] = {}
    index = 0
    while index < len(lines):
        match = FIELD_PATTERN.match(lines[index])
        if match is None:
            index += 1
            continue
        key = match.group("key")
        value = _strip_yaml_comment(match.group("value"))
        inline = INLINE_LIST_PATTERN.fullmatch(value)
        if inline is not None:
            fields[key] = [
                _unquote(item)
                for item in inline.group("body").split(",")
                if item.strip()
            ]
            index += 1
            continue
        if value:
            fields[key] = _unquote(value)
            index += 1
            continue
        items = []
        cursor = index + 1
        while cursor < len(lines):
            item = LIST_ITEM_PATTERN.match(lines[cursor])
            if item is None:
                break
            items.append(_unquote(item.group("value")))
            cursor += 1
        fields[key] = items
        index = cursor
    return fields, None


LANDED_FIELDS = {"status": "done", "worktree": "null", "task_branch": "null"}
LANDING_MUTABLE_FIELDS = ("status", "agent", "base", "worktree", "task_branch")


def _activated_task_text(
    text: str,
    task_id: str,
    agent: str,
    base: str,
    worktree: Path,
    task_branch: Optional[str],
) -> str:
    head, body = split_frontmatter(text)
    fields, error = task_frontmatter(text)
    if error is not None or fields is None:
        raise IsolationError(error or "task frontmatter is unreadable")
    pending = {
        "id": task_id,
        "status": "pending",
        "agent": "null",
        "base": "null",
        "worktree": "null",
        "task_branch": "null",
    }
    values = {
        "status": "in-progress",
        "agent": agent,
        "base": base,
        "worktree": str(worktree),
        "task_branch": task_branch or "null",
    }
    active = {"id": task_id, **values}
    if all(fields.get(key) == value for key, value in active.items()):
        return text
    for key, value in pending.items():
        if fields.get(key) != value:
            raise IsolationError(f"task activation requires {key}: {value}")
    found = set()
    lines = []
    for line in head:
        key = _frontmatter_key(line)
        if key in values:
            if key in found:
                raise IsolationError(f"task frontmatter repeats {key}")
            found.add(key)
            lines.append(f"{key}: {values[key]}")
        else:
            lines.append(line)
    missing = sorted(values.keys() - found)
    if missing:
        raise IsolationError(
            "task frontmatter missing activation fields: " + ", ".join(missing)
        )
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def activate_task(
    worktree: Path,
    base: str,
    task_id: str,
    agent: str,
    task_file: str,
    task_branch: Optional[str],
) -> Dict[str, object]:
    worktree = require_directory(worktree, "task worktree")
    if worktree_root(worktree) != worktree:
        raise IsolationError(f"task worktree is not its Git root: {worktree}")
    resolved_base = require_commit(worktree, require_full_sha(base))
    if current_sha(worktree) != resolved_base:
        raise IsolationError(
            "task activation requires worktree HEAD at the recorded base"
        )
    task_id = validate_task_id(task_id)
    if not agent or agent == "null" or "\n" in agent:
        raise IsolationError("task activation requires an assigned agent")
    branch = require_attached(worktree)
    if task_branch is None:
        if branch.startswith(TASK_BRANCH_PREFIX):
            raise IsolationError("parallel task activation requires --task-branch")
        live = [
            path
            for path, ref in _registered_worktrees(worktree).items()
            if ref == f"refs/heads/{task_branch_name(task_id)}"
            and path != worktree
        ]
        if live:
            raise IsolationError(
                "task has an active parallel worktree; serial activation in "
                f"another worktree is refused (activate {live[0]} with --task-branch)"
            )
    elif task_branch != task_branch_name(task_id) or branch != task_branch:
        raise IsolationError("task activation branch does not match the task worktree")
    normalized_task = relative_posix(task_file)
    if not normalized_task.startswith(".project/tasks/"):
        raise IsolationError("task activation file must stay under .project/tasks/")
    task_path = _real_file(worktree, normalized_task, "task activation file")
    text, mode = _read_task_text(task_path)
    activated = _activated_task_text(
        text, task_id, agent, resolved_base, worktree, task_branch
    )
    if task_branch is not None:
        _require_activation_allowed(worktree, task_id, resolved_base)
    elif is_bound_branch(branch):
        _dispatch_ledger().require_serial_activation(worktree, task_id, resolved_base, fresh=activated != text)
    _replace_regular_file(task_path, activated.encode("utf-8"), mode)
    if task_branch is not None:
        authorization_ref = task_authorization_ref(task_id)
        authorized = run_git(
            worktree,
            "update-ref",
            authorization_ref,
            resolved_base,
            "0" * len(resolved_base),
        )
        if authorized.returncode != 0:
            existing = run_git(
                worktree,
                "rev-parse",
                "--verify",
                authorization_ref,
            )
            if existing.returncode != 0 or existing.stdout.strip() != resolved_base:
                _replace_regular_file(task_path, text.encode("utf-8"), mode)
                raise IsolationError("could not record task worktree authorization")
        else:
            # finish and deactivate-task save their record before they delete the ref, so
            # a ref created after that delete always sees the record here.
            try:
                _require_activation_allowed(worktree, task_id, resolved_base)
            except IsolationError:
                _delete_task_authorization(worktree, task_branch)
                _replace_regular_file(task_path, text.encode("utf-8"), mode)
                raise
    result = {
        "agent": agent,
        "base": resolved_base,
        "status": "in-progress",
        "task_branch": task_branch,
        "task_file": normalized_task,
        "worktree": str(worktree),
    }
    _write_native_dispatch_record(worktree, result)
    return result


def _write_native_dispatch_record(worktree: Path, activation: Dict[str, object]) -> None:
    _dispatch_ledger().record_native_activation(worktree, activation)


def _dispatch_ledger():
    try:
        if __package__:
            from . import dispatch_ledger
        else:
            import dispatch_ledger
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import dispatch_ledger
    return dispatch_ledger


def _reauthorization_reason(reason: str) -> str:
    """The stripped operator reason; blank and placeholder text is refused, its truth is not judged."""
    cleaned = reason.strip()
    word = cleaned.strip("`'\"[]().!?-_ ").casefold()
    if (word in {"", "none", "n/a", "na", "null", "tbd", "todo", "placeholder", "reason"}
            or re.search(r"<[A-Za-z][^<>]*>", cleaned)):
        raise IsolationError(
            "the reauthorization reason must state the environmental cause, not a blank or placeholder")
    return cleaned


def failed_finish_marker(attempt_dir: Path, base: str) -> Optional[Dict[str, object]]:
    """The marker that matches this attempt's saved failed Verify, or None without one (#572)."""
    evidence = attempt_dir / "verify.json"
    if not evidence.is_file():
        return None
    data = evidence.read_bytes()
    try:
        verify = json.loads(data)
        failed = verify["exit_code"] != 0 or any(item["exit_code"] != 0 for item in verify.get("regressions", []))
    except (KeyError, TypeError, ValueError) as error:
        raise IsolationError(f"unreadable Verify evidence: {evidence}") from error
    if not failed:
        return None
    return {"attempt": attempt_dir.name, "base": base, "verify_sha256": _sha256(data)}


def _isolate_attempts(worktree: Path, task_id: str) -> List[Tuple[Path, Dict[str, object]]]:
    """The newest attempt record of this isolate in each dispatch ledger.

    This reads the ledgers without dispatch_driver, which a pinned runtime does not ship.
    """
    newest: Dict[Path, Path] = {}
    for state in (common_git_dir(worktree) / "gsd-path" / "dispatch").glob(
            f"**/{task_id}/attempt-*/state.json"):
        task_dir = state.parents[1]
        if (task_dir not in newest
                or int(state.parent.name.split("-")[1]) > int(newest[task_dir].parent.name.split("-")[1])):
            newest[task_dir] = state
    attempts = []
    for state in newest.values():
        try:
            record = json.loads(state.read_text(encoding="utf-8"))
            mine = Path(str(record["worktree"])).resolve() == worktree
        except (KeyError, TypeError, ValueError) as error:
            raise IsolationError(f"unreadable dispatch record: {state}") from error
        if mine:
            attempts.append((state, record))
    return attempts


def _require_activation_allowed(worktree: Path, task_id: str, base: str) -> None:
    """Refuse a plain activation that would undo a failed finish or a rejection at this base (#572)."""
    for state, record in _isolate_attempts(worktree, task_id):
        # finish saves a failed Verify before it clears the ref, so its evidence counts
        # even when a crash kept the outcome from being saved.
        if record.get("base") == base and (
                record.get("outcome") == "blocked" or record.get("deactivated_at")
                or failed_finish_marker(state.parent, base)):
            raise IsolationError(
                f"task {task_id} has a blocked or rejected attempt at this base; "
                "use --reauthorize or the full retry")


def reauthorize_task(repo: Path, task_id: str, reason: str) -> Dict[str, object]:
    """Re-arm a coordinator parallel task authorization a failed finish cleared (#572).

    A failed finish clears the authorization ref so that attempt cannot land.
    When the failure was environmental, the isolate still stands at the same
    base with the same live copy, and this explicit command re-records the
    authorization at that base so a rerunning finish can land without a full
    re-isolate. The copy is coder-writable, so every binding comes from the
    orchestrator-owned dispatch ledger instead: the native activation names
    the agent, base, task file, branch, and worktree the live copy must still
    match, the primary task must still be pending, the contract at the
    recorded base must be unchanged with an append-only Log, and the task
    branch must stand unchanged at that base. Nothing inside the failed
    attempt's own machinery invokes this; it is an operator decision, under the
    driver lock. Nothing detects the cause: the operator states it, and the
    reason is saved in the attempt record before the ref is created, so a
    crash can leave a reason without an authorization but never the reverse.
    """
    reason = _reauthorization_reason(reason)
    repo = require_directory(repo, "repo")
    try:
        if __package__:
            from . import dispatch_ledger
        else:
            import dispatch_ledger
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import dispatch_ledger
    try:
        primary = dispatch_ledger.dispatch_primary(repo)
        lock = dispatch_ledger.acquire_lock(primary)
    except dispatch_ledger.DriverStop as error:
        raise IsolationError(str(error)) from error
    with lock:
        return _reauthorize_task_locked(dispatch_ledger, primary, task_id, reason)


def _reauthorize_task_locked(
        ledger, primary: Path, task_id: str, reason: str) -> Dict[str, object]:
    task_id = validate_task_id(task_id)
    record = next(
        (state for state in ledger.latest_states(ledger.records_root(primary))
         if state.get("task_id") == task_id),
        None,
    )
    if record is None:
        raise IsolationError(f"task {task_id} has no recorded activation")
    if record.get("mode") == "member":
        raise IsolationError(
            f"task {task_id} is a member task; reauthorize it with "
            "activate-member-task --reauthorize")
    if record.get("mode") != "parallel":
        raise IsolationError(
            f"task {task_id} is serial and has no authorization to re-arm; rerun finish")
    if record.get("outcome") == "landed":
        raise IsolationError(f"task {task_id} already landed; there is nothing to reauthorize")
    if record.get("command") or not record.get("native"):
        raise IsolationError(
            f"task {task_id} was dispatched by round, so finish cannot land it; use the full retry")
    if record.get("deactivated_at"):
        raise IsolationError(f"task {task_id} was deactivated, which rejects the attempt; use the full retry")
    branch = task_branch_name(task_id)
    if record.get("task_branch") != branch:
        raise IsolationError(f"task {task_id} activation names another task branch")
    recorded_base = require_full_sha(str(record["base"]))
    task_file = relative_posix(str(record["task_file"]))
    if not task_file.startswith(".project/tasks/"):
        raise IsolationError("task activation file must stay under .project/tasks/")
    sidecar = sidecar_root(primary, "task", task_id)
    recorded_worktree = Path(str(record.get("worktree", ""))).resolve()
    if recorded_worktree != sidecar.resolve():
        raise IsolationError(
            f"task {task_id} worktree differs from its recorded activation; re-isolate instead")
    if require_attached(sidecar) != branch:
        raise IsolationError(f"task worktree is not on its task branch: {sidecar}")
    task_path = _real_file(sidecar, task_file, "task live copy")
    copy_text, _ = _read_task_text(task_path)
    fields, error = task_frontmatter(copy_text)
    if error or fields is None or fields.get("id") != task_id:
        raise IsolationError(error or "unreadable task live copy")
    if fields.get("status") != "in-progress":
        raise IsolationError(f"task {task_id} live copy is not in-progress")
    agent = fields.get("agent")
    if not isinstance(agent, str) or not agent or agent == "null" or "\n" in agent:
        raise IsolationError(f"task {task_id} live copy lacks its agent")
    recorded_agent = record.get("agent")
    if recorded_agent and agent != recorded_agent:
        raise IsolationError(
            f"task {task_id} live copy activation fields differ from its "
            "recorded activation; re-isolate instead")
    live_worktree = fields.get("worktree")
    if (fields.get("base") != recorded_base or fields.get("task_branch") != branch
            or not isinstance(live_worktree, str)
            or Path(live_worktree).resolve() != sidecar.resolve()):
        raise IsolationError(
            f"task {task_id} live copy activation fields differ from its "
            "recorded activation; re-isolate instead")
    primary_task = primary / task_file
    if primary_task.is_symlink() or not primary_task.is_file():
        raise IsolationError(f"primary task file is missing: {task_file}")
    primary_fields, primary_error = task_frontmatter(primary_task.read_text(encoding="utf-8"))
    if primary_error or primary_fields is None:
        raise IsolationError(primary_error or f"unreadable primary task: {task_file}")
    if primary_fields.get("status") != "pending":
        raise IsolationError(
            f"task {task_id} is {primary_fields.get('status')} in the primary; "
            "there is nothing to reauthorize")
    tip = run_git(primary, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").stdout.strip()
    if tip != recorded_base:
        raise IsolationError(f"task branch {branch} moved off its base")
    bound = require_bound(primary)
    if run_git(primary, "merge-base", "--is-ancestor", recorded_base,
               f"refs/heads/{bound}").returncode != 0:
        raise IsolationError("task base is not on the bound branch")
    resolved_base = require_commit(primary, recorded_base)
    contract = git_text(primary, "show", f"{resolved_base}:{task_file}")
    task_log_delta(contract, copy_text)
    ref = task_authorization_ref(task_id)
    recorded = run_git(primary, "rev-parse", "--verify", "--quiet", ref).stdout.strip()
    if recorded:
        raise IsolationError(f"task {task_id} already has an authorization; run finish or deactivate it")
    marker = failed_finish_marker(Path(str(record["_path"])).parent, recorded_base)
    if record.get("outcome") != "blocked" or marker is None or record.get("failed_finish") != marker:
        raise IsolationError(
            f"task {task_id} has no saved failed Verify from finish in this attempt; use the full retry")
    ledger.update_state(record, reauthorizations=[
        *record.get("reauthorizations", []),
        {"at": ledger.now(), "reason": reason, "verify_sha256": marker["verify_sha256"]}])
    created = run_git(primary, "update-ref", ref, recorded_base, "0" * len(recorded_base))
    if created.returncode != 0:
        raise IsolationError("could not record task authorization")
    return {"agent": agent, "base": resolved_base, "status": "in-progress",
            "task_branch": branch, "task_file": task_file, "worktree": str(sidecar),
            "reauthorized": True, "reason": reason}


def _write_native_member_dispatch_record(coordinator: Path, activation: Dict[str, object]) -> None:
    try:
        if __package__:
            from . import dispatch_ledger
        else:
            import dispatch_ledger
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import dispatch_ledger
    dispatch_ledger.record_native_member_activation(coordinator, activation)


def _hotfix_snapshot_tree(primary: Path) -> str:
    """Tree of the primary's complete working tree via a temporary index."""
    with tempfile.TemporaryDirectory() as temporary:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temporary) / "index"))
        for arguments in (("read-tree", "HEAD"), ("add", "-A"), ("write-tree",)):
            completed = subprocess.run(("git", "-C", str(primary), *arguments), env=env,
                                       encoding="utf-8", errors="replace", capture_output=True)
            if completed.returncode:
                raise IsolationError(
                    f"git {' '.join(arguments)} failed: {completed.stderr.strip()}")
        return completed.stdout.strip()


def _hotfix_task_file(primary: Path, task_id: str) -> str:
    tasks_dir = primary / ".project" / "tasks"
    matches = sorted(tasks_dir.glob(f"{task_id}-*.md")) if tasks_dir.is_dir() else []
    exact = tasks_dir / f"{task_id}.md"
    if exact.is_file() and not exact.is_symlink():
        matches = [exact]
    if len(matches) != 1 or not matches[0].is_file() or matches[0].is_symlink():
        raise IsolationError(f"task file for {task_id} is missing or ambiguous")
    return matches[0].relative_to(primary).as_posix()


def _append_task_log(primary: Path, task_file: str, line: str) -> None:
    path = primary / task_file
    text = path.read_text(encoding="utf-8")
    if not text.endswith("\n"):
        text += "\n"
    _common.atomic_write(path, text + line + "\n")


def runtime_hotfix(
    primary: Path,
    task_id: str,
    runtime_digest: str,
    authority: str,
) -> Dict[str, object]:
    """Authorize a runtime hotfix for one active serial task and re-verify it (#480).

    The replacement runtime must be published in the shared store; the
    authorization, the exact task/base/digest identities, and the re-run
    Verify all stay explicit, and no unrelated change may slip into the
    landing. This command validates the replacement runtime, re-runs the
    task's Verify in a fresh verify sidecar at the recorded base, and on
    success records the receipt twice: as a blob behind the guard-owned
    runtime-hotfix ref (the authority an agent cannot forge) and as a Log
    line in the task file (the provenance a reader sees). Only a Log line
    whose identical twin the ref holds later admits `.gsd-path/runtime.json`
    into that task's landing; a failing re-run refuses the hotfix before
    either record is written.
    """
    primary = require_directory(primary, "primary worktree")
    task_id = validate_task_id(task_id)
    authority = authority.strip()
    if not authority or authority.splitlines() != [authority]:
        raise IsolationError("runtime-hotfix requires the authorizing ruling as one line of text")
    try:
        import status_runtime
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import status_runtime
    from datetime import date as _date
    task_file = _hotfix_task_file(primary, task_id)
    task_text, _ = _read_task_text(primary / task_file)
    fields, error = task_frontmatter(task_text)
    if error or fields is None:
        raise IsolationError(error or f"unreadable task frontmatter: {task_file}")
    if fields.get("status") != "in-progress":
        raise IsolationError(
            f"runtime-hotfix applies to an active task; {task_id} is {fields.get('status')}")
    if str(fields.get("worktree", "")) not in ("", "null") and Path(
            str(fields.get("worktree"))).resolve() != primary.resolve():
        raise IsolationError(
            "runtime-hotfix applies to a serial task working in the primary; "
            f"{task_id} records another worktree")
    recorded_base = fields.get("base")
    if not isinstance(recorded_base, str) or not re.fullmatch(r"[0-9a-f]{40}", recorded_base):
        raise IsolationError(f"{task_id} records no full base; the hotfix cannot be bound")
    command = _common.task_verify_command(task_text)
    if not command:
        raise IsolationError(f"{task_id} has no Verify command to re-run")
    new_digest = runtime_digest.strip().lower()
    if re.fullmatch(r"[0-9a-f]{64}", new_digest) is None:
        raise IsolationError("--runtime must be the 64-hex digest of a published runtime")
    manifest_path = status_runtime.runtime_home() / new_digest / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise IsolationError(
            f"runtime {new_digest} is not published in the store: {error}"
        ) from error
    try:
        status_runtime.validate_runtime({
            "schema": status_runtime.RUNTIME_SCHEMA,
            "version": str(manifest.get("version", "")),
            "digest": new_digest,
        })
        declaration = status_runtime.declaration(primary)
    except (OSError, ValueError) as error:
        raise IsolationError(f"runtime-hotfix refused: {error}") from error
    old_digest = str(declaration.get("digest", ""))
    if old_digest == new_digest:
        raise IsolationError("runtime-hotfix requires a different runtime than the pinned one")
    sidecar = ensure_verify_sidecar(
        primary, recorded_base, verify_branch_name(f"runtime-hotfix-{task_id}")
    )
    sidecar_path = Path(str(sidecar["worktree"]))
    reproduce_verify_sidecar(sidecar_path, _hotfix_snapshot_tree(primary))
    # The re-run must prove the task under the REPLACEMENT runtime: write the
    # new declaration into the sidecar's pin before Verify runs (#480). The
    # primary's pin stays untouched; sidecar effects are the point of the
    # sidecar.
    sidecar_pin = sidecar_path / RUNTIME_PIN
    sidecar_pin.parent.mkdir(parents=True, exist_ok=True)
    _common.atomic_write(sidecar_pin, json.dumps({
        "schema": status_runtime.RUNTIME_SCHEMA,
        "version": str(manifest.get("version", "")),
        "digest": new_digest,
    }, indent=2, sort_keys=True) + "\n")
    completed = subprocess.run(
        ("sh", "-c", command), cwd=str(sidecar_path),
        encoding="utf-8", errors="replace", capture_output=True,
    )
    clean_verify(primary, sidecar_path, recorded_base, str(sidecar["branch"]))
    retire(primary, sidecar_path, str(sidecar["branch"]), False)
    if completed.returncode != 0:
        raise IsolationError(
            f"{task_id} Verify failed in the hotfix sidecar; the hotfix is refused")
    receipt = (
        f"- {_date.today().isoformat()} — runtime-hotfix: task {task_id} "
        f"base {recorded_base} runtime {old_digest} -> {new_digest} "
        f"authorized by {authority}"
    )
    blob = run_git(primary, "hash-object", "-w", "--stdin", input=receipt[2:])
    if blob.returncode != 0:
        raise IsolationError("runtime-hotfix could not record its receipt blob")
    created = run_git(
        primary, "update-ref", runtime_hotfix_ref(task_id, recorded_base),
        blob.stdout.strip(),
    )
    if created.returncode != 0:
        raise IsolationError("runtime-hotfix could not record its authorization ref")
    _append_task_log(primary, task_file, receipt)
    return {
        "task": task_id,
        "base": recorded_base,
        "old_runtime": old_digest,
        "new_runtime": new_digest,
        "receipt": receipt,
        "authorization_ref": runtime_hotfix_ref(task_id, recorded_base),
    }


def _deactivation_target(worktree: Path, task_id: str, task_branch: str) -> Tuple[Path, str]:
    worktree = require_directory(worktree, "task worktree")
    if worktree_root(worktree) != worktree:
        raise IsolationError(f"task worktree is not its Git root: {worktree}")
    task_id = validate_task_id(task_id)
    expected_branch = task_branch_name(task_id)
    if (
        task_branch != expected_branch
        or require_attached(worktree) != expected_branch
    ):
        raise IsolationError("task deactivation branch does not match the task worktree")
    return worktree, task_id


def deactivate_task(
    worktree: Path, task_id: str, task_branch: str
) -> Dict[str, object]:
    worktree, task_id = _deactivation_target(worktree, task_id, task_branch)
    _delete_task_authorization(worktree, task_branch)
    return {
        "status": "deactivated",
        "task_branch": task_branch,
        "task_id": task_id,
        "worktree": str(worktree),
    }


def reject_task(worktree: Path, task_id: str, task_branch: str) -> Dict[str, object]:
    """Deactivate on the operator's decision: the attempt can never be reauthorized (#572).

    `finish` calls deactivate_task instead. The rejection is saved before the ref is
    deleted, also when the ref is already gone; when it cannot be saved, the ref stays.
    """
    worktree, task_id = _deactivation_target(worktree, task_id, task_branch)
    try:
        with contextlib.ExitStack() as locks:
            for ledger in sorted({state.parents[2] for state, _ in _isolate_attempts(worktree, task_id)}):
                locks.enter_context(_common.exclusive_lock(ledger / "driver.lock", blocking=False))
            for state, record in _isolate_attempts(worktree, task_id):  # read again under the lock
                if not record.get("deactivated_at"):
                    record["deactivated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                    _common.atomic_write(state, json.dumps(record, indent=2, sort_keys=True) + "\n")
            return deactivate_task(worktree, task_id, task_branch)
    except BlockingIOError as error:
        raise IsolationError("another dispatch_driver invocation holds the lock") from error
    except OSError as error:
        raise IsolationError(f"could not save the rejection of {task_id}: {error}") from error


def _landed_task_text(text: str, base: str) -> str:
    head, body = split_frontmatter(text)
    values = {**LANDED_FIELDS, "base": base}
    found = set()
    lines = []
    for line in head:
        key = line.split(":", 1)[0]
        if key in values:
            if key in found:
                raise IsolationError(f"task frontmatter repeats {key}")
            if key == "base":
                recorded_base = _unquote(line.split(":", 1)[1])
                if recorded_base not in {"null", base}:
                    raise IsolationError(
                        "task frontmatter base must be null or match landing base"
                    )
            found.add(key)
            lines.append(f"{key}: {values[key]}")
        else:
            lines.append(line)
    missing = sorted(values.keys() - found)
    if missing:
        raise IsolationError("task frontmatter missing landing fields: " + ", ".join(missing))
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def _read_regular_file(path: Path) -> tuple[bytes, int]:
    descriptor = -1
    try:
        initial = path.lstat()
        if not stat.S_ISREG(initial.st_mode):
            raise IsolationError(f"task path is not a regular file: {path}")
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        metadata = os.fstat(descriptor)
        current = path.lstat()
        initial_identity = (initial.st_dev, initial.st_ino)
        opened_identity = (metadata.st_dev, metadata.st_ino)
        current_identity = (current.st_dev, current.st_ino)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or not stat.S_ISREG(current.st_mode)
            or initial_identity != opened_identity
            or current_identity != opened_identity
        ):
            raise IsolationError(f"task path is not a regular file: {path}")
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = -1
            return stream.read(), stat.S_IMODE(metadata.st_mode)
    except OSError as error:
        raise IsolationError(f"task path is not a regular file: {path}") from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _read_task_text(path: Path) -> tuple[str, int]:
    data, mode = _read_regular_file(path)
    try:
        return data.decode("utf-8"), mode
    except UnicodeDecodeError as error:
        raise IsolationError(f"task file is not UTF-8: {path}") from error


def _replace_regular_file(path: Path, data: bytes, mode: int) -> None:
    descriptor = -1
    temporary_path: Optional[Path] = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            dir=path.parent, prefix=f".{path.name}."
        )
        temporary_path = Path(temporary_name)
        os.chmod(temporary_path, mode)
        with os.fdopen(descriptor, "wb") as stream:
            descriptor = -1
            stream.write(data)
        os.replace(temporary_path, path)
        temporary_path = None
    except OSError as error:
        raise IsolationError(f"could not replace task file {path}: {error}") from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def stamp_task_landed(task_path: Path, base: str) -> None:
    """Write the orchestrator-owned landing state into the task frontmatter."""
    text, mode = _read_task_text(task_path)
    _replace_regular_file(
        task_path, _landed_task_text(text, base).encode("utf-8"), mode
    )


def block_serial_task(
    primary: Path, task_file: str, task_id: str, base: str
) -> Dict[str, str]:
    """Record an explicit blocked result on its still-active serial task."""
    primary = require_directory(primary, "primary worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    normalized_task = relative_posix(task_file)
    if not normalized_task.startswith(".project/tasks/"):
        raise IsolationError("serial task file must stay under .project/tasks/")
    task_id = validate_task_id(task_id)
    expected_base = require_commit(primary, require_full_sha(base))
    task_path = _real_file(primary, normalized_task, "serial task file")
    text, mode = _read_task_text(task_path)
    fields, error = task_frontmatter(text)
    if error or fields is None:
        raise IsolationError(error or "serial task frontmatter is unreadable")
    if fields.get("id") != task_id:
        raise IsolationError("serial task id changed before blocked result")
    if fields.get("status") not in {"in-progress", "blocked"}:
        raise IsolationError("serial task is no longer active")
    if fields.get("base") != expected_base:
        raise IsolationError("serial task base changed before blocked result")
    if fields.get("task_branch") != "null":
        raise IsolationError("serial task records a task branch")
    recorded_worktree = fields.get("worktree")
    if not isinstance(recorded_worktree, str) or Path(recorded_worktree).resolve() != primary:
        raise IsolationError("serial task worktree changed before blocked result")

    if fields.get("status") == "blocked":
        return {"task_id": task_id, "task_file": normalized_task,
                "base": expected_base, "status": "blocked"}

    head, body = split_frontmatter(text)
    replaced = False
    lines = []
    for line in head:
        if _frontmatter_key(line) == "status":
            if replaced:
                raise IsolationError("serial task frontmatter repeats status")
            replaced = True
            lines.append("status: blocked")
        else:
            lines.append(line)
    if not replaced:
        raise IsolationError("serial task frontmatter is missing status")
    _replace_regular_file(
        task_path, ("---\n" + "\n".join(lines) + "\n---\n" + body).encode("utf-8"), mode
    )
    return {"task_id": task_id, "task_file": normalized_task,
            "base": expected_base, "status": "blocked"}


def _restore_landing_state(
    worktree: Path, task_path: Path, task_bytes: bytes, task_mode: int, index_tree: str
) -> None:
    errors = []
    try:
        _replace_regular_file(task_path, task_bytes, task_mode)
    except IsolationError as error:
        errors.append(str(error))
    restored = run_git(worktree, "read-tree", index_tree)
    if restored.returncode != 0:
        errors.append((restored.stderr or restored.stdout).strip() or "index restore failed")
    if errors:
        raise IsolationError("could not restore landing state: " + "; ".join(errors))


def _restore_rejected_commit(
    repo: Path, commit: str, parent: str, worktree_tree: str
) -> None:
    if current_sha(repo) != commit:
        raise IsolationError("HEAD moved after the rejected landing commit")
    moved = run_git(repo, "update-ref", "HEAD", parent, commit)
    if moved.returncode != 0:
        detail = (moved.stderr or moved.stdout).strip() or "could not restore HEAD"
        raise IsolationError(detail)
    restored = run_git(repo, "read-tree", "--reset", "-u", worktree_tree)
    if restored.returncode != 0:
        detail = (
            (restored.stderr or restored.stdout).strip()
            or "could not restore the verified tree"
        )
        raise IsolationError(detail)


def _stamp_and_commit(
    worktree: Path,
    base: str,
    subject: str,
    task_file: str,
    allowed: Set[str],
    tolerated: Set[str] = frozenset(),
) -> tuple[str, Dict[str, Optional[tuple[str, str]]]]:
    task_path = worktree / task_file
    task_text, task_mode = _read_task_text(task_path)
    task_bytes = task_text.encode("utf-8")
    stamped_text = _landed_task_text(task_text, base)
    stamped = stamped_text.encode("utf-8")
    _, landing_error = _landing_state(
        worktree,
        base,
        task_file,
        stamped_text,
        subject,
        allowed,
        clean_after=True,
    )
    if landing_error:
        raise IsolationError(landing_error)
    pending = uncommitted_paths(worktree)
    if stamped != task_bytes:
        pending.add(task_file)
    # A runtime hotfix receipt for exactly this task and base admits the
    # runtime pin path into this landing — nothing else does (#480).
    hotfix_allowed = runtime_hotfix_allowed_paths(worktree, task_text, task_file, base)
    validate_allowed_changes(worktree, base, pending, allowed | hotfix_allowed, tolerated)
    original_head = current_sha(worktree)
    index_tree = git_output(worktree, "write-tree")
    try:
        _replace_regular_file(task_path, stamped, task_mode)
        body = task_commit_body(task_file, uncommitted_paths(worktree) - tolerated, base)
        commit, verified_tree, verified_delta = commit_allowed_changes(
            worktree, base, subject, allowed, body, tolerated
        )
        proof_error = _landing_commit_proof_error(
            worktree,
            commit,
            original_head,
            task_file,
            base,
            allowed,
            verified_delta,
        )
        if proof_error:
            try:
                _restore_rejected_commit(
                    worktree, commit, original_head, verified_tree
                )
            except IsolationError as restore_error:
                raise IsolationError(
                    f"landing commit proof failed: {proof_error}; {restore_error}"
                ) from restore_error
            raise IsolationError(f"landing commit proof failed: {proof_error}")
        return commit, verified_delta
    except BaseException as error:
        if current_sha(worktree) != original_head:
            raise IsolationError(
                f"landing failed after HEAD changed; refusing rollback: {error}"
            ) from error
        try:
            _restore_landing_state(
                worktree, task_path, task_bytes, task_mode, index_tree
            )
        except IsolationError as restore_error:
            raise IsolationError(f"{error}; {restore_error}") from error
        raise
def land(
    primary: Path,
    source: Path,
    base: str,
    task_id: str,
    title: str,
    task_file: str,
    allow_paths: Sequence[str],
) -> Dict[str, object]:
    primary = require_directory(primary, "primary worktree")
    source = require_directory(source, "source worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    if worktree_root(source) != source:
        raise IsolationError(f"source is not its Git root: {source}")
    if common_git_dir(primary) != common_git_dir(source):
        raise IsolationError("source worktree belongs to another repository")
    # The source holds the task's own .gitignore edits, so a task that anchors a rule can land.
    ignore_error = _common.project_ignore_error(source)
    if ignore_error:
        raise IsolationError(ignore_error)
    bound = require_bound(primary)
    source_branch = require_attached(source)
    resolved_base = require_commit(primary, require_full_sha(base))
    validate_task_id(task_id)
    try:
        subject = task_commit_subject(task_id, title)
    except ValueError as error:
        raise IsolationError(str(error)) from error
    allowed = {relative_posix(task_file)}
    for path in allow_paths:
        allowed.add(relative_posix(path))
    # A runtime-hotfix receipt for exactly this task and base admits the
    # runtime pin path into this landing — nothing else does (#480).
    task_text, _ = _read_task_text(primary / relative_posix(task_file))
    allowed |= runtime_hotfix_allowed_paths(
        primary, task_text, relative_posix(task_file), resolved_base)
    serial = source == primary
    if serial:
        if source_branch != bound:
            raise IsolationError("serial landing requires the bound branch")
        if current_sha(primary) != resolved_base:
            raise IsolationError("serial landing requires HEAD to equal the recorded base")
        commit, _ = _stamp_and_commit(
            primary,
            resolved_base,
            subject,
            relative_posix(task_file),
            allowed,
            BOOKKEEPING_PATHS,
        )
        return {
            "bound_branch": bound,
            "commit": commit,
            "mode": "serial",
            "source_commit": commit,
            "subject": subject,
        }
    expected_branch = task_branch_name(task_id)
    if source_branch != expected_branch:
        raise IsolationError(
            f"source branch is {source_branch}, expected {expected_branch}"
        )
    if require_attached(primary) != bound:
        raise IsolationError("primary left the bound branch")
    dirty = sorted(uncommitted_paths(primary) - BOOKKEEPING_PATHS)
    if dirty:
        raise IsolationError(
            "primary worktree is dirty; refusing to cherry-pick: "
            + ", ".join(dirty)
            + "; commit or remove those paths in the primary worktree first"
        )
    source_dirty = bool(uncommitted_paths(source))
    if source_dirty:
        if current_sha(source) != resolved_base:
            raise IsolationError("dirty parallel source HEAD must equal the recorded base")
        source_commit, source_delta = _stamp_and_commit(
            source, resolved_base, subject, relative_posix(task_file), allowed
        )
    else:
        source_commit = current_sha(source)
        if source_commit == resolved_base:
            raise IsolationError("no changes to land")
        source_delta = _tree_delta(source, resolved_base, source_commit)
    source_parent, parent_error = _single_parent(source, source_commit)
    if parent_error or source_parent != resolved_base:
        raise IsolationError(
            parent_error or "clean parallel source commit parent must equal the recorded base"
        )
    if uncommitted_paths(source):
        raise IsolationError("source worktree is dirty after creating the task commit")
    source_body = git_output(source, "log", "-1", "--format=%b", source_commit)
    _, proof_error = _prove_task_commit(
        source,
        source_commit,
        source_body,
        relative_posix(task_file),
        resolved_base,
        None,
        allowed,
    )
    if proof_error:
        raise IsolationError(f"source commit body/task proof failed: {proof_error}")
    landing_parent = current_sha(primary)
    picked = run_git(primary, "cherry-pick", source_commit)
    if picked.returncode != 0:
        run_git(primary, "cherry-pick", "--abort")
        if git_output(primary, "status", "--porcelain"):
            raise IsolationError("cherry-pick failed and primary is not clean after abort")
        if require_attached(primary) != bound:
            raise IsolationError("cherry-pick failed and primary is no longer on the bound branch")
        detail = (picked.stderr or picked.stdout).strip() or "cherry-pick conflict"
        raise IsolationError(f"conflict: {detail}")
    commit = current_sha(primary)
    proof_error = _landing_commit_proof_error(
        primary,
        commit,
        landing_parent,
        relative_posix(task_file),
        resolved_base,
        allowed,
        source_delta,
    )
    if proof_error:
        try:
            _restore_rejected_commit(
                primary, commit, landing_parent, landing_parent
            )
        except IsolationError as restore_error:
            raise IsolationError(
                f"landing commit proof failed: {proof_error}; {restore_error}"
            ) from restore_error
        raise IsolationError(f"landing commit proof failed: {proof_error}")
    return {
        "bound_branch": bound,
        "commit": commit,
        "mode": "parallel",
        "source_commit": source_commit,
        "subject": subject,
    }


def git_text(repo: Path, *arguments: str) -> str:
    result = run_git(repo, *arguments)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip() or "git command failed"
        raise IsolationError(detail)
    return result.stdout


def _tree_delta(
    repo: Path, before: str, after: str
) -> Dict[str, Optional[tuple[str, str]]]:
    raw = git_text(
        repo,
        "diff",
        "--raw",
        "--no-abbrev",
        "--no-renames",
        "-z",
        before,
        after,
        "--",
    )
    records = raw.split("\0")
    if records and records[-1] == "":
        records.pop()
    if len(records) % 2:
        raise IsolationError("could not parse tree delta")
    delta: Dict[str, Optional[tuple[str, str]]] = {}
    for metadata, path in zip(records[0::2], records[1::2]):
        fields = metadata.split()
        if (
            len(fields) != 5
            or not fields[0].startswith(":")
            or not path
            or path in delta
        ):
            raise IsolationError("could not parse tree delta")
        mode = fields[1]
        oid = fields[3]
        delta[path] = None if mode == "000000" else (mode, oid)
    return delta


def _frontmatter_key(line: str) -> Optional[str]:
    match = FIELD_PATTERN.match(line)
    return match.group("key") if match is not None else None


def _single_parent(repo: Path, sha: str) -> tuple[Optional[str], Optional[str]]:
    parents = git_output(repo, "show", "-s", "--format=%P", sha).split()
    if len(parents) != 1:
        return None, "task commit must have exactly one parent"
    return parents[0], None


def _immutable_frontmatter(lines: Sequence[str]) -> list[str]:
    return [line for line in lines if _frontmatter_key(line) not in LANDING_MUTABLE_FIELDS]


def _landing_transition_error(
    before_head: Sequence[str],
    after_head: Sequence[str],
    before_fields: Dict[str, object],
    after_fields: Dict[str, object],
    base: str,
) -> Optional[str]:
    for key in LANDING_MUTABLE_FIELDS:
        if sum(_frontmatter_key(line) == key for line in before_head) != 1:
            return f"base task frontmatter must contain one {key} field"
        if sum(_frontmatter_key(line) == key for line in after_head) != 1:
            return f"landed task frontmatter must contain one {key} field"
    if _immutable_frontmatter(after_head) != _immutable_frontmatter(before_head):
        return "task frontmatter changes fields outside landing metadata"
    if before_fields.get("status") == "done":
        return "base task is already done"
    expected = {**LANDED_FIELDS, "base": base}
    for key, value in expected.items():
        if after_fields.get(key) != value:
            return f"landed task frontmatter has invalid {key}"
    agent = after_fields.get("agent")
    if not isinstance(agent, str) or agent in {"", "null"}:
        return "landed task frontmatter has no assigned agent"
    return None


def _declared_task_paths(
    fields: Dict[str, object],
) -> tuple[Optional[Set[str]], Optional[str]]:
    raw_files = fields.get("files")
    if not isinstance(raw_files, list) or not all(
        isinstance(item, str) for item in raw_files
    ):
        return None, "base task frontmatter has invalid files"
    try:
        return {relative_posix(item) for item in raw_files}, None
    except IsolationError as error:
        return None, str(error)


def _tree_blob_map(repo: Path, revision: str) -> Dict[str, tuple[str, str, str]]:
    """{path: (mode, type, oid)} for one commit's full tree."""
    mapping: Dict[str, tuple[str, str, str]] = {}
    for entry in git_output(
        repo, "ls-tree", "-r", "-z", revision
    ).split("\0"):
        if not entry:
            continue
        meta, separator, name = entry.partition("\t")
        if not separator:
            continue
        parts = meta.split()
        if len(parts) == 3:
            mapping[name] = (parts[0], parts[1], parts[2])
    return mapping


def _regular_blob_oid(repo: Path, revision: str, path: str) -> str:
    # A full-sha revision addresses immutable content: the listing answers
    # once per run (#469). Moving names are never cached, but within one
    # read-only run HEAD is the entrypoint's recorded head, so resolve it.
    if revision == "HEAD":
        recorded = _RECOVERY_MEMO.get(("head-sha", str(repo)))
        if isinstance(recorded, str):
            # Every task compares against the same run head: one full listing
            # answers all of them (#469).
            map_key = ("head-tree", str(repo), recorded)
            if map_key not in _RECOVERY_MEMO:
                _RECOVERY_MEMO[map_key] = _tree_blob_map(repo, recorded)
            mapping = _RECOVERY_MEMO[map_key]
            assert isinstance(mapping, dict)
            entry = mapping.get(path)
            if entry is None or entry[1] != "blob" or entry[0] not in {"100644", "100755"}:
                raise IsolationError(f"task path is not a regular file in HEAD: {path}")
            return entry[2]
    key = ("blob-oid", str(repo), revision, path)
    if _FULL_SHA.fullmatch(revision) is not None and key in _RECOVERY_MEMO:
        return str(_RECOVERY_MEMO[key])
    entries = git_output(repo, "ls-tree", revision, "--", path).splitlines()
    if len(entries) != 1:
        raise IsolationError(f"task path is not a regular file in {revision}: {path}")
    parts = entries[0].split(maxsplit=3)
    if len(parts) != 4 or parts[0] not in {"100644", "100755"} or parts[1] != "blob":
        raise IsolationError(f"task path is not a regular file in {revision}: {path}")
    if _FULL_SHA.fullmatch(revision) is not None:
        _RECOVERY_MEMO[key] = parts[2]
    return parts[2]


def _base_task_contract(
    repo: Path, base: str, task_file: str
) -> tuple[list[str], str, Dict[str, object], Set[str]]:
    _regular_blob_oid(repo, base, task_file)
    text = git_text(repo, "show", f"{base}:{task_file}")
    head, body = split_frontmatter(text)
    fields, error = task_frontmatter(text)
    if error or fields is None:
        raise IsolationError(error or "base task frontmatter is unreadable")
    files, files_error = _declared_task_paths(fields)
    if files_error or files is None:
        raise IsolationError(files_error or "base task files are unreadable")
    return head, body, fields, {task_file, *files}


def _clean_task_text(repo: Path, path: str, text: str) -> str:
    oid = _clean_blob_oid(repo, path, text, write=True)
    return git_text(repo, "cat-file", "blob", oid)


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _landing_state(
    repo: Path,
    base: str,
    task_file: str,
    after_text: str,
    subject: str,
    allowed: Optional[Set[str]],
    *,
    clean_after: bool = False,
) -> tuple[Optional[Set[str]], Optional[str]]:
    try:
        before_head, before_body, before_fields, contract_paths = _base_task_contract(
            repo, base, task_file
        )
        if clean_after:
            after_text = _clean_task_text(repo, task_file, after_text)
        after_head, after_body = split_frontmatter(after_text)
    except IsolationError as error:
        return None, str(error)
    after_fields, after_error = task_frontmatter(after_text)
    if after_error or after_fields is None:
        return contract_paths, after_error or "landed task frontmatter is unreadable"
    try:
        expected_subject = task_commit_subject(
            str(before_fields.get("id", "")), str(before_fields.get("title", ""))
        )
    except ValueError as error:
        return contract_paths, str(error)
    if subject != expected_subject:
        return (
            contract_paths,
            f"source commit subject is {subject!r}, expected {expected_subject!r}",
        )
    # The runtime pin path joins only with a matching hotfix receipt (#480).
    receipt_allowed = runtime_hotfix_allowed_paths(repo, after_text, task_file, base)
    comparable = allowed - receipt_allowed if allowed is not None else None
    if comparable is not None and comparable != contract_paths:
        missing = sorted(contract_paths - comparable)
        extra = sorted(comparable - contract_paths)
        details = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if extra:
            details.append("extra " + ", ".join(extra))
        return (
            contract_paths,
            "landing allow-list differs from the base task: " + "; ".join(details),
        )
    transition_error = _landing_transition_error(
        before_head, after_head, before_fields, after_fields, base
    )
    if transition_error:
        return contract_paths, transition_error
    if not _normalize_newlines(after_body).startswith(
        _normalize_newlines(before_body)
    ):
        return contract_paths, "task file body is not append-only"
    return contract_paths, None


def _landing_retry_error(
    repo: Path, base: str, task_file: str, task_text: str, subject: str
) -> Optional[str]:
    contract_paths, error = _landing_state(
        repo, base, task_file, task_text, subject, None
    )
    if error or contract_paths is None:
        return error or "base task contract is unreadable"
    pending = uncommitted_paths(repo)
    if task_file not in pending:
        return "interrupted landing does not retain the task change"
    try:
        validate_allowed_changes(repo, base, pending, contract_paths, BOOKKEEPING_PATHS)
    except IsolationError as validation_error:
        return str(validation_error)
    return None


def _prove_task_commit(
    repo: Path,
    sha: str,
    body: str,
    task_file: str,
    expected_base: str,
    current_task_text: Optional[str],
    allowed: Optional[Set[str]] = None,
    compare_head: bool = True,
) -> tuple[Optional[str], Optional[str]]:
    """Return (base, None) when `sha` is this task's landing commit, else (None, reason)."""
    base = next((line[6:].strip() for line in body.splitlines() if line.startswith("Base: ")), None)
    if not base:
        return None, "body has no Base: field"
    if base != expected_base:
        return None, "body Base: differs from the task's recorded base"
    parent, parent_error = _single_parent(repo, sha)
    if parent_error or parent is None:
        return None, parent_error or "task commit parent is unreadable"
    if run_git(repo, "merge-base", "--is-ancestor", base, parent).returncode != 0:
        return None, "commit does not descend from its Base:"
    try:
        after_oid = _regular_blob_oid(repo, sha, task_file)
        after_text = git_text(repo, "show", f"{sha}:{task_file}")
    except IsolationError as error:
        return None, str(error)
    subject = git_output(repo, "log", "-1", "--format=%s", sha)
    contract_paths, landing_error = _landing_state(
        repo, base, task_file, after_text, subject, allowed
    )
    if contract_paths is None:
        return None, landing_error or "base task contract is unreadable"
    changed = set(
        git_output(
            repo, "diff-tree", "--no-commit-id", "--name-only", "-r", sha
        ).splitlines()
    )
    if task_file not in changed:
        return None, "commit does not touch the task file"
    committed_pin = None
    if RUNTIME_PIN in changed:
        shown = run_git(repo, "show", f"{sha}:{RUNTIME_PIN}")
        committed_pin = shown.stdout if shown.returncode == 0 else ""
    stray = undeclared_paths(
        repo, base, changed,
        contract_paths | runtime_hotfix_allowed_paths(
            repo, after_text, task_file, base, pin_text=committed_pin))
    if stray:
        return None, f"commit touches undeclared paths: {', '.join(stray)}"
    if landing_error:
        return None, landing_error
    if body != task_commit_body(task_file, changed, base).strip():
        return None, "body Task:/Files: fields do not match the changed paths"
    if current_task_text is not None:
        try:
            current_oid = _clean_blob_oid(
                repo, task_file, current_task_text, write=False
            )
            current_head_oid = (
                _regular_blob_oid(repo, "HEAD", task_file)
                if compare_head
                else after_oid
            )
        except IsolationError as error:
            return None, str(error)
        if after_oid != current_head_oid or after_oid != current_oid:
            return None, "current done task differs from its landing commit"
    return base, None


def _landing_commit_proof_error(
    repo: Path,
    commit: str,
    expected_parent: str,
    task_file: str,
    expected_base: str,
    allowed: Set[str],
    expected_delta: Dict[str, Optional[tuple[str, str]]],
) -> Optional[str]:
    parent, parent_error = _single_parent(repo, commit)
    if parent_error or parent != expected_parent:
        return parent_error or "landing commit parent differs from the pre-landing HEAD"
    try:
        current_task_text, _ = _read_task_text(repo / task_file)
        body = git_output(repo, "log", "-1", "--format=%b", commit)
    except IsolationError as error:
        return str(error)
    _, proof_error = _prove_task_commit(
        repo,
        commit,
        body,
        task_file,
        expected_base,
        current_task_text,
        allowed,
    )
    if proof_error:
        return proof_error
    try:
        actual_delta = _tree_delta(repo, expected_parent, commit)
    except IsolationError as error:
        return str(error)
    if actual_delta != expected_delta:
        return "landing commit tree differs from the verified changes"
    pending = uncommitted_paths(repo) - BOOKKEEPING_PATHS
    if pending:
        return "landing left uncommitted paths: " + ", ".join(sorted(pending))
    return None


def _task_branch_proof_error(
    repo: Path, branch: str, base: str, landed_commit: str
) -> Optional[str]:
    branch_commit = require_commit(repo, branch)
    branch_parent, branch_parent_error = _single_parent(repo, branch_commit)
    if branch_parent_error or branch_parent != base:
        return branch_parent_error or "retained task branch parent differs from Base:"
    landed_parent, landed_parent_error = _single_parent(repo, landed_commit)
    if landed_parent_error or landed_parent is None:
        return landed_parent_error or "landing commit parent is unreadable"
    if run_git(repo, "merge-base", "--is-ancestor", base, landed_parent).returncode != 0:
        return "landing commit does not descend from Base:"
    branch_subject = git_output(repo, "log", "-1", "--format=%s", branch_commit)
    landed_subject = git_output(repo, "log", "-1", "--format=%s", landed_commit)
    branch_body = git_output(repo, "log", "-1", "--format=%b", branch_commit)
    landed_body = git_output(repo, "log", "-1", "--format=%b", landed_commit)
    if branch_subject != landed_subject or branch_body != landed_body:
        return "retained task branch message differs from the landing commit"
    try:
        branch_delta = _tree_delta(repo, base, branch_commit)
        landed_delta = _tree_delta(repo, landed_parent, landed_commit)
    except IsolationError as error:
        return str(error)
    if branch_delta != landed_delta:
        return "retained task branch differs from the landing commit"
    return None


def only_missing_files(worktree: Path) -> bool:
    """True when the only difference of a worktree from its HEAD is tracked files that are missing.

    An untracked or a gitignored file is content that Git does not have, so it makes this False.
    """
    status = run_git(worktree, "status", "--porcelain", "--untracked-files=all", "--ignored=matching")
    lines = status.stdout.splitlines()
    return status.returncode == 0 and bool(lines) and all(line.startswith(" D") for line in lines)


def holds_only_landed_files(repo: Path, path: Path, commits: Sequence[str]) -> bool:
    """True when `path` is a directory, not a usable worktree, that holds only files of `commits`.

    Each file must be the same blob at the same path in one of the commits, so the removal of
    the directory loses nothing that Git does not have. A check that cannot be done is False.
    """

    def unreadable(error: OSError) -> None:
        raise error

    try:
        if path.is_symlink() or not path.is_dir() or path.resolve() != path:
            return False
        root = run_git(path, "rev-parse", "--show-toplevel")
        if root.returncode == 0 and Path(root.stdout.strip()).resolve() == path:
            return False
        files = []
        for folder, folders, names in os.walk(path, onerror=unreadable):
            if any(os.path.islink(os.path.join(folder, name)) for name in folders):
                return False
            files += [os.path.join(folder, name) for name in names]
        # What a removal left of the worktree link is not content.
        files = [name for name in files if name != str(path / ".git")]
        if not all(stat.S_ISREG(os.lstat(name).st_mode) for name in files):
            return False
        known = {
            entry.split(" ", 2)[2]
            for commit in commits
            for entry in git_text(repo, "ls-tree", "-r", "-z", commit).split("\0")
            if entry
        }
        hashed = run_git(repo, "hash-object", "--stdin-paths", input="".join(f"{name}\n" for name in files))
    except (OSError, IsolationError):
        return False
    hashes = hashed.stdout.split()
    return hashed.returncode == 0 and len(hashes) == len(files) and all(
        f"{sha}\t{Path(name).relative_to(path).as_posix()}" in known for sha, name in zip(hashes, files)
    )


def _worktree_report(
    primary: Path, path: Path, expected_branch: str
) -> tuple[Optional[Dict[str, object]], Optional[str]]:
    if not os.path.lexists(path):
        return None, None
    if path.is_symlink() or not path.is_dir() or path.resolve() != path:
        return None, f"sidecar path is not an owned worktree: {path}"
    try:
        if worktree_root(path) != path:
            return None, f"sidecar path is not its Git root: {path}"
        if common_git_dir(path) != common_git_dir(primary):
            return None, f"sidecar belongs to another repository: {path}"
        branch = require_attached(path)
        if branch != expected_branch:
            return None, f"sidecar is on {branch}, expected {expected_branch}"
        return {
            "path": str(path),
            "branch": branch,
            "clean": not git_output(
                path, "status", "--porcelain", "--untracked-files=all"
            ),
        }, None
    except IsolationError as error:
        return None, f"invalid sidecar worktree {path}: {error}"


def _primary_worktree_report(
    primary: Path, bound: str, head: str
) -> tuple[Optional[Dict[str, object]], Optional[str]]:
    """The primary's own worktree report, answered once per recovery run.

    Recovery is read-only and the run's head is fixed, so every serial task
    sees the same answer; the entrypoint-cleared memo scopes it to one run
    (#469).
    """
    key = ("primary-report", str(primary), bound, head)
    if key in _RECOVERY_MEMO:
        return _RECOVERY_MEMO[key]  # type: ignore[return-value]
    report = _worktree_report(primary, primary, bound)
    _RECOVERY_MEMO[key] = report
    return report


def _retained_task_contract_error(
    current_text: str, isolate_text: str
) -> Optional[str]:
    try:
        current_head, current_body = split_frontmatter(current_text)
        isolate_head, isolate_body = split_frontmatter(isolate_text)
    except IsolationError as error:
        return str(error)
    if _immutable_frontmatter(isolate_head) != _immutable_frontmatter(current_head):
        return "retained task contract differs from the current task"
    if not _normalize_newlines(isolate_body).startswith(
        _normalize_newlines(current_body)
    ):
        return "retained task body does not extend the current task"
    return None


def _resume_task_error(
    current_text: str,
    isolate_text: str,
    task_id: str,
    title: str,
    base: str,
    worktree: str,
    task_branch: str,
) -> Optional[str]:
    isolate_head, _ = split_frontmatter(isolate_text)
    isolate_fields, fields_error = task_frontmatter(isolate_text)
    if fields_error or isolate_fields is None:
        return fields_error or "retained task frontmatter is unreadable"
    expected = {
        "id": task_id,
        "title": title,
        "status": "in-progress",
        "base": base,
        "task_branch": task_branch,
    }
    for key, value in expected.items():
        if (
            sum(_frontmatter_key(line) == key for line in isolate_head) != 1
            or isolate_fields.get(key) != value
        ):
            return f"retained task has invalid {key}"
    recorded_worktree = isolate_fields.get("worktree")
    if (
        sum(_frontmatter_key(line) == "worktree" for line in isolate_head) != 1
        or not isinstance(recorded_worktree, str)
        or Path(recorded_worktree).resolve() != Path(worktree).resolve()
    ):
        return "retained task has invalid worktree"
    agent = isolate_fields.get("agent")
    if (
        sum(_frontmatter_key(line) == "agent" for line in isolate_head) != 1
        or not isinstance(agent, str)
        or agent in {"", "null"}
    ):
        return "retained task has no assigned agent"
    return _retained_task_contract_error(current_text, isolate_text)


def _serial_bookkeeping_error(primary: Path, base: str, head: str) -> Optional[str]:
    """Prove that serial task history advanced only through linear .project commits."""
    if base == head:
        return None
    key = ("serial-bookkeeping", str(primary), base, head)
    if key in _RECOVERY_MEMO:
        return _RECOVERY_MEMO[key]  # type: ignore[return-value]
    error = _serial_bookkeeping_proof(primary, base, head)
    _RECOVERY_MEMO[key] = error
    return error


def _serial_bookkeeping_proof(primary: Path, base: str, head: str) -> Optional[str]:
    if run_git(primary, "merge-base", "--is-ancestor", base, head).returncode != 0:
        return "recorded base is not an ancestor of the current branch"
    commits = git_output(
        primary, "rev-list", "--first-parent", "--reverse", f"{base}..{head}"
    ).splitlines()
    previous = base
    for commit in commits:
        parents = git_output(primary, "rev-list", "--parents", "-n", "1", commit).split()
        if len(parents) != 2 or parents[1] != previous:
            return "history contains an unproven merge or commit sequence"
        paths = git_output(
            primary,
            "diff-tree",
            "--no-commit-id",
            "--name-only",
            "-r",
            "--no-renames",
            previous,
            commit,
        ).splitlines()
        if not paths:
            return "history contains an empty commit"
        if any(path != ".project" and not path.startswith(".project/") for path in paths):
            return "history contains changes outside .project"
        previous = commit
    if previous != head:
        return "history does not prove a first-parent path from the recorded base"
    return None


MEMBER_RECORD_RE = re.compile(
    r"Task: (?P<task>\S+)\nBase: (?P<base>[0-9a-f]{40})\n"
    r"Member: (?P<member>\S+) (?P<landing>[0-9a-f]{40}) (?P<member_base>[0-9a-f]{40})"
)


def _recover_unfinished_member_task(coordinator: Path, task_id: str, member: str) -> Dict[str, object]:
    """Unfinished member task: a pending journal retries landing; a retained sidecar resumes."""
    if os.path.lexists(_member_journal_path(coordinator, task_id)):
        return {"verdict": "resume", "landing_retry": True, "member": member, "worktree": None}
    try:
        checkout, project, _ = _member_context(coordinator, member)
    except IsolationError as error:
        return {"verdict": "block", "reason": str(error)}
    branch = member_task_branch_name(project, task_id)
    retained = run_git(checkout, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0
    if retained:
        return {"verdict": "resume", "member": member, "task_branch": None, "worktree": None,
                "member_task_branch": branch}
    return {"verdict": "none", "reason": "pending member task has no retained isolate"}


def deactivate_member_task(coordinator: Path, member: str, task_id: str) -> None:
    """Clear a member task's authorization so a failed attempt cannot land."""
    checkout, project, _ = _member_context(coordinator, member)
    deleted = run_git(checkout, "update-ref", "-d", member_task_authorization_ref(project, task_id))
    if deleted.returncode != 0:
        raise IsolationError((deleted.stderr or deleted.stdout).strip() or "could not clear member task authorization")


def member_log_delta(contract: str, copy: str) -> str:
    """The Log a coder appended to a member task's live copy since its contract."""
    expected, expected_error = task_frontmatter(contract)
    fields, error = task_frontmatter(copy)
    if expected_error or error or expected is None or fields is None:
        raise IsolationError(error or expected_error or "unreadable member task copy")
    if {key: value for key, value in fields.items() if key not in MEMBER_ACTIVATION_FIELDS} != {
            key: value for key, value in expected.items() if key not in MEMBER_ACTIVATION_FIELDS}:
        raise IsolationError("member task copy changes contract fields")
    base_body = _normalize_newlines(split_frontmatter(contract)[1])
    body = _normalize_newlines(split_frontmatter(copy)[1])
    if not body.startswith(base_body):
        raise IsolationError("member task copy Log is not append-only")
    return body[len(base_body):]


def _prove_member_task(
    coordinator: Path, task_file: str, fields: Dict[str, object], subject: str,
    history: Dict[str, list[tuple[str, str]]], project_root: Optional[Path] = None,
) -> Dict[str, object]:
    """A done member task: one coordinator record naming a proven member landing.

    After an owner-ruled member rebase, the receipt under `project_root` maps
    the recorded landing and member base to their replays on the bound branch.
    """
    if fields.get("status") != "done":
        return {"verdict": "block", "reason": "member task must have status: done"}
    member = str(fields.get("repo"))
    records = []
    for sha, body in history.get(subject, []):
        match = MEMBER_RECORD_RE.fullmatch(body.strip())
        if match and match["task"] == task_file and match["member"] == member:
            records.append((sha, match))
    if len(records) != 1:
        return {"verdict": "block", "reason": f"expected one coordinator record for {task_file}, found {len(records)}"}
    record, match = records[0]
    if git_output(coordinator, "diff-tree", "--no-commit-id", "--name-only", "-r", record).splitlines() != [task_file]:
        return {"verdict": "block", "reason": "the coordinator record touches more than the task file"}
    for field in ("base", "member_base"):
        if fields.get(field) != match[field]:
            return {"verdict": "block", "reason": f"task {field} does not match the coordinator record"}
    try:
        recorded = run_git(coordinator, "show", f"{record}:{task_file}")
        if recorded.returncode != 0:
            raise IsolationError(f"task is missing from coordinator record: {task_file}")
        recorded_fields, error = task_frontmatter(recorded.stdout)
        if error or recorded_fields is None:
            raise IsolationError(error or f"unreadable recorded task: {task_file}")
        if recorded_fields.get("status") != "done":
            raise IsolationError("recorded task status is not done")
        for field in ("base", "member_base"):
            if recorded_fields.get(field) != match[field]:
                raise IsolationError(f"recorded task {field} does not match the coordinator record")
        checkout, _, entry = _member_context(coordinator, member, lock_at=record)
        _, allowed = _member_contract(
            coordinator, match["base"], task_file, member, current_text=recorded.stdout
        )
        if any(fields.get(key) != recorded_fields.get(key) for key in MEMBER_IMMUTABLE_FIELDS):
            raise IsolationError(f"task artifact contract differs from {match['base']}: {task_file}")
    except IsolationError as error:
        return {"verdict": "block", "reason": str(error)}
    recorded_landing = landing = match["landing"]
    member_base = match["member_base"]
    if project_root is not None:
        try:
            landing = resolve_member_commit(coordinator, project_root, member, recorded_landing)
            member_base = resolve_member_commit(coordinator, project_root, member, member_base)
        except IsolationError as error:
            return {"verdict": "block", "reason": f"member rebase adoption receipt is invalid: {error}"}
    history_on_bound = git_output(checkout, "rev-list", "--first-parent", f"refs/heads/{entry['branch']}").split()
    if landing not in history_on_bound:
        return {"verdict": "block", "reason": f"landing {landing[:12]} is not on the member bound branch"}
    parent, error = _single_parent(checkout, landing)
    if error or parent is None or run_git(
            checkout, "merge-base", "--is-ancestor", member_base, parent).returncode != 0:
        return {"verdict": "block", "reason": error or "member landing does not descend from member_base"}
    paths = git_output(checkout, "diff-tree", "--no-commit-id", "--name-only", "-r", "--no-renames",
                       parent, landing).splitlines()
    # A replay keeps the original message, so the body names the recorded member base.
    body = member_commit_body(task_file, paths, match["member_base"], match["base"])
    error = _prove_member_commit(checkout, landing, parent, subject, body, allowed)
    if error:
        return {"verdict": "block", "reason": f"member landing proof failed: {error}"}
    result = {"verdict": "recovered", "commit": record, "base": match["base"],
              "landing": landing, "member": member}
    if landing != recorded_landing:
        result.update(recorded_landing=recorded_landing, member_base=member_base,
                      provenance=MEMBER_REBASE_PROVENANCE)
    return result


def _recover_task(
    primary: Path,
    path: Path,
    history: Dict[str, list[tuple[str, str]]],
    branches: Set[str],
    head: str,
    bound: str,
    canonical_task_file: Optional[str] = None,
    inspect_isolate: bool = True,
) -> Dict[str, object]:
    task_file = canonical_task_file or relative_posix(str(path.relative_to(primary)))
    report: Dict[str, object] = {"task": task_file}

    def result(verdict: str, **extra: object) -> Dict[str, object]:
        return {**report, "verdict": verdict, **extra}

    def leftover(commit: object, base: object) -> Dict[str, object]:
        # The landing is proven, so this block names only what is left to remove.
        return result("block", reason=f"task landed at {commit}; remove its leftover isolate: {sidecar}",
                      commit=commit, base=base, leftover=str(sidecar))

    try:
        task_text, _ = _read_task_text(path)
    except IsolationError as error:
        return result("block", reason=str(error))
    fields, error = task_frontmatter(task_text)
    if error or fields is None:
        return result("block", reason=error or "unreadable frontmatter")
    task_id, status, title = (str(fields.get(key, "")) for key in ("id", "status", "title"))
    report.update({"task_id": task_id, "status": status})
    try:
        validate_task_id(task_id)
        subject = task_commit_subject(task_id, title)
    except ValueError as error:
        return result("block", reason=str(error))
    except IsolationError as exc:
        return result("block", reason=str(exc))
    if status == "withdrawn":
        # A cited tombstone is inventory, not recoverable work: no isolate,
        # no landing, nothing to resume — coordinator or member alike (#483).
        # Without the owner citation the tombstone is an obligation someone
        # dropped: block it.
        if not withdrawn_citations(task_text):
            return result(
                "block",
                reason="withdrawn task lacks a `- Withdrawn — <YYYY-MM-DD>: "
                       "<owner ruling verbatim>` Log citation",
            )
        return result("none", reason="withdrawn task is a tombstone")
    if fields.get("repo"):
        # Only the landing record proves member task completion.
        if status in ("pending", "in-progress"):
            if any(MEMBER_RECORD_RE.fullmatch(body.strip()) and f"Task: {task_file}\n" in body
                   for _, body in history.get(subject, [])):
                return result("block", reason="member task has a landing record but is not done")
            return result(**_recover_unfinished_member_task(primary, task_id, str(fields["repo"])))
        # .project or .project/archive/<n>: the receipt archives with its tasks.
        return result(**_prove_member_task(primary, task_file, fields, subject, history, path.parent.parent))
    task_branch = task_branch_name(task_id)
    branch_exists = task_branch in branches
    sidecar = sidecar_root(primary, "task", task_id)
    worktree, worktree_error = (
        _worktree_report(primary, sidecar, task_branch) if inspect_isolate else (None, None)
    )
    report["worktree"] = worktree
    report["task_branch"] = task_branch if branch_exists else None
    report["rejected"] = []

    if worktree_error:
        landed = _recover_task(
            primary, path, history, branches, head, bound, canonical_task_file, False
        ) if status == "done" else {}
        if landed.get("verdict") == "recovered" and holds_only_landed_files(
            primary, sidecar, [str(landed["commit"]), *([task_branch] if branch_exists else [])]
        ):
            return leftover(landed["commit"], landed["base"])
        return result("block", reason=worktree_error)

    valid_statuses = {"pending", "in-progress", "done", "failed", "blocked", "withdrawn"}
    if status not in valid_statuses:
        return result("block", reason=f"unknown task status: {status!r}")

    retained = branch_exists or report["worktree"] is not None

    if status in {"pending", "in-progress"}:
        if status == "pending" and not retained:
            return result("none", reason="pending task has no retained isolate")
        if retained:
            if not branch_exists:
                return result("block", reason="sidecar worktree has no retained branch")
            try:
                base = git_output(primary, "merge-base", head, task_branch)
                branch_head = require_commit(primary, task_branch)
            except IsolationError as error:
                return result("block", reason=f"{status} task has invalid base: {error}")
            if worktree is None:
                if branch_head != base:
                    return result("block", reason="retained task branch advanced past its base")
                return result("resume", base=base)
            sidecar = Path(str(worktree["path"]))
            isolate_path = sidecar / task_file
            try:
                isolate_text, _ = _read_task_text(isolate_path)
            except IsolationError as error:
                return result("block", reason=str(error))
            isolate_fields, isolate_error = task_frontmatter(isolate_text)
            if isolate_error or isolate_fields is None:
                return result(
                    "block",
                    reason=isolate_error or "retained task frontmatter is unreadable",
                )
            if status == "pending" and branch_head == base and bool(worktree["clean"]):
                try:
                    base_oid = _regular_blob_oid(primary, base, task_file)
                    current_oid = _clean_blob_oid(
                        primary, task_file, task_text, write=False
                    )
                    isolate_oid = _clean_blob_oid(
                        sidecar, task_file, isolate_text, write=False
                    )
                except IsolationError as error:
                    return result("block", reason=str(error))
                if current_oid == base_oid and isolate_oid == base_oid:
                    return result(
                        "resume",
                        reason="task isolation was created; retry dispatch",
                        dispatch_retry=True,
                        base=base,
                    )
            if isolate_fields.get("status") == "done":
                contract_error = _retained_task_contract_error(
                    task_text, isolate_text
                )
                if contract_error:
                    return result("block", reason=contract_error)
                if branch_head == base:
                    retry_error = _landing_retry_error(
                        sidecar,
                        base,
                        task_file,
                        isolate_text,
                        subject,
                    )
                    source_commit = None
                else:
                    source_commit = branch_head
                    try:
                        parent, parent_error = _single_parent(primary, branch_head)
                        if parent_error or parent != base:
                            retry_error = parent_error or (
                                "retained task commit parent differs from its base"
                            )
                        elif not bool(worktree["clean"]):
                            retry_error = (
                                "retained task commit has uncommitted changes"
                            )
                        else:
                            body = git_output(
                                primary, "log", "-1", "--format=%b", branch_head
                            )
                            _, retry_error = _prove_task_commit(
                                primary,
                                branch_head,
                                body,
                                task_file,
                                base,
                                None,
                            )
                            if retry_error is None:
                                committed_oid = _regular_blob_oid(
                                    primary, branch_head, task_file
                                )
                                checkout_oid = _clean_blob_oid(
                                    sidecar,
                                    task_file,
                                    isolate_text,
                                    write=False,
                                )
                                if committed_oid != checkout_oid:
                                    retry_error = (
                                        "retained task differs from its commit"
                                    )
                    except IsolationError as error:
                        retry_error = str(error)
                if retry_error:
                    return result("block", reason=retry_error)
                return result(
                    "resume",
                    reason="landing was interrupted; retry land without redispatch",
                    landing_retry=True,
                    source_commit=source_commit,
                    base=base,
                )
            if branch_head != base:
                return result("block", reason="retained task branch advanced past its base")
            resume_error = _resume_task_error(
                task_text,
                isolate_text,
                task_id,
                title,
                base,
                str(sidecar),
                task_branch,
            )
        else:
            try:
                base = require_commit(
                    primary, require_full_sha(str(fields.get("base", "")))
                )
            except IsolationError as error:
                return result("block", reason=f"{status} task has invalid base: {error}")
            advance_error = _serial_bookkeeping_error(primary, base, head)
            if advance_error:
                return result(
                    "block",
                    reason=f"{status} serial task advanced past its base: {advance_error}",
                )
            primary_worktree, primary_error = _primary_worktree_report(primary, bound, head)
            if primary_error:
                return result("block", reason=primary_error)
            report["worktree"] = primary_worktree
            resume_error = _resume_task_error(
                task_text,
                task_text,
                task_id,
                title,
                base,
                str(primary),
                "null",
            )
            if head != base and resume_error is None:
                return result(
                    "reconcile",
                    base=base,
                    reason=(
                        "serial task advanced through .project bookkeeping; reconcile the "
                        "attempt and any retained Verify sidecar before resetting it to pending"
                    ),
                )
        if resume_error:
            return result("block", reason=resume_error)
        return result("resume", base=base)

    if status in {"failed", "blocked"}:
        recorded_worktree = str(fields.get("worktree", ""))
        serial_retained = not retained and recorded_worktree == str(primary)
        if not retained and not serial_retained:
            return result("none", reason=f"{status} task has no retained isolate")
        try:
            base = require_commit(
                primary, require_full_sha(str(fields.get("base", "")))
            )
        except IsolationError as error:
            return result("block", reason=f"{status} task has invalid base: {error}")
        if retained:
            expected_worktree = str(sidecar_root(primary, "task", task_id))
            if str(fields.get("worktree", "")) != expected_worktree:
                return result("block", reason=f"{status} task records another worktree")
            if str(fields.get("task_branch", "")) != task_branch:
                return result("block", reason=f"{status} task records another branch")
        if branch_exists and git_output(primary, "merge-base", head, task_branch) != base:
            return result(
                "block", reason=f"{status} task branch differs from its recorded base"
            )
        if serial_retained:
            if str(fields.get("task_branch", "")) != "null":
                return result("block", reason=f"{status} serial task records a task branch")
            advance_error = _serial_bookkeeping_error(primary, base, head)
            if advance_error:
                return result(
                    "block",
                    reason=f"{status} serial task advanced past its base: {advance_error}",
                )
            primary_worktree, primary_error = _primary_worktree_report(primary, bound, head)
            if primary_error:
                return result("block", reason=primary_error)
            report["worktree"] = primary_worktree
        return result(
            "reconcile", base=base,
            reason=f"{status} task needs recovery; run reconcile for its classification",
        )

    recorded_base = str(fields.get("base", ""))
    try:
        recorded_base = require_commit(primary, require_full_sha(recorded_base))
    except IsolationError as error:
        return result("block", reason=f"done task has invalid base: {error}")

    proven, rejected = [], []
    candidates = history.get(subject, [])
    for sha, body in candidates:
        base, why = _prove_task_commit(
            primary,
            sha,
            body,
            task_file,
            recorded_base,
            task_text,
            compare_head=canonical_task_file is None,
        )
        if why is None:
            proven.append((sha, base))
        else:
            rejected.append({"commit": sha, "reason": why})
    report["rejected"] = rejected
    if len(proven) > 1:
        return result("block", reason="multiple proven landing commits: " + ", ".join(sha for sha, _ in proven))
    attested = []
    for sha, body in history.get(attest_commit_subject(task_id, title), []):
        base, why = _prove_attest_commit(
            primary, sha, body, task_file, task_text, compare_head=canonical_task_file is None
        )
        if why is None:
            attested.append((sha, base))
        else:
            rejected.append({"commit": sha, "reason": why})
    if proven and attested:
        return result("block", reason="task has both a landing commit and an attestation")
    if len(attested) > 1:
        return result("block", reason="multiple attestations: " + ", ".join(sha for sha, _ in attested))
    if attested:
        commit, base = attested[0]
        if worktree is not None and not bool(worktree["clean"]):
            return result("block", reason="attested task retains a dirty worktree", commit=commit, base=base)
        return result("attested", commit=commit, base=base)
    if proven:
        commit, base = proven[0]
        if branch_exists:
            branch_error = _task_branch_proof_error(primary, task_branch, base, commit)
            if branch_error:
                return result("block", reason=branch_error)
        if worktree is not None and not bool(worktree["clean"]):
            if only_missing_files(sidecar):
                # Only landed files are missing: a removal stopped part way, and nothing unknown is there.
                return leftover(commit, base)
            return result(
                "block",
                reason="proven task retains a dirty worktree",
                commit=commit,
                base=base,
            )
        return result("recovered", commit=commit, base=base)
    if not retained and len(candidates) == 1:
        landing = candidates[0][0]
        project_root = path.parent.parent  # .project or .project/archive/<n>
        try:
            rebased_base = _prove_rebase_adoption(
                primary, project_root, task_file, head, landing, task_text
            )
        except IsolationError as error:
            return result("block", reason=f"rebase adoption receipt is invalid: {error}")
        if rebased_base is not None:
            return result(
                "attested",
                commit=landing,
                base=rebased_base,
                provenance="owner-authorized-rebase",
            )
    if not retained and head == recorded_base:
        retry_error = _landing_retry_error(
            primary, recorded_base, task_file, task_text, subject
        )
        if retry_error is None:
            primary_worktree, primary_error = _primary_worktree_report(primary, bound, head)
            if primary_error:
                return result("block", reason=primary_error)
            report["worktree"] = primary_worktree
            return result(
                "resume",
                reason="landing was interrupted; retry land without redispatch",
                landing_retry=True,
                source_commit=None,
                base=recorded_base,
            )
    return result("block", reason="done but no landing commit proves it")


def _recovery_task_inventory(
    primary: Path, tasks_dir: Path, head: str
) -> tuple[list[Path], Optional[str]]:
    requested = tasks_dir if tasks_dir.is_absolute() else primary / tasks_dir
    if os.path.lexists(requested) and not requested.is_dir():
        raise IsolationError(f"tasks directory is not a directory: {requested}")
    resolved = requested.resolve()
    if resolved != requested.absolute():
        raise IsolationError(f"tasks directory must not use symlinks: {requested}")
    try:
        relative_dir = resolved.relative_to(primary)
    except ValueError as error:
        raise IsolationError(
            f"tasks directory is outside the primary worktree: {resolved}"
        ) from error
    relative_posix_dir = PurePosixPath(relative_dir.as_posix())
    revisions = [head]
    parents = git_output(primary, "show", "-s", "--format=%P", head).split()
    # A recovery plan checkpoint owns replacement of unstarted task briefs.
    # Ordinary commits still require the parent inventory so a deletion cannot
    # silently hide a task from recovery.
    if __package__:
        from scripts import build_recovery
    else:
        import build_recovery
    replaced = build_recovery.inventory_checkpoint(primary, head)
    if parents and not replaced:
        revisions.append(parents[0])
    tracked = set()
    for revision in revisions:
        tracked.update(
            path
            for path in git_text(
                primary,
                "ls-tree",
                "-r",
                "--name-only",
                "-z",
                revision,
                "--",
                relative_posix_dir.as_posix(),
            ).split("\0")
            if path
            and PurePosixPath(path).parent == relative_posix_dir
            and PurePosixPath(path).suffix == ".md"
        )
    task_paths = sorted(resolved.glob("*.md")) if resolved.is_dir() else []
    live = {path.relative_to(primary).as_posix() for path in task_paths}
    details = []
    missing = sorted(tracked - live)
    unexpected = sorted(live - tracked)
    if missing:
        details.append("missing " + ", ".join(missing))
    if unexpected:
        details.append("unexpected " + ", ".join(unexpected))
    return task_paths, "; ".join(details) or None


def _first_parent_records(repo: Path, revision: str) -> list[tuple[str, str, str]]:
    """First-parent commits of `revision` as (sha, subject, stripped body) in log order."""
    log = git_output(repo, "log", "--first-parent", "--format=%x1e%H%x00%s%x00%b", revision)
    records = []
    for record in filter(None, log.split("\x1e")):
        sha, subject, body = record.split("\x00", 2)
        records.append((sha, subject, body.strip()))
    return records


def _first_parent_history(repo: Path, revision: str) -> Dict[str, list[tuple[str, str]]]:
    """Map each first-parent commit subject to its [(sha, body)] in log order."""
    history: Dict[str, list[tuple[str, str]]] = {}
    for sha, subject, body in _first_parent_records(repo, revision):
        history.setdefault(subject, []).append((sha, body))
    return history


def recover(primary: Path, tasks_dir: Path) -> Dict[str, object]:
    """Prove each task's landing state from git. Read-only.

    Verdicts: `recovered` (exactly one proven landing commit; `commit` and
    `base` returned), `resume` (pending, in progress, or an exact interrupted
    landing), `reconcile` (a failed or blocked task retains isolation), `block`
    (missing or conflicting proof), and `none` (nothing to recover). Retained
    `task_branch` and worktree state are returned. Verify is not rerun: a proven
    landing commit is its own evidence.
    """
    primary = require_directory(primary, "primary worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    bound = require_attached(primary)
    head = current_sha(primary)
    _RECOVERY_MEMO.clear()
    _RECOVERY_MEMO[("head-sha", str(primary))] = head
    try:
        with worktree_paths.readonly_placement_cache():
            return _recover_all(primary, tasks_dir, bound, head)
    finally:
        # HEAD resumes its moving-name meaning the moment the read-only run
        # ends: landing flows in the same process must never resolve it to a
        # stale recorded head.
        _RECOVERY_MEMO.pop(("head-sha", str(primary)), None)
        _RECOVERY_MEMO.pop(("head-tree", str(primary), head), None)


def _recover_all(primary: Path, tasks_dir: Path, bound: str, head: str) -> Dict[str, object]:
    task_paths, inventory_error = _recovery_task_inventory(primary, tasks_dir, head)
    if inventory_error:
        return {
            "bound_branch": bound,
            "tasks": [],
            "verdict": "block",
            "reason": "task inventory differs from trusted Git state: "
            + inventory_error,
        }
    history = _first_parent_history(primary, bound)
    branches = set(
        git_output(primary, "for-each-ref", "--format=%(refname:short)", f"refs/heads/{TASK_BRANCH_PREFIX}*").splitlines()
    )
    tasks = []
    for number, path in enumerate(task_paths, start=1):
        if number % 20 == 0:
            print(f"recover: {number}/{len(task_paths)} tasks", file=sys.stderr, flush=True)
        tasks.append(_recover_task(primary, path, history, branches, head, bound))
    try:
        _validate_task_member_receipts(primary, task_paths)
    except IsolationError as error:
        reason = f"member rebase adoption receipt is invalid: {error}"
        for task in tasks:
            task.update(verdict="block", reason=reason)
        return {"bound_branch": bound, "tasks": tasks, "verdict": "block", "reason": reason}
    return {
        "bound_branch": bound,
        "tasks": tasks,
        "verdict": "block" if any(t["verdict"] == "block" for t in tasks) else "ok",
    }


def _validate_task_member_receipts(primary: Path, paths: Sequence[Path]) -> None:
    # Legacy migrated tasks retain their original repo-less contracts. They
    # still owe the member receipt proof, even without a native Member record.
    for root in {path.parent.parent for path in paths}:
        relative = root.relative_to(primary).as_posix()
        if not (root / MEMBER_REBASE_RECEIPT).exists() and git_output(
                primary, "ls-tree", "HEAD", "--", f"{relative}/{MEMBER_REBASE_RECEIPT}"):
            raise IsolationError("the recorded member rebase adoption receipt is missing")
        validate_member_rebase(primary, relative)
        if not (root / MEMBER_PORT_RECEIPT).exists() and git_output(
                primary, "ls-tree", "HEAD", "--", f"{relative}/{MEMBER_PORT_RECEIPT}"):
            raise IsolationError("the recorded member port adoption receipt is missing")
        validate_member_port(primary, relative)


def verify_landed_task_files(
    primary: Path,
    task_paths: Sequence[Path],
    canonical_tasks_dir: str,
    head: str,
) -> Dict[str, object]:
    """Prove archived task files against their canonical landing commits."""

    primary = require_directory(primary, "primary worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    bound = require_attached(primary)
    resolved_head = require_commit(primary, require_full_sha(head))
    history = _first_parent_history(primary, resolved_head)
    branches = set(
        git_output(
            primary,
            "for-each-ref",
            "--format=%(refname:short)",
            f"refs/heads/{TASK_BRANCH_PREFIX}*",
        ).splitlines()
    )
    _RECOVERY_MEMO.clear()
    _RECOVERY_MEMO[("head-sha", str(primary))] = resolved_head
    try:
        with worktree_paths.readonly_placement_cache():
            return _verify_landed_all(
                primary, list(task_paths), relative_posix(canonical_tasks_dir),
                resolved_head, history, branches, bound,
            )
    finally:
        _RECOVERY_MEMO.pop(("head-sha", str(primary)), None)
        _RECOVERY_MEMO.pop(("head-tree", str(primary), resolved_head), None)


def _verify_landed_all(
    primary: Path,
    task_paths: Sequence[Path],
    canonical_dir: str,
    resolved_head: str,
    history: Dict[str, list[tuple[str, str]]],
    branches: Set[str],
    bound: str,
) -> Dict[str, object]:
    tasks = []
    for number, path in enumerate(task_paths, start=1):
        if number % 20 == 0:
            print(f"recover: {number}/{len(task_paths)} tasks", file=sys.stderr, flush=True)
        resolved = path.resolve()
        if path.is_symlink() or not path.is_file():
            raise IsolationError(f"task artifact is missing or unsafe: {path}")
        try:
            resolved.relative_to(primary)
        except ValueError as error:
            raise IsolationError(f"task artifact is outside the primary: {path}") from error
        canonical = relative_posix(f"{canonical_dir}/{path.name}")
        task_text, _ = _read_task_text(resolved)
        fields, error = task_frontmatter(task_text)
        if error or fields is None:
            raise IsolationError(error or f"unreadable task frontmatter: {path.name}")
        if fields.get("status") == "withdrawn":
            # A cited tombstone is shippable inventory with no landing to
            # prove; an uncited one is an obligation someone dropped (#483).
            if not withdrawn_citations(task_text):
                raise IsolationError(
                    f"{fields.get('id', path.name)}: withdrawn task needs a "
                    "`- Withdrawn — <YYYY-MM-DD>: <owner ruling verbatim>` Log citation"
                )
            tasks.append({
                "task": canonical,
                "task_id": str(fields.get("id", "")),
                "status": "withdrawn",
                "verdict": "withdrawn",
                "reason": "withdrawn task is a tombstone",
            })
            continue
        if fields.get("status") != "done":
            raise IsolationError(
                f"{fields.get('id', path.name)}: task must have status: done"
            )
        tasks.append(
            _recover_task(
                primary,
                resolved,
                history,
                branches,
                resolved_head,
                bound,
                canonical,
            )
        )
    blocked = [
        task for task in tasks
        if task["verdict"] not in LANDED_VERDICTS and task["verdict"] != "withdrawn"
    ]
    if blocked:
        def failure_reason(task: Dict[str, object]) -> str:
            rejected = task.get("rejected")
            if isinstance(rejected, list) and rejected:
                details = ", ".join(
                    str(item.get("reason", "rejected"))
                    for item in rejected
                    if isinstance(item, dict)
                )
                if details:
                    return details
            return str(task.get("reason", task["verdict"]))

        reasons = "; ".join(
            f"{task.get('task_id', task['task'])}: {failure_reason(task)}"
            for task in blocked
        )
        raise IsolationError(reasons)
    _validate_task_member_receipts(primary, task_paths)
    return {"bound_branch": bound, "head": resolved_head, "tasks": tasks}


def _sidecar_path_for_branch(primary: Path, branch: str) -> Path:
    if branch.startswith(TASK_BRANCH_PREFIX):
        task_id = branch.removeprefix(TASK_BRANCH_PREFIX)
        validate_task_id(task_id)
        return sidecar_root(primary, "task", task_id)
    if branch.startswith(VERIFY_BRANCH_PREFIX):
        name = branch.removeprefix(VERIFY_BRANCH_PREFIX)
        validate_name(name, "verify name")
        return sidecar_root(primary, "verify", name)
    raise IsolationError(f"refusing to retire unrecognized branch {branch}")


def _landing_base(repo: Path, commit: str) -> str:
    body = git_output(repo, "log", "-1", "--format=%b", commit)
    values = [
        line.removeprefix("Base: ").strip()
        for line in body.splitlines()
        if line.startswith("Base: ")
    ]
    if len(values) != 1:
        raise IsolationError("landing commit body must contain one Base: field")
    return require_commit(repo, require_full_sha(values[0]))


def _require_first_parent_commit(repo: Path, bound: str, commit: str) -> None:
    history = git_output(repo, "rev-list", "--first-parent", bound).splitlines()
    if commit not in history:
        raise IsolationError("landing commit is not on the bound first-parent history")


def _failed_task_branch_proof_error(
    repo: Path, branch: str, task_file: str
) -> Optional[str]:
    task_file = relative_posix(task_file)
    task_path = repo / task_file
    try:
        task_text, _ = _read_task_text(task_path)
    except IsolationError as error:
        return str(error)
    fields, fields_error = task_frontmatter(task_text)
    if fields_error or fields is None:
        return fields_error or "failed task frontmatter is unreadable"
    task_id = str(fields.get("id", ""))
    try:
        if task_branch_name(task_id) != branch:
            return "failed task id does not own the retained branch"
    except IsolationError as error:
        return str(error)
    if fields.get("status") not in {"failed", "blocked"}:
        return "forced rejected-branch retirement requires failed or blocked task state"
    if fields.get("task_branch") != branch:
        return "failed task does not record the retained branch"
    if fields.get("worktree") != str(sidecar_root(repo, "task", task_id)):
        return "failed task does not record the retained worktree"
    try:
        base = require_commit(repo, require_full_sha(str(fields.get("base", ""))))
        branch_commit = require_commit(repo, branch)
    except IsolationError as error:
        return str(error)
    parent, parent_error = _single_parent(repo, branch_commit)
    if parent_error or parent != base:
        return parent_error or "retained rejected branch parent differs from its recorded base"
    body = git_output(repo, "log", "-1", "--format=%b", branch_commit)
    _, proof_error = _prove_task_commit(
        repo, branch_commit, body, task_file, base, None
    )
    return proof_error


# Claude Code can end a child's turn through this tool instead of a final text message.
HANDBACK_TOOL = "SubagentHandback"


def _handback_reply(events: list, index: int) -> Optional[Tuple[int, str]]:
    """The delivery index and report of a hand-back that ends the child's turn at ``index``, or None.

    The hand-back call, with only a ``message``, must be the message's only block besides
    thinking, and its stop reason ``tool_use`` or not yet recorded; the next conversational
    event must be the host's successful delivery result for that call.
    """
    event = events[index]
    blocks = event["message"].get("content")
    # Claude Code may record the call before the stream's stop reason arrives, leaving it null.
    if (event["message"].get("stop_reason") not in {"tool_use", None}
            or not isinstance(blocks, list) or len(blocks) != 1):
        return None
    # Claude Code records each block of a message as its own event; other blocks of
    # this message may only be thinking, so a report never rides beside another call.
    identifier = event["message"].get("id")
    if identifier is not None and any(
        other is not event and other.get("type") == "assistant" and isinstance(other.get("message"), dict)
        and other["message"].get("id") == identifier
        and (not isinstance(other["message"].get("content"), list) or any(
            not isinstance(block, dict) or block.get("type") not in {"thinking", "redacted_thinking"}
            for block in other["message"]["content"]))
        for other in events
    ):
        return None
    call = blocks[0]
    if (not isinstance(call, dict) or call.get("type") != "tool_use" or call.get("name") != HANDBACK_TOOL
            or not isinstance(call.get("id"), str) or not call["id"]
            or not isinstance(call.get("input"), dict) or set(call["input"]) != {"message"}
            or not isinstance(call["input"]["message"], str)):
        return None
    following = [position for position in range(index + 1, len(events))
                 if events[position].get("type") in {"assistant", "user"}]
    if not following:
        return None
    result = events[following[0]]
    content = result.get("message", {}).get("content") if isinstance(result.get("message"), dict) else None
    if (result.get("type") != "user" or result.get("toolEndsTurn") is not True
            or not event.get("uuid") or result.get("parentUuid") != event["uuid"]
            or result.get("sourceToolAssistantUUID") != event["uuid"]
            or not isinstance(content, list) or len(content) != 1 or not isinstance(content[0], dict)):
        return None
    block = content[0]
    if block.get("type") != "tool_result" or block.get("tool_use_id") != call["id"] or block.get("is_error"):
        return None
    payload = block.get("content")
    if isinstance(payload, list) and all(isinstance(part, dict) and part.get("type") == "text"
                                         and isinstance(part.get("text"), str) for part in payload):
        payload = "".join(part["text"] for part in payload)
    try:
        delivered = json.loads(payload) if isinstance(payload, str) else None
    except ValueError:
        return None
    if not isinstance(delivered, dict) or delivered.get("success") is not True:
        return None
    return following[0], call["input"]["message"]


def _unstopped_reply(events: list, index: int, meta: dict) -> bool:
    """Whether the text-only event at ``index`` is a finished child's last reply recorded without a stop reason.

    Through a model proxy, Claude Code can record the final text block and never record the
    stream's stop reason. That is accepted only for the transcript's last conversational event
    of a child the host marks ``finished``, when every other event of the same API message is
    thinking and neither carries an API error marker.
    """
    event = events[index]
    message = event["message"]
    blocks = message.get("content")
    identifier = message.get("id")
    if (message.get("stop_reason") is not None or meta.get("finished") is not True
            or event.get("isApiErrorMessage")
            or not isinstance(identifier, str) or not identifier
            or not isinstance(blocks, list) or not blocks
            or any(not isinstance(block, dict) or block.get("type") != "text"
                   or not isinstance(block.get("text"), str) for block in blocks)):
        return False
    conversational = [position for position, other in enumerate(events)
                      if other.get("type") in {"assistant", "user"}]
    if conversational[-1] != index:
        return False
    for other in events:
        if (other is event or other.get("type") != "assistant" or not isinstance(other.get("message"), dict)
                or other["message"].get("id") != identifier):
            continue
        content = other["message"].get("content")
        if other.get("isApiErrorMessage") or not isinstance(content, list) or any(
                not isinstance(block, dict) or block.get("type") not in {"thinking", "redacted_thinking"}
                for block in content):
            return False
    return True


def stage_review(
    primary: Path, source: Path, base: str, branch: str, source_path: str,
    transcript: Path, assignment: str, agent_id: str, model: str,
    message_id: Optional[str] = None, expected_source: Optional[str] = None,
    *, publication_head: Optional[str] = None,
) -> Dict[str, object]:
    """Publish a completed native review message verbatim; validation still follows.

    The report is a final ``end_turn`` text message, a finished child's last text message that the
    host recorded without a stop reason, or the message of a delivered host hand-back.
    """
    primary = require_directory(primary, "primary worktree")
    source = require_directory(source, "source worktree")
    if (primary == source or worktree_root(primary) != primary
            or worktree_root(source) != source
            or common_git_dir(primary) != common_git_dir(source)):
        raise IsolationError("review staging requires a separate verify worktree of this repository")
    base = require_commit(primary, require_full_sha(base))
    if current_sha(primary) != (publication_head or base) or current_sha(source) != base:
        raise IsolationError("review staging HEAD differs from the recorded base or publication HEAD")
    if not branch.startswith(VERIFY_BRANCH_PREFIX) or require_attached(source) != branch:
        raise IsolationError("review staging requires the expected verify branch")
    relative = relative_posix(source_path)
    publication = {}
    if publication_head is not None:
        late = _late_wave_panel(primary, base, publication_head, branch)
        if relative != late["source"] or assignment != late["assignment"] or source != _sidecar_path_for_branch(primary, branch):
            raise IsolationError("late panel must stage only its exact native family report in its owned sidecar")
        if __package__:
            from . import review_panel
        else:
            import review_panel
        if review_panel.family_of_slug(model) != LATE_PANEL_BRANCH.fullmatch(branch).group(3):
            raise IsolationError("late panel model belongs to another family than its assignment")
        publication = {key: late[key] for key in ("publication_head", "review_sha256")}
    if not re.fullmatch(r"\.project/(?:next/)?review/[^/]+\.md", relative):
        raise IsolationError("review staging only permits assigned Markdown review artifacts")
    target = _safe_destination(source, relative)
    if uncommitted_paths(source) - {relative}:
        raise IsolationError("review staging found unexpected sidecar changes")
    if not re.fullmatch(r"review_[a-z0-9_]+", assignment):
        raise IsolationError("review staging requires a logical review assignment")
    if transcript.is_symlink() or not transcript.is_file():
        raise IsolationError("review transcript must be a real file")
    metadata = transcript.with_name(transcript.stem + ".meta.json")
    if metadata.is_symlink() or not metadata.is_file():
        raise IsolationError("review transcript has no assignment metadata")
    try:
        meta = json.loads(metadata.read_bytes())
        # Hosts write U+2028, U+2029 and U+0085 raw inside JSON strings; only LF ends a record.
        events = [json.loads(line) for line in transcript.read_bytes().decode("utf-8").split("\n") if line.strip()]
    except (ValueError, UnicodeError, OSError) as error:
        raise IsolationError("review transcript or metadata is incomplete or invalid") from error
    if not isinstance(meta, dict) or meta.get("description") != assignment:
        raise IsolationError("review transcript belongs to another assignment")
    if not events or any(
        not isinstance(event, dict)
        or (event.get("type") in {"assistant", "user"} and event.get("agentId") != agent_id)
        or ("agentId" in event and event["agentId"] != agent_id)
        for event in events
    ):
        raise IsolationError("review transcript belongs to another child")
    # Each reply: (assistant index, index that ends the turn, event, hand-back delivery or None).
    replies = []
    unstopped = set()
    for index, event in enumerate(events):
        if event.get("type") != "assistant" or not isinstance(event.get("message"), dict):
            continue
        if event["message"].get("stop_reason") == "end_turn":
            replies.append((index, index, event, None))
        elif (handback := _handback_reply(events, index)) is not None:
            replies.append((index, handback[0], event, handback))
        elif _unstopped_reply(events, index, meta):
            replies.append((index, index, event, None))
            unstopped.add(index)
    requests = [index for index, event in enumerate(events) if event.get("type") == "user"]
    assistants = [index for index, event in enumerate(events) if event.get("type") == "assistant"]
    if (not replies or assistants[-1] != replies[-1][0]
            or (requests and requests[-1] > replies[-1][1])):
        raise IsolationError("review child has no completed final response")
    selected_id = message_id or replies[-1][2].get("uuid")
    selected = [reply for reply in replies if reply[2].get("uuid") == selected_id]
    if len(selected) != 1:
        raise IsolationError("review message id is missing or ambiguous")
    selected_index, _, event, handback = selected[0]
    message = event["message"]
    if message.get("role") != "assistant" or message.get("model") != model or not model:
        raise IsolationError("review final response has a different model identity")
    if handback is None:
        blocks = message.get("content")
        if not isinstance(blocks, list) or any(
            not isinstance(block, dict) or block.get("type") not in {"text", "thinking", "redacted_thinking"}
            or (block.get("type") == "text" and not isinstance(block.get("text"), str))
            for block in blocks
        ):
            raise IsolationError("review final response is not report text")
        text = "".join(block["text"] for block in blocks if block.get("type") == "text")
    else:
        text = handback[1]
    if not text.startswith("# ") or "\x00" in text:
        raise IsolationError("review final response must be the complete raw Markdown report")
    try:
        data = text.encode("utf-8")
    except UnicodeError as error:
        raise IsolationError("review final response is not valid UTF-8 text") from error
    identity = {
        **publication,
        "schema": "gsd-path/staged-review/v1", "assignment": assignment,
        "agent_id": agent_id, "message_id": event.get("uuid"), "model": model,
        "base": base, "branch": branch, "source_worktree": str(source), "source": relative,
    }
    if not isinstance(identity["message_id"], str) or not identity["message_id"]:
        raise IsolationError("review final response has no stable message id")
    key = _sha256(json.dumps(identity, sort_keys=True).encode("utf-8"))
    receipt = common_git_dir(primary) / "gsd-path" / "staged-review" / f"{key}.json"
    payload = {**identity, "publisher": "parent",
               "transport": ("handback" if handback is not None
                             else "final-message-unstopped" if selected_index in unstopped
                             else "final-message"),
               "transcript": str(transcript.resolve()), "sha256": _sha256(data), "bytes": len(data)}
    if handback is not None:
        payload["handback_result_id"] = events[handback[0]].get("uuid")
    if receipt.is_symlink():
        raise IsolationError("review publication receipt is unsafe")
    if receipt.exists():
        previous = _read_collect_journal(receipt)
        if {k: previous.get(k) for k in payload} != payload:
            raise IsolationError("recorded review response changed after publication")
    if target.exists() and target.read_bytes() != data:
        expected = (_sha256(_git_file(source, base, relative)) if expected_source == "base"
                    else expected_source)
        if not expected or _sha256(target.read_bytes()) != expected:
            raise IsolationError("staged review differs without a proven expected version")
    _write_collect_journal(receipt, {**payload, "stage": "prepared"})
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or target.read_bytes() != data:
        _common.atomic_write(target, text)
    if target.read_bytes() != data:
        raise IsolationError("staged review differs from its final response")
    _write_collect_journal(receipt, {**payload, "stage": "staged"})
    return {**payload, "receipt": str(receipt), "status": "staged", "validated": False}


def _require_late_panel_receipt(
    primary: Path, source: Path, base: str, branch: str, head: str,
    source_path: str, destination_path: str, expected_source: Optional[str],
) -> None:
    """A late panel collects only its family report, exactly as the parent staged it."""
    late = _late_wave_panel(primary, base, head, branch)
    if (source_path != late["source"] or destination_path != late["source"]
            or source != _sidecar_path_for_branch(primary, branch) or expected_source is None):
        raise IsolationError(
            "late panel collects only its family report from its owned sidecar with --expected-source"
        )
    identity = {"schema": "gsd-path/staged-review/v1", "stage": "staged", "publisher": "parent",
                "base": base, "branch": branch, "source_worktree": str(source), "source": source_path,
                "assignment": late["assignment"], "publication_head": head,
                "review_sha256": late["review_sha256"], "sha256": expected_source}
    receipts = common_git_dir(primary) / "gsd-path" / "staged-review"
    if not any(all(receipt.get(k) == v for k, v in identity.items())
               for receipt in (_read_collect_journal(path) for path in sorted(receipts.glob("*.json")))):
        raise IsolationError("late panel requires its exact staged family report receipt")


def late_panel_collected(primary: Path, base: str, head: str, relative: str, sha256: str) -> bool:
    """Whether a complete late collection put exactly these bytes at this family path."""
    root = common_git_dir(primary) / "gsd-path" / "collect-artifact"
    if not root.is_dir() or root.is_symlink():
        return False
    for path in sorted(root.glob("*.json")):
        journal = _validated_collect_journal(primary, path, allow_complete_from_other_worktree=True)
        if (journal.get("stage") == "complete" and journal.get("primary_worktree") == str(primary)
                and journal.get("publication_head") == head
                and journal.get("base") == base and journal.get("source") == relative
                and journal.get("destination") == relative and journal.get("sha256") == sha256):
            return True
    return False


def collect_artifact(
    primary: Path,
    source: Path,
    base: str,
    branch: str,
    source_path: str,
    destination_path: str,
    expected_destination: Optional[str] = None,
    expected_source: Optional[str] = None,
    *,
    publication_head: Optional[str] = None,
) -> Dict[str, object]:
    """Atomically collect one artifact and retain an idempotent receipt.

    ``publication_head`` collects one late wave panel family report: its sidecar stays at the
    review base while the primary sits at the proven later bookkeeping HEAD."""

    if expected_source is not None and not re.fullmatch(r"[0-9a-f]{64}", expected_source):
        raise IsolationError("expected artifact source must be a SHA-256")
    if not _valid_expected_destination(expected_destination):
        raise IsolationError(
            "expected artifact destination must be the literal base or the SHA-256 "
            "of the existing destination file, not a commit"
        )

    primary = require_directory(primary, "primary worktree")
    source = require_directory(source, "source worktree")
    if worktree_root(primary) != primary or worktree_root(source) != source:
        raise IsolationError("primary and source must each be their Git root")
    if common_git_dir(primary) != common_git_dir(source):
        raise IsolationError("source worktree belongs to another repository")
    resolved_base = require_commit(primary, require_full_sha(base))
    if current_sha(primary) != (publication_head or resolved_base):
        raise IsolationError("primary worktree HEAD differs from the recorded base")
    if current_sha(source) != resolved_base:
        raise IsolationError("source worktree HEAD differs from the recorded base")
    if not branch.startswith(VERIFY_BRANCH_PREFIX) or require_attached(source) != branch:
        raise IsolationError("source worktree is not on the expected verify branch")
    normalized_source = relative_posix(source_path)
    normalized_destination = relative_posix(destination_path)
    destination = _safe_destination(primary, normalized_destination)
    late: Dict[str, object] = {}
    if publication_head is not None:
        _require_late_panel_receipt(primary, source, resolved_base, branch, publication_head,
                                    normalized_source, normalized_destination, expected_source)
        late = {"publication_head": publication_head}
    request: Dict[str, object] = {
        **late,
        "schema": COLLECT_JOURNAL_SCHEMA,
        "primary_worktree": str(primary),
        "source_worktree": str(source),
        "base": resolved_base,
        "branch": branch,
        "source": normalized_source,
        "destination": normalized_destination,
        "expected_destination": expected_destination,
    }
    journal_path = _collect_journal_path(primary, request)
    changed = uncommitted_paths(source)
    journal: Optional[Dict[str, object]] = None
    if journal_path.exists() or journal_path.is_symlink():
        journal = _validated_collect_journal(primary, journal_path)
        if any(
            journal.get(key) != value for key, value in request.items()
        ):
            raise IsolationError("artifact collection journal does not match request")
        if journal["stage"] == "complete" and changed == {normalized_source}:
            journal = None  # a later sidecar run reuses the same branch and paths

    if journal is None:
        if changed != {normalized_source}:
            unexpected = sorted(changed - {normalized_source})
            detail = ", ".join(unexpected) if unexpected else "expected artifact is unchanged"
            raise IsolationError(f"unexpected sidecar paths: {detail}")
        source_file = _real_file(source, normalized_source, "artifact source")
        data = source_file.read_bytes()
        if expected_source is not None and _sha256(data) != expected_source:
            raise IsolationError("artifact source differs from its publication receipt")
        previous_data = destination.read_bytes() if destination.exists() else None
        if previous_data is not None and previous_data != data:
            actual_hash = _sha256(previous_data)
            if expected_destination == "base":
                expected_hash = _sha256(
                    _git_file(primary, resolved_base, normalized_destination)
                )
            elif expected_destination and re.fullmatch(
                r"[0-9a-f]{64}", expected_destination
            ):
                expected_hash = expected_destination
            else:
                raise IsolationError(
                    "artifact destination has different content without a proven expected version"
                )
            if actual_hash != expected_hash:
                raise IsolationError(
                    "artifact destination changed after its expected version was recorded"
                )
        journal = {
            **request,
            "bytes": len(data),
            "previous_sha256": _sha256(previous_data) if previous_data is not None else None,
            "replaced": previous_data is not None and previous_data != data,
            "sha256": _sha256(data),
            "stage": "prepared",
        }
        _write_collect_journal(journal_path, journal)
    else:
        if expected_source is not None and journal["sha256"] != expected_source:
            raise IsolationError("artifact source receipt differs from its publication receipt")
        current_hash = _sha256(destination.read_bytes()) if destination.exists() else None
        if not changed:
            if current_hash != journal["sha256"]:
                raise IsolationError(
                    "artifact receipt exists but the collected destination changed"
                )
            journal["stage"] = "complete"
            _write_collect_journal(journal_path, journal)
            return {
                key: journal[key]
                for key in (
                    "base",
                    "branch",
                    "bytes",
                    "destination",
                    "previous_sha256",
                    "replaced",
                    "sha256",
                    "source",
                )
            }
        if changed != {normalized_source}:
            unexpected = sorted(changed - {normalized_source})
            raise IsolationError(
                "unexpected sidecar paths: " + ", ".join(unexpected)
            )
        source_file = _real_file(source, normalized_source, "artifact source")
        data = source_file.read_bytes()
        if _sha256(data) != journal["sha256"]:
            raise IsolationError("artifact source changed after collection was prepared")
        if current_hash not in {journal["previous_sha256"], journal["sha256"]}:
            raise IsolationError(
                "artifact destination changed after collection was prepared"
            )

    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists() or _sha256(destination.read_bytes()) != journal["sha256"]:
        temporary_name: Optional[str] = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=destination.parent,
                prefix=".gsd-path-artifact-",
                delete=False,
            ) as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
                temporary_name = handle.name
            os.replace(temporary_name, destination)
            temporary_name = None
        finally:
            if temporary_name:
                Path(temporary_name).unlink(missing_ok=True)
    if _sha256(destination.read_bytes()) != journal["sha256"]:
        raise IsolationError("artifact destination does not match the prepared receipt")
    journal["stage"] = "collected"
    _write_collect_journal(journal_path, journal)

    reset = run_git(source, "reset", "-q", "HEAD", "--", normalized_source)
    if reset.returncode != 0:
        raise IsolationError("artifact was collected but its staged state could not be cleared")
    tracked = run_git(source, "ls-files", "--error-unmatch", "--", normalized_source)
    if tracked.returncode == 0:
        restored = run_git(source, "restore", "--worktree", "--", normalized_source)
        if restored.returncode != 0:
            raise IsolationError("artifact was collected but the source could not be restored")
    else:
        source_file.unlink()
    if uncommitted_paths(source):
        raise IsolationError("artifact was collected but the source worktree is still dirty")
    journal["stage"] = "complete"
    _write_collect_journal(journal_path, journal)
    return {
        key: journal[key]
        for key in (
            "base",
            "branch",
            "bytes",
            "destination",
            "previous_sha256",
            "replaced",
            "sha256",
            "source",
        )
    }


def _validate_checkpoint_message(subject: str, body: str) -> None:
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    if subject == "roadmap: program roadmap approved":
        if lines != ["Why: approved roadmap checkpoint"]:
            raise IsolationError("roadmap checkpoint body is not canonical")
        return
    if subject == "plan: build plan approved":
        if (
            len(lines) != 2
            or lines[0] != "Why: approved plan checkpoint"
            or not re.fullmatch(r"Milestone: \S+", lines[1])
        ):
            raise IsolationError("plan checkpoint body is not canonical")
        return
    if re.fullmatch(r"build: abandon milestone [a-z0-9][a-z0-9-]*", subject):
        if len(lines) != 1 or not lines[0].startswith("Why: "):
            raise IsolationError("abandon checkpoint body must contain one Why line")
        reason = lines[0][len("Why: ") :]
        if not reason or reason != " ".join(reason.split()):
            raise IsolationError("abandon checkpoint reason must be normalized")
        return
    if re.fullmatch(r"build: \S.*", subject):
        if not lines or not re.fullmatch(r"Why: \S.*", lines[0]):
            raise IsolationError("build checkpoint body must start with Why")
        seen = set()
        for line in lines[1:]:
            match = re.fullmatch(r"(Wave|Tasks|Base): \S.*", line)
            if not match or match.group(1) in seen:
                raise IsolationError("build checkpoint body has an invalid field")
            seen.add(match.group(1))
        return
    raise IsolationError("unsupported pipeline checkpoint subject")


task_verify_command = _common.task_verify_command


def _ledger_pass(entries: Sequence[Dict[str, object]], command: str, commit: str) -> bool:
    entry = _common.latest_verify_entry(entries, command, commit)
    return entry is not None and entry["result"] == "pass"


def _verify_ledger_pass(repo: Path, command: str, commit: str) -> bool:
    """True when the worktree verify ledger's latest run of command at commit passed."""
    path = repo.joinpath(*PurePosixPath(VERIFY_LEDGER_PATH).parts)
    if path.is_symlink():
        raise IsolationError(f"{VERIFY_LEDGER_PATH} must be a regular file")
    try:
        return _ledger_pass(_common.verify_ledger_entries(path), command, commit)
    except ValueError as error:
        raise IsolationError(str(error)) from error


def _task_contract_error(base_text: str, text: str, label: str) -> Optional[str]:
    """Only landing metadata and an appended log may differ from the base task."""
    try:
        base_head, base_body = split_frontmatter(base_text)
        head, body = split_frontmatter(text)
    except IsolationError as error:
        return str(error)
    base_fields, _ = task_frontmatter(base_text)
    if base_fields is not None and base_fields.get("status") == "done":
        return "base task is already done"
    if _immutable_frontmatter(base_head) != _immutable_frontmatter(head) or not (
        _normalize_newlines(body).startswith(_normalize_newlines(base_body))
    ):
        return f"{label} changes the task contract recorded at its base"
    return None


def task_log_delta(base_text: str, text: str) -> str:
    """The task body appended since its base; raises unless the task is an append-only extension."""
    error = _task_contract_error(base_text, text, "task")
    if error:
        raise IsolationError(error)
    base_body = _normalize_newlines(split_frontmatter(base_text)[1])
    return _normalize_newlines(split_frontmatter(text)[1])[len(base_body):]


def _attest_body_fields(body: str) -> tuple[Dict[str, str], list[str]]:
    fields: Dict[str, str] = {}
    files: list[str] = []
    for line in body.splitlines():
        if line.startswith("- "):
            files.append(line[2:].strip())
        else:
            key, separator, value = line.partition(":")
            if separator and key in {"Task", "Base", "Head", "Verify", "Ruling", "Attestation", "Verify-JSON"}:
                fields[key] = value.strip()
    return fields, files


def _attested_changes(repo: Path, base: str, head: str, declared: Set[str]) -> list[str]:
    """Declared paths that changed between base and head, matched literally.

    Land also accepts files below a declared directory. Attestation does not:
    a recorded attestation body must stay provable.
    """
    changed = set(git_output(repo, "diff", "--name-only", base, head).splitlines())
    return sorted(changed & declared)


def _prove_attest_commit(
    repo: Path,
    sha: str,
    body: str,
    task_file: str,
    task_text: str,
    compare_head: bool = True,
) -> tuple[Optional[str], Optional[str]]:
    """Return (base, None) when `sha` attests this task, else (None, reason)."""
    fields, files = _attest_body_fields(body)
    base, head = fields.get("Base", ""), fields.get("Head", "")
    if fields.get("Task") != task_file:
        return None, "body Task: differs from the task file"
    if not fields.get("Ruling"):
        return None, "attestation has no Ruling:"
    try:
        base = require_commit(repo, require_full_sha(base))
        head = require_commit(repo, require_full_sha(head))
    except IsolationError as error:
        return None, f"attestation Base:/Head: are invalid: {error}"
    parent, parent_error = _single_parent(repo, sha)
    if parent_error or parent != head:
        return None, parent_error or "attestation parent differs from its Head:"
    if run_git(repo, "merge-base", "--is-ancestor", base, head).returncode != 0:
        return None, "attestation Head: does not descend from its Base:"
    changed = set(git_output(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", sha).splitlines())
    if task_file not in changed or not changed <= {task_file, VERIFY_LEDGER_PATH}:
        return None, "attestation commit must change only the task file and the verify ledger"
    try:
        before_text = git_text(repo, "show", f"{head}:{task_file}")
        after_text = git_text(repo, "show", f"{sha}:{task_file}")
        before_head, before_body = split_frontmatter(before_text)
        after_head, after_body = split_frontmatter(after_text)
    except IsolationError as error:
        return None, str(error)
    after_fields, after_error = task_frontmatter(after_text)
    if after_error or after_fields is None:
        return None, after_error or "attested task frontmatter is unreadable"
    if _immutable_frontmatter(before_head) != _immutable_frontmatter(after_head) or not after_body.startswith(before_body):
        return None, "attestation changes the task outside landing metadata and an appended log"
    for key, value in {**LANDED_FIELDS, "base": base}.items():
        if after_fields.get(key) != value:
            return None, f"attested task frontmatter has invalid {key}"
    agent = after_fields.get("agent")
    if not isinstance(agent, str) or agent in {"", "null"}:
        return None, "attested task frontmatter has no assigned agent"
    try:
        contract_error = _task_contract_error(
            git_text(repo, "show", f"{base}:{task_file}"), after_text, "attestation"
        )
    except IsolationError as error:
        return None, str(error)
    if contract_error:
        return None, contract_error
    verify = task_verify_command(after_text)
    legacy = "Attestation" not in fields
    if legacy:
        verify = " ".join(verify.split())
        recorded_verify = fields.get("Verify")
    else:
        if fields["Attestation"] != "gsd-path/attestation/v2":
            return None, "unknown attestation version"
        try:
            recorded_verify = json.loads(fields.get("Verify-JSON", ""))
        except json.JSONDecodeError:
            return None, "attestation Verify-JSON is invalid"
    if not verify.strip() or recorded_verify != verify:
        return None, "body Verify: differs from the task's ## Verify command"
    ledger = run_git(repo, "show", f"{sha}:{VERIFY_LEDGER_PATH}")
    if ledger.returncode != 0:
        return None, "attestation commit carries no verify ledger"
    try:
        entries = _common.parse_verify_ledger(ledger.stdout)
        if legacy:
            matches = [e for e in entries if e.get("schema") is None and e["command"] == verify and e["commit"] == head]
            passed = bool(matches) and matches[-1]["result"] == "pass"
        else:
            passed = _ledger_pass(entries, verify, head)
        if not passed:
            return None, "verify ledger in the attestation has no passing run at Head:"
    except ValueError as error:
        return None, str(error)
    declared, declared_error = _declared_task_paths(after_fields)
    if declared_error or declared is None:
        return None, declared_error or "attested task files are unreadable"
    expected_files = _attested_changes(repo, base, head, declared)
    if not expected_files:
        return None, "no declared file changed between Base: and Head:"
    if files != expected_files:
        return None, "body Files: does not match the declared changes between Base: and Head:"
    expected_body = attest_commit_body(
        task_file, base, head, expected_files, verify, fields["Ruling"], legacy=legacy
    )
    if body.strip() != expected_body.strip():
        return None, "attestation body is not canonical"
    try:
        current_oid = _clean_blob_oid(repo, task_file, task_text, write=False)
        after_oid = _regular_blob_oid(repo, sha, task_file)
        head_oid = _regular_blob_oid(repo, "HEAD", task_file) if compare_head else after_oid
    except IsolationError as error:
        return None, str(error)
    if current_oid != after_oid or head_oid != after_oid:
        return None, "current done task differs from its attestation"
    return base, None


REBASE_ADOPTION_SCHEMA = "gsd-path/rebase-adoption/v1"
REBASE_ADOPTION_RECEIPT = "build/rebase-adoption.json"
REBASE_ADOPTION_PATH = ".project/" + REBASE_ADOPTION_RECEIPT


def _one_landing(history: Dict[str, list[tuple[str, str]]], subject: str) -> tuple[str, str]:
    """The single (sha, body) landing for `subject`; adoption needs exactly one."""
    candidates = history.get(subject, [])
    if len(candidates) != 1:
        raise IsolationError("rebase adoption requires one landing: " + subject)
    return candidates[0]


def _committed_task_paths(repo: Path, revision: str) -> list[str]:
    return git_text(repo, "ls-tree", "-r", "--name-only", revision, "--", ".project/tasks").splitlines()


def _ordered_edits(repo: Path, sha: str) -> list[bytes]:
    """Every changed byte, path, mode and binary payload of `sha`; hunk
    coordinates and content-addressed index headers excluded."""
    return _ordered_edits_between(repo, sha + "^", sha)


def _ordered_edits_between(
    repo: Path, old: str, new: str, env: Optional[Dict[str, str]] = None
) -> list[bytes]:
    """`_ordered_edits` of the change from `old` to `new`, optionally in another object store."""
    result = subprocess.run(
        ("git", "-C", str(repo), "diff", "--binary", "--full-index", "--no-renames",
         "--unified=0", old, new),
        capture_output=True,
        check=False,
        env=env,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).decode("utf-8", errors="replace").strip()
        raise IsolationError(detail or "git command failed")
    return [line for line in io.BytesIO(result.stdout)
            if not line.startswith((b"index ", b"@@ "))]


def _task_contract_section(text: str) -> str:
    """Everything before the task's `## Log`: the part adoption keeps immutable."""
    before, separator, _ = text.partition("\n## Log\n")
    if not separator:
        raise IsolationError("task is missing its Log boundary")
    return before


def _task_proof(
    repo: Path,
    path: str,
    original: tuple[str, str],
    rebased: tuple[str, str],
    adopted: str,
    current_text: str,
) -> Dict[str, object]:
    """One receipt row: `rebased` replays the strictly proven `original` landing."""
    (original_sha, original_body), (rebased_sha, rebased_body) = original, rebased
    original_text = git_text(repo, "show", f"{original_sha}:{path}")
    fields, error = task_frontmatter(original_text)
    if error or fields is None:
        raise IsolationError(error or "invalid original task")
    base = str(fields.get("base", ""))
    _, error = _prove_task_commit(repo, original_sha, original_body, path, base, None)
    if error:
        raise IsolationError("original landing is invalid: " + error)
    parent, error = _single_parent(repo, rebased_sha)
    if error or parent is None:
        raise IsolationError(error or "invalid rebased parent")
    # Subjects already match: both landings were looked up under the same subject.
    if original_body != rebased_body:
        raise IsolationError("rebased landing message differs")
    if _ordered_edits(repo, original_sha) != _ordered_edits(repo, rebased_sha):
        raise IsolationError("rebased landing changes different bytes, paths or modes")
    if _regular_blob_oid(repo, original_sha, path) != _regular_blob_oid(repo, rebased_sha, path):
        raise IsolationError("rebased task differs from original landing")
    _regular_blob_oid(repo, adopted, path)  # rejects a symlinked task at the adopted head
    if _task_contract_section(current_text) != _task_contract_section(original_text):
        raise IsolationError("adopted task contract differs from original landing")
    return {"path": path, "original_landing": original_sha, "rebased_landing": rebased_sha,
            "original_base": base, "original_task": original_text,
            "adopted_task": current_text,
            "context_changed": git_text(repo, "diff", "--binary", original_sha + "^", original_sha)
                               != git_text(repo, "diff", "--binary", rebased_sha + "^", rebased_sha)}


def adopt_rebase(primary: Path, original_head: str, head: str, ruling: str) -> Dict[str, object]:
    """Compute the owner-ruled receipt adopting every done task's rebased landing.

    Adoption attests a pinned rebased revision, not behavioral equivalence or
    final acceptance: each done task needs its original canonical landing on
    `original_head`, one landing with identical message and ordered edits on
    `head`, and an unchanged task contract. Pending tasks are skipped; tasks in
    flight cannot be adopted.
    """
    if not ruling.strip():
        raise IsolationError("an explicit owner ruling is required")
    for sha in (original_head, head):
        require_commit(primary, require_full_sha(sha))
    if original_head == head:
        raise IsolationError("original and adopted heads must differ")
    old, new = _first_parent_history(primary, original_head), _first_parent_history(primary, head)
    paths = _committed_task_paths(primary, head)
    if not paths:
        raise IsolationError("no committed task inventory")
    tasks = []
    for path in paths:
        text = git_text(primary, "show", f"{head}:{path}")
        fields, error = task_frontmatter(text)
        if error or fields is None:
            raise IsolationError(f"{path}: {error or 'unreadable task frontmatter'}")
        status = str(fields.get("status", ""))
        if status == "pending":
            continue
        if status != "done":
            raise IsolationError(f"rebasing a {status} task is unsupported: {path}")
        subject = task_commit_subject(str(fields.get("id", "")), str(fields.get("title", "")))
        tasks.append(_task_proof(primary, path, _one_landing(old, subject), _one_landing(new, subject), head, text))
    return {"schema": REBASE_ADOPTION_SCHEMA, "original_head": original_head, "head": head,
            "ruling": ruling.strip(), "tasks": tasks}


# Proof outcomes per process, including failures: git objects are immutable, so
# a receipt or range that failed once fails for every task that asks again.
_ADOPTION_MEMO: Dict[tuple, tuple[bool, object]] = {}


def _memoized(key: tuple, compute):
    if key not in _ADOPTION_MEMO:
        try:
            _ADOPTION_MEMO[key] = (True, compute())
        except IsolationError as error:
            _ADOPTION_MEMO[key] = (False, error)
    ok, value = _ADOPTION_MEMO[key]
    if not ok:
        raise value
    return value


def _require_landings_after(repo: Path, adopted: str, head: str) -> None:
    """After adoption every product change must be a strictly proven landing."""
    _memoized(("landings", str(repo), adopted, head), lambda: _check_landings_after(repo, adopted, head))


def _check_landings_after(repo: Path, adopted: str, head: str) -> None:
    if run_git(repo, "merge-base", "--is-ancestor", adopted, head).returncode:
        raise IsolationError("adopted revision is not an ancestor")
    inventory = set(_committed_task_paths(repo, head))
    archived_paths = git_text(
        repo, "ls-tree", "-r", "--name-only", head, "--", ".project/archive"
    ).splitlines()
    for path in archived_paths:
        match = re.fullmatch(r"\.project/archive/[^/]+/tasks/([^/]+\.md)", path)
        if match:
            inventory.add(".project/tasks/" + match.group(1))
    for sha, _, body in _first_parent_records(repo, f"{adopted}..{head}"):
        changed = git_output(repo, "diff", "--name-only", sha + "^", sha).splitlines()
        # Bookkeeping, including real attestations, cannot change product paths.
        if all(path.startswith(BOOKKEEPING_PREFIXES) for path in changed):
            continue
        fields, _ = _attest_body_fields(body)
        task_file, base = fields.get("Task", ""), fields.get("Base", "")
        if task_file in inventory and re.fullmatch(r"[0-9a-f]{40}", base):
            _, error = _prove_task_commit(repo, sha, body, task_file, base, None)
            if error is None:
                continue
        raise IsolationError("product changed outside a proven landing after the adopted revision")


def _receipt_path(project_root: Path) -> Path:
    """The adoption receipt beside a live (.project/) or archived project root."""
    path = project_root / REBASE_ADOPTION_RECEIPT
    try:
        resolved = path.resolve()
    except (RuntimeError, OSError) as error:
        raise IsolationError(f"unsafe rebase adoption receipt path: {error}") from error
    if resolved != path.absolute():
        raise IsolationError("unsafe rebase adoption receipt path")
    return path


def _receipt_bytes(project_root: Path) -> Optional[bytes]:
    """The receipt's bytes, or None when the project root has no receipt."""
    path = _receipt_path(project_root)
    if not os.path.lexists(path):
        return None
    if not path.is_file():
        raise IsolationError("rebase adoption receipt is not a regular file")
    try:
        return path.read_bytes()
    except OSError as error:
        raise IsolationError(str(error)) from error


def _validated_receipt(repo: Path, raw: bytes) -> Dict[str, object]:
    """Parse and recompute a receipt once per process; git objects are immutable."""
    key = ("receipt", str(repo), hashlib.sha256(raw).hexdigest())
    return _memoized(key, lambda: _validate_receipt(repo, raw))


def _validate_receipt(repo: Path, raw: bytes) -> Dict[str, object]:
    try:
        receipt = json.loads(raw)
        if not isinstance(receipt, dict) or receipt.get("schema") != REBASE_ADOPTION_SCHEMA:
            raise IsolationError("unknown schema")
        for field in ("original_head", "head"):
            if not isinstance(receipt.get(field), str):
                raise IsolationError(f"{field} must be a full lowercase SHA")
            require_full_sha(receipt[field])
        if not isinstance(receipt.get("ruling"), str) or not receipt["ruling"].strip():
            raise IsolationError("ruling must be a non-empty string")
        if not isinstance(receipt.get("tasks"), list) or any(
            not isinstance(row, dict) for row in receipt["tasks"]
        ):
            raise IsolationError("tasks must be a list of objects")
        expected = adopt_rebase(repo, receipt["original_head"], receipt["head"], receipt["ruling"])
    except (KeyError, TypeError, ValueError) as error:
        raise IsolationError(str(error)) from error
    if receipt != expected:
        raise IsolationError("receipt does not match recomputed Git evidence")
    return receipt


def _prove_rebase_adoption(
    repo: Path, project_root: Path, task_file: str, head: str, landing: str, current_text: str
) -> Optional[str]:
    """Return the original base the receipt binds to `landing`; None without a receipt.

    `project_root` is the task artifact's own root: `.project` for live tasks,
    `.project/archive/<n>` for archived ones.
    """
    raw = _receipt_bytes(project_root)
    if raw is None:
        return None
    receipt = _validated_receipt(repo, raw)
    if receipt["head"] != head:
        _require_landings_after(repo, receipt["head"], head)
    rows = [row for row in receipt["tasks"] if row["path"] == task_file]
    if len(rows) != 1 or rows[0]["rebased_landing"] != landing:
        raise IsolationError("receipt does not bind this landing")
    if rows[0]["adopted_task"] != current_text:
        raise IsolationError("current task differs from adopted task")
    return str(rows[0]["original_base"])


def record_rebase_adoption(
    primary: Path, original_head: str, head: str, ruling: str
) -> Dict[str, object]:
    """Write the adoption receipt for the bound milestone worktree at `head`."""
    primary = require_directory(primary, "primary worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    bound = require_bound(primary)
    if current_sha(primary) != head:
        raise IsolationError("HEAD differs from approved adopted revision")
    receipt = adopt_rebase(primary, original_head, head, ruling)
    existing = _receipt_bytes(primary / ".project")
    try:
        if existing is not None and json.loads(existing) != receipt:
            raise IsolationError("another adoption receipt already exists")
    except ValueError as error:
        raise IsolationError(f"unreadable existing receipt: {error}") from error
    target = _receipt_path(primary / ".project")
    _common.atomic_write(target, json.dumps(receipt, indent=2) + "\n")
    return {"bound_branch": bound, "head": head, "path": str(target),
            "tasks": len(receipt["tasks"]), "verdict": "adopted"}


def publication_base(repo: Path, branch: str, ship_commit: str) -> Optional[str]:
    """The adopted head a shipped, owner-adopted milestone may advance from.

    Returns None when the milestone is not an adopted one; raises when the
    archived receipt, ship commit, or archived tasks fail proof.
    """
    if __package__:
        from .pipeline_state import load_state
    else:
        try:
            from pipeline_state import load_state
        except ImportError:  # pragma: no cover - package import used by tests
            from scripts.pipeline_state import load_state
    repo = require_directory(repo, "repository")
    state, state_text, _ = load_state(repo)
    if (state.phase, state.status, state.integration, state.branch) != (
        "shipped", "done", "direct", branch
    ) or state.archive is None:
        return None
    raw = _receipt_bytes(repo / state.archive)
    if raw is None:
        return None
    if current_sha(repo) != ship_commit or uncommitted_paths(repo):
        raise IsolationError("publication requires the clean ship commit")
    if git_text(repo, "show", f"{ship_commit}:.project/STATE.md") != state_text:
        raise IsolationError("ship state differs from committed state")
    receipt = _validated_receipt(repo, raw)
    parent, error = _single_parent(repo, ship_commit)
    if error or parent != receipt["head"]:
        raise IsolationError("ship parent is not the adopted revision")
    changed = git_output(repo, "diff", "--name-only", parent, ship_commit).splitlines()
    if any(not name.startswith(".project/") for name in changed):
        raise IsolationError("ship commit changes product files")
    expected = (ship_subject(Path(state.archive).name) + "\n\n"
                + ship_commit_body(state.archive, parent)).strip()
    if git_text(repo, "show", "-s", "--format=%B", ship_commit).strip() != expected:
        raise IsolationError("ship commit message is not canonical")
    for row in receipt["tasks"]:
        name = Path(str(row["path"])).name
        task = _real_file(repo, f"{state.archive}/tasks/{name}", "archived task")
        if _read_task_text(task)[0] != row["adopted_task"]:
            raise IsolationError("archived task differs from adopted record")
    return parent


# Owner-ruled member rebase adoption. While a coordinator milestone is quiet
# (no task in flight), the owner may move a locked member's bound branch onto
# the member's freshly fetched default branch. The helper replays the locked
# range itself, proves every replayed commit, publishes with a lease, then
# records the new lock base and a receipt that maps each original commit to
# its replay. Proofs of member history read that receipt chain.
MEMBER_REBASE_SCHEMA = "gsd-path/member-rebase-adoption/v1"
MEMBER_REBASE_JOURNAL_SCHEMA = "gsd-path/member-rebase-journal/v1"
MEMBER_REBASE_RECEIPT = "build/member-rebase-adoption.json"
MEMBER_REBASE_PATH = ".project/" + MEMBER_REBASE_RECEIPT
MEMBER_REBASE_DIR = ("gsd-path", "member-rebase")
MEMBER_REBASE_RETENTION_PREFIX = "refs/gsd-path/member-rebase/"
MEMBER_REBASE_BRANCH_PREFIX = "chore/rebase-"
MEMBER_REBASE_PROVENANCE = "owner-ruled-member-rebase"
MEMBER_REBASE_SUBJECT_PREFIX = "chore: adopt rebased member "
# Quiet coordinator states: a plan, a blocked build, or ship before archive preparation.
MEMBER_REBASE_STATES = frozenset({
    ("plan", "active"), ("plan", "blocked"), ("build", "blocked"), ("ship", "active"), ("ship", "blocked"),
})
MEMBER_REBASE_ADOPTION_KEYS = frozenset({
    "member", "branch", "default_branch", "ruling", "old_base", "old_tip", "new_base", "new_tip",
    "commits", "retention_ref", "published_from", "prior_close", "contract_head", "task_contracts",
})
# A conflicting replay, adopted only with --resolve-conflicts: each conflicting
# commit is replayed favoring the member side of its conflicting hunks (a
# deterministic merge every validator recomputes), then one reviewed and
# owner-ruled resolution commit restores what the default branch needs there.
MEMBER_REBASE_SCHEMA_V2 = "gsd-path/member-rebase-adoption/v2"
MEMBER_REBASE_RESOLVED_KEYS = MEMBER_REBASE_ADOPTION_KEYS | {"resolution"}
MEMBER_REBASE_RESOLUTION_KEYS = frozenset({"conflicts", "paths", "commit", "tree", "review", "ruling"})
MEMBER_REBASE_RESOLUTION_DIR = "build/member-rebase-resolution"
MEMBER_REBASE_RESOLUTION_SUBJECT = "fix: resolve integration conflicts with origin/"
MEMBER_REBASE_REVIEW_VERDICT = "Verdict: pass"
MEMBER_REBASE_REVIEW_TREE_RE = re.compile(r"(?m)^Resolution-Tree: ([0-9a-f]{40})\s*$")
CONFLICT_MARKER_RE = re.compile(rb"(?m)^(?:<<<<<<<|>>>>>>>)(?: |$)")


class MemberRebaseError(IsolationError):
    """A refused member rebase adoption; `code` names the failed precondition."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _members_module():
    try:
        import members
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import members
    return members


def _pipeline_state_module():
    if __package__:
        from . import pipeline_state
    else:
        try:
            import pipeline_state
        except ImportError:  # pragma: no cover - package import used by tests
            from scripts import pipeline_state
    return pipeline_state


def member_rebase_journal_dir(coordinator: Path) -> Path:
    directory = common_git_dir(coordinator).joinpath(*MEMBER_REBASE_DIR)
    if directory.resolve() != directory.absolute() or (directory.exists() and not directory.is_dir()):
        raise MemberRebaseError("journal-invalid", f"unsafe member rebase journal directory: {directory}")
    return directory


def member_rebase_journals(coordinator: Path) -> list[Path]:
    """Pending member rebase adoption journals; empty when none is in progress."""
    directory = member_rebase_journal_dir(coordinator)
    return sorted(directory.glob("*.json")) if directory.is_dir() else []


def _member_rebase_journal_path(coordinator: Path, member: str) -> Path:
    if not isinstance(member, str) or not _members_module().NAME_RE.fullmatch(member):
        raise MemberRebaseError("member-invalid", f"invalid member name: {member!r}")
    return member_rebase_journal_dir(coordinator) / f"{member}.json"


def require_no_member_rebase(coordinator: Path, member: str) -> None:
    """Member work waits while an adoption of that member's branch is unfinished."""
    pending = member_rebase_journals(coordinator)
    if pending:
        raise IsolationError(
            f"member {pending[0].stem} has a pending rebase adoption; rerun isolation.py adopt-member-rebase "
            "with its recorded arguments to finish it, or --abort it before publication"
        )


def member_rebase_branch_name(bound_branch: str, member: str) -> str:
    """The helper-owned replay branch: chore/rebase-<project>-milestone-NNN-<member>."""
    return MEMBER_REBASE_BRANCH_PREFIX + _common.branch_slug(bound_branch.removeprefix("feature/") + "-" + member)


def member_rebase_review_path(member: str, old_tip: str) -> str:
    """The resolution review's path relative to the live or archived project root."""
    return f"{MEMBER_REBASE_RESOLUTION_DIR}/{member}-{old_tip[:12]}.md"


def member_rebase_retention_ref(project: str, member: str, old_tip: str) -> str:
    """A local member ref that keeps the replaced lineage reachable for later proofs."""
    return f"{MEMBER_REBASE_RETENTION_PREFIX}{project}/{member}/{require_full_sha(old_tip)}"


def _linear_member_range(repo: Path, base: str, tip: str) -> list[str]:
    """The single-parent commits of base..tip in order; anything else is refused."""
    if base == tip:
        return []
    if run_git(repo, "merge-base", "--is-ancestor", base, tip).returncode != 0:
        raise IsolationError(f"{tip[:12]} does not descend from {base[:12]}")
    previous, commits = base, []
    for row in git_output(repo, "rev-list", "--first-parent", "--reverse", "--parents", f"{base}..{tip}").splitlines():
        fields = row.split()
        if len(fields) != 2 or fields[1] != previous:
            raise IsolationError("member branch history is not a linear run of single-parent commits on its base")
        commits.append(fields[0])
        previous = fields[0]
    if previous != tip:
        raise IsolationError("member branch history does not lead from its base to its tip")
    return commits


def _commit_identity(repo: Path, sha: str) -> tuple[bytes, bytes]:
    """The author (and any encoding) header and the raw message of a commit."""
    result = subprocess.run(_common.git_command(repo, "cat-file", "commit", sha), capture_output=True, check=False)
    if result.returncode != 0:
        raise IsolationError(result.stderr.decode("utf-8", "replace").strip() or f"cannot read commit {sha}")
    header, _, message = result.stdout.partition(b"\n\n")
    kept = [line for line in header.split(b"\n") if line.startswith((b"author ", b"encoding "))]
    return b"\n".join(kept), message


def _require_member_replay_identity(repo: Path, originals: Sequence[str]) -> None:
    """Reject identities cherry-pick cannot preserve before creating any replay objects."""
    configured = run_git(repo, "config", "--get", "i18n.commitEncoding")
    if configured.returncode == 0 and configured.stdout.strip().casefold().replace("_", "-") not in {"utf-8", "utf8"}:
        raise MemberRebaseError("unsupported-identity", "member rebase adoption requires a UTF-8 commit writer")
    for sha in originals:
        identity, message = _commit_identity(repo, sha)
        if any(line.startswith(b"encoding ") for line in identity.splitlines()):
            raise MemberRebaseError("unsupported-identity", f"{sha[:12]} has an explicit commit encoding; "
                                    "an identical-identity replay is unsupported and was refused before mutation")
        try:
            (identity + message).decode("utf-8")
        except UnicodeDecodeError as error:
            raise MemberRebaseError("unsupported-identity", f"{sha[:12]} has a non-UTF-8 identity or message") from error


def _member_replay_error(repo: Path, original: str, rebased: str, parent: str) -> Optional[str]:
    """Why `rebased` is not the replay of `original` on `parent`; None when it is."""
    found, error = _single_parent(repo, rebased)
    if error or found != parent:
        return error or "rebased commit does not follow the previous rebased commit"
    if _commit_identity(repo, original) != _commit_identity(repo, rebased):
        return "rebased commit message or author differs"
    edits = _ordered_edits(repo, original)
    if not edits:
        return "original commit changes nothing"
    if edits != _ordered_edits(repo, rebased):
        return "rebased commit changes different bytes, paths or modes"
    return None


def _changed_between(repo: Path, old: str, new: str) -> Set[str]:
    return _split_paths(git_output(repo, "-c", "core.quotePath=false", "diff-tree", "-r", "--no-commit-id",
                                   "--no-renames", "--name-only", old, new))


def _member_replay_merge(
    checkout: Path, env: Optional[Dict[str, str]], current: str, original: str, favor_member: bool
) -> tuple[int, str, list[str]]:
    """Git's replay of `original` onto `current`: (status, tree, conflicted paths).

    `favor_member` resolves conflicting hunks with the replayed commit's side,
    as `cherry-pick -X theirs` does; any other kind of conflict still conflicts.
    """
    parent = git_output(checkout, "rev-parse", original + "^")
    arguments = ["-c", "core.quotePath=false", "merge-tree", "--write-tree", "--name-only", f"--merge-base={parent}"]
    if favor_member:
        arguments += ["-X", "theirs"]
    merged = _git_in(checkout, env, *arguments, current, original)
    lines = merged.stdout.split("\n")
    tree = lines[0].strip()
    if merged.returncode not in (0, 1) or not re.fullmatch(r"[0-9a-f]{40,64}", tree):
        raise MemberRebaseError("replay-unavailable", "cannot simulate the replay (a Git whose merge-tree supports "
                                "--merge-base and -X is required): " + (merged.stderr or merged.stdout).strip())
    paths: list[str] = []
    if merged.returncode == 1:
        for line in lines[1:]:
            if not line:
                break
            paths.append(line)
    return merged.returncode, tree, sorted(set(paths))


def _conflict_marker_paths(repo: Path, treeish: str, paths: Sequence[str]) -> list[str]:
    """Paths whose content at `treeish` still holds a conflict marker line."""
    found = []
    for path in paths:
        shown = subprocess.run(_common.git_command(repo, "cat-file", "blob", f"{treeish}:{path}"),
                               capture_output=True, check=False)
        if shown.returncode == 0 and CONFLICT_MARKER_RE.search(shown.stdout):
            found.append(path)
    return found


def _member_favor_replay_error(
    repo: Path, env: Optional[Dict[str, str]], original: str, rebased: str, parent: str, paths: Sequence[str]
) -> Optional[str]:
    """Why `rebased` is not the member-favoring replay of a conflicting `original`; None when it is."""
    found, error = _single_parent(repo, rebased)
    if error or found != parent:
        return error or "rebased commit does not follow the previous rebased commit"
    if _commit_identity(repo, original) != _commit_identity(repo, rebased):
        return "rebased commit message or author differs"
    status, _, conflicted = _member_replay_merge(repo, env, parent, original, False)
    if status != 1 or conflicted != sorted(paths):
        return "recorded conflict paths differ from Git's replay"
    status, tree, _ = _member_replay_merge(repo, env, parent, original, True)
    if status != 0 or tree != git_output(repo, "rev-parse", rebased + "^{tree}"):
        return "rebased tree is not the replay that favors the member side of the conflicts"
    changed = _changed_between(repo, parent, rebased)
    if not changed or not changed <= _changed_between(repo, original + "^", original):
        return "member-favoring replay changes paths the original commit does not"
    return None


def _member_resolution_error(
    repo: Path, commit: str, parent: str, paths: Sequence[str], tree: str
) -> Optional[str]:
    """Why `commit` is not a valid resolution of the conflicting `paths`; None when it is."""
    found, error = _single_parent(repo, commit)
    if error or found != parent:
        return error or "resolution commit does not follow the last replayed commit"
    if git_output(repo, "rev-parse", commit + "^{tree}") != tree:
        return "resolution commit tree differs from the reviewed tree"
    subject = git_text(repo, "-c", "i18n.logOutputEncoding=UTF-8", "show", "-s", "--format=%s", commit)
    if not subject.startswith(MEMBER_REBASE_RESOLUTION_SUBJECT):
        return "resolution commit subject is not the helper's"
    changed = _changed_between(repo, parent, commit)
    if not changed:
        return "resolution commit changes nothing"
    if not changed <= set(paths):
        return "resolution commit changes paths outside the conflicts: " + ", ".join(sorted(changed - set(paths)))
    markers = _conflict_marker_paths(repo, commit, sorted(changed))
    if markers:
        return "resolution keeps conflict markers in " + ", ".join(markers)
    return None


def _member_review_problem(review: Path, tree: str, digest: Optional[str] = None,
                           single_verdict: bool = False) -> Optional[str]:
    """Why `review` is not a passing review bound to `tree` (and `digest`); None when it is.

    With `single_verdict` (port reviews), the review must have exactly one `Verdict:` line.
    """
    if review.is_symlink() or not review.is_file():
        return "is missing"
    raw = review.read_bytes()
    if digest is not None and hashlib.sha256(raw).hexdigest() != digest:
        return "differs from its recorded digest"
    text = raw.decode("utf-8", errors="replace")
    if (MEMBER_REBASE_REVIEW_TREE_RE.findall(text) != [tree]
            or not re.search(r"(?m)^" + re.escape(MEMBER_REBASE_REVIEW_VERDICT) + r"\s*$", text)):
        return f"must contain exactly one `Resolution-Tree: {tree}` line and `{MEMBER_REBASE_REVIEW_VERDICT}`"
    if single_verdict and re.findall(r"(?m)^Verdict:[ \t]*(.*?)\s*$", text) != ["pass"]:
        return f"must contain exactly one `Verdict:` line, `{MEMBER_REBASE_REVIEW_VERDICT}`"
    return None


def _require_member_resolution_shape(resolution: object, member: str, pending: bool = False) -> Dict[str, object]:
    """The recorded resolution of a conflicting replay, or IsolationError."""
    if not isinstance(resolution, dict):
        raise IsolationError("member rebase resolution must be an object")
    conflicts = resolution.get("conflicts")
    if not isinstance(conflicts, list) or not conflicts:
        raise IsolationError("member rebase resolution must name its conflicting commits")
    seen = set()
    for row in conflicts:
        if (not isinstance(row, dict) or set(row) != {"original", "paths"}
                or not isinstance(row["original"], str) or not re.fullmatch(r"[0-9a-f]{40}", row["original"])
                or row["original"] in seen
                or not isinstance(row["paths"], list) or not row["paths"]
                or any(not isinstance(path, str) or not path for path in row["paths"])
                or row["paths"] != sorted(set(row["paths"]))):
            raise IsolationError("member rebase resolution has an invalid conflicting commit")
        seen.add(row["original"])
    if pending:
        return resolution
    if set(resolution) != MEMBER_REBASE_RESOLUTION_KEYS:
        raise IsolationError("member rebase resolution has unexpected fields")
    union = sorted({path for row in conflicts for path in row["paths"]})
    if resolution["paths"] != union:
        raise IsolationError("member rebase resolution paths are not the union of its conflicts")
    if resolution["commit"] is not None and not (
            isinstance(resolution["commit"], str) and re.fullmatch(r"[0-9a-f]{40}", resolution["commit"])):
        raise IsolationError("member rebase resolution commit must be null or a full SHA")
    if not isinstance(resolution["tree"], str) or not re.fullmatch(r"[0-9a-f]{40}", resolution["tree"]):
        raise IsolationError("member rebase resolution tree must be a full SHA")
    review = resolution["review"]
    if (not isinstance(review, dict) or set(review) != {"path", "sha256"}
            or not isinstance(review["path"], str)
            or not re.fullmatch(re.escape(MEMBER_REBASE_RESOLUTION_DIR) + "/" + re.escape(member)
                                + r"-[0-9a-f]{12}\.md", review["path"])
            or not isinstance(review["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", review["sha256"])):
        raise IsolationError("member rebase resolution review must name its canonical path and digest")
    if not isinstance(resolution["ruling"], str) or not resolution["ruling"].strip():
        raise IsolationError("member rebase resolution needs the owner ruling")
    return resolution


def _member_commit_summary(repo: Path, sha: str) -> tuple[str, Optional[str]]:
    message = git_text(repo, "-c", "i18n.logOutputEncoding=UTF-8", "show", "-s", "--format=%B", sha)
    tasks = re.findall(r"(?m)^Task: (\S+)$", message)
    return message.split("\n", 1)[0], tasks[0] if len(tasks) == 1 else None


def _member_adoption_commits(
    checkout: Path, old_base: str, old_tip: str, new_base: str, new_tip: str,
    resolution: Optional[Dict[str, object]] = None,
) -> list[Dict[str, object]]:
    """Recompute the original-to-rebased map from Git; refuse anything but a proven replay.

    Without `resolution` every replay is exact. With it, each listed conflicting
    commit is the member-favoring replay Git recomputes, and a recorded
    resolution commit (when not null) follows the last replay. A resolution
    whose `tree` is still null is pending: no resolution commit exists yet.
    """
    if old_base == new_base:
        raise IsolationError("adoption must move the member base")
    if run_git(checkout, "merge-base", "--is-ancestor", old_base, new_base).returncode != 0:
        raise IsolationError("new member base does not descend from the locked base")
    originals = _linear_member_range(checkout, old_base, old_tip)
    rebased = _linear_member_range(checkout, new_base, new_tip)
    favored: Dict[str, list] = {}
    commit = None
    if resolution is not None:
        favored = {str(row["original"]): list(row["paths"]) for row in resolution["conflicts"]}
        if not favored or not set(favored) <= set(originals):
            raise IsolationError("member rebase resolution names commits outside the original range")
        commit = resolution.get("commit")
    expected = len(originals) + (1 if commit else 0)
    if len(rebased) != expected:
        raise IsolationError(f"rebase has {len(rebased)} commits for {len(originals)} original commits"
                             + (" and one resolution" if commit else ""))
    rows: list[Dict[str, object]] = []
    parent = new_base
    scratch = _disposable_objects(checkout) if favored else contextlib.nullcontext(None)
    with scratch as env:
        for original, replayed in zip(originals, rebased):
            if original in favored:
                error = _member_favor_replay_error(checkout, env, original, replayed, parent, favored[original])
            else:
                error = _member_replay_error(checkout, original, replayed, parent)
            if error:
                raise IsolationError(f"{original[:12]} -> {replayed[:12]}: {error}")
            subject, task = _member_commit_summary(checkout, original)
            rows.append({"original": original, "rebased": replayed, "subject": subject, "task": task})
            parent = replayed
    if resolution is not None and resolution.get("tree") is not None:
        paths = sorted({path for values in favored.values() for path in values})
        if commit:
            if rebased[-1] != commit:
                raise IsolationError("adopted tip is not the reviewed resolution commit")
            error = _member_resolution_error(checkout, str(commit), parent, paths, str(resolution["tree"]))
            if error:
                raise IsolationError(f"resolution {str(commit)[:12]}: {error}")
        elif git_output(checkout, "rev-parse", new_tip + "^{tree}") != resolution["tree"]:
            raise IsolationError("reviewed resolution tree differs from the adopted tip")
    return rows


def _member_rebase_receipt_path(project_root: Path) -> Path:
    """The member rebase receipt beside a live (.project/) or archived project root."""
    path = project_root / MEMBER_REBASE_RECEIPT
    try:
        resolved = path.resolve()
    except (RuntimeError, OSError) as error:
        raise IsolationError(f"unsafe member rebase receipt path: {error}") from error
    if resolved != path.absolute():
        raise IsolationError("unsafe member rebase receipt path")
    return path


def _read_member_rebase(project_root: Path) -> Optional[bytes]:
    path = _member_rebase_receipt_path(project_root)
    if not os.path.lexists(path):
        return None
    if path.is_symlink() or not path.is_file():
        raise IsolationError("member rebase receipt is not a regular file")
    try:
        return path.read_bytes()
    except OSError as error:
        raise IsolationError(str(error)) from error


def _member_rebase_lock_entries(raw: bytes) -> list[Dict[str, str]]:
    try:
        value = json.loads(raw)
        entries = value["members"]
        if value.get("schema") != "gsd-path/member-lock/v1" or not isinstance(entries, list):
            raise ValueError("invalid lock schema")
        names = set()
        for entry in entries:
            if (not isinstance(entry, dict) or set(entry) != {"name", "branch", "base"}
                    or any(not isinstance(entry[key], str) for key in ("name", "branch", "base"))
                    or not _members_module().NAME_RE.fullmatch(entry["name"])
                    or not re.fullmatch(r"[0-9a-f]{40}", entry["base"]) or entry["name"] in names):
                raise ValueError("invalid or duplicate lock entry")
            names.add(entry["name"])
        return entries
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise IsolationError(f"unreadable member lock: {error}") from error


def _validate_member_rebase(
    coordinator: Path, raw: bytes, lock_raw: bytes
) -> Dict[str, object]:
    """Recompute every adoption from Git and bind the last one to the member lock."""
    members = _members_module()
    try:
        receipt = json.loads(raw)
    except ValueError as error:
        raise IsolationError(f"unreadable member rebase receipt: {error}") from error
    if (not isinstance(receipt, dict) or set(receipt) != {"schema", "adoptions"}
            or receipt["schema"] not in (MEMBER_REBASE_SCHEMA, MEMBER_REBASE_SCHEMA_V2)
            or not isinstance(receipt["adoptions"], list) or not receipt["adoptions"]):
        raise IsolationError("unknown member rebase receipt schema")
    resolved = [isinstance(item, dict) and "resolution" in item for item in receipt["adoptions"]]
    if (receipt["schema"] == MEMBER_REBASE_SCHEMA_V2) != any(resolved):
        raise IsolationError("member rebase receipt schema does not match its resolved adoptions")
    latest: Dict[str, Dict[str, object]] = {}
    processed = []
    for adoption in receipt["adoptions"]:
        if not isinstance(adoption, dict) or set(adoption) not in (
                MEMBER_REBASE_ADOPTION_KEYS, MEMBER_REBASE_RESOLVED_KEYS):
            raise IsolationError("member rebase adoption has unexpected fields")
        member = adoption["member"]
        if not isinstance(member, str) or not members.NAME_RE.fullmatch(member):
            raise IsolationError("member rebase adoption names an invalid member")
        resolution = adoption.get("resolution")
        if "resolution" in adoption:
            _require_member_resolution_shape(resolution, member)
            if resolution["review"]["path"] != member_rebase_review_path(member, str(adoption["old_tip"])):
                raise IsolationError("member rebase resolution review is not at its canonical path")
        for key in ("old_base", "old_tip", "new_base", "new_tip"):
            if not isinstance(adoption[key], str):
                raise IsolationError(f"{key} must be a full lowercase SHA")
            require_full_sha(adoption[key])
        for key in ("ruling", "branch", "default_branch"):
            if not isinstance(adoption[key], str) or not adoption[key].strip():
                raise IsolationError(f"{key} must be a non-empty string")
        # A PR fix round's unpublished landings ride on the head the open PR published:
        # then the lease, the preserved close and its PR proof all name that published head.
        prefix = adoption["published_from"] not in (None, adoption["old_tip"])
        if prefix and (adoption["prior_close"] is None or not isinstance(adoption["published_from"], str)):
            raise IsolationError("published_from must be null or the old tip")
        published_head = adoption["published_from"] if prefix else adoption["old_tip"]
        prior = adoption["prior_close"]
        if prior is not None:
            if not (isinstance(prior, dict) and set(prior) == {"archive", "row", "pull_request"}
                    and isinstance(prior["archive"], str)
                    and re.fullmatch(r"\d{3,}-[a-z0-9][a-z0-9-]*", prior["archive"])
                    and isinstance(prior["row"], dict) and prior["row"].get("name") == member
                    and prior["row"].get("status") == "pending"
                    and isinstance(prior["row"].get("reviewed_head"), str)
                    and _resolve_member_adoptions(processed, member, prior["row"]["reviewed_head"]) == published_head
                    and isinstance(prior["pull_request"], dict)
                    and prior["pull_request"].get("source") == published_head
                    and prior["pull_request"].get("url") == prior["row"].get("pull_request")
                    and prior["pull_request"].get("target") == adoption["default_branch"]):
                raise IsolationError("prior_close must preserve the old pending row and its open-PR source proof")
        checkout, project = member_checkout(coordinator, member)
        if prefix and _published_prefix(checkout, str(adoption["published_from"]), adoption["old_tip"]) is None:
            raise IsolationError("published_from must be null, the old tip, or the PR head it extends")
        if (not re.fullmatch(r"feature/" + re.escape(_common.branch_slug(project)) + r"-milestone-\d{3,}",
                             adoption["branch"])
                or adoption["default_branch"] != member_default_branch(coordinator, member)):
            raise IsolationError("adoption branch or recorded default branch differs from membership")
        head = adoption["contract_head"]
        if not isinstance(head, str) or not re.fullmatch(r"[0-9a-f]{40}", head):
            raise IsolationError("contract_head must be a full lowercase SHA")
        if adoption["task_contracts"] != _member_rebase_contracts(coordinator, head):
            raise IsolationError("task contract inventory differs from its recorded coordinator revision")
        if adoption["retention_ref"] != member_rebase_retention_ref(project, member, adoption["old_tip"]):
            raise IsolationError("retention_ref is not the canonical ref of the old tip")
        commits = _member_adoption_commits(
            checkout, adoption["old_base"], adoption["old_tip"], adoption["new_base"], adoption["new_tip"],
            resolution)
        if adoption["commits"] != commits:
            raise IsolationError("commit map does not match recomputed Git evidence")
        previous = latest.get(member)
        if previous is not None and (
                adoption["old_base"] != previous["new_base"] or adoption["branch"] != previous["branch"]
                or run_git(checkout, "merge-base", "--is-ancestor",
                           str(previous["new_tip"]), adoption["old_tip"]).returncode != 0):
            raise IsolationError(f"member {member} adoption chain is broken")
        latest[member] = adoption
        processed.append(adoption)
    entries = _member_rebase_lock_entries(lock_raw) if lock_raw else []
    for member, adoption in latest.items():
        entry = next((item for item in entries if isinstance(item, dict) and item.get("name") == member), None)
        if entry is None or entry.get("branch") != adoption["branch"] or entry.get("base") != adoption["new_base"]:
            raise IsolationError(f"member lock does not record the adopted base of {member}")
    return receipt


def _member_rebase_receipt(coordinator: Path, project_root: Path) -> Optional[Dict[str, object]]:
    """The validated receipt of a live or archived project root; None without one."""
    raw = _read_member_rebase(project_root)
    if raw is None:
        return None
    lock = project_root / "build" / "members.json"
    lock_raw = lock.read_bytes() if lock.is_file() and not lock.is_symlink() else b""
    key = ("member-rebase", str(coordinator), hashlib.sha256(raw).hexdigest(),
           hashlib.sha256(lock_raw).hexdigest())
    receipt = _memoized(key, lambda: _validate_member_rebase(coordinator, raw, lock_raw))
    # The helper owns publication of the receipt. Recomputed patches alone
    # cannot authenticate an edited (but still nonempty) ruling or lease.
    relative = (project_root / MEMBER_REBASE_RECEIPT).relative_to(coordinator).as_posix()
    committed = run_git(coordinator, "show", f"HEAD:{relative}")
    if committed.returncode and project_root != coordinator / ".project":
        # During archive preparation the exact committed live receipt is moved.
        committed = run_git(coordinator, "show", f"HEAD:{MEMBER_REBASE_PATH}")
    try:
        matches = not committed.returncode and json.loads(committed.stdout) == receipt
    except ValueError:
        matches = False
    if not matches:
        raise IsolationError("member rebase receipt differs from its committed owner adoption record")
    for adoption in receipt["adoptions"]:
        resolution = adoption.get("resolution")
        if resolution:
            problem = _member_review_problem(project_root / str(resolution["review"]["path"]),
                                             str(resolution["tree"]), str(resolution["review"]["sha256"]))
            if problem:
                raise IsolationError(f"member rebase resolution review {resolution['review']['path']} {problem}")
    source = _retained_squash_source(coordinator, project_root, MEMBER_REBASE_RECEIPT, receipt)
    _memoized(("member-rebase-record", str(coordinator), current_sha(coordinator), source,
               hashlib.sha256(raw).hexdigest()),
              lambda: _prove_member_rebase_record(coordinator, receipt, source))
    return receipt


def _member_rebase_digest(receipt: Dict[str, object]) -> str:
    return hashlib.sha256(json.dumps(receipt, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def _retained_squash_source(
    coordinator: Path, project_root: Path, receipt_file: str, receipt: Dict[str, object]
) -> Optional[str]:
    """The retained squash source of an archived milestone that holds this same receipt.

    A squash landing has one parent, so the commits of the milestone stay
    reachable only through the annotated `milestone-source/<archive>` tag at
    the original ship commit. The source is the one that historical archive
    validation trusts: the `milestone/<archive>` tag must prove it. None for
    the live project root, without that annotated tag or its milestone proof,
    or when the source commit archives another receipt.
    """
    try:
        parts = project_root.relative_to(coordinator).parts
    except ValueError:
        return None
    if (len(parts) != 3 or parts[:2] != (".project", "archive")
            or not re.fullmatch(r"\d{3,}-[a-z0-9][a-z0-9-]*", parts[2])):
        return None
    ref = "refs/tags/" + _common.source_tag_name("milestone/" + parts[2])
    kind = run_git(coordinator, "cat-file", "-t", ref)
    source = _optional_sha(coordinator, ref)
    if kind.returncode or kind.stdout.strip() != "tag" or source is None:
        return None
    if __package__:
        from . import archive_milestone
    else:
        import archive_milestone
    try:
        # Without a source tag this lookup reads HEAD history, so the tag is
        # required above and the proven ship must be the commit it names.
        if archive_milestone.find_ship_commit(coordinator, parts[2], historical=True) != source:
            return None
    except (archive_milestone.ArchiveError, archive_milestone.pipeline_git.PipelineGitError):
        return None
    shown = run_git(coordinator, "show", f"{source}:.project/archive/{parts[2]}/{receipt_file}")
    try:
        held = not shown.returncode and json.loads(shown.stdout) == receipt
    except ValueError:
        held = False
    return source if held else None


def _adoption_record_commits(coordinator: Path, path: str, source: Optional[str]) -> list[str]:
    """Commits that wrote the live receipt `path`: in HEAD history, then in the squash source's."""
    # After a merge or rebase landing the milestone is reachable from HEAD (a
    # merge keeps it on its second parent). After a squash landing it is
    # reachable only from the retained source. Full path history keeps the
    # authenticated adoption commit visible even though the live receipt was
    # deleted by the archive move.
    commits: list[str] = []
    for revision in filter(None, ("HEAD", source)):
        for sha in git_output(coordinator, "log", "--full-history", "--no-renames", "--diff-filter=AM",
                              "--format=%H", revision, "--", path).splitlines():
            if sha not in commits:
                commits.append(sha)
    return commits


def _prove_member_rebase_record(
    coordinator: Path, receipt: Dict[str, object], source: Optional[str] = None
) -> None:
    """Bind all semantic receipt fields, including the ruling, to the helper's atomic commit."""
    for sha in _adoption_record_commits(coordinator, MEMBER_REBASE_PATH, source):
        shown = run_git(coordinator, "show", f"{sha}:{MEMBER_REBASE_PATH}")
        try:
            matches = not shown.returncode and json.loads(shown.stdout) == receipt
        except ValueError:
            matches = False
        if not matches:
            continue
        last = receipt["adoptions"][-1]
        expected = _member_rebase_message({**last, "onto": last["new_base"],
                                           "receipt_digest": _member_rebase_digest(receipt)})
        parent, error = _single_parent(coordinator, sha)
        paths = git_output(coordinator, "diff-tree", "--no-commit-id", "--name-only", "-r", sha).splitlines()
        recorded = {".project/build/members.json", MEMBER_REBASE_PATH}
        if last.get("resolution"):
            recorded.add(".project/" + str(last["resolution"]["review"]["path"]))
        if (error or parent is None or git_text(coordinator, "show", "-s", "--format=%B", sha).strip() != expected.strip()
                or set(paths) != recorded):
            raise IsolationError("member rebase receipt has no canonical owner adoption commit")
        return
    raise IsolationError("member rebase receipt has no recorded owner adoption commit")


def _resolve_member_adoptions(adoptions: list, member: str, sha: str) -> str:
    for adoption in adoptions:
        if adoption["member"] != member:
            continue
        mapping = {row["original"]: row["rebased"] for row in adoption["commits"]}
        if sha in mapping:
            sha = mapping[sha]
        elif sha == adoption["old_base"]:
            sha = adoption["new_base"]
    return sha


def resolve_member_commit(coordinator: Path, project_root: Path, member: str, sha: str) -> str:
    """Resolve a recorded commit through the validated, owner-ruled receipt chain."""
    receipt = _member_rebase_receipt(coordinator, project_root)
    return _resolve_member_adoptions(receipt["adoptions"] if receipt else [], member, sha)


def validate_member_rebase(repo: Path, project_dir: str = ".project") -> Optional[Dict[str, object]]:
    """Validate a milestone's member rebase receipt; None when the milestone has none."""
    repo = Path(repo)
    receipt = _member_rebase_receipt(repo, repo / project_dir)
    if receipt is None:
        return None
    # A valid old replay cannot authorize resetting the current branch back to
    # the replaced lineage (especially when every task is a migrated legacy task).
    latest = {item["member"]: item for item in receipt["adoptions"]}
    for member, item in latest.items():
        checkout, _ = member_checkout(repo, member)
        tip = _optional_sha(checkout, f"refs/heads/{item['branch']}")
        if tip is not None and run_git(checkout, "merge-base", "--is-ancestor", item["new_tip"], tip).returncode:
            raise IsolationError(f"member {member} bound branch does not preserve its adopted tip")
        if tip is None and project_dir == ".project":
            raise IsolationError(f"member {member} adopted bound branch is missing")
    return {"schema": MEMBER_REBASE_SCHEMA, "status": "verified",
            "adoptions": [{"member": item["member"], "old_tip": item["old_tip"], "new_base": item["new_base"],
                           "new_tip": item["new_tip"], "commits": len(item["commits"])}
                          for item in receipt["adoptions"]]}


def member_rebase_prior_close(coordinator: Path, project_dir: str, member: str) -> Optional[dict]:
    """The immutable pending-close snapshot carried by this member's adoption, if any."""
    receipt = _member_rebase_receipt(coordinator, coordinator / project_dir)
    return next((row["prior_close"] for row in reversed(receipt["adoptions"])
                 if row["member"] == member and row["prior_close"]), None) if receipt else None


def require_member_rebase_head(coordinator: Path, project_dir: str, member: str, head: str) -> None:
    """Integration may review/close a descendant of the latest adopted member tip, never its old lineage."""
    receipt = _member_rebase_receipt(coordinator, coordinator / project_dir)
    latest = next((item for item in reversed(receipt["adoptions"]) if item["member"] == member), None) if receipt else None
    if latest:
        checkout, _ = member_checkout(coordinator, member)
        if run_git(checkout, "merge-base", "--is-ancestor", latest["new_tip"], head).returncode:
            raise IsolationError(f"member {member} reviewed head does not preserve its adopted tip")


def _remote_ref(checkout: Path, ref: str) -> Optional[str]:
    """The live origin value of `ref`; None when origin has no such ref."""
    result = run_git(checkout, "ls-remote", "origin", ref)
    if result.returncode != 0:
        raise MemberRebaseError("remote-unavailable", (result.stderr or result.stdout).strip()
                                or f"cannot read origin {ref}")
    matches = [line.split("\t")[0] for line in result.stdout.splitlines() if line.split("\t")[-1] == ref]
    if len(matches) > 1:
        raise MemberRebaseError("remote-unavailable", f"origin reports {ref} more than once")
    return matches[0] if matches else None


def _remote_default(checkout: Path) -> Optional[str]:
    result = run_git(checkout, "ls-remote", "--symref", "origin", "HEAD")
    if result.returncode != 0:
        raise MemberRebaseError("remote-unavailable", (result.stderr or result.stdout).strip()
                                or "cannot read the origin default branch")
    for line in result.stdout.splitlines():
        match = re.fullmatch(r"ref: refs/heads/(\S+)\tHEAD", line)
        if match:
            return match.group(1)
    return None


def _optional_sha(repo: Path, ref: str) -> Optional[str]:
    result = run_git(repo, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else None


def _member_bound_holder(checkout: Path, branch: str) -> Optional[Path]:
    """Path's checkout of the member bound branch; None when no worktree holds it."""
    holders = [path for path, ref in _registered_worktrees(checkout).items() if ref == f"refs/heads/{branch}"]
    if not holders:
        return None
    expected = sidecar_root(checkout, "bound", branch.removeprefix("feature/")).resolve()
    if holders != [expected]:
        raise MemberRebaseError("bound-held", f"{branch} is checked out outside Path's workspace: {holders[0]}")
    return holders[0]


def _stale_member_close(
    coordinator: Path, common: Path, milestone: int, member: str, old_tip: str,
    published: Optional[str] = None,
) -> Optional[Dict[str, object]]:
    """A pending close left by an undone archive; never erase or complete its live PR.

    Its reviewed head is the local tip, or `published`: the head the open PR still
    publishes while a PR fix round's landings sit on top of it, unpublished.
    """
    members = _members_module()
    found = None
    for path in sorted((common / "gsd-path" / "member-close").glob(f"{milestone:03d}-*.json")):
        try:
            rows = members.read_member_close(common, path.stem)
        except (members.MembersError, ValueError) as error:
            raise MemberRebaseError("close-journal", str(error)) from error
        for row in rows:
            if row.get("name") != member:
                continue
            if row.get("status") == "integrated":
                raise MemberRebaseError("integrated", f"member {member} is already integrated by {path.name}")
            reviewed = row.get("reviewed_head")
            if (row.get("status") != "pending" or not isinstance(reviewed, str)
                    or resolve_member_commit(coordinator, coordinator / ".project", member, reviewed)
                    not in {old_tip, published or old_tip}
                    or found is not None):
                raise MemberRebaseError("close-journal", f"member-close journal {path} names another head of {member}")
            if not isinstance(row.get("pull_request"), str) or not row["pull_request"]:
                raise MemberRebaseError("close-journal", "pending member close has no open PR to prove; "
                                        "retain its journal and resolve that close transaction first")
            found = {"archive": path.stem, "row": row}
    return found


def _published_prefix(checkout: Path, remote: Optional[str], tip: str) -> Optional[str]:
    """The remote head when it is a strict ancestor of the local tip, else None."""
    if remote is None or remote == tip:
        return None
    return remote if run_git(checkout, "merge-base", "--is-ancestor", remote, tip).returncode == 0 else None


def _prove_open_member_pull_request(
    checkout: Path, branch: str, default: str, source: str, url: str
) -> Dict[str, object]:
    """Read-only provider proof of the existing PR; no creation, update, merge or close."""
    if __package__:
        from . import integration
    else:
        import integration
    try:
        repository = integration.pull_request_repository(checkout)
        pull = integration.find_pull_request(repository, branch, source, default)
        if (pull is None or pull["html_url"] != url or pull["state"] != "open" or pull["merged_at"] is not None):
            raise MemberRebaseError("pull-request", "the pending member close must still name the same open, unmerged PR")
        checked = integration.require_pull_request_merge_provenance(repository, pull["number"])
        if checked is not None:
            integration.require_pull_request_identity(repository, checked, branch, source, default)
        return {"url": url, "number": pull["number"], "source": source, "target": default}
    except (integration.ArchiveError, OSError, ValueError) as error:
        raise MemberRebaseError("pull-request", f"cannot prove the pending open member PR: {error}") from error


def _member_rebase_contracts(coordinator: Path, head: str) -> Dict[str, str]:
    """Pin every coordinator task file without changing its landing metadata."""
    result = {}
    for name in _committed_task_paths(coordinator, head):
        result[name] = _regular_blob_oid(coordinator, head, name)
    return result


def _require_member_rebase_contracts(coordinator: Path, journal: Dict[str, object]) -> None:
    expected = journal["task_contracts"]
    paths = {path.relative_to(coordinator).as_posix(): path
             for path in (coordinator / ".project/tasks").glob("*.md")}
    if set(paths) != set(expected) or any(
            path.is_symlink() or not path.is_file()
            or _clean_blob_oid(coordinator, name, _read_task_text(path)[0], write=False) != expected[name]
            for name, path in paths.items()):
        raise MemberRebaseError("task-contract", "coordinator task files changed during member rebase adoption")


def _member_rebase_plan(
    coordinator: Path, member: str, onto: Optional[str], ruling: str, resolve_conflicts: bool = False,
    port: Optional[str] = None,
) -> Dict[str, object]:
    """Read-only preconditions that need no objects of `onto`; the journal's content.

    With `port` (a port adoption), `onto` is read later from the port merge, the
    bound history is not replayed, and a bound branch already at `port` resumes
    from the port's first parent.
    """
    members = _members_module()
    pipeline_state = _pipeline_state_module()
    if not isinstance(ruling, str) or not ruling.strip():
        raise MemberRebaseError("ruling-required", "an explicit owner ruling is required")
    if port is None and (not isinstance(onto, str) or not re.fullmatch(r"[0-9a-f]{40}", onto)):
        raise MemberRebaseError("invalid-onto", "--onto must be the full 40-character SHA of the fetched origin default branch")
    if not isinstance(member, str) or not members.NAME_RE.fullmatch(member):
        raise MemberRebaseError("member-invalid", f"invalid member name: {member!r}")
    coordinator = require_directory(coordinator, "coordinator")
    if worktree_root(coordinator) != coordinator:
        raise MemberRebaseError("coordinator-root", f"coordinator is not its Git root: {coordinator}")
    try:
        state, _, _ = pipeline_state.load_state(coordinator)
    except pipeline_state.PipelineStateError as error:
        raise MemberRebaseError("state-invalid", str(error)) from error
    if (state.phase, state.status) not in MEMBER_REBASE_STATES or state.archive is not None:
        where = f"{state.phase}/{state.status}" + (f" with archive {state.archive}" if state.archive else "")
        raise MemberRebaseError(
            "illegal-state", "member rebase adoption requires plan/active, plan/blocked, build/blocked, "
            f"or ship before archive preparation; STATE is {where}")
    try:
        _require_member_coordinator_branch(coordinator)
    except IsolationError as error:
        raise MemberRebaseError("coordinator-branch", str(error)) from error
    bound = _common.BOUND_BRANCH_RE.fullmatch(state.branch or "")
    if bound is None:
        raise MemberRebaseError("coordinator-branch", f"coordinator branch is not a bound branch: {state.branch}")
    ignored = _common.project_ignore_error(coordinator)
    if ignored:
        raise MemberRebaseError("project-ignored", ignored)
    try:
        journals = pipeline_state.transaction_journals(coordinator)
    except (pipeline_state.PipelineStateError, IsolationError) as error:
        raise MemberRebaseError("journal-pending", str(error)) from error
    pending = [f"{name}: {path}" for name, path in sorted(journals.items()) if path and name != "member_rebase"]
    common = common_git_dir(coordinator)
    pending += [f"member landing: {path}" for path in sorted(common.joinpath(*MEMBER_LANDING_DIR).glob("*.json"))]
    migration = common / "gsd-path" / "coordinator-migration.json"
    if os.path.lexists(migration):
        try:
            stage = json.loads(migration.read_text(encoding="utf-8")).get("stage")
        except (OSError, ValueError, AttributeError):
            stage = None
        if stage != "complete":
            pending.append(f"coordinator migration: {migration}")
    pending += [f"member rebase: {path}" for path in member_rebase_journals(coordinator)]
    pending += [f"member create: {path}" for path in sorted((common / "gsd-path/member-create").glob("*.json"))]
    discussion = coordinator / ".project/discuss/.discussion-append-transaction.json"
    if os.path.lexists(discussion):
        pending.append(f"discussion append: {discussion}")
    if pending:
        raise MemberRebaseError("journal-pending", "finish or abort the pending helper journals first: "
                                + "; ".join(pending))
    lock_path = coordinator / members.LOCK_PATH
    try:
        if lock_path.resolve() != lock_path.absolute() or lock_path.is_symlink():
            raise IsolationError("member lock must be a real regular file")
        entries = _member_rebase_lock_entries(lock_path.read_bytes()) if lock_path.is_file() else []
    except (IsolationError, OSError) as error:
        raise MemberRebaseError("member-not-locked", str(error)) from error
    entry = next((item for item in entries if item.get("name") == member), None)
    if entry is None:
        raise MemberRebaseError("member-not-locked", f"member {member} is not in {members.LOCK_PATH}")
    # Read-only probes: `git status` could rewrite the index.
    recorded = (members.LOCK_PATH, MEMBER_REBASE_PATH)
    tracked = run_git(coordinator, "ls-files", "--error-unmatch", "--", members.LOCK_PATH)
    dirty = (git_output(coordinator, "diff", "--name-only", "HEAD", "--", *recorded)
             or git_output(coordinator, "diff", "--name-only", "--cached", "--", *recorded)
             or git_output(coordinator, "ls-files", "--others", "--", *recorded))
    if tracked.returncode != 0 or dirty:
        raise MemberRebaseError("coordinator-dirty", f"{members.LOCK_PATH} must be committed and "
                                f"{MEMBER_REBASE_PATH} clean before an adoption")
    try:
        checkout, project = member_checkout(coordinator, member)
        default = member_default_branch(coordinator, member)
    except IsolationError as error:
        raise MemberRebaseError("member-invalid", str(error)) from error
    branch, old_base = str(entry["branch"]), require_full_sha(str(entry["base"]))
    expected_branch = f"feature/{_common.branch_slug(project)}-milestone-{bound.group(1)}"
    if branch != expected_branch:
        raise MemberRebaseError("member-invalid", f"member lock must name {expected_branch}, got {branch}")
    listed = next(row for row in members.read_members(coordinator) if row["name"] == member)
    if git_output(checkout, "config", "--get", "remote.origin.url") != listed["remote"]:
        raise MemberRebaseError("remote-changed", "member origin differs from MEMBERS.md")
    contract_head = current_sha(coordinator)
    task_contracts = _member_rebase_contracts(coordinator, contract_head)
    _require_member_rebase_contracts(coordinator, {"task_contracts": task_contracts})
    # Validate any previous chain before adding to it, including legacy-only work.
    validate_member_rebase(coordinator)
    in_flight = []
    for path in sorted((coordinator / ".project" / "tasks").glob("*.md")):
        fields, error = task_frontmatter(path.read_text(encoding="utf-8"))
        if error or fields is None:
            raise MemberRebaseError("task-contract", f"{path.name}: {error or 'unreadable task'}")
        if fields.get("status") == "in-progress":
            in_flight.append(path.name)
    # A native member's running copy is not in coordinator task frontmatter.
    for locked in entries:
        where, _ = member_checkout(coordinator, locked["name"])
        prefixes = (f"refs/heads/{TASK_BRANCH_PREFIX}{_common.branch_slug(project)}-",
                    f"{TASK_AUTHORIZATION_PREFIX}{project}-")
        in_flight += [ref for ref in git_output(where, "for-each-ref", "--format=%(refname)",
                                                "refs/heads/", "refs/gsd-path/").splitlines()
                      if ref.startswith(prefixes)]
    records = common / "gsd-path" / "dispatch" / str(state.branch).replace("/", "-")
    for path in records.rglob("state.json"):
        try:
            attempt = json.loads(path.read_text(encoding="utf-8"))
            exit_path = path.with_name("exit.json")
            if exit_path.is_file():
                attempt.update(json.loads(exit_path.read_text(encoding="utf-8")))
            if not attempt.get("finished_at") and attempt.get("pid") and _common.process_alive(int(attempt["pid"])):
                in_flight.append(str(path))
        except (OSError, ValueError, TypeError, AttributeError) as error:
            raise MemberRebaseError("task-in-flight", f"unreadable dispatch record {path}: {error}") from error
    if in_flight:
        raise MemberRebaseError("task-in-flight", "retire, recover or land these tasks first: " + ", ".join(in_flight))
    replay_branch = member_rebase_branch_name(branch, member)
    if _optional_sha(checkout, f"refs/heads/{replay_branch}") is not None:
        raise MemberRebaseError("replay-leftover", f"replay branch {replay_branch} already exists in {checkout}")
    replay_worktree = sidecar_root(checkout, "rebase", replay_branch.removeprefix(MEMBER_REBASE_BRANCH_PREFIX))
    if os.path.lexists(replay_worktree):
        raise MemberRebaseError("replay-leftover", f"replay worktree path is occupied: {replay_worktree}")
    old_tip = _optional_sha(checkout, f"refs/heads/{branch}")
    if old_tip is None:
        raise MemberRebaseError("bound-missing", f"member bound branch {branch} is missing in {checkout}")
    holder = _member_bound_holder(checkout, branch)
    resumed = port is not None and old_tip == port
    if resumed:
        # Resumed after the local advance and before the coordinator record.
        old_tip = git_output(checkout, "rev-list", "--parents", "-n", "1", port).split()[1]
    if holder is not None and (git_output(holder, "branch", "--show-current") != branch
                               or (uncommitted_paths(holder) and not (resumed and _holder_at(holder, old_tip)))):
        raise MemberRebaseError("bound-dirty", f"member bound checkout must be clean on {branch}: {holder}")
    commits = []
    try:
        originals = _linear_member_range(checkout, old_base, old_tip) if port is None else []
    except IsolationError as error:
        raise MemberRebaseError("history-not-linear", str(error)) from error
    _require_member_replay_identity(checkout, originals)
    for sha in originals:
        subject, task = _member_commit_summary(checkout, sha)
        message = git_text(checkout, "-c", "i18n.logOutputEncoding=UTF-8", "show", "-s", "--format=%B", sha)
        if _common.TOOL_ATTRIBUTION_RE.search(message):
            raise MemberRebaseError("metadata", f"{sha[:12]} has prohibited attribution; an identical-message replay is refused")
        contract = re.findall(r"(?m)^Contract: ([0-9a-f]{40})$", message)
        if task is not None and len(contract) == 1:
            # A member landing names its coordinator task contract; it must still hold.
            try:
                _member_contract(coordinator, contract[0], task, member)
            except IsolationError as error:
                raise MemberRebaseError("task-contract", f"{sha[:12]} {subject!r}: {error}") from error
        commits.append({"original": sha, "subject": subject, "task": task})
    live_default = _remote_default(checkout)
    if live_default != default:
        raise MemberRebaseError("remote-default", f"member remote default must be {default}, got {live_default!r}")
    live = _remote_ref(checkout, f"refs/heads/{default}")
    if port is None and live != onto:
        raise MemberRebaseError("onto-mismatch", f"--onto must be the current origin/{default} ({live}); "
                                "preview again with that SHA")
    remote_bound = _remote_ref(checkout, f"refs/heads/{branch}")
    published = _published_prefix(checkout, remote_bound, old_tip)
    if remote_bound not in (None, old_tip) and published is None:
        raise MemberRebaseError("remote-moved", f"origin/{branch} is at {remote_bound}, not the local tip {old_tip}")
    close = _stale_member_close(coordinator, common, int(bound.group(1)), member, old_tip, published)
    if published is not None and (close is None or resolve_member_commit(
            coordinator, coordinator / ".project", member, str(close["row"]["reviewed_head"])) != published):
        # Unpublished landings may ride on a published head only under the pending close
        # that published exactly that head (a PR fix round after an undone archive).
        raise MemberRebaseError("remote-moved", f"origin/{branch} is at {remote_bound}, not the local tip {old_tip}, "
                                "and no pending member close names that published head")
    if close is not None:
        close["pull_request"] = _prove_open_member_pull_request(checkout, branch, default, remote_bound or old_tip,
                                                               str(close["row"]["pull_request"]))
    authorization = members._authorization_ref(project, "push", f"refs/heads/{branch}")
    return {
        "coordinator": str(coordinator), "member": member, "project": project, "checkout": str(checkout),
        "branch": branch, "default_branch": default, "onto": onto, "ruling": ruling,
        "contract_head": contract_head, "task_contracts": task_contracts, "origin": listed["remote"],
        "old_base": old_base, "old_tip": old_tip, "remote_before": remote_bound, "commits": commits,
        "replay_branch": replay_branch,
        "replay_worktree": str(replay_worktree),
        "retention_ref": member_rebase_retention_ref(project, member, old_tip),
        "retention_before": _optional_ref(checkout, member_rebase_retention_ref(project, member, old_tip)),
        "authorization_ref": authorization,
        "authorization_before": _optional_ref(checkout, authorization),
        "close": close,
        "resolve_conflicts": bool(resolve_conflicts),
        **({"live_default": live, "port": port} if port is not None else {}),
    }


def _optional_ref(repo: Path, ref: str) -> Optional[str]:
    result = run_git(repo, "rev-parse", "--verify", "--quiet", ref)
    return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else None


def _git_in(repo: Path, env: Optional[Dict[str, str]], *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(_common.git_command(repo, *arguments), capture_output=True,
                          encoding="utf-8", errors="replace", env=env, check=False)


def _require_onto(checkout: Path, plan: Dict[str, object], env: Optional[Dict[str, str]] = None) -> None:
    """`--onto` is present, moves the base, and does not already contain the bound branch."""
    onto, old_base, old_tip = str(plan["onto"]), str(plan["old_base"]), str(plan["old_tip"])
    if _git_in(checkout, env, "cat-file", "-e", onto + "^{commit}").returncode != 0:
        raise MemberRebaseError("onto-not-fetched", f"{onto} is not present in {checkout}")
    if onto == old_base:
        raise MemberRebaseError("already-based", f"member {plan['member']} is already based on {onto}")
    if _git_in(checkout, env, "merge-base", "--is-ancestor", old_base, onto).returncode != 0:
        raise MemberRebaseError("onto-not-descendant", f"{onto} does not descend from the locked base {old_base}")
    if old_tip != old_base and _git_in(checkout, env, "merge-base", "--is-ancestor", old_tip, onto).returncode == 0:
        raise MemberRebaseError("already-integrated", f"origin/{plan['default_branch']} already contains {old_tip}")


@contextlib.contextmanager
def _disposable_objects(checkout: Path) -> Iterator[Dict[str, str]]:
    """An environment whose Git object writes land in a temporary store."""
    objects = git_output(checkout, "rev-parse", "--path-format=absolute", "--git-path", "objects")
    environment = os.environ.copy()
    alternates = [objects]
    if environment.get("GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        alternates.append(environment["GIT_ALTERNATE_OBJECT_DIRECTORIES"])
    environment["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = os.pathsep.join(alternates)
    for role in ("AUTHOR", "COMMITTER"):
        environment[f"GIT_{role}_NAME"] = "member rebase preview"
        environment[f"GIT_{role}_EMAIL"] = "preview@example.invalid"
    with tempfile.TemporaryDirectory(prefix="member-rebase-") as temporary:
        environment["GIT_OBJECT_DIRECTORY"] = temporary
        yield environment


def _fetch_into(checkout: Path, default: str, env: Optional[Dict[str, str]]) -> None:
    """Fetch origin's default branch; with `env`, objects only, no ref or FETCH_HEAD."""
    arguments = ["fetch", "--quiet", "--no-tags", "--no-recurse-submodules"]
    if env is None:
        arguments += ["origin", f"+refs/heads/{default}:refs/remotes/origin/{default}"]
    else:
        arguments = ["-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "fetch.writeCommitGraph=false",
                     *arguments, "--no-write-fetch-head", "--no-prune", "--refmap=", "origin",
                     f"refs/heads/{default}"]
    fetched = _git_in(checkout, env, *arguments)
    if fetched.returncode != 0:
        raise MemberRebaseError("remote-unavailable", (fetched.stderr or fetched.stdout).strip()
                                or f"cannot fetch origin/{default}")


def _require_member_rebase_product_history(
    checkout: Path, plan: Dict[str, object], heads: Sequence[str], env: Optional[Dict[str, str]] = None
) -> None:
    """A migrated product member must keep the migration's clean-history invariant."""
    if __package__:
        from . import coordinator_migration
    else:
        import coordinator_migration
    try:
        migration = coordinator_migration.load(Path(str(plan["coordinator"])))
    except (ValueError, OSError) as error:
        raise MemberRebaseError("migration-history", f"cannot prove coordinator migration: {error}") from error
    if migration is None or migration["member"] != plan["member"]:
        return
    history = _git_in(checkout, env, "log", "--format=%H", *heads, "--", *sorted(coordinator_migration.METADATA))
    if history.returncode or history.stdout.strip():
        raise MemberRebaseError("migration-history", "migrated member candidate history contains pipeline metadata "
                                "or cannot be inspected; adoption refused before publication")


def _simulate_member_replay(
    checkout: Path, plan: Dict[str, object], env: Dict[str, str]
) -> list[Dict[str, object]]:
    """Replay every original commit with Git's merge in a disposable object store.

    Returns the conflicting commits, each replayed favoring the member side;
    they are allowed only when the plan resolves conflicts.
    """
    current = str(plan["onto"])
    conflicts: list[Dict[str, object]] = []
    for row in plan["commits"]:
        original, subject = str(row["original"]), str(row["subject"])
        status, tree, paths = _member_replay_merge(checkout, env, current, original, False)
        favored = status == 1
        if favored:
            if not plan.get("resolve_conflicts"):
                raise MemberRebaseError("conflict", f"replaying {original[:12]} {subject!r} onto origin/"
                                        f"{plan['default_branch']} conflicts: " + (", ".join(paths) or "conflict")
                                        + "; --resolve-conflicts replays favoring the member side and requires "
                                        "one reviewed resolution commit")
            status, tree, remaining = _member_replay_merge(checkout, env, current, original, True)
            if status != 0:
                raise MemberRebaseError("conflict", f"replaying {original[:12]} {subject!r} onto origin/"
                                        f"{plan['default_branch']} has conflicts that favoring the member side "
                                        "cannot resolve: " + (", ".join(remaining) or "conflict"))
            conflicts.append({"original": original, "paths": paths})
        if tree == _git_in(checkout, env, "rev-parse", current + "^{tree}").stdout.strip():
            raise MemberRebaseError("empty-commit", f"{original[:12]} {subject!r} is already in origin/"
                                    f"{plan['default_branch']}; the replay would drop it")
        created = _git_in(checkout, env, "commit-tree", tree, "-p", current, "-m", "member rebase preview")
        if created.returncode != 0:
            raise MemberRebaseError("replay-unavailable", (created.stderr or created.stdout).strip())
        replayed = created.stdout.strip()
        if favored:
            changed = _split_paths(_git_in(checkout, env, "-c", "core.quotePath=false", "diff-tree", "-r",
                                           "--no-commit-id", "--no-renames", "--name-only", current,
                                           replayed).stdout)
            if not changed <= _changed_between(checkout, original + "^", original):
                raise MemberRebaseError("edits-differ", f"replaying {original[:12]} {subject!r} would change "
                                        "paths the original commit does not")
        elif _ordered_edits_between(checkout, current, replayed, env) != _ordered_edits(checkout, original):
            raise MemberRebaseError("edits-differ", f"replaying {original[:12]} {subject!r} would change "
                                    "different bytes than the original commit")
        current = replayed
    return conflicts


def _member_rebase_report(plan: Dict[str, object]) -> Dict[str, object]:
    lease = plan["remote_before"] or "absent"
    return {
        "member": plan["member"], "branch": plan["branch"], "default_branch": plan["default_branch"],
        "onto": plan["onto"], "old_base": plan["old_base"], "old_tip": plan["old_tip"],
        "remote_bound": plan["remote_before"], "lease": lease,
        "commits": [{"original": row["original"], "subject": row["subject"], "task": row["task"]}
                    for row in plan["commits"]],
        "replay_branch": plan["replay_branch"], "retention_ref": plan["retention_ref"],
        "preserve_close": plan["close"], "receipt": MEMBER_REBASE_PATH,
    }


def preview_member_rebase(
    coordinator: Path, member: str, onto: str, ruling: str, resolve_conflicts: bool = False
) -> Dict[str, object]:
    """Read-only: every precondition, plus the replay simulated in a disposable object store."""
    plan = _member_rebase_plan(coordinator, member, onto, ruling, resolve_conflicts)
    checkout = Path(str(plan["checkout"]))
    with _disposable_objects(checkout) as env:
        if _git_in(checkout, env, "cat-file", "-e", str(plan["onto"]) + "^{commit}").returncode != 0:
            _fetch_into(checkout, str(plan["default_branch"]), env)
        _require_onto(checkout, plan, env)
        _require_member_rebase_product_history(checkout, plan, [str(plan["onto"]), str(plan["old_tip"])], env)
        conflicts = _simulate_member_replay(checkout, plan, env)
    branch = plan["branch"]
    resolution = [
        f"replay {len(conflicts)} conflicting commit(s) favoring the member side of their conflicts: "
        + "; ".join(f"{str(row['original'])[:12]} ({', '.join(row['paths'])})" for row in conflicts),
        f"stop with the replay in {plan['replay_worktree']} for one resolution of only the conflicting paths",
        f"require a passing review at .project/{member_rebase_review_path(member, str(plan['old_tip']))} bound "
        "to the candidate tree, and the owner's --resolution-ruling, before any publication",
    ] if conflicts else []
    return {
        **_member_rebase_report(plan), "status": "preview",
        "verdict": "needs-resolution" if conflicts else "ready", "conflicts": conflicts,
        "effects": [
            f"replay {len(plan['commits'])} commit(s) of {branch} onto {plan['onto']} in {plan['replay_branch']}",
            *resolution,
            f"publish {branch} to origin with lease {plan['remote_before'] or 'absent'}",
            f"advance local {branch} from {plan['old_tip']} by compare-and-swap",
            f"set the {member} lock base to {plan['onto']} and append {MEMBER_REBASE_PATH}",
            "commit both as one .project/-only coordinator commit",
        ] + ([f"preserve the pending open-PR close and old review binding in {plan['close']['archive']}; "
              "fresh final review is required"] if plan["close"] else []),
    }


def _write_member_rebase_journal(path: Path, journal: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _common.atomic_write(path, json.dumps(journal, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _read_member_rebase_journal(path: Path) -> Dict[str, object]:
    if path.is_symlink() or not path.is_file():
        raise MemberRebaseError("journal-invalid", f"member rebase journal is not a regular file: {path}")
    try:
        journal = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise MemberRebaseError("journal-invalid", f"unreadable member rebase journal {path}: {error}") from error
    if not isinstance(journal, dict) or journal.get("schema") != MEMBER_REBASE_JOURNAL_SCHEMA or journal.get(
            "stage") not in {"prepared", "replayed", "awaiting-resolution", "publishing", "published", "advanced",
                             "recorded"}:
        raise MemberRebaseError("journal-invalid", f"member rebase journal is invalid: {path}")
    return journal


def _validate_member_rebase_journal(
    coordinator: Path, member: str, journal: Dict[str, object]
) -> None:
    """Resume only the same coordinator, member, origin, sidecar and proven replay."""
    try:
        state, _, _ = _pipeline_state_module().load_state(coordinator)
        if (state.phase, state.status) not in MEMBER_REBASE_STATES or state.archive is not None:
            raise MemberRebaseError("illegal-state", "finish the adoption in its quiet, unarchived coordinator state")
        _require_member_coordinator_branch(coordinator)
        checkout, project = member_checkout(coordinator, member)
        branch = f"feature/{_common.branch_slug(project)}-milestone-{str(state.branch).rsplit('-', 1)[1]}"
        replay = member_rebase_branch_name(branch, member)
        if (journal["coordinator"] != str(coordinator) or journal["member"] != member
                or journal["checkout"] != str(checkout) or journal["project"] != project
                or journal["branch"] != branch or journal["replay_branch"] != replay
                or journal["default_branch"] != member_default_branch(coordinator, member)
                or journal["origin"] != git_output(checkout, "config", "--get", "remote.origin.url")
                or journal["replay_worktree"] != str(sidecar_root(checkout, "rebase", replay.removeprefix(
                    MEMBER_REBASE_BRANCH_PREFIX)))
                or journal["retention_ref"] != member_rebase_retention_ref(project, member, journal["old_tip"])
                or journal["authorization_ref"] != _members_module()._authorization_ref(
                    project, "push", f"refs/heads/{branch}")):
            raise MemberRebaseError("journal-invalid", "member rebase journal no longer matches its owned targets")
        for key in ("onto", "old_base", "old_tip", "contract_head"):
            require_full_sha(journal[key])
        absent_only = journal.get("require_absent_remote", False)
        if not isinstance(absent_only, bool) or (absent_only and journal["remote_before"] is not None):
            raise MemberRebaseError("journal-invalid", "invalid absent-only publication lease in member rebase journal")
        if journal["remote_before"] not in (None, journal["old_tip"]) and (
                not journal.get("close") or _published_prefix(
                    checkout, journal["remote_before"], journal["old_tip"]) is None):
            raise MemberRebaseError("journal-invalid", "invalid publication lease in member rebase journal")
        if (not isinstance(journal["ruling"], str) or not journal["ruling"].strip()
                or journal["task_contracts"] != _member_rebase_contracts(coordinator, journal["contract_head"])):
            raise MemberRebaseError("journal-invalid", "member rebase journal has invalid contracts or ruling")
        _require_member_rebase_contracts(coordinator, journal)
        originals = _linear_member_range(checkout, journal["old_base"], journal["old_tip"])
        if [row["original"] for row in journal["commits"]] != originals:
            raise MemberRebaseError("journal-invalid", "member rebase journal changed the original commit range")
        produced = journal["produced_commits"]
        if (not isinstance(produced, list) or len(produced) > len(originals)
                or any(not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha) for sha in produced)):
            raise MemberRebaseError("journal-invalid", "invalid helper-produced commit inventory")
        if journal["stage"] != "prepared":
            if produced != [row["rebased"] for row in journal["commits"]]:
                raise MemberRebaseError("journal-invalid", "proven replay differs from helper-produced commits")
            require_full_sha(journal["new_tip"])
            resolution = _journal_resolution(journal)
            if resolution is not None:
                _require_member_resolution_shape(resolution, member, pending=resolution.get("tree") is None)
                if journal["stage"] == "awaiting-resolution" and resolution.get("tree") is not None:
                    raise MemberRebaseError("journal-invalid", "an awaiting resolution is already recorded")
                if journal["stage"] not in {"prepared", "awaiting-resolution"} and resolution.get("tree") is None:
                    raise MemberRebaseError("journal-invalid", "a conflicting replay cannot advance without "
                                            "its reviewed resolution")
                if resolution.get("tree") is not None:
                    _require_member_resolution_shape(resolution, member)
                    if resolution["review"]["path"] != member_rebase_review_path(member, str(journal["old_tip"])):
                        raise MemberRebaseError("journal-invalid", "resolution review is not at its canonical path")
                    # The review's content is checked before publication and before the
                    # record, not here: abort must stay possible after an edited review.
            actual = _member_adoption_commits(checkout, journal["old_base"], journal["old_tip"],
                                              journal["onto"], journal["new_tip"], resolution)
            if actual != journal["commits"]:
                raise MemberRebaseError("journal-invalid", "member rebase journal's replay does not prove")
    except MemberRebaseError:
        raise
    except (IsolationError, KeyError, TypeError, ValueError, OSError) as error:
        raise MemberRebaseError("journal-invalid", f"invalid member rebase journal: {error}") from error


def _rollback_member_rebase(path: Path, journal: Dict[str, object]) -> None:
    """Undo an adoption only before any publication intent was recorded."""
    if journal["stage"] not in {"prepared", "replayed", "awaiting-resolution"}:
        raise MemberRebaseError("published", "publication may have occurred; preserve the journal and lineage evidence")
    checkout = Path(str(journal["checkout"]))
    ref = f"refs/heads/{journal['replay_branch']}"
    destination = Path(str(journal["replay_worktree"]))
    tip = _optional_ref(checkout, ref)
    if tip is not None:
        originals = _linear_member_range(checkout, str(journal["old_base"]), str(journal["old_tip"]))
        partial = _linear_member_range(checkout, str(journal["onto"]), tip)
        favored = journal.get("resolve_conflicts")
        if len(partial) > len(originals) + (1 if favored else 0) or (
                len(partial) > len(originals) and _member_resolution_error(
                    checkout, partial[-1], partial[-2] if len(partial) > 1 else str(journal["onto"]),
                    sorted({path for row in journal.get("conflicts") or [] for path in row["paths"]}),
                    git_output(checkout, "rev-parse", partial[-1] + "^{tree}"))):
            raise MemberRebaseError("replay-leftover", "replay branch contains unowned commits; cleanup refused")
        produced = journal["produced_commits"]
        for index, (old, new) in enumerate(zip(originals, partial)):
            if index < len(produced):
                if new != produced[index]:
                    raise MemberRebaseError("replay-leftover", "helper-produced replay ref changed; cleanup refused")
            elif favored and _changed_between(checkout, new + "^", new) <= _changed_between(checkout, old + "^", old):
                # A member-favoring replay killed before its SHA record: same commit, same or fewer paths.
                continue
            elif _ordered_edits(checkout, old) != _ordered_edits(checkout, new):
                # A kill can occur after Git commits but before the SHA record.
                # Only unchanged ordered edits may close that unrecorded window.
                raise MemberRebaseError("replay-leftover", "unrecorded replay changed edits; cleanup refused")
    holders = [holder for holder, branch in _registered_worktrees(checkout).items() if branch == ref]
    for holder in holders:
        if holder != destination.resolve():
            raise MemberRebaseError("replay-leftover", f"{journal['replay_branch']} is checked out elsewhere: {holder}")
        run_git(holder, "cherry-pick", "--abort")
        _remove_worktree(checkout, holder, True)
    if not holders and destination.is_dir() and not destination.is_symlink() and not any(destination.iterdir()):
        destination.rmdir()
    with contextlib.suppress(OSError):
        destination.parent.rmdir()  # only when empty
    if tip is not None:
        git_output(checkout, "update-ref", "-d", ref, tip)
    old_tip = str(journal["old_tip"])
    if (journal["retention_before"] is None
            and _optional_ref(checkout, str(journal["retention_ref"])) == old_tip
            and _optional_ref(checkout, f"refs/heads/{journal['branch']}") == old_tip):
        git_output(checkout, "update-ref", "-d", str(journal["retention_ref"]), old_tip)
    authorization, before = str(journal["authorization_ref"]), journal["authorization_before"]
    current = _optional_ref(checkout, authorization)
    if current != before:
        if current != journal.get("new_tip"):
            raise MemberRebaseError("authorization-changed", "member push authorization changed; journal retained")
        if before:
            git_output(checkout, "update-ref", authorization, str(before), str(current))
        elif current:
            git_output(checkout, "update-ref", "-d", authorization, current)
    release_workspace_quietly(checkout)
    _remove_member_rebase_journal(path)


def _remove_member_rebase_journal(path: Path) -> None:
    path.unlink()
    with contextlib.suppress(OSError):
        path.parent.rmdir()  # only when no other member's adoption is pending


def _journal_resolution(journal: Dict[str, object]) -> Optional[Dict[str, object]]:
    """The recorded resolution, a pending one for a conflicting replay, or None."""
    if journal.get("resolution"):
        return journal["resolution"]  # type: ignore[return-value]
    if journal.get("conflicts"):
        return {"conflicts": journal["conflicts"], "commit": None, "tree": None}
    return None


def _replay_member_rebase(journal: Dict[str, object]) -> None:
    """Cherry-pick the locked range onto `onto` in a named sidecar and prove the result."""
    checkout = Path(str(journal["checkout"]))
    branch = str(journal["replay_branch"])
    destination = sidecar_root(checkout, "rebase", branch.removeprefix(MEMBER_REBASE_BRANCH_PREFIX), pin=True)
    if destination != Path(str(journal["replay_worktree"])):
        raise MemberRebaseError("replay-failed", f"replay worktree placement changed: {destination}")
    create_named_worktree(checkout, branch, destination, str(journal["onto"]), bound=str(journal["branch"]))
    favored: list[Dict[str, object]] = []
    for row in journal["commits"]:
        original, subject = str(row["original"]), str(row["subject"])
        picked = run_git(destination, "-c", "rerere.enabled=false", "cherry-pick", original)
        if picked.returncode != 0:
            conflicts = sorted(set(_split_paths(git_output(destination, "-c", "core.quotePath=false", "diff",
                                                           "--name-only", "--diff-filter=U"))))
            detail = (picked.stderr or picked.stdout).strip()
            run_git(destination, "cherry-pick", "--abort")
            if conflicts and journal.get("resolve_conflicts"):
                # The member side of each conflicting hunk; the resolution commit restores the rest.
                picked = run_git(destination, "-c", "rerere.enabled=false", "cherry-pick", "-X", "theirs", original)
                if picked.returncode != 0:
                    remaining = _split_paths(git_output(destination, "diff", "--name-only", "--diff-filter=U"))
                    run_git(destination, "cherry-pick", "--abort")
                    raise MemberRebaseError("conflict", f"replaying {original[:12]} {subject!r} has conflicts that "
                                            "favoring the member side cannot resolve: "
                                            + (", ".join(sorted(remaining)) or (picked.stderr or picked.stdout).strip()))
                favored.append({"original": original, "paths": conflicts})
            elif conflicts:
                raise MemberRebaseError("conflict", f"replaying {original[:12]} {subject!r} conflicts: "
                                        + ", ".join(conflicts))
            else:
                code = "empty-commit" if "empty" in detail.lower() else "replay-failed"
                raise MemberRebaseError(code, f"replaying {original[:12]} {subject!r} failed: {detail}")
        # Ownership evidence precedes the semantic proof. A rejected encoding,
        # message or edit must not make our own disposable replay unretirable.
        journal["produced_commits"].append(current_sha(destination))
        _write_member_rebase_journal(_member_rebase_journal_path(
            Path(str(journal["coordinator"])), str(journal["member"])), journal)
    if uncommitted_paths(destination):
        raise MemberRebaseError("replay-failed", "replay left uncommitted changes")
    new_tip = current_sha(destination)
    journal["conflicts"] = favored
    try:
        commits = _member_adoption_commits(checkout, str(journal["old_base"]), str(journal["old_tip"]),
                                           str(journal["onto"]), new_tip, _journal_resolution(journal))
    except IsolationError as error:
        raise MemberRebaseError("proof-failed", str(error)) from error
    if [row["original"] for row in commits] != [row["original"] for row in journal["commits"]]:
        raise MemberRebaseError("proof-failed", "replay does not cover the planned commits")
    if not favored:
        _remove_worktree(checkout, destination, False)
        with contextlib.suppress(OSError):
            destination.parent.rmdir()  # only when empty
    retention, old_tip = str(journal["retention_ref"]), str(journal["old_tip"])
    created = run_git(checkout, "update-ref", retention, old_tip, "")
    if created.returncode != 0 and _optional_ref(checkout, retention) != old_tip:
        raise MemberRebaseError("replay-failed", f"cannot keep the old lineage at {retention}")
    journal["new_tip"], journal["commits"] = new_tip, commits


def _holder_at(holder: Path, sha: str) -> bool:
    """The bound checkout's index and files still equal `sha` (a ref moved under it), with no untracked files."""
    return (run_git(holder, "diff", "--quiet", sha).returncode == 0
            and run_git(holder, "diff", "--cached", "--quiet", sha).returncode == 0
            and not git_output(holder, "ls-files", "--others", "--exclude-standard"))


def _advance_member_bound(journal: Dict[str, object]) -> None:
    """Compare-and-swap the local bound branch, then refresh Path's bound checkout."""
    checkout, branch = Path(str(journal["checkout"])), str(journal["branch"])
    ref, old_tip, new_tip = f"refs/heads/{branch}", str(journal["old_tip"]), str(journal["new_tip"])
    holder = _member_bound_holder(checkout, branch)
    tip = _optional_sha(checkout, ref)
    if tip == old_tip:
        if holder is not None and (git_output(holder, "branch", "--show-current") != branch
                                   or uncommitted_paths(holder)):
            raise MemberRebaseError("bound-dirty", f"member bound checkout must be clean on {branch}: {holder}")
        moved = run_git(checkout, "update-ref", "-m", f"member rebase adoption onto {journal['onto']}",
                        ref, new_tip, old_tip)
        if moved.returncode != 0:
            raise MemberRebaseError("bound-moved", (moved.stderr or moved.stdout).strip() or f"{branch} moved")
    elif tip != new_tip:
        raise MemberRebaseError("bound-moved", f"local {branch} moved to {tip} during the adoption; origin already "
                                f"holds {new_tip}")
    if holder is not None and uncommitted_paths(holder):
        if not _holder_at(holder, old_tip):
            raise MemberRebaseError("bound-dirty", f"member bound checkout changed during the adoption: {holder}")
        git_output(holder, "reset", "-q", "--hard", new_tip)


def _member_push_refused(output: str, ref: str) -> bool:
    """True only when Git received the remote's report that it did not update `ref`.

    `--porcelain` prints one status row per ref and `Done` once the exchange
    completes. A transport failure, a local hook refusal, or a `[remote
    failure]` row is ambiguous: the remote may still have applied the update.
    """
    lines = output.splitlines()
    if not lines or lines[-1] != "Done":
        return False
    rows = [line.split("\t") for line in lines if line.count("\t") >= 2]
    return any(row[0] == "!" and row[1].rpartition(":")[2] == ref
               and row[2].startswith(("[rejected]", "[remote rejected]")) for row in rows)


def _publish_member_rebase(journal: Dict[str, object]) -> None:
    """Push the replayed tip with an exact lease on the remote value the plan verified."""
    members = _members_module()
    entry = journal["stage"]
    checkout, branch = Path(str(journal["checkout"])), str(journal["branch"])
    ref, old_tip, new_tip = f"refs/heads/{branch}", str(journal["old_tip"]), str(journal["new_tip"])
    _require_member_rebase_product_history(checkout, journal, [new_tip])
    remote = _remote_ref(checkout, ref)
    if entry == "replayed" and journal.get("require_absent_remote") and remote is not None:
        raise MemberRebaseError("lease-mismatch", f"origin/{branch} appeared before publication; abort and preview again")
    if remote != new_tip:
        if remote != journal["remote_before"] or _optional_sha(checkout, ref) != old_tip:
            raise MemberRebaseError("remote-moved", f"origin/{branch} or local {branch} moved before publication")
        holder = _member_bound_holder(checkout, branch)
        if holder is not None and uncommitted_paths(holder):
            raise MemberRebaseError("bound-dirty", f"member bound checkout became dirty before publication: {holder}")
        if journal["close"]:
            _prove_open_member_pull_request(checkout, branch, str(journal["default_branch"]),
                                             str(journal["remote_before"] or old_tip),
                                             str(journal["close"]["row"]["pull_request"]))
        # A later ref value cannot tell us whether an earlier push succeeded
        # and was advanced again. Persist intent before any push can be sent.
        journal["published_from"] = remote
        journal["stage"] = "publishing"
        _write_member_rebase_journal(_member_rebase_journal_path(
            Path(str(journal["coordinator"])), str(journal["member"])), journal)
        members.authorize_push(checkout, str(journal["project"]), ref, new_tip)
        pushed = run_git(checkout, "push", "--porcelain", f"--force-with-lease={ref}:{remote or ''}",
                         "origin", f"{new_tip}:{ref}")
        if entry == "replayed" and journal.get("require_absent_remote"):
            # An up-to-date result creates nothing, even if Git returns 0.
            up_to_date = any(row[0] == "=" and row[1].rpartition(":")[2] == ref
                             for row in (line.split("\t") for line in pushed.stdout.splitlines()) if len(row) >= 3)
            if up_to_date or _member_push_refused(pushed.stdout, ref):
                journal.pop("published_from", None)
                journal["stage"] = "replayed"
                _write_member_rebase_journal(_member_rebase_journal_path(
                    Path(str(journal["coordinator"])), str(journal["member"])), journal)
                raise MemberRebaseError("publish-refused", f"this push did not create {branch}; abort and preview again")
        if pushed.returncode != 0:
            after = _remote_ref(checkout, ref)
            if after != new_tip:
                detail = (pushed.stderr or pushed.stdout).strip() or "push refused"
                if entry == "replayed" and after == remote and _member_push_refused(pushed.stdout, ref):
                    # The remote reported that it kept the leased value, and no
                    # earlier attempt can have published: the replay stays abortable.
                    journal.pop("published_from", None)
                    journal["stage"] = "replayed"
                    _write_member_rebase_journal(_member_rebase_journal_path(
                        Path(str(journal["coordinator"])), str(journal["member"])), journal)
                    raise MemberRebaseError("publish-refused", f"origin refused {branch}; nothing was published. "
                                            f"Rerun once the forge accepts the leased push, or --abort: {detail}")
                code = "remote-moved" if after != remote else "publish-failed"
                raise MemberRebaseError(code, f"publishing {branch} failed: {detail}")
        if _remote_ref(checkout, ref) != new_tip:
            raise MemberRebaseError("publish-failed", f"origin/{branch} does not name {new_tip} after the push")
        journal["published_from"] = remote
    else:
        journal.setdefault("published_from", journal.get("remote_before"))
        if journal["stage"] == "replayed":
            journal["stage"] = "publishing"
            _write_member_rebase_journal(_member_rebase_journal_path(
                Path(str(journal["coordinator"])), str(journal["member"])), journal)
    if journal["close"]:
        _prove_open_member_pull_request(checkout, branch, str(journal["default_branch"]), new_tip,
                                         str(journal["close"]["row"]["pull_request"]))
    git_output(checkout, "update-ref", f"refs/remotes/origin/{branch}", new_tip)


def _member_rebase_message(journal: Dict[str, object]) -> str:
    return (f"{MEMBER_REBASE_SUBJECT_PREFIX}{journal['member']} onto {str(journal['onto'])[:12]}\n\n"
            f"Member: {journal['member']}\nBranch: {journal['branch']}\n"
            f"Old-Base: {journal['old_base']}\nOld-Tip: {journal['old_tip']}\n"
            f"New-Base: {journal['onto']}\nNew-Tip: {journal['new_tip']}\n"
            f"Receipt: {MEMBER_REBASE_PATH}\nReceipt-SHA256: {journal['receipt_digest']}\n"
            + (f"Resolution-Review: .project/{journal['resolution']['review']['path']}\n"
               if journal.get("resolution") else ""))


def _record_member_rebase(coordinator: Path, journal: Dict[str, object]) -> str:
    """Commit the new lock and receipt, preserving any pending open-PR close row verbatim."""
    members = _members_module()
    _require_member_coordinator_branch(coordinator)
    member, onto = str(journal["member"]), str(journal["onto"])
    lock_path = coordinator / members.LOCK_PATH
    receipt_path = _member_rebase_receipt_path(coordinator / ".project")
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    entry = next((item for item in lock["members"] if item.get("name") == member), None)
    if entry is None or entry["branch"] != journal["branch"] or entry["base"] not in (journal["old_base"], onto):
        raise MemberRebaseError("lock-changed", f"member lock for {member} changed during the adoption")
    entry["base"] = onto
    adoption = {
        "member": member, "branch": journal["branch"], "default_branch": journal["default_branch"],
        "ruling": journal["ruling"], "old_base": journal["old_base"], "old_tip": journal["old_tip"],
        "new_base": onto, "new_tip": journal["new_tip"], "commits": journal["commits"],
        "retention_ref": journal["retention_ref"], "published_from": journal.get("published_from"),
        "prior_close": journal["close"],
        "contract_head": journal["contract_head"], "task_contracts": journal["task_contracts"],
    }
    resolution = journal.get("resolution")
    paths = [members.LOCK_PATH, MEMBER_REBASE_PATH]
    if resolution:
        adoption["resolution"] = resolution
        if _member_review_problem(coordinator / ".project" / str(resolution["review"]["path"]),
                                  str(resolution["tree"]), str(resolution["review"]["sha256"])):
            raise MemberRebaseError("review-mismatch", "the resolution review changed after the owner ruling")
        paths.append(".project/" + str(resolution["review"]["path"]))
    _require_member_rebase_contracts(coordinator, journal)
    raw = _read_member_rebase(coordinator / ".project")
    adoptions = json.loads(raw)["adoptions"] if raw is not None else []
    if not adoptions or adoptions[-1] != adoption:
        if any(item.get("member") == member and item.get("old_tip") == journal["old_tip"] for item in adoptions):
            raise MemberRebaseError("receipt-conflict", f"{MEMBER_REBASE_PATH} already records another adoption "
                                    f"of {journal['old_tip']}")
        adoptions.append(adoption)
    lock_text = json.dumps(lock, indent=2) + "\n"
    schema = MEMBER_REBASE_SCHEMA_V2 if any("resolution" in item for item in adoptions) else MEMBER_REBASE_SCHEMA
    receipt_text = json.dumps({"schema": schema, "adoptions": adoptions},
                              indent=2, ensure_ascii=False) + "\n"
    # Never record a receipt that its own validator would refuse.
    _validate_member_rebase(coordinator, receipt_text.encode("utf-8"), lock_text.encode("utf-8"))
    _common.atomic_write(lock_path, lock_text)
    _common.atomic_write(receipt_path, receipt_text)
    close = journal["close"]
    if close:
        common = common_git_dir(coordinator)
        rows = members.read_member_close(common, str(close["archive"]))
        if [row for row in rows if row.get("name") == member] != [close["row"]]:
            raise MemberRebaseError("close-journal", "member-close row changed during adoption; preserve and inspect it")
    if resolution and run_git(coordinator, "diff", "--quiet", "HEAD", "--", *paths).returncode != 0:
        # Not yet recorded: the adoption commit itself must add the review.
        _require_member_review_uncommitted(coordinator, str(resolution["review"]["path"]))
    git_output(coordinator, "add", "--", *paths)
    if run_git(coordinator, "diff", "--cached", "--quiet", "HEAD", "--", *paths).returncode == 0:
        # Resumed after the commit: the adoption commit is the last one that wrote the receipt.
        return git_output(coordinator, "log", "-1", "--format=%H", "--", MEMBER_REBASE_PATH)
    journal["receipt_digest"] = _member_rebase_digest({"schema": schema, "adoptions": adoptions})
    committed = run_git(coordinator, "commit", "-q", "--only", "-F", "-", "--", *paths,
                        input=_member_rebase_message(journal))
    if committed.returncode != 0:
        raise MemberRebaseError("record-failed", (committed.stderr or committed.stdout).strip()
                                or "coordinator commit failed")
    _require_member_rebase_contracts(coordinator, journal)
    return current_sha(coordinator)


def _member_rebase_result(journal: Dict[str, object]) -> Dict[str, object]:
    return {
        "verdict": "adopted", "member": journal["member"], "branch": journal["branch"],
        "default_branch": journal["default_branch"], "old_base": journal["old_base"],
        "old_tip": journal["old_tip"], "new_base": journal["onto"], "new_tip": journal["new_tip"],
        "commits": len(journal["commits"]), "coordinator_commit": journal["coordinator_commit"],
        "receipt": MEMBER_REBASE_PATH, "retention_ref": journal["retention_ref"],
        "published": {"ref": f"refs/heads/{journal['branch']}",
                      "lease": journal.get("published_from") or "absent", "remote": journal["new_tip"]},
        "preserved_close": journal["close"],
        "resolution": journal.get("resolution"),
    }


def _require_member_rebase_postconditions(journal: Dict[str, object]) -> None:
    """An advanced/recorded transaction must still hold its exact local and remote result."""
    checkout, branch = Path(str(journal["checkout"])), str(journal["branch"])
    if _optional_sha(checkout, f"refs/heads/{branch}") != journal["new_tip"]:
        raise MemberRebaseError("bound-moved", "local adopted member branch drifted; journal and lineage retained")
    if _remote_ref(checkout, f"refs/heads/{branch}") != journal["new_tip"]:
        raise MemberRebaseError("remote-moved", "published member source drifted; journal and lineage retained")
    holder = _member_bound_holder(checkout, branch)
    if holder is not None and uncommitted_paths(holder):
        raise MemberRebaseError("bound-dirty", "adopted member checkout is dirty; journal retained")


def _finish_member_rebase(coordinator: Path, path: Path, journal: Dict[str, object]) -> Dict[str, object]:
    """Roll a replayed adoption forward: publish, advance, record, clean up."""
    _validate_member_rebase_journal(coordinator, str(journal["member"]), journal)
    checkout = Path(str(journal["checkout"]))
    if journal["stage"] in {"replayed", "publishing"}:
        if _optional_ref(checkout, f"refs/heads/{journal['replay_branch']}") != journal["new_tip"]:
            raise MemberRebaseError("replay-lost", "the replay branch moved; journal retained, refusing publication or deletion")
        if journal.get("resolution") and journal["stage"] == "replayed":
            resolution = journal["resolution"]
            _require_member_review_uncommitted(coordinator, str(resolution["review"]["path"]))
            problem = _member_review_problem(coordinator / ".project" / str(resolution["review"]["path"]),
                                             str(resolution["tree"]), str(resolution["review"]["sha256"]))
            if problem:
                raise MemberRebaseError("review-mismatch", f"resolution review {problem}; nothing was published, "
                                        "restore the reviewed file or --abort")
        leftover = Path(str(journal["replay_worktree"]))
        if journal.get("resolution") and leftover.is_dir() and not leftover.is_symlink():
            # Interrupted after recording the resolution, before its worktree was removed.
            if uncommitted_paths(leftover) or current_sha(leftover) != journal["new_tip"]:
                raise MemberRebaseError("replay-leftover", f"resolution worktree changed after the review: {leftover}")
            _remove_worktree(checkout, leftover, False)
            with contextlib.suppress(OSError):
                leftover.parent.rmdir()  # only when empty
        try:
            _publish_member_rebase(journal)
        except MemberRebaseError as error:
            if error.code == "remote-moved" and journal["stage"] == "replayed":
                _rollback_member_rebase(path, journal)
            # Once publication intent exists, preserve all evidence even when
            # the current remote differs: it may have advanced after our push.
            raise
        journal["stage"] = "published"
        _write_member_rebase_journal(path, journal)
    if journal["stage"] == "published":
        if _remote_ref(checkout, f"refs/heads/{journal['branch']}") != journal["new_tip"]:
            raise MemberRebaseError("remote-moved", "published member bound branch moved; adoption remains journaled")
        _advance_member_bound(journal)
        journal["stage"] = "advanced"
        _write_member_rebase_journal(path, journal)
    if journal["stage"] in {"advanced", "recorded"}:
        _require_member_rebase_postconditions(journal)
    if journal["stage"] == "advanced":
        journal["coordinator_commit"] = _record_member_rebase(coordinator, journal)
        journal["stage"] = "recorded"
        _write_member_rebase_journal(path, journal)
    _require_member_rebase_postconditions(journal)
    replay = f"refs/heads/{journal['replay_branch']}"
    tip = _optional_ref(checkout, replay)
    if tip is not None:
        if tip != journal["new_tip"]:
            raise MemberRebaseError("replay-leftover", f"{journal['replay_branch']} moved to {tip}")
        git_output(checkout, "update-ref", "-d", replay, tip)
    release_workspace_quietly(checkout)
    result = _member_rebase_result(journal)
    _remove_member_rebase_journal(path)
    return result


def _member_resolution_message(journal: Dict[str, object], paths: Sequence[str]) -> str:
    return (f"{MEMBER_REBASE_RESOLUTION_SUBJECT}{journal['default_branch']}\n\n"
            f"The rebase of {journal['branch']} onto {journal['onto']} replayed the conflicting hunks of "
            f"{len(journal['conflicts'])} commit(s) with this branch's side. This reviewed resolution "
            "restores what the default branch needs in them.\n\n"
            + "".join(f"- {path}\n" for path in paths))


def _member_resolution_candidate(journal: Dict[str, object]) -> Dict[str, object]:
    """The resolution waiting in the replay worktree: its scope, tree and remaining markers.

    The candidate tree is written through a temporary index, so neither the
    replay worktree's index nor any ref changes; only Git objects are added.
    """
    checkout, destination = Path(str(journal["checkout"])), Path(str(journal["replay_worktree"]))
    replay_tip = str(journal["new_tip"])
    paths = sorted({path for row in journal["conflicts"] for path in row["paths"]})
    if (destination.is_symlink() or not destination.is_dir()
            or git_output(destination, "branch", "--show-current") != journal["replay_branch"]):
        raise MemberRebaseError("resolution-worktree", f"the replay worktree {destination} is missing or not on "
                                f"{journal['replay_branch']}; --abort and start again")
    head = current_sha(destination)
    committed = None
    if head != replay_tip:
        # Resumed after the helper's own resolution commit, before the journal recorded it.
        if _member_resolution_error(checkout, head, replay_tip, paths,
                                    git_output(checkout, "rev-parse", head + "^{tree}")):
            raise MemberRebaseError("resolution-worktree", f"{journal['replay_branch']} moved beyond the replay tip "
                                    "with a commit the helper did not make; --abort and start again")
        committed = head
    changed = uncommitted_paths(destination)
    if committed and changed:
        raise MemberRebaseError("resolution-worktree", "the replay worktree changed after the resolution commit")
    outside = sorted(changed - set(paths))
    if outside:
        raise MemberRebaseError("resolution-scope", "the resolution may change only the conflicting paths; "
                                "revert: " + ", ".join(outside))
    if committed:
        tree = git_output(checkout, "rev-parse", committed + "^{tree}")
        touched = sorted(_changed_between(checkout, replay_tip, committed))
    else:
        with tempfile.TemporaryDirectory(prefix="member-resolution-") as temporary:
            env = dict(os.environ, GIT_INDEX_FILE=str(Path(temporary) / "index"))
            steps = [("read-tree", replay_tip)]
            if changed:
                steps.append(("add", "-A", "--", *sorted(changed)))
            for arguments in steps:
                step = _git_in(destination, env, *arguments)
                if step.returncode != 0:
                    raise MemberRebaseError("resolution-worktree", (step.stderr or step.stdout).strip())
            written = _git_in(destination, env, "write-tree")
            if written.returncode != 0:
                raise MemberRebaseError("resolution-worktree", (written.stderr or written.stdout).strip())
            tree = written.stdout.strip()
        touched = sorted(_changed_between(checkout, replay_tip + "^{tree}", tree))
    markers = _conflict_marker_paths(checkout, tree, paths)
    review = member_rebase_review_path(str(journal["member"]), str(journal["old_tip"]))
    return {
        "verdict": "unresolved" if markers else "ready-for-review", "member": journal["member"],
        "branch": journal["branch"], "default_branch": journal["default_branch"], "onto": journal["onto"],
        "worktree": str(destination), "replay_tip": replay_tip, "commit": committed,
        "conflicts": [{**row, "subject": next((item["subject"] for item in journal["commits"]
                                               if item["original"] == row["original"]), ""),
                       "sides": {"base": f"{row['original']}^", "default": journal["onto"],
                                 "member": row["original"]}}
                      for row in journal["conflicts"]],
        "paths": paths, "changed_paths": touched, "tree": tree, "markers": markers,
        "review": f".project/{review}",
        "review_contract": (f"the review at .project/{review} must contain exactly one line "
                            f"`Resolution-Tree: {tree}` and the line `{MEMBER_REBASE_REVIEW_VERDICT}`"),
    }


def member_rebase_resolution(coordinator: Path, member: str) -> Dict[str, object]:
    """Read-only status of a conflicting adoption waiting for its resolution."""
    coordinator = require_directory(coordinator, "coordinator")
    path = _member_rebase_journal_path(coordinator, member)
    if not os.path.lexists(path):
        return {"verdict": "none", "member": member}
    journal = _read_member_rebase_journal(path)
    _validate_member_rebase_journal(coordinator, member, journal)
    if journal["stage"] != "awaiting-resolution":
        return {"verdict": "not-awaiting", "member": member, "stage": journal["stage"]}
    return _member_resolution_candidate(journal)


def _require_member_review_uncommitted(coordinator: Path, relative: str) -> None:
    """The adoption commit itself adds the review; an earlier commit of it would break that proof."""
    path = f".project/{relative}"
    if (run_git(coordinator, "cat-file", "-e", f"HEAD:{path}").returncode == 0
            or git_output(coordinator, "diff", "--cached", "--name-only", "--", path)):
        raise MemberRebaseError("review-committed", f"{path} must stay uncommitted and unstaged until the adoption "
                                "commit records it; restore it from HEAD to an untracked file")


def _resolve_member_rebase(coordinator: Path, path: Path, journal: Dict[str, object], ruling: str) -> None:
    """Commit the reviewed resolution on the replay branch and make the adoption publishable."""
    if not isinstance(ruling, str) or not ruling.strip():
        raise MemberRebaseError("ruling-required", "an explicit owner --resolution-ruling is required")
    candidate = _member_resolution_candidate(journal)
    if candidate["markers"]:
        raise MemberRebaseError("resolution-unresolved", "conflict markers remain in "
                                + ", ".join(candidate["markers"]))
    relative = member_rebase_review_path(str(journal["member"]), str(journal["old_tip"]))
    review = coordinator / ".project" / relative
    if review.is_symlink() or not review.is_file() or review.resolve() != review.absolute():
        raise MemberRebaseError("review-required", f"write the passing resolution review to .project/{relative}")
    _require_member_review_uncommitted(coordinator, relative)
    if _member_review_problem(review, str(candidate["tree"])):
        raise MemberRebaseError("review-mismatch", candidate["review_contract"])
    raw = review.read_bytes()
    checkout, destination = Path(str(journal["checkout"])), Path(str(journal["replay_worktree"]))
    replay_tip, paths = str(journal["new_tip"]), list(candidate["paths"])
    commit = candidate["commit"]
    if commit is None and candidate["changed_paths"]:
        # Build the commit without running member hooks, then move only the replay branch.
        changed = sorted(uncommitted_paths(destination))
        git_output(destination, "add", "-A", "--", *changed)
        tree = git_output(destination, "write-tree")
        if tree != candidate["tree"]:
            raise MemberRebaseError("review-mismatch", "the replay worktree changed after the review; review again")
        made = run_git(destination, "commit-tree", tree, "-p", replay_tip, "-F", "-",
                       input=_member_resolution_message(journal, candidate["changed_paths"]))
        if made.returncode != 0:
            raise MemberRebaseError("resolution-failed", (made.stderr or made.stdout).strip())
        commit = made.stdout.strip()
        git_output(destination, "update-ref", f"refs/heads/{journal['replay_branch']}", commit, replay_tip)
        if uncommitted_paths(destination):
            raise MemberRebaseError("resolution-failed", "the replay worktree does not match the resolution commit")
    resolution = {
        "conflicts": journal["conflicts"], "paths": paths, "commit": commit, "tree": candidate["tree"],
        "review": {"path": relative, "sha256": hashlib.sha256(raw).hexdigest()}, "ruling": ruling,
    }
    new_tip = str(commit or replay_tip)
    try:
        commits = _member_adoption_commits(checkout, str(journal["old_base"]), str(journal["old_tip"]),
                                           str(journal["onto"]), new_tip, resolution)
    except IsolationError as error:
        raise MemberRebaseError("proof-failed", str(error)) from error
    if commits != journal["commits"]:
        raise MemberRebaseError("proof-failed", "the resolved replay changed the proven commit map")
    journal["resolution"], journal["new_tip"], journal["stage"] = resolution, new_tip, "replayed"
    _write_member_rebase_journal(path, journal)
    _remove_worktree(checkout, destination, False)
    with contextlib.suppress(OSError):
        destination.parent.rmdir()  # only when empty


def adopt_member_rebase(
    coordinator: Path, member: str, onto: str, ruling: str, resolve_conflicts: bool = False,
    resolution_ruling: Optional[str] = None, *, require_absent_remote: bool = False,
) -> Dict[str, object]:
    """Apply, or resume, an owner-ruled rebase of a locked member's bound branch onto `onto`.

    Every precondition and a simulated replay run before the journal. The
    journal precedes every member mutation: before publication an interruption
    rolls back; from publication on, a rerun with the same arguments rolls forward.
    With `resolve_conflicts`, a conflicting replay stops at `awaiting-resolution`
    with its replay worktree; a rerun with `resolution_ruling` commits the
    reviewed resolution and continues to publication.
    """
    coordinator = require_directory(coordinator, "coordinator")
    path = _member_rebase_journal_path(coordinator, member)
    # Refusals are read-only, including conflict/empty/range checks. Do not
    # create even the landing lock or fetch into the member before they pass.
    if not os.path.lexists(path):
        if resolution_ruling is not None:
            raise MemberRebaseError("arguments", "--resolution-ruling needs an adoption awaiting its resolution")
        preview_member_rebase(coordinator, member, onto, ruling, resolve_conflicts)
        # Admission of a new adoption only: resuming a journaled one reuses the lens event it admitted.
        project = coordinator / ".project"
        if _common.lens_enforced_for(project, "rebase"):
            requirement = _common.lens_requirement(
                _state_log_events(project), "rebase", _common.lens_scope_member(member, onto))
            if requirement:
                raise MemberRebaseError("lens-required", requirement)
    with _member_landing_lock(coordinator):
        if os.path.lexists(path):
            journal = _read_member_rebase_journal(path)
            _validate_member_rebase_journal(coordinator, member, journal)
            if (journal["onto"], journal["ruling"]) != (onto, ruling):
                raise MemberRebaseError("journal-pending", f"member {member} has a pending adoption onto "
                                        f"{journal['onto']}; rerun with its recorded --onto and --ruling, or --abort")
            absent_only = journal.get("require_absent_remote", False)
            if require_absent_remote and not absent_only:
                raise MemberRebaseError("lease-mismatch", "pending member adoption did not require an absent ref")
            if absent_only and journal["stage"] == "prepared":
                raise MemberRebaseError("journal-pending", "abort the interrupted absent-only preparation, "
                                        "then preview again before a new --require-absent-remote apply")
            if journal["stage"] == "awaiting-resolution":
                if resolution_ruling is None:
                    return _member_resolution_candidate(journal)
                _resolve_member_rebase(coordinator, path, journal, resolution_ruling)
            if journal["stage"] != "prepared":
                return _finish_member_rebase(coordinator, path, journal)
            _rollback_member_rebase(path, journal)
        if resolution_ruling is not None:
            raise MemberRebaseError("arguments", "--resolution-ruling needs an adoption awaiting its resolution")
        plan = _member_rebase_plan(coordinator, member, onto, ruling, resolve_conflicts)
        if require_absent_remote and plan["remote_before"] is not None:
            raise MemberRebaseError("lease-mismatch", f"origin/{plan['branch']} is not absent; preview again")
        checkout = Path(str(plan["checkout"]))
        journal = {"schema": MEMBER_REBASE_JOURNAL_SCHEMA, "stage": "prepared", "produced_commits": [],
                   "conflicts": [], "resolution": None, "require_absent_remote": require_absent_remote, **plan}
        _write_member_rebase_journal(path, journal)
        try:
            _fetch_into(checkout, str(plan["default_branch"]), None)
            fetched = _optional_sha(checkout, f"refs/remotes/origin/{plan['default_branch']}")
            if fetched != onto:
                raise MemberRebaseError("onto-mismatch", f"freshly fetched origin/{plan['default_branch']} is {fetched}, "
                                        "not --onto; preview again")
            _require_onto(checkout, plan)
            _replay_member_rebase(journal)
        except BaseException:
            # A failed cleanup must remain visible, with the journal retained.
            _rollback_member_rebase(path, journal)
            raise
        if journal["conflicts"]:
            journal["stage"] = "awaiting-resolution"
            _write_member_rebase_journal(path, journal)
            return _member_resolution_candidate(journal)
        journal["stage"] = "replayed"
        _write_member_rebase_journal(path, journal)
        return _finish_member_rebase(coordinator, path, journal)


def abort_member_rebase(coordinator: Path, member: str) -> Dict[str, object]:
    """Roll back an interrupted adoption that has not been published."""
    coordinator = require_directory(coordinator, "coordinator")
    path = _member_rebase_journal_path(coordinator, member)
    if not os.path.lexists(path):
        return {"verdict": "none", "member": member}
    with _member_landing_lock(coordinator):
        if not os.path.lexists(path):
            return {"verdict": "none", "member": member}
        journal = _read_member_rebase_journal(path)
        _validate_member_rebase_journal(coordinator, member, journal)
        # An absent-only replay records publishing intent before sending a push,
        # and returns to replayed only on a definite result that did not create the ref.
        absent_only_unpublished = journal["stage"] == "replayed" and journal.get("require_absent_remote")
        published = journal["stage"] not in {"prepared", "replayed", "awaiting-resolution"} or (
            not absent_only_unpublished and journal.get("new_tip")
            and _remote_ref(Path(str(journal["checkout"])), f"refs/heads/{journal['branch']}") == journal["new_tip"])
        if published:
            raise MemberRebaseError("published", "publication may have occurred; preserve the journal, replay and "
                                    "retained lineage, then resume the recorded adoption or resolve source drift with the owner")
        _rollback_member_rebase(path, journal)
        return {"verdict": "aborted", "member": member, "old_tip": journal["old_tip"], "onto": journal["onto"]}


# --- owner-ruled member port adoption ----------------------------------------
# When a member's default branch was restructured (renames, splits, a codemod)
# so that no exact replay exists, the owner may rule one port merge commit
# with parents [bound tip, default-branch commit], built outside the pipeline.
# The bound history stays on its first parent, so every recorded landing still
# proves. A passing review bound to the port's tree and the owner ruling admit
# it; the adoption only moves the local bound branch, and close-members later
# advances the member PR by fast-forward.
MEMBER_PORT_SCHEMA = "gsd-path/member-port-adoption/v1"
MEMBER_PORT_RECEIPT = "build/member-port-adoption.json"
MEMBER_PORT_PATH = ".project/" + MEMBER_PORT_RECEIPT
MEMBER_PORT_REVIEW_DIR = "build/member-port-review"
MEMBER_PORT_SUBJECT_PREFIX = "chore: adopt port merge for member "
MEMBER_PORT_KEYS = frozenset({"member", "branch", "default_branch", "old_tip", "onto", "port", "tree",
                              "review", "ruling"})


def member_port_review_path(member: str, port: str) -> str:
    """The port review's path relative to the live or archived project root."""
    return f"{MEMBER_PORT_REVIEW_DIR}/{member}-{port[:12]}.md"


def _member_port_parents(checkout: Path, port: str, env: Optional[Dict[str, str]] = None) -> list[str]:
    shown = _git_in(checkout, env, "rev-list", "--parents", "-n", "1", port)
    if shown.returncode != 0:
        raise MemberRebaseError("port-missing", f"port commit {port} is not present in {checkout}")
    return shown.stdout.split()[1:]


def _member_port_message(adoption: Dict[str, object], digest: str) -> str:
    return (f"{MEMBER_PORT_SUBJECT_PREFIX}{adoption['member']} onto {str(adoption['onto'])[:12]}\n\n"
            f"Member: {adoption['member']}\nBranch: {adoption['branch']}\n"
            f"Old-Tip: {adoption['old_tip']}\nOnto: {adoption['onto']}\n"
            f"Port: {adoption['port']}\nPort-Tree: {adoption['tree']}\n"
            f"Receipt: {MEMBER_PORT_PATH}\nReceipt-SHA256: {digest}\n"
            f"Port-Review: .project/{adoption['review']['path']}\n")


def _validate_member_port(coordinator: Path, raw: bytes, lock_raw: bytes) -> Dict[str, object]:
    """Recompute every port adoption from Git against the member lock."""
    try:
        receipt = json.loads(raw)
        adoptions = receipt["adoptions"]
        if set(receipt) != {"schema", "adoptions"} or receipt["schema"] != MEMBER_PORT_SCHEMA:
            raise ValueError("unknown receipt schema")
        if not isinstance(adoptions, list) or not adoptions:
            raise ValueError("no adoptions")
    except (ValueError, KeyError, TypeError) as error:
        raise IsolationError(f"unreadable member port receipt: {error}") from error
    locked = {entry["name"]: entry for entry in _member_rebase_lock_entries(lock_raw)} if lock_raw else {}
    previous: Dict[str, str] = {}
    for adoption in adoptions:
        if not isinstance(adoption, dict) or set(adoption) != MEMBER_PORT_KEYS:
            raise IsolationError("member port adoption has unexpected fields")
        member = adoption["member"]
        entry = locked.get(member)
        if entry is None or adoption["branch"] != entry["branch"]:
            raise IsolationError(f"member port adoption names an unlocked member or branch: {member!r}")
        for key in ("old_tip", "onto", "port", "tree"):
            require_full_sha(adoption[key])
        review = adoption["review"]
        if (not isinstance(review, dict) or set(review) != {"path", "sha256"}
                or review["path"] != member_port_review_path(member, adoption["port"])
                or not re.fullmatch(r"[0-9a-f]{64}", str(review["sha256"]))):
            raise IsolationError("member port adoption has an invalid review binding")
        if not isinstance(adoption["ruling"], str) or not adoption["ruling"].strip():
            raise IsolationError("member port adoption has no owner ruling")
        checkout, _ = member_checkout(coordinator, member)
        if (_member_port_parents(checkout, adoption["port"]) != [adoption["old_tip"], adoption["onto"]]
                or git_output(checkout, "rev-parse", adoption["port"] + "^{tree}") != adoption["tree"]):
            raise IsolationError(f"member {member} port {adoption['port'][:12]} does not match its receipt")
        if run_git(checkout, "merge-base", "--is-ancestor", entry["base"], adoption["onto"]).returncode:
            raise IsolationError(f"member {member} port onto does not descend from the locked base")
        if member in previous and run_git(checkout, "merge-base", "--is-ancestor", previous[member],
                                          adoption["old_tip"]).returncode:
            raise IsolationError(f"member {member} port does not continue its previous port")
        previous[member] = adoption["port"]
    return receipt


def _member_port_receipt(coordinator: Path, project_root: Path) -> Optional[Dict[str, object]]:
    """The validated, committed port receipt of a live or archived project root; None without one."""
    path = project_root / MEMBER_PORT_RECEIPT
    if not os.path.lexists(path):
        return None
    if path.is_symlink() or not path.is_file():
        raise IsolationError("member port receipt is not a regular file")
    raw = path.read_bytes()
    lock = project_root / "build" / "members.json"
    lock_raw = lock.read_bytes() if lock.is_file() and not lock.is_symlink() else b""
    key = ("member-port", str(coordinator), hashlib.sha256(raw).hexdigest(), hashlib.sha256(lock_raw).hexdigest())
    receipt = _memoized(key, lambda: _validate_member_port(coordinator, raw, lock_raw))
    relative = path.relative_to(coordinator).as_posix()
    committed = run_git(coordinator, "show", f"HEAD:{relative}")
    if committed.returncode and project_root != coordinator / ".project":
        # During archive preparation the exact committed live receipt is moved.
        committed = run_git(coordinator, "show", f"HEAD:{MEMBER_PORT_PATH}")
    try:
        matches = not committed.returncode and json.loads(committed.stdout) == receipt
    except ValueError:
        matches = False
    if not matches:
        raise IsolationError("member port receipt differs from its committed owner adoption record")
    for adoption in receipt["adoptions"]:
        problem = _member_review_problem(project_root / adoption["review"]["path"], adoption["tree"],
                                         adoption["review"]["sha256"], single_verdict=True)
        if problem:
            raise IsolationError(f"member port review {adoption['review']['path']} {problem}")
    source = _retained_squash_source(coordinator, project_root, MEMBER_PORT_RECEIPT, receipt)
    _memoized(("member-port-record", str(coordinator), current_sha(coordinator), source,
               hashlib.sha256(raw).hexdigest()),
              lambda: _prove_member_port_record(coordinator, receipt, source))
    return receipt


def _prove_member_port_record(
    coordinator: Path, receipt: Dict[str, object], source: Optional[str] = None
) -> None:
    """The receipt, its ruling included, was written by the helper's own adoption commit."""
    digest = _member_rebase_digest(receipt)
    last = receipt["adoptions"][-1]
    for sha in _adoption_record_commits(coordinator, MEMBER_PORT_PATH, source):
        shown = run_git(coordinator, "show", f"{sha}:{MEMBER_PORT_PATH}")
        try:
            matches = not shown.returncode and json.loads(shown.stdout) == receipt
        except ValueError:
            matches = False
        if not matches:
            continue
        parent, error = _single_parent(coordinator, sha)
        paths = set(git_output(coordinator, "diff-tree", "--no-commit-id", "--name-only", "-r", sha).splitlines())
        if (error or parent is None or paths != {MEMBER_PORT_PATH, ".project/" + last["review"]["path"]}
                or git_text(coordinator, "show", "-s", "--format=%B", sha).strip()
                != _member_port_message(last, digest).strip()):
            raise IsolationError("member port receipt has no canonical owner adoption commit")
        return
    raise IsolationError("member port receipt has no recorded owner adoption commit")


def validate_member_port(repo: Path, project_dir: str = ".project") -> Optional[Dict[str, object]]:
    """Validate a milestone's member port receipt; None when the milestone has none."""
    repo = Path(repo)
    receipt = _member_port_receipt(repo, repo / project_dir)
    if receipt is None:
        return None
    latest = {item["member"]: item for item in receipt["adoptions"]}
    for member, item in latest.items():
        checkout, _ = member_checkout(repo, member)
        tip = _optional_sha(checkout, f"refs/heads/{item['branch']}")
        if tip is not None and item["port"] not in git_output(
                checkout, "rev-list", "--first-parent", tip).split():
            raise IsolationError(f"member {member} bound branch does not keep its adopted port on its first parent")
        if tip is None and project_dir == ".project":
            raise IsolationError(f"member {member} adopted bound branch is missing")
    return {"schema": MEMBER_PORT_SCHEMA, "status": "verified",
            "adoptions": [{key: item[key] for key in ("member", "old_tip", "onto", "port")}
                          for item in receipt["adoptions"]]}


def member_port_merges(coordinator: Path, project_dir: str, member: str) -> Dict[str, list[str]]:
    """Each adopted port commit of `member` mapped to its recorded parents."""
    receipt = _member_port_receipt(coordinator, coordinator / project_dir)
    return {item["port"]: [item["old_tip"], item["onto"]] for item in (receipt or {}).get("adoptions", [])
            if item["member"] == member}


def require_member_port_head(coordinator: Path, project_dir: str, member: str, head: str) -> None:
    """A reviewed member head must keep the latest adopted port on its first parent."""
    ports = list(member_port_merges(coordinator, project_dir, member))
    if ports:
        checkout, _ = member_checkout(coordinator, member)
        if ports[-1] not in git_output(checkout, "rev-list", "--first-parent", head).split():
            raise IsolationError(f"member {member} reviewed head does not keep its adopted port")


def member_landing_range(repo: Path, base: str, tip: str, ports: Mapping[str, Sequence[str]]) -> tuple:
    """`base..tip` on the first parent: (single-parent commits, adopted port merges), both in order.

    A two-parent commit is allowed only when it is an adopted port whose
    recorded parents are exactly the previous commit and its default-branch side.
    """
    if base == tip:
        return [], []
    if run_git(repo, "merge-base", "--is-ancestor", base, tip).returncode != 0:
        raise IsolationError(f"{tip[:12]} does not descend from {base[:12]}")
    previous, commits, merges = base, [], []
    for row in git_output(repo, "rev-list", "--first-parent", "--reverse", "--parents", f"{base}..{tip}").splitlines():
        fields = row.split()
        if len(fields) == 2 and fields[1] == previous:
            commits.append(fields[0])
        elif len(fields) == 3 and list(ports.get(fields[0], ())) == fields[1:] and fields[1] == previous:
            merges.append(fields[0])
        else:
            raise IsolationError("member branch history between the published and reviewed heads has a commit "
                                 "that is neither a single-parent commit nor an adopted port merge")
        previous = fields[0]
    if previous != tip:
        raise IsolationError("member branch history does not lead from its published head to its tip")
    return commits, merges


def _member_port_candidate(
    coordinator: Path, plan: Dict[str, object], port: str, source: Optional[str], env: Optional[Dict[str, str]],
    previous: Sequence[Dict[str, object]] = (),
) -> Dict[str, object]:
    """Bring `port` into the member (objects only) and prove its shape, onto, tree, and review."""
    checkout, member = Path(str(plan["checkout"])), str(plan["member"])
    default, old_tip, old_base = str(plan["default_branch"]), str(plan["old_tip"]), str(plan["old_base"])
    if _git_in(checkout, env, "cat-file", "-e", port + "^{commit}").returncode != 0:
        if source is None:
            raise MemberRebaseError("port-missing", f"port commit {port} is not in {checkout}; pass --source <clone>")
        fetched = _git_in(checkout, env, "-c", "gc.auto=0", "-c", "maintenance.auto=false", "fetch", "--quiet",
                          "--no-tags", "--no-recurse-submodules", "--no-write-fetch-head", "--refmap=",
                          source, port)
        if fetched.returncode != 0 or _git_in(checkout, env, "cat-file", "-e", port + "^{commit}").returncode:
            raise MemberRebaseError("port-missing", (fetched.stderr or fetched.stdout).strip()
                                    or f"cannot fetch {port} from {source}")
    try:
        # Only recorded ports may already sit in the bound history (an interrupted one must finish first).
        member_landing_range(checkout, old_base, old_tip, {
            str(item["port"]): [str(item["old_tip"]), str(item["onto"])] for item in previous})
    except IsolationError as error:
        raise MemberRebaseError("history-unrecorded-merge", str(error)) from error
    parents = _member_port_parents(checkout, port, env)
    if len(parents) != 2 or parents[0] != old_tip:
        raise MemberRebaseError("port-parents", f"port {port[:12]} must be a merge with parents [{old_tip}, "
                                f"<origin/{default} commit>], got {parents}")
    onto = parents[1]
    live = plan.get("live_default")
    if not isinstance(live, str):
        raise MemberRebaseError("remote-unavailable", f"cannot read the live origin/{default}")
    if _git_in(checkout, env, "cat-file", "-e", live + "^{commit}").returncode != 0:
        _fetch_into(checkout, default, env)
    if _git_in(checkout, env, "merge-base", "--is-ancestor", onto, live).returncode != 0:
        raise MemberRebaseError("onto-not-default", f"the port's second parent {onto} is not on origin/{default}")
    if onto == old_base or _git_in(checkout, env, "merge-base", "--is-ancestor", old_base, onto).returncode:
        raise MemberRebaseError("onto-not-descendant", f"{onto} must move past the locked base {old_base}")
    if _git_in(checkout, env, "merge-base", "--is-ancestor", old_tip, onto).returncode == 0:
        raise MemberRebaseError("already-integrated", f"origin/{default} already contains {old_tip}")
    message = _git_in(checkout, env, "-c", "i18n.logOutputEncoding=UTF-8", "show", "-s", "--format=%B", port)
    if message.returncode or _common.TOOL_ATTRIBUTION_RE.search(message.stdout):
        raise MemberRebaseError("metadata", f"port {port[:12]} has prohibited attribution or no readable message")
    tree = _git_in(checkout, env, "rev-parse", port + "^{tree}").stdout.strip()
    changed = _git_in(checkout, env, "diff", "-z", "--name-only", "--no-renames", "--diff-filter=AMT", onto, port)
    markers = []
    for path in filter(None, changed.stdout.split("\0")):
        blob = subprocess.run(_common.git_command(checkout, "cat-file", "blob", f"{port}:{path}"),
                              capture_output=True, env=env, check=False)
        if blob.returncode == 0 and CONFLICT_MARKER_RE.search(blob.stdout):
            markers.append(path)
    if changed.returncode or markers:
        raise MemberRebaseError("port-unresolved", "port has conflict markers in: " + ", ".join(markers))
    _require_member_rebase_product_history(checkout, plan, [port], env)
    relative = member_port_review_path(member, port)
    problem = _member_review_problem(coordinator / ".project" / relative, tree, single_verdict=True)
    # In a chain, the previous port's onto starts the delta it replaces.
    start = previous[-1]["onto"] if previous else old_base
    return {"onto": onto, "tree": tree, "review": relative, "review_problem": problem,
            "milestone_diff": f"{onto}..{port}", "replaced_diff": f"{start}..{old_tip}"}


def _committed_member_ports(coordinator: Path) -> list:
    """The adoptions of the receipt committed at HEAD, proven; a written but uncommitted receipt is ignored."""
    shown = run_git(coordinator, "show", f"HEAD:{MEMBER_PORT_PATH}")
    if shown.returncode != 0:
        return []
    lock = run_git(coordinator, "show", f"HEAD:{_members_module().LOCK_PATH}")
    receipt = _validate_member_port(coordinator, shown.stdout.encode("utf-8"),
                                    lock.stdout.encode("utf-8") if lock.returncode == 0 else b"")
    _prove_member_port_record(coordinator, receipt)
    for adoption in receipt["adoptions"]:
        problem = _member_review_problem(coordinator / ".project" / adoption["review"]["path"], adoption["tree"],
                                         adoption["review"]["sha256"], single_verdict=True)
        if problem:
            raise MemberRebaseError("review-mismatch", f"recorded port review {adoption['review']['path']} {problem}")
    return list(receipt["adoptions"])


def _member_port_report(plan: Dict[str, object], port: str, candidate: Dict[str, object]) -> Dict[str, object]:
    return {
        "member": plan["member"], "branch": plan["branch"], "default_branch": plan["default_branch"],
        "old_base": plan["old_base"], "old_tip": plan["old_tip"], "onto": candidate["onto"], "port": port,
        "tree": candidate["tree"], "review": ".project/" + str(candidate["review"]),
        "review_problem": candidate["review_problem"], "milestone_diff": candidate["milestone_diff"],
        "replaced_diff": candidate["replaced_diff"], "receipt": MEMBER_PORT_PATH,
        "lens_scope": _common.lens_scope_member(str(plan["member"]), str(candidate["onto"])),
        "pending_close": plan["close"],
    }


def adopt_member_port(
    coordinator: Path, member: str, port: str, ruling: str, source: Optional[str] = None, dry_run: bool = False,
) -> Dict[str, object]:
    """Adopt one owner-ruled port merge as the tip of a locked member's bound branch.

    Read-only checks run first (a dry run stops there, with objects in a
    disposable store). Apply moves only the local bound branch, by
    compare-and-swap, and records the receipt and the review in one
    `.project/`-only coordinator commit; nothing is pushed. A rerun after an
    interruption resumes from the bound branch already at the port.
    """
    coordinator = require_directory(coordinator, "coordinator")
    if not isinstance(port, str) or not re.fullmatch(r"[0-9a-f]{40}", port):
        raise MemberRebaseError("invalid-port", "--port must be the full 40-character SHA of the port merge")
    if source is not None and Path(source).exists():
        source = str(Path(source).resolve())  # git runs in the member checkout
    adoptions = _committed_member_ports(coordinator)
    done = next((item for item in adoptions if item["member"] == member and item["port"] == port), None)
    if done is not None:
        return {"verdict": "adopted", "status": "already-recorded", **{key: done[key] for key in (
            "member", "branch", "old_tip", "onto", "port", "tree")}, "receipt": MEMBER_PORT_PATH}
    plan = _member_rebase_plan(coordinator, member, None, ruling, port=port)
    checkout = Path(str(plan["checkout"]))
    previous = [item for item in adoptions if item["member"] == member]
    with _disposable_objects(checkout) as env:
        candidate = _member_port_candidate(coordinator, plan, port, source, env, previous)
    report = _member_port_report(plan, port, candidate)
    if dry_run:
        return {**report, "status": "preview", "verdict": "needs-review" if candidate["review_problem"] else "ready",
                "effects": [
                    f"review the milestone delta {candidate['milestone_diff']} against {candidate['replaced_diff']} "
                    f"and write the passing review at {report['review']} with `Resolution-Tree: {candidate['tree']}`",
                    f"advance local {plan['branch']} from {plan['old_tip']} to {port} by compare-and-swap",
                    f"append {MEMBER_PORT_PATH} and commit it with the review as one .project/-only commit",
                    "push nothing: close-members advances the member PR by fast-forward after fresh final review",
                ]}
    if candidate["review_problem"]:
        raise MemberRebaseError("review-required", f"port review {report['review']} {candidate['review_problem']}")
    project = coordinator / ".project"
    if _common.lens_enforced_for(project, "rebase"):
        requirement = _common.lens_requirement(_state_log_events(project), "rebase", report["lens_scope"])
        if requirement:
            raise MemberRebaseError("lens-required", requirement)
    if run_git(coordinator, "cat-file", "-e", f"HEAD:.project/{candidate['review']}").returncode == 0:
        # The adoption commit itself adds the review (a failed commit may leave it staged).
        raise MemberRebaseError("review-committed", f".project/{candidate['review']} must not be committed before "
                                "the adoption commit records it")
    with _member_landing_lock(coordinator):
        # Another adoption may have committed while this one waited for the lock.
        adoptions = _committed_member_ports(coordinator)
        done = next((item for item in adoptions if item["member"] == member and item["port"] == port), None)
        if done is not None:
            return {"verdict": "adopted", "status": "already-recorded", **{key: done[key] for key in (
                "member", "branch", "old_tip", "onto", "port", "tree")}, "receipt": MEMBER_PORT_PATH}
        plan = _member_rebase_plan(coordinator, member, None, ruling, port=port)
        previous = [item for item in adoptions if item["member"] == member]
        candidate = _member_port_candidate(coordinator, plan, port, source, None, previous)
        if candidate["review_problem"]:
            raise MemberRebaseError("review-required", f"port review {candidate['review_problem']}")
        review_path = coordinator / ".project" / str(candidate["review"])
        adoption = {
            "member": member, "branch": plan["branch"], "default_branch": plan["default_branch"],
            "old_tip": plan["old_tip"], "onto": candidate["onto"], "port": port, "tree": candidate["tree"],
            "review": {"path": candidate["review"], "sha256": hashlib.sha256(review_path.read_bytes()).hexdigest()},
            "ruling": ruling,
        }
        adoptions = [*adoptions, adoption]
        record = {"schema": MEMBER_PORT_SCHEMA, "adoptions": adoptions}
        text = json.dumps(record, indent=2, ensure_ascii=False) + "\n"
        lock = coordinator / _members_module().LOCK_PATH
        _validate_member_port(coordinator, text.encode("utf-8"), lock.read_bytes())
        _advance_member_bound({"checkout": str(checkout), "branch": plan["branch"], "old_tip": plan["old_tip"],
                               "new_tip": port, "onto": candidate["onto"]})
        _common.atomic_write(coordinator / MEMBER_PORT_PATH, text)
        paths = [MEMBER_PORT_PATH, ".project/" + str(candidate["review"])]
        git_output(coordinator, "add", "--", *paths)
        committed = run_git(coordinator, "commit", "-q", "--only", "-F", "-", "--", *paths,
                            input=_member_port_message(adoption, _member_rebase_digest(record)))
        if committed.returncode != 0:
            raise MemberRebaseError("record-failed", (committed.stderr or committed.stdout).strip()
                                    or "coordinator commit failed")
    validate_member_port(coordinator)
    return {**report, "verdict": "adopted", "review_problem": None, "coordinator_commit": current_sha(coordinator),
            "published": None}


def _mergeability_paths(output: str) -> list[str]:
    """Conflicted paths from `git merge-tree --write-tree --name-only` output."""
    paths = []
    for line in output.split("\n")[1:]:
        if not line:
            break
        paths.append(line)
    return sorted(set(paths))


def _member_mergeability_row(checkout: Path, member: str, branch: str, default: str) -> Dict[str, object]:
    row: Dict[str, object] = {"member": member, "branch": branch, "default_branch": default}
    tip = run_git(checkout, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}").stdout.strip()
    listed = run_git(checkout, "ls-remote", "origin", f"refs/heads/{default}")
    live = [line.split("\t")[0] for line in listed.stdout.splitlines()
            if line.split("\t")[-1] == f"refs/heads/{default}"]
    row.update({"tip": tip or None, "default": live[0] if len(live) == 1 else None})
    if not tip or listed.returncode != 0 or len(live) != 1:
        row["status"] = "unavailable"
        row["detail"] = (f"missing local {branch}" if not tip
                         else (listed.stderr or "").strip() or f"origin has no single {default}")
        return row
    objects = run_git(checkout, "rev-parse", "--path-format=absolute", "--git-path", "objects").stdout.strip()
    environment = os.environ.copy()
    environment["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = os.pathsep.join(
        [objects] + ([environment["GIT_ALTERNATE_OBJECT_DIRECTORIES"]]
                     if environment.get("GIT_ALTERNATE_OBJECT_DIRECTORIES") else []))
    with tempfile.TemporaryDirectory(prefix="member-mergeability-") as temporary:
        # Objects only: no ref, FETCH_HEAD, index, or worktree of the member changes.
        environment["GIT_OBJECT_DIRECTORY"] = temporary

        def git(*arguments: str) -> subprocess.CompletedProcess:
            return subprocess.run(_common.git_command(checkout, *arguments), capture_output=True,
                                  encoding="utf-8", errors="replace", env=environment, check=False)

        if git("cat-file", "-e", live[0] + "^{commit}").returncode != 0:
            git("-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "fetch.writeCommitGraph=false",
                "fetch", "--quiet", "--no-tags", "--no-recurse-submodules", "--no-write-fetch-head",
                "--no-prune", "--refmap=", "origin", f"refs/heads/{default}")
            if git("cat-file", "-e", live[0] + "^{commit}").returncode != 0:
                row.update({"status": "unavailable", "detail": f"cannot fetch origin/{default}"})
                return row
        if git("merge-base", "--is-ancestor", live[0], tip).returncode == 0:
            row["status"] = "current"
        elif git("merge-base", "--is-ancestor", tip, live[0]).returncode == 0:
            row["status"] = "integrated"
        else:
            merged = git("-c", "core.quotePath=false", "merge-tree", "--write-tree", "--name-only", tip, live[0])
            if merged.returncode == 0:
                row["status"] = "behind"
            elif merged.returncode == 1:
                row["status"], row["conflicts"] = "conflict", _mergeability_paths(merged.stdout)
            else:
                row.update({"status": "unavailable", "detail": "cannot compute the merge (Git 2.38+ is "
                            "required): " + (merged.stderr or merged.stdout).strip()})
    return row


def member_mergeability(coordinator: Path) -> Dict[str, object]:
    """Whether each locked member bound branch merges cleanly into its live default branch.

    Read-only for every repository: the default branch is fetched into a
    disposable object store. A conflict means the member's pull request or
    merge would need a resolution that no review has seen.
    """
    coordinator = require_directory(coordinator, "coordinator")
    lock_path = coordinator / ".project" / "build" / "members.json"
    if lock_path.is_symlink() or not lock_path.is_file():
        return {"verdict": "none", "members": []}
    try:
        entries = json.loads(lock_path.read_text(encoding="utf-8"))["members"]
        if not isinstance(entries, list) or any(
                not isinstance(entry, dict) or not all(isinstance(entry.get(key), str) for key in ("name", "branch"))
                for entry in entries):
            raise ValueError("invalid member lock entries")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise IsolationError(f"unreadable member lock: {error}") from error
    rows = []
    for entry in entries:
        try:
            checkout, _ = member_checkout(coordinator, entry["name"])
            default = member_default_branch(coordinator, entry["name"])
        except IsolationError as error:
            # One unreadable member must not hide another member's proven conflict.
            rows.append({"member": entry["name"], "branch": entry["branch"], "status": "unavailable",
                         "detail": str(error)})
            continue
        rows.append(_member_mergeability_row(checkout, entry["name"], entry["branch"], default))
    statuses = {row["status"] for row in rows}
    verdict = "conflict" if "conflict" in statuses else "unavailable" if "unavailable" in statuses else "clean"
    return {"verdict": verdict, "members": rows}


def attest(
    primary: Path, task_file: str, ruling: str, base: Optional[str] = None
) -> Dict[str, object]:
    """Record an owner ruling that a done task's work is already on the branch.

    The attestation is one .project/-only commit that stamps the task's landed
    state (and carries an uncommitted verify-ledger line) and names the base,
    the attested HEAD, the declared files that changed between them, the task
    Verify recorded as passing at that HEAD, and the ruling verbatim. `recover`
    reports it as `attested`, never `recovered`.
    """
    primary = require_directory(primary, "primary worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    bound = require_bound(primary)
    task_file = relative_posix(task_file)
    if not task_file.startswith(".project/tasks/"):
        raise IsolationError("task file must live under .project/tasks/")
    ruling_text = " ".join(ruling.split())
    if not ruling_text:
        raise IsolationError("--ruling must not be empty")
    pending = uncommitted_paths(primary)
    dirty = sorted(pending - BOOKKEEPING_PATHS)
    if dirty:
        raise IsolationError("primary worktree is dirty: " + ", ".join(dirty))
    head = current_sha(primary)
    task_path = primary / task_file
    task_text, task_mode = _read_task_text(task_path)
    fields, error = task_frontmatter(task_text)
    if error or fields is None:
        raise IsolationError(error or "unreadable task frontmatter")
    task_id, title = str(fields.get("id", "")), str(fields.get("title", ""))
    validate_task_id(task_id)
    if fields.get("status") != "done":
        raise IsolationError("only a done task can be attested")
    try:
        subject = attest_commit_subject(task_id, title)
    except ValueError as exc:
        raise IsolationError(str(exc)) from exc
    report = recover(primary, Path(task_file).parent)
    mine = next((task for task in report["tasks"] if task.get("task_id") == task_id), None)
    if mine is None:
        raise IsolationError(f"task recovery did not report {task_id}: {report.get('reason', '')}")
    if mine["verdict"] in LANDED_VERDICTS:
        raise IsolationError(f"task is already {mine['verdict']} at {mine['commit']}")
    reason = str(mine.get("reason", ""))
    if mine["verdict"] != "block" or not reason.startswith(
        ("done but no landing commit proves it", "done task has invalid base")
    ):
        raise IsolationError(f"task recovery is not a missing landing: {reason or mine['verdict']}")
    if mine.get("rejected"):
        raise IsolationError(
            "task has rejected landing evidence on the branch; resolve it before attesting: "
            + "; ".join(str(item.get("reason", "")) for item in mine["rejected"])
        )
    if mine.get("worktree") is not None or mine.get("task_branch") is not None:
        raise IsolationError("task retains isolation; retire it before attesting")
    recorded = str(fields.get("base", ""))
    resolved_base = require_commit(primary, base or recorded)
    if base and recorded not in {"", "null"} and not resolved_base.startswith(recorded):
        raise IsolationError("--base may only repair the recorded base, not replace it")
    if run_git(primary, "merge-base", "--is-ancestor", resolved_base, head).returncode != 0:
        raise IsolationError("base is not an ancestor of HEAD")
    _regular_blob_oid(primary, resolved_base, task_file)
    contract_error = _task_contract_error(
        git_text(primary, "show", f"{resolved_base}:{task_file}"), task_text, "task"
    )
    if contract_error:
        raise IsolationError(contract_error + "; only landing metadata and an appended log may change")
    declared, declared_error = _declared_task_paths(fields)
    if declared_error or declared is None:
        raise IsolationError(declared_error or "task files are unreadable")
    changed = _attested_changes(primary, resolved_base, head, declared)
    if not changed:
        raise IsolationError("no declared file changed between the base and HEAD; nothing to attest")
    verify = task_verify_command(task_text)
    if not verify:
        raise IsolationError("task has no ## Verify bash command")
    if not _verify_ledger_pass(primary, verify, head):
        raise IsolationError(
            f"verify ledger has no passing run of the task Verify at {head}; "
            "run it and record it with build_state.py verify-record first"
        )
    frontmatter, body = split_frontmatter(task_text)
    frontmatter = [
        f"base: {resolved_base}" if _frontmatter_key(line) == "base" else line
        for line in frontmatter
    ]
    normalized = "---\n" + "\n".join(frontmatter) + "\n---\n" + body
    stamped = _landed_task_text(normalized, resolved_base)
    if not stamped.endswith("\n"):
        stamped += "\n"
    stamped += f"- attested: {ruling_text}\n"
    task_bytes = task_text.encode("utf-8")
    index_tree = git_output(primary, "write-tree")
    commit_body = attest_commit_body(task_file, resolved_base, head, changed, verify, ruling_text)
    try:
        _replace_regular_file(task_path, stamped.encode("utf-8"), task_mode)
        # The ledger line proving Verify at HEAD travels inside the attestation.
        commit = _commit_pending(
            primary, {task_file, *(pending & {VERIFY_LEDGER_PATH})}, subject, commit_body
        )
    except BaseException as error:
        try:
            _restore_landing_state(primary, task_path, task_bytes, task_mode, index_tree)
        except IsolationError as restore_error:
            raise IsolationError(f"{error}; {restore_error}") from error
        raise
    _, proof_error = _prove_attest_commit(primary, commit, commit_body.strip(), task_file, stamped)
    if proof_error:
        # Move HEAD back and restore the index and task file; leave every other
        # worktree path (ledger, discussion records) exactly as it was.
        if current_sha(primary) != commit:
            raise IsolationError("HEAD moved after the rejected attestation commit")
        moved = run_git(primary, "update-ref", "HEAD", head, commit)
        if moved.returncode != 0:
            raise IsolationError((moved.stderr or moved.stdout).strip() or "could not restore HEAD")
        _restore_landing_state(primary, task_path, task_bytes, task_mode, index_tree)
        raise IsolationError(f"attestation proof failed: {proof_error}")
    return {
        "bound_branch": bound,
        "commit": commit,
        "base": resolved_base,
        "head": head,
        "files": changed,
        "subject": subject,
        "verdict": "attested",
    }


PATCH_REENTRY_SUBJECT = "build: start milestone"


def _state_position(text: str) -> Tuple[Optional[str], Optional[str]]:
    frontmatter = text.split("\n---", 1)[0]
    fields = {
        key: _unquote(value)
        for key, value in re.findall(r"(?m)^(phase|status):(.*)$", frontmatter)
    }
    return fields.get("phase"), fields.get("status")


def _state_log_lines(text: str) -> list[str]:
    log = text.split("\n## Log\n", 1)
    return [line for line in log[1].splitlines() if line.startswith("- ")] if len(log) == 2 else []


def _committed_ship_active(repo: Path) -> bool:
    """True when the STATE.md committed at HEAD is ship/active."""

    result = run_git(repo, "show", "HEAD:.project/STATE.md")
    if result.returncode != 0:
        return False
    return _state_position(result.stdout) == ("ship", "active")


def _patch_reentry(repo: Path) -> bool:
    """True when the working STATE.md returned to build/active through an approved patch plan.

    Its Log must extend the one committed at HEAD with `patch plan approved` and,
    after it, `build started`: the build entry that commits the patch artifacts.
    """

    committed = run_git(repo, "show", "HEAD:.project/STATE.md")
    try:
        working = (repo / ".project" / "STATE.md").read_text(encoding="utf-8")
    except OSError:
        return False
    if committed.returncode != 0 or _state_position(working) != ("build", "active"):
        return False
    before, after = _state_log_lines(committed.stdout), _state_log_lines(working)
    if after[:len(before)] != before:
        return False
    events = [line.split(" — ", 2)[-1].strip() for line in after[len(before):]]
    if "patch plan approved" not in events:
        return False
    return "build started" in events[events.index("patch plan approved") + 1:]


# Build step 7 ruling checkpoints: subject kind -> (decision lens gate, STATE ruling event label).
BUILD_RULING_SUBJECT = re.compile(r"build: record wave (\d+) cycle (\d+) (skeptic|redesign|panel|cap) ruling")
BUILD_RULING_GATES = {
    "skeptic": ("refuted", "all-refuted"),
    "redesign": ("redesign", "redesign"),
    "panel": ("panel", "panel"),
    "cap": ("cap", "cap"),
}


def _state_log_events(project: Path) -> list:
    """The Log events of a track's working STATE.md, or none when it is absent."""
    try:
        text = (project / "STATE.md").read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return []
    return _pipeline_state_module()._log_events(text)


def _build_ruling_lens_error(repo: Path, subject: str) -> Optional[str]:
    """The decision-lens refusal for a build ruling checkpoint, or None.

    The ruling being recorded is the last `wave N cycle C <label> ruling: ` event in
    the working STATE.md since the latest build recovery; its lens event precedes it.
    The lens event must follow the previous ruling of that scope and that recovery.
    """
    match = BUILD_RULING_SUBJECT.fullmatch(subject)
    if not match:
        return None
    wave, cycle, kind = int(match.group(1)), int(match.group(2)), match.group(3)
    gate, label = BUILD_RULING_GATES[kind]
    project = repo / ".project"
    if not _common.lens_enforced_for(project, gate):
        return None
    consumed = f"wave {wave} cycle {cycle} {label} ruling: "
    history = _common.milestone_log_events(_state_log_events(project))
    recovery = max((index for index, event in enumerate(history)
                    if event.startswith(_common.LENS_RECOVERY_RECORD)), default=-1)
    rulings = [index for index, event in enumerate(history) if index > recovery and event.startswith(consumed)]
    if rulings:
        history = history[: rulings[-1]]
    return _common.lens_requirement(history, gate, _common.lens_scope_wave(wave, cycle),
                                    consumed=(consumed,), after_recovery=True)


PLAN_INTENT_CHECKPOINT_SUBJECT = "build: checkpoint plan before intent corrections"


def _patch_plan_intent_checkpoint(repo: Path) -> bool:
    """True when a patch plan reopened from ship/active may checkpoint before Define.

    `plan intent corrections requested` needs a clean primary, so the unapproved
    plan artifacts must be committed first (build-recovery.md, "Plan: checkpoint
    and return to Define"). When the patch plan was reopened by a blocked final
    review, HEAD still holds the ship/active STATE. Accept only a working STATE at
    plan/active or plan/blocked whose Log extends the committed one and whose
    final plan stay opened with `patch plan reopened`.
    """

    committed = run_git(repo, "show", "HEAD:.project/STATE.md")
    try:
        working = (repo / ".project" / "STATE.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    if committed.returncode != 0:
        return False
    phase, status = _state_position(working)
    if phase != "plan" or status not in {"active", "blocked"}:
        return False
    archive = re.search(r"(?m)^archive:(.*)$", working.split("\n---", 1)[0])
    if archive and _unquote(archive.group(1)) not in {"", "null"}:
        return False  # recovery refuses a prepared archive; commit nothing for it
    before, after = _state_log_lines(committed.stdout), _state_log_lines(working)
    if after[:len(before)] != before:
        return False
    events: List[Tuple[str, str]] = []
    for line in after[len(before):]:
        match = re.fullmatch(r"- \d{4}-\d{2}-\d{2} — (\S+) — (.+)", line)
        if match:
            events.append((match.group(1), match.group(2)))
    stay, reopened = 0, False
    for event_phase, event in reversed(events):
        if event_phase != "plan":
            break
        if event == "patch plan reopened":
            reopened = True
        elif not reopened and event in {"patch plan approved", "plan approved"}:
            return False  # approved since the last reopen: build recovery owns it
        stay += 1
    return reopened and events[-stay] == ("plan", "patch plan reopened")


def _patch_reentry_build_active(repo: Path) -> bool:
    """True when the worktree STATE is the sanctioned patch-re-entry build.

    A blocked final review leaves HEAD at `build: complete milestone`
    (ship/active) on purpose: the patch plan runs uncommitted and the patch
    build's own checkpoint commits the artifacts (SHIP.md). This reads the
    worktree STATE the checkpoint is about to commit and accepts only the
    documented shape: the Log ends with the build restart, the event before
    it closes the plan stay with the patch approval, and that stay opened
    with `patch plan reopened` — a resumed planner logs `patch planning
    blocked` and `planning resumed` inside the same stay (#531). A
    hand-flipped build/active during final review carries no such Log tail
    and stays refused (#429, #526).
    """

    state = repo / ".project" / "STATE.md"
    try:
        text = state.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    frontmatter = text.split("\n---", 1)[0]
    fields = {
        key: _unquote(value)
        for key, value in re.findall(r"(?m)^(phase|status):(.*)$", frontmatter)
    }
    if not (fields.get("phase") == "build" and fields.get("status") == "active"):
        return False
    events: List[Tuple[str, str]] = []
    for line in text.splitlines():
        match = re.fullmatch(r"- \d{4}-\d{2}-\d{2} — (\S+) — (.+)", line)
        if match:
            events.append((match.group(1), match.group(2)))
    # The final event must be the build restart, the event before it must
    # close the plan stay with the patch approval, and that stay must open
    # with the reopen; every plan event between them (a blocked, resumed
    # planner) stays inside the run (#531).
    if len(events) < 2 or events[-1] != ("build", "build started"):
        return False
    if events[-2] != ("plan", "patch plan approved"):
        return False
    stay = 0
    for phase, _event in reversed(events[:-1]):
        if phase != "plan":
            break
        stay += 1
    return events[-(stay + 1)] == ("plan", "patch plan reopened")


def checkpoint(
    repo: Path,
    expected_head: str,
    subject: str,
    body: str,
    allow_paths: Sequence[str],
) -> Dict[str, object]:
    """Create one allowlisted pipeline checkpoint with a canonical message."""

    repo = require_directory(repo, "primary worktree")
    if worktree_root(repo) != repo:
        raise IsolationError(f"primary is not its Git root: {repo}")
    require_bound(repo)
    expected = require_commit(repo, require_full_sha(expected_head))
    _validate_checkpoint_message(subject.strip(), body)
    allowed = [relative_posix(path).rstrip("/") for path in allow_paths]
    if not allowed or any(
        path in {"", "."}
        or not (path == ".project" or path.startswith(".project/"))
        for path in allowed
    ):
        raise IsolationError("checkpoint allow paths must stay under .project/")
    current = current_sha(repo)
    if current != expected:
        parents = git_output(repo, "show", "-s", "--format=%P", current).split()
        actual_subject = git_output(repo, "show", "-s", "--format=%s", current)
        actual_body = git_output(repo, "show", "-s", "--format=%b", current)
        paths = committed_paths_since(repo, expected) if parents == [expected] else set()
        paths_allowed = paths and all(
            any(
                path == allowed_path or path.startswith(allowed_path + "/")
                for allowed_path in allowed
            )
            for path in paths
        )
        if (
            parents == [expected]
            and actual_subject == subject.strip()
            and actual_body == body.strip()
            and paths_allowed
            and not uncommitted_paths(repo)
        ):
            return {
                "commit": current,
                "paths": sorted(paths),
                "status": "already-complete",
                "subject": subject.strip(),
            }
        raise IsolationError("primary HEAD differs from --expected-head")
    if (
        subject.strip().startswith("build:")
        and _committed_ship_active(repo)
        and not (
            subject.strip() == PATCH_REENTRY_SUBJECT
            and _patch_reentry(repo)
            and _patch_reentry_build_active(repo)
        )
        and not (
            subject.strip() == PLAN_INTENT_CHECKPOINT_SUBJECT
            and _patch_plan_intent_checkpoint(repo)
        )
    ):
        raise IsolationError(
            "STATE is ship/active: final review creates no pre-ship commit; leave its "
            "outputs uncommitted for archive_milestone.py, and send findings through "
            "the patch plan (see SHIP.md)"
        )
    lens_error = _build_ruling_lens_error(repo, subject.strip())
    if lens_error:
        raise IsolationError(lens_error)
    pending = uncommitted_paths(repo)
    forced: Set[str] = set()
    # Build only: an approval undo resets to a parent without the ledger and would drop it.
    if (
        subject.strip().startswith("build:")
        and any(
            VERIFY_LEDGER_PATH == path or VERIFY_LEDGER_PATH.startswith(path + "/")
            for path in allowed
        )
        and ignored_legacy_ledger(repo)
    ):
        try:
            _common.verify_ledger_entries(repo / VERIFY_LEDGER_PATH)
        except ValueError as error:
            raise IsolationError(str(error)) from error
        forced.add(VERIFY_LEDGER_PATH)
        pending.add(VERIFY_LEDGER_PATH)
    if not pending:
        raise IsolationError("no changes to checkpoint")
    unexpected = sorted(
        path
        for path in pending
        if not any(
            path == allowed_path or path.startswith(allowed_path + "/")
            for allowed_path in allowed
        )
    )
    if unexpected:
        raise IsolationError("unexpected paths: " + ", ".join(unexpected))
    # An unsupported entry violates only if it will exist after this
    # checkpoint commits: _commit_pending stages exactly the pending paths
    # from the worktree, so a staged or completed removal (git rm / git mv)
    # passes and the removal lands here instead of forcing a plain commit
    # (#466). A kept worktree file (rm --cached, untracked junk) would be
    # re-staged and still blocks.
    unsupported = sorted({
        path.split("/")[1]
        for path in pending
        if path.startswith(".project/")
        and path.split("/")[1] not in PROJECT_ENTRIES
        and ((repo / path).exists() or (repo / path).is_symlink())
    })
    if unsupported:
        raise IsolationError(
            "unsupported .project artifacts: " + ", ".join(unsupported)
            + "; remove them before the checkpoint"
        )
    normalized_subject = subject.strip()
    if normalized_subject.startswith("build:"):
        # Build owns fix-task additions and brief repairs, never the task
        # inventory: a deleted or renamed brief is a replan. Abandon moves
        # briefs into .project/archive/ inside the same checkpoint.
        abandon = re.fullmatch(
            r"build: abandon milestone [a-z0-9][a-z0-9-]*", normalized_subject
        )
        archived = set()
        if abandon:
            for path in pending:
                match = re.fullmatch(
                    r"\.project/archive/[^/]+/tasks/([^/]+\.md)", path
                )
                if match and (repo / path).is_file():
                    archived.add(match.group(1))
        removed = sorted(
            path
            for path in pending
            if path.startswith(".project/tasks/")
            and path.endswith(".md")
            and "/" not in path[len(".project/tasks/") :]
            and not (repo / path).is_file()
            and path.rsplit("/", 1)[1] not in archived
        )
        if removed:
            raise IsolationError(
                "build checkpoints never delete or rename task briefs: "
                + ", ".join(removed)
            )
    return {
        "commit": _commit_pending(repo, pending, normalized_subject, body, forced),
        "paths": sorted(pending),
        "status": "committed",
        "subject": normalized_subject,
    }


def _unlanded_task_commits(repo: Path, bound: str, branch: str) -> list[str]:
    """Return branch commits whose patch is not on the bound branch."""
    return [
        line[2:]
        for line in git_output(repo, "cherry", bound, branch).splitlines()
        if line.startswith("+ ")
    ]


def _require_landed_task_branch(
    primary: Path,
    bound: str,
    branch: str,
    landed_commit: Optional[str],
    task_file: Optional[str],
) -> None:
    """Refuse to delete a task branch while it still holds unlanded commits."""
    unlanded = _unlanded_task_commits(primary, bound, branch)
    if not unlanded:
        return
    if landed_commit:
        landed = require_commit(primary, require_full_sha(landed_commit))
        _require_first_parent_commit(primary, bound, landed)
        base = _landing_base(primary, landed)
        proof_error = _task_branch_proof_error(primary, branch, base, landed)
    elif task_file:
        proof_error = _failed_task_branch_proof_error(primary, branch, task_file)
    else:
        proof_error = (
            "pass --landed-commit <landing commit> or --task-file <failed task file>"
        )
    if proof_error:
        raise IsolationError(
            f"refusing to retire {branch}: {len(unlanded)} commit(s) are not landed "
            f"on {bound}: {', '.join(unlanded)}; {proof_error}; run: "
            f"python3 {Path(__file__).resolve()} recover --repo {primary}"
        )


def retire(
    primary: Path,
    worktree: Optional[Path],
    branch: Optional[str],
    force: bool,
    landed_commit: Optional[str] = None,
    task_file: Optional[str] = None,
) -> Dict[str, object]:
    primary = require_directory(primary, "primary worktree")
    bound = require_attached(primary)
    if branch == bound:
        raise IsolationError("refusing to retire the bound branch")
    expected_worktree = (
        _sidecar_path_for_branch(primary, branch) if branch else None
    )
    if worktree is None:
        if expected_worktree is None:
            raise IsolationError("retire requires --worktree or --branch")
        resolved_worktree = expected_worktree
    else:
        resolved_worktree = worktree.resolve()
        if (
            branch
            and not resolved_worktree.exists()
            and expected_worktree is not None
            and resolved_worktree != expected_worktree
        ):
            raise IsolationError("absent worktree path does not match the sidecar branch")
    if resolved_worktree == primary:
        if branch:
            raise IsolationError("refusing to retire a sidecar branch through the primary")
        return {
            "bound_branch": bound,
            "branch": None,
            "retired": False,
            "reason": "serial",
            "worktree": str(primary),
        }
    if not resolved_worktree.exists():
        branch_retired = False
        if branch:
            if branch == bound:
                raise IsolationError("refusing to delete the bound branch")
            if not (
                branch.startswith(TASK_BRANCH_PREFIX)
                or branch.startswith(VERIFY_BRANCH_PREFIX)
            ):
                raise IsolationError(f"refusing to retire unrecognized branch {branch}")
            _delete_task_authorization(primary, branch)
            existing = run_git(
                primary, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"
            )
            if existing.returncode == 0:
                deleted = run_git(primary, "branch", "-d", branch)
                if deleted.returncode != 0 and not force:
                    raise IsolationError(
                        (deleted.stderr or deleted.stdout).strip()
                        or f"could not delete {branch}"
                    )
                if deleted.returncode != 0:
                    if not branch.startswith(TASK_BRANCH_PREFIX):
                        raise IsolationError(
                            "forced branch-only retirement requires a task branch"
                        )
                    if landed_commit:
                        landed = require_commit(primary, require_full_sha(landed_commit))
                        _require_first_parent_commit(primary, bound, landed)
                        base = _landing_base(primary, landed)
                        proof_error = _task_branch_proof_error(
                            primary, branch, base, landed
                        )
                    elif task_file:
                        proof_error = _failed_task_branch_proof_error(
                            primary, branch, task_file
                        )
                    else:
                        raise IsolationError(
                            "forced branch-only task retirement requires --landed-commit or --task-file"
                        )
                    if proof_error:
                        raise IsolationError(proof_error)
                    # A half-retire can leave the missing checkout registered, which blocks -D.
                    if _registered_worktrees(primary).get(resolved_worktree) == f"refs/heads/{branch}":
                        cleared = run_git(
                            primary, "worktree", "remove", str(resolved_worktree)
                        )
                        if cleared.returncode != 0:
                            raise IsolationError(
                                (cleared.stderr or cleared.stdout).strip()
                                or "could not clear stale worktree registration"
                            )
                    deleted = run_git(primary, "branch", "-D", branch)
                    if deleted.returncode != 0:
                        raise IsolationError(
                            (deleted.stderr or deleted.stdout).strip()
                            or f"could not delete {branch}"
                        )
                branch_retired = True
        release_workspace_quietly(primary)
        return {
            "bound_branch": bound,
            "branch": branch,
            "retired": True,
            "reason": "branch-only" if branch_retired else "already-absent",
            "worktree": str(resolved_worktree),
        }
    if worktree_root(resolved_worktree) != resolved_worktree:
        raise IsolationError(f"worktree is not its Git root: {resolved_worktree}")
    if common_git_dir(primary) != common_git_dir(resolved_worktree):
        raise IsolationError("worktree belongs to another repository")
    current = require_attached(resolved_worktree)
    if current == bound:
        raise IsolationError("refusing to retire a worktree on the bound branch")
    if branch and current != branch:
        raise IsolationError(f"worktree is on {current}, expected {branch}")
    if current.startswith(TASK_BRANCH_PREFIX) or current.startswith(VERIFY_BRANCH_PREFIX):
        retire_branch = current
    else:
        raise IsolationError(f"refusing to retire unrecognized branch {current}")
    if retire_branch.startswith(TASK_BRANCH_PREFIX):
        _require_landed_task_branch(
            primary, bound, retire_branch, landed_commit, task_file
        )
    _delete_task_authorization(primary, retire_branch)
    if not force:
        dirty = git_output(
            resolved_worktree, "status", "--porcelain", "--untracked-files=all"
        )
        if dirty:
            raise IsolationError(
                "worktree is dirty; pass --force only from the retry-retirement path"
            )
    _remove_worktree(primary, resolved_worktree, force)
    deleted = run_git(primary, "branch", "-D", retire_branch)
    if deleted.returncode != 0:
        raise IsolationError(
            (deleted.stderr or deleted.stdout).strip() or f"could not delete {retire_branch}"
        )
    release_workspace_quietly(primary)
    return {
        "bound_branch": bound,
        "branch": retire_branch,
        "retired": True,
        "reason": "removed",
        "worktree": str(resolved_worktree),
    }


def settle_blocked_serial(
    primary: Path, task_id: str, base: str, attempt: int, reason: str,
) -> Dict[str, object]:
    """Record the parent's observed terminal handback, without finishing or running Verify."""
    if __package__:
        from . import pipeline_state
    else:
        import pipeline_state

    primary = require_directory(primary, "primary worktree")
    task_id = validate_task_id(task_id)
    if not reason.strip() or attempt < 1:
        raise IsolationError("supply a positive attempt and the terminal native handback's actual reason")
    ledger = _dispatch_ledger()
    try:
        if worktree_root(primary) != primary:
            raise IsolationError("settling a native serial block requires the bound primary at build/blocked")
        with ledger.acquire_lock(primary):
            state, _, _ = pipeline_state.load_state(primary)
            if state.branch != require_bound(primary) or (state.phase, state.status) != ("build", "blocked"):
                raise IsolationError("settling a native serial block requires the bound primary at build/blocked")
            return _settle_blocked_serial(primary, task_id, base, attempt, reason)
    except (ledger.DriverStop, pipeline_state.PipelineStateError) as error:
        raise IsolationError(str(error)) from error


def _settle_blocked_serial(
    primary: Path, task_id: str, base: str, attempt: int, reason: str,
) -> Dict[str, object]:
    ledger = _dispatch_ledger()
    base = require_commit(primary, require_full_sha(base))
    path = ledger.latest_attempt_path(ledger.records_root(primary), task_id)
    if path is None or ledger.attempt_number(path.parent) != attempt:
        raise IsolationError("the requested attempt is not the latest dispatch for this task")
    record = dict(ledger.load_state(path), _path=str(path))
    if (record.get("task_id"), record.get("base"), record.get("attempt")) != (task_id, base, attempt):
        raise IsolationError("dispatch record does not match the requested task, base, and attempt")
    if (record.get("native") is not True or record.get("mode") != "serial"
            or record.get("worktree") != str(primary) or record.get("task_branch") is not None
            or record.get("origin") != "dispatch" or record.get("member") or record.get("cleanup_pending")
            or record.get("contract_file")
            or any(record.get(key) is not None for key in ("command", "pid", "finished_at"))
            or os.path.lexists(path.with_name("exit.json")) or os.path.lexists(path.with_name("verify.json"))):
        raise IsolationError("dispatch record is not a native coordinator serial shell without driver or Verify evidence")
    result = {"status": "settled", "outcome": "blocked", "task_id": task_id, "base": base,
              "attempt": attempt, "reason": reason, "record": str(path)}
    if record.get("outcome") is not None:
        if record["outcome"] == "resolved" and record.get("native_blocked_at") and record.get("reason") == reason:
            return {**result, "verify_cleanup": record["verify_cleanup"]}
        raise IsolationError("attempt already has another outcome or terminal reason; preserving it")

    task_file = str(record.get("task_file"))
    if Path(task_file).parent.as_posix() != ".project/tasks" or Path(task_file).suffix != ".md":
        raise IsolationError("blocked task does not match the native serial activation")
    task_path = _real_file(primary, task_file, "serial task file")
    text, _ = _read_task_text(task_path)
    fields, _ = task_frontmatter(text)
    if (not fields or fields.get("id") != task_id or fields.get("status") != "blocked"
            or fields.get("base") != base or fields.get("repo") or not record.get("agent")
            or fields.get("agent") != record.get("agent") or fields.get("worktree") != str(primary)
            or fields.get("task_branch") != "null"):
        raise IsolationError("blocked task does not match the native serial activation")
    history_error = _serial_bookkeeping_error(primary, base, current_sha(primary))
    if history_error:
        raise IsolationError(f"cannot prove serial base: {history_error}")
    task_log_delta(git_text(primary, "show", f"{base}:{task_file}"), text)
    name = f"task-{task_id.lower()}-verify"
    sidecar = {"worktree": str(sidecar_root(primary, "verify", name)), "branch": verify_branch_name(name)}
    recorded = record.get("sidecar")
    if recorded is not None and (not isinstance(recorded, dict)
                                 or any(recorded.get(key) != value for key, value in sidecar.items())):
        raise IsolationError("recorded Verify sidecar does not match this serial task")
    # A reused name or a branch moved away and back is not the prepared sidecar.
    ref = f"refs/heads/{sidecar['branch']}"
    tip = run_git(primary, "rev-parse", "--verify", "--quiet", ref)
    if tip.returncode == 0 and (tip.stdout.strip() != base or
                                git_output(primary, "reflog", "show", "--format=%H", ref).split() != [base]):
        raise IsolationError("unused Verify sidecar HEAD changed or its creation cannot be proven; preserving it")
    cleanup = retire_unused_verify(primary, Path(sidecar["worktree"]), base, sidecar["branch"])
    # As for a retired native member isolate, the predecessor driver must not reopen
    # this attempt. "resolved" closes the ledger row; the actual result is blocked.
    ledger.update_state(record, outcome="resolved", reason=reason, native_blocked_at=ledger.now(),
                        verify_cleanup=cleanup)
    return {**result, "verify_cleanup": cleanup}


def retire_unused_verify(
    primary: Path, worktree: Path, base: str, branch: str
) -> Dict[str, object]:
    """Retire a Verify sidecar only when it is provably untouched since creation."""
    primary = require_directory(primary, "primary worktree")
    if worktree_root(primary) != primary:
        raise IsolationError(f"primary is not its Git root: {primary}")
    if not branch.startswith(VERIFY_BRANCH_PREFIX):
        raise IsolationError("unused Verify retirement requires a verify branch")
    expected = _sidecar_path_for_branch(primary, branch)
    resolved_worktree = worktree.resolve()
    if resolved_worktree != expected:
        raise IsolationError("unused Verify path differs from its branch")
    expected_base = require_commit(primary, require_full_sha(base))

    if os.path.lexists(worktree):
        if worktree.is_symlink() or not worktree.is_dir() or worktree.resolve() != worktree:
            raise IsolationError(f"unused Verify path is not an owned worktree: {worktree}")
        if worktree_root(worktree) != worktree:
            raise IsolationError(f"unused Verify path is not its Git root: {worktree}")
        if common_git_dir(primary) != common_git_dir(worktree):
            raise IsolationError("unused Verify sidecar belongs to another repository")
        if require_attached(worktree) != branch:
            raise IsolationError("unused Verify sidecar branch changed")
        if current_sha(worktree) != expected_base:
            raise IsolationError("unused Verify sidecar HEAD changed; preserving it")
        dirty = git_output(
            worktree,
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--ignored=matching",
        )
        if dirty:
            raise IsolationError("unused Verify sidecar has uncommitted files; preserving it")
    else:
        branch_head = run_git(
            primary, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"
        )
        if branch_head.returncode == 0 and branch_head.stdout.strip() != expected_base:
            raise IsolationError("unused Verify branch HEAD changed; preserving it")
        for registered_path, registered_branch in _registered_worktrees(primary).items():
            if registered_branch == f"refs/heads/{branch}" and registered_path != expected:
                raise IsolationError("unused Verify branch is checked out at another path")

    return retire(primary, expected, branch, False)


def retire_stale_verify(primary: Path, worktree: Path, branch: str) -> Dict[str, object]:
    """Retire the Verify sidecar of an earlier prepare-task only when it is proven untouched.

    The reflog of its branch is the record of its creation base. It must hold only the
    creation, at a commit of the bound branch; `retire_unused_verify` then proves the checkout.
    """
    try:
        created = git_output(primary, "reflog", "show", "--format=%H", f"refs/heads/{branch}").split()
        if len(created) != 1:
            raise IsolationError("its branch moved after its creation, or has no record of its creation")
        if run_git(primary, "merge-base", "--is-ancestor", created[0], "HEAD").returncode != 0:
            raise IsolationError("its branch is not at a commit of the bound branch")
        return retire_unused_verify(primary, worktree, created[0], branch)
    except IsolationError as error:
        raise IsolationError(f"Verify sidecar {worktree} is kept: {error}") from error


def parser() -> argparse.ArgumentParser:
    argument_parser = argparse.ArgumentParser(description=__doc__)
    subparsers = argument_parser.add_subparsers(dest="command", required=True)

    isolate_task_parser = subparsers.add_parser(
        "isolate-task", help="create or reuse a named task checkout"
    )
    isolate_task_parser.add_argument("--repo", type=Path, required=True)
    isolate_task_parser.add_argument("--base", required=True)
    isolate_task_parser.add_argument("--task-id", required=True)
    isolate_task_parser.add_argument("--round-size", type=int, required=True)

    activate_task_parser = subparsers.add_parser(
        "activate-task", help="record one helper-owned task dispatch"
    )
    activate_task_parser.add_argument("--repo", type=Path, required=True)
    activate_task_parser.add_argument("--base")
    activate_task_parser.add_argument("--task-id", required=True)
    activate_task_parser.add_argument("--agent")
    activate_task_parser.add_argument("--task-file")
    activate_task_parser.add_argument("--task-branch")
    activate_task_parser.add_argument(
        "--reauthorize", action="store_true",
        help="after a Verify failed in finish for a cause outside the product, "
             "re-record the authorization that finish cleared, for the same live "
             "copy at the same base, without re-isolating (#572). Requires --reason. "
             "Needs this attempt's saved failed Verify and marker; refused after "
             "deactivate-task and for a task that round dispatched. A product "
             "failure needs the full retry"
    )
    activate_task_parser.add_argument(
        "--reason",
        help="with --reauthorize, required: the environmental cause. It is saved in the "
             "attempt record and proves nothing; the operator is responsible for the decision"
    )

    settle_parser = subparsers.add_parser(
        "settle-blocked-serial", help="record an observed terminal native coordinator serial block without Verify"
    )
    settle_parser.add_argument("--repo", type=Path, required=True)
    settle_parser.add_argument("--task-id", required=True)
    settle_parser.add_argument("--base", required=True)
    settle_parser.add_argument("--attempt", type=int, required=True)
    settle_parser.add_argument("--reason", required=True, help="the actual terminal handback reason observed by the parent")

    isolate_member_parser = subparsers.add_parser(
        "isolate-member-task", help="create a member task sidecar at the member bound tip"
    )
    isolate_member_parser.add_argument("--repo", type=Path, required=True, help="coordinator root")
    isolate_member_parser.add_argument("--member", required=True)
    isolate_member_parser.add_argument("--task-id", required=True)

    activate_member_parser = subparsers.add_parser(
        "activate-member-task", help="record one member task dispatch in its sidecar"
    )
    activate_member_parser.add_argument("--repo", type=Path, required=True, help="coordinator root")
    activate_member_parser.add_argument("--member", required=True)
    activate_member_parser.add_argument("--task-id", required=True)
    activate_member_parser.add_argument("--agent")
    activate_member_parser.add_argument("--task-file")
    activate_member_parser.add_argument("--base")
    activate_member_parser.add_argument(
        "--reauthorize", action="store_true",
        help="re-record the authorization a failed finish cleared, for the same "
             "live copy at the same member base, without re-isolating (#461); "
             "--task-file/--base come from the recorded activation, which the "
             "live copy must match"
    )

    retire_member_parser = subparsers.add_parser(
        "retire-member-task", help="remove a member task sidecar and branch before a retry"
    )
    retire_member_parser.add_argument("--repo", type=Path, required=True, help="coordinator root")
    retire_member_parser.add_argument("--member", required=True)
    retire_member_parser.add_argument("--task-id", required=True)
    retire_member_parser.add_argument("--force", action="store_true",
                                      help="discard a rejected attempt whose Log the coordinator task holds")
    retire_member_parser.add_argument("--task-file")

    runtime_hotfix_parser = subparsers.add_parser(
        "runtime-hotfix",
        help="authorize a runtime hotfix for one active task and re-verify it (#480)",
    )
    runtime_hotfix_parser.add_argument("--repo", type=Path, required=True)
    runtime_hotfix_parser.add_argument("--task-id", required=True)
    runtime_hotfix_parser.add_argument(
        "--runtime", required=True,
        help="64-hex runtime digest printed by runtime_store.py publish, validated before recording",
    )
    runtime_hotfix_parser.add_argument(
        "--authorized-by", required=True,
        help="the authorizing ruling, recorded verbatim in the task Log receipt",
    )
    deactivate_task_parser = subparsers.add_parser(
        "deactivate-task",
        help="revoke one helper-owned task dispatch (parallel tasks only: a serial "
             "task has no task branch and no authorization to deactivate). This "
             "rejects the attempt: --reauthorize refuses it afterwards",
    )
    deactivate_task_parser.add_argument("--repo", type=Path, required=True)
    deactivate_task_parser.add_argument("--task-id", required=True)
    deactivate_task_parser.add_argument(
        "--task-branch", required=True,
        help="the parallel isolate's branch chore/task-<id>",
    )

    probe_parser = subparsers.add_parser(
        "probe-worktree",
        help="create and remove one throwaway worktree; exit 1 when the host refuses it",
    )
    probe_parser.add_argument("--repo", type=Path, required=True)

    isolate_verify_parser = subparsers.add_parser(
        "isolate-verify", help="create a named verify sidecar"
    )
    isolate_verify_parser.add_argument("--repo", type=Path, required=True)
    isolate_verify_parser.add_argument("--base", required=True)
    isolate_verify_parser.add_argument("--name", required=True)
    isolate_verify_parser.add_argument("--historical-task")
    isolate_verify_parser.add_argument("--publication-head", help="exact later bookkeeping HEAD for a late named wave-panel family (sidecar stays at --base)")

    for command, summary in (
        ("isolate-member-inspect", "create an inspection artifact sidecar and its pinned member sibling"),
        ("check-member-inspect", "prove an inspection assignment's sidecars, base, pin, and owner"),
        ("retire-member-inspect", "retire an inspection assignment's member sibling and artifact sidecar"),
        ("discard-member-inspect-output",
         "delete a reviewed, exact list of command output from an assignment's member sibling"),
    ):
        inspect_parser = subparsers.add_parser(command, help=summary)
        inspect_parser.add_argument("--repo", type=Path, required=True, help="coordinator root")
        inspect_parser.add_argument("--member", required=True)
        inspect_parser.add_argument("--name", required=True, help="artifact sidecar name of this assignment")
        retiring = command == "retire-member-inspect"
        inspect_parser.add_argument("--base", required=not retiring, help="coordinator HEAD, full SHA")
        inspect_parser.add_argument("--pin", required=not retiring, help="frozen member commit, full SHA")
        if retiring:
            inspect_parser.add_argument("--keep-artifact", action="store_true",
                                        help="retire only the member sibling; keep the artifact for collection")
        if command == "discard-member-inspect-output":
            inspect_parser.add_argument("--path", action="append", required=True, dest="paths",
                                        help="one untracked file; repeat for each, the list must be exact")
            inspect_parser.add_argument("--reason", required=True,
                                        help="why these files cannot change the child's evidence")

    land_parser = subparsers.add_parser("land", help="commit a task onto the bound branch")
    land_parser.add_argument("--repo", type=Path, required=True)
    land_parser.add_argument("--source", type=Path, required=True)
    land_parser.add_argument("--base", required=True)
    land_parser.add_argument("--task-id", required=True)
    land_parser.add_argument("--title", required=True)
    land_parser.add_argument("--task-file", required=True)
    land_parser.add_argument("--allow-path", action="append", default=[], dest="allow_paths")

    attest_parser = subparsers.add_parser(
        "attest", help="record an owner ruling that a done task's work is already on the branch"
    )
    attest_parser.add_argument("--repo", type=Path, required=True)
    attest_parser.add_argument("--task-file", required=True)
    attest_parser.add_argument("--ruling", required=True)
    attest_parser.add_argument("--base", help="full or abbreviated base SHA; defaults to the task's recorded base")

    adopt_parser = subparsers.add_parser(
        "adopt-rebase", help="record an owner ruling adopting every done task's rebased landing"
    )
    adopt_parser.add_argument("--repo", type=Path, required=True)
    adopt_parser.add_argument("--original-head", required=True, help="preserved original tip, full SHA")
    adopt_parser.add_argument("--head", required=True, help="rebased HEAD being adopted, full SHA")
    adopt_parser.add_argument("--ruling", required=True)

    member_rebase_parser = subparsers.add_parser(
        "adopt-member-rebase",
        help="owner-ruled rebase of a locked member bound branch onto its fetched default branch",
    )
    member_rebase_parser.add_argument("--repo", type=Path, required=True, help="coordinator root")
    member_rebase_parser.add_argument("--member", required=True)
    member_rebase_parser.add_argument("--onto", help="full SHA of the fetched origin/<recorded default>")
    member_rebase_parser.add_argument("--ruling", help="the owner ruling, verbatim")
    member_rebase_mode = member_rebase_parser.add_mutually_exclusive_group()
    member_rebase_mode.add_argument("--dry-run", action="store_true",
                                    help="read-only preview, including a simulated replay")
    member_rebase_mode.add_argument("--abort", action="store_true",
                                    help="roll back an interrupted adoption that is not yet published")
    member_rebase_mode.add_argument("--require-absent-remote", action="store_true",
                                    help="apply only with a lease requiring the remote bound ref to be absent")
    member_rebase_parser.add_argument(
        "--resolve-conflicts", action="store_true",
        help="replay conflicting commits favoring the member side and stop for one reviewed resolution commit")
    member_rebase_parser.add_argument(
        "--resolution-ruling", help="the owner ruling accepting the reviewed resolution, verbatim")

    member_port_parser = subparsers.add_parser(
        "adopt-member-port",
        help="owner-ruled adoption of one reviewed port merge [bound tip, default commit] on a member bound branch",
    )
    member_port_parser.add_argument("--repo", type=Path, required=True, help="coordinator root")
    member_port_parser.add_argument("--member", required=True)
    member_port_parser.add_argument("--port", required=True, help="full SHA of the port merge commit")
    member_port_parser.add_argument("--ruling", required=True, help="the owner ruling, verbatim")
    member_port_parser.add_argument("--source", help="repository path or URL to fetch the port commit from")
    member_port_parser.add_argument("--dry-run", action="store_true", help="read-only preview")

    resolution_parser = subparsers.add_parser(
        "member-rebase-resolution",
        help="read-only status of a conflicting member rebase adoption waiting for its resolution",
    )
    resolution_parser.add_argument("--repo", type=Path, required=True, help="coordinator root")
    resolution_parser.add_argument("--member", required=True)


    mergeability_parser = subparsers.add_parser(
        "member-mergeability",
        help="whether each locked member bound branch still merges cleanly into its live default branch",
    )
    mergeability_parser.add_argument("--repo", type=Path, required=True, help="coordinator root")

    recover_parser = subparsers.add_parser(
        "recover", help="prove landed task commits from git; read-only"
    )
    recover_parser.add_argument("--repo", type=Path, required=True)
    recover_parser.add_argument("--tasks-dir", type=Path, default=Path(".project/tasks"))

    check_output_parser = subparsers.add_parser(
        "check-inspect-output", help="prove an inspect sidecar changed nothing but its artifact"
    )
    check_output_parser.add_argument("--repo", type=Path, required=True)
    check_output_parser.add_argument("--worktree", type=Path, required=True)
    check_output_parser.add_argument("--branch", required=True)
    check_output_parser.add_argument("--base", required=True)
    check_output_parser.add_argument("--artifact", required=True, help="assigned track-relative artifact path")

    discard_output_parser = subparsers.add_parser(
        "discard-inspect-output", help="delete a reviewed, exact list of command output from an inspect sidecar"
    )
    discard_output_parser.add_argument("--repo", type=Path, required=True)
    discard_output_parser.add_argument("--worktree", type=Path, required=True)
    discard_output_parser.add_argument("--branch", required=True)
    discard_output_parser.add_argument("--base", required=True)
    discard_output_parser.add_argument("--path", action="append", required=True, dest="paths",
                                       help="one untracked file; repeat for each, the list must be exact")
    discard_output_parser.add_argument("--reason", required=True,
                                       help="why these files cannot change the child's evidence")

    collect_parser = subparsers.add_parser(
        "collect-artifact", help="atomically collect one verified sidecar artifact"
    )
    collect_parser.add_argument("--repo", type=Path, required=True)
    collect_parser.add_argument("--source", type=Path, required=True)
    collect_parser.add_argument("--base", required=True)
    collect_parser.add_argument("--branch", required=True)
    collect_parser.add_argument("--source-path", required=True)
    collect_parser.add_argument("--destination-path", required=True)
    collect_parser.add_argument(
        "--expected-destination",
        help="the literal base, or the recorded SHA-256 of the existing destination file "
        "(never a commit SHA)",
    )
    collect_parser.add_argument("--expected-source", help="SHA-256 recorded when the report was staged")
    collect_parser.add_argument("--publication-head", help="exact later bookkeeping HEAD for a late named wave-panel family (sidecar stays at --base)")

    stage_parser = subparsers.add_parser(
        "stage-review", help="stage a completed native review message without rewriting it"
    )
    stage_parser.add_argument("--repo", type=Path, required=True)
    stage_parser.add_argument("--source", type=Path, required=True)
    stage_parser.add_argument("--base", required=True)
    stage_parser.add_argument("--branch", required=True)
    stage_parser.add_argument("--source-path", required=True)
    stage_parser.add_argument("--transcript", type=Path, required=True)
    stage_parser.add_argument("--assignment", required=True)
    stage_parser.add_argument("--agent-id", required=True)
    stage_parser.add_argument("--model", required=True)
    stage_parser.add_argument("--message-id")
    stage_parser.add_argument("--expected-source", help="base or recorded SHA-256 before replacing a staged report")
    stage_parser.add_argument("--publication-head", help="exact later bookkeeping HEAD for a late named wave-panel family (sidecar stays at --base)")

    checkpoint_parser = subparsers.add_parser(
        "checkpoint", help="commit allowlisted pipeline bookkeeping"
    )
    checkpoint_parser.add_argument("--repo", type=Path, required=True)
    checkpoint_parser.add_argument("--expected-head", required=True)
    checkpoint_parser.add_argument("--subject", required=True)
    checkpoint_parser.add_argument("--body", required=True)
    checkpoint_parser.add_argument(
        "--allow-path", action="append", required=True, dest="allow_paths"
    )

    retire_parser = subparsers.add_parser("retire", help="remove a named sidecar checkout")
    retire_parser.add_argument("--repo", type=Path, required=True)
    retire_parser.add_argument("--worktree", type=Path)
    retire_parser.add_argument("--branch")
    retire_parser.add_argument("--force", action="store_true")
    retire_parser.add_argument("--landed-commit")
    retire_parser.add_argument("--task-file")
    return argument_parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    argument_parser = parser()
    arguments = argument_parser.parse_args(argv)
    try:
        if arguments.command == "activate-task" and (
            (arguments.reauthorize and (
                arguments.reason is None
                or arguments.agent or arguments.task_file or arguments.base or arguments.task_branch))
            or (not arguments.reauthorize and (
                arguments.reason is not None
                or not (arguments.agent and arguments.task_file and arguments.base)))
        ):
            argument_parser.error(
                "activate-task requires --agent, --task-file, and --base, "
                "or only --reauthorize and --reason (which use the recorded activation)"
            )
        if arguments.command == "activate-member-task" and (
            (arguments.reauthorize and (arguments.agent or arguments.task_file or arguments.base))
            or (not arguments.reauthorize
                and not (arguments.agent and arguments.task_file and arguments.base))
        ):
            argument_parser.error(
                "activate-member-task requires --agent, --task-file, and --base, "
                "or --reauthorize alone (which uses the recorded activation)"
            )
        if arguments.command == "isolate-task":
            result = isolate_task(
                arguments.repo,
                arguments.base,
                arguments.task_id,
                arguments.round_size,
            )
        elif arguments.command == "activate-task":
            if arguments.reauthorize:
                result = reauthorize_task(arguments.repo, arguments.task_id, arguments.reason)
            else:
                result = activate_task(
                    arguments.repo,
                    arguments.base,
                    arguments.task_id,
                    arguments.agent,
                    arguments.task_file,
                    arguments.task_branch,
                )
        elif arguments.command == "settle-blocked-serial":
            result = settle_blocked_serial(arguments.repo, arguments.task_id, arguments.base,
                                           arguments.attempt, arguments.reason)
        elif arguments.command == "isolate-member-task":
            result = isolate_member_task(arguments.repo, arguments.member, arguments.task_id)
        elif arguments.command == "activate-member-task":
            if arguments.reauthorize:
                result = reauthorize_member_task(arguments.repo, arguments.member, arguments.task_id)
            else:
                result = activate_member_task(arguments.repo, arguments.member, arguments.task_id,
                                              arguments.agent, arguments.task_file, arguments.base)
        elif arguments.command == "retire-member-task":
            copy_rejected = retire_member_task(arguments.repo, arguments.member, arguments.task_id,
                                               arguments.force, arguments.task_file)
            result = {"member": arguments.member, "retired": True, "task_id": arguments.task_id}
            if copy_rejected:
                result["copy_rejected"] = copy_rejected
        elif arguments.command == "runtime-hotfix":
            result = runtime_hotfix(
                arguments.repo,
                arguments.task_id,
                arguments.runtime,
                arguments.authorized_by,
            )
        elif arguments.command == "deactivate-task":
            result = reject_task(
                arguments.repo,
                arguments.task_id,
                arguments.task_branch,
            )
        elif arguments.command == "probe-worktree":
            result = probe_worktree(arguments.repo)
            if result["status"] != "ok":
                print(json.dumps(result, sort_keys=True))
                print(result["message"], file=sys.stderr)
                return 1
        elif arguments.command == "isolate-verify":
            result = isolate_verify(arguments.repo, arguments.base, arguments.name, arguments.historical_task,
                                    publication_head=arguments.publication_head)
        elif arguments.command == "isolate-member-inspect":
            result = isolate_member_inspect(arguments.repo, arguments.member, arguments.base,
                                            arguments.pin, arguments.name)
        elif arguments.command == "check-member-inspect":
            result = check_member_inspect(arguments.repo, arguments.member, arguments.base,
                                          arguments.pin, arguments.name)
        elif arguments.command == "discard-member-inspect-output":
            result = discard_member_inspect_output(arguments.repo, arguments.member, arguments.base,
                                                   arguments.pin, arguments.name, arguments.paths,
                                                   arguments.reason)
        elif arguments.command == "retire-member-inspect":
            result = retire_member_inspect(arguments.repo, arguments.member, arguments.name, arguments.base,
                                           arguments.pin, arguments.keep_artifact)
        elif arguments.command == "land":
            result = land(
                arguments.repo,
                arguments.source,
                arguments.base,
                arguments.task_id,
                arguments.title,
                arguments.task_file,
                arguments.allow_paths,
            )
        elif arguments.command == "attest":
            result = attest(
                arguments.repo, arguments.task_file, arguments.ruling, arguments.base
            )
        elif arguments.command == "adopt-rebase":
            result = record_rebase_adoption(
                arguments.repo, arguments.original_head, arguments.head, arguments.ruling
            )
        elif arguments.command == "adopt-member-rebase":
            if arguments.abort:
                result = abort_member_rebase(arguments.repo, arguments.member)
            elif arguments.onto is None or arguments.ruling is None:
                raise MemberRebaseError("arguments", "--onto and --ruling are required unless --abort")
            elif arguments.dry_run:
                if arguments.resolution_ruling is not None:
                    raise MemberRebaseError("arguments", "--resolution-ruling cannot be previewed")
                result = preview_member_rebase(arguments.repo, arguments.member, arguments.onto, arguments.ruling,
                                               arguments.resolve_conflicts)
            else:
                result = adopt_member_rebase(arguments.repo, arguments.member, arguments.onto, arguments.ruling,
                                             arguments.resolve_conflicts, arguments.resolution_ruling,
                                             require_absent_remote=arguments.require_absent_remote)
        elif arguments.command == "adopt-member-port":
            result = adopt_member_port(arguments.repo, arguments.member, arguments.port, arguments.ruling,
                                       arguments.source, arguments.dry_run)
        elif arguments.command == "member-rebase-resolution":
            result = member_rebase_resolution(arguments.repo, arguments.member)
        elif arguments.command == "member-mergeability":
            result = member_mergeability(arguments.repo)
        elif arguments.command == "recover":
            result = recover(arguments.repo, arguments.tasks_dir)
        elif arguments.command == "check-inspect-output":
            result = check_inspect_output(arguments.repo, arguments.worktree, arguments.branch,
                                          arguments.base, arguments.artifact)
        elif arguments.command == "discard-inspect-output":
            result = discard_inspect_output(arguments.repo, arguments.worktree, arguments.branch,
                                            arguments.base, arguments.paths, arguments.reason)
        elif arguments.command == "collect-artifact":
            result = collect_artifact(
                arguments.repo,
                arguments.source,
                arguments.base,
                arguments.branch,
                arguments.source_path,
                arguments.destination_path,
                arguments.expected_destination,
                arguments.expected_source,
                publication_head=arguments.publication_head,
            )
        elif arguments.command == "stage-review":
            result = stage_review(
                arguments.repo, arguments.source, arguments.base, arguments.branch,
                arguments.source_path, arguments.transcript, arguments.assignment,
                arguments.agent_id, arguments.model, arguments.message_id, arguments.expected_source,
                publication_head=arguments.publication_head,
            )
        elif arguments.command == "checkpoint":
            result = checkpoint(
                arguments.repo,
                arguments.expected_head,
                arguments.subject,
                arguments.body,
                arguments.allow_paths,
            )
        else:
            result = retire(
                arguments.repo,
                arguments.worktree,
                arguments.branch,
                arguments.force,
                arguments.landed_commit,
                arguments.task_file,
            )
    except MemberRebaseError as error:
        print(json.dumps({"code": error.code, "error": str(error), "verdict": "refused"}, sort_keys=True),
              file=sys.stderr)
        return 1
    except (IsolationError, OSError, ValueError) as error:
        if arguments.command in {"adopt-member-rebase", "adopt-member-port", "member-rebase-resolution",
                                 "member-mergeability"}:
            print(json.dumps({"code": "invalid-input", "error": str(error), "verdict": "refused"}, sort_keys=True),
                  file=sys.stderr)
        elif isinstance(error, IsolationError):
            print(str(error), file=sys.stderr)
        else:
            raise
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    from _common import cli_receipt

    raise SystemExit(cli_receipt(main))
