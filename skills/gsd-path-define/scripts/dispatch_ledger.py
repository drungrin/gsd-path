#!/usr/bin/env python3
# gsd-path project runtime
"""Dispatch ledger records and the driver lock, shared by the driver and isolation.

The project runtime ships this module so ``isolation.py`` records native task
activations, and ``reauthorize-member-task`` reads them, from the pinned
runtime. ``dispatch_driver.py`` stays in the skill bundle and imports these
names from here.
"""

from __future__ import annotations

import errno
import json
import os
import sys

# Runtime helpers must not modify their immutable installation.
sys.dont_write_bytecode = True
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Dict, List, Optional

if __package__:
    from . import _common, isolation, pipeline_state
    from .pipeline_git import is_bound_branch
else:
    try:
        import _common
        import isolation
        import pipeline_state
        from pipeline_git import is_bound_branch
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts import _common, isolation, pipeline_state
        from scripts.pipeline_git import is_bound_branch

if os.name == "nt":
    import msvcrt
else:
    import fcntl


# The reason the driver records when a child left no result and nothing keeps it alive.
ORPHANED = "child wrapper exited without recording a result"


class DriverStop(RuntimeError):
    """A typed stop: the receipt carries the reason; the parent decides."""

    def __init__(self, reason: str, **details: object) -> None:
        super().__init__(reason)
        self.details = details


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def records_root(primary: Path) -> Path:
    return pipeline_state._build_recovery().records_root(primary)


def dispatch_primary(worktree: Path) -> Path:
    """The bound-branch primary that owns dispatch records for a task checkout."""
    worktree = worktree.resolve()
    if is_bound_branch(isolation.require_attached(worktree)):
        return worktree
    matches = [
        path.resolve()
        for path, branch in isolation._registered_worktrees(worktree).items()
        if branch and is_bound_branch(branch.removeprefix("refs/heads/"))
    ]
    if len(matches) != 1:
        raise isolation.IsolationError(
            "dispatch records require exactly one primary worktree for the bound branch")
    return matches[0]


def latest_attempt_path(root: Path, task_id: str) -> Optional[Path]:
    return max((root / task_id).glob("attempt-*/state.json"),
               key=lambda path: attempt_number(path.parent), default=None)


def require_serial_activation(primary: Path, task_id: str, base: str, *, fresh: bool) -> None:
    """Protect a native serial identity before preparing or activating a coordinator task."""
    path = latest_attempt_path(records_root(primary), task_id)
    if path is None:
        return
    record = read_attempt(path)
    if not record.get("native") or record.get("mode") != "serial":
        return
    if record.get("outcome") is None and not record.get("command"):
        if fresh or record.get("base") != base:
            raise isolation.IsolationError(f"task {task_id} has an unsettled native serial attempt")
    elif record.get("native_blocked_at"):
        if record.get("base") == base:
            raise isolation.IsolationError("a settled native serial block requires a new dispatch base")
        state, _, _ = pipeline_state.load_state(primary)
        if (state.phase, state.status) != ("build", "active") or state.branch != isolation.require_bound(primary):
            raise isolation.IsolationError("a settled native serial block must resume through build/active")
        if fresh and isolation.uncommitted_paths(primary):
            raise isolation.IsolationError("a settled native serial block requires a clean pending checkpoint")


def should_open_native_shell(root: Path, task_id: str, base: str) -> bool:
    """Whether activate-task should append a native dispatch attempt record."""
    path = latest_attempt_path(root, task_id)
    if path is None:
        return True
    latest = read_attempt(path)
    if latest.get("outcome") is None and not latest.get("command"):
        # A parallel attempt keeps its failure and rejection evidence; a new base starts a new attempt.
        return (latest.get("mode") == "parallel" and str(latest.get("base")) != base
                and bool(latest.get("deactivated_at") or path.with_name("verify.json").is_file()))
    if latest.get("outcome") == "blocked" and str(latest.get("base")) == base:
        return False
    return True


