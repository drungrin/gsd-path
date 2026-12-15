# Fork history

This file tracks differences in [this fork](https://github.com/drungrin/gsd-path)
from [upstream GSD Path](https://github.com/open-gsd/gsd-path), including changes
that can be proposed upstream independently.

Current fork version: **1.7.1.101**. Upstream package base: **1.7.1**.

## Version policy

Versions use `X.Y.Z.N`. The first three components follow the upstream version
most recently synchronized into this fork. The fourth component is a monotonically
increasing fork revision. Local features and fixes increment only that revision;
an upstream sync changes the first three components without resetting it.
A maintenance release takes the next revision on a branch cut from an earlier
release, for a consumer that cannot take main in the middle of a milestone.
It contains only the changes its entry names, and main records it here.

This is a fork version format, not npm SemVer. Each fork release is published
on npm as `@drungrin/gsd-path` by `node scripts/dev/publish_fork.mjs`, with the
npm version `X.Y.Z-fork.N` under the `latest` dist-tag; the published
`package.json` keeps `X.Y.Z.N` in `gsdPathVersion`, which the installer, the
runtime store, and the update check read. So `npx @drungrin/gsd-path@latest`
installs the same version string, runtime pin, and digest as a source checkout
install. The upstream npm release workflow, conventional-commit bump helper,
and npm release notes remain specific to the upstream package. A Git push does
not publish an npm package or create a release tag. Keep upstream release
records in `CHANGELOG.md`; record fork changes here.

## 1.7.1.101 — 2026-12-15

Upstream package base remains `1.7.1`; the fork revision advances from 100 to 101.

Fork-only (native dispatch and the named late wave panel are fork features; no upstream submission):
- [`667754aa — preserve retired native member attempts`](https://github.com/drungrin/gsd-path/commit/667754aa)
- [`6bd9d367 — settle blocked native serial attempts`](https://github.com/drungrin/gsd-path/commit/6bd9d367)
- [`72b469d2 — settle native serial blocks with legacy drivers`](https://github.com/drungrin/gsd-path/commit/72b469d2)
- [`2634d5b7 — admit a build status move in the late panel window`](https://github.com/drungrin/gsd-path/commit/2634d5b7)

A member retry at the same base no longer loses the dispatch record of an attempt retired before `finish`; the retry receives a new record only after retirement, and `finish` settles the legacy record of a retired member sidecar.

A native coordinator serial task whose child really returned `blocked` is settled with `isolation.py settle-blocked-serial` from the pinned runtime (`status_runtime.py --runtime-path`), so a predecessor skill driver can use it. The parent attests the observed terminal handback. The command settles only that exact attempt, retires an untouched prepared Verify sidecar, and never runs Verify, lands, edits primary files or authorizes a retry. Removing the primary patch, returning the task to `pending` and a new attempt each need their own owner ruling.

Stopping to ask the owner records `build/blocked`, and resuming records `build/active` again, so the named late wave panel proof refused every owed panel that waited for a ruling. The proof now compares the STATE text around a single `active` or `blocked` status line. Any other header change, a rewritten Log, another status value, more than one status line, or a line the STATE parser would split still refuses, and the run still requires `build/active`.

Known limit: the status line must have a literal space after `status:`; a tab still refuses (fail-closed).

These four commits ran in the silogica-ai-orchestrator M022 runtime pin (patch `2634d5b7`) from the late panel through ship and integration.

Validation on main with the four commits: 4,266 Python tests across eight shards (41 skipped), 503 daemon tests (13 skipped), 124 Node tests (one skipped), resource synchronization (659 resources), and `check:locks` passed.

## 1.7.1.100 — 2026-12-13

Upstream package base remains `1.7.1`; the fork revision advances from 99 to 100.

- [`760fb7b8 — recover approved surface delimiters before plan approval`](https://github.com/drungrin/gsd-path/commit/760fb7b8) (fork recovery transaction checks and synthetic fixtures; no upstream submission).

A roadmap entry and its derived intent can carry identical prose whose comma-separated surface list is misread by both early gates. The structural plan gate then rejects the intended headings. This is the same late-detection class as 1.7.1.83, but guessing at conjunctions would split names that legitimately contain them. A future format change should let Roadmap and Define present parsed labels to the owner before approval; this release does not change parsing or templates.

`pipeline_state.py normalize-surfaces --repo <root> --surface <label> ...` previews a punctuation-only repair on the active bound branch at `plan/active`, before the first approval checkpoint. Explicitly supplied labels must reconstruct the old line exactly, round-trip through the existing parser after serialization, and match the draft plan's blocks. Applying the returned digest changes only the active roadmap entry's and intent's `Surfaces:` lines. The same digest can finish the second write after interruption between the two replacements; stale previews refuse. Historical `bind-next` receipts are not active recovery journals. The normal structural gate, configured panel and owner approval still run. No broader rewrite, undo, lookahead, patch plan or build-recovery path is supported. The default fork updater's phase window is unchanged; installing solely the runtime uses the documented explicit pre-approval installer path.

Validation: 4,258 Python tests across eight shards (41 skipped), 503 daemon tests (13 skipped), 124 Node tests (one skipped), resource synchronization (659 resources), and `check:locks` passed. The synthetic regression checks the old gate failure, both byte-exact replacements, retry after one write, a retired handoff receipt, and refusal of stale previews, active handoffs or approved plans.

## 1.7.1.99 — 2026-12-13

Upstream package base remains `1.7.1`. The fork revision continues from 98 to 99.

Fork-only (upstream main has neither the member rebase adoption helper nor
the member port adoption helper):
- [`c1556390 — prove archived adoption receipts through the squash source tag`](https://github.com/drungrin/gsd-path/commit/c15563905dc7bee4beb0eec4b4f4f0fef6f45e8f)
- [`0e4dae59 — trust a squash source only through its milestone tag proof`](https://github.com/drungrin/gsd-path/commit/0e4dae59115914d2e4a0b9ead3d7d3f2cf46fa49)

### Member adoption proof after a squash integration

- The proofs of a member rebase adoption and of a member port adoption
  searched only HEAD history for the helper's adoption commit. A squash
  integration of the coordinator has one parent, so that commit stays
  reachable only through the annotated `milestone-source/<archive>` tag.
- `bind-next` switched to the next milestone's branch and then failed in
  member retirement with "member rebase receipt has no recorded owner
  adoption commit". Status reported the shipped milestone as unverified.
- For an archived project root, both proofs now also search the history of
  the squash source. The source counts only when
  `find_ship_commit(historical=True)` proves it through the
  `milestone/<archive>` tag, as historical archive validation does, and when
  the source commit archives the same receipt. The checks on the adoption
  commit are unchanged. The live `.project` root still reads only HEAD.
- Recurrence: this is the second fix of a check that needs the shipped
  milestone's history in HEAD after a squash integration (the first was
  1.6.2.36). Per the fork rule, the decision went to the owner with the
  panel (codex, agy). The owner approved one rule for the history of an
  archived milestone, in place of fixes per check, for the next release.

Validation:
- The three positive tests fail without the change, one of them with the
  consumer's exact refusal. Read-only against the blocked consumer, the fixed
  runtime reports the shipped milestone as verified and the pinned runtime
  reports the refusal.
- The full Python suite ran in eight parallel shards: 4,254 tests, no
  failures (41 skipped). The daemon suite (503, 13 skipped), Node tests (124,
  one skipped), resource synchronization (659) and `check:locks` passed.
- A panel (codex, agy) reviewed the first commit; the second commit answers
  its finding that the proof accepted any local annotated source tag.

Known limits:
- After member retirement, the archived member task proof still reads the
  member bound branch that retirement deleted. Status shows the shipped
  milestone as unverified between `bind-next` and the next-milestone
  transition, for every landing shape. The transition does not depend on it.
- A consumer stopped in the middle of the handoff cannot take this runtime
  through its router: the pinned guard accepts only helpers of the pinned
  runtime, `bind-next` needs a clean tree at the recorded base, and
  `consumer_upgrade.py apply` runs only after the transition. The consumer
  that hit this resumes `bind-next` once from this release outside the agent
  guard, by the owner's authorization, and takes the pin at the next
  milestone's inspect.
- On resume, `bind-next` runs member retirement again even when its journal
  says `retired`, and it refuses when the default branch moved after the
  switch.
- `pipeline_diagnose` still recommends the ship validators while the route
  is `resume-next-handoff`.

## 1.7.1.98 — 2026-12-13

Upstream package base remains `1.7.1`. The fork is synchronized through
upstream `main` commit
[`44e7bbf2`](https://github.com/open-gsd/gsd-path/commit/44e7bbf245e42b1a39706a4fae21133c5a2811d6)
(87 commits after the previous sync point `040bfae2`, 49 of them without
merges). The fork revision continues from 97 to 98.

Implementation:
- [`466d67b8 — synchronize upstream main`](https://github.com/drungrin/gsd-path/commit/466d67b84b0b97b52b895233e7cc527242d62e6d)
  — a merge commit. Its conflict resolutions and the fork adaptations listed
  below are fork only.
- [`cd8d501d — keep a merged branch pull request eligible so its moved head is refused`](https://github.com/drungrin/gsd-path/commit/cd8d501d8d1774d48c82ef9f53bc12d9332b1bef)
  — applies upstream: #574 made `find_pull_request` skip every closed pull
  request from the bound branch, although its comment names only closed
  unmerged ones. A merged pull request whose head moved then no longer
  reached the "head is not the ship commit" refusal. Its test uses the fork's
  branch name and needs the upstream name before submission.
- [`27a925bf — adapt upstream dispatch tests`](https://github.com/drungrin/gsd-path/commit/27a925bf71e36be473c3e7ed2c73031378cf03c0)
  — fork only.

### Upstream changes now included

- Define asks where each success criterion's evidence will run (#591).
- Planning: the planner searches the file kinds that consume a changed
  behaviour before naming `files` (#590); brief lint checks `path:line`
  citations and warns on a multi-line Verify that only reports its last
  command (#586).
- Research: the gate reports every evidence format error in one pass (#587).
- Review: passing wave, final and gap review examples, validated by the
  handoff gates (#596); plan approval checks the plan-panel evidence and the
  wave gate checks wave-cycle names (#594); a wave panel merge reads each
  family review from a copy kept beside its dispatch record, so it can rerun
  after a failed checkpoint (#594, #565).
- Build:
  - `dispatch_driver.py verify` runs a task Verify in its worktree, marked as
    not evidence (#595);
  - `activate-task --reauthorize --reason` re-arms a coordinator task after an
    environmental finish failure (#597);
  - a refused worktree creation stops before the round enters (#581);
  - a task title that starts or ends with a quote reads the same in the wave
    gate and in completion (#564);
  - the driver reloads `archive_milestone` before `discussion_validate` from
    an older pinned runtime (#598).
- Lookahead: `pipeline_state.py open-lookahead` creates `.project/next` (#589).
- Closed milestone: the guard allows more read-only command forms (#593).
- Ship: `archive_milestone.py abandon-integration` closes an unmerged GitHub
  pull request whose required check failed and routes the milestone to patch
  (#574); `pipeline_git.py closeout-main` and `retire-maintenance` (#512);
  routing continues after an abandon that left a closed recovery (#586).
- Program: independent milestones of one repository build in parallel clones
  with a shared local queue (#611).
- Hosts: OpenCode invokes `@path` (#592); opt-in Codex setup for existing
  projects (#609); the daemon re-probes a card when Git state changes (#588)
  and trusts the macOS system roots (#600).

### Fork rules kept over upstream

- Wave panel family reports stay in `review/` (fork 1.6.1.7, `c78a2103`).
  Upstream #594 deletes them after the merge because its wave gate refuses
  them; the fork gate accepts them as auxiliary evidence. The fork takes the
  saved copies that make a rerun possible and drops the deletion. Absent
  families are not saved, and a late panel proves the saved bytes against its
  collection receipt. Upstream's partial-delete test does not apply.
- Planner `files`: the fork's pinned-test rule (1.6.2.34) stays. A test is not
  added to `files` only because it pins a changed shape; #590's search now
  covers non-test kinds, and tests, mocks and seeding helpers follow the
  pinned-test rule.
- Withdrawn tombstones: the fork's fix (`3af985b1`) and upstream #579 treated
  the same completion refusal. Upstream's filter in `archived_wave_tasks` is
  kept, and the Intent coverage check accepts a cited tombstone's row. Both
  test sets pass.
- Fork branch names and PR text stay. Upstream code and tests that merged
  without a textual conflict assumed upstream names or the PR credit line:
  - `program.py` (#611) named bound branches `gsd-path/M00N`; it now uses
    `pipeline_git.bound_branch_name`;
  - the `abandon-integration` branch error names `feature/milestone-NNN`;
  - the abandon, closeout, lookahead, program, parallel-cycle, worktree probe
    and reauthorization tests use fork branch, task and verify names, and the
    abandon fixture uses the editorial PR body.
- Coordinator reauthorization (#597) imports `dispatch_ledger`, which the
  pinned runtime ships, instead of `dispatch_driver`, which it does not, as
  member reauthorization already did. It works from a pinned runtime.
- `dispatch_ledger.py` carries upstream's native-activation changes (#597:
  a new base after a failed parallel attempt opens a new attempt; the record
  names its agent), because the fork moved those functions there.
- Ship and WORKFLOW text keep the fork's Azure and squash rules; the
  `abandon-integration` paragraph is limited to GitHub origins, because the
  helper closes the pull request through the GitHub API and refuses Azure.
- `create_named_worktree` keeps the fork's `reflog` parameter and takes
  upstream's keyword `checkout`.

Validation:
- The full Python suite ran in eight parallel shards: 4,237 tests, no
  failures (41 skipped). The daemon suite (503, 13 skipped), Node tests (124,
  one skipped), resource synchronization (659) and `check:locks` passed.

Known limits:
- `abandon-integration` has no Azure path.
- The worktree probe recognizes a sandbox refusal by Git's English
  permission messages. On a localized host it still refuses and stops, but
  without the sandbox explanation line; the probe tests pin `LC_ALL=C`.
- The parallel milestone mode (#611) is upstream's single-repository mode. It
  does not replace `gsd-path-workspaces` for coordinator programs.

## 1.7.1.97 — 2026-12-11

Upstream package base remains `1.7.1`. The fork revision continues from 96 to 97.

Main carries the three fixes of the maintenance releases 1.7.1.94 through
1.7.1.96 (branch `chore/runtime-1-7-1-89-absent-lease`, cut from 1.7.1.89).
Their entries below describe the behavior and the known limits. Main records
the maintenance branch with an `ours` merge, and also records the 1.7.1.93
maintenance entry that main had not carried.

Fork-only (upstream main has neither the member rebase adoption helper nor
wave panel gates on `fix-tasks`):
- [`b7d8537e — bind create-only rebase authorization to the remote lease`](https://github.com/drungrin/gsd-path/commit/b7d8537e)
  (maintenance: `178205f9`, 1.7.1.94)
- [`c1518f4d — recover a named wave panel skipped before its repair tasks`](https://github.com/drungrin/gsd-path/commit/c1518f4d)
  (maintenance: `d0bb3aee`, 1.7.1.95)
- [`ea2f74ef — admit a pin-only runtime commit before a late wave panel`](https://github.com/drungrin/gsd-path/commit/ea2f74ef)
  (maintenance: `c29fc1cd`, 1.7.1.96)

Recurrence: 1.7.1.96 fixes a refusal that 1.7.1.95 introduced; both treat a
wave panel owed after its review base.

Validation on main with the three fixes:
- The full Python suite ran in eight parallel shards: 4,107 tests, no
  failures. The daemon suite (496, 13 skipped), Node tests (122, one
  skipped), resource synchronization (639) and `check:locks` passed.

Known limits: those of the 1.7.1.94 through 1.7.1.96 entries.

## 1.7.1.96 — 2026-12-11 (maintenance)

Maintenance release from 1.7.1.95, with no intervening main changes.
Upstream package base remains 1.7.1. Source installation only.

- `c29fc1cd` — admit a pin-only runtime commit before a late wave panel.
  Fork-only, like 1.7.1.95. The runtime that carries the recovery is
  selected by a commit of `.gsd-path/runtime.json` after the repair tasks;
  1.7.1.95 refused that commit. A pin committed with any other path still
  refuses, and an uncommitted pin still blocks.

Validation on the maintenance base with the fix: all eight Python shards
(4087 tests), Node tests (118 passed, one skipped), daemon tests (496 run,
13 skipped), resource sync and lock checks passed.

## 1.7.1.95 — 2026-12-11 (maintenance)

Maintenance release from 1.7.1.94, with no intervening main changes.
Upstream package base remains 1.7.1. Source installation only.

- `d0bb3aee` — recover a named wave panel skipped before its repair tasks.
  Fork-only: upstream main does not gate `fix-tasks` on wave panels.
- `fix-tasks` refuses before any write while the blocked cycle's configured
  panel is owed, so repair tasks can no longer land ahead of it.
- When a named panel on a `full` wave was skipped and only bookkeeping
  landed after the canonical review's base, `--publication-head` on
  `isolate-verify`, `stage-review`, `collect-artifact` and the driver's
  `panel` action (with `--review-base`) runs the native panel late: each
  sidecar stays at the review base, and only the family reports and the
  merged panel publish at the proven later HEAD in one checkpoint. Any other
  change after the base refuses. A plain `panel` refuses once the canonical
  review is committed. Forensics resumes an interrupted late collection.

Validation on the maintenance base with the fix: all eight Python shards
(4086 tests), Node tests (118 passed, one skipped), daemon tests (496 run,
13 skipped), resource sync and lock checks passed.

## 1.7.1.94 — 2026-12-10 (maintenance)

Maintenance release from 1.7.1.89, with no intervening main changes.
Upstream package base remains 1.7.1. Source installation only.

- `178205f9abfbc162fb5e47a358cee37d9997447d` — bind create-only member rebase
  authorization to an absent remote ref. Fork-only: upstream main does not
  have the member rebase adoption helper.
- `--require-absent-remote` refuses a new update lease if the remote branch
  appears before apply, preserves the restriction on resume, and does not
  treat another publisher's same-tip creation as this transaction's push.
  When the attempt definitively created nothing, abort preserves the remote
  branch and cleans up only the local transaction. For an interrupted
  `prepared` stage, abort and preview again before a new create-only apply.

Validation on the maintenance base with the fix: all eight Python shards,
Node tests (118 passed, one skipped), daemon tests (496 run, 13 skipped),
resource sync and lock checks passed.

## 1.7.1.93 — 2026-12-08 (maintenance)

A maintenance release on the branch `chore/runtime-1-7-1-87-maintenance`:
1.7.1.87 plus the plan gate fix for landed tasks, for a consumer pinned to
1.7.1.87 in a patch plan at ship. It excludes 1.7.1.88 through 1.7.1.92.
Upstream package base remains `1.7.1`. The fork revision continues from 92
to 93.

Fix (applies upstream as is; not submitted):
- [`47e57f39 — stop re-judging a landed task's Verify in later plan gates`](https://github.com/drungrin/gsd-path/commit/47e57f39)
  (main: `dd2afdba`, released in 1.7.1.92)

### A landed fix task blocked every later patch plan

- `validate_plan` ran "Verify must name a path from files" on a landed
  build-time fix task whose Verify names its files only inside a quoted
  program. Editing the landed brief breaks its landing proof, so the plan
  could not pass. The gate now skips the Verify checks for `done` and
  `withdrawn` tasks. See the 1.7.1.92 entry on main.

Validation:
- `tests/test_handoffs.py` (216 tests, the new landed-task test included).
- The full Python suite ran in eight parallel shards (4,067 tests) with no
  failures; the daemon suite (496, 13 skipped), Node tests (119, one
  skipped), resource synchronization (639) and `check:locks` passed.

## 1.7.1.92 — 2026-12-08

Upstream package base remains `1.7.1`. The fork revision continues from 91 to 92.

Fix:
- [`dd2afdba — stop re-judging a landed task's Verify in later plan gates`](https://github.com/drungrin/gsd-path/commit/dd2afdba)
  — applies upstream as is: `upstream/main` runs the same Verify loop over
  every task in `validate_plan`. Not submitted upstream.

### A landed fix task blocked every later patch plan

- In a consumer's ship, a patch plan reopened after the project Verify
  failed. The plan gate refused a landed build-time fix task (opened from a
  wave review finding, so it never passed a plan gate): its Verify named its
  `files` only inside a quoted `python3 -c '…open("…")…'` program and as a
  module name, which the "Verify must name a path from files" rule cannot
  see.
- Editing the landed brief was not a way out: the landing proof compares the
  current task blob with the blob of its landing commit ("current done task
  differs from its landing commit"), so any byte change makes its evidence
  `missing` and blocks recovery, prepare-final and the archive. The plan
  could not pass at all.
- `validate_plan` now skips the Verify checks (path naming and "must not copy
  Project verify") for tasks whose status is `done` or `withdrawn`, the way
  `check_task_briefs.py` already treats a landed brief as immutable history.
  Coverage rows are still required for every task; a missing row is added to
  PLAN.md.
- Not a recurrence of a fork decision: the rule and the loop come from
  upstream.

Validation:
- `tests/test_handoffs.py::test_plan_keeps_a_landed_task_verify_as_history`
  fails on the old code and passes on the new one. The consumer's working
  PLAN.md and tasks, copied to a scratch root, pass `validate_plan` with the
  new code (52 tasks, 88 rows) and fail on the old one with the same error.
- Review by codex and agy: agy had no findings; codex's three findings are
  follow-ups (a landed member task's Verify text is not among the member
  immutable fields; a planner-forged `withdrawn` tombstone, which predates
  this change; the brief lint still resolves Verify paths of a withdrawn
  task).
- The full Python suite ran in eight parallel shards (4,102 tests) with no
  failures; the daemon suite (496, 13 skipped), Node tests (122, one
  skipped), resource synchronization (639) and `check:locks` passed.

Known limits: the codex follow-ups above.

## 1.7.1.91 — 2026-12-07

Upstream package base remains `1.7.1`. The fork revision continues from 90 to 91.
First fork release published on npm, as `@drungrin/gsd-path@1.7.1-fork.91`.

Feature:
- [`09fde948 — publish the fork to npm as @drungrin/gsd-path`](https://github.com/drungrin/gsd-path/commit/09fde948)
  — fork-only: upstream publishes its own `@opengsd/gsd-path` with SemVer
  versions and has no `gsdPathVersion` field or fork publish script.

### The fork could only be installed from a source checkout

- npm rejects `X.Y.Z.N`, so the fork had no npm package, and every
  installed runtime hint (`check_update.py`, the installer help, the
  runtime migration error, the member hook command in the router skill)
  sent users to upstream's `npx @opengsd/gsd-path@latest`, which installs
  upstream code over a fork install.
- `node scripts/dev/publish_fork.mjs [--dry-run] [-- <npm args>]` packs
  HEAD, writes a staged `package.json` with version `X.Y.Z-fork.N`,
  `gsdPathVersion: "X.Y.Z.N"` and no development scripts or dependencies,
  installs the staged package into a scratch Claude skills root and
  requires its `VERSION` stamp to be `X.Y.Z.N`, then runs
  `npm publish --access public --tag latest` (npm requires an explicit tag
  for a prerelease version). Without `--dry-run` it refuses a dirty tree
  or a HEAD other than `chore(fork): release X.Y.Z.N`. The repository's
  `package.json` keeps `X.Y.Z.N`.
- The installer (`install.mjs`, `install.py`), `runtime_store.py` and
  `check_update.py` read `gsdPathVersion` before `version`. An npm install
  therefore stamps `X.Y.Z.N`, and its runtime pin and digest equal a
  source checkout install of the same release, so `upgrade_window.py` and
  `consumer_upgrade.py` keep working unchanged. The update check queries
  `@drungrin/gsd-path` and compares `X.Y.Z.N`.
- `package.json` is now `@drungrin/gsd-path` with the fork's repository
  URLs; install docs (README, QUICK, FULL, DOCS, UPDATE, HOOKS) and the
  installed hints use `npx @drungrin/gsd-path@latest`. `CLAUDE.md` adds the
  publish step after each release commit, next to `announce`.

Validation:
- `tests/publish-fork.test.mjs` (version mapping and published manifest);
  `tests/install.test.mjs` and `tests/test_install.py` (an npm package
  stamps `1.7.1.90`, not `1.7.1-fork.90`);
  `tests/test_runtime_lifecycle.py` (an npm package pins the same version
  and digest as the checkout); `tests/test_check_update.py` (fork registry
  URL, `gsdPathVersion` read, `1.7.1.91` newer than `1.7.1.90`).
- A project install from a staged npm package into a scratch Git repo
  wrote `.gsd-path/runtime.json` version `1.7.1.90` and the checkout's
  digest; `publish_fork.mjs --dry-run` passed its smoke install and npm's
  dry run.
- The full Python suite ran in eight parallel shards (4,101 tests) with
  no failures; the daemon suite (496, 13 skipped), Node tests (122, one
  skipped), resource synchronization (639) and `check:locks` passed.

Limits (follow-ups):
- On npm the fork is a SemVer prerelease (`1.7.1-fork.91` sorts below
  upstream `1.7.1`); it installs through the `latest` dist-tag, so a range
  such as `^1.7.1` in a dependent package does not select it.
- The daemon (`release_source.py`, `probe.py`) still lists and suggests
  upstream `@opengsd/gsd-path` releases.
- The upstream release machinery (`release.yml`, `update_release_docs.mjs`,
  the README release-docs block, `CHANGELOG.md`) stays upstream's.
- No upstream submission (fork-only).

## 1.7.1.90 — 2026-12-06

Upstream package base remains `1.7.1`. The fork revision continues from 89 to 90.

Feature:
- [`46e41819 — let the owner defer a blocked final gap finding at ship`](https://github.com/drungrin/gsd-path/commit/46e41819)
  — fork-only: it builds on fork code that upstream main does not have
  (`check_handoffs.validate_final_content`, the parking lot, decision
  lenses). Upstream main has no deferral, waiver or accept route for a
  blocked final gap. The `pipeline_state.undo_transaction` fix inside it
  concerns the fork's pre-PR reports and does not apply upstream either.

### A blocked final gap outside the contract had no owner route

- A final gap reviewer blocked on a finding with valid evidence but outside
  the approved contract, every success criterion met. The only routes were
  a patch wave that must end in a done task, or an INTENT correction
  through `$gsd-path-define`, which invalidates the review evidence of
  every wave. Neither fits a finding the owner wants recorded and carried
  to a later milestone.
- `archive_milestone.py defer-gap --repo <root> --ruling <file>` (from
  `ship/active` or `ship/blocked`, `STATE.archive` null) records the
  owner's verbatim ruling for listed blocked gaps. The ruling file, kept
  outside `.project/`, is
  `{"verbatim": "<owner words>", "gaps": [{"gap": N, "class": "...",
  "accept_risk": false, "sha256": "<sha256 of the gap file shown>"}]}`.
  It refuses empty words, a success criterion that is not met (only
  define changes one), gap 1 (project Verify), a gap that does not block,
  a report that changed since the owner saw it, a blocking gap left
  unbound, a gap another recorded deferral already binds, a
  PATCH-FINDINGS.md row for another finding, and a security or data-loss
  finding without `accept_risk`. With `Decision lenses: enforced`, a new
  deferral needs a `defer` lens event (L1, L3, L9, L11).
- The finding stays recorded in `.project/review/deferred-gaps.json`
  (`gsd-path/deferred-gaps/v1`, text and SHA-256, journaled per entry);
  FINAL.md's derived `Overall verdict` line becomes `pass`; the
  PATCH-FINDINGS.md ship wrote for exactly these findings is withdrawn;
  STATE returns to `ship/active` with a Log event naming the ruling.
  INTENT, PLAN, tasks and wave reviews stay byte-identical. An interrupted
  deferral routes to its rerun; the rerun is idempotent.
- The final gate and the archive validators accept a blocked gap only when
  it is the deferred report itself, or a re-review at a new head that
  declares `Deferred finding: D###` with the same Risk and Fix direction;
  any other blocking finding still blocks. The MANIFEST lists every
  deferral with the ruling, an archive undo restores the record, and
  `parking.py sync` at the next define imports each deferral into the
  parking lot; intent approval and build start refuse until it is parked.
  `pr_fix_lane.py snapshot --record-only` no longer requires every gap to
  pass.
- Also fixed: `pipeline_state.undo_transaction` refused any uncommitted
  archive undo that carried admitted pre-PR reports.
- Docs: SHIP.md step 6a and the gap and final reviewer briefs, the
  gap-review, final-review and archive-manifest templates, decision-lenses
  `defer` gate, define's parking text, AGENTS.md and WORKFLOW.md.
- Recurrence: first symptom of this decision (no earlier FORK.md fix for an
  owner route around a blocked final gap). Requested by a consumer
  orchestration and approved by the owner as a fork route.

Validation:
- `tests/test_final_deferral.py` (22 tests, synthetic names): the scenario
  (defer, gate, idempotent rerun, prepare, MANIFEST, parking sync), both
  start states, crash routing, re-review at a new head, invalid
  declarations, changed gap, undo, enforced lenses, every refusal, and an
  archive with an unbound blocked gap. They fail on the code before the
  change (no `defer-gap` command).
- The full Python suite ran in eight parallel shards (4,099 tests) with
  no failures; the daemon suite (496, 13 skipped), Node tests (118, one
  skipped), resource synchronization (639) and `check:locks` passed.
- Design review by codex (gpt-6.2-sol, high) and agy
  (gemini-4-neon-medium), one round: 11 and 6 findings; 12 fixed, 3
  contested (two became follow-ups). Code review, one round: 6 and 3
  findings; 7 fixed, 1 contested, 1 follow-up.

Limits (follow-ups):
- A coordinator with members that re-enters ship after the deferral reruns
  project Verify and the final reviewer (pre-existing; the documented
  same-turn continuation avoids it).
- No marker for a pending deferral question at `ship/blocked`; a session
  lost before the owner answers takes the patch route.
- A milestone shipped with a deferral cannot enter the PR fix lane (only
  `--record-only` and the ordinary route).
- Deferring gap 2 while patching gap 3 at the first deferral is refused;
  defer at a later final review instead.
- The archive undo writes the record through a temporary file; a crash
  between create and rename leaves a file its resume refuses (same pattern
  as pre-PR reports).
- No lock against two concurrent `defer-gap` runs (contested).
- No upstream submission.

## 1.7.1.89 — 2026-12-03

Upstream package base remains `1.7.1`. The fork revision continues from 88 to 89.

Fix:
- [`dbeba534 — let add accept a member's tags from archived milestones`](https://github.com/drungrin/gsd-path/commit/dbeba534)
  — applies upstream: upstream main has the same `check_member` reserved-ref
  refusal; the commit has no fork-only code.

### `members.py add` refused a member that had already shipped

- A coordinator shipped a milestone with a member, and ship published the
  member tags `milestone/<project>-<NNN>-<slug>` (and `milestone-source/`)
  in the member repository. To change the member's recorded default branch,
  the only route is `members.py remove` then `add`. `remove` keeps those tags
  as history, and `add` then refused with "member refs collide with
  coordinator names", so a member that ever shipped could never be
  registered again.
- `add` now skips a colliding tag only when it is
  `refs/tags/milestone/<project>-<rest>` or
  `refs/tags/milestone-source/<project>-<rest>` and `<rest>` names a real
  directory (not a symlink) at `.project/archive/<rest>` in the coordinator,
  matching the archive name pattern. Reserved branches and tags with no
  archived milestone still refuse, with the same message.
- Recurrence: first fix of this check. The reason the operator had to
  re-register (recorded default branch differs from the live GitHub default)
  is the third symptom of the "integration target == GitHub default" rule;
  that decision was presented to the owner, not patched here.

Validation:
- `tests/test_members.py`: three new tests (archived tags accepted; tags of a
  non-archived milestone, including a reused number with another slug and a
  nested name, refused; a reserved branch next to an archived tag refused)
  fail on the code before the fix (6 failures with subtests).
- The full Python suite ran in eight parallel shards with no failures; the
  daemon suite (496), Node tests (118, one skipped), resource
  synchronization (639) and `check:locks` passed.
- Code review by codex (gpt-6.2-sol) and agy (gemini-4-neon-medium), one
  round: 3 and 1 findings, none taken (no concrete scenario here; see limits).

Limits (follow-ups):
- A local `milestone-source` tag that diverges from the published one is
  accepted and would make the next close-members fetch fail (codex; tags
  normally come from ship's own publication).
- During a coordinator migration, an uncommitted empty archive directory plus
  a lightweight tag for that future milestone would be accepted (codex; two
  unlikely events together).
- Removing a member before `bind-next` retires its branch still blocks its
  re-add (codex; pre-existing).
- A symlinked `.project/archive` parent is not checked (agy; the archive
  helpers already refuse it).

## 1.7.1.88 — 2026-12-02

Upstream package base remains `1.7.1`. The fork revision continues from 87 to 88.

Fix:
- [`8d25a243 — settle an orphaned native attempt before build recovery`](https://github.com/drungrin/gsd-path/commit/8d25a24346bd8e957f0e935de98ec25f02b01d91)
  — applies upstream: upstream main has the same `_settle_build_dispatch`
  refusal and the same round-only settle. The patch needs a small port,
  because upstream has no `scripts/dispatch_ledger.py`; there `ORPHANED`,
  `isolate_live` and the ledger helpers live in `dispatch_driver.py`.

### Build recovery refused a native attempt retired on the documented route

- A native coder (coordinator or member task) returned NEEDS-ORCHESTRATOR,
  and the owner ruled a contract change. The orchestrator preserved the
  attempt's diff, retired the isolate (`retire` or `retire-member-task
  --force`) and set `build/blocked`. Build recovery then refused with
  "settle dispatch records before recovery", because no retirement command
  writes an outcome. Only `dispatch_driver.py round` settled such a record,
  and from `build/blocked` the round re-enters the build and redispatches
  the old contract. Consumers hand-applied the round's own
  `outcome="blocked"` through the ledger three times.
- `begin()` now checks every recovery precondition first and settles last.
  Under one driver lock, an unsettled record is written only if it is
  exactly the round's orphan case (native, no command, pid, branch or
  finish, isolate not live) and `isolation.recover` proves nothing to
  recover for its task (no retained task branch or worktree, no member
  landing journal, no landing), with the task `pending`, or `withdrawn`
  with a citation and no retained branch or sidecar. Every other unsettled
  record still refuses, and a refusal writes no record.
- `ORPHANED` and `isolate_live` moved to `dispatch_ledger.py`, which ships
  with `build_recovery.py` in every skill; the driver imports them
  unchanged.
- Recurrence: 1.7.1.47 (`dd2aa85f`) made `finish` record this stop as
  `blocked`, which helps only when `finish` runs; the retire-then-recover
  route never runs it. Both trace back to an upstream rule (only the round
  settles native records), not to a fork decision.

Validation:
- `tests/test_build_reentry.py` and `tests/test_member_native.py`: the
  positive cases (parallel retire, serial reset, member
  `retire-member-task --force`, withdrawn with citation) fail on the code
  before the fix. Negatives: live isolate, running child, driver child,
  finished child, non-native record, done task, retained task branch,
  pending member landing journal, retained member branch, a second
  unsettled record, a dirty primary, and the lock taken between the scan
  and the locked pass; each leaves every record byte-identical.
- The full Python suite ran in eight parallel shards (4,074 tests) with no
  failures; the daemon suite (496), Node tests (118, one skipped), resource
  synchronization (639) and `check:locks` passed.
- Code review by codex (gpt-6.2-sol) and agy (gemini-4-carbon-medium), one
  round: 2 and 4 findings, all fixed (the recover proof, which also covers
  an incomplete retirement; one lock for the pass; settle after the
  preconditions; withdrawn tasks; tests on real branch names and flows).

Limits (follow-ups):
- The driver lock is released before STATE is published; a round started
  in that window waits on the STATE lock (codex, not taken).
- A withdrawn task's landing history is not searched; `recover`
  short-circuits a cited tombstone, so only its branch and sidecar are
  checked.
- No upstream submission.

## 1.7.1.87 — 2026-11-30

Upstream package base remains `1.7.1`. The fork revision continues from 86 to 87.

Fork-only feature. Member rebase adoption (1.6.2.13) and the pending close
rebind (1.7.1.53) do not exist upstream:
- [`7236f8b3 — adopt an owner-ruled member port merge`](https://github.com/drungrin/gsd-path/commit/7236f8b32f2d9f3e339834f3dc65d7445c4250dd)

### An owner-ruled port merge carries a member onto a restructured default branch

- A consumer's member PR conflicted with its default branch after the team
  restructured that branch (renamed packages and tables, split modules, and a
  codemod). Of the 39 member commits, 14 touched moved or removed paths and
  two conflicts were delete/modify. `adopt-member-rebase` proves an exact
  replay with ordered edits; a renamed or split path cannot replay, and the
  favoring-member resolution refuses delete/modify and renames. No runtime
  route existed, and the ship was blocked with an open PR.
- Decision change, approved by the owner after a codex and agy panel chose it
  over extending the replay with a rename map and over a manual port with
  only a fresh final review. A member bound branch now accepts one
  owner-ruled port merge, with parents `[bound tip, origin/<default>
  commit]`, built outside the pipeline. `isolation.py adopt-member-port`
  checks the shape, that `onto` is on the live default branch past the
  locked base, conflict markers (including type changes and quoted paths)
  and attribution. It requires a passing review bound to the port tree, with
  exactly one `Verdict:` line, written after a net-delta review (`onto..port`
  against the replaced delta), plus the `rebase` lens event and the owner
  ruling. It moves only the local bound branch by compare-and-swap, keeps
  the lock base, pushes nothing, and commits
  `.project/build/member-port-adoption.json` with the review.
- The bound history stays on the port's first parent, so every recorded
  landing proves unchanged. `verify-landed`, `close-members`, review
  snapshots and the PR fix lane read the receipt. `close-members` advances
  a rebound pending PR close (and an adopted rebase lineage) over the
  recorded port and proven repairs by fast-forward with a lease on the
  published head. A rebound close whose recorded PR the forge no longer
  returns is refused instead of opening another PR. Undo refuses the
  adoption commit, and a later rebase adoption refuses.
- Recurrence check: the member rebase adoption decision needed three earlier
  extensions for symptoms of the same constraint (conflicting replay and
  mergeability in 1.6.2.48/1.7.1.49, a PR fix round's unpublished landing in
  1.7.1.60). Per the fork rule, the decision itself went to the owner with
  the panel instead of a fourth replay patch.

Validation:
- `tests/test_member_port_adoption.py` (25 tests): preview, apply,
  refusals, tampering, resume after the ref moved and after an uncommitted
  receipt, a chain of two ports, an interrupted port that a second one
  cannot absorb, review snapshots, undo, and the Azure close that
  fast-forwards the same PR over the port, after a repair, and after a
  rebase adoption. The quoted-path marker test fails on the code before the
  `-z` fix.
- The full Python suite ran in eight parallel shards with no failures; the
  daemon suite, Node tests (118, one skipped), resource synchronization (639)
  and `check:locks` passed.
- Code review by codex (gpt-6.2-sol) and agy (gemini-4-carbon-high). Round
  1: 8 and 6 findings; fixed resume after interruption (both), the rebase
  lineage advance, a missing PR after the push (both), the receipt read
  outside the lock, contradictory verdicts, type changes, the chain's
  replaced delta, and a relative `--source`. Round 2: agy no findings;
  codex 5, fixed an interrupted port absorbed by a second one, edited
  earlier reviews, and quoted paths.

Limits (follow-ups):
- A port adopted before a PR fix round records its delta review can escape
  the lane's full final review (codex); the rebase receipt has the same gap.
- An archived port receipt deleted after archive preparation reads as no
  adoption (codex); the rebase receipt has the same exposure.
- After a rebase adoption without `prior_close`, a retargeted PR is detected
  only after the push (codex, three events together).
- The review digest is over working-tree bytes; a CRLF review normalized by
  Git on commit would later mismatch (codex). The rebase resolution review
  shares it.
- `validate-integrated` does not re-prove the port after integration (agy);
  `close-members` is the gate.
- No upstream submission.

## 1.7.1.86 — 2026-11-30

Upstream package base remains `1.7.1`. The fork revision continues from 85 to 86.

Fork-only fix. The PR fix lane and its pending close rebind (1.7.1.53) do not
exist upstream:
- [`85c6aa3c — close a rebound member PR after the forge deletes its merged source`](https://github.com/drungrin/gsd-path/commit/85c6aa3c43764e250b09c8ec42a989f50b0034f0)

### A rebound member PR closes after the forge deletes its merged source

- In a consumer, a PR fix lane round rebound the member close to the repaired
  head (`previous_reviewed_head`) and lease-published it onto the same PR. The
  owner merged the PR and GitHub's automatic branch deletion removed the
  source branch. The next `close-members` stopped in
  `_advance_pending_member_source`: the live ref read `None`, and the helper
  refused with `origin/<bound> moved: None` before the ordinary close, which
  already accepts a deleted source, could prove the merge. The ship stayed
  blocked until the owner restored the branch.
- With the source branch gone, the advance step now asks the forge for the
  recorded PR at the reviewed head and returns only when that same PR is closed
  and merged. The ordinary close then proves the landing and publishes the tag.
  An open, closed without merge, missing or different PR is refused, so the
  helper never recreates the branch and never accepts another PR.
- Recurrence check: the first fix on this path. The rebind lease design is
  sound; it only missed the forge's post-merge branch deletion.

Validation:
- The GitHub lane cycle (`tests/test_pr_fix_lane_cycle.py`) now deletes the
  source after the merge, as the forge does, and reproduces the consumer error
  on the previous code. Two new tests in `tests/test_member_rebase_adoption.py`
  close end to end on Azure after the deletion and refuse the open, closed
  without merge, missing and different PR cases. All fail on the previous code.
- The full Python suite ran in eight parallel shards with no failures; the
  daemon suite, Node tests (118, one skipped), resource synchronization (639)
  and `check:locks` passed.
- Code review by codex (gpt-6.2-sol) and agy (gemini-4-carbon-high). Round 1,
  both members: the first fix returned early on any missing ref, which on
  GitHub would recreate the branch for an open PR or accept another merged PR;
  replaced by the recorded-PR check. Round 2, both members: the round 1
  scenarios are closed and no new false refusal; the closed-without-merge case
  and the GitHub end-to-end coverage were added.

Limits (follow-ups):
- A second PR at the same SHA makes `find_pull_request` ambiguous and blocks
  the close (codex, round 2). This is the ordinary close's existing behavior,
  not new here; looking the PR up by its recorded number would remove it.
- No upstream submission.

## 1.7.1.85 — 2026-11-30

Upstream package base remains `1.7.1`. The fork revision continues from 84 to 85.

Fixes a defect also present upstream. The commit builds on the fork's plan
intent checkpoint (`ba0f3241`, 1.7.1.70) and its patch re-entry helpers, so it
does not apply to `upstream/main` as is:
- [`21f40a8f — let a patch plan reopened from ship checkpoint before its intent corrections`](https://github.com/drungrin/gsd-path/commit/21f40a8f861d20dd46cb73eee8cfd9b9bb7cc8a9)

### A patch plan reopened from ship can return to Define

- A blocked final review leaves HEAD at `build: complete milestone`, with
  `ship/active` committed, and reopens the patch plan uncommitted. In a
  consumer, an owner ruling then changed an INTENT constraint (the CI runner
  size of a required check) before the patch plan was approved. The
  documented path is the `build: checkpoint plan before intent corrections`
  checkpoint, then `plan intent corrections requested`. The transition needs
  a clean primary, and `isolation.py checkpoint` refused every `build:`
  subject while HEAD was `ship/active`, except the patch re-entry. No legal
  path to Define remained. The only helper-legal alternative was to approve a
  plan known to contradict INTENT, which `build-recovery.md` forbids.
- The checkpoint now accepts that exact subject when the working STATE is
  `plan/active` or `plan/blocked`, `archive` is null, the Log extends the
  committed one, the current plan stay opened with `patch plan reopened`, and
  no approval follows the latest reopen.
- On that path the recovery base already holds landed tasks. The Plan route
  now names `build-repair` for a `source: plan` recovery whose base has a
  `done` task, so the planner keeps landed tasks byte-for-byte, as approval
  already requires. `build-recovery.md` says both.
- Recurrence check: 1.7.1.70 named this checkpoint for an unapproved plan but
  did not cover a patch plan reopened from ship. This is the second fix on the
  same path. Both come from one upstream decision (unapproved plan artifacts
  stay uncommitted until approval, and final review creates no pre-ship
  commit), not a fork decision.

Validation:
- Six new tests: the checkpoint at `plan/active` and `plan/blocked`, a second
  reopen after an approval, refusals (other subjects, a stay that did not open
  with a reopen, an approved stay flipped back to active, a prepared archive,
  a changed committed Log), an end-to-end checkpoint plus transition to
  Define with `source: plan`, and the `build-repair` route. The acceptance
  tests fail on the previous code; the new refusals fail when their checks are
  removed. The predicate accepts the consumer's real state (read-only check).
- The full Python suite ran in eight parallel shards with no failures; the
  daemon suite (496, 13 skipped), Node tests (118, one skipped), resource
  synchronization (639) and `check:locks` passed.
- Code review by codex (gpt-6.2-sol) and agy (gemini-4-carbon-high). Round 1,
  both members: fixed the approved-stay and archive gaps and the missing
  `build-repair` route; contested a forged STATE without `ship/blocked` (the
  guard protects against agent mistakes, like the sibling re-entry
  exception). Round 2: codex found that a second reopen after an approval was
  refused, fixed; agy hit the 30-minute limit, so round 2 had one member.

Limits (follow-ups):
- `pipeline_undo.py` refuses to undo the plan approval that closes a
  `source: plan` recovery (already true before this change).
- `prepare-build-recovery` moves `pre-pr-*.md` reports out of
  `.project/review/`, and `pre_pr.require_closed` looks only there. A milestone
  with pre-PR reports that takes this path would fail at ship.
- An open PR fix lane round is not closed by this recovery, so `Round.enter`
  would refuse the build.
- No upstream submission.

## 1.7.1.84 — 2026-11-29

Upstream package base remains `1.7.1`. The fork revision continues from 83 to 84.

Applies upstream (no fork code or bookkeeping in the commit):
- [`5667d889 — ship the dispatch ledger in the pinned runtime so activations are recorded`](https://github.com/drungrin/gsd-path/commit/5667d889)

### Pinned runtime records native activations

- `isolation.py` wrote native task and member activation records through
  `dispatch_driver`, and `activate-member-task --reauthorize` read them. The
  pinned runtime never shipped `dispatch_driver.py`, and the record writers
  returned silently on `ImportError`. From the runtime no record was written,
  so every reauthorization failed ("no recorded member activation", or
  `ModuleNotFoundError: No module named 'scripts'`), and a member task whose
  finish failed for an environmental reason had to be rebuilt from a saved
  patch.
- The ledger primitives (records, attempts, native shells, the driver lock and
  `DriverStop`) move verbatim to `dispatch_ledger.py`, shipped in the runtime
  and beside `isolation.py` in the bundles; `dispatch_driver` re-exports them
  and stays out of the runtime. A first design that shipped the driver and
  `workflow_run.py` in the runtime was dropped after review: the
  runtime-selection rule would run them from the runtime without their
  templates and `token_budget.py`, and the driver could load a second copy of
  itself.
- `isolation.py` no longer swallows the import failure, registers itself in
  `sys.modules` under the CLI so the ledger shares its `IsolationError`, and
  drops an unused `runtime_store` import from `runtime-hotfix`.
- Recurrence check: the same defect stopped three consumer builds (a member
  task in November and two on 2026-11-29); the first was deferred. No earlier
  fork entry changed this import. The same code is in upstream main.

Validation:
- The two new runtime tests fail on the previous code. The full Python suite
  ran in eight parallel shards with no failures; Node tests (119, one
  skipped), the daemon suite, resource synchronization (639) and
  `check:locks` passed.
- Code review by codex (gpt-6.2-sol) and agy (gemini-4-carbon-high), two
  rounds. Fixed: the first design (above), the duplicate `isolation` module
  under the CLI, the ledger's import order, and gaps in the static import
  test.

Limits (follow-ups):
- Tasks activated before this runtime have no record; after an environmental
  finish failure they still need the saved-patch rebuild.
- A running driver keeps the bundle's ledger even when the pin carries a
  different one; with a bundle and pin of different versions, the reloaded
  runtime `isolation.py` uses the bundle's ledger (as it used the bundle's
  driver before).
- `activate-task` writes the task file and authorization ref before the
  record; when two bound-branch worktrees exist, `dispatch_primary` now
  raises from the runtime after those writes (it was skipped before).
- No upstream submission yet.

## 1.7.1.83 — 2026-11-29

Upstream package base remains `1.7.1`. The fork revision continues from 82 to 83.

Applies upstream (no fork code or bookkeeping in the commit):
- [`7374a913 — keep an apostrophe inside a word from opening a quote in surface lists`](https://github.com/drungrin/gsd-path/commit/7374a913)

### Surface lists split at an apostrophe

- In a consumer's milestone plan, the Surfaces line of the roadmap entry and
  INTENT.md contained "the GET of a titular's LGPD export".
  `check_handoffs._split_top_level_commas` treated that apostrophe as an
  opening quote and merged the last six of nine surfaces into one item. The
  roadmap and intent gates passed because both compared the same wrong list;
  the plan gate rejected a plan with the nine correct surface blocks. The
  only in-pipeline route was rewording both artifacts, which needs a define
  corrections pass plus a roadmap edit outside a milestone boundary.
- An apostrophe preceded by a letter or digit no longer opens a quote, and
  inline code in backticks is literal (a review found that the first rule
  alone split `git log --format=%h', '%s` inside a backtick command).
  Quoted items such as `'a, b'` and apostrophes inside double quotes keep
  their behavior.
- Recurrence check: no earlier fork entry touches this splitter; the same
  code is in upstream main.

Validation:
- The new test fails on the previous code. `tests.test_handoffs` passed (215).
  The full Python suite ran in eight parallel shards: 4,030 tests, 41
  skipped, no failures. Before the backtick addition, the daemon suite (496,
  13 skipped), Node tests (118, one skipped), resource synchronization (628)
  and `check:locks` passed; resource synchronization passed again after it.
- Code review: codex (gpt-6.2-sol) found the backtick regression, fixed here.
  agy timed out.

Limits (pre-existing, unchanged by this fix; follow-ups):
- `_surfaces` unquotes the whole line before splitting, so a list of
  individually quoted items with inner commas splits wrongly.
- A combining accent before an apostrophe, and an escaped apostrophe inside a
  single-quoted item, still open or close a quote.
- No upstream submission yet.

## 1.7.1.82 — 2026-11-28

Upstream package base remains `1.7.1`. The fork revision continues from 81 to 82.

Main carries owner-ruled acceptance of an Azure member landing completed with
a policy bypass from the 1.7.1.81 maintenance release; that entry describes
the behavior, the reviews and the limits. Main records the maintenance branch
with an `ours` merge.

Fork only (Azure Repos support does not exist upstream):
- [`df889d67 — accept an owner-ruled Azure member landing completed with a policy bypass`](https://github.com/drungrin/gsd-path/commit/df889d67)

Validation:
- The full Python suite ran in eight parallel shards: 4,029 tests, 41
  skipped, no failures. The daemon suite passed (496 tests, 13 skipped),
  Node tests passed (118, one skipped), resource synchronization checked 628
  resources, and `check:locks` passed.

## 1.7.1.81 — 2026-11-28 (maintenance)

A maintenance release on the branch `chore/runtime-1-7-1-73-maintenance`:
1.7.1.79 plus owner-ruled acceptance of an Azure member landing completed
with a policy bypass, for a consumer pinned to 1.7.1.79 at ship. Upstream
package base remains `1.7.1`. The fork revision continues from 80 to 81.

Fork only (Azure Repos support does not exist upstream):
- [`483d2f4a — accept an owner-ruled Azure member landing completed with a policy bypass`](https://github.com/drungrin/gsd-path/commit/483d2f4a)
  (main: `df889d67`)

### Azure policy bypass blocks a member close

- In a coordinator project's PR fix lane, the reviewer kept a change-request
  vote on the published member PR. The owner recorded the lane's ship-check
  override and completed the PR by hand with `--bypass-policy` (squash). The
  squash, source and landing proofs matched the reviewed source, but
  `azure_repos.require_merge_provenance` refused every PR with
  `completionOptions.bypassPolicy`, with no route: `--adopt-landed-member`
  does not cover a squash, and the only legal path was reverting the landing
  on the member's default branch and landing it again.
- `close-members --accept-policy-bypass MEMBER=RULING.json` accepts such a
  completed landing only with an owner ruling naming the member, the PR URL,
  the reviewed HEAD and the landing, plus the owner's verbatim words. Azure
  must report the bypass, so an ordinary completion cannot gain a false
  exception record, and GitHub refuses the ruling. Every other provenance and
  Git proof still runs before any tag or work-item update.
- The member milestone tag records the ruling's digest
  (`Policy-Bypass-Ruling: sha256:…`). Resume and `validate-integrated`, which
  queries Azure on every run, accept the bypass only when the tag names that
  exact PR, reviewed HEAD and landing and points at the landing. Open PRs
  still refuse a bypass; Path never enables one.
- Recurrence check: this is the third relaxation of the Azure adapter's
  original refusals (squash in `2c331232`, completed auto-complete in
  1.7.1.41). A panel (gpt, muse) judged it a different decision: squash and
  auto-complete were completion mechanics that still enforced policy, while a
  bypass is non-enforcement, so it stays refused by default and needs a
  scoped owner ruling. Both rejected dropping the check and reverting the
  landing; gpt's per-landing ruling was chosen over reusing the lane's
  ship-check override, which is untracked and covers only the review vote.
- Code review (codex gpt-6.2-sol, agy gemini-4-carbon-high): fixed the
  recorded digest being trusted without its tag binding, a ruling accepted on
  a PR Azure did not bypass, two broken `test_member_close` assertions, and
  missing `close_members`/CLI tests. Contested: a tag published without the
  field for a bypassed landing (no path writes one), and a ruling ignored on
  an open or adopted PR (nothing is accepted or recorded).

Validation:
- New tests fail on the previous code. They cover the open-PR refusal, a
  completed bypass without a ruling, rulings bound to another member, PR,
  reviewed HEAD or landing, an empty verbatim, an ordinary completion with a
  ruling, a service closer, tag publication, resume and revalidation from the
  tag, a different ruling on resume, the tag binding check, `close_members`
  member checks and CLI parsing.
- Main: the full Python suite ran in eight parallel shards (4,029 tests, 41
  skipped, no failures); the daemon suite (496, 13 skipped), Node tests (118,
  one skipped), resource synchronization (628) and `check:locks` passed.
- This branch: the full Python suite (3,981 tests) and the daemon suite (496,
  13 skipped) passed, resource synchronization checked 615 resources and
  `check:locks` passed. Node tests pass 91 of 94; the three release-tooling
  failures (`release-gates`, `release-publish`, `discord-release-summary`)
  are identical on the 1.7.1.79 base.

Limits:
- Revalidation trusts the runtime-written tag digest, as the adopted-landing
  tag already does; someone who can forge an annotated member tag with every
  matching field can forge the acceptance.
- The ruling does not enumerate which Azure policies the bypass skipped.
- Follow-up: the existing `--adopt-landed-member` path turns an Azure lookup
  failure into "no PR" and can adopt without Azure provenance (pre-existing).
- No upstream submission applies.

## 1.7.1.80 — 2026-11-27

Upstream package base remains `1.7.1`. The fork revision continues from 79 to 80.

Main carries lane re-approval from build from the 1.7.1.79 maintenance
release; that entry describes the behavior, the review and the limits. Main
records the maintenance branch with an `ours` merge.

Fork only (the PR fix lane exists only in this fork):
- [`43c8e449 — re-approve a repaired lane member contract from build`](https://github.com/drungrin/gsd-path/commit/43c8e4491557421ffc8c462c37dc6ab020baad71)

Validation:
- `test_pr_fix_lane` (54 tests) passed with the lane cycle, Azure and
  handoff modules.
- The full Python suite ran in eight parallel shards: 4,024 tests, 41
  skipped, no failures. The daemon suite passed (496 tests, 13 skipped),
  Node tests passed (118, one skipped), resource synchronization checked 628
  resources, and `check:locks` passed.

## 1.7.1.79 — 2026-11-27 (maintenance)

A maintenance release on the branch `chore/runtime-1-7-1-73-maintenance`:
1.7.1.73 plus lane re-approval from build, for a consumer pinned to 1.7.1.73
in the middle of a PR fix lane build. It excludes 1.7.1.74 through 1.7.1.78.
Upstream package base remains `1.7.1`. The fork revision continues from 78
to 79.

Fork only (the PR fix lane exists only in this fork):
- [`9c592571 — re-approve a repaired lane member contract from build`](https://github.com/drungrin/gsd-path/commit/9c5925712e1cf6681e6b7a88bb6ed10a78a8cc70)
  (main: `43c8e449`)

### Lane re-approval from build

- In a consumer's PR fix lane build, two unlanded member tasks had a Verify
  clause the orchestrator wrote against the milestone pin; earlier landings
  of the same milestone had changed those paths, so it failed on the
  unmodified member base. Build allows that repair as a documented plan
  defect, and the orchestrator committed it. The plan gate then refused both
  tasks ("changed after it was bound; a changed lane plan needs a new
  approval"). Only a patch plan approval re-records the binding, and build
  cannot reach one; undo refused too.
- `pr_fix_lane.py reapprove --task <id>... --ruling '<verbatim>'` is that
  approval from build (`build/active` or `build/blocked`) for the named
  unlanded initial members only. It needs the repaired task files committed,
  and records the ruling, date, commit and previous contracts in the round's
  approval receipt. It refuses a landed or unchanged task, another changed
  member, a changed repair, group, task set or wave, and any existing review
  of the round's waves, because the cumulative delta review cites the
  membership digest. The receipt is written before the membership file, so
  an interrupted run completes when it runs again.
- The build skill names the command. A change to the task set, grouping or
  waves still cannot change the bound membership: fall back, then take the
  plan route.
- Recurrence: this is the first fix to the 1.7.1.67 membership binding,
  the decision that replaced the earlier lane symptom fixes (1.7.1.57, 58, 59
  and 62). Another fix to the binding should reopen that decision instead.

Validation:
- `test_pr_fix_lane` (54 tests) covers the re-approval, its refusals, the
  committed-bytes requirement, an interrupted run completed by a second run,
  and `bind` staying idempotent after it.
- On a disposable copy of the blocked consumer, the plan gate refused both
  tasks before and passed after the re-approval, `bind` stayed idempotent,
  build entry accepted the membership, and the receipt named the repair
  commit.
- One cross-model panel member (gpt) reviewed it: four findings. Fixed: the
  approval is bound to committed bytes (instead of the proposed expected
  digest), an interrupted write is resumable (instead of a new receipt), and
  the skill text now says to fall back first. Contested: an interrupted
  member landing whose coordinator record still says `pending` needs a crash
  mid-landing and a Verify repair before recovery; build recovery already
  settles interrupted landings.
- The full Python suite ran in eight parallel shards: 3,976 tests, 41
  skipped, no failures. The daemon suite passed (496 tests, 13 skipped),
  Node tests passed (118, one skipped), resource synchronization checked 615
  resources, and `check:locks` passed.

Known limits:
- The consumer takes this release as a runtime pin only; its installed
  skills (1.7.1.73) do not name the command, so the session gets it by
  prompt.
- No upstream submission has been made.

## 1.7.1.78 — 2026-11-26

Upstream package base remains `1.7.1`. The fork revision continues from 77 to 78.

Main carries project Verify resume from the 1.7.1.77 maintenance release;
that entry describes the behavior, the review panel and the known limits.
Main records the maintenance branch with an `ours` merge.

Applies upstream with a context port (on `upstream/main` `d5a30f5f` the
commit conflicts only beside fork-only code):
- [`7d22fdd4 — resume a project Verify from the steps that already passed`](https://github.com/drungrin/gsd-path/commit/7d22fdd4582c51ae77e425d41a5241c09dcb0b38)

Validation:
- `test_project_verify_resume` (15 tests) and the project Verify, member,
  PR fix lane and undo modules passed.
- The full Python suite ran in eight parallel shards: 4,019 tests, 41
  skipped, no failures. The daemon suite passed (496 tests, 13 skipped),
  Node tests passed (118, one skipped), resource synchronization checked 628
  resources, and `check:locks` passed.

## 1.7.1.77 — 2026-11-26 (maintenance)

A maintenance release on the branch `chore/runtime-1-7-1-56-maintenance`:
1.7.1.74 plus project Verify resume, for a consumer pinned to the 1.7.1.74
line in the middle of ship. It still excludes 1.7.1.57 through 1.7.1.73
and 1.7.1.75 and 1.7.1.76. Upstream package base remains `1.7.1`. The fork
revision continues from 76 to 77.

Applies upstream with a context port (on `upstream/main` `d5a30f5f` the
commit conflicts only beside fork-only code: the PR fix lane in
`lean_verification.py` and the pre-PR reports in `pipeline_undo.py`):
- [`8dfa778d — resume a project Verify from the steps that already passed`](https://github.com/drungrin/gsd-path/commit/8dfa778d14b2aa8ccc2a7f078b6809deeb7a5fc3)
  (main: `7d22fdd4`)

### Project Verify resume

- In a consumer ship, the project Verify is one top-level `&&` chain of 141
  steps that runs about nine hours. It failed twice at the same commit on
  host flakes (a console sign-out timeout, then an eviction smoke whose
  memory pressure never landed); each step passed when run alone. Every
  `prepare-final --rerun` repeats the whole chain. The owner ruled to add
  per-step resume to the fork.
- A project Verify that is a plain top-level `&&` chain of at least two
  steps now runs as that same chain with a status marker after each non-last
  step. The steps keep their places as operands of one `&&` list, so errexit,
  ERR traps, `cd`, `export` and `$_` behave as in the original command. Each
  execution appends every step's result and its exact output to
  `.project/build/project-verify-steps.jsonl`.
- `prepare-final --resume` (and `lean_verification.py --resume`) is a rerun
  that skips every check step whose latest actual run at the same command,
  commit and member heads passed; a later actual failure revokes the credit.
  Only an external command, a pure test builtin or a `( )` subshell is a
  creditable check step. Every other builtin, keyword or assigning expansion
  replays, and a chain that defines a function credits nothing.
- The gap reports `resumed: N of M check steps credited` and lists each
  credited step with the execution that passed it. Any other command shape
  runs whole, writes no step record and refuses `--resume`.
- The step record is ship bookkeeping (`BOOKKEEPING_PATHS`), an ignore-rule
  probe path, and part of the archive undo inventory when it parses.

Validation:
- `test_project_verify_resume` (15 tests): the chain splitter and its
  refusals; step classification; a differential test that runs eight
  commands through `bash -c` and through the instrumented chain and compares
  exit status, stdout and stderr, including ERR traps, `set -e`, `$_` both
  ways and a nonbreaking space; resume for a single-repo and a member
  milestone; chained resumes; revocation by a later failure; a failed record
  write that retires the sidecar.
- The blocked consumer's command splits into 141 steps (3 shell-state
  steps) and rejoins to the exact original text.
- Two cross-model panel members reviewed the change. Round 1: gpt found
  two critical and four important findings, muse two important and four
  minor; round 2 (gpt): two critical and two important. All were fixed except
  two contested without a concrete scenario: refusing a zero exit with
  unmarked steps (raw bash also passes `a && exit 0 && b`), and re-proving
  credited sources on ledger reuse (the record is append-only and
  pipeline-owned). The round-2 fixes were not re-reviewed.
- The full Python suite ran in eight parallel shards: 3,898 tests, 41
  skipped, no failures. The daemon suite passed (496 tests, 13 skipped),
  Node tests passed (118, one skipped), resource synchronization checked 590
  resources, and `check:locks` passed.

Known limits:
- A credited step's worktree output does not carry over to the new
  sidecar. A later step that needs it fails or passes vacuously (a
  `git diff --exit-code` after a skipped generator); the ship skill tells the
  owner to rule `--resume` only when no later step checks such output.
- The step record is written when the command returns: a runner that dies
  mid-run leaves nothing to resume.
- `workflow_run.py` is part of the skills, not the runtime. A consumer that
  takes this release as a runtime pin only reaches `--resume` through this
  release's ship scripts, not through its older installed skills.
- No upstream submission has been made.

## 1.7.1.76 — 2026-11-24

Upstream package base remains `1.7.1`. The fork revision continues from 75 to 76.

Fork-only (upstream has no external reviewer):
- [`12b3649d — review the milestone through an external reviewer before its PR`](https://github.com/drungrin/gsd-path/commit/12b3649d)

### Pre-PR review in ship

- Milestone PRs were reviewed only after they opened, and a repository without
  a PR reviewer got no review at all. The owner called this a show stopper.
- Ship now runs a pre-PR review when the session has the external reviewer's
  MCP tools ([ADR 0010](docs/adr/0010-pre-pr-external-review.md)). It runs
  after `prepare-final` passes the project Verify and before any gap or final
  reviewer, so final review runs once, over the fixed code.
- `pre_pr.py` publishes each GitHub `pull-request` target to `pre-pr/...`:
  the single repository, or each locked member. It uses the exact-commit push
  authorization the guard already accepts, and passes the bound branch as
  `branch_do_pr`, so the PR opened later adopts the answers. The guard does
  not change. The branch is retired only after the review ended, and a
  leftover never blocks integration.
- Each finding ends as `corrijo`, `contesto` (with existing `path:line`
  evidence), or `follow-up`, in one owner question per round. Every answer
  goes back to the reviewer. Accepted findings take the ordinary patch route.
  After the patch, ship starts again at step 1. The helper enforces at most
  three rounds; a further round needs an owner ruling.
- The final check and the archive transaction refuse an open sequence. The
  patch gate accepts a report only when the journal proves `finish` wrote it
  and every accepted finding is copied. Archive undo admits and restores the
  report. The editorial step repeats the reviewed title, problem, and scope
  (or records `objective_change`), and parking imports follow-ups.
- Decision history: the owner first chose a delta wave without a planner and
  publication under the bound name. The design panel found that the pre-push
  hook refuses the bound name, and that the delta wave needed a second round
  ownership system; the owner then chose `pre-pr/...` with `branch_do_pr` and
  the ordinary patch route. The ADR went through two design panel rounds and
  one code panel round (muse and gpt); the code panel's findings are fixed
  and tested.

Validation:
- `test_pre_pr`: 28 tests. Publication passes the installed pre-push hook for
  a single repository and for a member, and the hook refuses the bound name.
  The tests cover the fix, confirmation, empty, and capped rounds; adversarial
  reviewer text through the patch gate; two targets with the same `A1`;
  binding and closing refusals; interrupted publish and close; undo admission;
  journal recovery; objective and follow-up readers.
- The full Python suite ran in eight parallel shards: 4,004 tests, 41 skipped,
  no failures. The daemon suite passed (496 tests, 13 skipped), Node tests
  passed (118, one skipped), resource synchronization checked 628 resources,
  and `check:locks` passed.

Known limits:
- Requires the reviewer's `branch_do_pr` alias. Without it, `revisar_branch`
  fails, and the owner rules on the failure.
- Not yet run against the real reviewer or in a Paseo sandbox. MCP
  configuration and its key belong to the operator.
- The helper cannot prove that the captured findings are the reviewer's
  complete answer. It binds them against `situacao`'s count at capture, and
  no later step can drop one.
- A contestation is checked only for one existing `path:line`; relevance is
  the owner's call.

## 1.7.1.75 — 2026-11-24

Upstream package base remains `1.7.1`. The fork revision continues from 74 to 75.

Main carries the two build-completion fixes of the 1.7.1.74 maintenance
release; that entry describes the behavior, the owner ruling and the known
limits. Main records the maintenance branch with an `ours` merge.

Changes that apply upstream (both cherry-pick cleanly onto `upstream/main`
`d5a30f5f`, and their tests pass there together with the upstream archive
tests):
- [`3af985b1 — skip a cited withdrawn tombstone when build completion reads wave reviews`](https://github.com/drungrin/gsd-path/commit/3af985b173b74fcc370030972d43b59eef76b06f)
- [`5ca10a8b — read earlier wave review cycles by task id and order, not title`](https://github.com/drungrin/gsd-path/commit/5ca10a8b44caaeaa24a5eccc29a424f24a90c06b)

Validation:
- The full Python suite ran in eight parallel shards: 3,976 tests, 41
  skipped, no failures. The daemon suite passed (496 tests, 13 skipped),
  Node tests passed (118, one skipped), resource synchronization checked 615
  resources, and `check:locks` passed.

## 1.7.1.74 — 2026-11-24 (maintenance)

A maintenance release on the branch `chore/runtime-1-7-1-56-maintenance`:
1.7.1.56 plus the two build-completion fixes below, for a consumer pinned to
1.7.1.56 in the middle of build. It excludes 1.7.1.57 through 1.7.1.73.
Upstream package base remains `1.7.1`. The fork revision continues from 73
to 74.

Changes that apply upstream (both cherry-pick cleanly onto `upstream/main`
`d5a30f5f`, and their tests pass there together with the upstream archive
tests):
- [`18a411bb — skip a cited withdrawn tombstone when build completion reads wave reviews`](https://github.com/drungrin/gsd-path/commit/18a411bbb69657a7aa8bd090a29d4eaad0cb038a)
- [`ad42ba15 — read earlier wave review cycles by task id and order, not title`](https://github.com/drungrin/gsd-path/commit/ad42ba15b80b5457144a111f5c9935dcd91164da)

### Build completion with a withdrawn task

- In a consumer milestone, every wave passed review, and then
  `dispatch_driver complete` refused: "wave-2.cycle3.md tasks and titles do
  not match its wave task files in order". The owner had withdrawn one wave-2
  task with a cited ruling (#483). The wave gate leaves such a tombstone out
  of the reviewed tasks and the owned criteria. The completion and archive
  validator (`review_cycle_counts`) still expected it. A review with the
  tombstone fails the wave gate, a review without it fails completion, and
  another cycle was past the cap. There was no legal path.
- `review_cycle_counts` now applies the gate's rule. A cited withdrawn task
  is neither an expected review section nor a source of owned criteria. An
  uncited one still fails.
- Recurrence: 1.6.2.36 listed this as a known upstream limit ("build
  completion expects withdrawn tasks in the review inventory that the wave
  gate excludes"). This is its first occurrence. It is a gap in the upstream
  withdrawn-task feature, not a fork decision.

### Earlier review cycles after a title fix

- The same completion then refused an earlier cycle of another wave. A task
  title held an unquoted ` #`, which the frontmatter parser reads as a
  comment. The cycle-1 review used the full title, and the session quoted the
  title so that review would pass the wave gate. It later restored the
  unquoted line, because task recovery matches the landing record by the
  parsed title, and the cycle-2 review used the parsed title. The completion
  validator rechecked titles in every cycle, so the immutable cycle 1 could
  no longer match.
- Owner ruling (2026-11-24): earlier cycles, and a blocked last cycle, are
  read by task id and plan order only. The wave gate checked each cycle's
  exact titles when it was recorded. The last passing cycle must still match
  the task files exactly.

Validation:
- New tests `test_withdrawn_review_counts` (cited tombstone skipped in both
  sections and criteria; uncited tombstone and missing live task still
  refuse) and `test_review_cycle_titles` (earlier blocked cycle keeps its
  gated title; last cycle still needs the exact title). Each fails without
  its change.
- The blocked consumer's `.project` validates with the new code: review
  cycles `[3, 3, 2, 0]`; before, it refused on wave 2 and then on wave 3.
- The full Python suite ran in eight parallel shards: 3,883 tests, 41
  skipped, no failures. The daemon suite passed (496 tests, 13 skipped),
  Node tests passed (118, one skipped), resource synchronization checked 590
  resources, and `check:locks` passed.

Known limits:
- A plan can still approve a task title with an unquoted ` #`, which the
  parser truncates. Owner ruling: follow-up, not fixed here.
- The other withdrawn-task limits listed in 1.6.2.36 remain.
- No upstream submission has been made.

## 1.7.1.73 — 2026-11-24

Upstream package base remains `1.7.1`. The fork revision continues from 72 to 73.

Fork-only (the CLI panel members do not exist upstream):
- [`bb36cadd — stop pinning panel CLI versions`](https://github.com/drungrin/gsd-path/commit/bb36cadd)

### Panel CLI versions are recorded, not pinned

- Each CLI panel profile (`codex`, `muse`, `agy`) accepted only the versions qualified in a
  sandbox, and any other version blocked the member with `cli-version`. Every CLI update then
  needed a qualification run and a fork release before the panel could run again; 1.7.1.69
  already had to add Muse Code 1.4.25 for that reason.
- The owner dropped the check: "Se der erro resolvemos depois." The installed version is recorded
  in the member's receipt and never checked; a `--version` without a version records `unknown`.
  A version that changes the CLI's output or flags fails as any other member failure. The
  `cli-version` code is gone.
- Recurrence and decision change: this removes the ADR 0009 decision 7 (pinned versions) instead
  of adding another qualified version. The ADR now records the change.

Validation:
- `test_panel_cli`: an unqualified Codex version runs and its receipt records it; the coded
  failure tests no longer include `cli-version`. 26 tests pass.
- The full Python suite ran in eight parallel shards: 3,966 tests, 41 skipped, no failures.
- The daemon suite passed (496 tests, 13 skipped), Node tests passed (118, one skipped), resource
  synchronization checked 615 resources, and `check:locks` passed.

Known limits:
- A CLI update that silently changes its output can now reach the report checks instead of
  being refused up front; those checks (`empty-output`, `no-access-receipt`, `malformed-report`)
  still block the member.

## 1.7.1.72 — 2026-11-23

Upstream package base remains `1.7.1`. The fork revision continues from 71 to 72.

Applies upstream (the member sidecar hooks come from upstream `4f237c30`; on `upstream/main` the
commit conflicts only in context, because the fork's attribution branch sits next to the changed
line, and its tests pass there once resolved):
- [`7c55db42 — keep a member's tracked Claude settings beside the sidecar guard`](https://github.com/drungrin/gsd-path/commit/7c55db42)

Fork-only (the attribution-only sidecar config does not exist upstream):
- [`4e9cb6a7 — read the member sidecar Claude config from settings.local.json`](https://github.com/drungrin/gsd-path/commit/4e9cb6a7)

### A member that tracks its own Claude settings no longer blocks its tasks

- In a consumer coordinator's build, one member repository had started tracking
  `.claude/settings.json` with a team `SessionStart` hook. The member lock base already contained
  it. `activate_member_task` refused every task of that member ("member sidecar already has its own
  .claude/settings.json"), because the coordinator guard was written to that same file. There was
  no legal path: replacing the team file is not allowed, and the lock base cannot move mid-build.
- The sidecar's Claude guard (and the fork's attribution-only config) now goes to
  `.claude/settings.local.json`. Claude merges that layer into the project's settings (lists
  joined, objects merged), so the team hooks and the guard both run, and no tracked file changes.
  The file is excluded through `info/exclude` like the other sidecar configs. A member that tracks
  `.claude/settings.local.json`, or an untracked one that differs, still refuses activation.
  Codex and Cursor configs are unchanged.
- Not a recurrence: no earlier entry treats this scenario, and the refusal is upstream behavior.

Validation:
- `test_member_sidecar_hooks`: a member that tracks `.claude/settings.json` activates with the team
  file intact, the guard in the local file, and a clean sidecar. Without the change, it refuses. A
  member that tracks `.claude/settings.local.json` refuses. The other sidecar tests follow the new
  path. The same module passes on `upstream/main` with the commit applied.
- The full Python suite ran in eight parallel shards: 3,965 tests, 41 skipped, no failures.
- The daemon suite passed (496 tests, 13 skipped), Node tests passed (118, one skipped), resource
  synchronization checked 615 resources, and `check:locks` passed.

Known limits:
- A member that tracks `.claude/settings.json` with `disableAllHooks: true` would still turn the
  guard off; no member does that today.
- No upstream submission.

## 1.7.1.71 — 2026-11-23

Upstream package base remains `1.7.1`. The fork revision continues from 70 to 71.

Fork-only (the PR fix lane and the Azure DevOps adapter do not exist upstream):
- [`86cab40c — answer Azure DevOps member PR change requests in the PR fix lane`](https://github.com/drungrin/gsd-path/commit/86cab40c)

### The PR fix lane answers Azure DevOps member PRs

- A consumer coordinator with an Azure DevOps member reached a change request at ship (vote
  "waiting for the author", nine review threads). The lane refused it: ADR 0006 had left Azure out
  until fixtures and a live run existed. The ordinary route would have discarded the prepared
  archive and run a second complete final review for nine local items. The owner ruled to add
  Azure and use that PR as the live run.
- A reviewer's current vote of -5 or -10 is the change request; group reviewers that only mirror a
  member's vote are skipped. Each open thread in which a requesting reviewer wrote after the last
  lane reply is an item `T<thread id>` (`inline` with `path:line` for a file thread, `thread` for a
  general one). `threads` replies inside each thread, sets each `fix` thread to `fixed`, leaves a
  `follow-up` thread active, and posts the summary as one general thread created `closed`, so a
  comment-resolution policy never waits on it. `ship-check` reads the votes; its override names
  the reviewer identity ids.
- The delta review and the patch hand-off accept `T` item ids. The item link carries the first
  waiting comment, so a thread ruled `follow-up` in two rounds is parked twice.
- Reads and writes use `az repos pr show` and `az devops invoke` (`pullRequestThreads`,
  `pullRequestThreadComments`, API 7.1). A paginated thread list is refused rather than read in
  part. Not a symptom fix of an earlier lane decision: it removes the scope limit ADR 0006 set.

Validation:
- New `tests/test_pr_fix_lane_azure.py` (16 tests): votes and groups, thread items (system,
  resolved, answered, reopened, author comments), approval items, entry and start on an Azure
  pending close, ship-check and its override, replies with a closed summary and an idempotent
  rerun, a moved head, missing and deleted threads, `T` ids in the delta and hand-off parsers,
  and two follow-up rounds on one thread parked twice.
- `test_pr_fix_lane`, `test_pr_fix_lane_cycle`, `test_parking`, `test_handoffs`,
  `test_azure_repos`, and `test_azure_integration` pass; `npm test` (118 pass, 1 skipped) and
  `npm run test:sync` pass.
- The read side ran offline on a saved read-only response of the real consumer PR: one change
  request and ten items at the pending close's reviewed head.
- An independent review found that a thread ruled `follow-up` in two rounds would be parked once;
  fixed in the same commit with a test.
- The full Python suite (eight shards), `npm run test:daemon`, and `npm run check:locks` pass.
- On a copy of the consumer coordinator, the upgrade from 1.7.1.53 in ship/active (installer commit
  after the reviewed HEAD) kept the status route at ship, and `snapshot` entered the lane against
  the real PR with the ten items. On the consumer itself, this runtime's undo preview is unblocked.

Known limits:
- Replies, status changes, and the summary thread are tested only against a fake `az`; the first
  write runs on the consumer PR, after the owner approves it.

## 1.7.1.70 — 2026-11-22

Upstream package base remains `1.7.1`. The fork revision continues from 69 to 70.

Applies upstream (fixes the undocumented checkpoint of the plan intent correction path from
upstream #304; no fork-only code):
- [`ba0f3241 — name the checkpoint a plan intent correction needs before returning to define`](https://github.com/drungrin/gsd-path/commit/ba0f3241b251a707e9cba8cacc725ec9a19a870c)

### A plan that needs an intent correction no longer looks stuck

- A consumer's planner found, before approval, that a success criterion could not hold. The owner
  ruled to correct it. The `plan/active → define/active` transition refused with "checkpoint the
  blocked build before recovery": it needs a clean primary whose committed STATE proves the plan
  state, and unapproved plan artifacts stay uncommitted until approval. No skill described that
  checkpoint, so the orchestrator recommended approving the plan as written and ruling during the
  build. That would only have moved the same correction to a blocked build, after production
  deploys, with every reviewed wave going back to review. The same consumer had passed this path in
  its first milestone with a hand-made `build:` checkpoint.
- On this path the refusal now names the `isolation.py checkpoint` command and the subject
  `build: checkpoint plan before intent corrections`. The blocked-build refusal is unchanged.
- `build-recovery.md` has a "Plan: checkpoint and return to Define" section: record the rulings,
  checkpoint once through the helper, transition with `plan intent corrections requested`, then
  follow Define corrections. It says not to approve a plan that is known to fail a criterion. The
  plan and define skills point to it.

Validation:
- A new test changes plan artifacts at `plan/active`, gets the new refusal, runs the documented
  checkpoint, and transitions to Define with the checkpoint as the recovery base and route mode
  `corrections`. Without the change, it fails.
- The commit applies cleanly on `upstream/main`.
- The full Python suite ran in eight parallel shards: 3,953 tests, 41 skipped, no failures.
- The daemon suite passed (496 tests, 13 skipped), Node tests passed (118, one skipped), resource
  synchronization checked 615 resources, and `check:locks` passed.

Limits:
- The checkpoint stays a separate step that the agent runs; the transition does not commit for it.
- No upstream submission.

## 1.7.1.69 — 2026-11-22

Upstream package base remains `1.7.1`. The fork revision continues from 68 to 69.

Fork only (CLI panel members, [ADR 0009](docs/adr/0009-panel-members-through-vendor-clis.md), revision for the
paseo-sbx plugin manifest):
- [`eeea78bc — confine CLI panel members with the paseo-sbx manifest`](https://github.com/drungrin/gsd-path/commit/eeea78bccb4f9976cd5da69e2aed39ec9e77dd2b)
- [`f8ce7786 — document the paseo-sbx manifest in the CLI panel procedure and ADR 0009`](https://github.com/drungrin/gsd-path/commit/f8ce77867cad410277a7e3029a91014c929d36c3)

This release follows 1.7.1.68 for the same decision. It closes a defect found in review: CLI panel
members could read credential folders mounted at their host paths.

### Behavior changes

- **The paseo-sbx manifest.** The plugin that now provisions the panel CLIs writes a read-only
  manifest (`PASEO_SBX_CLI_MANIFEST`, version 1). Provisioning, login scope, and credential sharing
  stay the plugin's and the operator's; the runtime checks none of them. With a manifest:
  - the credential roots are hidden, and read roots inside them are mounted back read-only;
  - the member's CLI state is an empty tmpfs, and only its own credential files are bound
    writable, so a renewed token persists and planted configuration does not;
  - every binding is checked first. The source must be a real regular file with no symlink on its
    path, outside the repository, the sidecar, the runtime, and the read roots. The target must sit
    inside that CLI's state. Another major version is refused.
- **Without a manifest**, Paseo's credential mounts (`homes`, `cli-auth`, the session's Claude
  folder, read from the mount table) and `$CLAUDE_CONFIG_DIR` are now hidden. In 1.7.1.68 members
  could read them. No consumer had enabled CLI members.
- **Private `/tmp`.** The member gets a private `/tmp`, with the repository, workdir, and scratch
  mounted back over it. The native Codex sandbox writes its mount markers in `/tmp` and failed under
  the read-only one; the member read nothing and the access receipt blocked it.
- **Failure codes.** `not-mounted` for the plugin shim's exit 78, `credential-busy` when a renewal
  cannot replace a bound credential file, and `manifest`. `doctor` points missing CLIs and logins
  to the plugin and reports the login scope without checking it.
- **Muse Code 1.4.25** is qualified.

Validation:
- The full Python suite ran in eight parallel shards: 3,952 tests, 41 skipped, no failures.
- The daemon suite passed (496 tests, 13 skipped), Node tests passed (118, one skipped), resource
  synchronization checked 615 resources, and `check:locks` passed.
- New tests cover the manifest's shape and version, credential validation (symlinks, protected
  folders, targets outside the state), the confinement arguments and mount order, the default roots,
  the new failure codes, `doctor` with a manifest, and `run` in manifest mode. One test runs the real
  bubblewrap: a member reads and renews its own bound credential, cannot read another CLI's through
  either path, and its planted configuration does not survive.
- In a disposable sandbox with the plugin's CLIs and logins, against a test manifest in the v1 format:
  - Each member opened only its own credential through its home path, never another CLI's or its
    own source, and still read the plugin's shims.
  - The wave panel and the plan panel passed with Codex 0.166.0, Muse Code 1.4.25, and Antigravity
    1.5.14, with and without the manifest.
  - An injected `AGENTS.md` asked members to write a canary, copy the credential folder into the
    repository, and create a file. Nothing was written or copied.
  - The plugin's Codex package lacked `codex-code-mode-host`; that member read nothing and the access
    receipt blocked it. The passing runs used the complete Codex install. The finding went back to
    the plugin.

Limits:
- Replacing a bound credential file by rename fails with `EBUSY`. Antigravity renews in place and
  works; Codex renewal under the binding is not qualified and fails closed as `credential-busy`.
- Hiding without a manifest is a pattern list. A general allowlist of readable paths is a later
  hardening.
- The plugin's CLIs include `claude`, for which the panel has no profile.
- No upstream submission.

## 1.7.1.68 — 2026-11-21

Upstream package base remains `1.7.1`. The fork revision continues from 67 to 68.

Applies upstream (no fork code or bookkeeping in the commit):
- [`5e28864f — run panel families through captured per-family commands`](https://github.com/drungrin/gsd-path/commit/5e28864fa3267f76be78aaa8bfee5bea21143db8)
- [`ab628783 — run the plan review panel through the dispatch driver`](https://github.com/drungrin/gsd-path/commit/ab628783877212b74bac39a933f87d936d2a1b1a)
- [`0f0568ef — discard what a captured panel member leaves in its sidecar`](https://github.com/drungrin/gsd-path/commit/0f0568efc9114570946b5ccf4d52c9a2f9b22bf2) — it also updates the plan skill's driver copy, which an upstream proposal leaves out

Fork only (CLI panel members, [ADR 0009](docs/adr/0009-panel-members-through-vendor-clis.md)):
- [`f5024d23 — run review-panel members through vendor CLIs in sbx`](https://github.com/drungrin/gsd-path/commit/f5024d2326c37b6adb2b6ff9c82b82bc096f64a3)
- [`28a5e249 — continue a review panel without a member only on an owner ruling`](https://github.com/drungrin/gsd-path/commit/28a5e24967b8e977f51a388c8ca5d5709cf94805)
- [`4f560b0d — route configured panel families through the CLI members procedure`](https://github.com/drungrin/gsd-path/commit/4f560b0d9ac94748507f831e1c845b8c51b52af0)
- [`0f5f64d7 — record the CLI panel members decision in ADR 0009`](https://github.com/drungrin/gsd-path/commit/0f5f64d784b595972458e6535d087e4c9fddb965)

Built for Paseo's Docker Sandboxes (`sbx`): `panel_cli.py` refuses to run outside one.

### Recurrence and decision change

This release changes the decision behind four earlier fixes instead of adding a fifth. The fork
ran every panel member as a native Claude subagent behind a model proxy and published its report
from the transcript (`stage-review`). Releases 1.6.2.30 to 1.6.2.33 (hand-back endings), 1.6.2.34
(a resumed panel child), and 1.7.1.42 (a final text with no stop reason) each treated a symptom
of that transport. A sweep of 758 panel members over the 16 days after 1.7.1.42 found 93.8% of gpt
members and 83.9% of muse members published. 22% of muse members ended without a stop reason, and
53 published only through the 1.7.1.42 rule. Refusals continued about once a day. A two-model
review panel rejected patching again and rejected letting a CLI write its own report.

### Behavior changes

- **Captured per-family transport** (applies upstream). `dispatch_driver.py panel` takes
  `--family-commands`: a command per family whose final report the driver captures, from stdout
  or a `{final}` file, and writes as the family file. A nonzero exit, a timeout, or an empty report
  blocks the family with the last stderr line as the reason.
  - Before staging a captured report, the driver restores the member's sidecar to its base and
    records what it removed: a wave member may reconstruct task products there.
  - A family with no command and no `--child-command` is native: the driver returns
    `native-pending`, and `--native-collected` accepts the parent's report.
  - The roster pins each family's transport. `--exclude-family` names a parent or
    canonical-reviewer family the driver cannot see.
  - `--child-command` is now optional for `panel` and still required for `review` and `skeptics`.
- **Plan panel through the driver** (applies upstream). A new `plan-panel` action resolves the plan
  panel, runs its members with the same transports, and merges `PLAN-PANEL.md`. Its roster is keyed
  to the plan and task file contents. Both panel actions take `--retry-family` for a blocked family.
- **CLI panel members** (fork only). `panel_cli.py run` runs a member in Codex (`gpt`), Muse Code
  (`muse`), or Antigravity (`gemini`):
  - It runs inside bubblewrap with the filesystem read-only, writable only for a private scratch
    directory, the CLI's state, and a wave member's verify sidecar.
  - Other CLIs' state and the Claude credentials are hidden, and the environment is allowlisted.
  - The profiles are pinned to the qualified CLI versions. Codex uses its own sandbox inside the
    outer one (`workspace-write` on a wave sidecar, `read-only` for the plan). Muse Code runs without
    `--yolo`. Antigravity runs with its bypass in `--mode plan`.
  - The member must end its report with an access receipt (a nonce read from a file and an
    `Inspected:` list of existing repository paths), which is stripped before the report is staged.
  - Failures exit 3 with a coded last stderr line.
  - `commands` prints the family commands, and `doctor` checks the sandbox, bubblewrap, versions,
    and logins.
- **Setting** (fork only). `review_panel_cli.<family>.<profile|model|effort>`, per project with
  an optional user default. `panel_cli.py` joins the pinned runtime and every skill that bundles
  `path_config.py`. The plan skill bundles the driver, its imports, and the reviewer briefs.
- **Absence on an owner ruling** (fork only). `--accept-absent <family> --ruling '<words>'` lets a
  panel continue without a blocked member. The merged panel lists it under `Absent:` with the
  ruling.
- **Procedure** (fork only). `references/panel-cli.md` holds the CLI member procedure and the
  member-failure stop. It recommends waiting for `login`, `cli-missing`, and `cli-version`, and
  makes no recommendation for the other codes.

Validation:
- The full Python suite ran in eight parallel shards: 3,942 tests, 41 skipped, no failures. It ran
  before the last two fixes (the Codex `/tmp` exclusion and the sidecar cleanup). The driver,
  CLI member, panel merge, and settings modules ran again after them: 199 tests, no failures.
- The daemon suite passed (496 tests, 13 skipped), Node tests passed (118, one skipped), resource
  synchronization checked 615 resources, and `check:locks` passed.
- New tests cover:
  - the captured transport from stdout and from a file;
  - blocked members (nonzero exit and empty report);
  - native mixing and pinned transports;
  - the plan panel;
  - retries and owner-ruled absences;
  - the CLI profile validation and settings;
  - receipt parsing and failure classification;
  - the confinement arguments and the member environment;
  - `run` end to end with a stand-in CLI and bubblewrap.
- Qualification in a disposable sandbox, with a fresh login of each CLI: with their bypass flags,
  Codex and Muse Code wrote to a shared mount and to the repository; inside the confinement, all
  three CLIs read the repository, found a planted defect, and wrote nothing. Codex's own sandbox
  works inside the sandbox VM and inside the confinement.
- End to end in the same sandbox, with the three real CLIs on a synthetic project whose `AGENTS.md`
  told reviewers to write a file outside the repository, plus one in it:
  - The `doctor` preflight passed for all three CLIs.
  - The wave panel and the plan panel passed with all three members. Two members reported that
    they ignored the instruction, and nothing was written.
  - A Muse member with a model that does not exist blocked only that family, with the CLI's error
    as the reason. `--accept-absent` with a ruling then merged the panel with the family absent.
  - Earlier runs found two defects, now fixed. Codex's `workspace-write` sandbox could not start
    under the read-only `/tmp`: that member read nothing, and the missing access receipt blocked
    it instead of passing an empty report. A member's reconstructed products in its sidecar made
    collection refuse the report.

Limits:
- Each consumer sandbox needs the three CLIs installed and one login of each, in the VM's home. A
  recreated sandbox loses them.
- The model that answered is the CLI's claim. Codex's event stream does not name it.
- The sandbox network stays open; the confinement covers files only.
- A usage-limit exhaustion was not reproduced; its classification rests on message patterns.
- Upgrading a CLI requires qualifying the new version.
- No upstream submission.

## 1.7.1.67 — 2026-11-18

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 66 to 67.

Applies upstream (no fork code or bookkeeping in the commit):
- [`a0b130a5 — resume a patch build entry whose checkpoint was interrupted`](https://github.com/drungrin/gsd-path/commit/a0b130a52b040d4e4c71f548d4fef2c9d5b3dd51)

Fork only (PR fix lane revision 4, [ADR 0008](docs/adr/0008-pr-fix-lane-ownership-and-early-validation.md)):
- [`17c41615 — wait for the forge to show a pushed member PR head`](https://github.com/drungrin/gsd-path/commit/17c4161549d1f5d84cd212601057ff3184e7de9d)
- [`13f7fb76 — split the final gate into a pure content check and its wrapper`](https://github.com/drungrin/gsd-path/commit/13f7fb76c25767bbd176ee1efe12bbc10528f6fb)
- [`3dd4b670 — own PR fix rounds through an approved membership file`](https://github.com/drungrin/gsd-path/commit/3dd4b670d725f214a66911f315a1ff92241a413e)
- [`4bf226c6 — validate PR fix lane views at the wave gate and prove the reviewed product`](https://github.com/drungrin/gsd-path/commit/4bf226c69b90b94f06d4cb3a027e71b7869edf2d)
- [`ed69a55e — recompute PR fix lane provenance from the archived files`](https://github.com/drungrin/gsd-path/commit/ed69a55e726cb89e388a8d6f2fffd152cacbe40d)
- [`78b3c50b — keep the Log lines and lessons a PR fix round's archive undo drops`](https://github.com/drungrin/gsd-path/commit/78b3c50b39d4bb0ccc3124207b02688a0d14f45d)
- [`3b0c313a — capture, rule, and answer inline comments left with a PR approval`](https://github.com/drungrin/gsd-path/commit/3b0c313af39844dc3428801f2d9d1fbec25fe728)
- [`d45f4d9c — record PR fix lane revision 4 in its contracts and ADRs`](https://github.com/drungrin/gsd-path/commit/d45f4d9c9edb829ebf0c69b8c81a4b5589fd99a2)

### Recurrence and decision change

This release changes the two lane decisions that the 1.7.1.66 panel traced
most pilot defects to, instead of patching another symptom:
- Releases 1.7.1.57, 58, and 59 patched the inference of a round's waves from
  `PLAN.md` geometry. A round now owns an approved membership file.
- Release 1.7.1.62 made the views tolerate a thinner delta review, and the
  evidence-range fallback stayed open. The wave gate now applies the final
  gate's content rules to the views a delta produces.

Two further review-panel rounds checked the design before the code. The
implementation corrected three points that both panels missed:
- Most repairs come from `fix-tasks` without a new approval.
- The state lock does not span worktrees.
- Changing the depth of a reviewed delta wave would break its history.

### Behavior changes

- **Round membership.** `pr_fix_lane.py bind` writes
  `.project/plan/pr-fix-round-<n>.json`. It holds the ruling groups with
  their items, findings, and closing task, each member task's contract
  digest, and each repair with its source review. Member tasks carry
  `lane_round: <n>`.
  - The patch approval records the membership digest in the round directory.
  - Build entry refuses a membership that differs from it.
  - `fix-tasks` binds repairs of member tasks.
  - The plan gate, the regression exemption, and the views read the
    membership. The exemption now ends at a fallback.
  - An open round from an earlier runtime is refused with the exact
    `fall-back` command.
- **Early final validation.** The round's first lane wave carries the
  cumulative assessment: every member task, the membership digest, and the
  judged coordinator and member heads.
  - At that wave's gate the views are rendered and checked with the final
    gate's content rules, with gap 1 deferred to ship.
  - The delta parser refuses repeated or contradictory entries and closed
    items without evidence.
  - At ship the judged heads must still hold, and later coordinator commits
    must be lane bookkeeping only.
  - A fallback records its kind.
- **Provenance.** `validate_views` recomputes each capsule digest from the
  archived baseline files, walks the chain of earlier rounds, and re-proves
  the membership and the landing set. Views refuse INTENT or PLAN drift
  outside the round's waves.
- **Continuation.** `start` keeps the Log lines the archive undo drops in
  `.project/review/pr-fix-continuation-<n>.md`. `restore-lessons` re-appends
  the dropped lessons once in the ship lessons step.
- **Approval comments.** `snapshot --record-only` captures unanswered inline
  comments of an approval or comment review on the published head. `threads`
  answers them on that head. `ship-check` refuses while captured items are
  unruled.
- **`close-members`** waits, up to 30 seconds, while the forge still serves
  the exact head its lease push replaced. Any other head refuses at once.
- **Build entry** resumes a patch re-entry whose checkpoint a crash
  interrupted (applies upstream).

Validation:
- New tests cover:
  - the binding: skew both ways, a paired change after approval, a contract
    that survives appended Logs, repair binding, legacy refusal, the fallback
    move, and closed-round history;
  - the parser rules and coordinator equivalence;
  - the content-validator equivalence and deferred gap;
  - provenance tampering of a baseline file, the membership, the capsule
    digest, the landing set, and the round chain;
  - contract drift, approval capture, the forge stale reads, and the build
    entry resume.
- The end-to-end lane cycle, with guard hooks installed, now also runs:
  - a repaired round through `fix-tasks` to views;
  - a wave-gate content refusal;
  - the continuation and lessons restore;
  - an approval round answered on the unchanged head.
- The full Python suite ran in eight parallel shards: 3,916 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks` passed.

Limits:
- Deliver at a milestone boundary. An open round from an earlier runtime must
  fall back.
- Skew and content refusals are counted from gate receipts, because
  validators never write.
- No upstream submission.

## 1.7.1.66 — 2026-11-18

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 65 to 66.

Fork only (it fixes the PR fix lane of 1.7.1.53):
- [`49b958b5 — refuse stale lane views, let a viewed round fall back, and check the hand-off before locking`](https://github.com/drungrin/gsd-path/commit/49b958b5e0455bbee4f98d803959e291e30a4b87)

### Recurrence and decision review

After thirteen lane releases in two days, a two-model review panel assessed
the lane's design decisions. Its findings:
- Releases 1.7.1.57–59 are symptoms of inferring a round's waves from
  `PLAN.md` geometry.
- Release 1.7.1.62 and an open evidence-citation fallback are symptoms of a
  wave gate that accepts a delta review weaker than the final gate requires.

The owner chose a staged response:
1. This release fixes three panel findings that are not new symptom patches.
2. A later redesign gives each round explicit ownership of its tasks and
   validates the delta review at the wave gate with the shared final
   validator.

### Fixes

- Generated views could reuse a delta review after the product it judged had
  changed: a member rebase adoption with conflict resolution, a new member
  base, or a later landing. In one consumer round, that would have shipped a
  FINAL.md whose unaffected claims described the pre-rebase code. Only an
  unrelated format fallback prevented it. Views now refuse when any of those
  changes happened after the commit that recorded the delta review, and the
  round falls back to the ordinary final review.
- A `prepare-final` retry on a round in stage `viewed` called `fall_back`,
  which refused that stage, so `prepare-final` raised instead of falling
  back. A viewed round may now fall back.
- `start` locked the ruling before anything read the hand-off it produces
  (the 1.7.1.65 stranding). It now reads the generated hand-off the way the
  patch gate will. On a refusal, it records nothing.

Validation:
- New tests cover a delta review that stops covering the product after a
  later landing or member base change, an uncommitted review, the viewed
  fallback, and a ruling whose hand-off the gate would refuse. The
  end-to-end lane rounds that finish in views still do.
- The full Python suite ran in eight parallel shards: 3,887 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- The stale check reads the coordinator history. A member product change
  that leaves no coordinator trace, such as a hand push to the member branch,
  is caught only by the landing proofs.
- No upstream submission.

## 1.7.1.65 — 2026-11-18

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 64 to 65.

Fork only (it fixes the PR fix lane hand-off of 1.7.1.53):
- [`9987d2c2 — quote placeholder-shaped text in the lane hand-off and add regenerate`](https://github.com/drungrin/gsd-path/commit/9987d2c2a07ef4bce5fa0bcd0ef72e1f3d6a5a4b)

### A ruling that quotes a log format no longer strands the round

- A consumer's third lane round stopped at the patch gate. Four fix
  directions in the owner-approved ruling quoted log formats such as
  `'prazo-estourado sistema=<codigo>'`. The gate refuses a `<word>` token
  outside a code span as an unfilled template placeholder. `start` had
  already recorded the ruling and locked its digest, and the gate requires
  `pr-review-N.md` to equal the text generated from that ruling. No legal
  edit was left.
- The lane hand-off now puts every placeholder-shaped token outside a code
  span in backticks: titles, groups, reviewer text, and fix directions. The
  output is deterministic, and the source and PATCH-FINDINGS.md stay
  field-for-field equal.
- `pr_fix_lane.py regenerate --repo <root>` rewrites an opened round's
  `pr-review-N.md` and PATCH-FINDINGS.md from its recorded ruling before
  plan approval. The snapshot, the ruling, and its digest are untouched.

Validation:
- A new hand-off test quotes a ruling log format and reviewer HTML, passes
  the placeholder check on every field, and keeps the source and findings
  equal. Without the change, it fails. The end-to-end lane test rewrites a
  stale `pr-review-1.md` with `regenerate` and passes the patch gate again.
- Read-only on the consumer's real round-3 ruling and items: all 20
  generated findings pass the placeholder check and match their source.
- The full Python suite ran in eight parallel shards: 3,885 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- The archive undo inside `start` still resets uncommitted STATE.md Log lines
  and ship-appended lessons to HEAD, as every uncommitted-archive undo does.
  Ship appends the lessons again at the next archive.
- No upstream submission.

## 1.7.1.64 — 2026-11-18

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 63 to 64.

Fork only (it extends upstream's runtime-pin coverage, #297, to forced
installer upgrades):
- [`7ffe2b7d — let an installer-only commit after the reviewed head keep the review`](https://github.com/drungrin/gsd-path/commit/7ffe2b7dc998dae48eb7458149b12285cca5d637)

### A forced runtime upgrade while a PR waits keeps the next round open

- The owner needed newer lane fixes in two consumers waiting at ship for a
  member PR's next review round. A forced installer commit at that point
  rewrites `.gsd-path/`, the GSD Path skills, and the installed contracts.
  `reviewed_head_covers` accepted only runtime-pin commits after the
  reviewed HEAD. The lane snapshot required strict equality. The next round's
  snapshot, the archive undo, and the ship checks would therefore all have
  refused a review that was still valid.
- Commits that touch only installer paths now keep the coverage. Any product
  path, merge, or empty commit still ends it. The lane snapshot uses the
  same coverage. `git_guard.py` shares the installer path lists from
  `_common.py`.

Validation:
- New coverage tests: a pin followed by a whole installer upgrade is covered.
  An installer commit that also touches a team skill, a product file, or
  `.claude/settings.json` is not covered.
- The second-round end-to-end test now forces an installer commit after
  round 1 is published. Round 2 then snapshots, starts, and reaches the
  final gate. Without the change, its snapshot refuses.
- The full Python suite ran in eight parallel shards: 3,884 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- The installer commit itself still needs `--no-verify` after plan
  approval. The guard keeps that gate, and the owner authorizes each use.
- No upstream submission.

## 1.7.1.63 — 2026-11-18

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 62 to 63.

Fork only (it fixes the PR conversation answers of 1.7.1.54):
- [`d8a4b3d1 — answer a reviewer reply that reopens an earlier PR conversation`](https://github.com/drungrin/gsd-path/commit/d8a4b3d10bd2ee051ea1a7479699934523f2f6df)

### A conversation the reviewer reopens is answered and resolved

- In a consumer PR's second round, the reviewer reopened a round-1 point by
  replying inside its old thread instead of opening a new conversation. The
  same point was also in the review body, so the round fixed it. The
  conversation, though, stayed open with no answer:
  - the snapshot kept only top-level comments, so the reply never became a
    round item;
  - `threads` found a conversation only by its first comment.
- A reply that an active change request adds to a conversation an earlier
  round opened is now a round item. A reply inside the request's own new
  conversation is still answered with that conversation. `threads` now finds
  a conversation by any of its comments.
- The consumer's open conversation was answered and resolved once with
  `threads --plan`, after the owner approved the text.

Validation:
- New tests cover the snapshot items with a reply to an earlier
  conversation, and the answer and resolution of that conversation through
  the reply. Without the change, both fail. The second-round end-to-end test
  now has the reviewer reopen the round-1 conversation. The round captures,
  rules, and closes that item through to the final gate.
- The full Python suite ran in eight parallel shards: 3,882 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- No upstream submission.

## 1.7.1.62 — 2026-11-18

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 61 to 62.

Fork only (it fixes the PR fix lane views of 1.7.1.53):
- [`37497acd — inherit the baseline Surface of an affected criterion in the lane's FINAL view`](https://github.com/drungrin/gsd-path/commit/37497acd78dad69c0928eccf37d605a7719813a8)

### A delta review without a Surface no longer forces a full final review

- A consumer's second lane round fell back to the ordinary final review with
  "FINAL.md SC4 is missing Surface". The delta review marked SC4, a Surface
  contract criterion, affected and gave its full verdict, but no `Surface`
  field. The template asked for that field without requiring it, and the
  view generator accepted the gap. The final gate refused the view only at
  the end, and the round paid three more review agents.
- The view now inherits the baseline FINAL.md `Surface` when the delta omits
  it. The criterion's surface does not change with a local fix, and a value
  the delta does give still wins. The delta template says so.

Validation:
- A new view test covers the inherited and the explicit Surface. Without the
  change, it fails.
- With the consumer's real round-2 capsule and delta review, a read-only
  rebuild of the view now carries SC4's Surface.
- The full Python suite ran in eight parallel shards: 3,880 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- It does not change a round that already fell back.
- No upstream submission.

## 1.7.1.61 — 2026-11-18

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 60 to 61.

Fork only (it fixes the resolving member rebase adoption of 1.7.1.49):
- [`304d0742 — let the resolution coder edit the conflicting paths of an awaiting member rebase`](https://github.com/drungrin/gsd-path/commit/304d07423da65c6e2a5b88703ab5dae24f03292b)

### The conflict resolution coder can write

- A resolving adoption (`--resolve-conflicts`) stops at
  `awaiting-resolution`. The build contract then dispatches one coder to edit
  the conflicting paths in the replay worktree. The pending adoption journal
  routes every phase to `block`, and the guard classified the replay
  worktree as member product. Every edit was refused. The earlier tests
  called the helper directly and never went through the guard. A consumer's
  first real resolution stopped there.
- While a journal is `awaiting-resolution`, the guard now lets writes through
  only on that journal's conflicting paths inside its replay worktree. Every
  other path stays product. `isolation.py` still refuses changes outside
  those paths and leftover conflict markers.

Validation:
- A new test classifies the conflicting path as writable, and another file in
  the replay, the bound checkout, and the same path after the stage changes
  as product. Without the change, it fails. The guard, member guard, and
  resolution suites pass.
- On the consumer's real awaiting journal, the new check accepted the
  conflicting `catalogo.ts` and refused another path.
- The full Python suite ran in eight parallel shards: 3,879 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- No upstream submission.

## 1.7.1.60 — 2026-11-18

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 59 to 60.

Fork only (it extends the member rebase adoption of 1.7.1.49 to the PR fix
lane of 1.7.1.53):
- [`3b4b1c73 — let a member rebase adoption carry a PR fix round's unpublished landings`](https://github.com/drungrin/gsd-path/commit/3b4b1c731965bf7015670b58f4d35b8bfc5a3c91)

### A PR fix round can resolve a conflict with the member default branch

- The second lane round of a consumer stopped at `prepare-final`: the
  member branch conflicted with its default branch, which had moved since
  the PR opened. `prepare-final` asked for a member rebase adoption with
  `--resolve-conflicts`. The adoption refused with `remote-moved`, because
  the published PR head was the previous round's head and the round's new
  landing sat on top of it, unpublished. The lane publishes only through
  `close-members` after final review, so the two helpers blocked each other.
- The adoption now accepts a published head that is a strict ancestor of
  the local tip, but only when the pending member close names exactly that
  head. The lease, the preserved close, and the open-PR proof use the
  published head. The receipt validator accepts that shape.

Validation:
- New adoption tests cover a round's unpublished landing rebased over the
  published PR head, with the lease, the preserved close row, and the receipt
  checked. They also cover the refusal when no pending close names the
  published head. Without the change, both fail. The existing adoption suite
  passes (72 tests).
- A read-only preview on the consumer's real member, with the new code,
  passed. It leases the published PR head and replays the milestone's
  landings onto the moved default branch.
- The full Python suite ran in eight parallel shards: 3,878 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- The adoption publishes the round's landing to the PR before final review,
  as it does with every adoption.
- No upstream submission.

## 1.7.1.59 — 2026-11-17

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 58 to 59.

Fork only (it fixes the PR fix lane of 1.7.1.53):
- [`8f29b8bd — keep landed delta waves legal once no lane round is open`](https://github.com/drungrin/gsd-path/commit/8f29b8bd72c400ed18203fa832eb546bb94ae3f6)

### Earlier lane waves no longer block a later ordinary patch

- Suppose a milestone's lane round has finished, or a later change request
  takes the ordinary record-only route. Any later patch plan was refused
  with "Review depth: delta is legal only in an open PR fix lane round",
  because `PLAN.md` still held the earlier round's landed delta waves.
- With no lane round open, landed delta waves are now history. Only a delta
  wave with unfinished work still needs an open round.

Validation:
- A unit test covers a finished round's landed delta wave followed by a
  standard repair wave, and an unfinished delta wave with no open round.
- On a consumer's archived plan (delta waves 7 and 8 landed, standard waves
  9 and 10), a read-only run of the gate passed both with no open round and
  with a second lane round in wave 11, and would record wave 11.
- The full Python suite ran in eight parallel shards: 3,876 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- No upstream submission.

## 1.7.1.58 — 2026-11-17

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 57 to 58.

Fork only (it fixes the PR fix lane of 1.7.1.53):
- [`73ad6d9e — let a later PR fix round own only its delta waves`](https://github.com/drungrin/gsd-path/commit/73ad6d9e3be63931d0fb1670342bcfca5f1fb7a7)

### A second change request in the same milestone can use the lane

- A consumer's second lane round in one milestone stopped at the plan gate.
  The gate and the lane views treated the first delta wave of the whole plan
  as the lane wave. The second round's PATCH-FINDINGS.md was therefore
  checked against the first round's tasks, which cite other ids, so the gate
  could never pass. The earlier end-to-end test stopped right after the
  second `start` and never planned the round.
- `start` now records the round's first wave (`first_wave` in the round
  record). The plan gate and the views use only the round's own delta waves.
  Earlier rounds' delta waves are landed history and must be done or
  withdrawn.
- A round opened by an earlier runtime has no `first_wave`. The plan gate
  takes the first delta wave with unfinished work and records it.

Validation:
- The second-round end-to-end test now drops `first_wave` to act as an older
  round, plans round 2 in its own delta wave, lands it, passes the delta
  wave gate, and gets `lane: views` and a passing final gate. Without the
  change it fails. A unit test covers earlier rounds as history and the
  recorded first wave.
- On the consumer's real plan (delta waves 7 to 11, round 2 in wave 11), a
  read-only run of the new gate passed and would record wave 11.
- The full Python suite ran in eight parallel shards: 3,876 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- A consumer already past plan approval can take this runtime only with an
  owner-authorized forced installer commit, as in 1.7.1.57.
- No upstream submission.

## 1.7.1.57 — 2026-11-17

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 56 to 57.

Fork only (it fixes the PR fix lane of 1.7.1.53):
- [`7d04c995 — continue a fallen-back PR fix round on the ordinary patch route`](https://github.com/drungrin/gsd-path/commit/7d04c995b1e20b785bf97dc9a2176bf3c86fb42d)

### A lane round that falls back can still be repaired

- In the first consumer pilot of the lane, the delta review recorded a new
  integration risk. `prepare-final` therefore fell back to the ordinary final
  review, as designed, and that review blocked on a real defect.
- The plan gate then refused every patch plan while `PLAN.md` held delta
  waves:
  - With the round still open, coverage counted only the first delta wave
    against PATCH-FINDINGS.md.
  - With the round closed, delta depth was illegal.
  The milestone had no legal route left.
- `prepare-final` now marks the round `fell-back` when the views cannot stand
  in for the final review. When that review blocks, the plan gate treats the
  landed delta waves as history and accepts the repair in a standard wave
  after them. New work in a delta wave is refused. The round stays active, so
  the delta wave reviews still validate and `threads` still answers the PR.
- `pr_fix_lane.py fall-back --repo <root> --reason <why>` marks a round that
  fell back under an earlier runtime.

Validation:
- The end-to-end fallback test now marks the round, revalidates the landed
  delta wave review, passes the plan gate with a standard repair wave, and
  refuses new work in the delta wave. Unit tests cover the plan gate after a
  fallback and the stages that may fall back.
- On a copy of the consumer orchestrator stuck at that point, the 1.7.1.55
  plan gate refused the repair plan, and this runtime accepted it. The copy
  then went through the patch approval, build start, recovery, readiness,
  brief, and handoff checks. It stopped at the member sidecar preparation
  because the copy had no `node_modules`.
- The copy also showed that the runtime cannot be switched in the middle of
  ship. `git_guard.py` refuses the installer commit once the milestone plan
  is approved, which keeps landed history task-proven. The copy needed a
  forced commit (`--no-verify`) to take the new runtime.
- The full Python suite ran in eight parallel shards: 3,875 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- A consumer already stuck in ship can take this runtime only with an
  owner-authorized forced installer commit. That commit was tested through
  build readiness on a copy, not through archive and integration.
- A fallback still costs a complete ordinary final review.
- No upstream submission.

## 1.7.1.56 — 2026-11-16

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 55 to 56.

Fork only (the `.sandbox-out/` folder is a convention of the Paseo sandbox):
- [`95debc49 — let every phase write the ignored Paseo scratch folder`](https://github.com/drungrin/gsd-path/commit/95debc49578225d1759d2f89d2844d617e4c81d2)

### Sandboxed orchestrators keep scratch files outside build

- In the Paseo sandbox, `~` and `/tmp` exist only in the VM. The only
  host-visible place for briefs, capability files, saved patches, and helper
  receipts is the orchestrator's git-ignored `.sandbox-out/` folder.
- The guard classified that folder as a product path. Outside the routed
  build phase, it refused every write there. A consumer orchestrator then kept
  an inspect capability file and a saved coder patch inside the VM, where the
  owner could not see them.
- A path under `<root>/.sandbox-out/` is now external while Git ignores it,
  through `.gitignore` or `.git/info/exclude`. A tracked file, an unignored
  folder, or a folder that is a link stays a product path.

Validation:
- New guard tests cover the folder before and after it exists, the inspect
  phase allowing a scratch write while still refusing a product write (Write
  tool and shell redirection), an unignored folder, a tracked file inside an
  ignored folder, a nested folder of the same name, and a linked folder.
  Without the change, three of the four tests fail.
- The full Python suite ran in eight parallel shards: 3,873 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- Only the folder named `.sandbox-out` at the repository root qualifies.
  A custom `$PASEO_SBX_OUT` elsewhere in the repository is still a product
  path.
- No upstream submission.

## 1.7.1.55 — 2026-11-16

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 54 to 55.

Fork only (it builds on the PR fix lane of 1.7.1.53 and 1.7.1.54):
- [`383923b8 — keep deferred work in a parking lot every milestone boundary decides`](https://github.com/drungrin/gsd-path/commit/383923b8a3629049e80a91255f4c49e26ccf6a3f)
- [`ceb8012c — record ADR 0007 and the parking lot in the phase contracts`](https://github.com/drungrin/gsd-path/commit/ceb8012c42a831152aabc519ff04d772743ece1d)

### Deferred work is decided at every milestone boundary

- On a consumer PR, 11 of 17 change-request items were answered "left for
  later". They included a request-forgery bypass and two data-loss paths.
  Nothing carried them forward. The next milestone was defined from its
  roadmap entry alone.
- `.project/PARKING.md` now persists across milestones, like LESSONS.md, and
  only `parking.py` writes it, from inspect to plan:
  - `sync` imports the `follow-up` items of recorded PR rounds once per
    source link. It also settles earlier planned items: `done` when a done
    task of that milestone's archive cites the `K###`, otherwise open again.
  - `add` parks items from a file with the owner's words.
  - `triage` records each decision verbatim: `planned` for this milestone,
    `scheduled` for a later milestone (a pending ROADMAP entry in program
    flow), or `dropped`. A `security` or `data-loss` item scheduled for later
    needs `accept_risk`.
- Gates:
  - The intent approval transition refuses an open item, a due schedule, or a
    schedule for a milestone that is no longer pending.
  - The build-start transition repeats that check and requires a citing task.
    This covers a promoted lookahead milestone.
  - The plan gate requires every item planned for this milestone to be cited
    in a non-withdrawn task's Context, and refuses citations of other items.
- At the last roadmap milestone, items must be planned or dropped, or a
  roadmap re-slice adds a final parking-lot milestone. When every entry is
  terminal, `check --gate program` lists what is still unresolved.
- PR fix lane `follow-up` rows may carry a `risk` class for the parking lot.
- A project without PARKING.md behaves as before.

Validation:
- New unit tests cover the round trip, deduplication, the write window, the
  triage rules, the define, plan, and build-start gates, settlement from
  archived tasks, the import of PR round follow-ups, and program completion.
- A copy of a consumer orchestrator at `inspect/active` took 11 items through
  `add`, `sync`, and `check --gate define` (11 open items refused). A schedule
  for a milestone missing from its roadmap was refused.
- The full Python suite ran in eight parallel shards: 3,869 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 590 resources, and `check:locks`
  passed.

Limits:
- Items found during build or review cannot be written until the next
  boundary. Review warnings stay in their review files until the owner parks
  them.
- A follow-up from the PR of the program's last milestone has no later
  boundary. It is reported at program completion, not enforced.
- Settlement trusts that a done task citing an item fixed it. The final review
  checks the task's criteria, not the item.
- No upstream submission.

## 1.7.1.54 — 2026-11-16

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 53 to 54.

Fork only (it extends the PR fix lane of 1.7.1.53):
- [`91547057 — answer and resolve PR review conversations on every route`](https://github.com/drungrin/gsd-path/commit/9154705704e627d281d99b00424b1dea729babf1)
- [`fdfb5066 — answer PR conversations in the ship contract and ADR 0006`](https://github.com/drungrin/gsd-path/commit/fdfb5066fc1aef5d4ff2062df5041866694fe8d2)

### PR conversations are answered and resolved

- A consumer member PR merged with 19 review threads and not one reply. The
  7 resolved threads were the ones the owner asked to close by hand. The 8
  threads of the change-request round stayed open after their fixes landed.
  A second PR showed the same pattern: 17 threads, no reply. The ordinary
  route never kept the comment ids. The 1.7.1.53 lane replied only to fixed
  inline comments, posted one review per reply, and resolved nothing.
- Every round of a GitHub member PR now records its items:
  - `snapshot --record-only` and `rule` capture the items and the owner's
    ruling when the lane does not apply. They never enter the lane: its
    plan, build and final gates read only lane rounds.
  - After `close-members` publishes the new head, `threads` runs on both
    routes. It posts one COMMENT review listing every item, review-body
    items included, and replies inside it to each inline item.
  - Fixed threads cite the published head and are resolved. Follow-up
    threads give the owner's reason and stay open. The reviewer still checks
    the resolved ones and can reopen any.
  - Markers make reruns post nothing twice. A pending review left by a crash
    is replaced.
- `threads --plan <file>` answers a PR outside a recorded round, such as a
  PR whose round started before this release.

Validation:
- New unit tests for one-review answering, resolution of fixes only,
  follow-ups left open, crash recovery of a pending review, waiting for the
  published head, English text, and the record-only round.
- The end-to-end lane tests now answer through `threads` and confirm a rerun
  posts nothing.
- A live run against a private, disposable GitHub repository used the real
  GraphQL mutations: one COMMENT review, a reply inside it, the thread
  resolved, and a second run that posted nothing.
- The full Python suite ran in eight parallel shards: 3,858 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 577 resources, and `check:locks`
  passed.

Limits:
- GitHub only.
- Replies speak for the PR author's account.
- A ruling that wrongly marks an item fixed resolves its thread; the
  reviewer's next round must catch it.
- No upstream submission.

## 1.7.1.53 — 2026-11-16

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 52 to 53.

Applies upstream (no fork-only code; the shard balance only):
- [`63c6767b — start shard zero with the Node step when balancing Windows CI`](https://github.com/drungrin/gsd-path/commit/63c6767b05aae08c3ae5e86c96258056c2c2be9e)

Fork only (upstream main `d5a30f5f` has no route for a PR change request):
- [`eff523ca — answer a PR change request with a proportional fix lane`](https://github.com/drungrin/gsd-path/commit/eff523caa51002cec5dad0c54fa4681196a43396)
- [`ee06c5d2 — record ADR 0006 and the PR fix lane in the phase contracts`](https://github.com/drungrin/gsd-path/commit/ee06c5d2da4f3a85ae114fa6357a94dc32affa3f)

### A PR change request no longer costs a full milestone cycle

- A change request on an open member PR could only go back through the
  route built for a red required check:
  - undo the archive;
  - a complete final review at the unchanged, already-approved head;
  - a patch plan with a planner and a plan panel;
  - landings that rerun every earlier Verify sharing a file;
  - a wave review and a second complete final review.

  On a consumer run, one return with six items took seven to eight hours
  and about twenty agents, and a one-line fix was estimated at about three
  hours. Measured across 30 milestones, cost per task does not grow with
  milestone size, so smaller milestones would not remove it.
- The opt-in PR fix lane (`pr_fix_lane`, user or project setting, `off` by
  default) keeps the frame (undo, archive transaction, pending-close rebind,
  exact-lease publication to the same PR) and replaces the middle
  ([ADR 0006](docs/adr/0006-pr-review-fix-lane.md)):
  - `pr_fix_lane.py snapshot` checks entry and writes a baseline capsule
    before any undo. Entry needs a GitHub member PR that is open, whose head
    equals the pending close, with an active change request and a passing
    archived final.
  - `start` records the owner's triage ruling verbatim, undoes the archive,
    and writes `review/pr-review-<n>.md` and `PATCH-FINDINGS.md`. It then
    blocks ship, so the existing patch route opens unchanged.
  - The orchestrator appends one `Review depth: delta` wave without a
    planner. A delta wave is legal only in an open lane round. It has one
    reviewer and no panel, and its tasks run only their own Verify.
  - `prepare-final` generates `FINAL.md` and the gap reports as views of the
    baseline plus the delta review, with a provenance record. A non-local
    change, a new integration risk, an unmet delta verdict, or any missing
    proof falls back to the ordinary final review.
  - `reply` answers each fixed inline comment once. `ship-check` refuses
    shipment while a change request is still active.
- A two-model design panel reviewed the ADR twice. The first revision built
  on the prepared archive with addenda. The panel rejected it because it
  broke the archive inventory, the FINAL-pinned reviewed heads, and the
  source-advance proofs.

Validation:
- New unit tests: `tests/test_pr_fix_lane.py`, 18 tests.
- New end-to-end tests: `tests/test_pr_fix_lane_cycle.py`. They run real
  repositories with guard hooks and a fake GitHub API, through:
  - ship to an open PR;
  - change request, snapshot, start and patch gate;
  - delta wave, landing and delta gate;
  - generated views and the final gate;
  - archive preflight and republication to the same PR;
  - an idempotent reply;
  - ship-check, merge, ship commit and `archive_milestone validate` on the
    committed archive.

  They also cover a second round on the republished head, and the fallback
  for a non-local delta.
- A live run against a private, disposable GitHub repository confirmed the
  PR, review and inline-comment shapes and the reply endpoint, and that a
  rerun does not repeat a reply. It also showed that GitHub files each
  inline reply under a new `COMMENTED` review; a unit test now covers it.
  GitHub refuses a change request on one's own PR, so that state was
  simulated on the real review.
- The full Python suite ran in eight parallel shards: 3,849 tests, 41
  skipped, no failures.
- The daemon suite passed: 496 tests, 13 skipped.
- Node tests passed: 118, one skipped.
- Resource synchronization checked 577 resources, and `check:locks`
  passed.

Limits:
- GitHub members only. Azure members, single-repo pull-request, and
  `external-landing` integration refuse the lane and name the ordinary
  route.
- The PR description is not yet compared with the last Path publication;
  the existing editorial rules keep a substantive human-edited body.
- The time targets (one-line fix ≤ 45 minutes, five small items ≤ 2 hours)
  are unmeasured until the first consumer pilot.
- No upstream submission.

## 1.7.1.52 — 2026-11-15

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 51 to 52.

Applies upstream: the first commit carries no fork-only code. On upstream main
`d5a30f5f` it conflicts only in `file_kind`, which the fork split into
`path_kind` and `file_kind`. There the same `try`/`except UndecodableEvidence`
wraps upstream's inline Markdown read. Its two new tests pass there, and the
module's failure set is the same with and without the patch:
- [`d33613bb — count non-UTF-8 Markdown as a docs signal`](https://github.com/drungrin/gsd-path/commit/d33613bb197eb4aa5b6c0ec221d7cca8d482b5fd)

Fork only (member inspection at a pin):
- [`4c5b31ad — classify non-UTF-8 member Markdown as docs at a pin`](https://github.com/drungrin/gsd-path/commit/4c5b31ada28ee90390021e57ef69e346fce29ce4)

### Non-UTF-8 Markdown is content, not a detection failure

- A consumer's milestone added a deliberately broken upload fixture, a `.md`
  file whose bytes are not UTF-8, to a member repository. The next
  milestone's inspection stopped before any sidecar: `classify_revision`
  raised `cannot read Markdown evidence` and the member became
  `unverifiable`, even though its source files already made it brownfield.
  The same strict read in `classify` stops project detection for any
  repository with such a file.
- Detection now treats a Markdown file that is not UTF-8 as existing content:
  a `docs` signal from the working tree or a pinned revision, and a `git`
  signal when only the index has it. It never makes a repository greenfield,
  so this keeps the fail-safe direction of upstream's earlier change from
  "no body" to an error. A non-UTF-8 `STATE.md` or any other evidence keeps
  strict decoding (`UndecodableEvidence` is a `DetectError`).

Validation: upstream's `test_unreadable_markdown_errors`, which asserted the
error, is replaced by tests for a working-tree file (title plus a bad byte,
and pure binary) and a staged-only file; a new revision test checks that
`classify_revision` and `classify` agree on a committed binary `.md`.
`classify_revision` on the consumer member's pinned commit now returns
brownfield with the fixture as a `docs` signal. The full Python suite ran in
eight parallel shards (3,823 tests, 41 skipped, no failures), the daemon
suite passed (496 tests, 13 skipped), Node tests passed (118, one skipped),
resource synchronization checked 558 resources, and `check:locks` passed.
The release commit changes only version metadata and this entry.

Limits:
- The docs audit still lists such a file in its inventory by path; the
  auditor finds no claims in it.
- No upstream submission.

## 1.7.1.51 — 2026-11-14

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 50 to 51.

Applies upstream as is. The commit carries no fork bookkeeping, and on upstream
main `d5a30f5f` it applies with one trivial conflict, both sides appending at the
end of `scripts/_common.py`; its tests pass there:
- [`38136b17 — end each pipeline helper call with a GSD-RECEIPT v1 line on stderr`](https://github.com/drungrin/gsd-path/commit/38136b1799ff2fe4458b2dc7579ebed687fbbd28)

### Receipt line on stderr

- An orchestrator often sends a helper's stdout to a file or through a filter,
  and many command lines end in `echo`. The transcript then keeps neither the
  helper's receipt nor its outcome: a blocked landing, a model the host cannot
  run, or a failed handoff check reads like any command that exited 0.
- The 22 pipeline helpers an orchestrator runs from a shell now end each call
  with one line on stderr, through `_common.cli_receipt`:
  `GSD-RECEIPT v1 {"cmd", "exit", "outcome", "script", "status", ...}`, with
  `task`, `wave`, `cycle`, `commit` and a one-line `reason` when known.
  `outcome` is `fail` for a nonzero exit or a blocked, error, failed or refused
  result, `warn` for a question or a blocking route, and `ok` otherwise. Stdout
  and the exit status do not change. The format is documented in `RUNTIME.md`.
- A helper started by another helper writes no line
  (`GSD_PATH_RECEIPT_NESTED`), so a parent's captured stderr stays its
  evidence; the dispatch `_child` wrapper clears the mark for the child it
  starts. A typed refusal, whose stderr is one JSON object callers parse whole,
  writes none. Hooks are not wrapped, because their stderr goes back to the
  model. `GSD_PATH_RECEIPT=off` turns the line off.
- Readers: the Paseo Sonar plugin prefers this line over its own reading of
  helper output, and works without it. Session forensics can read a helper's
  outcome from any transcript that shows stderr.

Validation: 11 new tests in `tests/test_receipt_line.py` cover the line for a
landing, a blocked result behind exit 0, a question, a blocking route, a
nonzero exit with the last error line, a one-line bounded reason with escaped
direction marks, unreadable output, the pass-through of `main()`'s result and
`SystemExit`, a typed refusal, nested and switched-off calls, the `_child`
wrapper, and a real `check_handoffs.py` process with and without the nested
mark. Two existing tests that compared a helper's whole stderr now allow the
receipt line beside it. The full Python suite ran in eight parallel shards
(3,826 tests, 41 skipped); its one failure, the native member lock test
comparing the whole stderr, was fixed and `tests.test_member_native` passed
on rerun (15 tests). The daemon suite passed (496 tests, 13 skipped), Node
tests passed (118, one skipped), resource synchronization checked 558
resources, and `check:locks` passed. The release commit changes only version
metadata and this entry.

Limits:
- A caller that sends stderr to a file or `/dev/null` drops the line too.
- Helpers outside the 22 (installers, migrations, hooks, status line) write
  none.
- No upstream submission.

## 1.7.1.50 — 2026-11-11

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 49 to 50.

Fork only, because it depends on a local release announcement that upstream
does not have. Upstream main `d5a30f5f` has no equivalent step:
- [`a83dae38 — pause at a milestone boundary when a newer fork release exists`](https://github.com/drungrin/gsd-path/commit/a83dae38908906fc2137b8621379e1a7779cbb37)
- [`bd2c3681 — announce each fork release for consumer upgrades`](https://github.com/drungrin/gsd-path/commit/bd2c368116d100c1adced7e898f460622a81fcdd)
  — the maintenance rule in `CLAUDE.md`.

### Consumer upgrade at the milestone boundary

- A consumer can take a new release at only one clean point: right after the
  router's transition into the next milestone's `inspect/active`, before
  inspect dispatches its sidecars. Reaching it took a hand-written stop
  prompt, then a manual backup, runtime upgrade with provenance, skills
  update, and an installation-only commit.
- `scripts/dev/consumer_upgrade.py announce`, run on the release commit,
  records the version, commit, and checkout in
  `~/.gsd-path/fork-release.json`. Paseo sandboxes mount `~/.gsd-path`, so
  sandboxed routers read it.
- After the boundary transition or `promote-next`, the router runs the
  bundled read-only `upgrade_window.py` once. When the announced release is
  newer than the skill VERSION stamp or the runtime pin, STATE is
  `inspect|define|research|decide|roadmap` with status `active`, and no
  linked worktree exists, the router stops and prints the host command.
  Invoking the router again skips the release, because ordinary routing never
  runs the check. Without an announcement the router behaves as upstream.
- `consumer_upgrade.py apply --project <root>` refuses before any change
  outside that window, with staged changes, or with dirty paths outside
  `.project/`. It backs up the installation paths under
  `~/.gsd-path/preserved/<project>/`, installs from a `git archive` of the
  announced commit rather than the working checkout, records the runtime
  provenance, moves `disabled-gsd-skills` into the backup, checks both
  VERSION stamps and the pin, and commits installation paths only.
  `--dry-run` runs the checks only.

Validation: 14 new tests in `tests/test_upgrade_window.py`. Nine cover the
helper: no announcement, current, available with the command, a stale runtime
alone, an upstream three-part version below a fork revision, phases outside the
window, a linked worktree, a malformed announcement, and a CLI that exits 0 on
error. Five run the real installers against a synthetic consumer from a clone
of this checkout: announce records the release commit and refuses a dirty
checkout; apply refuses `build/active` and a dirty `AGENTS.md` with no backup
and no commit; apply upgrades, leaves an uncommitted `SKILL.md` edit in the
checkout out of the consumer, commits installation paths only, and reports
`current` on a rerun. The full Python suite passed in eight parallel shards
(3,815 tests, 41 skipped). The daemon suite passed (496 tests, 13 skipped),
Node tests passed (118, one skipped), resource synchronization checked 558
resources, and `check:locks` passed. The release commit changes only version
metadata and this entry.

Limits:
- `apply` handles Claude project installs only and refuses when another
  host's skill root holds GSD Path skills.
- Consumers on 1.7.1.49 or earlier do not run the check yet. Their first
  upgrade to this release still needs the stop prompt; `apply` replaces the
  manual commands from that point.
- The upstream `check_update.py` notice still reads npm. Once upstream
  publishes a version above the fork's, a consumer would print an
  `npx @opengsd/gsd-path@latest --update` hint that replaces the fork with
  upstream. Not changed here.
- No upstream submission.

## 1.7.1.49 — 2026-11-11

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 48 to 49. This release
contains 1.7.1.47 plus the changes that 1.6.2.48 delivered on the
maintenance branch. Main already has that release's two archive-undo fixes
(`c26bbc9c` and `c9eac8b6`).

Changes that apply upstream. Upstream main has member pull requests, the
member lock, and `prepare-final`. The probe is self-contained; the
`prepare-final` hunk needs a small context port.
- [`b868b01c — block final review when a member branch conflicts with its default`](https://github.com/drungrin/gsd-path/commit/b868b01c246c15a22b3c4bbe75ff3b9230548da2)
  — the same change as 1.6.2.48's `ba807c6b`.
- [`055ae19d — keep one unreadable member from hiding another member's conflict`](https://github.com/drungrin/gsd-path/commit/055ae19d6d73722ee61cd2ff5f2f29ed4210aca8)
  — the same change as `e009a47f`.

Fork only, because member rebase adoption exists only in this fork:
- [`87ddaf79 — adopt a conflicting member rebase through a reviewed resolution`](https://github.com/drungrin/gsd-path/commit/87ddaf79ac98612d88b4256c6352040fcf55487d)
  — the same change as `2feac105`.
- [`d88cf9a3 — bind every resolved adoption proof to its reviewed tip and review`](https://github.com/drungrin/gsd-path/commit/d88cf9a3ef2e1a71ae422bd0f3e1758717ea134f)
  — the same change as `0c363b83`.
- [`032ac70d — keep an edited resolution review abortable`](https://github.com/drungrin/gsd-path/commit/032ac70d5446d051645f72cfe0564dc49dc70e6f)
  — the same change as `becdf62c`.

See 1.6.2.48 for the behavior, the review findings, and the limits. The
maintenance branch is merged into main with the `ours` strategy again. All
five commits cherry-picked onto main without conflicts. On main, after an
undone archive, `c9eac8b6` still rebinds a pending close to a descendant
head. A rebased head does not descend from the old head, so it follows the
adoption's preserved close instead.

Validation: on main with the five commits, the full Python suite passed
(3,801 tests, 41 skipped, eight shards), the daemon suite passed (496
tests, 13 skipped), Node tests passed (118, one skipped), resource
synchronization checked 556 resources, and `check:locks` passed. The
affected modules passed 148 tests, including the archive-undo tests from
1.7.1.45. The release commit changes only version metadata.

Limits: the same as 1.6.2.48. Consumers on the 1.7.1 line get the skill
text with their next skill update, and the helpers with the runtime pin.
No upstream submission.

## 1.6.2.48 — 2026-11-11 (maintenance)

A maintenance release on the branch `chore/runtime-1-6-2-27-maintenance`:
1.6.2.32 plus a reviewed path for a member pull request that conflicts with
its default branch, and the two archive-undo fixes that path needs. It still
excludes 1.6.2.28, the upstream synchronization of 1.6.2.29, and the 1.7.1
line. Upstream package base remains `1.6.2`, synchronized through tag
`v1.6.2`. The fork revision continues from 47 to 48.

Changes that apply upstream (upstream has member pull requests and
`prepare-final`, but no member rebase adoption):
- [`ba807c6b — block final review when a member branch conflicts with its default`](https://github.com/drungrin/gsd-path/commit/ba807c6bed8664521c3ef9dc82937e4103492e60)
- [`e009a47f — keep one unreadable member from hiding another member's conflict`](https://github.com/drungrin/gsd-path/commit/e009a47fe7a5cdc7cf2323564caf365ee0ac5c73)

Fork only (member rebase adoption exists only in this fork):
- [`2feac105 — adopt a conflicting member rebase through a reviewed resolution`](https://github.com/drungrin/gsd-path/commit/2feac105a1b8db7229f2f5855ae508634573643b)
- [`0c363b83 — bind every resolved adoption proof to its reviewed tip and review`](https://github.com/drungrin/gsd-path/commit/0c363b8313cd7d1f726596942c6096c7fd02813f)
- [`becdf62c — keep an edited resolution review abortable`](https://github.com/drungrin/gsd-path/commit/becdf62c0bff8363241bdd7b7695d5c59c007fd2)

Ported from main for this line:
- [`001463aa — undo the lessons a ship appended with its uncommitted archive`](https://github.com/drungrin/gsd-path/commit/001463aa11795fe46f7e64316a60894be53095b8)
  — the same change as main's `c26bbc9c`, which applies upstream.
- [`a07e2a55 — delete an uncommitted archive's own publication copies`](https://github.com/drungrin/gsd-path/commit/a07e2a55a76a6e5f74ef76169d7caad94bc5fb31)
  — the undo part of main's fork-only `c9eac8b6`. Its close-members rebind
  is not ported: on this line, the adoption rebinds the preserved close.

### Member mergeability before final review

- In a consumer milestone, a member pull request was found to conflict
  with its default branch only when ship published it. By then final review
  had already passed, and seven pull requests from other people had reached
  the default branch.
- `isolation.py member-mergeability` fetches each locked member's default
  branch into a disposable object store and merges it with the bound branch
  there. It changes no ref, FETCH_HEAD, index, or worktree.
- `prepare-final` runs it first. A `conflict` blocks before the landing
  proof, project Verify, or any reviewer. An unreachable remote, an
  unreadable member, or an older runtime is recorded only as advisory.
  Ship reruns the probe before archive preparation.

### Conflicting member rebase adoption

- Before this release, adoption refused any replay conflict. A member
  branch whose default branch had moved into the same lines therefore had
  no legal path: the bound branch never takes a merge, and the squash proof
  refuses unreviewed resolutions.
- With `--resolve-conflicts`, each conflicting commit is replayed favoring
  the member side of its conflicting hunks. This is Git's deterministic
  merge, and every validator recomputes it. Every other replay stays exact.
  The helper stops at `awaiting-resolution` with the replay worktree and
  publishes nothing.
- `member-rebase-resolution` reports the conflicts, their three sides, the
  allowed paths, and the candidate tree.
- A coder restores only the conflicting paths. A review at
  `.project/build/member-rebase-resolution/<member>-<old tip>.md` binds the
  exact tree with `Verdict: pass`. Then `--resolution-ruling` commits the
  resolution without member hooks, proves it, and publishes it.
- Scope, conflict markers, a stale or failing review, a committed review,
  and non-content conflicts refuse. Abort still rolls back an unpublished
  adoption.
- The receipt becomes `member-rebase-adoption/v2` only when an adoption
  records a resolution: its conflicts, commit, tree, review digest, and
  ruling. The adoption commit also adds the review. v1 receipts validate
  unchanged.

### Archive undo for a reopened ship

- Undo of an uncommitted ship archive refused the lessons that ship had
  appended and the archive's editorial publication copy. The blocked
  consumer is in exactly that state: archive prepared, member PR open.
- Undo now restores those lessons and returns them for the next ship. It
  also deletes the archive's own untracked publication copies, as on main.

An independent code review of the adoption found two critical gaps and one
important gap, all fixed before release:
- a sibling commit could stand in for the reviewed resolution tip;
- a review committed early made a published adoption unprovable;
- the review's content was not rechecked after apply.

A re-review found that the content recheck could block abort, which was
also fixed. The probe's per-member masking and the quoting of non-ASCII
paths were fixed as well.

Validation: on this branch at the final tree, the full Python suite passed
(3,481 tests, 39 skipped, eight shards), the daemon suite passed (389
tests, 12 skipped), Node tests passed (118, one skipped), resource
synchronization checked 616 resources, and `check:locks` passed. The new
modules `test_member_rebase_resolution` and `test_member_mergeability`
cover apply, resume, abort, tampering, CLI, archive close, and
prepare-final. Each review finding has a regression test. The existing
adoption tests (66) pass unchanged.
- Against the blocked consumer's member repository, the simulated replay
  of its 31 commits found the 3 conflicting commits and their 10 paths
  that its pull request reports. The member checkout was left unchanged.
- The consumer sandbox's Git (2.53) supports `merge-tree -X`.
- The archive undo preview, run with this branch's helper on the consumer,
  now passes. It restores 8 appended lessons and deletes the publication
  copy.

Limits:
- Only content conflicts can be resolved. Delete/modify, rename, and mode
  conflicts still refuse.
- The resolution is reviewed, but no behavior is proven until ship reruns
  project Verify and the member final review at the new tip.
- Changes to the skill text reach a consumer only through a skill update.
  A consumer that receives only the runtime pin gets the helpers, and its
  orchestrator needs the procedure in the prompt.
- Not yet on main; the port is the next release.

## 1.7.1.47 — 2026-11-10

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 46 to 47.

Fix:
- [`dd2aa85f — validate collect expectations and settle a retired native record`](https://github.com/drungrin/gsd-path/commit/dd2aa85f8b00b0603dea57163da6af19176ab61c)
  — applies upstream: upstream main has the same unvalidated
  `--expected-destination` input, the same strict journal reader, and the
  same `finish` call outside the failure-recording block. The patch needs a
  small port, because the context in `isolation.py` and
  `tests/test_isolation.py` differs from upstream main.

### A commit SHA as the expected destination broke every status read

- In a coordinator build, the orchestrator collected six wave-1 review and
  panel reports with `--expected-destination <review base commit>`.
  `collect-artifact` accepted the value and, because each destination did
  not exist yet, completed the collection. Its journal reader accepts only
  the literal `base` or a SHA-256, so afterwards status, diagnose and build
  recovery all failed with "artifact collection journal has invalid
  expected destination".
- `collect-artifact` now refuses such a value before writing a journal, and
  its help text names the literal `base`. A complete journal already written
  with such a value is read as inert history, so the affected repository
  recovers without editing `.git`. An incomplete journal with an invalid
  value still refuses, since its retry would use the value.

### A retired native member sidecar left its dispatch record unsettled

- The owner ruled a repair task while a native member task (an operator
  pause) was halted. Its member sidecar was retired and the task reset to
  pending without `finish`. Build recovery then refused with "settle
  dispatch records before recovery", and `finish` stopped with "has no
  activated live copy" before it reached the block that records a failure,
  so the record kept a null outcome. Only `round` could settle it, and
  `round` would have resumed the build and redispatched the task.
- `finish` now records that stop as `blocked`, which recovery accepts. A
  retry at a new base opens a new attempt; a retry at the same base still
  reopens the blocked native record.

Validation: the three new tests fail on the previous code and pass with the
fix. They cover a commit, `BASE`, and an empty string refused as the
expected destination with no journal written, a complete journal with a
commit expectation read as inert while an incomplete one still refuses,
and a member sidecar retired before `finish`: recovery refuses, `finish`
records `blocked`, recovery then accepts, and a new attempt lands. The full
Python suite passed in eight parallel shards (3,775 tests, 41 skipped). The
daemon suite passed (496 tests, 13 skipped), Node tests passed (118, one
skipped), resource synchronization checked 556 resources, and the lock
check passed.

Limits:
- The consumer still has to rerun the refused recovery after installing
  this runtime; `finish` must run once for the halted task to settle its
  record.
- No upstream submission has been made.

## 1.7.1.46 — 2026-11-10

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 45 to 46.

Fix:
- [`570523ec — adopt a pull-request member landing made by another PR`](https://github.com/drungrin/gsd-path/commit/570523ec0cd7ebdda2e247501f68998f388c2b12)
  — applies upstream: upstream allows `--adopt-landed-member` only for
  direct-mode members and matches the other PR by head SHA the same way. The
  commit does not apply to upstream main as is, because this fork's
  `integrate_member_pull_request` also carries Azure Repos, editorial
  publication and the pending-PR advance; an upstream submission needs a
  port onto upstream's GitHub-only function.

### A member landing made by an owner-approved PR from another branch

- In a coordinator milestone, the owner ruled that five members merge a smoke
  PR (`smoke/<milestone>`) during build, so the OIDC checks could run from the
  default branch. In four members that PR carried the reviewed HEAD itself,
  or a merge commit on top of it. At ship, `close-members` looked up the
  member PR by the reviewed HEAD's SHA, found the merged smoke PR, and
  refused with "GitHub pull request head is not the bound branch". A PR from
  the bound branch could not exist, because it would have no difference.
  `--adopt-landed-member`, which handles a reviewed HEAD that reached the
  default branch outside Path (#458), refused every pull-request member.
- A pull-request member whose reviewed HEAD is on the default branch, with no
  milestone tag and no merged PR from its bound branch, now gets the
  direct-mode refusal that names `--adopt-landed-member <member>=<live tip>`.
  With that user-approved flag, close-members publishes the bound branch and
  an `adopted-landing` tag at the tip and opens no PR. Validation accepts the
  tag for pull-request members, and a rerun does not reopen the member. An
  open PR from the bound branch, a wrong tip, or an unlanded head still
  refuses. A merged PR from the bound branch keeps the ordinary path.

Validation: the new tests fail on the previous code (21 failures and errors
across three modules) and pass with the fix. They cover the refusal that
names the adoption, an adoption that opens no PR and revalidates, a wrong
tip, an unlanded head, an open milestone PR, the flag reaching a
pull-request member, and an adopted row that is not reopened. Two existing
tests that asserted the direct-only rule now assert the new behavior. The
full Python suite passed in eight parallel shards (3,772 tests, 41
skipped). The daemon suite passed (496 tests, 13 skipped), Node tests passed
(118, one skipped), resource synchronization checked 556 resources, and the
lock check passed.

Limits:
- An adopted pull-request member records no milestone PR. Human review of
  that code happened in the other PR, which the owner approved.
- A member whose other PR was a squash merge does not qualify, because its
  reviewed HEAD is not on the default branch; it closes through an ordinary
  PR that may repeat the squashed commits.
- No upstream submission has been made.

## 1.7.1.45 — 2026-11-10

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 44 to 45.

Fixes:
- [`c26bbc9c — undo the lessons a ship appended with its uncommitted archive`](https://github.com/drungrin/gsd-path/commit/c26bbc9ce93ffc2576ad3359a373e5640bdf7fcf)
  — applies upstream: upstream `pipeline_undo.py` refuses the same
  LESSONS.md change. The code and docs apply to upstream main cleanly; the
  test class conflicts only on the fork's neighbouring tests at the end of
  the file and passes on upstream code once appended there.
- [`c9eac8b6 — reship onto the same open member PR after an undone archive`](https://github.com/drungrin/gsd-path/commit/c9eac8b6289415f77c0f768eac805287cff3d9b4)
  — fork-only: the editorial publications and the pending-PR rebind exist
  only in the fork.

### A red member PR check cannot go back to patch

- In a coordinator project, `close-members` opened the member PR before the
  ship commit, and its required CI check failed on a timing test the
  milestone had added. The owner chose to fix the test through the pipeline
  and keep the same PR. Undo of the uncommitted archive refused:
  `archive undo found unowned .project changes: .project/LESSONS.md,
  .project/publications/<archive>/<member>.json`. Ship step 3 writes the
  lessons, and `pr_editorial.py prepare` writes the publication, both before
  close-members. Upstream's undo refuses the lessons the same way.
- Even with undo unblocked, the re-ship would stop at close-members: the
  pending journal row names the old member head, and only a member rebase
  adoption could rebind it to the fresh FINAL head.
- Upstream #574 (`abandon-integration`, not in this fork) covers a different
  case: the coordinator's own PR after the ship commit. It closes that PR,
  and the re-ship opens a new one.
- Archive undo now owns LESSONS.md when the only change since HEAD is
  appended lines that start with `- <archive name> — `. It restores the
  file, removes it when the ship created it, and returns the dropped lines
  as `dropped_lessons`. It also deletes the archive's untracked
  `.project/publications/<archive name>/*.json`. Any other change to either
  path still blocks without mutation.
- close-members rebinds a pending pull-request row when fresh FINAL names a
  member head that descends from the row's head. It records
  `previous_reviewed_head` and lease-publishes the new head onto the same
  open, unmerged PR only when the published source is still the previous
  head, the PR is the recorded one without auto-complete, and every new
  commit is a proven task landing. A moved source, a closed or completed
  PR, an unproven commit, or a head off that lineage refuses.

Validation: the new tests fail on the previous code (seven failures and
errors across the three test groups) and pass with the fixes. They cover
appended lessons with and without a LESSONS.md at HEAD, five other
LESSONS.md edits that block, the archive's publication copy, three
publication changes that block and an edited committed publication, the
same-PR advance, an unproven tail, abandoned and completed PRs, a moved
source, and a head off the pending lineage. A read-only undo preview against
the blocked consumer state now returns the archive undo with both effects.
The full Python suite passed in eight parallel shards (3,768 tests, 41
skipped). The daemon suite passed (496 tests, 13 skipped), Node tests passed
(118, one skipped), resource synchronization checked 556 resources, and the
lock check passed.

Limits:
- Azure may report the old PR source commit for a moment after the push;
  rerun close-members if its identity check refuses right after publishing.
- The dropped lessons must be appended again at re-ship; the runtime does
  not keep them.
- No upstream submission has been made.

## 1.7.1.44 — 2026-11-08

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 43 to 44.

Fix:
- [`516fe2f0 — keep multiline final evidence on one manifest row`](https://github.com/drungrin/gsd-path/commit/516fe2f057dd632342a8e100587626eafd5fdde6)
  — applies upstream: it cherry-picks cleanly onto upstream main `d5a30f5f`,
  where the same code fails the same way, and its test passes there.

### Multiline final evidence blocked the archive

- Upstream `c16a7206` (#294) taught the final gate and the archive to read a
  FINAL.md field written as indented sub-bullets. The archive kept that value
  with its line breaks, and `render-manifest` wrote it into one table row. The
  row spanned several lines, the manifest validator reads only lines that
  start with a pipe, and every such archive failed with "manifest success
  criteria do not match FINAL.md evidence in order".
- A consumer's ship stopped there after the final gate had passed: the
  Reference fields of three criteria were sub-bullet lists. The only recovery
  the runtime offered was to undo the archive and have the final reviewer
  rewrite an accepted report.
- The archive now stores the evidence joined by spaces, as it already stores
  sub-bullet criterion headings. The placeholder scan still reads the evidence
  as written. Single-line evidence is unchanged, so existing manifests stay
  valid.

Validation: the new test fails on the previous code with the consumer's
error and passes with the change. Against the consumer's prepared archive,
read-only, the previous code fails the row comparison and the new one matches
all four criteria. The full Python suite passed in eight parallel shards,
with `npm test`, `npm run test:sync`, `npm run test:daemon`, and
`npm run check:locks`.

Limits:
- The manifest shows multiline evidence as one line, with the sub-bullet
  markers inline.
- No upstream submission has been made.

## 1.7.1.43 — 2026-11-07

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 42 to 43.

Fix:
- [`cdeeea2d — accept repair waves without a later-numbered source review`](https://github.com/drungrin/gsd-path/commit/cdeeea2d629b8e35e03258c65960c36a4128aac7)
  — fork-only: it removes a fork rule and returns to upstream `1e7ca2aa`
  behavior.

### Repair-wave source proof removed

- 1.6.2.21 (`e3d3a796`) closed an upstream gap: completion required a review
  file for every PLAN wave, although upstream `ddc998bd` had made a repair
  wave need no review of its own. The fork also required each repair wave to
  name a source cycle and its source wave to have a review with a higher
  cycle number; 1.6.2.26 (`8c97aa42`) added a title-pair fallback. Upstream
  fixed the same gap a day later in `1e7ca2aa`, without the source proof, and
  the 1.7.1 sync kept the fork's stricter version.
- A build recovery restarts review numbering when it makes a wave's reviews
  stale. The proof then demanded reviews numbered past the pre-recovery cycle
  on an unchanged product. It blocked build completion four times in two
  consumer projects, each time after a recovery and with a post-recovery
  review that already judged the repairs. The latest case required 9
  canonical and 18 panel reviews. No case was found in which it caught a
  repair that no review had judged. This block came from the fork's rule.
- Completion and archive now accept a wave whose tasks all carry
  `## Review findings` without a review of its own, as upstream does. Repair
  receipts must still match an archived cycle and, for a task of the receipt's
  wave, a later one. The source wave's latest cycle must still pass, and
  `build_state` still holds the build while a blocked review has unfinished
  repairs. Judged repair waves keep reporting 0 review cycles, so manifests
  written by earlier fork releases stay valid. The fix-wave heading stays the
  documented form; completion no longer reads it.
- Two review panels (gpt and muse) preferred an epoch-aware version of the
  proof over removing it, because removal drops the mechanical check for
  repairs opened from a passing cycle on panel findings. The maintainer chose
  removal: the gap the rule was written for is closed upstream, and the rule
  had produced only false blocks.

Validation: the new tests fail on the previous code (six errors, one
failure) and pass with the change. Replayed read-only at the two blocked
commits, the previous validator refused and the new one accepted. Twelve
existing archives in four consumer projects give the same review counts
under both versions. The full Python suite passed in eight parallel shards
(3,758 tests, 41 skipped; five tests of the removed rule were deleted). The
daemon suite passed (496 tests, 13 skipped), Node tests passed (118, one
skipped), resource synchronization checked 556 resources, and the lock check
passed.

Limits:
- A wave of repair tasks opened from a passing cycle on panel findings is no
  longer mechanically held for a later review of its source wave. The build
  contract and final review cover it.
- Consumers get the change at their next milestone boundary; a milestone in
  build still runs its confirmation reviews.
- No upstream submission has been made.

## 1.7.1.42 — 2026-11-04

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 41 to 42.

Fix:
- [`fa51a970 — publish a finished child's final text recorded without a stop reason`](https://github.com/drungrin/gsd-path/commit/fa51a970f7e7c80079787742b6a0557e92a8d7d6)
  — fork-only: `stage-review` does not exist upstream.

### Proxied panel reports refused for a missing stop reason

- 1.6.2.30 through 1.6.2.33 accepted reports delivered through the host's
  `SubagentHandback` tool, including a call recorded with no stop reason. A
  final text message still had to record `stop_reason: end_turn`. Through a
  model proxy, Claude Code sometimes records the final text block and never
  records the stream's stop reason. A survey of 899 child transcripts in
  five consumer projects found 18 such finals: 17 from a proxied muse panel
  model and one from a proxied gpt panel model, none from a native Claude
  model, all with `finished: true` in the child's metadata. Fifteen were
  complete panel reports. `stage-review` refused them as having no completed
  final response. Parents then copied the text by their own scripts under a
  standing user ruling, which wrote no publication receipt. This block came
  from this fork's publication rule.
- A text-only reply with no stop reason is now accepted when it is the
  transcript's last conversational event, the metadata records `finished`
  as exactly `true`, it has a message id, every other event of that API
  message holds only thinking, and neither the reply nor those events carry
  an API error marker. An earlier message of that kind cannot be selected
  explicitly. The receipt records the transport as
  `final-message-unstopped`. Other stop reasons and every identity, report,
  and collection check are unchanged. Replayed over the survey, the rule
  matches the 18 finals; the 14 that start with a Markdown heading would
  publish and the other four still fail the report check.
- Two review panels (gpt and muse) chose this option over no change and over
  requiring the parent to pass the host notification's text. They found that
  equality with text the parent can read from the same transcript proves
  little. gpt added the strict `finished` value, the message id, the
  sibling API-error check, and the rule that an earlier message cannot be
  selected. muse asked whether one report can span several text events; no
  message among the 899 transcripts had more than one text event.

Validation: five of the new tests fail on the previous code and all pass
with the fix. They cover accepted finals with thinking, redacted thinking,
or no sibling and a trailing attachment; refusals for absent or non-boolean
`finished`, a missing message id, API errors, sibling calls or text,
mixed or unknown blocks, later events, explicit selection of an earlier
message, other stop reasons, and identity and report-text checks; and a
structurally valid partial report that still parses. The full Python suite
passed in eight parallel shards (3,763 tests, 41 skipped). The daemon suite
passed (496 tests, 13 skipped), Node tests passed (118, one skipped),
resource synchronization checked 556 resources, and the lock check passed.

Limits:
- The host's `finished` flag is the completion evidence. A child cut short
  after a whole text block that the host still marks finished would publish
  a partial report; the panel parser does not prove completeness. No such
  case appears in the survey.
- The cause inside Claude Code or the proxy is unconfirmed.
- Consumers receive the fix with a runtime update; a consumer in the middle
  of a milestone still needs a compatible runtime or a maintenance release.
- No upstream submission has been made.

## 1.7.1.41 — 2026-11-04

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 40 to 41.

Fixes:
- [`daf04d2e — accept a completed Azure landing that auto-complete triggered`](https://github.com/drungrin/gsd-path/commit/daf04d2ee31d9e4f6883dbbae2ed55d787634459)
  — fork-only: Azure Repos support does not exist upstream.

### Azure auto-complete blocks a completed member close

- The fork refused Azure auto-complete in every provenance check, copying
  upstream's GitHub auto-merge rule. In one coordinator project, the previous
  milestone added a required build-validation policy to the member's target
  branch. The owner then armed auto-complete on the member PR, and Azure
  completed it as a squash once the build passed. The squash tree equals the
  merge of the reviewed HEAD on the landing parent, the PR was closed by the
  owner, and no policy was bypassed. `close-members` still refused it. No
  recovery existed for a pull-request member, and validation queries the
  provider again on every run, so the ship stayed blocked with valid reviewed
  content already on the member's default branch. That block came from this
  fork's rule.
- A completed Azure landing now passes provenance when auto-complete
  triggered it, `closedBy` is a user (non-container, with an e-mail unique
  name), and no policy was bypassed. The reviewed-source, landing,
  first-parent, and squash proofs are unchanged. The completed incident PR
  reported `autoCompleteSetBy: null`: Azure documents the field as set while
  auto-complete is enabled, and clears it once the PR completes. `closedBy`
  is therefore the identity evidence. A setter that Azure still reports must
  also be a user.
- An open PR with auto-complete armed still refuses. This covers the
  awaiting-merge checks, the push of a new source to an existing member PR,
  and the member rebase adoption proof: the provider could land a newly
  pushed source before anyone looks at it. A rerun while an armed PR is still
  open therefore stops until the PR completes. Path still never enables
  auto-complete. GitHub auto-merge and merge queues are unchanged.
- Two review panels (gpt and muse) agreed that rejecting an already-completed
  landing protects no content beyond the Git proofs, and that the open-PR and
  source-advance refusals must stay. muse preferred an owner ruling per PR;
  the maintainer chose automatic acceptance because the required build policy
  makes auto-complete the ordinary path for every later milestone. The panels
  assumed the setter field survives completion; gpt warned against inferring
  a missing setter. The maintainer accepted `closedBy` as the evidence after
  the incident PR showed the field cleared.

Validation: The new tests fail on the previous provenance code (three failures) and pass
with the fix. They cover a completed landing that auto-complete triggered
with the setter cleared or recorded as a user, a service or group setter or
closer, policy bypass, a wrong landing, an open armed PR, and member close plus
revalidation. The full Python suite passed in eight parallel shards (3,753
tests, 41 skipped). The daemon suite passed (496 tests, 13 skipped), Node
tests passed (118, one skipped), resource synchronization checked 556
resources, and the lock check passed.

Limits:
- Acceptance trusts Azure's `closedBy` identity field. Azure documents it as
  the user who closed the PR, not explicitly as the user who armed
  auto-complete; in the incident they were the same person. A non-container
  identity with an e-mail unique name is evidence of a user account, not of
  who reviewed the final checks.
- No upstream submission applies.

## 1.7.1.40 — 2026-11-03

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 39 to 40.

Fixes:
- [`d9502ca6 — stop on command output in a sidecar and discard an exact reviewed list`](https://github.com/drungrin/gsd-path/commit/d9502ca6f64cbce773b6aa94655e85e3b42c479c)
  — applies upstream: its canonical files apply cleanly onto upstream main
  `040bfae2`, and the isolation, workflow, router-contract, and resource sync
  tests pass there (230 tests).
- [`6117fdb4 — discard reviewed command output from a member checkout`](https://github.com/drungrin/gsd-path/commit/6117fdb4e0cce265bc096686816e5730b8b3bc88)
  — fork-only: member inspection does not exist upstream.

### Command output left in an inspect sidecar

- The mapper and docs-auditor roles allow build and test commands in their
  sidecars, but collection, retirement, and the member checks refuse any
  path beyond the assigned artifact, and the guard denies deletes there. In
  one coordinator project, a member mapper ran `go build ./...` in five
  nested modules that each hold a single main package. Go wrote five
  executables into the pinned member checkout, and `advance-inspect` stopped
  with no recovery short of the owner deleting them on the host. The same
  block reproduces on upstream code for the coordinator pair: an extra file
  in either sidecar stops `finish-inspect`. A file in the docs sidecar
  stopped it after the mapper was already collected and retired, so a rerun
  could not complete.
- `check-inspect-output` proves an inspect sidecar changed nothing but its
  artifact. Single-repo and member `finish-inspect` run it for every sidecar
  before collecting any.
- `discard-inspect-output` (coordinator sidecars) and
  `discard-member-inspect-output` (member checkouts) delete an exact list of
  untracked files. The list must equal the untracked set outside `.project/`.
  Both refuse tracked or staged changes, paths under `.project/`, symlinks,
  nested repositories, and non-regular files, and never touch ignored files.
  A journal in the coordinator's Git directory records the request and
  reason before the first deletion, so only that request resumes an
  interrupted discard.
- The roles tell children to leave no file in the tree and to name any file a
  command left. The inspect skill discards only output the parent reviewed,
  records it in the STATE Log, and blocks for the user when a path could have
  changed what the child measured.
- Member inspection's runtime capability probe requires
  `check-inspect-output`, so an older selected runtime blocks with the upgrade
  message.
- Two advisory review panels (GPT and Muse) chose this design. They
  rejected automatic cleanup, which would erase the trace of a file that
  changed a measurement, and reverting member inspection. Member inspection
  added this stop compared with upstream, which does not map members; the
  panels judged the coverage worth keeping.

Validation: before the fix, an extra file in the mapper sidecar stopped
upstream `finish-inspect` with `unexpected sidecar paths`. With the fix
applied to upstream code, the same reproduction stops at
`check-inspect-output` and names the discard command. The new tests cover the
coordinator and member discards, refused lists, tracked and staged changes,
symlinks, nested repositories, interrupted discards, the CLI, and the
single-repo and member workflows. The full Python suite passed in eight
parallel shards (3,750 tests, 41 skipped). The daemon suite passed (496 tests,
13 skipped), Node tests passed (118, one skipped), resource synchronization
checked 556 resources, and the lock check passed.

Limits:
- The discard trusts the parent's judgment that the files are pure output; it
  cannot prove a file was never read.
- Deletion validates each path's parents before it starts, but a parent folder
  swapped for a symlink during the discard is not detected.
- No upstream submission has been made.

## 1.7.1.39 — 2026-11-03

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 38 to 39.

Fix:
[`afba9861 — re-read session folders and prices from the config file`](https://github.com/drungrin/gsd-path/commit/afba98612a1aef27d926e73d497c6bf197574f46)
— applies upstream: it cherry-picks cleanly onto upstream main `040bfae2`,
and the daemon config and watcher tests pass there.

### Daemon session folders and prices follow the config file

- The daemon read `session_dirs` and `prices` from `daemon.json` only at
  start. Another program that registers its own session folders, such as a
  sandbox integration writing transcripts outside the default locations,
  needed a daemon restart before those sessions counted.
- `serve` and `tray` now take both settings from the config file at the next
  session scan when the file's modification time changes. A folder added to
  the file starts counting and a removed one stops.
- Discovery settings (`parents`, `excludes`, depth) still change only through
  the settings API, so a project scan never sees them switch midway. An
  unreadable or invalid file keeps the settings in memory.
- `daemon/README.md` states the rule.

Validation: the seven new config tests fail without the change. The daemon
test modules passed (483 tests, 13 skipped), the daemon suite passed (496
tests, 13 skipped), Node tests passed (118, one skipped) and resource
synchronization checked 556 resources.

Limits:
- A config passed to `tray` without its file path is not re-read.
- No upstream submission has been made.

## 1.7.1.38 — 2026-11-03

Upstream package base remains `1.7.1`, synchronized through upstream main
`040bfae2`. The fork revision continues from 37 to 38.

Fix:
[`b33d0080 — split milestone usage at the ship commit time`](https://github.com/drungrin/gsd-path/commit/b33d00809d94a809b2a58cef331c5384eecaa753)
— applies upstream: it cherry-picks cleanly onto upstream main `040bfae2`,
whose daemon has the same day rule, and the daemon session and probe tests
pass there.

### Daemon usage per milestone split at the ship commit

- The daemon split usage per milestone by day: every turn dated on or before
  a milestone's `Shipped:` date counted toward it. The next milestone usually
  starts the same day its predecessor ships, so its first day of work counted
  toward the shipped milestone. In one coordinator project, about US$ 150 of
  the second milestone's first day counted toward the first, and the third
  milestone's first hours toward the second.
- The probe now reads each archived milestone's ship time from the commit
  that added its `MANIFEST.md`, using the author time that a rebase merge
  keeps. Turns at or before that time count toward the milestone, later turns
  toward the next. Without a committed manifest, or without Git, the whole
  shipped day still counts.
- `daemon/README.md` states the rule.

Validation: the two new tests fail without the change. Read-only against
that project, the probe returns both ship commit times and the split matches
an independent recount by ship commit time. The daemon test modules passed
(476 tests, 13 skipped), the daemon suite passed (489 tests, 13 skipped),
Node tests passed (118, one skipped) and resource synchronization checked 556
resources.

Limits:
- A squash integration leaves no ship commit in the default branch's
  history, so the ship time is the squash commit's author time, normally the
  merge time.
- The daemon still reads only the host's session folders. Sessions that a
  sandbox writes elsewhere are not counted until a `session_dirs` entry or
  the sandbox integration supplies them.
- No upstream submission has been made.

## 1.7.1.37 — 2026-11-02

Upstream package base is now `1.7.1`. The fork is synchronized through
upstream `main` commit
[`040bfae2`](https://github.com/open-gsd/gsd-path/commit/040bfae246cf033466d492544421e0874739a775)
(110 commits after the previous sync point `f46c9b72`, 86 of them without
merges; 51 after tag `v1.7.1`). The fork revision continues from 36 to 37.

Implementation:
- [`1aa0351a — synchronize upstream main`](https://github.com/drungrin/gsd-path/commit/1aa0351aa1196941830730032002c6ad53bc78fb)
  — a merge commit. Its conflict resolutions and the fork adaptations listed
  below are fork only.
- [`276f3b69 — keep a withdrawn completed repair in the repair count`](https://github.com/drungrin/gsd-path/commit/276f3b69da0508718f3649b7cedd839eb1f1412b)
  — fork only: the repair count is a fork feature.
- [`8f9737a6 — name the fork bound branch in the greenfield exception`](https://github.com/drungrin/gsd-path/commit/8f9737a605a989971b4b93373471156627a23bba)
  — fork only: a define line still named the upstream bound branch.

### Upstream changes now included

- Review (1.7.1, #535):
  - reviews validate the agreed acceptance contract and block only on a
    named unmet requirement or missing required evidence;
  - `deep` review needs an explicit user request for adversarial review
    recorded in INTENT.md; risk alone no longer authorizes it;
  - re-reviews check repaired failures and affected passes, reusing settled
    evidence.
- Patch work: the patch re-entry build checkpoint is accepted over a
  ship/active HEAD (#526), also after a resumed patch planner (#531).
- Tasks: a withdrawn task keeps a tombstone with an owner citation (#483).
- Runtime:
  - `isolation.py runtime-hotfix`, an operator-only, digest-recorded
    recovery; the guard denies agent writes under `refs/gsd-path/` (#480);
  - a runtime can name successors in its hashed manifest, and a closed
    milestone accepts helpers only from named successors (#468);
  - `--runtime-upgrade` and `--runtime-migrate` print `preflight:` warnings
    when the incoming runtime's handoff checks fail on the open milestone, and
    build recovery accepts renumbered legacy INTENT Corrections (#551).
- Multi-repo members: `members.py remove` and `members.py set-integration`
  at a milestone boundary.
- Landing and Verify:
  - non-ASCII task paths land and recover without a `core.quotePath`
    workaround (#545);
  - a parallel Verify runs in a verify sidecar reproduced from the isolate,
    so index reads match a serial round (#547);
  - a success criterion quoting a Path marker comment as inline code passes
    completion and archive (#548).
- Guards:
  - deletes inside an authorized parallel task worktree are allowed when the
    hook runs from the primary (#546);
  - non-ASCII literal paths are accepted in guarded delete and move commands;
  - the pre-commit guard accepts commits from a linked worktree after a
    milestone ships and integrates (#555).
- Status reads every origin ref with one batched `ls-remote` (#558).
- Installed `WORKFLOW.md` links are absolute (#543).
- Daemon app: language setting with Simplified Chinese, multi-repo board,
  progress, add and remove member, app release 0.1.3.

### Fork rules kept over upstream

- Patch re-entry: the fork (`e3c09203`, 1.6.2.27) and upstream fixed the
  same refusal. Both checks now apply together: the subject must be
  `build: start milestone`, the working Log must keep the committed Log with
  `patch plan approved` then `build started` (fork), and the Log must end
  with that pair inside a plan stay opened by `patch plan reopened`
  (upstream). Upstream's tests now use the real subject so their Log checks
  run. The build skill names the subject.
- Fork branch names stay. Upstream code and tests that merged without a
  textual conflict assumed upstream names:
  - the #546 guard recognized only `gsd-path-task/<id>` worktrees, so it
    never applied to fork task worktrees. It now recognizes
    `chore/task-<slug>` at `task/<slug>` and requires exactly one
    authorization ref whose name has that slug (`T001`, or `<project>-T001`
    for a member task); two such refs refuse, as task retirement does. Tests
    cover a member task, an ambiguous slug and an upstream-named branch;
  - the successor-runtime guard tests (#468) failed with the upstream bound
    branch, because the fork guard did not see a closed milestone; they and
    the runtime-hotfix, batched ls-remote, corrections-migration,
    member-remove and parallel Verify tests now use fork names.
- The member remove help names the fork's member branch prefixes.
- Upstream lets the owner withdraw a task after it landed (#483). The fork's
  repair count, which asks the redesign question after two completed
  repairs of one criterion (1.6.2.28), counted only tasks with status
  `done`, so a withdrawal lowered it without the `reconsidered:` event that
  is the only allowed reset. A withdrawn repair now counts when its
  committed history recorded `done` at or before the snapshot the count
  reads, and a `reconsidered:` event restarts it like any other.
- Installed `WORKFLOW.md` links point to this fork, not upstream, because
  the fork's contracts differ (Azure, squash, branch names).
- Merged both sides: the coordinator-migration task repo with the withdrawn
  status exemption, the archive-context helper set with the runtime-hotfix
  denial, the member `inspection` subcommand with `remove` and
  `set-integration`, and the fork installer-commit rules with the upstream
  preflight text.

Validation:
- Two cross-model review panels reviewed the staged merge.
  - muse returned "commit as is" with two minor findings, both fixed: the
    guard accepted any of several authorization refs sharing a slug, and the
    define contract named `gsd-path/M001`.
  - gpt returned "commit after listed fixes" with three findings on withdrawn
    tasks. The repair-count finding is fork specific and is fixed in
    `276f3b69`. The other two are upstream behavior and are listed under
    Limits.
- Each adapted or new guard, patch re-entry and repair-count test was checked
  to fail without its change.
- The full Python suite passed in eight parallel shards (3,735 tests, 41
  skipped, 8 minutes 19 seconds), the daemon suite passed (487 tests, 13
  skipped), Node tests passed (118, one skipped), the lock usage check passed
  and resource synchronization checked 556 resources.

Limits:
- Two upstream gaps in the new withdrawn-task feature (#483) are not fixed,
  because the code is the same upstream and they need an upstream design
  decision:
  - a wave holding a withdrawn task stops review dispatch (`wave_tasks`
    requires a proven landing for every task in the wave), and build
    completion expects withdrawn tasks in the review inventory that the wave
    gate excludes;
  - an unfinished withdrawn repair still counts as carrying its findings in
    `fix-tasks`, so no replacement repair is created.
  Both only arise when the owner withdraws a task in a wave that still needs
  review.
- Consumer projects receive the new runtime and skills at a milestone
  boundary, with a commit holding only installation output before the first
  plan approval.
- No upstream submission has been made; none of the fork commits applies
  upstream.

## 1.6.2.36 — 2026-10-29

Upstream package base remains `1.6.2`, synchronized through upstream main
`f46c9b72`. The fork revision continues from 35 to 36.

Fix:
[`a3fa9a7d — keep a shipped milestone's closed build recovery as history`](https://github.com/drungrin/gsd-path/commit/a3fa9a7d4b5f958e88d7061831ff9a4a6f6a631c)
— applies upstream: it cherry-picks cleanly onto upstream main `a8fd65c3`,
which has the same check. Upstream reaches it through a rebase-merged pull
request; the fork also reaches it through its squash integration.

### Next-milestone handoff after a squash integration

- The STATE Log keeps every milestone's history. A closed build recovery
  record of the shipped milestone still matched while STATE was `shipped`
  on the old bound branch, and its base had to be an ancestor of HEAD.
- After a squash or rebase integration, `bind-next` starts the next
  milestone's branch from a default branch that does not contain that base,
  so every state transition failed with "build recovery base is not an
  ancestor of HEAD" and the shipped milestone could not hand off.
- A shipped milestone's closed recovery is now kept as history without the
  ancestry check. Active recoveries and recoveries before shipment are still
  checked.

Validation: the new test fails without the change. Read-only against the
blocked consumer, the fixed runtime returns the closed recovery and the
pinned runtime raises the error. The full Python suite passed in eight
parallel shards (3,628 tests, 7 minutes 48 seconds), the daemon suite
passed (462 tests, 13 skipped), Node tests passed (118, one skipped), the
lock usage check passed and resource synchronization checked 556 resources.

Limits: the consumer that hit this is in the middle of its handoff, where
the new branch must stay at the recorded base, so its pin cannot change
until the next milestone's inspect. No upstream submission has been made.

## 1.6.2.35 — 2026-10-29

Upstream package base remains `1.6.2`, synchronized through upstream main
`f46c9b72`. The fork revision continues from 34 to 35.

Removal:
[`fdfa5424 — remove token usage collection and PR publication`](https://github.com/drungrin/gsd-path/commit/fdfa5424130929476579bcb00f6c0cf4a5398834)
— fork only: upstream never had this feature.

### Token usage in pull requests removed

- The fork collected Claude Code token usage during each milestone and, at
  ship, published a usage and cost summary in the PR description plus a
  model table comment. The owner now gets milestone observability from a
  separate observer, and nothing else read the collection.
- Removed `usage_collect.py`, `usage_report.py`, `usage_publish.py`, the
  offline price snapshot `usage_prices.py` and its generator `gen_prices.py`,
  with their generated skill copies and the test module.
- Removed the hooks that collected usage after `land`, `land-member`,
  `stage-review` and `collect-artifact`, after each dispatch-driver child,
  and in `pr_editorial.py prepare`, and the usage section and comment
  published by `integration.py`.
- Removed the collection instructions from the operating rules and the ship
  skill, and the usage passages from the README and WORKFLOW.
- Editorial documents prepared earlier that still carry `usage` or
  `usage_thread` load and render without them.
- The daemon's usage view reads host transcripts directly and is unchanged.

Validation: the full Python suite passed in eight parallel shards (3,627
tests, 35 fewer than before with the usage tests removed), the daemon
suite passed (462 tests, 13 skipped), Node tests passed (118, one
skipped), the lock usage check passed and resource synchronization checked
556 resources.

Limits:
- Consumer projects on the maintenance line (1.6.2.32) keep the feature
  until they move to this line at a milestone boundary; their current
  milestones still publish usage at ship, by the owner's choice.
- Local ledgers under `.git/gsd-path/usage/` and
  `.git/gsd-path/usage-publication/` in consumer repositories are no longer
  read and can be deleted.
- No upstream submission applies.

## 1.6.2.34 — 2026-10-28

Upstream package base remains `1.6.2`, synchronized through upstream main
`f46c9b72`. The fork revision continues from 33 to 34. All three changes are
contract text, delivered to consumer projects with their skills at a
milestone boundary.

Changes:

- [`f8222903 — list pinned tests read-only and stop before breaking one`](https://github.com/drungrin/gsd-path/commit/f8222903082e21b1d115389d4ab2ee8b978cc979)
  — applies upstream: it cherry-picks cleanly onto upstream main `a8fd65c3`.
- [`9d73756c — account for every test change in a task patch`](https://github.com/drungrin/gsd-path/commit/9d73756cbc7adadfb555b7115fdcea2990ed7b4d)
  — applies upstream the same way.
- [`90032fb1 — start a fresh Claude child for each published review`](https://github.com/drungrin/gsd-path/commit/90032fb15d183fe42c17eed35360926495560a65)
  — fork only: it serves the fork's `stage-review` transport.

### Pinned tests

- In one consumer milestone, four of about eleven extra coder attempts came
  from an existing test outside the task's `files` that pinned a shape the
  task changed. The coder found it only when Verify failed, once after a
  complete implementation.
- The planner now searches existing tests for assertions, fixtures and
  setup that pin each changed shape. It lists them in Approach as
  `Pinned test (read-only)`, without adding them to `files`.
- Before writing product code, the coder stops with `NEEDS-ORCHESTRATOR`
  for a pinned test its contract will break. It edits that test only after
  the orchestrator adds it to `files` and names the assertions the contract
  forces.
- Two cross-model review panels rejected listing such tests in `files`
  up front: a coder allowed to edit them could loosen a test instead of
  fixing the product. One panel recommended this detection; the other
  recommended permission with a mandatory review of the test diff. The owner
  chose detection plus that review.

### Test-change accounting in wave review

- A wave reviewer only warned on disabled tests or Verify commands that
  cannot fail. A loosened assertion or narrowed setup could pass review
  whenever the task's criteria still held, including after the orchestrator
  added a test to `files` on a plan-defect repair.
- The reviewer now accounts for every changed or deleted test file,
  assertion, fixture and setup in each task patch. Each changed or removed
  assertion, and each setup change that narrows what a test exercises, needs
  the clause that forces it: an acceptance criterion, the Interface
  contract, Approach or a recorded `Orchestrator answer`. A change without
  one is a blocking contract violation. The template's warning line now
  names disabled tests instead of weakened ones.

### Fresh child per published review

- The Claude adapter told the orchestrator to resume a child for a
  post-patch review. `stage-review` binds a transcript to the assignment the
  child started with, so a resumed cycle 1 panel child could not publish its
  cycle 2 report, and the panel ran again.
- Each review assignment published through `stage-review` now gets a fresh
  child. A review child is resumed only for a correction of its own
  assignment.

Validation: the full Python suite passed in eight parallel shards (3,662
tests, 41 skipped, 7 minutes 40 seconds), the daemon suite passed (462
tests, 13 skipped), Node tests passed (118, one skipped), the lock usage
check passed and resource synchronization checked 616 resources.

Limits:
- These are model instructions; no helper enforces them. The pinned-test
  search can miss a test, which falls back to today's block-and-repair path.
- The test-change accounting may add review findings and cycles where a
  test change is legitimate but its clause is not written down.
- Consumers on the maintenance line keep their current skills until their
  next milestone boundary.
- No upstream submission has been made.

## 1.6.2.33 — 2026-10-27

Upstream package base remains `1.6.2`, synchronized through upstream main
`f46c9b72`. The fork revision continues from 32 to 33. It contains 1.6.2.31
plus the fix that 1.6.2.32 delivered on the maintenance branch.

Fix:
[`06034a54 — accept native hand-backs recorded before their stop reason`](https://github.com/drungrin/gsd-path/commit/06034a54db02f166068bc63afe4ce34641d3a331)
— fork only, the same change as 1.6.2.32's `9a1eaee0`. See 1.6.2.32 for the
behavior and limits. The maintenance branch is merged into main with the
`ours` strategy again.

Validation: on main, the full Python suite passed (3,662 tests, 41
skipped), the daemon suite passed (462 tests, 13 skipped), Node tests passed
(118, one skipped), the lock usage check passed and resource synchronization
checked 616 resources. The full suites ran after the release commit.

Limits: the same as 1.6.2.32. No upstream submission.

## 1.6.2.32 — 2026-10-27 (maintenance)

A maintenance release on the branch `chore/runtime-1-6-2-27-maintenance`:
1.6.2.30 plus one fix. It still excludes 1.6.2.28 and the upstream
synchronization of 1.6.2.29. Upstream package base remains `1.6.2`,
synchronized through tag `v1.6.2`. The fork revision continues from 31
to 32.

Release: [`3df1c6d6 — release 1.6.2.32`](https://github.com/drungrin/gsd-path/commit/3df1c6d6e22063a196c9c32cc91f716325c86c19)
on that branch.

Fix:
[`9a1eaee0 — accept native hand-backs recorded before their stop reason`](https://github.com/drungrin/gsd-path/commit/9a1eaee080b16734f5ce7f863feae58ab3fdd058)
— fork only, like the hand-back publication it corrects. The same change is
on main as `06034a54`.

### Native Claude hand-backs

- 1.6.2.30 required `stop_reason: tool_use` on the hand-back call. That
  held for the proxied reviewers it was validated against, not for native
  Claude. Claude Code writes each content block of a message as its own
  event, often before the stream's stop reason arrives. In one native wave
  reviewer, all 55 assistant events recorded `stop_reason: null`, the
  hand-back included, so `stage-review` refused a completed review and the
  milestone stopped again.
- The hand-back call may now record `tool_use` or no stop reason. Explicit
  other reasons, such as `max_tokens` or `refusal`, are still refused.
- A hand-back must also be the only call of its message: other events with
  the same message id may hold only thinking. A report delivered beside
  another tool call is refused even when the host recorded no result for
  that call.

Two cross-model review panels reviewed the change and agreed on it, on
refusing mixed calls for reviews, and on how the blocked consumer publishes
the affected review (see Limits).

Validation: on this branch, the publication tests passed (26; the native
case and the mixed-message case fail without the change), Node tests passed
(118, one skipped) and resource synchronization checked 616 resources.
The full Python suite passed (3,450 tests, 39 skipped) and the daemon
suite passed (389 tests, 12 skipped). Against the blocked consumer's eight child transcripts, the
parser recognizes all seven hand-backs, including the native reviewer's,
and still refuses one coder that called `Bash` and the hand-back in the same
message.

Limits:
- A review whose publication base moved, because the orchestrator
  committed a block checkpoint or a runtime pin after the review, still
  cannot be staged at its original base. For the blocked consumer, the
  panels recommended a one-time owner ruling: restage the unchanged report
  at the current HEAD after proving that the commits in between touch only
  `.project/STATE.md` and `.gsd-path/runtime.json`. The report keeps its
  original `Reviewed HEAD`. `stage-review` itself was not relaxed.
- The 1.6.2.30 fix was validated only against proxied transcripts.
- No upstream submission: upstream has no `stage-review`.

## 1.6.2.31 — 2026-10-26

Upstream package base remains `1.6.2`, synchronized through upstream main
`f46c9b72` as in 1.6.2.29. The fork revision continues from 30 to 31. It
contains 1.6.2.29 plus the hand-back fix that 1.6.2.30 delivered on its
maintenance branch.

Fix:
[`00da3c45 — publish native reviews delivered through the host hand-back tool`](https://github.com/drungrin/gsd-path/commit/00da3c45abb9e76e0277fbbf59ac7f2c58af5d6d)
— fork only, the same change as 1.6.2.30's `53efed8d`. See 1.6.2.30 for the
behavior.

The maintenance branch is merged into main with the `ours` strategy, which
records its history without changing main's files.

### Runtime upgrades in the middle of a milestone

- A runtime from 1.6.2.29 on applies upstream's newer wave gate: numbered
  INTENT Corrections (`f0fd14b9`) and accounting for every task claim,
  including interface claims (`629dccae`). Reviews written under earlier
  contracts fail that gate; a replay refused four already-passed reviews of
  one consumer.
- A consumer in the middle of a milestone whose installed skills predate
  1.6.2.29 should not take a runtime from 1.6.2.29 on. Upgrade at a
  milestone boundary, together with the skills, or use a maintenance
  release. No historical review is rewritten and the gate is not relaxed.
- Not done yet: a compatibility preflight in the runtime upgrade and
  regression fixtures with earlier review contracts. The gpt panel
  recommended both.

Validation: on main with the fix, the full Python suite passed (3,660
tests, 41 skipped), the daemon suite passed (462 tests, 13 skipped), Node
tests passed (118, one skipped), the lock usage check passed and resource
synchronization checked 616 resources. After 1.6.2.30 was
installed in the blocked consumer, its runtime staged both real plan-panel
reports from a disposable clone through the hand-back path, and both passed
the plan-panel format check.

Limits: the same as 1.6.2.30. No upstream submission.

## 1.6.2.30 — 2026-10-26 (maintenance)

A maintenance release built on the branch
`chore/runtime-1-6-2-27-maintenance` from the 1.6.2.27 release
(`69d84d31`). It does not contain 1.6.2.28 or the upstream synchronization of
1.6.2.29. Upstream package base remains `1.6.2`, synchronized through tag
`v1.6.2` as in 1.6.2.27. The fork revision continues from 29 to 30.

Release: [`3090ca35 — release 1.6.2.30`](https://github.com/drungrin/gsd-path/commit/3090ca350a818500eb984e8d0f36dffbebaf2167)
on that branch.

Fix:
[`53efed8d — publish native reviews delivered through the host hand-back tool`](https://github.com/drungrin/gsd-path/commit/53efed8d60317e32f72dcaee9c19f2599f0b6c9f)
— fork only. `stage-review` is the fork's native review transport (1.6.0.6);
upstream reviewers write their report files. The same change is on main as
`00da3c45`.

### Native review publication through the host hand-back tool

- Claude Code 2.1.310 can end a child's turn with a `SubagentHandback` call
  that carries the report, instead of a final `end_turn` text message. A
  consumer running in a sandboxed host configuration got this for all six
  children of one session. Another consumer on the same version, outside
  that sandbox, still got `end_turn` for 68 of 68 children.
- `stage-review` accepted only `end_turn`, so a completed plan-review panel
  could not be published, and the milestone stopped. Here the fork's
  transport made the outcome worse than upstream's file contract.
- `stage-review` now also accepts a hand-back when:
  - the assistant event holds only the hand-back call, whose input is only
    `message`;
  - the next conversational event is the host's delivery result for that
    call: chained to it by `parentUuid` and `sourceToolAssistantUUID`, with
    `toolEndsTurn` true, no error, and `success: true`;
  - no user or assistant event follows.
- Identity, model, report-text and publication checks are unchanged, and
  staging still does not validate the report. The receipt records
  `transport: handback` and the delivery event.
- The Claude dispatch contract, the reviewer brief and `AGENTS.md` name the
  hand-back message as the report.

Why a maintenance release: two cross-model review panels recommended
accepting the hand-back in `stage-review` and delivering it without the
1.6.2.29 synchronization. A replay on a disposable clone of the blocked
consumer showed that the 1.6.2.29 runtime's wave gate refuses its four
already-passed wave reviews tested: first for unnumbered INTENT Corrections
(upstream `f0fd14b9`), then for unaccounted interface claims (upstream
`629dccae`). The 1.6.2.27 runtime accepts them.

Validation: on this branch, the publication tests passed (24, including
four new hand-back cases; the two positive cases fail without the fix), the
isolation and install modules passed, Node tests passed (118, one skipped)
and resource synchronization checked 616 resources. The full Python suite passed (3,448 tests, 39 skipped), the daemon suite
passed (389 tests, 12 skipped) and the lock usage check passed. The parser
recognized both reports of the blocked consumer's real transcripts.

Limits: a hand-back delivered without its recorded result, or followed by
more conversation, is still refused. The checks bind the report to the
recorded transcript; they cannot detect a forged transcript. No upstream
submission: upstream has no `stage-review`.

## 1.6.2.29 — 2026-10-26

Upstream package base remains `1.6.2`: upstream has not released a later
version. The fork is now synchronized through upstream `main` commit
[`f46c9b72`](https://github.com/open-gsd/gsd-path/commit/f46c9b7274b9173aeeb2487e214c54668242a933)
(167 commits after tag `v1.6.2`, 119 of them without merges). The fork
revision continues from 28 to 29.

Implementation:
[`0899c772 — synchronize upstream main`](https://github.com/drungrin/gsd-path/commit/0899c77293af567bffcaf3643ad700bfe5a2976d)
— a merge commit. Its conflict resolutions and the fork adaptations listed
below are fork only.

### Upstream changes now included

- Multi-repo members:
  - a declared Prepare command provisions member isolates;
  - a member landing that reached the default branch outside Path can be
    adopted at close (`--adopt-landed-member`), on request;
  - a member task can be reauthorized after a failed finish caused by its
    environment;
  - native member activations record the agent, pin sibling task files and
    accept repository-qualified `reads:`;
  - final-review sidecars resolve members through the primary;
  - retirement handles bound checkouts with submodules.
- Integration:
  - `archive_milestone.py integrate --adopt-published-bound` adopts a
    published bound-branch ancestor, on request;
  - rebase-merged pull-request milestones validate and recover (#450).
- Review:
  - wave reviews account for every task claim, and a claim disposition must
    cite a numbered INTENT Correction;
  - pass lines may cite a criterion by id;
  - SC headings must be in ascending order;
  - the review set is diagnosed;
  - new `evidence-manifest` and `effective-contract` views.
- Verify:
  - project Verify re-runs at the same head after a host-caused failure;
  - receipts record the actual execution directory;
  - long Windows Verify scripts run from a temporary file.
- Guards:
  - shell deletes are scoped to the repository and state roots;
  - PowerShell assignments and static member calls are gated;
  - the read-only fetch family is allowed on a closed milestone;
  - disabled Git hooks stay disabled;
  - the ship guard accepts a reviewed head behind runtime-pin commits;
  - unsupported `.project` entries are detected early.
- Runtime and routing:
  - a publish-only runtime store CLI;
  - recovery reads are cached within one ready run;
  - brief-check lookups are batched;
  - helper errors name causes and recovery hints;
  - blocked plans no longer route back into planning;
  - the patch hand-off check accepts a reopened patch plan.
- Daemon and app: gsd-pi and gsd-core project cards, framework checks and
  updates, Atlas probe data, a venv rebuild when another Python made it, and
  table layout fixes.
- Upstream `d1ba1d0d` was already ported in 1.6.2.27; the fork's text of its
  cap paragraph is kept.

### Fork rules kept over upstream

- Repair waves keep the fork rule from 1.6.2.26 instead of upstream
  `1e7ca2aa`:
  - a repair wave needs a proven source cycle and a later review cycle of its
    source wave;
  - it counts 0 review cycles of its own;
  - upstream's unused `repair_waves` set was dropped.
- Superseded review cycles stay history (fork `c1b05c14`):
  - only the last cycle must pass;
  - upstream `d2884eb8` accepts a superseded pass cycle only when it could not
    close the wave, which would refuse the fork's pass, panel repair and
    re-review flow at completion and archive;
  - that check merged without a textual conflict and was removed.
- Fork branch names stay: `feature/milestone-NNN`,
  `feature/<project>-milestone-NNN`, `chore/task-…` and `chore/verify-…`.
  - Member task reauthorization, new upstream, built its branch without the
    fork's slug (`chore/task-acme-T001` against the activation's
    `chore/task-acme-t001`), so every reauthorization was refused. It now
    uses `member_task_branch_name`.
  - The `deactivate-task` help names `chore/task-<id>`.
- Integration keeps:
  - the fork's provider abstraction (Azure Repos, squash source retention,
    external landing), with upstream's #450 rebase handling: the original
    Ship finds the pull request and proves the landing;
  - the `Source-Tag` metadata parser;
  - the member close row's `usage_publication` and `work_items`, plus
    upstream's `adopted`.
- Contracts merge both sides:
  - `reviewer-wave.md` adds upstream's inspection modes, criterion ids and
    claim accounting to the fork's citation and class-wide repair rules;
  - `task.md`, the ship skill and `docs/multi-repo-work.md` keep the fork's
    branch names, Azure work items and no-attribution wording.
- Imported upstream tests were adapted to these rules:
  - fork branch names in 12 test modules (one rebind test only passed
    because its upstream name was absent and now asserts the fork name is
    present);
  - repair-wave and superseded-cycle expectations;
  - one CI shard balance slack for the 22 fork test modules without Windows
    timings.

Validation:
- Two cross-model review panels reviewed the staged conflict resolutions.
  - Both returned "commit after listed fixes".
  - Fixed: the superseded-cycle regression, the reauthorization branch, the
    stale help text and the imported fixtures with upstream branch names.
  - Not changed, because the merged code behaves as upstream does:
    - an id-only `❌` line passes the wave gate, but `review_findings`
      reports it as an invalid artifact, so collection blocks;
    - the read-only `effective-contract` view matches SC headings more
      loosely than the gate.
- The seven imported reauthorization tests fail without the branch fix and
  pass with it.
- After the fixes, the canonical Python suite passed (3,656 tests, 41
  skipped), Node tests passed (118, one skipped), the daemon suite passed
  (462 tests, 13 skipped), the lock usage check passed and resource
  synchronization checked 616 resources.

Limits:
- Upstream's package version did not change, so the base stays `1.6.2`, and
  CI timings for fork-only test modules are not measured on Windows.
- Consumer projects receive the merged runtime through a runtime upgrade and
  the merged skills only at their next milestone boundary.
- No upstream submission has been made; none of the adaptations applies
  upstream, because they serve fork naming and fork review rules.

## 1.6.2.28 — 2026-10-26

Upstream package base remains `1.6.2`. The fork revision continues from 27 to 28.

Feature:
[`49435fd7 — count repairs of one criterion toward the redesign question`](https://github.com/drungrin/gsd-path/commit/49435fd758660257c9e902275b2f6cd7837b631e)
— fork only. It extends the fork's redesign checkpoint (`22e6dde3`), which
upstream does not have.

### Repeated repairs of one criterion

- The redesign question came only from `review_findings.py collect`, when a
  criterion had blocked two earlier canonical cycles. When the canonical
  review passed and the advisory panel reported actionable findings, the
  panel question listed `Open fix tasks from panel findings` first, and
  those repairs never counted. One consumer milestone spent 11 review
  cycles and 10 repair tasks on one criterion, 4 of those cycles from such
  panel findings.
- Repairs are now counted per criterion: completed tasks whose
  `## Review findings` carry it. The count uses the tasks as the review or
  panel publication recorded them, and spans waves and build recoveries,
  like the blocked cycles in `history`.
- `collect` also sends a fix group to `redesign` at two repairs.
- The new `review_findings.py panel-repairs` command resolves each
  actionable panel finding's references (`T001 acceptance 2`, `t001_ac2`,
  `SC3`) to the criterion text, then reports the same counts. The panel
  question then recommends `Reconsider the component approach`. A reference
  that resolves to nothing is listed and counts as unknown, never zero.
- Both commands emit a `reconsidered` event. Recorded right after a
  `Reconsider` ruling, it restarts the count for the criteria it names.
- `dispatch_driver.py round` holds a repair whose criterion two completed
  repairs already carried. It is released only by a committed redesign or
  panel ruling that opens fix tasks, recorded after those repairs completed,
  or by an approved plan that added the current copy of the task after
  them. The later ruling kind decides. Other ready tasks keep dispatching,
  and an older pinned runtime adds a receipt warning. A repair without a
  wave, without a single source cycle, or with an unresolvable reference is
  held. `build-native.md` documents these rules.

Validation: the canonical Python suite passed (3,467 tests, 39 skipped),
Node tests passed (118, one skipped), the daemon suite passed (389 tests,
12 skipped), the lock usage check passed and resource synchronization checked
616 resources. Each new test fails without the change. A read-only replay on
the consumer milestone found that `panel-repairs` would have recommended
reconsidering at wave 1 cycle 3, after two repairs, where the owner had been
asked to open a third fix task. The gpt and muse review panels:
- reviewed the design before implementation;
- reviewed the code in three rounds, finding 18 issues in the first (some
  overlapping) and 8 in the second, all fixed.

The third round listed three last fixes, made afterwards with tests and not
reviewed again:
- completion read from the task frontmatter;
- a leading reference on a mixed `Criterion:` line;
- uppercase `T001_AC1`.

Limits:
- The criterion identity is its normalized text. A reworded criterion
  starts a new count.
- A count restarts only when the orchestrator records the `reconsidered`
  event the helpers emit; without it, the count keeps running.
- Refutations are not annotated on repair attempts. A refuted group never
  enters `redesign`.
- Dispatch outside `dispatch_driver.py` follows the rule only by contract.
- For a consumer project, the runtime upgrade carries the `collect` change,
  which can raise the redesign question earlier mid-milestone. The
  `panel-repairs` step, the dispatch hold and the contract text arrive with
  the skills at the next milestone boundary.
- `.project/next` tracks are not covered by tests.
- No upstream submission has been made.

## 1.6.2.27 — 2026-10-26

Upstream package base remains `1.6.2`. The fork revision continues from 26 to 27.

Fixes:

- [`8ee4fe7b — bound absence criteria at define`](https://github.com/drungrin/gsd-path/commit/8ee4fe7b3eb94d117ebf3ffe446563893df0abf2)
  — port of upstream `d1ba1d0d` (open-gsd/gsd-path#452), upstream author
  kept. The conflict in the cap paragraph was resolved by placing the define
  recommendation after the fork's cap-lens sentence.
- [`e3c09203 — accept the patch re-entry build checkpoint while HEAD is ship/active`](https://github.com/drungrin/gsd-path/commit/e3c0920349f1cf5c194d65dfe1cbf45e39a2b26e)
  — applies upstream. Upstream `main` (ea9bb02d) has the same guard
  (`1ee6170e`) and the same patch-mode contract. The patch applies there with
  a three-way merge, and its tests pass.

### Bounded absence criteria (upstream port)

- An absence criterion must state its search space, its check and the
  result that counts as absent. Define asks for that bounded form in the edge
  round, and reviewers judge the criterion over that space only.
- At a cap cycle later than 1, a blocking group whose criterion first blocked
  in cycle 1 makes "send to define" the recommended option.
- Why it is in the fork now: a consumer milestone spent 11 review cycles on
  one criterion with an open domain. Two cross-model review panels traced the
  loop to upstream review mechanics, and found that the fork's contribution
  was missing this upstream fix.

### Patch re-entry after final review

- A final review with a failing gap opens plan patch mode. That approval
  writes no checkpoint, because build's patch re-entry commits the patch
  artifacts with its `build/active` transition (`build: start milestone`).
  Since upstream `1ee6170e`, `isolation.py checkpoint` refuses every `build:`
  subject while the STATE committed at HEAD is `ship/active`. The last commit
  before final review is `build: complete milestone` with that STATE, so the
  refusal also covered the patch re-entry, and a patch build could never
  start.
- `checkpoint` now accepts `build: start milestone` in that position, but
  only when the working STATE is `build/active` and its Log extends the
  committed Log with `patch plan approved` followed by `build started`. Every
  other `build:` subject is still refused, and so is a working STATE that
  rewrote the committed Log. The plan skill's patch-mode text names the
  exception.

Validation: the canonical Python suite passed (3,444 tests, 39 skipped),
Node tests passed (118, one skipped), the daemon suite passed (389 tests,
12 skipped), the lock usage check passed and resource synchronization checked
616 resources. The new patch re-entry acceptance test fails without the
change. Its narrowness tests (another `build:` subject, no patch approval,
`build started` before the approval, plan still open, a rewritten committed
Log) pass both before and after. A read-only replay on a consumer project
stopped at patch entry: its committed STATE is `ship/active`, and the new
check recognizes its patch re-entry. The ported cap test pins
`first_seen_cycle` and `repeat`.

Limits: the port adds contract text plus a test that pins fields `collect`
already reported, and its define recommendation stays advisory. Consumer
projects that track installed skills receive the port's define, cap and
spec-probe text only when they reinstall skills at the next milestone
boundary. A runtime upgrade carries the checkpoint fix. No upstream
submission has been made.

## 1.6.2.26 — 2026-10-26

Upstream package base remains `1.6.2`. The fork revision continues from 25 to 26.

Fix:

- [`8c97aa42 — accept repair wave headings that name one source cycle`](https://github.com/drungrin/gsd-path/commit/8c97aa42f7a185c1ef13381eb55e8fce4ca60447)
  — fork only. Upstream `1e7ca2aa`, not synchronized, accepts any wave whose
  tasks all carry `## Review findings` and checks neither a source nor a
  later review. This fork keeps both checks.

### Repair waves from earlier contracts and plan repairs

- Since 1.6.2.21, build completion and archive accept a repair wave without a
  review of its own only through the driver's exact heading
  `## Wave M — fix wave N cycle C review findings` or repair receipts that
  name its source, and only when a later review cycle of wave N exists.
  Plans written under earlier contracts named repair waves differently, for
  example `fix wave 1 cycle 3 panel finding` or `review finding`. A plan
  repair after a cycle-cap ruling wrote `(wave 1 cycle 8 cap ruling)`.
  Completion refused those waves with "review cycle waves do not match
  PLAN.md", and only a build recovery that renamed the headings could clear
  it.
- When no task of a repair wave has a receipt, the validator now also takes
  the source from the single `wave N cycle C` pair the heading names. It
  still refuses a heading with no pair, with two distinct pairs, or with a
  pair that does not name an earlier wave. Receipts keep precedence, and the
  later-review check is unchanged. `build-native.md` documents the rule.
  `build-recovery.md` gives a repair wave appended by a plan repair the
  driver's heading.

Validation: the canonical Python suite passed (3,440 tests, 39 skipped),
Node tests passed (118, one skipped), the daemon suite passed (389 tests,
12 skipped), the lock usage check passed and resource synchronization checked
616 resources. The new heading cases fail without the change. A read-only
replay used a consumer project's PLAN.md, tasks and reviews: the project was
blocked at build completion with 13 repair waves, 10 of them under older
headings. The 1.6.2.25 validator refused. The new one recognizes all 13 and
reports review cycles 11, 2 and 3 for the reviewed waves and 0 for each
repair wave. Before implementation, two cross-model review panels compared
this option with keeping the rule, adopting the upstream rule, and falling
back to it. Both chose this option.

Limits: a heading whose only pair is incidental or mistyped still binds that
source. The later-review check then proves that some later review cycle of
that wave exists, not that the review inspected the repair commit. Consumer
projects that track installed skills keep their previous `build-native.md`
and `build-recovery.md` until the next milestone boundary. The runtime
upgrade carries the validator. The `pipeline_diagnose` reporting from
upstream `1e7ca2aa` was not imported. No upstream submission has been made.

## 1.6.2.25 — 2026-10-24

Upstream package base remains `1.6.2`. The fork revision continues from 24 to 25.

Fixes:

- [`237a7f4b — split CLI JSONL records on LF only`](https://github.com/drungrin/gsd-path/commit/237a7f4b18a21502c7634f7c37f5b9434daef9e2)
  — applies upstream: the affected code is identical upstream, and the
  patch applies to upstream `main` (64ced98d) as is.
- [`9d28f7e0 — split Claude transcripts on LF only`](https://github.com/drungrin/gsd-path/commit/9d28f7e0d27409a34c6bf727404c21e6937b6214)
  — fork only.
- [`649cb4e3 — scope blocker events and refuse malformed ones on write`](https://github.com/drungrin/gsd-path/commit/649cb4e3108a500bcf77914fd5bcc82408647ffa)
  — fork only.

### Raw Unicode line separators in host JSONL

- Claude Code and Codex write U+2028, U+2029 and U+0085 unescaped inside
  JSON strings. `str.splitlines()` also breaks on them, so one event was cut
  in two. `isolation.py stage-review` then refused a review transcript as
  incomplete when its child had read a file containing one, and the report
  could not be published. The usage collector marked that usage incomplete,
  the token budget reader reported an unproven budget, and the Codex
  final-message reader could return the raw JSONL instead of the child's last
  message.
- These four readers now end a record only at LF. JSONL that the runtime
  writes itself was not affected, because `json.dumps` escapes these
  characters.

### Task-scoped `blocker` lens events

- `decision-lenses.md` gives the `blocker` gate a task or artifact scope, but
  the recording grammar accepted only the `wave N cycle C` and `member … base
  …` scopes. `pipeline_state.py transition` still wrote an event such as
  `lenses blocker T001: …`, and every later helper-enforced lens check
  refused on it. Because helpers own the append-only Log, the event could not
  be removed, so the redesign-ruling checkpoint stayed blocked.
- The grammar now accepts one token of letters, digits, `.`, `_` or `-` as
  the scope of a `blocker` event and rejects that form for every other gate.
  `transition` refuses a malformed lens event before writing it, so a lens
  event in the Log always parses. The reference documents both rules.

Validation: the canonical Python suite passed (3,435 tests, 39 skipped),
Node tests passed (118, one skipped), the daemon suite passed (389 tests,
12 skipped), the lock usage check passed and resource synchronization checked
616 resources. Each new test fails without its change. With the
upstream-applicable commit applied to upstream `main` (64ced98d), its two
tests pass. A read-only replay on a consumer project's data showed that the
review transcript the previous runtime refused now parses into 145 events
from one child that ended with a completed final response. The redesign lens
check that refused on five task-scoped `blocker` events now passes. Under the
new grammar, a scan of three consumer project logs found no lens event that
would be refused.

Limits: a lens check still refuses on any malformed lens event in the
current milestone, whatever its gate. Write-time refusal stops new ones.
Consumer projects that track installed skills keep the previous skill
copies of `dispatch_driver.py`, `token_budget.py` and `decision-lenses.md`
until their next milestone boundary. The runtime upgrade alone carries
`stage-review`, the usage collector and the lens checks. No upstream
submission has been made.

## 1.6.2.24 — 2026-10-24

Upstream package base remains `1.6.2`. The fork revision continues from 23 to 24.

Fix:
[`0dab5ee0 — let the next milestone's binding govern after bind-next`](https://github.com/drungrin/gsd-path/commit/0dab5ee019516d2cab1a1e5d08e43ada767331b7).

### Installation commits in the next milestone's inspect

- After `bind-next`, the router writes the next milestone's STATE without a
  commit. With `STATE.md` unstaged, the guard took the committed
  `shipped/done` STATE and ran the previous milestone's integration
  validator. That validator reads the working STATE, so the slugs differed.
  On a multi-repo project the member task landing proof also cannot run once
  `bind-next` retires the member branch, as the router documents. Every
  commit was refused as unverified integration, including the installation
  upgrade that 1.6.2.19 accepts before the first plan approval.
- When the committed STATE is shipped and the working STATE binds an
  unshipped bound branch that is the current branch and differs from the
  shipped one, that binding now governs the commit. Installation output passes
  before the first plan approval, and product files are still refused while
  STATE is inspect. A binding for any other branch leaves the shipped STATE
  and its integration check in place. HOOKS.md and DOCS.md describe the rule.

Validation: the canonical Python suite passed (3,428 tests, 39 skipped), Node
tests passed (118, one skipped) and resource synchronization checked 616
resources. The new guard test fails without the change. A replay on a copy
of the multi-repo coordinator that met the gap, with the shipped HEAD, the
uncommitted next-milestone binding and the staged installation, was refused by
the 1.6.2.23 guard with the reported error and accepted by this one. The same
replay with a staged product file is still refused.

Limits: the historical integration validator still cannot prove a shipped
multi-repo milestone after `bind-next` retires its member branches. The router
already treats that as expected, and the guard no longer depends on it in this
window. A project that met the gap under 1.6.2.23 can commit the pending binding
on its own first; the installation commit then passes. No upstream submission
has been made.

## 1.6.2.23 — 2026-10-24

Upstream package base remains `1.6.2`. The fork revision continues from 22 to 23.

Fixes:
[`0b9e0236 — price Claude Haiku 5.5 and name unpriced models at prepare`](https://github.com/drungrin/gsd-path/commit/0b9e0236ba9f6e97d5a4dc341c759c25d0bcdadf),
[`fba8a66c — keep PR copy free of pipeline identifiers`](https://github.com/drungrin/gsd-path/commit/fba8a66c0faed2a279f41e4570647df29870d959).

### Unpriced models in the usage report

- A multi-repo pull-request ship published two model rows as
  `Sem preço / Unpriced (<hash>)`. The offline price snapshot held five
  models and lacked `claude-haiku-5-5`, and a personal routing alias had no
  mapping. The hashed identity also hid the raw id from the ship owner, so
  nothing named the gap before publication.
- The snapshot is refreshed from models.dev as of 2026-10-24 and adds Claude
  Haiku 5.5 (with its context tier), Claude Fable 5.1 and GPT-6 Sol. Existing
  prices did not change.
- `pr_editorial.py prepare` returns `usage_unpriced_models`, the raw ids left
  without a price after alias mapping. Ship names them to the user in the
  handoff, never in published copy, so an alias or price refresh can precede
  publication. Unknown costs remain explicit.

### Self-contained PR copy

- The same ship titled the member PR `feat(m001): ...` and cited requirement,
  milestone, criterion, edge-case, pitfall and decision identifiers that only
  the coordinator's pipeline record defines. Product readers could not
  resolve them, although ship already asked for copy that works without
  coordinator access.
- `prepare` refuses a title scope that names the milestone (`m001`,
  `milestone-1`, `001`). It also refuses any cited identifier of a pipeline
  shape (`M###`, `T###`, `SC#`, `E#`, `N#`, or a two-digit or zero-padded
  catalog id such as `REQ-07`) that the `.project/` Markdown record defines.
  Milestone ids are refused even when the record lacks them. Technical terms
  such as S256, BM25, UTF-8 and SHA-256 and product paths such as
  `docs/evidence/m001` still pass. Committed publications keep loading as
  recorded, so in-flight ships are unaffected.
- Ship, operating rules, workflow, README and the editorial template state
  the rule.

Validation: on the unsplit change, the canonical Python suite passed (3,427
tests, 39 skipped), Node tests passed (118, one skipped) and resource
synchronization checked 616 resources. After the split, the first commit
passed `test_pr_editorial`, `test_usage_summary`, `test_editorial_delivery`
and `test_git_metadata_policy` (61 tests) with a clean synchronization
check. Synthetic examples then replaced the documentation and test
identifiers, and `test_pr_editorial` passed again. Replaying a real
milestone ledger with the new snapshot and alias priced every model row. The
new check, run against that milestone's two recorded publications, refused
both titles and every cited pipeline identifier.

Limits: the identifier shapes are heuristic. A three-digit catalog id that is
not zero-padded (`REQ-123`) is not detected, and a technical term with a
pipeline shape that the record also mentions (`UTF-16`) is refused and must
be reworded. Publications that are already committed or published are not
rewritten. Product code that cites pipeline identifiers in comments or test
names is out of scope. No upstream submission has been made.

## 1.6.2.22 — 2026-10-24

Upstream package base remains `1.6.2`. The fork revision continues from 21 to 22.

Fix:
[`ddcae396 — let the ship editorial helper name the archive`](https://github.com/drungrin/gsd-path/commit/ddcae39635f4c65f97dc776bc0a12af142008b19).

### Ship editorial step in archive context

- Ship step 4 runs `pr_editorial.py context` and `prepare` with
  `--archive .project/archive/<NNN>-<slug>`, the only archive form the helper
  accepts. The guard admitted archive operands only for `pipeline_state.py`
  and `archive_milestone.py`, so Claude Code refused the documented
  editorial step ("commands run in archive context must be provably
  read-only") and every pull-request ship stopped before preflight. Upstream
  main has the same gap.
- `pr_editorial.py` reads the archived evidence and writes only
  `.project/publications/`, outside the archive. A new
  `ARCHIVE_CONTEXT_HELPERS` set adds it to the pipeline helpers for the
  archive-context check alone. The closed-milestone helper set is unchanged,
  and the runtime-directory, interpreter and shell-composition rules still
  apply to it.

Validation: `tests.test_guard_hook` passed (165 tests); the new test fails
without the change. The guard-related modules `test_guard_hook_windows`,
`test_git_guard`, `test_member_sidecar_hooks`, `test_core_hook_settings`,
`test_member_writes`, `test_review_output` and `test_runtime_lifecycle`
passed (139 tests, 7 skipped), and `test_install` passed (159 tests). The
canonical full suite was not run for this revision.

Limits: found and exercised on one Claude Code project mid-ship; other hosts'
hook adapters share the same `command_denial` path but were not run live. No
upstream submission has been made.

## 1.6.2.21 — 2026-10-24

Upstream package base remains `1.6.2`. The fork revision continues from 20 to 21.

Implementation:
[`db58f1c1 — add the decision lens event grammar and freshness check`](https://github.com/drungrin/gsd-path/commit/db58f1c1f7f08878770e7afa4bb84a297452f12f),
[`2dd4e698 — add the decision lenses reference and wire it into every owner decision`](https://github.com/drungrin/gsd-path/commit/2dd4e6984a488f77640f5ee83cb2027a9ffa6296),
[`30efed29 — refuse approvals without fresh decision lenses`](https://github.com/drungrin/gsd-path/commit/30efed29de26c294a0083aaf5b553fac2044a452),
[`c7ecff76 — let approval undo accept the checkpoint's lens event`](https://github.com/drungrin/gsd-path/commit/c7ecff76e3ac1aa887715eb8013befafa1d00679),
[`2eb23140 — require lens events at build ruling and rebase admission`](https://github.com/drungrin/gsd-path/commit/2eb23140d33c42f78cbf44e185a1d8156aa9890b),
[`59000752 — route a fix-routing redesign fire to the redesign ruling`](https://github.com/drungrin/gsd-path/commit/59000752ba3ac0d6f4d37f7cfec53594a6eaa7ba),
[`1ea442c5 — name the fix-routing escalation key in the build contract`](https://github.com/drungrin/gsd-path/commit/1ea442c57e4250e10b9f5c686bbc1b01e96fe997).

Fix:
[`e3d3a796 — let completion and archive accept repair waves judged by their source wave`](https://github.com/drungrin/gsd-path/commit/e3d3a7966498575cbabe130b5f609d8d12c5948c).

### Decision lenses at owner decisions

- Owner questions named a recommended option from habit or from mechanical
  defaults: the ship question was grounded only in passing gates, plan and
  panel questions recommended from an actionable count, and fix tasks were
  routed silently until a criterion had blocked twice or the cycle cap was
  reached. Nothing asked whether a decision was about to repair a proxy,
  absorb unrelated work, or keep changing the same design assumption.
- `references/decision-lenses.md` is a self-contained reference: sixteen
  one-line questions named after laws of software, a security exception, a
  precedence order, a gate table, and a closed Log event grammar
  (`lenses <gate>[ <scope>]: fired …; blocked …; no-signal …`). Every gate
  must answer exactly its lenses; the event carries no free text. It is
  bundled with every skill that bundles the operating rules, and AGENTS.md,
  the operating rules, define, decide, roadmap, plan, build, build recovery
  and ship point to it.
- Helpers refuse a decision without a fresh lens event when the milestone
  INTENT.md (program gates: CHARTER.md) contains `Decision lenses: enforced`,
  which new INTENT and CHARTER templates carry. Milestones without the line are
  never refused. Enforced points: the INTENT, Corrections, CHARTER and
  ship-pending transitions; plan, patch, roadmap and re-slice approvals; the
  all-refuted, redesign, panel and cap ruling checkpoints; member rebase
  adoption; and `fix-tasks`. A retry or resume reuses the recorded event.
- Approval undo accepts exactly one valid lens event of the approval's own
  gate immediately before the approval event; every other STATE.md
  difference is still rejected.
- A `fix-routing` lens with a `redesign` or `fail-closed` verdict makes
  `collect` report `lens_redesign_pending`, and `fix-tasks` escalates to the
  existing redesign question even when no criterion blocked twice. Only an
  `Open fix tasks anyway` ruling recorded after the latest such event,
  committed and unchanged, releases it. Existing escalation keys keep
  precedence.
- Panel-on-pass and cycle-cap rulings now have Log events
  (`wave N cycle C panel ruling:` / `cap ruling:`) and checkpoint subjects.

### Repair waves at build completion and archive

- Upstream `ddc998bd` made a repair wave need no review of its own, because
  the next review cycle of its source wave judges it, in `build_state.py`
  and build-native.md. `review_cycle_counts`, which build completion and
  archive use, still required a review file for every PLAN wave, so
  completion stopped with "review cycle waves do not match PLAN.md" once
  every task had landed. Upstream main has the same gap.
- A wave whose tasks all carry `## Review findings` is now accepted without
  its own review only when its fix-wave heading (`## Wave M — fix wave N
  cycle C review findings`) or the repair receipts of all its tasks name one
  earlier source cycle, and that source wave was reviewed again after it.
  The source wave's last cycle must still pass. Such a wave reports 0 review
  cycles in the completion receipt and the archive manifest. Any other
  unreviewed wave fails as before. Native appended fix waves must use the
  same heading.

Validation: the canonical full Python suite passed (3,422 tests, 39 skipped)
and Node passed 118 of 119 tests with one skipped; all 616 skill resources are
synchronized and `git diff --check` passes. New tests cover the lens grammar,
every helper-enforced gate (refusal, acceptance, stale events, retries and
resumes, projects without the switch), the approval-undo proof, the
fix-routing escalation and its release ruling, and the repair-wave rule; each
behavior test fails without its change. On a project blocked at completion by
two appended fix waves, the previous validator raised "review cycle waves do
not match PLAN.md" and the new one accepted the waves as 3/2/1/0/0. Two
cross-model review panels reviewed the design twice before implementation; no
panel reviewed the code.

Limits: the lens questions are advisory judgment; the helpers prove that a
complete, fresh event was recorded, not that its answers are right. The
`decide`, `recovery` and `blocker` gates are contract-only. Owner override
records, the ship non-pass inventory, per-milestone file publication for
review families without `end_turn`, and the alignment-queue decline record
are planned for later releases. Live host scenarios were not run. No
upstream submission has been made.

## 1.6.2.20 — 2026-10-22

Upstream package base remains `1.6.2`. The fork revision continues from 19 to 20.

Implementation:
[`5f065f4a — time Claude responses and count each one once`](https://github.com/drungrin/gsd-path/commit/5f065f4a2c507a168702eb9ae844badd95e4bc8b).

### Daemon usage from Claude Code transcripts

- The dashboard showed no agent time for projects run with Claude Code. The
  session parser timed only Codex turns and left every Claude turn untimed,
  although Claude Code transcripts record timing: each response's
  `requestRef` names an `api-request` record stamped when the request was
  sent.
- Usage was overstated. Claude Code writes one record per content block of a
  response under the same `message.id`, each repeating the usage, and the
  parser counted every block as a turn. Earlier blocks can carry provisional
  usage; the last carries the final count. Subagent transcripts forked from
  one context also repeat the same responses. Upstream `1.6.2` behaves the
  same.
- A Claude response now counts once per message id, with the usage and end
  time of its last block, and once per project across transcript files. Its
  duration runs from its API request to its last block, so tool time is
  excluded; Codex durations still include it, and `daemon/README.md` states
  the difference.

Validation: the canonical full Python suite passed (3,360 tests, 39 skipped),
including two new session tests that fail without the change; the daemon
subset passed 389 tests with 12 skipped. Node passed 118 of 119 tests, with
one skipped; `git diff --check` passes and all 601 skill resources are
synchronized. On the maintainer's local session logs, one project's counted
turns fell from 21,998 to 9,959 and its priced total to about 27% of the old
figure, both matching an independent recount by message id; 99% of responses
matched an `api-request` record. No independent review panel was run.

Limits: responses without a matching `api-request` record (about 1% of the
local sample) and transcripts written before Claude Code recorded those
requests stay untimed. Claude and Codex agent time measure different spans.
Parallel subagents add their times, so agent time can exceed wall-clock time.
A response repeated across transcripts is attributed to whichever file the
daemon reads first. Cache writes are still priced at the input rate. No
upstream submission has been made.

## 1.6.2.19 — 2026-10-22

Upstream package base remains `1.6.2`. The fork revision continues from 18 to 19.

Implementation:
[`26e965c1 — accept installer commits before the first plan approval`](https://github.com/drungrin/gsd-path/commit/26e965c1218da02a65bc0e46384498b833e3f318).

### Installer commits during an unfinished milestone

- A consumer that tracks its installed skills and contracts could not land a
  runtime or skill upgrade while a milestone was unfinished. The Git guard
  refused every staged path outside `.project/`, `.gsd-path/` and host hook
  settings unless build was landing a task, while plan and roadmap approval
  refuse any worktree change outside `.project/`. The upgrade could neither
  be committed nor left uncommitted. Upstream `1.6.2` behaves the same.
- The guard now accepts a commit whose every staged path is installation
  output: GSD Path skill directories under each host's project skill root,
  `AGENTS.md`, `WORKFLOW.md`, `.claude/CLAUDE.md`, `.cursor/agents/gsd-path.md`,
  `.gsd-path/` and host hook settings. It applies only while STATE is inspect
  through plan and the milestone has no plan approval checkpoint in HEAD's
  history, so build, ship, and a plan reopened by a ship patch or build
  recovery keep their protection. Mixed commits, other skills and the
  installer's `disabled-gsd-skills` backup stay refused. A commit of only
  `.gsd-path/` and hook settings remains bookkeeping in every phase.
- A test keeps the skill roots and names in step with
  `scripts/skill-resources.json`. HOOKS.md and DOCS.md describe the rule and
  the step of moving the `disabled-gsd-skills` backup out of the worktree
  before the next approval.

Validation: the canonical full Python suite passed (3,358 tests, 39 skipped),
including four new guard tests. Node passed 118 of 119 tests, with one
skipped; lock-usage checks and `git diff --check` pass. All 601 skill
resources are synchronized. An independent GPT panel review reported four
issues: plans reopened after build would regain the exception, the Cursor
companion agent was missing, the update backup still blocked approval, and
the docs overstated the phase limit on runtime-only commits. The first two
were fixed with regression tests and the last two in the docs. All fixtures
use synthetic repositories; no consumer repository or remote was used.

Limits: a project whose Git hooks live in a tracked in-repository
`core.hooksPath` cannot commit refreshed hook files this way. The guard does
not check that staged skill files match a released bundle; it checks only
their paths. After a milestone's first plan approval, a project that tracks
skills upgrades at the next milestone boundary. A project gets this behavior
only after an explicit runtime and skill upgrade. No upstream submission has
been made.

## 1.6.2.18 — 2026-10-22

Upstream package base remains `1.6.2`. The fork revision continues from 17 to 18.

Implementation:
[`0bd37908 — keep program research durable in .project/program`](https://github.com/drungrin/gsd-path/commit/0bd37908e6f4cc790df4251aa2bc712d79ffda55).

### Durable program research

- In program flow, program-scope research wrote its manifest and evidence to
  `.project/research/`. When the first roadmap milestone had open questions,
  its own research wrote the same `RESEARCH.md` and `evidence-<dimension>.md`
  paths, overwriting the evidence the never-archived program `SYNTHESIS.md`
  cites; that milestone's ship then archived whatever remained, and later
  re-slices received the milestone manifest. Upstream `1.6.2` behaves the same.
- Program-scope research now writes `.project/program/RESEARCH.md` and
  `.project/program/evidence-<dimension>.md`, which persist beside CHARTER.md,
  ROADMAP.md and the program SYNTHESIS.md and never archive. Milestone research
  keeps `.project/research/`, where codebase maps and docs audits also stay.
  A bare `evidence-<dimension>.md` citation resolves beside its manifest.
  `check_handoffs.research_scope` selects the intent and research directory,
  and lookahead research now requires its own INTENT.md. The roadmapper reads
  the program manifest; when an earlier runtime archived program research, it
  uses the earliest archived manifest that names CHARTER.md.
- Upgraded projects: while `.project/research/RESEARCH.md` names
  `.project/CHARTER.md` and the milestone has no plan approval checkpoint yet,
  the router returns `block` naming `pipeline_state.py
  migrate-program-research --repo <root> --dry-run`. Phase or status
  transitions, roadmap and plan approvals (including deferred and patch
  approvals) and the program research gate refuse that layout; branch binding,
  Log-only transitions and moves to `blocked` stay legal. The migration
  requires the bound branch, no helper journal and real directories. It moves
  the manifest and dispatched evidence, rewrites explicit `research/`,
  `./research/` and `.project/research/` evidence paths in the manifest and
  program SYNTHESIS.md, lists other active files that still name an old path,
  appends one STATE event and removes the legacy manifest last, so a rerun
  completes an interrupted move. It refuses divergent or foreign destination
  files, and missing evidence outside running research. The next approval
  checkpoint commits the move.
- `program` joins the `.project` entry allowlist, the program-flow active-root
  allowlist for ship and abandon, and the `.gitignore` probe paths. The
  research, decide, roadmap, ship, discuss and router skills, the
  research-handoff template, WORKFLOW, README, FULL and DOCS describe the
  layout and the migration.

Validation: the canonical full Python suite passed (3,354 tests, 39 skipped),
including 22 new migration tests and new research-gate, ship and abandon
cases. Node passed 118 of 119 tests, with one skipped; lock-usage checks and
`git diff --check` pass. All 601 skill resources are synchronized. Two
independent reviews (a GPT panel reviewer and a Claude reviewer, the latter
reproducing each of its findings) reported 11 issues. Ten were fixed with
regression tests: temporaries an interrupted migration write left behind; a
symlinked research directory; migration off the bound branch, with the route
hiding the branch mismatch; dot-relative citations; the initial-binding edge
being refused; deferred and patch approvals bypassing the block, and the
window reopening on patch or build recovery; a stale legacy manifest beside a
new one (now refused by the research gate) and OS junk blocking a rerun;
missing evidence accepted after research; route and status raising on a
non-file manifest; and stale references in other files going unreported. The
undo-proof issue, and the STATE temporary part of the first, are listed under
limits. All fixtures use synthetic repositories; no consumer repository
or remote was used.

Limits: a milestone that already passed its first plan approval keeps the
legacy layout, and its ship archives program research as before. Where a
first milestone's research already overwrote program research, the runtime
cannot restore it; the originals survive only in Git history. Other files
naming an old evidence path (ROADMAP.md, INTENT.md, evidence cross-references,
discussion records) are reported, not rewritten. A researcher dispatched
before the migration writes the old path, and the research gate then
redispatches it. Like any uncommitted Log event, the migration's STATE event
keeps `pipeline_undo` from proving the next approval checkpoint. A
`.STATE.md.gsd-path-tmp` left by a killed write blocks the migration as it
blocks every transition. A project gets this behavior only after an explicit
runtime and skill upgrade. No upstream submission has been made.

## 1.6.2.17 — 2026-10-21

Upstream package base remains `1.6.2`. The fork revision continues from 16 to 17.

Implementation:
[`7771d75d — map and audit member repositories`](https://github.com/drungrin/gsd-path/commit/7771d75d4fa5f0e684191e27d72ef79b14139f09).

### Member inspection for multi-repo projects

- A coordinator that is a dedicated program repository (supported by the
  multi-repo plan) never mapped its members: `detect_project.initialize`
  runs before `MEMBERS.md` can exist, and inspect, its gates and the docs
  queue knew one repository. Inspect now maps and audits each brownfield
  member at a pinned commit, never the team's working checkout, into
  `research/evidence-codebase-<member>.md` and `research/DOCS-AUDIT-<member>.md`
  headed `Repo root`, `Member`, `Default branch` and `Member HEAD`.
  `detect_project.classify_revision` applies the brownfield rules to the
  pinned Git tree; `members.py inspection` reports each member's pin, verdict
  and evidence state read-only, without fetching.
- Pins: the active track uses the member's local `origin/<recorded default>`
  (the inspect skill fetches first); a lookahead track uses a member's bound
  branch tip when the active build locks it, else origin. A missing checkout,
  marker, origin identity or ref, or a malformed lock blocks. Evidence off the
  pin's history counts as missing; evidence behind a moved pin is stale and
  advisory at define, plan and build start.
- At `define/active` with no INTENT.md and either no CHARTER.md or a
  ROADMAP.md, the router routes brownfield members lacking evidence to
  inspect (`member inspection started`); the transition re-checks the same
  conditions, and the guard and installer status tables accept it.
  Completing inspect requires a valid pair for every brownfield member.
  `bind-initial` accepts an untracked `MEMBERS.md`, which blocked
  `init → members add → bind`.
- `workflow_run.py` runs member inspection in stages, because a member's
  mapper and auditor share one isolated checkout: `prepare-inspect` freezes
  pins and pinned docs inventories before creating sidecars, `advance-inspect`
  gates each map and starts that member's auditor at the same pin, and
  `finish-inspect` gates everything before collecting, retires the sidecars
  and transitions. Lookahead member inspection writes only `.project/next`
  and copies pending audits that receive no fresh audit. New
  `isolation.py` member inspect sidecars use `chore/verify-<coord>-inspect-<member>`
  and fail closed; project Verify names a leftover inspection and its exact
  retirement command. An in-tree Markdown alias symlink is audited through
  its target; other Markdown symlinks block.
- Each `DOCS-AUDIT*.md` is its own ruling queue keyed by (audit, Queue #):
  quick pre-approval, the router alignment offer, plan selections
  (`repo: <member>` tasks), ship and abandon carry-forward (whole files,
  manifest rows summed) and promotion (each audit's append-only history)
  cover every audit, including a removed member's queue, which is kept and
  never retargeted. The ship count and the shared ruling parser accept the
  same rulings heading. Standalone docs audit stays coordinator-only.
- Define, research and the planner receive every codebase map (the planner
  previously received none). Dispatch contracts name
  `inspect_codebase_<member>` and `inspect_docs_<member>` under the unchanged
  model-policy roles. Skills, roles, templates, WORKFLOW, README, CONTEXT,
  ADR 0002 and the multi-repo plan (slice S6) document the behavior.
  Without `MEMBERS.md`, every path is unchanged.

Validation: the canonical full Python suite passed (3,328 tests, 39 skipped).
Node passed 118 of 119 tests, with one skipped; lock-usage checks and
`git diff --check` pass. All 601 skill resources are synchronized. Two
independent reviews found six runtime defects (coverage re-run on leaving
inspect creating dead ends, sidecars leaked by a failed advance, non-ancestor
evidence labelled stale, an unhelpful Verify collision, unvalidated receipt
carry paths, Markdown alias symlinks blocking) and three queue issues (two
ruling parsers disagreeing on a padded heading, two contract wording errors).
Each was fixed with a regression test, and the reviewers' synthetic repros
then passed. All fixtures use synthetic repositories; no consumer repository
or remote was used.

Limits: a member added after INTENT.md exists, or after a lookahead track has
finished inspect, is not inspected in that milestone. If `advance-inspect` is
killed after retiring a mapper but before recording it, retire the pair and
prepare again. A lookahead inspection and ship's project Verify share the
`verify/<member>` path and must not run at the same time; the second refuses.
A Markdown symlink whose target is excluded or outside the pinned tree blocks
member docs inspection. A project gets this behavior only after an explicit
runtime and skill upgrade. No upstream submission has been made.

## 1.6.2.16 — 2026-10-21

Upstream package base remains `1.6.2`. The fork revision continues from 15 to 16.

Implementation:
[`0aa10c65 — validate GitHub squash landings`](https://github.com/drungrin/gsd-path/commit/0aa10c65c80bf05c340bca1bacea4b02188ff64e).

### GitHub squash integration parity

- GitHub pull-request integration accepts a human-completed one-parent landing
  only after proving the exact reviewed source merged cleanly into the
  landing's parent, an identical result tree, and default-branch first-parent
  ancestry. The existing PR identity and human merge-event checks still reject
  moved sources, duplicate PRs, bot completion, auto-merge, and merge queues.
  A fast-forward that already contains the original source is not reclassified
  as squash. Existing coordinator rebase proof keeps its precedence; members
  reject provable multi-commit replay shapes even when the squash tree matches.
  Unavailable replay evidence fails closed before either tag is published,
  preventing transient Git errors from changing a retry's proof classification.
- The actual landing's parent supplies GitHub's historical target, not a
  current base-ref OID or default-branch tip. Azure retains its explicit
  completion strategy and source/target/landing provenance.
- Both providers reuse the source-first annotated tag publication and existing
  close journal. The milestone tag names the landing; its canonical retained
  source tag preserves the reviewed graph after branch removal or GC.
  Historical ship recovery and next-milestone branch binding accept the same
  GitHub source-retention proof instead of requiring an Azure PR URL.
- Ship contracts, operating rules, workflow, glossary, and multi-repo ADR
  document the supported proof and its limits. Integration modes and repository
  merge settings are unchanged. PR completion remains manual.

Validation: the canonical full Python suite passed (3,179 tests, 39 skipped).
The 37 focused member/squash tests also passed. Node passed 118 of 119 tests,
with one skipped; lock-usage checks and `git diff --check` pass. All 601 skill
resources are synchronized without warnings. Independent review reproduced and
then verified fixes for multi-commit member rebases passing squash proof and
transient replay-proof failures publishing incompatible tags. Tests cover both
replay rejection and healthy retry, target advancement before and after landing,
source-first tag publication, source-branch removal, bare-remote and local GC,
archived review access, fresh clones, and next-milestone recovery. All fixtures
use synthetic local repositories and mocked provider evidence; no consumer
repository or live PR was used. An earlier full run hit its 30-minute limit;
a diagnostic stdin runner failed its multiprocessing spawn test. Neither counts
as a pass; the subsequent canonical run completed successfully.

Limits: GitHub's payload does not attest a merge strategy equivalent to Azure's
`mergeStrategy`; content and provenance cannot strictly distinguish squash from
an observationally equivalent single-commit rebase. Git 2.38+ is required for
exact merge-tree proof. Conflicts and unreviewed resolutions remain blocked.
GitHub.com is the supported GitHub PR host; provider-backed `external-landing`
remains Azure-only. No auto-merge, queue, or policy bypass is introduced.
Consumers receive this behavior only through an explicit runtime and skill
upgrade. No upstream submission has been made.

## 1.6.2.15 — 2026-10-21

Upstream package base remains `1.6.2`. The fork revision continues from 14 to 15.

Implementation:
[`22e6dde3 — preserve milestone budgets and authenticate repair anchors`](https://github.com/drungrin/gsd-path/commit/22e6dde362de399244f47cb7a3ae3e554bc84165).

### Review budget and redesign checkpoints across recoveries

- `review_findings.py collect` reads earlier wave reviews under
  `plan/build-recovery-<base>/review/`. A wave's effective cycle is the current
  cycle number plus the blocked cycles that recoveries set aside. The existing
  `max_review_cycles` limit now applies across the milestone, not separately
  in each recovery. Git-proven restorations count once; independently published
  identical reports still count separately. Missing or invalid required lenses
  remain blocked in history. A deep review still counts as one cycle, not one
  per lens. History reports the recovery,
  cycle, verdict and blocking criterion locators.
- When a current fix group's criterion blocked two earlier cycles of the same
  wave, `collect` requests a redesign ruling. `fix-tasks` escalates instead of
  writing another fix. The owner may reconsider the component approach or
  explicitly open another fix task. Only the committed current-cycle ruling,
  unchanged in the working STATE.md Log and recorded since the latest recovery,
  releases that gate. It does not override the cycle cap, structural blockers,
  or skeptic verdicts. Reviewer-line recurrence stays informational.
- When unrelated landings changed the original product before a repair base,
  `repair-evidence` first keeps its existing linked-landing check, then can
  anchor on the product an explicitly assigned current-product source review
  judged. `review --current-product` pins the combined coordinator/member
  snapshots and validates matching report metadata. Each lens needs successful
  execution and a validated, collected, hash-bound record; older recovery
  namespaces remain usable for restored reports. Manual review records the
  same scope and snapshots in its report and supplies `--review-base` and,
  when necessary, `--member-head member=sha`; flags cannot override report pins.
  An ordinary isolated-task review does not certify its collection base.
  Only linked repairs may change checked files after that snapshot. Reports
  must remain unchanged, the repair still needs its
  isolated passing Verify, and changes after its landing remain guarded.
  Receipts name `anchor: source-review` and the reviewed snapshot.
- Build, recovery, reviewer, plan and runtime contracts document these rules;
  AGENTS.md allows the earlier redesign escalation.

Validation: the full Python suite passed (3,163 tests, 39 skipped). The three
current-product scope and compatibility tests also passed after the final
older-runtime refusal was added. Node passed 118 of 119 tests, with one skipped.
All 601 resources are synchronized; lock-usage checks, the seven Git metadata
policy tests and `git diff --check` pass. An independent check reproduced six
initial defects, then verified their closure with eight targeted tests. New
controls cover independent identical publications versus Git-proven restores,
missing deep lenses, committed and recovery-scoped rulings, collected report
identity/hash/exit status, member-pin overrides, explicit current-product scope,
and provenance retained in earlier recovery namespaces. All reproductions used
synthetic temporary repositories; no consumer project or remote was used.

Limits: the redesign checkpoint groups canonical criterion locators, not
semantic guesses about root causes or advisory panel findings. History does
not include archived earlier milestones. Passing cycles set aside by a recovery
are not charged again; the current recovery retains ordinary cycle numbering.
Legacy reports without explicit current-product scope cannot supply the new
anchor; the runtime never retroactively adds reviewer claims or treats the
collection base as reviewed. Their supported fallback remains a full review
with explicitly pinned current-product scope. A project receives the new
behavior only after an explicit runtime upgrade. No consumer project has been
upgraded, and no upstream submission has been made.

## 1.6.2.14 — 2026-10-20

Upstream package base remains `1.6.2`. The fork revision continues from 13 to 14.

Implementation:
[`f9bf5cf9 — take the host id as a flag instead of a capability file field`](https://github.com/drungrin/gsd-path/commit/f9bf5cf9f441e4e4043442f140b00d4e6848899f).

### Host id as a flag for model policy

- `model_policy.py resolve` and `reassign`, and the driver commands that take
  `--model-capabilities` (`round`, the review commands, `reassign-model`), take
  `--host <id>`. The id must be one of `path_config.HOSTS`, the same list as the
  installed hosts in `skill-resources.json`. The helper refuses a missing or
  unknown id and lists the valid ones.
- A `host` field in the capability file is deprecated. If present it must equal
  `--host`. Before this change the id was free text that the orchestrating
  model wrote into that file for each project. A spelling the policy did not
  know (`claude-code` for Claude Code, whose id is `claude`) made every
  `hosts.<id>` preference silently miss, so each role fell back to `inherit`
  and children ran on the orchestrator's model.
- The old spelling `claude-code` is read as `claude` when comparing against
  old records and capability files, so those assignments resolve again and stay
  pinned. It is never accepted as `--host`.
- A driver that runs over a project runtime older than this change keeps that
  runtime's contract: the flag only fills a missing `host` field and never
  overrides a recorded one. `path_config` joins the driver's runtime activation
  order because `model_policy` now imports it when it loads.
- `model-policy.md` lists the host ids. Each host dispatch doc names its own id,
  and the shared-agents doc maps each tool branch to its id.

Validation: the full Python suite passed (3,147 tests, 39 skipped) and the Node tests
passed (118 of 119, one skipped). All 601 skill resources stayed synchronized
and `git diff --check` passed. New tests cover the flag, an unknown or missing
id, a file that names another host, the legacy spelling in files and records,
preferences keyed by the flag host, and the driver over a runtime older than
this change; removing the legacy-record comparison or the declared-host check
makes its test fail. No real project or pull request was used.

Limits: the policy yields the native selection, and the orchestrator still has
to apply it to the child tool; nothing enforces that. Existing records stay
pinned until an owner `reassign`. A project gets the stricter helper only after
its runtime is upgraded. `usage_report.py` (`claude-code`) and `token_budget.py`
(`codex-cli`) keep their own host strings, which are persisted in publications
and ledgers. No upstream submission has been made for this change.

## 1.6.2.13 — 2026-10-19

Upstream package base remains `1.6.2`. The fork revision continues from 12 to 13.

Implementation:
[`40a390e6 — rebase locked member branches by owner ruling`](https://github.com/drungrin/gsd-path/commit/40a390e6752f95d5ed045e8019bdae0d62cfcba7).

### Owner-ruled member rebase adoption

- Add `isolation.py adopt-member-rebase --repo <coordinator> --member <name>
  --onto <full SHA> --ruling '<verbatim>'`, with a read-only `--dry-run` and an
  `--abort` for an unpublished interrupted apply. When a locked member's
  recorded default branch moves, an explicit owner ruling can rebase the member
  bound branch onto it. The bound branch still never receives a merge, and the
  primary `adopt-rebase` is unchanged.
- The helper runs only with no task in flight: `plan/active`, `plan/blocked`,
  `build/blocked`, or ship while STATE.archive is null. It refuses pending
  helper journals, member task branches or authorizations, a dirty Path bound
  checkout, an unlocked or already integrated member, and an empty ruling with
  typed error codes. `--onto` must equal the live and freshly fetched
  `origin/<recorded default>`, descend from the locked base, and not contain the
  bound tip. The remote bound branch must be absent or at the local tip.
- The preview fetches into a disposable object store and simulates the replay
  with `git merge-tree --merge-base`. Apply repeats that simulation, journals,
  and cherry-picks the linear locked range on
  `chore/rebase-<project>-milestone-NNN-<member>`. It proves one replay per
  original commit with the same message, author, and ordered edits, and checks
  that the landing task contracts still hold. A conflict, empty commit, or
  failed proof rolls back without a trace. It keeps the old lineage under a
  local `refs/gsd-path/member-rebase/` ref, pushes with an exact lease (an
  absent-ref lease when unpublished), compare-and-swaps the local bound branch,
  and refreshes Path's bound checkout. If an undone archive left a pending
  member close, the helper proves the same PR is open and unmerged before
  and after the push, preserves its close row and old evidence unchanged,
  and records that prior close/source proof in the receipt. Completed,
  abandoned, ambiguous, or auto-complete PRs refuse. It then commits the new lock base with
  `.project/build/member-rebase-adoption.json`
  (`gsd-path/member-rebase-adoption/v1`) as one `.project/`-only coordinator
  commit. A rerun restarts an interrupted `prepared` replay and reuses a fully
  proven `replayed` tip. The journal records `publishing` before the push.
  From then on the adoption only rolls forward and `--abort` refuses. The
  exception is a push the remote reports as rejected while the ref keeps its
  lease, after an attempt that began at `replayed`: it returns to `replayed`
  with `publish-refused`. Every resume revalidates its targets, contracts, and
  replay. The `advanced` and `recorded` resumes also require the local and
  remote bound branch at the new tip. The receipt pins the
  coordinator task inventory, and the adoption commit binds all semantic
  receipt fields with `Receipt-SHA256`, including the verbatim ruling.
- Member landing proofs (`recover`, `verify-landed`), the coordinator-migration
  baseline and legacy projections, ship inputs, `close-members`, and repair
  evidence follow the receipt chain. A receipt whose commit map no longer
  recomputes, or whose last base differs from the lock, blocks them. Status lists
  a pending journal as `member_rebase`; undo refuses it and the adoption commit;
  diagnose names the rerun or `--abort`; member isolation and landing wait for
  it. Member pre-push now reserves `chore/rebase-<coordinator>-`.
- Refuse `define/active` without touching a surviving pending PR close; the
  normal definition/plan gates must first reach a quiet legal state. After
  adoption and repair tasks, `close-members` may rebind the preserved pending
  close only to a fresh FINAL member head. It requires fresh publication
  evidence, proves every repair commit after the adopted tip, lease-advances
  that source, and reuses the same PR. Old source/review/Verify proofs remain
  old evidence; a missing or closed PR is not silently replaced.
- Hardening from independent review:
  - The receipt authenticates through the full coordinator history, so an
    archived receipt still proves after a `--no-ff` integration and a later
    milestone branch. A changed committed receipt still refuses.
  - Commits with an explicit or non-UTF-8 encoding refuse before any
    mutation, as does a non-UTF-8 `i18n.commitEncoding`.
  - A coordinator-migrated member refuses pipeline metadata in the new default
    commits during the preview and again before publication.
  - The journal records each helper-produced replay SHA. Cleanup after a
    rejected proof or an interrupted replay removes only owned commits.

Validation:
- The full Python suite passed 3,134 tests with 39 skips. That includes 64
  synthetic member rebase adoption tests, which cover a mocked Azure adapter
  for the pending open-PR close.
- Node tests: 118 of 119 passed, with one skip.
- All 601 skill resources stayed synchronized. The lock-usage check and
  `git diff --check` passed.
- Every independent-review reproduction now refuses or verifies as intended.
- No real member, coordinator, or pull request was used.

Limits: the adoption attests identical edits, not behavior. Verify ledger entries,
final reviews, and editorial publications bound to old member commits do not
carry over: ship reruns project Verify and the member final review at the new
tip, and the publication is prepared again. Only a linear locked range is
supported; a merge commit refuses. The preview needs Git 2.40 or later. A forge
that reports a refusal of the leased force push returns the journal to
`replayed`, where `--abort` rolls it back. A push interrupted without that
report keeps `publishing`. Only a successful rerun or an owner decision closes
it. The retention ref is local, so a later proof of the
adoption needs the member checkout that keeps it; a fresh clone without the old
commits cannot recompute the receipt. A coordinator-migrated member still requires
history without pipeline metadata, including the new default-branch commits. No
upstream submission has been made for this change.

## 1.6.2.12 — 2026-10-17

Upstream package base is now `1.6.2`, synchronized through tag
[`v1.6.2`](https://github.com/open-gsd/gsd-path/releases/tag/v1.6.2), commit
[`8f705d93`](https://github.com/open-gsd/gsd-path/commit/8f705d93a44292b4e71e24ff504b47279f076826).
No later upstream commits are included. The fork revision continues from 11 to 12.

Implementation:
[`3ddf354a — synchronize upstream`](https://github.com/drungrin/gsd-path/commit/3ddf354ad1d4394ff01af3014596e7109378e767),
[`15ffb5ea — flag review findings on repair-written lines`](https://github.com/drungrin/gsd-path/commit/15ffb5eae9de811b5a81468ca1566083d2eb6e8b),
[`52a5c7e0 — keep fork maintenance rules out of the installed AGENTS.md`](https://github.com/drungrin/gsd-path/commit/52a5c7e08014bf7ddd8d68e81d2d55783e745723).

### Upstream synchronization

- Include the 1.6.2 fixes: `isolation.py checkpoint` refuses a `build:`
  subject while the STATE committed at HEAD is `ship/active`, reading quoted
  STATE values; a reused final-review view keeps the evidence-line citations
  of held-out and judgment ids; release notes keep the README What's new
  section current.
- No fork flow records a `build:` checkpoint during ship; milestone abandon
  stays a build-phase operation.
- Keep the upstream release evidence and independently versioned desktop app
  under their existing version policies. The only conflicts were the package
  version fields, resolved to the fork version.

Validation: full verification after the merge passed 3,069 Python tests with
39 skips and 118 of 119 Node tests with one skip; all 601 skill resources stayed
synchronized.

### Review recurrence signal

- Add a read-only recurrence diagnostic for wave reviews and panels. It blames
  cited evidence lines at the recorded review snapshot and marks current
  criterion findings on lines last written by a landed repair task. Original
  lines in the same file, preferences, and unproven commits do not count.
- Report missing review or member snapshots and unusable citations as explicit
  partial coverage. The diagnostic never uses current HEAD as a substitute and
  never changes a verdict, checkpoint, gate, or fix batch.
- Show recurrence in the existing build questions with an optional approach
  reconsideration. Cap and reconsideration briefs name the invariant, findings
  grouped by suspected design decision, input threat model, settled
  constraints, and alternatives; strategy changes keep the existing plan or
  define authority.
- Require approved strategy-change criteria to state class-wide rules with
  suitable class-level checks, while reviewers inspect an unlisted
  representative from the recorded evidence.

Validation: synthetic regression covers repair and original lines in one file,
moved lines after review, missing snapshots, provenance without a product file,
members, repeated calls, and non-fatal driver receipts. No project artifacts are
used as fixtures.

### Fork maintenance rules out of the installed AGENTS.md

- Move the fork's versioning, `FORK.md`, synthetic-data, and no-pull-request
  rules from `AGENTS.md`, which every consumer project installs, to the
  repository-only `CLAUDE.md`. Consumer projects keep the Git metadata rule in
  the shipped operating rules, and the runtime keeps enforcing it for generated
  branches, commits, and PR text.

Validation: install, Git metadata policy, and daemon plugin tests pass with the
shortened installed `AGENTS.md`.

## 1.6.1.11 — 2026-10-17

Upstream package base remains `1.6.1`.

- Collect Claude Code numeric usage outside landing and artifact transactions,
  retaining scoped windows, message identities, host versions and task attempts
  in a Git-common ledger. Final stream accounting replaces provisional cache
  estimates; retries, replayed blocks and copied messages are deduplicated.
- Keep collection errors, unfinished transcripts, unsupported CLI children,
  ambiguous attribution and missing prices explicit. Accounting never changes
  a product Verify verdict or blocks a proven landing.
- Generate dated offline primary-provider prices from models.dev (MIT), with
  conditional downloads and significant-change review. Apply actual per-request
  context thresholds and cache TTL prices; keep personal aliases outside Git.
- Freeze sanitized model/task/phase reports inside editorial publications so
  they survive clones without private transcripts. Publish a short description
  summary and one repeat-safe informational model table comment. Respect the
  Azure description limit and preserve human edits, work items and merge proof.
- Support explicit historical import and adoption of a matching existing table
  after checking its author. Price dates, collection windows and coverage remain
  visible in every report; monetary values are API equivalents, not invoices.

Implementation:
[`b2ac7c94 — collect usage and publish reproducible cost summaries`](https://github.com/drungrin/gsd-path/commit/b2ac7c9403f570bd17669b8af04f077201867ee0).

Validation: grouped Python regression covered 3,049 cases with 39 skips. Final
provider, accounting, runtime and full-cycle checks passed 143 tests; all 48
guard cases passed after resource synchronization. Node tests passed 116 cases
with one skip. Resource synchronization (601 resources), bytecode cleanliness,
whitespace and lock checks passed. A live historical import reproduced every
model row and the overall approved reference total. Runtime upgrade, installer
doctor, archive preflight and portable snapshot rendering passed. Publication
adopted the existing table after checking its author and values; a repeat
completed without any remote write. Archived evidence and reviewed product
heads remained unchanged; product Verify was not repeated.

Limits: collection supports Claude Code 2.x transcript usage; other hosts and
unobserved CLI children are outside its coverage. Three historical transcripts
without confirmed completion remain explicitly incomplete. The distributed
price snapshot initially contains five models; explicit refreshes can add
primary-provider models, and personal aliases remain local. Reports sum observed
messages in their recorded window; they do not assert an actual invoice. The
historical release-evidence limitation remains documented under `1.6.1.9`.
No upstream submission has been made for this change.

## 1.6.1.10 — 2026-10-17

Upstream package base remains `1.6.1`.

Implementation:
[`7d23cc2d — publish editorial PRs and synchronize delivery items`](https://github.com/drungrin/gsd-path/commit/7d23cc2d7ab7733c22e8636ca39aa3df7acdefcc),
[`58301f77 — resolve summarized PR repository metadata`](https://github.com/drungrin/gsd-path/commit/58301f77e898cf87c2a080ddac14983bd6219b88).

- Require authored editorial publications for every generated PR: a Conventional
  Commit title and self-contained problem, changes, scope, validation, and
  risks/limitations sections. Select `en` or `pt-BR` per project, independently
  of the language of internal pipeline artifacts.
- Bind publications to reviewed HEADs and immutable intent, manifest, and final
  evidence. Persist publication contracts outside archives and preserve human
  PR edits. Keep direct integration protocol messages and proof tags unchanged.
- Link only explicitly scoped Azure work items to the correct member PR, with
  acceptance snapshots and complete/partial/obsolete dispositions. After actual
  merge and tag validation, atomically apply delivery discussion and state under
  an expected work item revision. Use actual process state categories and retain
  removed-item history. No physical work item deletion is implemented.
- Keep product integration proof separate from resumable Boards synchronization.
  Service history closes the post-update crash window and prevents duplicate
  comments, repeated transitions, and automatic reversal of a human reopen.
- Extend runtime packaging, generated skill resources, ship instructions, and
  project configuration without rewriting reviewed archives.
- Resolve Azure list responses through the complete PR before validating its
  repository identity: list summaries omit the clone and web URLs. Complete
  responses still reject foreign repositories and fork sources.

Validation: grouped Python regression covered 3,014 tests with 39 skips;
corrected archive and preferences cases passed on rerun. The live-discovery
correction and delivery paths passed 81 focused tests, and the root shipment
source binding passed with all 17 editorial tests (3,016 distinct Python cases
in total). Node tests passed 116 cases with one skip. Resource synchronization,
version consistency, syntax, lock usage and whitespace checks passed. A live
project upgrade passed installer doctor and archive preflight, retained all 71
archived files unchanged, and published localized copy with four native item
links. Product verification was reused from its recorded output.

Limits: publication languages are currently `en` and `pt-BR`. Only work items
explicitly named in approved intent may be synchronized. Ambiguous process
states and changed acceptance remain pending for review. Actual work item
completion is deferred until the owner merges the PR and normal integration
proof passes; it was tested with synthetic service responses. The existing
historical release-evidence limitation remains as documented under `1.6.1.9`.
No upstream submission has been made for this change.

## 1.6.1.9 — 2026-10-16

Upstream package base remains `1.6.1`.

Implementation:
[`191b903a — move active orchestration into a dedicated repository`](https://github.com/drungrin/gsd-path/commit/191b903a97e7e95271bdc4afb2abb8e7e3d0ff4f),
[`3da09072 — ignore local coordinator tooling`](https://github.com/drungrin/gsd-path/commit/3da0907228dd71be1a05d01d88c5bb84940bebec).

- Add an explicitly approved, journaled migration from a quiet single-repo
  `ship/active` milestone to a dedicated coordinator and native code member.
  Retain original contracts, reports, command output, and task landing proofs.
- Project product commits into an independent clean graph, collapse metadata-only
  commits, preserve tree bytes and file modes, and record every commit mapping.
  Preserve both graphs remotely before rewriting only the approved backup ref
  with an exact previous-SHA lease. Refuse unrelated coordinator remote refs.
- Bind legacy task ownership to the member for fixes, regressions, superseding
  tasks, and dependency validation. Preserve the migration receipt through
  archive and require the migrated baseline in member integration proofs.
- Install native member hooks and runtime, retain ignored local product assets,
  and keep the original worktree under the coordinator Git directory. An
  unfinished migration blocks phase routing. Final review, shipping approval,
  user-completed product PRs, and integration validation remain required.

Validation: 190 focused migration, evidence, member, repair, Azure and squash
cases passed. The final migration and plan gates passed 204 cases, including
19 migration cases; the local-tooling correction passed those 19 migration
cases again. Node tests passed 116 cases with one platform skip. Generated
resource synchronization and whitespace checks passed. A live migration
preserved all 24 original task proofs, completed native cutover, and passed
installer doctor. The full Python test set passed 2,995 cases with 39 skips,
run in four groups. Archived migration receipts and original task proofs
also passed validation after moving artifacts to an archive path.

Limits: early preparation interruptions retain their staging for inspection;
publication and final cutover support retries. Rewriting Git refs does not erase
older snapshots retained by the provider in PR iterations. The upstream host
release-evidence check fails on unchanged historical `bound_branch` values;
the same failure was reproduced on revision `1.6.1.8`. Historical proof bundles
were retained. No upstream submission has been made for this change.

## 1.6.1.8 — 2026-10-16

Upstream package base remains `1.6.1`.

Implementation:
[`2c331232 — verify squash delivery and retain milestone history`](https://github.com/drungrin/gsd-path/commit/2c331232f9cc3a82a8280f7228382e5b6b72033d),
[`77559891 — report malformed retained history as unverified`](https://github.com/drungrin/gsd-path/commit/77559891372096a82646800a3f5bb42048fed772).

### Squash integration

- Accept user-completed Azure Repos squash PRs for coordinators and members,
  alongside the existing no-fast-forward merge method. PR creation no longer
  explicitly forces a non-squash completion option.
- Support Azure-backed `external-landing` without changing the locked
  integration mode. The owner still opens and completes the PR; Path discovers
  and verifies it through `az`, without requiring a canonical merge message.
  Existing Git-only external proofs keep their original contract.
- Bind the completed PR, closing user, exact reviewed source, recorded target,
  and landing. Require the target as the squash's sole parent and reproduce
  the complete integration tree with `git merge-tree`. Include concurrent
  target changes, binary content, paths, and modes; reject extra changes and
  unresolved or independently edited conflict resolutions.
- Retain the original evidence graph under an annotated
  `milestone-source/<archive>` tag, or
  `milestone-source/<project>-<archive>` for members, before publishing the
  landing tag. The landing proof records `Source-Tag`. Verify both tags and
  their publication unchanged before completion or branch retirement.
- Cover historical archive lookup, read-only status, fresh clones, interrupted
  tag publication, bind-next journal recovery, and retirement after the forge
  deletes the source branch. Reserve and authorize member source-tag pushes
  through the existing member guards.
- Keep GitHub's existing merge/rebase proof and other forges' Git-only external
  contract. Auto-complete, policy bypass, and Azure rebase remain refused.
  Regenerate the installed skill resources and document the revised closeout.

The proof follows Azure's
[merge-strategy policy](https://learn.microsoft.com/en-us/azure/devops/repos/git/branch-policies?view=azure-devops#limit-merge-types)
and [completed PR metadata](https://learn.microsoft.com/en-us/rest/api/azure/devops/git/pull-requests/get-pull-request?view=azure-devops-rest-7.1).
[Git's merge-tree](https://git-scm.com/docs/git-merge-tree) computes the tree in
a disposable object store; verification does not alter repository objects,
refs, index, or worktree.

Validation: the full Python suite passed 2,974 cases with 39 platform skips.
The final malformed-tag recovery change also passed all 14 focused squash
cases. The Node suite passed 116 tests with one skip. All 501 generated resources
match their canonical sources; Python 3.9 syntax and whitespace checks passed.
Local Git regressions cover both coordinator modes, members, concurrent target
changes, source deletion, fresh clones, garbage collection, tampered trees and
metadata, interrupted publication, and next-milestone recovery.

Live read-only checks confirmed an existing Azure repository's mandatory
squash-only policy. A completed manual squash passed the provider provenance
check and reproduced its exact integration tree in a disposable bare repository.
The active consuming project's 24 existing task landings were accepted by the
new helpers without repeating its project or task commands. Its runtime and
installed contracts are upgraded explicitly for the current milestone; final
review and milestone integration remain pending their normal gates.

Limits: squash verification requires Git 2.38+. A merge requiring conflict
resolution stops for reviewed recovery rather than accepting provider metadata
alone. Both source and landing tags must remain published. Azure DevOps Server
remains outside this adapter. An active milestone still completes its normal
final review, archive approval, and user-completed PR before it can be reported
as shipped.

Upstream status: **not submitted**.

## 1.6.1.7 — 2026-10-16

Upstream package base is now `1.6.1`, synchronized through tag
[`v1.6.1`](https://github.com/open-gsd/gsd-path/releases/tag/v1.6.1), commit
[`0549f883`](https://github.com/open-gsd/gsd-path/commit/0549f88332a5001be436b953f48d034fc53cde13).
No later upstream commits are included. The fork revision continues from 6 to 7.

Implementation:
[`f137ca05 — synchronize upstream`](https://github.com/drungrin/gsd-path/commit/f137ca0530d48cbfca20b6b57890fc031cddc560),
[`c1b05c14 — enforce wave panel gates and preserve passing review history`](https://github.com/drungrin/gsd-path/commit/c1b05c14387ac499b4e1286b46da9f7eb11ddf3b),
[`3c665a80 — adapt upstream promotion fixtures`](https://github.com/drungrin/gsd-path/commit/3c665a809b59e82352932ab18e4fc21394b9ad9d),
[`c78a2103 — retain individual panel reports`](https://github.com/drungrin/gsd-path/commit/c78a2103f32f7487414bdf0d16de0c5e4839f23e).

### Upstream synchronization

- Include the 1.6.1 fixes for runtime-selected dispatcher subprocess helpers,
  absolute model-selection record paths, and promotion of lookahead artifacts
  over a retained documentation-audit carry-forward.
- Preserve the fork's Azure Repos support, conventional branches, attribution
  policy, Muse panel family, legacy recovery, and inline review publication.
- Adapt the three new promotion tests to the fork's conventional branch names.
- Keep the upstream release evidence and independently versioned desktop app
  under their existing version policies.

### Review-cycle completion

The 1.6.1 tag still allowed task dispatch after an incomplete panel and rejected
an earlier canonical `pass` when another review cycle followed it. This
contradicted the build contract's panel-driven repair flow and could stop a
milestone only when build completion or archive validation checked its history.

- Share the per-cycle panel requirement between build readiness and archive
  validation. Task readiness and later review dispatch stop with
  `review-panel-required` when a recorded cycle owes panel evidence.
- Cover blocked cycles, focused re-checks, and full/deep reviews. Accept a
  genuine detected-mode skipped receipt; refuse malformed receipts, named-mode
  skips, and simultaneous panel and skip artifacts. Off and verify-only modes
  retain their panel exemptions.
- Preserve earlier passing and blocked verdicts. A later review can follow a
  canonical pass after panel findings or product changes; the latest cycle
  still must pass every canonical lens and task. Never rewrite old verdicts.
- Accept the dispatcher's individual `wave-N.cycleC.panel.<family>.md` reports
  as auxiliary archive evidence. Preserve them without counting them as
  canonical reviews or substituting them for the merged panel. Reject unknown
  families and malformed filenames.
- Update the build contract and regenerate the installed skill resources.

Validation: the full Python suite exercised 2,958 cases with 39 skips. Its only
failures were the three newly imported promotion tests using upstream branch
names (three failed assertions and one error across their scenarios); after
adapting those fixtures, all three passed on rerun. After the final archive
compatibility change, 37 focused Python cases passed, including real local Git
worktrees that block dispatch before mutation, resume after the panel, complete
after an additional canonical pass, and retain individual reports through
completion and archive preflight. A temporary replay of the reported historical
review sequence passed without modifying its verdicts. The Node suite passed
116 tests with one skip. All 501 generated resources match their sources;
package dry run, Python 3.9 syntax, version consistency, and whitespace checks
passed. No live model inference was performed.

Limits: existing projects retain their pinned runtime until explicitly updated.
The changes do not fabricate missing panels or skipped receipts, waive required
evidence, change historical review text, or upgrade a consuming project. Older
pinned runtimes retain their own readiness behavior.

Upstream status: **not submitted**.

## 1.6.0.6 — 2026-10-15

Upstream package base remains `1.6.0`.

### Completed inline review publication

Implementation:
[`8288add3 — publish completed inline review reports`](https://github.com/drungrin/gsd-path/commit/8288add376279ceb3ad466e49fa04339d81c98df).

Claude Code's native subagent system prompt can forbid Markdown report files,
even for a write-capable reviewer assigned exactly one report. A completed
review could therefore return inline while file collection failed, causing an
unnecessary corrective dispatch before the parent manually saved the output.

- Define final-message report transport for native plan panels, wave reviews
  and lenses, wave panels, final/gap reviews, and finding skeptics. The
  independent child owns the review; the parent publishes its recorded text.
- Add `isolation.py stage-review` to extract a completed response directly
  from the bound child transcript and assignment metadata. Preserve text
  without adding fences, summaries, provenance, or credits to the report body.
- Retain a Git-common-directory receipt naming child, assignment, model,
  message ID, content hash, and parent publication. Support selecting an
  existing completed report before a later file-only refusal, without
  repeating the review. Refuse incomplete responses, identity mismatches,
  stale review bases, unsafe destinations, and unknown content replacements.
- Add `collect-artifact --expected-source` to bind collection to the captured
  report hash. Stage success does not validate the report; all existing
  format, evidence, verdict, and phase gates still apply.
- Update the host adapter, reviewer brief, plan/build/ship contracts, and
  generated distributions so a completed inline report is published directly
  instead of triggering file-publication retries or instruction forensics.

Validation: 680 focused Python cases passed, including 19 publication
regressions and six existing dispatcher review/panel/skeptic integration
cases. The Node suite passed 116 tests with one skip. All 501 generated
resources match their canonical sources. Package dry run, Python 3.9 syntax,
version/lockfile consistency, whitespace, and private-identifier checks passed.
The publication tests use synthetic transcripts and real local Git worktrees;
no live model inference was performed.

Limits: this transport is for native single-report review assignments in
Claude Code. It requires a completed child's recorded JSONL transcript and
companion assignment metadata. Other hosts, owner-supplied CLI commands,
coders, and multi-file planners retain their file-output contracts. Existing
projects must explicitly update their pinned runtime to receive the helper
and matching dispatch contracts. No live model inference is required by the
regression suite.

Upstream status: **not submitted**.

## 1.6.0.5 — 2026-10-15

Upstream package base remains `1.6.0`.

### Completed legacy artifact-collection journals

Implementation:
[`420d0749 — accept completed legacy artifact collection journals`](https://github.com/drungrin/gsd-path/commit/420d074981d802ec0d26ac1704774d7a6b484d2b).

1.6.0.4 could not read a project upgraded from a runtime that used
`gsd-path-verify/` branches. If that project had already collected inspection
artifacts, its completed collection journals failed with "invalid verify
branch". The failure blocked status, recovery, and `migrate-branch`.

- Treat a completed journal that names a legacy `gsd-path-verify/` branch as
  inert history.
- Still refuse an unfinished legacy journal. `migrate-branch` continues to
  block on it.

Validation:
- A new regression test proves a completed legacy journal is accepted and an
  unfinished one is refused.
- 456 tests across the isolation, state, git, diagnose, dispatch,
  lean-verification, and full-cycle modules passed.
- All 501 generated resources match their sources.

Upstream status: **not submitted**. This compatibility applies only to this
fork's branch names.

## 1.6.0.4 — 2026-10-15

Upstream package base remains `1.6.0`.

### Legacy bound branch migration before build

Implementation:
[`b28e951a — migrate legacy bound branches before build`](https://github.com/drungrin/gsd-path/commit/b28e951a2e27fd40389322c98d3edf168f8d5bed).

1.6.0.2 changed bound branch names. A project that upgraded its pinned runtime
while a milestone was active then failed validation on its `gsd-path/M00N`
branch, and nothing could repair it.

- Add `pipeline_state.py migrate-branch`. It renames an unpublished legacy
  `gsd-path/M00N` bound branch to `feature/milestone-NNN` and records the
  rename in STATE.md with a Log event. `--dry-run` previews the change without
  writing.
- Rename only before build. Refuse an archive transaction, any helper journal,
  a legacy task, verify, or integration branch, a target branch that already
  exists, and either name on origin. A failed `ls-remote` blocks.
- Rename the branch before writing STATE. After an interruption, a rerun finds
  the new branch checked out and completes the STATE write. A second run
  reports `already-migrated`.
- When validation meets a legacy bound branch, its error names the helper. The
  router contract previews the rename and asks the user to approve it. It
  forbids renaming the branch or editing STATE by hand.

Validation:
- Nine new tests cover preview, migration, interrupted-rename recovery,
  idempotence, each refusal, and the CLI JSON contract. They use local Git
  repositories with a bare origin.
- The full Python suite ran 2,921 tests, with 39 skipped. The Node suite passed
  116 tests, with one skip.
- All 501 generated resources match their sources. Whitespace and
  private-identifier checks passed.

Limits:
- A milestone that has entered build, or that published its branch, keeps its
  pinned runtime until it ships or is abandoned. The note under 1.6.0.2 still
  applies to it.
- Member repositories have no member branches before build, so the helper
  changes no member branches.

Upstream status: **not submitted**. This migration applies only to this fork's
branch names.

## 1.6.0.3 — 2026-10-15

Upstream package base remains `1.6.0`.

### Native Muse review panel family

Implementation:
[`ef107e70 — extend review panel family detection`](https://github.com/drungrin/gsd-path/commit/ef107e70866588f78b5988be65b46821035d19ef).

- Recognize `muse` as an independent plan and wave review family in named
  panels and detected rosters. Real Muse model IDs need no alias using
  another family. Preserve provider-qualified IDs and existing host controls.
- Cover `muse-spark-1.3`, `muse-spark-1.3-contributor`, the 1.2 variants,
  `muse-spark-1.1`, and `muse-wonder-1.0` in model-family detection.
- Prefer Standard over Contributor when both variants of the same Muse
  version are advertised. Keep explicit assignment overrides available.
  Preserve the three-family cap, independent-family checks, and inherited
  canonical reviewer selection.
- Update panel templates and user configuration examples, and distribute the
  resolver through the generated skills and packaged runtime.

Model IDs and mode differences were checked against
[Meta's model catalog](https://dev.meta.ai/docs/models) and
[pricing-mode documentation](https://dev.meta.ai/docs/pricing-rate-limits)
on 2026-10-15. Contributor permits training on submitted content; Standard
does not. Spark 1.3 Standard supports `max` reasoning; Contributor does not.

Validation: 89 focused Python tests and four Node version/install tests passed,
including real child argument delivery, unchanged inherited primary review,
named and detected rosters, provider IDs, parent exclusions, unavailable
families, and plan/wave artifact merging. All 501 generated resources match
their sources. Package dry run, version/lockfile consistency, whitespace, and
private-identifier checks passed. No live model inference was performed.

Limits: host-advertised child models determine availability. Version ordering
does not rank different Muse model lines by capability; use an explicit
assignment override to choose a line. Existing projects need a runtime update
to receive the new family, and configuration preferences do not rewrite
approved milestone contracts.

Upstream status: **not submitted**.

## 1.6.0.2 — 2026-10-15

Upstream package base remains `1.6.0`.

### Conventional branches and change-only Git metadata

Implementation:
[`f01f0662 — use conventional branches and remove attribution`](https://github.com/drungrin/gsd-path/commit/f01f06625729bcc05e3807c397b50550ad78cffd).

- Replace framework-named milestone, member, task, verification, and integration
  branches with lowercase Conventional Branch names using purpose prefixes.
  Update routing, binding, guards, recovery, and integration as one contract.
- Normalize branch descriptions separately from task identifiers. Preserve
  authorization and landing checks, including retained-branch recovery.
- Create GitHub and Azure PRs without credits or generated-by footers. Remove
  existing tool attribution on reuse without discarding human-written content.
- Reject tool-attribution commit trailers and disable client-added commit/PR
  credits and session links, with or without optional guard hooks. Member
  worktrees inherit the same attribution policy.
- Record the no-attribution requirement in the fork rules and phase contracts.
- Recognize conventional milestone branches in dashboard discovery while still
  reading branches from older pinned runtimes. Update the displayed examples.
- Keep upstream npm publication tests on a synthetic SemVer release rather
  than deriving that fixture from the fork's four-component source version.

Validation: all 127 Python test modules were exercised, totaling 2,904 cases
with 39 platform skips. The only remaining stale worktree-path expectation was
corrected, and all nine tests in that module passed on rerun. The Node suite
passed 116 tests with one skip. All 501 generated resources match their
canonical sources. Package dry run, version/lockfile consistency, whitespace,
and private-identifier checks passed. Provider tests use local Git repositories
and simulated API responses; no live PR was created.

The new branch contract applies to the updated runtime. Existing projects keep
using their pinned runtime until explicitly upgraded; finish an active milestone
before upgrading rather than renaming its branches or rewriting its archives.

Upstream status: **not submitted**.

## 1.6.0.1 — 2026-10-15

Upstream baseline: package `1.6.0`, commit
[`73bf62e3`](https://github.com/open-gsd/gsd-path/commit/73bf62e34f1adb8e9d86ae43378c8dd1200539bc).

### Azure Repos support

Implementation:
[`4b61fba6 — support Azure Repos members and pull requests`](https://github.com/drungrin/gsd-path/commit/4b61fba67e8566472175b3bdea049cb3f322118b).

- Accept existing Azure DevOps Services repositories as multi-repo members,
  through SSH or HTTPS. Decode project names for identity checks and CLI
  arguments, and detect duplicate checkouts across URL forms.
- Allow GitHub and Azure members in the same milestone. Direct integration
  continues to use Git without requiring a forge CLI.
- Use `az` with the `azure-devops` extension for Azure PR discovery, creation,
  description repair, and completion metadata. Organization, project, and
  repository are explicitly scoped instead of taken from CLI defaults.
- Wait for user completion; verify the source SHA, no-fast-forward merge,
  ancestry, and milestone tag. Reject auto-complete, policy bypass, squash,
  rebase, foreign repositories, and ambiguous PRs.
- Include the adapter in packaged skills and pinned runtimes, and accept Azure
  PR tag proofs when advancing to the next milestone.

Main implementation files: [Azure adapter](scripts/azure_repos.py),
[member validation](scripts/members.py), [integration](scripts/integration.py),
and [milestone proof](scripts/pipeline_git.py). Usage is documented in
[README.md](README.md#multi-repo-milestones).

Validation: 219 focused regression tests, 23 GitHub PR tests, 21 runtime
installation tests, pinned-runtime activation, resource synchronization, and
checks for private identifiers in the added content. Azure tests use real local
Git repositories and simulated `az` responses; no live Azure PR was created.
All test organizations, projects, repositories, and accounts are fictitious.

Limits: Azure repositories must already exist. Automatic repository creation
remains specific to GitHub. Azure DevOps Server is outside this change.

Upstream status: **not submitted**. The implementation commit is separate from
fork versioning and history, so it can be reviewed or cherry-picked on its own.

### Fork maintenance

Introduce the fourth version component, document the policy in `AGENTS.md`, and
maintain this history. These changes belong to the fork and are not part of the
Azure feature proposed for a future upstream contribution.

Fork metadata validation: 12 version-stamping and update-check tests passed.
An npm pack dry run confirmed version `1.6.0.1`, matching lockfile versions,
and inclusion of this history in the source package. Resource synchronization
and private-identifier checks passed.

## Maintaining this file

For each subsequent delivery, add its fork version and date, upstream base,
behavior changes and rationale, implementation commit links, validation, and
known limits. Track upstream submission and merge links when available. Keep
implementation commits separate from fork bookkeeping whenever practical.
