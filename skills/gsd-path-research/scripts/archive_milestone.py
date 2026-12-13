#!/usr/bin/env python3
# gsd-path project runtime
"""Prepare, render, validate, integrate, and abandon GSD Path milestone archives.

Also validates milestone integration: the read-only validate-integrated
command checks the shipped transaction, the selected mode's proven landing
on the remote default branch, and the milestone tag. Pull-request validation
requires network access to verify live origin publication.
"""

import argparse
import filecmp
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

# Runtime helpers must not modify their immutable installation.
sys.dont_write_bytecode = True
from contextlib import contextmanager
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Iterator, NamedTuple, Optional, Sequence

if __package__:
    from .isolation import (
        IsolationError,
        prune_host_scratch,
        PROJECT_ENTRIES,
        checkpoint as isolation_checkpoint,
        verify_landed_task_files,
    )
    from .pipeline_git import (
        bound_branch_name,
        default_branch_name,
        integrate_commit_body,
        integrate_subject,
        is_bound_branch,
        is_integrate_subject,
        is_ship_subject,
        milestone_id,
        milestone_number,
        ship_commit_body,
        ship_subject,
    )
    from .review_panel import KNOWN_FAMILIES, ReviewPanelError, parse_sources
    from .pipeline_state import (
        PipelineState,
        PipelineStateError,
        load_state,
        transition_state,
    )
    from . import _common, pipeline_git, azure_repos
else:
    try:
        from isolation import (
            IsolationError,
            prune_host_scratch,
            PROJECT_ENTRIES,
            checkpoint as isolation_checkpoint,
            verify_landed_task_files,
        )
        from pipeline_git import (
            bound_branch_name,
            default_branch_name,
            integrate_commit_body,
            integrate_subject,
            is_bound_branch,
            is_integrate_subject,
            is_ship_subject,
            milestone_id,
            milestone_number,
            ship_commit_body,
            ship_subject,
        )
        from review_panel import KNOWN_FAMILIES, ReviewPanelError, parse_sources
        from pipeline_state import (
            PipelineState,
            PipelineStateError,
            load_state,
            transition_state,
        )
        import _common
        import pipeline_git
        import azure_repos
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts.isolation import (
            IsolationError,
            prune_host_scratch,
            PROJECT_ENTRIES,
            checkpoint as isolation_checkpoint,
            verify_landed_task_files,
        )
        from scripts.pipeline_git import (
            bound_branch_name,
            default_branch_name,
            integrate_commit_body,
            integrate_subject,
            is_bound_branch,
            is_integrate_subject,
            is_ship_subject,
            milestone_id,
            milestone_number,
            ship_commit_body,
            ship_subject,
        )
        from scripts.review_panel import KNOWN_FAMILIES, ReviewPanelError, parse_sources
        from scripts.pipeline_state import (
            PipelineState,
            PipelineStateError,
            load_state,
            transition_state,
        )
        from scripts import _common, pipeline_git, azure_repos

if sys.platform != "win32":
    import fcntl


ARCHIVE_PATTERN = re.compile(r"^(\d{3,})-([a-z0-9][a-z0-9-]*)$")
TASK_FILE_PATTERN = re.compile(r"^T\d{3}-[a-z0-9][a-z0-9-]*\.md$")
WAVE_FILE_PATTERN = re.compile(
    r"^wave-([1-9]\d*)\.cycle([1-9]\d*)(\.(?:contract|adversarial|panel))?\.md$"
)
WAVE_PANEL_SKIP_PATTERN = re.compile(
    r"^wave-([1-9]\d*)\.cycle([1-9]\d*)\.panel\.skipped\.json$"
)
WAVE_PANEL_FAMILY_PATTERN = re.compile(
    r"^wave-([1-9]\d*)\.cycle([1-9]\d*)\.panel\.(?:"
    + "|".join(re.escape(family) for family in KNOWN_FAMILIES) + r")\.md$"
)
WAVE_SKEPTIC_PATTERN = re.compile(
    r"^wave-([1-9]\d*)\.cycle([1-9]\d*)\.skeptic-"
    r"([a-z0-9]+(?:_[a-z0-9]+)*)\.md$"
)
WAVE_REPAIR_PATTERN = re.compile(
    r"^wave-([1-9]\d*)\.cycle([1-9]\d*)\.repair-(T\d{3})\.json$"
)
# A review file claims to be wave-cycle evidence when its name starts with a
# wave number followed by "cycle" (a missing dot is a typo, not a note). Other
# wave-* names are free-form review notes like any non-canonical review file.
WAVE_CYCLE_CLAIM_PATTERN = re.compile(r"^wave-\d+\.?cycle")
FINAL_CRITERION_PATTERN = re.compile(r"^### SC([1-9]\d*) — (.+)$")
INTENT_CRITERION_PATTERN = re.compile(r"^([1-9]\d*)\.\s+(\S.*)$")
FINAL_GAP_FILE_PATTERN = re.compile(r"^final-gap-([1-9]\d*)\.md$")
FINAL_GAP_HEADING_PATTERN = re.compile(r"^# Gap Review — ([1-9]\d*): (.+)$")
WAVE_TASK_HEADING_PATTERN = re.compile(r"^## (T\d{3}) — (.+): (pass|fail)$")
WAVE_SC_HEADING_PATTERN = re.compile(
    r"^### (SC[1-9]\d*) — (.+): (pass|fail)$"
)
PLAN_COVERAGE_ROW_PATTERN = re.compile(
    r"^\|\s*(SC[1-9]\d*)\s*\|\s*(T\d{3})\s*\|\s*([^|]+?)\s*\|$"
)
DIALOGUE_HEADING_PATTERN = re.compile(
    r"^### D(\d{3}) — (\d{4}-\d{2}-\d{2}) — "
    r"([a-z-]+)/(active|blocked|done) — (.+)$"
)
ANSWER_HEADING_PATTERN = re.compile(
    r"^## Answer A(\d{3}) — (\d{4}-\d{2}-\d{2}) — .+$"
)
DISPOSITION_HEADING_PATTERN = re.compile(
    r"^## Disposition X(\d{3}) — (\d{4}-\d{2}-\d{2})$"
)
DISCUSSION_PHASES = {
    "inspect",
    "define",
    "research",
    "decide",
    "roadmap",
    "plan",
    "build",
    "ship",
}
DISCUSSION_FILES = ("DIALOGUE.md", "ANSWERS.md")
EMPTY_DISCUSSION_FILES = {
    "DIALOGUE.md": """# GSD Path Discussion — Dialogue

<!-- Written by $gsd-path-discuss. Append turns; never rewrite prior turns. -->

## Turns
""",
    "ANSWERS.md": """# GSD Path Discussion — Answers

<!-- Written by $gsd-path-discuss. Append one record per turn; never rewrite prior answers. -->
""",
}
DISCUSSION_TRANSACTION_NAME = ".discussion-archive-transaction.json"
DIRECTORIES_TO_ARCHIVE = ("intent", "research", "plan", "tasks", "review")
# build/ holds the verify ledger; it archives with the milestone when present.
OPTIONAL_DIRECTORIES_TO_ARCHIVE = ("discuss", "build")
TRANSACTION_DIRECTORIES = (*DIRECTORIES_TO_ARCHIVE, *OPTIONAL_DIRECTORIES_TO_ARCHIVE)
MANIFEST_FIELDS = (
    "Milestone:",
    "Shipped:",
    "Final verdict:",
    "Waves:",
    "Carried forward:",
)
MANIFEST_HEADINGS = ("## Success criteria at ship", "## Contents", "## Notes")
CARRY_TEMP_NAME = ".DOCS-AUDIT.md.gsd-path-tmp"
STATE_TEMP_NAME = ".STATE.md.gsd-path-tmp"
MANIFEST_TEMP_NAME = ".MANIFEST.md.gsd-path-tmp"
ABANDON_JOURNAL_SCHEMA = "gsd-path/abandon/v1"
ABANDON_JOURNAL_NAME = "gsd-path-abandon.json"
ROADMAP_HEADING_PATTERN = re.compile(
    r"^### (M\d{3,}) — ([a-z0-9][a-z0-9-]*)\s*$"
)
# Evidence files are per-dispatched-dimension: the research phase gate owns
# their existence, so the archive requires only the always-produced core.
REQUIRED_ARCHIVE_FILES = (
    "intent/INTENT.md",
    "research/SYNTHESIS.md",
    "plan/PLAN.md",
    "review/FINAL.md",
)
# Abandon runs from build: review/ may hold only wave files, but an approved
# plan implies these artifacts existed.
ABANDON_REQUIRED_ARCHIVE_FILES = (
    "intent/INTENT.md",
    "research/SYNTHESIS.md",
    "plan/PLAN.md",
)
ABANDON_REQUIRED_DIRECTORIES = ("intent", "research", "plan", "tasks")

# Template placeholders look like <name> or <one line>. Comparison text such
# as "120ms < 200ms" or "a -> b" is legitimate evidence, not a placeholder.
PLACEHOLDER_PATTERN = re.compile(r"(?<!\w)<[a-zA-Z][^<>\n]*>")
CODE_SPAN_PATTERN = re.compile(r"(?<!`)(`+)(?!`)[\s\S]*?(?<!`)\1(?!`)")


def contains_placeholder(value: str) -> bool:
    # A wholly unfilled value is a placeholder even when quoted.
    cleaned = value.strip().strip("`")
    if PLACEHOLDER_PATTERN.fullmatch(cleaned):
        return True
    # Scan with code spans blanked out: quoted code such as a TypeScript
    # generic is not an unfilled placeholder.
    return PLACEHOLDER_PATTERN.search(CODE_SPAN_PATTERN.sub(" ", value)) is not None


def plan_review_panel_config(plan_text: str) -> dict:
    """Parse PLAN review-panel policy with the canonical fail-closed parser."""
    try:
        return parse_sources(plan_text, None)
    except ReviewPanelError as error:
        raise ArchiveError(f"PLAN.md review_panel config is invalid: {error}") from error