def open_native_shell(primary: Path, *, task_id: str, base: str, worktree: str, task_file: str,
                      task_branch: Optional[str], mode: str, wave: Optional[int] = None,
                      title: Optional[str] = None, files: Optional[List[str]] = None,
                      sidecar: Optional[object] = None, member: Optional[str] = None,
                      member_base: Optional[str] = None, contract_file: Optional[str] = None,
                      agent: Optional[str] = None) -> None:
    """Open a dispatch attempt record for a host-spawned coder before it runs."""
    root = records_root(primary)
    root.mkdir(parents=True, exist_ok=True)
    record: Dict[str, object] = {
        "task_id": task_id,
        "base": base,
        "worktree": worktree,
        "task_file": task_file,
        "task_branch": task_branch,
        "mode": mode,
        "origin": "dispatch",
        "outcome": None,
        "dispatched_at": now(),
        "native": True,
    }
    if wave is not None:
        record["wave"] = wave
    if title is not None:
        record["title"] = title
    if files is not None:
        record["files"] = files
    if sidecar is not None:
        record["sidecar"] = sidecar
    if member is not None:
        record["member"] = member
    if member_base is not None:
        record["member_base"] = member_base
    if contract_file is not None:
        record["contract_file"] = contract_file
    if agent is not None:
        record["agent"] = agent
    task_dir = root / task_id
    if not should_open_native_shell(root, task_id, base):
        state_path = latest_attempt_path(root, task_id)
        if state_path is None:
            return
        state = load_state(state_path)
        if state.get("outcome") is not None or state.get("command"):
            return
        if state.get("native") and state.get("mode") == "serial":
            # Repeating the same activation is harmless; never rewrite this shell's identity.
            if any(state.get(key) != record.get(key) for key in ("mode", "base", "task_file", "worktree", "agent")):
                raise isolation.IsolationError(f"task {task_id} has an unsettled native serial attempt")
            return
        attempt = state.get("attempt")
        state.update(record)
        if attempt is not None:
            state["attempt"] = attempt
        state["outcome"] = None
        for key in ("pid", "finished_at", "exit_code", "timed_out", "reason", "question", "commit",
                    "answer", "command", "usage_recorded"):
            state.pop(key, None)
        save_state(state_path, state)
        exit_path = state_path.with_name("exit.json")
        if exit_path.is_file():
            exit_path.unlink()
        return
    attempt = max((attempt_number(path) for path in task_dir.glob("attempt-*")), default=0) + 1
    attempt_dir = task_dir / f"attempt-{attempt}"
    attempt_dir.mkdir(parents=True)
    record["attempt"] = attempt
    save_state(attempt_dir / "state.json", record)


def record_native_activation(worktree: Path, activation: Dict[str, object]) -> None:
    """Record a native task activation in the milestone dispatch ledger."""
    primary = dispatch_primary(worktree)
    task_file = str(activation["task_file"])
    task_path = worktree / task_file
    fields, _ = isolation.task_frontmatter(task_path.read_text(encoding="utf-8"))
    task_id = str(activation.get("task_id") or (fields or {}).get("id"))
    wave = None
    if fields and fields.get("wave") is not None:
        wave = int(fields["wave"])
    open_native_shell(
        primary,
        task_id=task_id,
        base=str(activation["base"]),
        worktree=str(activation["worktree"]),
        task_file=task_file,
        task_branch=activation.get("task_branch"),
        mode="parallel" if activation.get("task_branch") else "serial",
        wave=wave,
        title=str(fields.get("title")) if fields else None,
        files=list(fields.get("files") or []) if fields else None,
        agent=str(activation["agent"]),
    )


