from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Dict, Optional, Tuple

from . import subprocess_platform


def _git(root: str, *args: str) -> Optional[str]:
    try:
        result = subprocess_platform.run(
            ["git", "-C", root, *args],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
            # A background read must not hold index.lock against an agent's Git write.
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def revision_key(root) -> Tuple[Optional[str], Optional[bool], Optional[str], Optional[str]]:
    """Git facts a Path card reads that a `.project` mtime does not.

    A ship commit, a dirty worktree, a push of the bound branch, and a fetch
    of origin's default branch change this key. A directory that is not a
    Git checkout stays a constant empty key so the poll does not spawn Git
    for it (#561).
    """
    root = str(root)
    if not (Path(root) / ".git").exists():
        return (None, None, None, None)
    facts = git_branch_head_dirty(root)
    return (
        facts["head"],
        facts["dirty"],
        _git(root, "rev-parse", "--verify", "--quiet", "@{upstream}"),
        _git(root, "rev-parse", "--verify", "--quiet", "refs/remotes/origin/HEAD"),
    )


def git_branch_head_dirty(root) -> dict:
    root = str(root)
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    head = _git(root, "rev-parse", "HEAD")
    porcelain = _git(root, "status", "--porcelain")
    return {
        "branch": branch or None,
        "head": head or None,
        "dirty": bool(porcelain) if porcelain is not None else None,
    }


def project_identity(root) -> dict:
    root = str(root)
    records = _git(root, "worktree", "list", "--porcelain", "-z") or ""
    first = records.split("\0\0", 1)[0].split("\0")
    main = next((field[len("worktree "):] for field in first if field.startswith("worktree ")), None)
    checkout = _git(root, "rev-parse", "--show-toplevel") if main else None
    if not checkout:
        return {"project_root": root, "repository": None, "worktree_root": None}
    is_bare = "bare" in first
    relative = Path(root).resolve().relative_to(Path(checkout).resolve())
    return {
        "project_root": root if is_bare else str(Path(main) / relative),
        "repository": Path(main).name,
        "worktree_root": checkout if is_bare or Path(checkout).resolve() != Path(main).resolve() else None,
    }


# (root, path, mtime_ns, size) -> author time; a changed file is looked up again.
_ADDED_AT: Dict[Tuple[str, str, int, int], str] = {}


def added_at(root, relative: str) -> Optional[str]:
    """Author time (ISO 8601) of the commit in HEAD's history that added ``relative``.

    For an archived milestone's MANIFEST.md this is its ship commit. The author
    time survives a rebase merge, which rewrites committer times. None when the
    file is missing or not committed, or Git is unavailable.
    """
    root = str(root)
    try:
        stat = (Path(root) / relative).stat()
    except OSError:
        return None
    key = (root, relative, stat.st_mtime_ns, stat.st_size)
    if key in _ADDED_AT:
        return _ADDED_AT[key]
    value = _git(root, "log", "-1", "--diff-filter=A", "--format=%aI", "--", relative)
    if not value:
        return None
    _ADDED_AT[key] = value
    return value