def split_manifest_row(line: str) -> Sequence[str]:
    """Split a manifest table row, honoring \\| as an escaped literal pipe."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    cells = []
    current = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text) and text[index + 1] == "|":
            current.append("|")
            index += 2
            continue
        if char == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        index += 1
    cells.append("".join(current).strip())
    return cells


class ArchiveError(RuntimeError):
    pass


PIPELINE_MARKER = _common.PIPELINE_MARKER


# discussion_validate calls back into this module and imports its constants
# and ArchiveError, so this import must stay below those definitions.
if __package__:  # imported as scripts.archive_milestone
    from .discussion_validate import (
        record_sections,
        required_dialogue_block,
        require_contiguous_ids,
        require_iso_date,
        require_bullet_fields,
        validate_discussion_directory,
        require_append_only_discussion,
        reconcile_append_only_discussion,
        require_safe_discussion_destination,
        finish_discussion_reconciliation,
        remove_interrupted_discussion_copies,
        remove_interrupted_carry_copy,
        require_transaction_context,
        completed_field,
        completed_bullet_field,
        section_lines,
        archived_intent_criteria,
        parse_final_review,
        validate_gap_reviews,
        meaningful_review_evidence,
        archived_wave_tasks,
        plan_wave_criteria,
        validate_wave_review,
        plan_wave_depths,
        review_cycle_counts,
        manifest_cell,
        archive_file_inventory,
        render_manifest,
        validate_manifest,
    )
else:  # standalone script or sibling import
    if __name__ == "__main__":
        sys.modules.setdefault("archive_milestone", sys.modules[__name__])
    try:
        from discussion_validate import (
            record_sections,
            required_dialogue_block,
            require_contiguous_ids,
            require_iso_date,
            require_bullet_fields,
            validate_discussion_directory,
            require_append_only_discussion,
            reconcile_append_only_discussion,
            require_safe_discussion_destination,
            finish_discussion_reconciliation,
            remove_interrupted_discussion_copies,
            remove_interrupted_carry_copy,
            require_transaction_context,
            completed_field,
            completed_bullet_field,
            section_lines,
            archived_intent_criteria,
            parse_final_review,
            validate_gap_reviews,
            meaningful_review_evidence,
            archived_wave_tasks,
            plan_wave_criteria,
            validate_wave_review,
            plan_wave_depths,
            review_cycle_counts,
            manifest_cell,
            archive_file_inventory,
            render_manifest,
            validate_manifest,
        )
    except ImportError:  # pragma: no cover - package import used by tests
        from scripts.discussion_validate import (
            record_sections,
            required_dialogue_block,
            require_contiguous_ids,
            require_iso_date,
            require_bullet_fields,
            validate_discussion_directory,
            require_append_only_discussion,
            reconcile_append_only_discussion,
            require_safe_discussion_destination,
            finish_discussion_reconciliation,
            remove_interrupted_discussion_copies,
            remove_interrupted_carry_copy,
            require_transaction_context,
            completed_field,
            completed_bullet_field,
            section_lines,
            archived_intent_criteria,
            parse_final_review,
            validate_gap_reviews,
            meaningful_review_evidence,
            archived_wave_tasks,
            plan_wave_criteria,
            validate_wave_review,
            plan_wave_depths,
            review_cycle_counts,
            manifest_cell,
            archive_file_inventory,
            render_manifest,
            validate_manifest,
        )


@contextmanager
def discussion_lock(active_root: Path) -> Iterator[None]:
    if sys.platform == "win32":
        # Windows cannot flock a directory, so lock a file in the git dir,
        # where it never shows up as an untracked project file.
        resolved = run_git(
            active_root.parent,
            "rev-parse",
            "--git-path",
            "gsd-path-discussion.lock",
        )
        if resolved.returncode != 0 or not resolved.stdout.strip():
            # Outside git, which the POSIX directory lock allows: the same
            # named kernel mutex pipeline_state holds for this directory.
            with _common.directory_mutex(active_root):
                yield
            return
        lock_path = Path(resolved.stdout.strip())
        if not lock_path.is_absolute():
            lock_path = active_root.parent / lock_path
        with _common.exclusive_lock(lock_path):
            yield
        return

    descriptor = os.open(active_root, os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


atomic_replace = _common.atomic_replace


def atomic_write(path: Path, content: str) -> None:
    atomic_replace(path, path.parent / STATE_TEMP_NAME, content)


def frontmatter_value(content: str, key: str) -> Optional[str]:
    lines = content.splitlines()
    if not lines or lines[0] != "---":
        raise ArchiveError("STATE.md is missing YAML frontmatter")
    for line in lines[1:]:
        if line == "---":
            break
        match = re.match(rf"^{re.escape(key)}:(.*)$", line)
        if match:
            return _common.unquote(match.group(1))
    return None


def set_frontmatter_value(content: str, key: str, value: str) -> str:
    lines = content.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        raise ArchiveError("STATE.md is missing YAML frontmatter")

    closing_index: Optional[int] = None
    key_index: Optional[int] = None
    for index, line in enumerate(lines[1:], start=1):
        stripped = line.rstrip("\r\n")
        if stripped == "---":
            closing_index = index
            break
        if re.match(rf"^{re.escape(key)}:", stripped):
            key_index = index

    if closing_index is None:
        raise ArchiveError("STATE.md frontmatter is not closed")

    replacement = f"{key}: {value}\n"
    if key_index is None:
        lines.insert(closing_index, replacement)
    else:
        lines[key_index] = replacement
    return "".join(lines)


def normalized_slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "project"


def is_unset(value: Optional[str]) -> bool:
    return not value or value.lower() in {"null", "none"} or value.startswith("<")


def milestone_slug(state: PipelineState) -> str:
    milestone = state.milestone
    if is_unset(milestone):
        raise ArchiveError("STATE.md does not name a milestone")
    return normalized_slug(milestone or "")


def require_archive_milestone(archive_name: str, state: PipelineState) -> None:
    match = ARCHIVE_PATTERN.fullmatch(archive_name)
    if (
        not match
        or int(match.group(1)) < 1
        or match.group(2) != milestone_slug(state)
    ):
        raise ArchiveError("persisted archive slug does not match normalized STATE.milestone")
    branch = state.branch
    if (
        branch is None
        or not is_bound_branch(branch)
        or int(match.group(1)) != milestone_number(branch)
    ):
        raise ArchiveError("persisted archive sequence does not match STATE.branch")


def require_project_layout(project: Path) -> Path:
    active_root = project / ".project"
    if active_root.is_symlink() or not active_root.is_dir():
        raise ArchiveError(f".project must be a real directory inside the repository: {active_root}")
    if active_root.resolve().parent != project:
        raise ArchiveError(f".project resolves outside the repository: {active_root}")
    state_path = active_root / "STATE.md"
    if state_path.is_symlink() or not state_path.is_file():
        raise ArchiveError(f"missing real state file: {state_path}")
    return active_root


def safe_archive_root(project: Path) -> Path:
    active_root = require_project_layout(project)
    archive_root = active_root / "archive"
    if archive_root.is_symlink() or not archive_root.is_dir():
        raise ArchiveError(
            f"archive root must be a real, non-symlink directory: {archive_root}"
        )
    if archive_root.resolve().parent != active_root.resolve():
        raise ArchiveError(f"archive root resolves outside .project: {archive_root}")
    for candidate in archive_root.iterdir():
        if candidate.is_symlink():
            raise ArchiveError(f"archive entries must not be symlinks: {candidate}")
    return archive_root


def create_archive_root(project: Path) -> Path:
    active_root = require_project_layout(project)
    archive_root = active_root / "archive"
    if archive_root.is_symlink():
        raise ArchiveError(f"archive root must not be a symlink: {archive_root}")
    archive_root.mkdir(parents=True, exist_ok=True)
    return safe_archive_root(project)


def archive_relative_from_state(configured: str) -> PurePosixPath:
    relative = PurePosixPath(configured)
    if (
        relative.parent != PurePosixPath(".project/archive")
        or not ARCHIVE_PATTERN.fullmatch(relative.name)
    ):
        raise ArchiveError(f"STATE.md has an invalid archive path: {configured}")
    return relative


def archive_from_state(project: Path, configured: str) -> Path:
    relative = archive_relative_from_state(configured)
    archive_root = safe_archive_root(project)
    archive = project.joinpath(*relative.parts)
    if archive.is_symlink() or archive.resolve(strict=False).parent != archive_root.resolve():
        raise ArchiveError(f"archive target must not escape through a symlink: {archive}")
    return archive


def strict_state(project: Path) -> tuple[PipelineState, str, Path]:
    try:
        return load_state(project, ".project")
    except PipelineStateError as error:
        raise ArchiveError(f"STATE.md is invalid: {error}") from error


def archive_sequence_entries(project: Path) -> dict[int, Path]:
    archive_root = project / ".project" / "archive"
    if not archive_root.exists() and not archive_root.is_symlink():
        return {}
    archive_root = safe_archive_root(project)
    entries = {}
    for candidate in archive_root.iterdir():
        if _common.is_ignored_junk(candidate):
            continue
        match = ARCHIVE_PATTERN.fullmatch(candidate.name)
        if match is None or not candidate.is_dir():
            raise ArchiveError(f"archive root has a noncanonical entry: {candidate.name}")
        number = int(match.group(1))
        if number == 0:
            raise ArchiveError("archive milestone number must be >= 1")
        if number in entries:
            raise ArchiveError(
                f"archive sequence {number:03d} has multiple milestone directories"
            )
        entries[number] = candidate
    return entries


def resolved_archive_target(
    project: Path, slug: str, parsed_state: PipelineState
) -> Path:
    branch = parsed_state.branch
    if not isinstance(branch, str) or not is_bound_branch(branch):
        raise ArchiveError("STATE.branch must be a canonical feature/milestone-00n branch")
    expected_number = milestone_number(branch)
    configured = parsed_state.archive
    entries = archive_sequence_entries(project)
    later = sorted(number for number in entries if number > expected_number)
    if later:
        raise ArchiveError(
            f"archive sequence does not match bound branch {branch}: "
            f"later={later}"
        )

    if configured is not None:
        archive = archive_from_state(project, configured)
        if milestone_number(archive.name) != expected_number:
            raise ArchiveError("persisted archive sequence does not match STATE.branch")
        collision = entries.get(expected_number)
        if collision is not None and collision.resolve() != archive.resolve():
            raise ArchiveError(
                f"archive sequence {expected_number:03d} collides with {collision.name}"
            )
        return archive

    if expected_number in entries:
        raise ArchiveError(
            f"archive sequence {expected_number:03d} already exists before persistence"
        )
    archive_root = project / ".project" / "archive"
    return archive_root / f"{expected_number:03d}-{normalized_slug(slug)}"


def persisted_archive(
    project: Path, state_path: Path, slug: str, parsed_state: PipelineState
) -> Path:
    archive = resolved_archive_target(project, slug, parsed_state)
    if parsed_state.archive is not None:
        return archive
    create_archive_root(project)
    relative_archive = archive.relative_to(project).as_posix()
    state_text = state_path.read_text(encoding="utf-8")
    atomic_write(state_path, set_frontmatter_value(state_text, "archive", relative_archive))
    return archive


def pending_ruling_count(audit: Path) -> int:
    if not audit.is_file():
        return 0
    in_rulings = False
    count = 0
    for line in audit.read_text(encoding="utf-8").splitlines():
        # Same heading rule as the docs gate and the shared ruling parser.
        if re.fullmatch(r"## User rulings[ \t]*", line):
            in_rulings = True
            continue
        if in_rulings and line.startswith("## "):
            break
        if not in_rulings or not line.lstrip().startswith("|"):
            continue
        fields = [field.strip() for field in line.strip().strip("|").split("|")]
        if fields and fields[-1] == "no":
            count += 1
    return count


def pending_audits(research_root: Path) -> list:
    """(audit path, pending ruling count) for each audit with a `Planned: no` row.

    Audits are DOCS-AUDIT.md first, then DOCS-AUDIT-<member>.md by member name,
    whether or not MEMBERS.md still lists the member.
    """
    try:
        audits = _common.docs_audit_files(research_root)
    except ValueError as error:
        raise ArchiveError(str(error)) from error
    counted = ((audit, pending_ruling_count(audit)) for audit in audits)
    return [(audit, count) for audit, count in counted if count]


def pending_audit_count(research_root: Path) -> int:
    """Pending ruling rows summed over every audit; MANIFEST and results report this."""
    return sum(count for _, count in pending_audits(research_root))


def carry_temp_name(filename: str) -> str:
    """The temporary of one carry-forward copy; DOCS-AUDIT.md keeps CARRY_TEMP_NAME."""
    return f".{filename}.gsd-path-tmp"


def carry_label(filename: str) -> str:
    """How errors name a carried audit; the coordinator audit keeps its old wording."""
    return "DOCS-AUDIT" if filename == _common.DOCS_AUDIT_FILENAME else filename


def is_existing_carry_forward(source: Path, archived: Path) -> bool:
    """True when active research holds only exact copies of archived pending audits.

    During recovery any subset, including none, is accepted; the exact complete
    set is required later by require_clean_active_root.
    """
    pending = {audit.name: audit for audit, _ in pending_audits(archived)}
    if not pending or source.is_symlink():
        return False
    entries = [path for path in source.iterdir() if not _common.is_ignored_junk(path)] if source.is_dir() else []
    return all(
        entry.name in pending
        and not entry.is_symlink()
        and entry.is_file()
        and filecmp.cmp(entry, pending[entry.name], shallow=False)
        for entry in entries
    )


def require_safe_carry_inputs(active_root: Path, archive: Path) -> None:
    """Reject an unsafe or malformed audit path before research moves."""
    for research in (active_root / "research", archive / "research"):
        if research.is_dir() and not research.is_symlink():
            pending_audits(research)


def move_directory(source: Path, destination: Path) -> None:
    if source.exists() and destination.exists():
        if source.name == "research" and is_existing_carry_forward(source, destination):
            return
        raise ArchiveError(f"archive collision: both {source} and {destination} exist")
    if source.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))


def require_complete_transaction_inputs(active_root: Path, archive: Path) -> None:
    for name in DIRECTORIES_TO_ARCHIVE:
        source = active_root / name
        destination = archive / name
        if source.exists() and destination.exists():
            if name == "research" and is_existing_carry_forward(source, destination):
                continue
            raise ArchiveError(f"archive collision: both {source} and {destination} exist")
        if not source.exists() and not destination.exists():
            raise ArchiveError(f"missing both active and archived {name}")

    for name in OPTIONAL_DIRECTORIES_TO_ARCHIVE:
        source = active_root / name
        destination = archive / name
        if source.exists() and destination.exists():
            if name == "discuss":
                require_append_only_discussion(source, destination)
                continue
            raise ArchiveError(f"archive collision: both {source} and {destination} exist")



def selected_transaction_path(active_root: Path, archive: Path, relative: str) -> Path:
    path = PurePosixPath(relative)
    active_top = active_root / path.parts[0]
    archived_top = archive / path.parts[0]
    if active_top.exists() and not archived_top.exists():
        return active_root.joinpath(*path.parts)
    return archive.joinpath(*path.parts)


def is_real_file(path: Path) -> bool:
    return not path.is_symlink() and path.is_file()


def canonical_task_files(tasks: Path) -> Sequence[Path]:
    if tasks.is_symlink() or not tasks.is_dir():
        return ()
    candidates = sorted(path for path in tasks.iterdir() if not _common.is_ignored_junk(path))
    if any(
        not TASK_FILE_PATTERN.fullmatch(path.name) or not is_real_file(path)
        for path in candidates
    ):
        raise ArchiveError("canonical task artifacts must be real T###-slug.md files")
    return candidates


def completed_task_files(
    project: Path, tasks: Path, reviewed_head: str
) -> Sequence[Path]:
    """Return task artifacts only when each records landed completion evidence."""
    return landed_task_evidence(project, tasks, reviewed_head)[0]


def landed_task_evidence(
    project: Path, tasks: Path, reviewed_head: str
) -> tuple[Sequence[Path], int]:
    """(task artifacts, attested count) once every task proves landed or attested."""
    candidates = canonical_task_files(tasks)
    try:
        proven = verify_landed_task_files(
            project,
            candidates,
            ".project/tasks",
            reviewed_head,
        )
    except (IsolationError, ValueError) as error:
        raise ArchiveError(f"task landing proof failed: {error}") from error
    attested = sum(1 for task in proven["tasks"] if task.get("verdict") == "attested")
    return candidates, attested


def validate_panel_skip_receipt(path: Path, expected_mode: str) -> None:
    if not is_real_file(path):
        raise ArchiveError(f"panel skip receipt must be a real file: {path.name}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ArchiveError(f"{path.name} is not valid review_panel JSON") from error
    expected_keys = {
        "missing",
        "mode",
        "parent_family",
        "reason",
        "selected",
        "skipped",
        "status",
    }
    if not isinstance(payload, dict) or set(payload) != expected_keys:
        raise ArchiveError(f"{path.name} is not a canonical skipped-panel receipt")
    if (
        expected_mode != "detected"
        or payload["mode"] != expected_mode
        or payload["status"] != "skipped"
        or payload["reason"] != "no advertised cross-model families"
        or payload["selected"] != []
    ):
        raise ArchiveError(f"{path.name} does not record the expected skipped resolution")
    parent_family = payload["parent_family"]
    if parent_family is not None and not isinstance(parent_family, str):
        raise ArchiveError(f"{path.name} has an invalid parent_family")
    missing = payload["missing"]
    if (
        not isinstance(missing, list)
        or any(item not in KNOWN_FAMILIES for item in missing)
        or len(missing) != len(set(missing))
    ):
        raise ArchiveError(f"{path.name} has invalid missing families")
    skipped = payload["skipped"]
    if not isinstance(skipped, list) or any(
        not isinstance(item, dict)
        or set(item) != {"family", "reason"}
        or item["family"] not in KNOWN_FAMILIES
        # review_panel resolve writes every one of these reasons (#460);
        # the receipt must validate whatever the helper can produce.
        or item["reason"] not in {
            "parent family",
            "not advertised",
            "cap",
            "excluded reviewer family",
        }
        for item in skipped
    ):
        raise ArchiveError(f"{path.name} has invalid skipped families")


def require_plan_panel_evidence(
    plan_text: str, panel: Path, skipped_receipt: Path
) -> dict:
    config = plan_review_panel_config(plan_text)
    panel_exists = is_real_file(panel)
    receipt_exists = is_real_file(skipped_receipt)
    if config["mode"] == "off":
        if receipt_exists:
            raise ArchiveError(
                f"{skipped_receipt.name} conflicts with review_panel mode off"
            )
        return config
    if panel_exists == receipt_exists:
        raise ArchiveError(
            "configured review_panel requires exactly one of review/PLAN-PANEL.md "
            "or review/PLAN-PANEL.skipped.json"
        )
    if receipt_exists:
        validate_panel_skip_receipt(skipped_receipt, str(config["mode"]))
    return config


def require_wave_panel_evidence(
    reviews: Path, wave: int, cycle: int, depth: str, mode: str
) -> None:
    """The same per-cycle panel requirement during build and archive validation."""
    panel = reviews / f"wave-{wave}.cycle{cycle}.panel.md"
    receipt = reviews / f"wave-{wave}.cycle{cycle}.panel.skipped.json"
    for path in (panel, receipt):
        if path.is_symlink() or (path.exists() and not is_real_file(path)):
            raise ArchiveError(f"panel evidence must be a real file: {path.name}")
    if mode != "off" and depth in {"full", "deep"}:
        if is_real_file(panel) == is_real_file(receipt):
            raise ArchiveError(
                f"wave {wave} cycle {cycle} requires exactly one panel artifact "
                "or canonical skipped-panel receipt"
            )
        if is_real_file(receipt):
            validate_panel_skip_receipt(receipt, mode)
    elif is_real_file(receipt):
        raise ArchiveError(f"unexpected skipped-panel receipt: {receipt.name}")


class WaveArtifact(NamedTuple):
    path: Path
    wave: int
    cycle: int
    lens: Optional[str]


class SkepticArtifact(NamedTuple):
    path: Path
    wave: int
    cycle: int
    locator: str


class RepairArtifact(NamedTuple):
    path: Path
    wave: int
    cycle: int
    task: str


def canonical_wave_files(reviews: Path) -> Sequence[WaveArtifact]:
    if reviews.is_symlink() or not reviews.is_dir():
        return ()
    candidates = sorted(
        path for path in reviews.iterdir() if WAVE_CYCLE_CLAIM_PATTERN.match(path.name)
    )
    matches = [(path, WAVE_FILE_PATTERN.fullmatch(path.name)) for path in candidates]
    if any(
        (
            match is None
            and WAVE_PANEL_SKIP_PATTERN.fullmatch(path.name) is None
            and WAVE_PANEL_FAMILY_PATTERN.fullmatch(path.name) is None
            and WAVE_SKEPTIC_PATTERN.fullmatch(path.name) is None
            and WAVE_REPAIR_PATTERN.fullmatch(path.name) is None
        )
        or not is_real_file(path)
        for path, match in matches
    ):
        raise ArchiveError(
            "canonical wave artifacts must be real wave-N.cycleC.md files "
            "(a .contract, .adversarial, or .panel lens suffix is allowed), "
            "canonical .panel.skipped.json receipts, or auxiliary "
            ".panel.<family>.md, .skeptic-<locator>.md and .repair-T###.json evidence"
        )
    return [
        WaveArtifact(
            path,
            int(match.group(1)),
            int(match.group(2)),
            match.group(3).removeprefix(".") if match.group(3) else None,
        )
        for path, match in matches
        if match is not None
    ]


def canonical_wave_skeptic_files(reviews: Path) -> Sequence[SkepticArtifact]:
    if reviews.is_symlink() or not reviews.is_dir():
        return ()
    artifacts = []
    for path in sorted(reviews.iterdir()):
        match = WAVE_SKEPTIC_PATTERN.fullmatch(path.name)
        if match is None:
            continue
        if not is_real_file(path):
            raise ArchiveError(f"skeptic evidence must be a real file: {path.name}")
        artifacts.append(
            SkepticArtifact(
                path,
                int(match.group(1)),
                int(match.group(2)),
                match.group(3),
            )
        )
    return artifacts


def validate_wave_skeptic_files(
    reviews: Path,
    wave_depths: dict[int, str],
    wave_artifacts: Sequence[WaveArtifact],
) -> None:
    deep_cycles = {}
    for artifact in wave_artifacts:
        if artifact.lens in {"contract", "adversarial"}:
            deep_cycles.setdefault((artifact.wave, artifact.cycle), set()).add(
                artifact.lens
            )
    required_lenses = {"contract", "adversarial"}
    for artifact in canonical_wave_skeptic_files(reviews):
        key = (artifact.wave, artifact.cycle)
        if (
            wave_depths.get(artifact.wave) != "deep"
            or deep_cycles.get(key) != required_lenses
        ):
            raise ArchiveError(
                f"{artifact.path.name} does not match a canonical deep review cycle"
            )
        lines = artifact.path.read_text(encoding="utf-8").splitlines()
        heading = f"# Skeptic — wave {artifact.wave}, cycle {artifact.cycle}"
        if lines.count(heading) != 1:
            raise ArchiveError(
                f"{artifact.path.name} heading does not match its filename"
            )
        completed_field(lines, "- Criterion:", artifact.path.name)
        locator = completed_field(lines, "- Criterion locator:", artifact.path.name)
        if locator != artifact.locator:
            raise ArchiveError(
                f"{artifact.path.name} Criterion locator does not match its filename"
            )


def canonical_wave_panel_skip_files(reviews: Path) -> dict[tuple[int, int], Path]:
    if reviews.is_symlink() or not reviews.is_dir():
        return {}
    receipts = {}
    for path in sorted(reviews.iterdir()):
        match = WAVE_PANEL_SKIP_PATTERN.fullmatch(path.name)
        if match is None:
            continue
        if not is_real_file(path):
            raise ArchiveError(f"panel skip receipt must be a real file: {path.name}")
        receipts[(int(match.group(1)), int(match.group(2)))] = path
    return receipts


def canonical_wave_repair_files(reviews: Path) -> Sequence[RepairArtifact]:
    if reviews.is_symlink() or not reviews.is_dir():
        return ()
    artifacts = []
    for path in sorted(reviews.iterdir()):
        match = WAVE_REPAIR_PATTERN.fullmatch(path.name)
        if match is None:
            continue
        if not is_real_file(path):
            raise ArchiveError(f"repair receipt must be a real file: {path.name}")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise ArchiveError(f"{path.name} is not valid repair-evidence JSON") from error
        wave = int(match.group(1))
        cycle = int(match.group(2))
        task = match.group(3)
        if (
            not isinstance(payload, dict)
            or payload.get("command") != "repair-evidence"
            or payload.get("status") != "ok"
            or payload.get("source") != {"wave": wave, "cycle": cycle}
            or not isinstance(payload.get("repair"), dict)
            or payload["repair"].get("task") != task
        ):
            raise ArchiveError(
                f"{path.name} identity does not match its repair-evidence payload"
            )
        artifacts.append(RepairArtifact(path, wave, cycle, task))
    return artifacts


def require_canonical_transaction_inputs(active_root: Path, archive: Path) -> None:
    missing = [
        relative
        for relative in REQUIRED_ARCHIVE_FILES
        if not is_real_file(selected_transaction_path(active_root, archive, relative))
    ]
    tasks = selected_transaction_path(active_root, archive, "tasks")
    reviews = selected_transaction_path(active_root, archive, "review")
    if not canonical_task_files(tasks):
        missing.append("tasks/T###-slug.md")
    wave_artifacts = canonical_wave_files(reviews)
    if not wave_artifacts:
        missing.append("review/wave-N.cycleC.md")
    plan = selected_transaction_path(active_root, archive, "plan/PLAN.md")
    if missing:
        raise ArchiveError(f"canonical milestone artifacts are missing: {', '.join(missing)}")
    plan_text = plan.read_text(encoding="utf-8")
    _, wave_depths = plan_wave_depths(plan_text)
    validate_wave_skeptic_files(reviews, wave_depths, wave_artifacts)
    canonical_wave_repair_files(reviews)
    require_plan_panel_evidence(
        plan_text,
        selected_transaction_path(active_root, archive, "review/PLAN-PANEL.md"),
        selected_transaction_path(
            active_root, archive, "review/PLAN-PANEL.skipped.json"
        ),
    )
    discussion = selected_transaction_path(active_root, archive, "discuss")
    if discussion.exists():
        validate_discussion_directory(discussion)


def require_safe_move_inputs(active_root: Path, archive: Path) -> None:
    archive_device = archive.stat().st_dev
    for name in TRANSACTION_DIRECTORIES:
        source = active_root / name
        destination = archive / name
        if source.is_symlink() or destination.is_symlink():
            raise ArchiveError(f"archive transaction paths must not be symlinks: {name}")
        if source.exists() and source.stat().st_dev != archive_device:
            raise ArchiveError(f"archive move crosses filesystems: {source}")

def atomic_copy(source: Path, destination: Path, temporary_name: str = CARRY_TEMP_NAME) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = destination.parent / temporary_name
    try:
        if temporary_path.exists() or temporary_path.is_symlink():
            temporary_path.unlink()
        shutil.copy2(source, temporary_path)
        os.replace(temporary_path, destination)
    finally:
        if temporary_path.exists() or temporary_path.is_symlink():
            temporary_path.unlink()


def copy_pending_audits(active_root: Path, archive: Path) -> int:
    """Copy every archived pending audit back to active research; return the row total.

    Each file is copied whole and atomically under its own temporary name. An
    existing exact copy is kept, so an interrupted run resumes; any other
    existing path is a collision.
    """
    pending = pending_audits(archive / "research")
    if not pending:
        return 0
    active_research = active_root / "research"
    if active_research.is_symlink():
        raise ArchiveError(f"archive transaction paths must not be symlinks: {active_research}")
    for archived_audit, _ in pending:
        active_audit = active_research / archived_audit.name
        active_audit.parent.mkdir(parents=True, exist_ok=True)
        if active_audit.is_symlink() or (active_audit.exists() and not (
            active_audit.is_file() and filecmp.cmp(active_audit, archived_audit, shallow=False)
        )):
            raise ArchiveError(f"carry-forward collision: {active_audit} differs from archived audit")
        if not active_audit.exists():
            atomic_copy(archived_audit, active_audit, carry_temp_name(archived_audit.name))
    return sum(count for _, count in pending)


def require_pre_pr_closed(project: Path) -> None:
    """ADR 0010: the archive transaction follows a closed pre-PR sequence."""
    if __package__:
        from . import pre_pr
    else:
        import pre_pr
    try:
        pre_pr.require_closed(project)
    except pre_pr.PrePrError as error:
        raise ArchiveError(str(error)) from error


def prepare(repo: Path, slug: str) -> dict:
    project = repo.resolve()
    active_root = require_project_layout(project)
    with discussion_lock(active_root):
        prune_host_scratch(active_root)
        return prepare_locked(project, active_root, slug)


def prepare_locked(project: Path, active_root: Path, slug: str) -> dict:
    state_path = active_root / "STATE.md"
    state_temporary = active_root / STATE_TEMP_NAME

    parsed_state, _, loaded_state_path = strict_state(project)
    if loaded_state_path.resolve() != state_path.resolve():
        raise ArchiveError("strict STATE.md loader returned an unexpected path")
    require_transaction_context(project, parsed_state, ("ship", "shipped"))
    phase = parsed_state.phase
    status = parsed_state.status
    if (phase, status) not in {("ship", "active"), ("shipped", "done")}:
        raise ArchiveError(f"archive transaction is not valid in state: {phase}/{status}")
    require_pre_pr_closed(project)
    if phase == "ship":
        require_finished_deferrals(active_root / "review")
    expected_slug = milestone_slug(parsed_state)
    if normalized_slug(slug) != expected_slug:
        raise ArchiveError(
            f"--slug {slug!r} does not match normalized STATE.milestone {expected_slug!r}"
        )
    configured = parsed_state.archive
    if phase == "shipped" and configured is None:
        raise ArchiveError("shipped state has no persisted archive transaction")
    if configured is not None:
        relative_archive = archive_relative_from_state(configured)
        require_archive_milestone(relative_archive.name, parsed_state)
        require_uncommitted_archive(project, configured)
    if state_temporary.exists() or state_temporary.is_symlink():
        state_temporary.unlink()
    if configured is None:
        # Prove the inputs before STATE.archive is persisted or any directory exists.
        # Archiving a stale final review cannot be undone, so check it here, not only in preflight.
        final = active_root / "review" / "FINAL.md"
        reviewed = re.search(r"(?m)^Reviewed HEAD:\s*(\S+)", final.read_text(encoding="utf-8")) if final.is_file() else None
        head = require_git_success(run_git(project, "rev-parse", "HEAD"), "resolve HEAD").strip()
        if reviewed and not _common.reviewed_head_covers(project, reviewed.group(1), head):
            raise ArchiveError(
                f"FINAL.md Reviewed HEAD {reviewed.group(1)} does not match current HEAD {head}; "
                f"{_common.RUNTIME_PIN_ALLOWANCE}; "
                "re-run the final review on the current commit before archiving"
            )
        target = resolved_archive_target(project, slug, parsed_state)
        require_archive_milestone(target.name, parsed_state)
        require_safe_carry_inputs(active_root, target)
        require_complete_transaction_inputs(active_root, target)
        require_canonical_transaction_inputs(active_root, target)

    archive = persisted_archive(project, state_path, slug, parsed_state)
    require_archive_milestone(archive.name, parsed_state)
    archive.mkdir(parents=True, exist_ok=True)
    manifest_temporary = archive / MANIFEST_TEMP_NAME
    if manifest_temporary.exists() or manifest_temporary.is_symlink():
        manifest_temporary.unlink()

    require_safe_carry_inputs(active_root, archive)
    remove_interrupted_carry_copy(active_root, archive)
    remove_interrupted_discussion_copies(active_root, archive)
    finish_discussion_reconciliation(active_root, archive)
    require_complete_transaction_inputs(active_root, archive)
    require_canonical_transaction_inputs(active_root, archive)
    require_safe_move_inputs(active_root, archive)
    reconcile_append_only_discussion(active_root, archive)
    for name in TRANSACTION_DIRECTORIES:
        move_directory(active_root / name, archive / name)

    carried_forward = copy_pending_audits(active_root, archive)

    return {
        "archive": archive.relative_to(project).as_posix(),
        "carried_forward": carried_forward,
    }


def require_complete_abandon_inputs(active_root: Path, archive: Path) -> None:
    for name in ABANDON_REQUIRED_DIRECTORIES:
        source = active_root / name
        destination = archive / name
        if source.exists() and destination.exists():
            if name == "research" and is_existing_carry_forward(source, destination):
                continue
            raise ArchiveError(f"archive collision: both {source} and {destination} exist")
        if not source.exists() and not destination.exists():
            raise ArchiveError(f"missing both active and archived {name}")

    review_source = active_root / "review"
    review_destination = archive / "review"
    if review_source.exists() and review_destination.exists():
        raise ArchiveError(
            f"archive collision: both {review_source} and {review_destination} exist"
        )

    for name in OPTIONAL_DIRECTORIES_TO_ARCHIVE:
        source = active_root / name
        destination = archive / name
        if source.exists() and destination.exists():
            if name == "discuss":
                require_append_only_discussion(source, destination)
                continue
            raise ArchiveError(f"archive collision: both {source} and {destination} exist")


def require_canonical_abandon_inputs(active_root: Path, archive: Path) -> None:
    missing = [
        relative
        for relative in ABANDON_REQUIRED_ARCHIVE_FILES
        if not is_real_file(selected_transaction_path(active_root, archive, relative))
    ]
    tasks = selected_transaction_path(active_root, archive, "tasks")
    if tasks.is_symlink() or not tasks.is_dir():
        missing.append("tasks/")
    else:
        canonical_task_files(tasks)
    reviews = selected_transaction_path(active_root, archive, "review")
    if reviews.exists():
        canonical_wave_files(reviews)
    if missing:
        raise ArchiveError(f"canonical milestone artifacts are missing: {', '.join(missing)}")
    discussion = selected_transaction_path(active_root, archive, "discuss")
    if discussion.exists():
        validate_discussion_directory(discussion)


def write_abandon_manifest(
    archive: Path, slug: str, ruling: str, abandoned_on: str
) -> None:
    contents = archive_file_inventory(archive)
    listed_contents = "\n".join(f"- {path}" for path in contents)
    atomic_replace(
        archive / "MANIFEST.md",
        archive / MANIFEST_TEMP_NAME,
        f"""# Archive — {archive.name}