def record_native_member_activation(coordinator: Path, activation: Dict[str, object]) -> None:
    """Record a native member-task activation in the coordinator dispatch ledger."""
    task_file = str(activation["task_file"])
    sidecar = Path(str(activation["worktree"]))
    copy = Path(str(activation["copy"]))
    fields, _ = isolation.task_frontmatter(copy.read_text(encoding="utf-8"))
    task_id = str(activation.get("task_id") or (fields or {}).get("id"))
    wave = None
    if fields and fields.get("wave") is not None:
        wave = int(fields["wave"])
    open_native_shell(
        coordinator,
        task_id=task_id,
        base=str(activation["base"]),
        worktree=str(sidecar),
        task_file=copy.relative_to(sidecar).as_posix(),
        task_branch=str(activation["task_branch"]),
        mode="member",
        wave=wave,
        title=str(fields.get("title")) if fields else None,
        files=list(fields.get("files") or []) if fields else None,
        member=str(activation["member"]),
        member_base=str(activation["member_base"]),
        contract_file=task_file,
        agent=str(activation["agent"]),
    )


def resolve_retired_member_attempt(primary: Path, member: str, task_id: str, task_file: str,
                                   worktree: Path, task_branch: str) -> None:
    """Close only the native record owned by a validated, completed forced retirement."""
    states = (records_root(primary) / task_id).glob("attempt-*/state.json")
    path = max(states, key=lambda candidate: attempt_number(candidate.parent), default=None)
    if path is None:
        return
    state = read_attempt(path)
    if (state.get("mode"), state.get("member"), state.get("task_id"), state.get("contract_file"),
            state.get("worktree"), state.get("task_branch")) != (
            "member", member, task_id, task_file, str(worktree), task_branch):
        return
    if (not state.get("native") or state.get("outcome") is not None or state.get("command")
            or state.get("pid") or state.get("finished_at") is not None or state.get("cleanup_pending")
            or state.get("branch")):
        return
    # Unlike a blocked finish, a discarded isolate cannot be retried in place.
    update_state(state, outcome="resolved", reason="native member task attempt retired before finish")


def acquire_lock(primary: Path) -> BinaryIO:
    root = records_root(primary)
    root.mkdir(parents=True, exist_ok=True)
    handle = open(root / "driver.lock", "a+b")
    try:
        if os.name == "nt":
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        handle.close()
        if error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            raise DriverStop("another dispatch_driver invocation holds the lock") from error
        raise
    return handle


def attempt_number(path: Path) -> int:
    return int(path.name.split("-")[1])


def load_state(path: Path) -> Dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(path: Path, state: Dict[str, object]) -> None:
    _common.atomic_write(path, json.dumps(state, indent=2, sort_keys=True) + "\n")


def latest_states(root: Path) -> List[Dict[str, object]]:
    """The newest attempt record of every task, in task-id order."""
    states = []
    if root.is_dir():
        for task_dir in sorted(root.iterdir()):
            attempts = sorted(task_dir.glob("attempt-*/state.json"),
                              key=lambda path: attempt_number(path.parent))
            if attempts:
                states.append(read_attempt(attempts[-1]))
    return states


def isolate_live(state: Dict[str, object]) -> bool:
    """Keep blocked attempts reportable until the corresponding task is reset."""
    task_path = Path(str(state["worktree"])) / str(state["task_file"])
    if not task_path.is_file():
        return False
    fields, _ = isolation.task_frontmatter(task_path.read_text(encoding="utf-8"))
    if fields is None:
        return False
    if fields.get("status") == "in-progress":
        return True
    return (
        state.get("mode") == "serial"
        and fields.get("status") == "blocked"
        and fields.get("id") == state.get("task_id")
        and fields.get("base") == state.get("base")
        and fields.get("task_branch") == "null"
    )


def update_state(state: Dict[str, object], **changes: object) -> None:
    """Merge changes into an attempt record read with its `_path`."""
    path = Path(str(state["_path"]))
    save_state(path, dict(load_state(path), **changes))
    state.update(changes)


def read_attempt(path: Path) -> Dict[str, object]:
    """One attempt's state.json merged with the exit receipt its child wrapper writes."""
    state = dict(load_state(path), _path=str(path))
    exit_path = path.with_name("exit.json")
    if exit_path.is_file():
        state.update(load_state(exit_path))
    return state