Milestone: {slug}
Abandoned: {abandoned_on}
Reason: {ruling}

## Contents

{listed_contents}

## Notes

- none
""",
    )


def validate_abandon_manifest(
    archive: Path, slug: str, ruling: str, abandoned_on: str
) -> None:
    manifest = archive / "MANIFEST.md"
    if manifest.is_symlink() or not manifest.is_file():
        raise ArchiveError("abandoned archive MANIFEST.md must be a real file")
    lines = manifest.read_text(encoding="utf-8").splitlines()
    if lines.count(f"# Archive — {archive.name}") != 1:
        raise ArchiveError("abandon manifest header does not match its archive")
    expected_fields = {
        "Milestone:": slug,
        "Abandoned:": abandoned_on,
        "Reason:": ruling,
    }
    for field, expected in expected_fields.items():
        if completed_field(lines, field, "abandon manifest") != expected:
            raise ArchiveError(f"abandon manifest {field} does not match its transaction")
    try:
        date.fromisoformat(abandoned_on)
    except ValueError as error:
        raise ArchiveError("abandon manifest date is invalid") from error
    if lines.count("## Contents") != 1 or lines.count("## Notes") != 1:
        raise ArchiveError("abandon manifest requires Contents and Notes sections")
    contents_start = lines.index("## Contents") + 1
    listed = []
    for line in lines[contents_start:]:
        if line.startswith("## "):
            break
        if line.startswith("- "):
            listed.append(line[2:].strip().strip("`"))
    if len(listed) != len(set(listed)) or sorted(listed) != archive_file_inventory(archive):
        raise ArchiveError("abandon manifest contents do not match the archive")


def abandon_journal_path(project: Path) -> Path:
    common = require_git_success(
        run_git(project, "rev-parse", "--path-format=absolute", "--git-common-dir"),
        "resolve common Git directory",
    )
    path = Path(common)
    if not path.is_absolute():
        path = project / path
    return path.resolve() / ABANDON_JOURNAL_NAME


def read_abandon_journal(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ArchiveError(f"abandon journal is unreadable: {path}") from error
    fields = {
        "schema",
        "repo",
        "slug",
        "ruling",
        "expected_head",
        "archive",
        "branch",
        "build_status",
        "abandoned_on",
    }
    if not isinstance(payload, dict) or set(payload) != fields:
        raise ArchiveError("abandon journal has invalid fields")
    if payload["schema"] != ABANDON_JOURNAL_SCHEMA or any(
        not isinstance(payload[field], str) for field in fields - {"schema"}
    ):
        raise ArchiveError("abandon journal has invalid values")
    if (
        not re.fullmatch(r"[0-9a-f]{40,64}", payload["expected_head"])
        or payload["build_status"] not in {"active", "blocked"}
        or not is_bound_branch(payload["branch"])
    ):
        raise ArchiveError("abandon journal has invalid transaction metadata")
    try:
        date.fromisoformat(payload["abandoned_on"])
    except ValueError as error:
        raise ArchiveError("abandon journal has invalid transaction date") from error
    return payload


def write_abandon_journal(path: Path, payload: dict) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    if temporary.exists() or temporary.is_symlink():
        temporary.unlink()
    atomic_replace(path, temporary, json.dumps(payload, sort_keys=True) + "\n")


def require_abandon_request(
    project: Path, journal: dict, slug: str, ruling: str
) -> None:
    expected = {
        "repo": str(project),
        "slug": slug,
        "ruling": ruling,
    }
    mismatches = [
        key
        for key, value in expected.items()
        if journal[key] != value
    ]
    if mismatches:
        raise ArchiveError(
            "abandon request differs from journal fields: "
            + ", ".join(sorted(mismatches))
        )
    resolved = run_git(
        project,
        "rev-parse",
        "--verify",
        "--quiet",
        f"{journal['expected_head']}^{{commit}}",
    )
    if resolved.returncode != 0 or resolved.stdout.strip() != journal["expected_head"]:
        raise ArchiveError("abandon journal expected HEAD no longer resolves")


def update_abandoned_roadmap(
    path: Path,
    archive_name: str,
    slug: str,
    configured: str,
    *,
    write: bool = True,
) -> None:
    if path.is_symlink() or not path.is_file():
        raise ArchiveError(f"milestone abandon requires a real ROADMAP.md: {path}")
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    headings = []
    for index, line in enumerate(lines):
        match = ROADMAP_HEADING_PATTERN.fullmatch(line.rstrip("\r\n"))
        if match is None:
            continue
        if int(match.group(1).removeprefix("M")) < 1:
            raise ArchiveError("ROADMAP milestone number must be >= 1")
        headings.append((index, match.group(1), match.group(2)))
    identifier = milestone_id(milestone_number(archive_name))
    matches = [item for item in headings if item[1:] == (identifier, slug)]
    if len(matches) != 1:
        raise ArchiveError(
            f"ROADMAP.md requires one exact {identifier} — {slug} milestone entry"
        )
    start = matches[0][0]
    end = next((index for index, _, _ in headings if index > start), len(lines))
    status_indexes = [
        index for index in range(start + 1, end) if lines[index].startswith("Status:")
    ]
    archive_indexes = [
        index for index in range(start + 1, end) if lines[index].startswith("Archive:")
    ]
    if len(status_indexes) != 1 or len(archive_indexes) > 1:
        raise ArchiveError("ROADMAP milestone has ambiguous Status or Archive fields")
    status_index = status_indexes[0]
    status = lines[status_index].rstrip("\r\n")
    if status not in {"Status: active", "Status: abandoned"}:
        raise ArchiveError(f"ROADMAP milestone cannot be abandoned from {status!r}")
    lines[status_index] = "Status: abandoned\n"
    if archive_indexes:
        archive_index = archive_indexes[0]
        current = lines[archive_index].rstrip("\r\n")
        if current not in {"Archive: null", f"Archive: {configured}"}:
            raise ArchiveError("ROADMAP milestone Archive field conflicts with transaction")
        lines[archive_index] = f"Archive: {configured}\n"
    else:
        lines.insert(status_index + 1, f"Archive: {configured}\n")
    if not write:
        return
    temporary = path.with_name(f".{path.name}.gsd-path-tmp")
    if temporary.exists() or temporary.is_symlink():
        temporary.unlink()
    atomic_replace(path, temporary, "".join(lines))


def append_abandon_lesson(
    path: Path, archive_name: str, ruling: str, *, write: bool = True
) -> None:
    line = f"- {archive_name} — abandoned: {ruling}"
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file():
            raise ArchiveError(f"LESSONS.md must be a real file: {path}")
        text = path.read_text(encoding="utf-8")
    else:
        text = "# Lessons\n"
    matches = [
        value
        for value in text.splitlines()
        if value.startswith(f"- {archive_name} — abandoned:")
    ]
    if matches and matches != [line]:
        raise ArchiveError("LESSONS.md has a conflicting abandon ruling")
    if matches == [line]:
        return
    if not write:
        raise ArchiveError("LESSONS.md is missing the canonical abandon ruling")
    rendered = text.rstrip() + f"\n\n{line}\n"
    temporary = path.with_name(f".{path.name}.gsd-path-tmp")
    if temporary.exists() or temporary.is_symlink():
        temporary.unlink()
    atomic_replace(path, temporary, rendered)


def completed_abandon(
    project: Path, active_root: Path, slug: str, ruling: str, state: PipelineState
) -> dict:
    if not (
        state.phase == "roadmap"
        and state.status == "active"
        and state.milestone is None
        and state.archive is None
        and state.branch is not None
    ):
        raise ArchiveError(
            f"milestone abandon is not valid in state: {state.phase}/{state.status}"
        )
    require_transaction_context(project, state, ("roadmap",))
    number = milestone_number(state.branch)
    archive_name = f"{number:03d}-{slug}"
    configured = f".project/archive/{archive_name}"
    archive = archive_from_state(project, configured)
    if archive.is_symlink() or not archive.is_dir():
        raise ArchiveError("completed abandoned archive is missing")
    manifest = archive / "MANIFEST.md"
    if manifest.is_symlink() or not manifest.is_file():
        raise ArchiveError("abandoned archive MANIFEST.md must be a real file")
    manifest_lines = manifest.read_text(encoding="utf-8").splitlines()
    abandoned_on = completed_field(manifest_lines, "Abandoned:", "abandon manifest")
    validate_abandon_manifest(archive, slug, ruling, abandoned_on)
    update_abandoned_roadmap(
        active_root / "ROADMAP.md",
        archive_name,
        slug,
        configured,
        write=False,
    )
    append_abandon_lesson(
        active_root / "LESSONS.md", archive_name, ruling, write=False
    )
    head = require_git_success(run_git(project, "rev-parse", "HEAD"), "resolve HEAD")
    parent = require_git_success(
        run_git(project, "rev-parse", f"{head}^"), "resolve abandon checkpoint parent"
    )
    try:
        checkpoint = isolation_checkpoint(
            project,
            parent,
            f"build: abandon milestone {slug}",
            f"Why: {ruling}",
            [".project"],
        )
    except IsolationError as error:
        raise ArchiveError(f"completed abandon checkpoint is invalid: {error}") from error
    return {
        "archive": configured,
        "carried_forward": pending_audit_count(archive / "research"),
        "commit": checkpoint["commit"],
        "status": checkpoint["status"],
    }


def abandon(repo: Path, slug: str, reason: str) -> dict:
    project = repo.resolve()
    active_root = require_project_layout(project)
    requested_slug = normalized_slug(slug)
    ruling = " ".join(reason.split())
    if not ruling:
        raise ArchiveError("milestone abandon requires a non-empty --reason ruling")
    journal_path = abandon_journal_path(project)
    if journal_path.is_symlink():
        raise ArchiveError(f"abandon journal must not be a symlink: {journal_path}")
    journal = read_abandon_journal(journal_path) if journal_path.is_file() else None
    if journal_path.exists() and journal is None:
        raise ArchiveError(f"abandon journal must be a real file: {journal_path}")
    if journal is not None:
        require_abandon_request(project, journal, requested_slug, ruling)
    else:
        state, _, _ = strict_state(project)
        if state.phase == "roadmap":
            with discussion_lock(active_root):
                return completed_abandon(
                    project, active_root, requested_slug, ruling, state
                )
    with discussion_lock(active_root):
        journal, carried_forward = abandon_locked(
            project,
            active_root,
            requested_slug,
            ruling,
            journal_path,
            journal,
        )

    try:
        state, _, _ = strict_state(project)
        if state.phase == "build":
            transition_state(
                project,
                expected={
                    "phase": "build",
                    "status": journal["build_status"],
                    "milestone": journal["slug"],
                    "branch": journal["branch"],
                    "archive": journal["archive"],
                },
                changes={
                    "phase": "roadmap",
                    "status": "active",
                    "milestone": None,
                    "archive": None,
                },
                event=(
                    f"milestone abandoned: {journal['slug']}; "
                    f"archive: {journal['archive']}; ruling: {journal['ruling']}"
                ),
            )
        elif not (
            state.phase == "roadmap"
            and state.status == "active"
            and state.milestone is None
            and state.branch == journal["branch"]
            and state.archive is None
        ):
            raise ArchiveError("abandon transaction has an invalid finalized STATE.md")

        finalized_state, _, _ = strict_state(project)
        require_transaction_context(project, finalized_state, ("roadmap",))
        checkpoint = isolation_checkpoint(
            project,
            journal["expected_head"],
            f"build: abandon milestone {journal['slug']}",
            f"Why: {journal['ruling']}",
            [".project"],
        )
    except (PipelineStateError, IsolationError) as error:
        raise ArchiveError(f"abandon finalization failed: {error}") from error

    journal_path.unlink()
    return {
        "archive": journal["archive"],
        "carried_forward": carried_forward,
        "commit": checkpoint["commit"],
        "status": checkpoint["status"],
    }


def abandon_locked(
    project: Path,
    active_root: Path,
    slug: str,
    ruling: str,
    journal_path: Path,
    journal: Optional[dict],
) -> tuple[dict, int]:
    state_path = active_root / "STATE.md"
    state_temporary = active_root / STATE_TEMP_NAME

    parsed_state, _, loaded_state_path = strict_state(project)
    if loaded_state_path.resolve() != state_path.resolve():
        raise ArchiveError("strict STATE.md loader returned an unexpected path")
    if not is_real_file(active_root / "ROADMAP.md"):
        raise ArchiveError(
            "milestone abandon requires program flow: missing .project/ROADMAP.md"
        )
    require_transaction_context(project, parsed_state, ("build", "roadmap"))
    if journal is None:
        if parsed_state.phase != "build" or parsed_state.status not in {"active", "blocked"}:
            raise ArchiveError(
                f"milestone abandon is not valid in state: "
                f"{parsed_state.phase}/{parsed_state.status}"
            )
        expected_slug = milestone_slug(parsed_state)
        if slug != expected_slug:
            raise ArchiveError(
                f"--slug {slug!r} does not match normalized "
                f"STATE.milestone {expected_slug!r}"
            )
        archive = resolved_archive_target(project, slug, parsed_state)
        configured = archive.relative_to(project).as_posix()
        expected_head = require_git_success(
            run_git(project, "rev-parse", "HEAD"), "resolve abandon base"
        )
        journal = {
            "schema": ABANDON_JOURNAL_SCHEMA,
            "repo": str(project),
            "slug": slug,
            "ruling": ruling,
            "expected_head": expected_head,
            "archive": configured,
            "branch": parsed_state.branch,
            "build_status": parsed_state.status,
            "abandoned_on": date.today().isoformat(),
        }
        write_abandon_journal(journal_path, journal)
    else:
        require_abandon_request(project, journal, slug, ruling)
        if parsed_state.branch != journal["branch"]:
            raise ArchiveError("STATE.branch differs from the abandon journal")

    configured = journal["archive"]
    if parsed_state.phase == "roadmap":
        archive = archive_from_state(project, configured)
        if not (
            parsed_state.status == "active"
            and parsed_state.milestone is None
            and parsed_state.archive is None
        ):
            raise ArchiveError("abandon transaction has an invalid finalized STATE.md")
        if archive.is_symlink() or not archive.is_dir():
            raise ArchiveError("abandoned archive is missing during checkpoint recovery")
        validate_abandon_manifest(
            archive,
            journal["slug"],
            journal["ruling"],
            journal["abandoned_on"],
        )
        update_abandoned_roadmap(
            active_root / "ROADMAP.md", archive.name, journal["slug"], configured
        )
        append_abandon_lesson(
            active_root / "LESSONS.md", archive.name, journal["ruling"]
        )
        require_clean_active_root(active_root, archive)
        return journal, pending_audit_count(archive / "research")

    if (
        parsed_state.status != journal["build_status"]
        or parsed_state.milestone != journal["slug"]
        or parsed_state.branch != journal["branch"]
    ):
        raise ArchiveError("build STATE.md differs from the abandon journal")
    update_abandoned_roadmap(
        active_root / "ROADMAP.md",
        PurePosixPath(configured).name,
        journal["slug"],
        configured,
        write=False,
    )
    if parsed_state.archive is not None:
        relative_archive = archive_relative_from_state(parsed_state.archive)
        require_archive_milestone(relative_archive.name, parsed_state)
        if parsed_state.archive != configured:
            raise ArchiveError("STATE.archive differs from the abandon journal")
        require_uncommitted_archive(project, configured)
    if state_temporary.exists() or state_temporary.is_symlink():
        state_temporary.unlink()

    archive = persisted_archive(project, state_path, slug, parsed_state)
    if archive.relative_to(project).as_posix() != configured:
        raise ArchiveError("persisted archive differs from the abandon journal")
    require_archive_milestone(archive.name, parsed_state)
    archive.mkdir(parents=True, exist_ok=True)
    manifest_temporary = archive / MANIFEST_TEMP_NAME
    if manifest_temporary.exists() or manifest_temporary.is_symlink():
        manifest_temporary.unlink()

    require_safe_carry_inputs(active_root, archive)
    remove_interrupted_carry_copy(active_root, archive)
    remove_interrupted_discussion_copies(active_root, archive)
    finish_discussion_reconciliation(active_root, archive)
    require_complete_abandon_inputs(active_root, archive)
    require_canonical_abandon_inputs(active_root, archive)
    require_safe_move_inputs(active_root, archive)
    reconcile_append_only_discussion(active_root, archive)
    for name in TRANSACTION_DIRECTORIES:
        move_directory(active_root / name, archive / name)

    carried_forward = copy_pending_audits(active_root, archive)

    write_abandon_manifest(
        archive,
        journal["slug"],
        journal["ruling"],
        journal["abandoned_on"],
    )
    validate_abandon_manifest(
        archive,
        journal["slug"],
        journal["ruling"],
        journal["abandoned_on"],
    )
    update_abandoned_roadmap(
        active_root / "ROADMAP.md", archive.name, journal["slug"], configured
    )
    append_abandon_lesson(
        active_root / "LESSONS.md", archive.name, journal["ruling"]
    )
    require_clean_active_root(active_root, archive)
    return journal, carried_forward


run_git = _common.run_git
reviewed_head_covers = _common.reviewed_head_covers
run_command = _common.run_command


def require_git_success(result: subprocess.CompletedProcess, action: str) -> str:
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise ArchiveError(f"{action} failed: {detail}")
    return result.stdout.strip()


def archive_is_committed(project: Path, configured: str) -> bool:
    return run_git(project, "cat-file", "-e", f"HEAD:{configured}").returncode == 0


def require_uncommitted_archive(project: Path, configured: str) -> None:
    if archive_is_committed(project, configured):
        raise ArchiveError("current archive is already committed; run validate instead")


def require_clean_older_archives(project: Path, configured: str) -> None:
    result = run_git(
        project,
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        "--ignored=matching",
        "--",
        ".project/archive",
        ".project/publications",
    )
    if result.returncode != 0:
        require_git_success(result, "inspect archive worktree status")
    status = result.stdout
    current_prefix = f"{configured}/"
    dirty = set()
    ignored_current = set()
    current_files = {f"{configured}/{name}" for name in archive_file_inventory(project / configured)}
    for record in status.split("\0"):
        has_status = len(record) > 3 and record[2] == " "
        code = record[:2] if has_status else ""
        path = record[3:] if has_status else record
        if code == "!!" and _common.is_ignored_junk(project / path) and path not in current_files:
            continue  # Ignored OS junk never ships and is not an artifact.
        if code == "!!" and (
            path == ".project/archive/"
            or path == configured
            or path.startswith(current_prefix)
        ):
            ignored_current.add(path)
        if (
            path.startswith(".project/archive/")
            and path != configured
            and not path.startswith(current_prefix)
        ):
            dirty.add(path)
        if (path.startswith('.project/publications/')
                and not path.startswith('.project/publications/' + Path(configured).name + '/')):
            dirty.add(path)
    if ignored_current:
        raise ArchiveError(
            f"ignored current archive paths would be omitted from shipment: "
            f"{', '.join(sorted(ignored_current))}"
        )
    if dirty:
        raise ArchiveError(f"dirty older archive paths block shipment: {', '.join(sorted(dirty))}")


def require_canonical_archive(archive: Path) -> None:
    missing = [relative for relative in REQUIRED_ARCHIVE_FILES if not is_real_file(archive / relative)]
    if not canonical_task_files(archive / "tasks"):
        missing.append("tasks/T###-slug.md")
    if not canonical_wave_files(archive / "review"):
        missing.append("review/wave-N.cycleC.md")
    plan = archive / "plan" / "PLAN.md"
    for directory in DIRECTORIES_TO_ARCHIVE:
        path = archive / directory
        if path.is_symlink() or not path.is_dir():
            missing.append(f"{directory}/")
    if missing:
        raise ArchiveError(f"canonical archive artifacts are missing: {', '.join(sorted(set(missing)))}")
    require_plan_panel_evidence(
        plan.read_text(encoding="utf-8"),
        archive / "review" / "PLAN-PANEL.md",
        archive / "review" / "PLAN-PANEL.skipped.json",
    )
    discussion = archive / "discuss"
    if discussion.exists() or discussion.is_symlink():
        validate_discussion_directory(discussion)


def require_clean_active_root(active_root: Path, archive: Path) -> None:
    pending = {audit.name: audit for audit, _ in pending_audits(archive / "research")}
    # Persistent project metadata ships but never archives with a milestone.
    allowed = {"STATE.md", "REPOSITORY.md", "MEMBERS.md", "archive", "LESSONS.md", "PARKING.md", "next", "publications"}
    publications = active_root / "publications"
    if publications.exists() or publications.is_symlink():
        if publications.is_symlink() or not publications.is_dir():
            raise ArchiveError("publications must be a real directory")
        try:
            if __package__:
                from . import pr_editorial
            else:
                import pr_editorial
            for path in publications.rglob('*'):
                if path.is_symlink():
                    raise ValueError('publication paths must not be symlinks')
                if path.is_file():
                    if path.suffix != '.json':
                        raise ValueError('unexpected publication file: ' + path.name)
                    pr_editorial.validate_document(json.loads(pr_editorial.regular(path).read_text(encoding='utf-8')))
        except ValueError as error:
            raise ArchiveError(str(error)) from error
    for name in ("config.json", "model-policy.json"):
        path = active_root / name
        if path.exists() or path.is_symlink():
            if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
                raise ArchiveError(f"project settings must be a regular unlinked file: {path}")
            allowed.add(name)
    if (active_root / "CHARTER.md").is_file():
        # Program flow: these persist at the .project/ top level.
        allowed |= {"CHARTER.md", "ROADMAP.md", "SYNTHESIS.md", "program"}
    active_research = active_root / "research"

    if pending:
        allowed.add("research")
        entries = sorted(
            path.name for path in active_research.iterdir() if not _common.is_ignored_junk(path)
        ) if active_research.is_dir() and not active_research.is_symlink() else []
        inexact = [
            name for name, archived_audit in pending.items()
            if (active_research / name).is_symlink()
            or not (active_research / name).is_file()
            or not filecmp.cmp(active_research / name, archived_audit, shallow=False)
        ]
        if inexact or entries != sorted(pending):
            name = (inexact or list(pending))[0]
            raise ArchiveError(
                f"pending {carry_label(name)} rulings lack an exact active carry-forward copy"
            )
    elif active_research.exists() or active_research.is_symlink():
        raise ArchiveError("active research exists without a pending carry-forward queue")

    # Ignored, untracked non-pipeline entries (.DS_Store) never ship; pipeline entries block even when ignored.
    visible = _common.git_visible_entries(active_root)
    unexpected = sorted(
        path.name for path in active_root.iterdir()
        if path.name not in allowed and (path.name in PROJECT_ENTRIES or path.name in visible)
    )
    if unexpected:
        raise ArchiveError(f"unexpected active .project paths remain: {', '.join(unexpected)}")


def require_stageable_carry_forward(project: Path, archive: Path) -> None:
    for audit, _ in pending_audits(archive / "research"):
        carry_path = f".project/research/{audit.name}"
        tracked = run_git(project, "ls-files", "--error-unmatch", "--", carry_path)
        if tracked.returncode == 0:
            continue
        if tracked.returncode != 1:
            require_git_success(tracked, "inspect active carry-forward tracking status")
        ignored = run_git(project, "check-ignore", "-q", "--no-index", "--", carry_path)
        if ignored.returncode == 0:
            suffix = "" if audit.name == _common.DOCS_AUDIT_FILENAME else f": {carry_path}"
            raise ArchiveError(f"ignored active carry-forward is not tracked and would be omitted{suffix}")
        if ignored.returncode != 1:
            require_git_success(ignored, "inspect active carry-forward ignore status")


def require_committed_carry_forward(project: Path, configured: str, archive: Path, ref: str) -> None:
    for audit, _ in pending_audits(archive / "research"):
        active_blob = require_git_success(
            run_git(project, "rev-parse", "--verify", f"{ref}:.project/research/{audit.name}"),
            "verify committed carry-forward",
        )
        archived_blob = require_git_success(
            run_git(
                project,
                "rev-parse",
                "--verify",
                f"{ref}:{configured}/research/{audit.name}",
            ),
            "verify archived carry-forward",
        )
        if active_blob != archived_blob:
            raise ArchiveError(f"committed carry-forward differs from the archived {audit.name}")


def prepared_transaction(
    repo: Path,
    phases: Sequence[str],
    must_be_uncommitted: bool = False,
    *, historical: bool = False,
) -> tuple:
    project = repo.resolve()
    active_root = require_project_layout(project)
    state_path = active_root / "STATE.md"

    state, _, loaded_state_path = strict_state(project)
    if loaded_state_path.resolve() != state_path.resolve():
        raise ArchiveError("strict STATE.md loader returned an unexpected path")
    require_transaction_context(project, state, phases, historical=historical)

    configured = state.archive
    if configured is None:
        raise ArchiveError("STATE.md does not name the archive transaction")
    relative_archive = archive_relative_from_state(configured)
    require_archive_milestone(relative_archive.name, state)
    if must_be_uncommitted:
        require_uncommitted_archive(project, configured)
    archive = archive_from_state(project, configured)
    if archive.is_symlink() or not archive.is_dir() or not (archive / "MANIFEST.md").is_file():
        raise ArchiveError("archive or MANIFEST.md is missing")
    if (archive / MANIFEST_TEMP_NAME).exists() or (archive / MANIFEST_TEMP_NAME).is_symlink():
        raise ArchiveError("interrupted manifest temporary file remains; rerun prepare")

    require_canonical_archive(archive)
    require_clean_active_root(active_root, archive)
    archived_files, reviewed_head = validate_manifest(project, archive, state)
    try:
        _common.validate_migration(project, configured)
    except ValueError as error:
        raise ArchiveError(str(error)) from error
    return project, active_root, state, configured, archive, archived_files, reviewed_head


def preflight(repo: Path) -> dict:
    project = repo.resolve()
    active_root = require_project_layout(project)
    configured = strict_state(project)[0].archive
    current = (archive_from_state(project, configured)
               if configured and not archive_is_committed(project, configured) else None)
    prune_host_scratch(active_root, current)
    project, _, state, configured, archive, _, reviewed_head = prepared_transaction(
        repo,
        ("ship", "shipped"),
        must_be_uncommitted=True,
    )
    phase = state.phase
    status = state.status
    if (phase, status) not in {("ship", "active"), ("shipped", "done")}:
        raise ArchiveError("archive preflight requires ship/active or uncommitted shipped/done")
    require_pre_pr_closed(project)
    require_stageable_carry_forward(project, archive)
    require_clean_older_archives(project, configured)
    settings_path = project / '.project/config.json'
    previous = run_git(project, 'show', 'HEAD:.project/config.json')
    old_settings = json.loads(previous.stdout) if previous.returncode == 0 else {}
    current_settings = json.loads(settings_path.read_text(encoding='utf-8')) if settings_path.exists() else {}
    for settings in (old_settings, current_settings):
        if not isinstance(settings, dict):
            raise ArchiveError('project settings must be an object')
        settings.pop('editorial_language', None)
    if old_settings != current_settings:
        raise ArchiveError('only editorial language may change in settings during ship')
    head = require_git_success(run_git(project, "rev-parse", "HEAD"), "resolve preflight HEAD")
    if not reviewed_head_covers(project, reviewed_head, head):
        raise ArchiveError(
            f"FINAL.md Reviewed HEAD {reviewed_head} does not match current HEAD {head}; "
            f"{_common.RUNTIME_PIN_ALLOWANCE}"
        )
    return {
        "archive": configured,
        "carried_forward": pending_audit_count(archive / "research"),
    }


def require_canonical_commit_body(
    project: Path,
    commit: str,
    canonical_subject: str,
    expected_body: str,
    label: str,
) -> None:
    message = require_git_success(
        run_git(project, "show", "-s", "--format=%s%x00%b", commit),
        f"inspect {label} commit message",
    )
    subject, separator, body = message.partition("\x00")
    if not separator:
        raise ArchiveError(f"{label} commit message is malformed")
    if subject != canonical_subject:
        raise ArchiveError(f"{label} commit subject must be {canonical_subject!r}")
    if body.strip() != expected_body.strip():
        raise ArchiveError(f"{label} commit body does not match required fields")


def find_ship_commit(project: Path, archive_name: str, *, historical: bool = False) -> str:
    expected_subject = ship_subject(archive_name)
    if historical:
        # A squash preserves content but does not contain the original ship.
        # Its independently published source tag retains the full review graph.
        tag_name = f"milestone/{archive_name}"
        source_ref = "refs/tags/" + _common.source_tag_name(tag_name)
        source = run_git(project, "rev-parse", "--verify", "--quiet", f"{source_ref}^{{commit}}")
        if source.returncode == 0:
            try:
                fields = pipeline_git._milestone_tag_fields(project, "refs/tags/" + tag_name)
            except pipeline_git.PipelineGitError as error:
                raise ArchiveError(str(error)) from error
            if (fields.get("Source-Tag") != _common.source_tag_name(tag_name)
                    or fields.get("Ship") != source.stdout.strip()
                    or not (azure_repos.valid_pull_request_url(fields.get("Pull-Request", ""))
                            or (fields.get("Mode") == "pull-request" and re.fullmatch(
                                r"https://github\.com/[^/]+/[^/]+/pull/[1-9][0-9]*", fields.get("Pull-Request", ""))))):
                raise ArchiveError("historical squash source does not match its milestone proof")
            problem = _common.source_tag_problem(project, tag_name, fields["Ship"], fields.get("Landing", ""), fields["Pull-Request"])
            if problem:
                raise ArchiveError(problem)
            return fields["Ship"]
    log = require_git_success(
        run_git(project, "log", *([] if historical else ["--first-parent"]),
                "--format=%H%x00%s", "HEAD"),
        "inspect HEAD history for the ship commit",
    )
    matches = []
    for record in log.splitlines():
        if "\x00" not in record:
            continue
        commit, subject = record.split("\x00", 1)
        if subject == expected_subject:
            matches.append(commit)
    if not matches:
        raise ArchiveError(f"no commit with exact subject {expected_subject!r} in HEAD history")
    if len(matches) != 1:
        raise ArchiveError(
            f"multiple commits with exact subject {expected_subject!r} in HEAD history"
        )
    return matches[0]


def validate_shipped_roadmap(text: str, state: PipelineState, archive: str) -> None:
    if state.milestone is None or state.branch is None:
        raise ArchiveError("shipped program state must name milestone and branch")
    lines = text.splitlines()
    headings = [
        (index, match)
        for index, line in enumerate(lines)
        if (match := ROADMAP_HEADING_PATTERN.fullmatch(line)) is not None
    ]
    matches = [item for item in headings if item[1].group(2) == state.milestone]
    if len(matches) != 1:
        raise ArchiveError("ROADMAP.md must contain one shipped milestone entry")
    start, heading = matches[0]
    end = next((index for index, _ in headings if index > start), len(lines))
    expected_id = milestone_id(milestone_number(state.branch))
    if heading.group(1) != expected_id:
        raise ArchiveError("ROADMAP.md shipped milestone id differs from STATE.branch")
    section = lines[start:end]
    statuses = [line.split(":", 1)[1].strip() for line in section if line.startswith("Status:")]
    archives = [line.split(":", 1)[1].strip() for line in section if line.startswith("Archive:")]
    if statuses != ["shipped"] or archives != [archive]:
        raise ArchiveError("ROADMAP.md must record Status: shipped and the exact Archive")


def member_ship_rows(project: Path, archive: Path, ship_commit: str) -> list:
    """Ship body member lines, bound to the archived lock order and FINAL.md member heads."""
    if __package__:
        from . import check_handoffs
        from .pipeline_git import ship_member_rows
    else:
        import check_handoffs
        from pipeline_git import ship_member_rows
    message = require_git_success(run_git(project, "show", "-s", "--format=%B", ship_commit), "inspect ship body")
    rows = ship_member_rows(message)
    lock = archive / "build" / "members.json"
    locked = [entry["name"] for entry in json.loads(lock.read_text(encoding="utf-8"))["members"]] if lock.is_file() else []
    try:
        heads = check_handoffs.member_reviewed_heads((archive / "review" / "FINAL.md").read_text(encoding="utf-8"),
                                                     "FINAL.md")
    except check_handoffs.HandoffError as error:
        raise ArchiveError(str(error)) from error
    if [row["name"] for row in rows] != locked or {row["name"]: row["reviewed_head"] for row in rows} != heads:
        raise ArchiveError("ship commit member lines must name each locked member at its FINAL.md reviewed HEAD")
    return rows


def tag_metadata_fields(project: Path, tag_ref: str) -> dict[str, str]:
    """The Key: value fields of an annotated milestone tag's message."""
    message = require_git_success(
        run_git(project, "for-each-ref", "--format=%(contents)", tag_ref),
        "inspect milestone tag",
    )
    fields: dict[str, str] = {}
    for line in message.splitlines():
        match = re.fullmatch(r"(Mode|Pull-Request|Ship|Landing): (.+)", line)
        if match:
            if match.group(1) in fields:
                raise ArchiveError("milestone tag repeats metadata")
            fields[match.group(1)] = match.group(2)
    return fields


def accept_rebased_ship(
    project: Path, archive: Path, ship_commit: str, reviewed_head: str
) -> Optional[str]:
    """Accept the rebased ship copy a rebase merge landed, keyed by the milestone tag.

    Historical validation only (issue #450): after a rebase merge the landed
    ship copy's parent is never the reviewed HEAD, so the strict check cannot
    pass over landed history. Acceptance requires the milestone tag to name
    exactly this commit as its Landing, the original ship commit the tag
    names to still resolve, the strict invariant re-proven against the
    original ship's parent, and the rebase replay to hold. Returns the tag's
    original Ship sha, or None when the landing is not a proven rebase: a
    landing whose originals no longer resolve anywhere is refused, because
    the per-task landing proofs elsewhere in validation pin the original
    commits and a tag receipt alone cannot carry a full validation.
    """
    tag_ref = f"refs/tags/milestone/{archive.name}"
    if run_git(project, "rev-parse", "--verify", "--quiet", tag_ref).returncode != 0:
        return None
    try:
        fields = tag_metadata_fields(project, tag_ref)
    except ArchiveError:
        return None
    if fields.get("Mode") != "pull-request":
        return None
    original = fields.get("Ship")
    if not original or fields.get("Landing") != ship_commit:
        return None
    if run_git(project, "cat-file", "-e", f"{original}^{{commit}}").returncode != 0:
        return None
    original_parent = require_git_success(
        run_git(project, "rev-parse", f"{original}^"), "resolve original ship parent"
    )
    if not reviewed_head_covers(project, reviewed_head, original_parent):
        return None
    if _common.rebase_landing_problem(project, original, ship_commit) is not None:
        return None
    return original


def validate(repo: Path, *, historical: bool = False) -> dict:
    project, _, state, configured, archive, archived_files, reviewed_head = prepared_transaction(
        repo,
        ("shipped",),
        historical=historical,
    )
    if state.status != "done":
        raise ArchiveError("STATE.md is not shipped/done")

    project_status = require_git_success(
        run_git(project, "status", "--porcelain", *(["--", ".project"] if historical else [])),
        "inspect worktree status")
    if project_status:
        raise ArchiveError("ship transaction worktree is not clean")

    ship_commit = find_ship_commit(project, archive.name, historical=historical)

    parents = require_git_success(
        run_git(project, "rev-list", "--parents", "-n", "1", ship_commit),
        "inspect ship commit parents",
    ).split()
    if len(parents) != 2:
        raise ArchiveError("ship commit must have exactly one parent")

    changed_paths = require_git_success(
        run_git(
            project,
            "diff-tree",
            "--root",
            "--no-commit-id",
            "--name-only",
            "--no-renames",
            "-r",
            ship_commit,
        ),
        "inspect ship commit paths",
    ).splitlines()
    outside_project = [path for path in changed_paths if not path.startswith(".project/")]
    if outside_project:
        raise ArchiveError(f"ship commit changes paths outside .project: {', '.join(outside_project)}")

    archive_prefix = f"{configured}/"
    older_archive_changes = [
        path
        for path in changed_paths
        if path.startswith(".project/archive/") and not path.startswith(archive_prefix)
    ]
    if older_archive_changes:
        raise ArchiveError(f"ship commit mutates an older archive: {', '.join(older_archive_changes)}")

    allowed_active_prefixes = tuple(f".project/{name}/" for name in TRANSACTION_DIRECTORIES)
    persistent_program_files = set()
    charter_path = project / ".project" / "CHARTER.md"
    roadmap_path = project / ".project" / "ROADMAP.md"
    if charter_path.is_symlink() or (charter_path.exists() and not charter_path.is_file()):
        raise ArchiveError("CHARTER.md must be a real file")
    if roadmap_path.is_symlink() or (roadmap_path.exists() and not roadmap_path.is_file()):
        raise ArchiveError("ROADMAP.md must be a real file")
    program_ship = is_real_file(charter_path)
    if program_ship:
        persistent_program_files = {
            ".project/CHARTER.md",
            ".project/ROADMAP.md",
            ".project/SYNTHESIS.md",
        }
    unexpected_project_paths = [
        path
        for path in changed_paths
        if path != ".project/STATE.md"
        and path != ".project/LESSONS.md"
        and path != ".project/config.json"
        and not path.startswith(f".project/publications/{archive.name}/")
        and path not in persistent_program_files
        and not path.startswith(archive_prefix)
        and not path.startswith(allowed_active_prefixes)
    ]
    if unexpected_project_paths:
        raise ArchiveError(
            f"ship commit changes unexpected .project paths: {', '.join(unexpected_project_paths)}"
        )
    if '.project/config.json' in changed_paths:
        before = run_git(project, 'show', f'{ship_commit}^:.project/config.json')
        after = require_git_success(run_git(project, 'show', f'{ship_commit}:.project/config.json'), 'read project settings')
        old_settings = json.loads(before.stdout) if before.returncode == 0 else {}
        new_settings = json.loads(after)
        for settings in (old_settings, new_settings):
            if not isinstance(settings, dict):
                raise ArchiveError('project settings must be an object')
            settings.pop('editorial_language', None)
        if old_settings != new_settings:
            raise ArchiveError('only editorial language may change in settings during ship')

    required_paths = {
        ".project/STATE.md",
        f"{configured}/MANIFEST.md",
        *(f"{configured}/{path}" for path in archived_files),
    }
    if program_ship:
        required_paths.add(".project/ROADMAP.md")
    missing_from_commit = sorted(required_paths - set(changed_paths))
    if missing_from_commit:
        raise ArchiveError(
            f"ship commit does not record the complete transaction: {', '.join(missing_from_commit)}"
        )
    require_committed_carry_forward(project, configured, archive, ship_commit)

    members = member_ship_rows(project, archive, ship_commit)
    ship_parent = require_git_success(run_git(project, "rev-parse", f"{ship_commit}^"), "resolve ship parent")
    rebased_ship: Optional[str] = None
    if not reviewed_head_covers(project, reviewed_head, ship_parent):
        rebased_ship = (
            accept_rebased_ship(project, archive, ship_commit, reviewed_head)
            if historical else None
        )
        if rebased_ship is None:
            raise ArchiveError(
                f"FINAL.md Reviewed HEAD {reviewed_head} does not match ship parent {ship_parent}; "
                f"{_common.RUNTIME_PIN_ALLOWANCE}"
            )
    require_canonical_commit_body(
        project,
        ship_commit,
        ship_subject(archive.name),
        ship_commit_body(configured, reviewed_head, members),
        "ship",
    )

    archive_in_parent = run_git(project, "cat-file", "-e", f"{ship_commit}^:{configured}")
    if archive_in_parent.returncode == 0:
        raise ArchiveError("current archive was already committed before the ship commit")

    committed_state = require_git_success(
        run_git(project, "show", f"{ship_commit}:.project/STATE.md"),
        "read committed STATE.md",
    )
    current_state = (project / ".project" / "STATE.md").read_text(
        encoding="utf-8"
    ).strip()
    if committed_state != current_state:
        raise ArchiveError("ship commit does not contain the shipped state transaction")
    if program_ship:
        committed_roadmap = require_git_success(
            run_git(project, "show", f"{ship_commit}:.project/ROADMAP.md"),
            "read committed ROADMAP.md",
        )
        validate_shipped_roadmap(committed_roadmap, state, configured)

    manifest_path = f"{ship_commit}:{configured}/MANIFEST.md"
    require_git_success(run_git(project, "cat-file", "-e", manifest_path), "verify committed manifest")

    project_drift = require_git_success(
        run_git(project, "diff", "--name-only", ship_commit, "HEAD", "--", ".project"),
        "inspect .project history after the ship commit",
    )
    if project_drift:
        raise ArchiveError(
            ".project changed in history after the ship commit: "
            + ", ".join(project_drift.splitlines())
            + f"; run: git -C {project} revert <commits after {ship_commit[:12]} that touch .project>"
        )

    result = {"archive": configured, "commit": ship_commit}
    if rebased_ship is not None:
        result["rebased_ship"] = rebased_ship
    if members:
        result["members"] = members
    return result


DEFER_EVENT_PREFIX = "final gap deferred by owner ruling: "


def require_finished_deferrals(review: Path) -> None:
    """Refuse an archive while an owner deferral is still journaled as recording."""
    check_handoffs = _deferral_handoffs()
    try:
        deferrals = check_handoffs.read_deferrals(review, f".project/review/{check_handoffs.DEFERRAL_NAME}")
    except check_handoffs.HandoffError as error:
        raise ArchiveError(str(error)) from error
    unfinished = [str(entry["id"]) for entry in deferrals if entry["status"] != "recorded"]
    if unfinished:
        raise ArchiveError(
            f"owner deferral {', '.join(unfinished)} is unfinished; rerun archive_milestone.py defer-gap "
            "with the same ruling file before the archive"
        )


def _deferral_handoffs():
    if __package__:
        from . import check_handoffs
    else:
        try:
            import check_handoffs
        except ImportError:  # pragma: no cover - package import used by tests
            from scripts import check_handoffs
    return check_handoffs


def _deferral_ruling(path: Path, check_handoffs) -> tuple:
    """The owner's ruling file: {"verbatim", "gaps": [{"gap", "class", "accept_risk"?, "sha256"}]}."""
    try:
        ruling = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ArchiveError(f"cannot read the deferral ruling {path}: {error}") from error
    if not isinstance(ruling, dict):
        raise ArchiveError("the deferral ruling must be a JSON object")
    verbatim = ruling.get("verbatim")
    if not isinstance(verbatim, str) or not verbatim.strip():
        raise ArchiveError("a deferral needs the owner's words verbatim; an agent never defers a finding")
    # Kept as written; only the one-line Log and MANIFEST projections normalize whitespace.
    verbatim = verbatim.strip()
    rows = ruling.get("gaps")
    if not isinstance(rows, list) or not rows:
        raise ArchiveError("the deferral ruling must list the gaps the owner defers")
    requested = {}
    for row in rows:
        number = row.get("gap") if isinstance(row, dict) else None
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise ArchiveError("each deferred gap needs its final-gap number")
        if number == 1:
            raise ArchiveError(
                "final-gap-1.md is the project Verify, which is never deferred; a failing project Verify "
                "takes the patch route (an owner-diagnosed host failure takes prepare-final --rerun)"
            )
        if number in requested:
            raise ArchiveError(f"final-gap-{number}.md is listed twice")
        risk_class = row.get("class")
        if risk_class not in check_handoffs.DEFERRAL_CLASSES:
            raise ArchiveError(
                f"final-gap-{number}.md class must be one of {', '.join(check_handoffs.DEFERRAL_CLASSES)}"
            )
        accept_risk = row.get("accept_risk", False)
        if not isinstance(accept_risk, bool):
            raise ArchiveError(f"final-gap-{number}.md accept_risk must be true or false")
        if risk_class in check_handoffs.DEFERRAL_RISK_CLASSES and not accept_risk:
            raise ArchiveError(
                f"final-gap-{number}.md is a {risk_class} finding: deferring it needs the owner's accept_risk"
            )
        shown = row.get("sha256")
        if not isinstance(shown, str) or not re.fullmatch(r"[0-9a-f]{64}", shown):
            raise ArchiveError(
                f"final-gap-{number}.md needs the sha256 of the gap file the owner was shown "
                "(sha256sum of .project/review/final-gap-N.md)"
            )
        requested[number] = {"class": risk_class, "accept_risk": accept_risk, "sha256": shown}
    return verbatim, requested


def _final_verdicts(check_handoffs, final_text: str) -> dict:
    criteria = check_handoffs._strip_comments(check_handoffs._section(final_text, "Success criteria"))
    blocks = list(re.finditer(r"(?m)^### (?P<id>SC[1-9]\d*) — .+$", criteria))
    verdicts = {}
    for index, heading in enumerate(blocks):
        end = blocks[index + 1].start() if index + 1 < len(blocks) else len(criteria)
        verdicts[heading.group("id")] = check_handoffs._source_field(
            criteria[heading.end():end], "Verdict", f"FINAL.md {heading.group('id')}")
    return verdicts


def _current_patch_findings(project: Path, check_handoffs, head: str) -> Optional[str]:
    """PATCH-FINDINGS.md as ship step 6 wrote it at this HEAD, or None when absent or older."""
    path = project / ".project" / "review" / "PATCH-FINDINGS.md"
    if not path.is_file() or path.is_symlink():
        return None
    text = _common.read_user_text(path)
    try:
        if check_handoffs._reviewed_head(text, "PATCH-FINDINGS.md") != head:
            return None
    except check_handoffs.HandoffError:
        return None
    return text


def defer_gaps(repo: Path, ruling_path: Path) -> dict:
    """Record the owner's deferral of blocked final gap findings that lie outside the approved contract.

    Leaves INTENT.md, PLAN.md, tasks and wave reviews untouched. Writes
    review/deferred-gaps.json (journaled per entry), rewrites the derived
    FINAL.md Overall verdict line, withdraws the PATCH-FINDINGS.md that ship
    wrote for exactly these findings, and returns ship to active. A rerun
    finishes an interrupted deferral and is a no-op after a finished one.
    """
    check_handoffs = _deferral_handoffs()
    project = repo.resolve()
    active_root = require_project_layout(project)
    state, state_text, _ = strict_state(project)
    if (state.phase, state.status) not in {("ship", "active"), ("ship", "blocked")} or state.archive is not None:
        raise ArchiveError(
            "an owner deferral is recorded only at ship/active or ship/blocked, before the archive transaction; "
            f"STATE is {state.phase}/{state.status}"
        )
    verbatim, requested = _deferral_ruling(ruling_path, check_handoffs)
    review = active_root / "review"
    record_path = review / check_handoffs.DEFERRAL_NAME
    final_path = review / "FINAL.md"
    try:
        final_text = check_handoffs._read(project, ".project/review/FINAL.md")
        gaps = check_handoffs.final_gap_texts(project)
        existing = check_handoffs.read_deferrals(review, f".project/review/{check_handoffs.DEFERRAL_NAME}")
        head = require_git_success(run_git(project, "rev-parse", "--verify", "HEAD"), "read HEAD")
        if check_handoffs._reviewed_head(final_text, "FINAL.md") != head:
            raise ArchiveError("FINAL.md Reviewed HEAD is not the current HEAD; the deferral binds the reviewed findings")
        member_heads = check_handoffs.member_reviewed_heads(final_text, "FINAL.md")
        if member_heads != check_handoffs._member_tips(project):
            raise ArchiveError("FINAL.md Member reviewed HEAD lines are not the locked member heads")
        verdicts = _final_verdicts(check_handoffs, final_text)
    except check_handoffs.HandoffError as error:
        raise ArchiveError(f"the final review is not valid for a deferral: {error}") from error
    failing = [f"{criterion} is {verdict}" for criterion, verdict in verdicts.items() if verdict != "met"]
    if failing:
        raise ArchiveError(
            "; ".join(failing) + " in FINAL.md: a success criterion is never deferred. Only $gsd-path-define "
            "changes one (an INTENT.md correction through build recovery); a failing criterion takes the patch route"
        )
    entries = [dict(entry) for entry in existing]
    pending = [entry for entry in entries if entry["status"] == "recording"]
    try:
        already_bound = check_handoffs.bind_deferred_gaps(gaps, existing)
    except check_handoffs.HandoffError as error:
        raise ArchiveError(f"the final review is not valid for a deferral: {error}") from error
    deferred_ids = []
    for number, choice in sorted(requested.items()):
        text = gaps.get(number)
        if text is None:
            raise ArchiveError(f"final-gap-{number}.md does not exist")
        if check_handoffs._line_value(text, "Gap verdict:") != "blocked":
            raise ArchiveError(f"final-gap-{number}.md does not block; only a blocked gap finding is deferred")
        if hashlib.sha256((review / f"final-gap-{number}.md").read_bytes()).hexdigest() != choice["sha256"]:
            raise ArchiveError(
                f"final-gap-{number}.md changed since the owner was shown it (sha256 differs); "
                "show the owner the current report and record a new ruling"
            )
        digest = check_handoffs.text_sha256(text)
        match = next((entry for entry in entries if entry["gap"] == number and entry["gap_text_sha256"] == digest),
                     None)
        if match is None and number in already_bound:
            raise ArchiveError(
                f"final-gap-{number}.md is already deferred as {already_bound[number]} (its reviewer declares "
                "Deferred finding); list only the blocking gaps no deferral binds"
            )
        if match is not None:
            if (match["ruling"], match["class"], match["accept_risk"]) != (verbatim, choice["class"],
                                                                         choice["accept_risk"]):
                raise ArchiveError(
                    f"final-gap-{number}.md is already deferred as {match['id']} with another ruling; "
                    + ("rerun with that ruling file to finish it" if match["status"] == "recording"
                       else "that deferral stands")
                )
            deferred_ids.append(match["id"])
            continue
        finding = check_handoffs._section(text, "Finding")
        entries.append({
            "id": f"D{len(entries) + 1:03d}", "status": "recording", "gap": number,
            "risk": check_handoffs._line_value(text, "Risk:"), "reviewed_head": head,
            "member_heads": member_heads, "gap_text_sha256": digest, "gap_text": text,
            "found": check_handoffs._source_field(finding, "Found", f"final-gap-{number}.md"),
            "fix_direction": check_handoffs._source_field(finding, "Fix direction", f"final-gap-{number}.md"),
            "class": choice["class"], "accept_risk": choice["accept_risk"], "ruling": verbatim,
            "final_text_sha256": check_handoffs.text_sha256(final_text), "recorded": date.today().isoformat(),
        })
        deferred_ids.append(entries[-1]["id"])
    if len(entries) > len(existing) and _common.lens_enforced_for(active_root, "defer"):
        # Only a new admission needs its lens event; resuming or repeating one reuses it.
        if __package__:
            from . import pipeline_state as state_module
        else:
            import pipeline_state as state_module
        requirement = _common.lens_requirement(
            state_module._log_events(state_text), "defer", consumed=(DEFER_EVENT_PREFIX,))
        if requirement:
            raise ArchiveError(requirement)
    unfinished = [entry["id"] for entry in pending if entry["id"] not in deferred_ids]
    if unfinished:
        raise ArchiveError(
            f"deferral {', '.join(unfinished)} is unfinished; rerun defer-gap with its own ruling file first"
        )
    prospective = [dict(entry, status="recorded") for entry in entries]
    final_after = re.sub(r"(?m)^Overall verdict:[ \t]*`?blocked`?[ \t]*(<!--.*?-->[ \t]*)?$",
                         "Overall verdict: pass", final_text, count=1)
    try:
        bound = check_handoffs.bind_deferred_gaps(gaps, prospective)
        unbound = sorted(number for number, text in gaps.items()
                         if number not in bound and check_handoffs._line_value(text, "Gap verdict:") == "blocked")
        if unbound:
            raise ArchiveError(
                "final-gap-" + ", final-gap-".join(str(number) for number in unbound)
                + " still blocks: defer every blocking gap finding in one ruling, or take the patch route for "
                "all of them"
            )
        check_handoffs.validate_final_content(
            check_handoffs.final_contract(project), final_after, gaps, deferrals=prospective)
    except check_handoffs.HandoffError as error:
        raise ArchiveError(f"the final review is not valid for a deferral: {error}") from error
    findings = _current_patch_findings(project, check_handoffs, head)
    if findings is not None:
        # Every row must be exactly one deferred gap's current finding (locator, evidence, fix direction).
        rows = {}
        for number in requested:
            text = gaps[number]
            finding = check_handoffs._section(text, "Finding")
            rows[f".project/review/final-gap-{number}.md"] = (
                f"Risk: {check_handoffs._line_value(text, 'Risk:')}",
                check_handoffs._source_field(finding, "Found", f"final-gap-{number}.md"),
                check_handoffs._source_field(finding, "Fix direction", f"final-gap-{number}.md"),
            )
        for _heading, block in check_handoffs._finding_blocks(findings):
            expected = rows.get(check_handoffs._field(block, "Source").strip("`"))
            if expected is None or (check_handoffs._field(block, "Locator"), check_handoffs._field(block, "Evidence"),
                                    check_handoffs._field(block, "Fix direction")) != expected:
                raise ArchiveError(
                    "PATCH-FINDINGS.md lists a finding this ruling does not defer; defer every blocking finding, "
                    "or take the patch route for all of them"
                )

    # Journal first: an interrupted deferral routes to this command, never to patch planning.
    if entries != existing:
        review.mkdir(parents=True, exist_ok=True)
        _common.atomic_write(record_path, json.dumps(
            {"schema": check_handoffs.DEFERRAL_SCHEMA, "deferrals": entries}, indent=2, ensure_ascii=False) + "\n")
    if final_after != final_text:
        _common.atomic_write(final_path, final_after)
    if findings is not None:
        relative = ".project/review/PATCH-FINDINGS.md"
        committed = run_git(project, "show", f"HEAD:{relative}")
        if committed.returncode == 0:
            _common.atomic_write(project / relative, committed.stdout)
        else:
            (project / relative).unlink()
    gap_names = ", ".join(f"{identifier} final-gap-{entry['gap']}" for identifier in deferred_ids
                          for entry in entries if entry["id"] == identifier)
    event = f"{DEFER_EVENT_PREFIX}{gap_names}; ruling: {' '.join(verbatim.split())}"
    if __package__:
        from . import pipeline_state as state_events
    else:
        import pipeline_state as state_events
    # Only this milestone's Log counts: an identical ruling of an earlier milestone is history.
    if event not in _common.milestone_log_events(state_events._log_events(state_text)):
        transition_state(
            project,
            {"phase": "ship", "status": state.status, "branch": state.branch, "archive": state.archive},
            {"status": "active"}, event)
    if any(entry["status"] != "recorded" for entry in entries):
        _common.atomic_write(record_path, json.dumps(
            {"schema": check_handoffs.DEFERRAL_SCHEMA, "deferrals": prospective}, indent=2,
            ensure_ascii=False) + "\n")
    return {"status": "deferred", "deferrals": deferred_ids, "record": str(record_path),
            "final": str(final_path), "state": "ship/active",
            "next": "run check_handoffs.py final, then the ship lenses and the archive question (ship step 7)"}


def parser() -> argparse.ArgumentParser:
    argument_parser = argparse.ArgumentParser(description=__doc__)
    subparsers = argument_parser.add_subparsers(dest="command", required=True)

    prepare_parser = subparsers.add_parser("prepare", help="prepare or resume an archive transaction")
    prepare_parser.add_argument("--repo", required=True, type=Path)
    prepare_parser.add_argument("--slug", required=True)

    preflight_parser = subparsers.add_parser(
        "preflight",
        help="validate the prepared transaction before the ship commit",
    )
    preflight_parser.add_argument("--repo", required=True, type=Path)

    manifest_parser = subparsers.add_parser(
        "render-manifest",
        help="render the current uncommitted archive manifest from validated evidence",
    )
    manifest_parser.add_argument("--repo", required=True, type=Path)

    validate_parser = subparsers.add_parser("validate", help="validate the committed ship transaction")
    validate_parser.add_argument("--repo", required=True, type=Path)

    validate_integrated_parser = subparsers.add_parser(
        "validate-integrated",
        help=(
            "validate the committed ship transaction and its default-branch integration; "
            "pull-request mode requires origin network access"
        ),
    )
    validate_integrated_parser.add_argument("--repo", required=True, type=Path)
    validate_integrated_parser.add_argument("--slug", required=True)
    validate_integrated_parser.add_argument(
        "--historical",
        action="store_true",
        help=(
            "validate from the landed default branch after the milestone closed "
            "(the bound branch may be gone; a rebase-merged landing is proven "
            "through the milestone tag)"
        ),
    )

    refresh_parser = subparsers.add_parser(
        "refresh-origin",
        help="fetch origin, refresh origin/HEAD, and mirror published milestone tags",
    )
    refresh_parser.add_argument("--repo", required=True, type=Path)

    close_members_parser = subparsers.add_parser(
        "close-members",
        help="after preflight, integrate each locked member in lock order before the ship commit",
    )
    close_members_parser.add_argument("--repo", required=True, type=Path)
    close_members_parser.add_argument(
        "--adopt-landed-member",
        action="append",
        default=[],
        metavar="MEMBER=SHA",
        help=(
            "user-approved recovery for a member whose reviewed HEAD already reached its "
            "default branch outside Path; MEMBER=SHA names the live default-branch tip "
            "to adopt as the landing"
        ),
    )

    close_members_parser.add_argument(
        "--accept-policy-bypass",
        action="append",
        default=[],
        metavar="MEMBER=RULING.json",
        help=(
            "owner ruling that accepts a member PR completed with an Azure policy bypass; the JSON names "
            "member, pull_request (URL), reviewed_head, landing and verbatim, and must match the landing"
        ),
    )

    integrate_parser = subparsers.add_parser(
        "integrate",
        help="resume and publish the shipped milestone integration",
    )
    integrate_parser.add_argument("--repo", required=True, type=Path)
    integrate_parser.add_argument("--slug", required=True)
    integrate_parser.add_argument(
        "--adopt-published-bound",
        metavar="SHA",
        help=(
            "user-approved recovery when origin's bound branch is a strict ancestor "
            "of the ship commit (a build task pushed it as a deploy pin, #464); "
            "the 40-hex SHA must equal the live remote tip exactly; the publish "
            "fast-forwards under the existing exact lease. Direct integration only"
        ),
    )

    defer_parser = subparsers.add_parser(
        "defer-gap",
        help="record the owner's deferral of blocked final gap findings outside the approved contract",
    )
    defer_parser.add_argument("--repo", required=True, type=Path)
    defer_parser.add_argument(
        "--ruling", required=True, type=Path,
        help='JSON file outside .project/: {"verbatim": "<owner words>", "gaps": [{"gap": N, "class": ..., '
             '"accept_risk": false, "sha256": "<sha256sum of final-gap-N.md as shown to the owner>"}]}',
    )

    abandon_parser = subparsers.add_parser(
        "abandon",
        help="abandon the active build milestone and archive its partial artifacts",
    )
    abandon_parser.add_argument("--repo", required=True, type=Path)
    abandon_parser.add_argument("--slug", required=True)
    abandon_parser.add_argument("--reason", required=True)

    abandon_integration_parser = subparsers.add_parser(
        "abandon-integration",
        help=(
            "close an unmerged published pull request, rewind the bound branch, "
            "and route the failing forge check to patch planning"
        ),
    )
    abandon_integration_parser.add_argument("--repo", required=True, type=Path)
    abandon_integration_parser.add_argument("--slug", required=True)
    abandon_integration_parser.add_argument(
        "--finding",
        required=True,
        help="one verbatim line of the failing required check's output",
    )
    return argument_parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    arguments = parser().parse_args(argv)
    try:
        if arguments.command in {
            "validate-integrated",
            "refresh-origin",
            "integrate",
            "close-members",
            "abandon-integration",
        }:
            if __package__:
                from . import integration
            else:
                import integration
        if arguments.command == "prepare":
            result = prepare(arguments.repo, arguments.slug)
        elif arguments.command == "render-manifest":
            result = render_manifest(arguments.repo)
        elif arguments.command == "preflight":
            result = preflight(arguments.repo)
        elif arguments.command == "abandon":
            result = abandon(arguments.repo, arguments.slug, arguments.reason)
        elif arguments.command == "defer-gap":
            result = defer_gaps(arguments.repo, arguments.ruling)
        elif arguments.command == "abandon-integration":
            result = integration.abandon_integration(
                arguments.repo, arguments.slug, arguments.finding
            )
        elif arguments.command == "validate-integrated":
            result = integration.validate_integrated(
                arguments.repo, arguments.slug, historical=arguments.historical
            )
        elif arguments.command == "refresh-origin":
            result = integration.refresh_origin(arguments.repo)
        elif arguments.command == "close-members":
            adopt: dict[str, str] = {}
            for item in arguments.adopt_landed_member:
                name, separator, sha = item.partition("=")
                if not name or not separator or not re.fullmatch(r"[0-9a-f]{40}", sha):
                    parser_error = (
                        f"--adopt-landed-member expects MEMBER=SHA (40-hex), got {item!r}"
                    )
                    print(parser_error, file=sys.stderr)
                    return 2
                adopt[name] = sha
            bypass: dict[str, dict] = {}
            for item in arguments.accept_policy_bypass:
                name, separator, path = item.partition("=")
                try:
                    ruling = json.loads(Path(path).read_text(encoding="utf-8")) if name and separator else None
                except (OSError, ValueError) as error:
                    print(f"--accept-policy-bypass cannot read {path!r}: {error}", file=sys.stderr)
                    return 2
                if not isinstance(ruling, dict) or name in bypass:
                    print(f"--accept-policy-bypass expects one MEMBER=RULING.json per member, got {item!r}",
                          file=sys.stderr)
                    return 2
                bypass[name] = ruling
            result = integration.close_members(arguments.repo, adopt=adopt or None, bypass=bypass or None)
        elif arguments.command == "integrate":
            adopt_bound = arguments.adopt_published_bound
            if adopt_bound is not None:
                adopt_bound = adopt_bound.lower()
            if adopt_bound is not None and not re.fullmatch(r"[0-9a-f]{40}", adopt_bound):
                print(
                    f"--adopt-published-bound expects a 40-hex SHA, got {adopt_bound!r}",
                    file=sys.stderr,
                )
                return 2
            result = integration.integrate(arguments.repo, arguments.slug, adopt_bound)
        else:
            result = validate(arguments.repo)
    except (ArchiveError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    from _common import cli_receipt

    raise SystemExit(cli_receipt(main))
