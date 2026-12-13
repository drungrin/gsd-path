---
name: gsd-path-ship
description: Verify a completed GSD Path milestone, manage evidence-backed patch decisions, request final shipping approval, and archive the validated result. Use only when the user explicitly invokes $gsd-path-ship or an active $gsd-path router or build orchestrator explicitly routes to this phase.
---

Before executing project helpers, read [runtime selection](references/runtime-selection.md)
and [operating rules](references/operating-rules.md).

# GSD Path Ship Phase

Reuse proven review scope; dispatch reviewers for remaining claims. They never fix
product code.

After completion, use the executable phase handoff in AGENTS.md.
Before completion, preserve the approval and recovery gates below.

Require `pipeline: gsd-path/v2` in `.project/STATE.md`; a missing or different
marker returns to `$gsd-path` for ownership checking. Read the local
[reviewer role](references/reviewer.md) and
[dispatch contract](references/dispatch.md), resolve them to absolute paths,
and follow that runtime-specific dispatch contract. Resolve
`scripts/isolation.py` for verify sidecars; do not invent detached checkouts.
Resolve `scripts/build_state.py` for the landed-task proof and the verify
ledger.

This skill
verifies first and never archives or ships before explicit final approval.

For an approved coordinator migration, the runtime must report its transaction
complete before phase work. Preserve `build/coordinator-migration.json` with
the archive. Existing task contracts, review text and command output remain
original evidence; the receipt binds their source history to the clean `code`
member history. The locked member HEADs are required in fresh final/gap reviews.
Product paths and surface commands in legacy artifacts refer to that member;
PLAN.md's Project verify already enters its sibling verify checkout. Use the
runtime's effective task repository for repairs and regressions. Never edit old
reports to claim commands ran at projected commit IDs.

Wave reviews are owned by the build orchestrator; this phase never runs them.

## Final mode

If STATE.md has a concrete `archive` path and phase is `ship` or `shipped`,
skip ordinary final-mode preconditions and resume **Archive transaction**
below. Also enter archive recovery when STATE is `ship/active`, `archive` is
null, and the only otherwise-unexpected path is the deterministic
`.project/.STATE.md.gsd-path-tmp`; `prepare` removes that interrupted temp
before safely persisting a transaction identity. Moved artifacts are
transaction state, not missing inputs. A concrete archive in any other phase
blocks without mutation. Otherwise, first scan ANSWERS.md for pending required
follow-ups under AGENTS.md. Apply an answer addressed to
`gsd-path-ship` only through current review
artifacts. Pass the record's exact stored owner to `dispose` so the disposition
receipt preserves that durable owner name; use `gsd-path-ship` for new records.
If it changes approved intent/plan or names another owner, keep
`ship/blocked`, link ANSWERS.md and the target artifact, and ask the user
before dispatch or ship. Every `ship/blocked` write and the step 7 log-only
event use `pipeline_state.py transition` with expected `ship/active` and the
exact current branch and archive values: blocking passes `--set-status
blocked`; the log-only event passes `--set-status active` and the event text,
so the position is unchanged. Then:

For a parallel checkout check `pipeline_state.py program list --repo <root>`
before final review. Wait for this milestone's ship turn. On a clean
checkpoint run `pipeline_state.py program sync --repo <root>` before recording
reviewed HEAD. On a blocked sync, stop and report the conflicting paths.
A synchronization commit requires verification and review at its new HEAD.
On retries preserve evidence when HEAD and the default base are unchanged.

1. Require STATE `ship/active` produced and committed by the build
   orchestrator, `.project/intent/INTENT.md`,
   `.project/plan/PLAN.md`, all task files, all passing wave reviews, the bound
   build branch, and no product or unrelated changes. On retry, existing
   uncommitted assigned final-review outputs may remain, and so may the
   `review/pre-pr-<n>.md` reports of step 3a. Resolve and record the
   exact full reviewed `HEAD` before dispatch, then prove every task landed
   through the runtime in step 3. Its landing check must return one
   `proven-landed` or `attested` entry per task. For rebase recovery, see
   `$gsd-path-build` step 1. Its receipt
   `.project/build/rebase-adoption.json` may remain uncommitted only after
   the runtime's `build_state.verify_landed_tasks` check passes. When a
   member's default branch moved, an owner-ruled member rebase adoption
   (`$gsd-path-build` step 1) may run in `ship/active` or `ship/blocked`
   only while STATE.archive is null. Its helper commits
   `.project/build/member-rebase-adoption.json`; the landing check, ship
   inputs, and `close-members` reject a receipt that no longer proves, and the
   receipt archives with `build/`. The adoption moves HEAD and the member
   tip, so final review and its member reviewed HEADs start over at the new
   tips. An undone archive's pending open-PR close is preserved by adoption,
   not erased. After fresh FINAL and publication evidence, `close-members`
   rebinds that pending close to the new member reviewed HEAD and lease-publishes
   only proven repair landings beyond the adopted tip. It must reuse the same
   PR; a completed, abandoned, missing, or changed PR blocks recovery rather
   than creating another one or treating its old source as newly verified.
   Without an adoption, an archive undone while a member PR is still open
   (for example a red required check fixed through plan patch mode) keeps
   that pending close too. When fresh FINAL names a member reviewed HEAD that
   descends from the pending row's head, `close-members` rebinds the row,
   records `previous_reviewed_head`, and lease-publishes the new head onto
   the same open, unmerged PR only when the published source is still the
   previous head and every new commit is a proven task landing.
   An owner-ruled member port adoption (`$gsd-path-build` step 1) follows
   the same rules while STATE.archive is null. Its receipt
   `.project/build/member-port-adoption.json` archives with `build/`, and
   `close-members` also accepts the recorded port merge in that advance.
   Keep bookkeeping in STATE.md
   and assigned artifacts; never create extra `.project/` execution reports. Reuse an output only when its
   `Reviewed HEAD` equals that SHA and the complete numbered gap-risk mapping
   still equals the freshly derived risk list. Regenerate the exact assigned
   output set when stale, removing only superseded `final-gap-N.md` files. A
   stale committed output may be replaced or removed only when Git and
   task logs prove it is the immediately preceding `ship/blocked` finding
   set, the approved patch tasks copied every finding verbatim, and those tasks
   are now done, or when it is a blocked gap bound to an owner deferral recorded
   in `.project/review/deferred-gaps.json` (step 6a); otherwise it blocks. Git history preserves the superseded
   finding, while final review itself still creates no pre-ship commit
   (`isolation.py checkpoint` refuses a `build:` checkpoint at `ship/active`).
2. Derive a stable numbered list of cross-wave integration risks from
   interfaces and flows that span waves. List only genuine risks that could
   plausibly fail; never pad the list. Include PLAN.md's project Verify as
   numbered risk 1. The orchestrator runs that command once in step 3 and
   writes its gap artifact; do not dispatch a gap reviewer for it. Resolve the local
   [final-review template](templates/final-review.md),
   [gap-review template](templates/gap-review.md), [patch-findings
   template](templates/patch-findings.md), and `scripts/check_handoffs.py`.
3. Run `python3 <absolute workflow_run.py> prepare-final --repo
   <absolute primary> --expected-head <HEAD>` from this skill's bundled scripts.
   This owns pending-discussion and landing checks, project Verify isolation,
   execution, output recording, collection, cleanup, and final-review reuse.
   Keep its JSON receipt; do not reconstruct those operations in shell calls.
   For a member milestone it first runs `isolation.py member-mergeability`,
   which fetches each member's default branch into a disposable store and
   merges it with the bound branch there. A `conflict` blocks before any
   landing proof, project Verify, or reviewer. Record `ship/blocked` with
   the members and paths. Then route to the owner-ruled member rebase
   adoption with `--resolve-conflicts` in `/gsd-path-build` step 1, or to a
   member port adoption when a restructured default branch leaves no exact
   replay. Both are legal here because STATE.archive is still null. Never ask the owner
   to resolve on the forge. `behind` and `current` continue, and an
   unreachable remote is reported as `unchecked`.
   For a single-repo milestone, exact stdout/stderr live once in
   `.project/build/verify-ledger.jsonl`; `final-gap-1.md` is the generated view
   referencing that entry. For a member milestone, the gap records each member
   head and holds the exact output; there is no reusable ledger entry.
   Single-repo re-entry at the same command and commit reuses the execution,
   including a failed one, and finishes interrupted collection without running
   the command again. The one exception is an owner-diagnosed host failure (for
   example a host toolchain version the project does not pin): re-run
   `workflow_run.py prepare-final` with `--rerun` to retire the recorded
   execution, run the command again, and append a second ledger entry marked
   `rerun` — the failed entry stays as history. Product failures never take
   `--rerun`; they go through the patch plan.
   When the command is a plain top-level `&&` chain, each execution also
   appends every step's result and its exact output to
   `.project/build/project-verify-steps.jsonl`. For the same owner-diagnosed
   host failure, the owner may instead rule `--resume`: a rerun that skips
   every check step whose latest actual run at the same command, commit and
   member heads passed. Only an external command, a pure test builtin
   (`test`, `[`, `echo`, `printf`, `true`, `false`, `:`) or a `( )` subshell is
   a check step; every other builtin or keyword (`cd`, `export`, `unset`,
   `command`, `exec`, `read` ...) runs again, and a chain that defines a
   function credits nothing. A skipped step's worktree output does not carry
   over to the new sidecar. A later step that needs it fails, or, worse,
   passes vacuously (a `git diff --exit-code` after a skipped generator).
   Rule `--resume` only when no later step checks what a passed step leaves
   in the worktree; otherwise use `--rerun`. The gap lists the credited steps
   and the execution that passed each one. The step record is written when
   the command returns, so a runner that dies mid-run leaves nothing to
   resume. A command with fewer than two steps, or a top-level `;`, `|`,
   `||`, `&`, newline, heredoc, comment or `[[`, runs whole, writes no step
   record, and refuses `--resume`. The sidecar inherits the
   orchestrator environment, PATH included, by design: the Verify must run the
   project's own toolchain, so a host/PATH mismatch is a host failure.
   Missing legacy output requires evidence reconciliation, not a blind rerun.
   Any non-zero result stops this step; preserve its stderr and diagnose through
   the bundled forensics contract. Do not launch reviewers while project Verify
   is failing. Record the command failure in STATE.md and link its gap evidence.

   Read the final step's `result.final`. `reused: true` means FINAL.md already
   proves final scope: do not dispatch `review_final` or rewrite it. With
   `lane: views` the PR fix lane generated FINAL.md and every gap report as
   views of its baseline plus the delta review: dispatch no gap reviewer and
   no `review_final`, and go to step 5. With `lane: fallback` the lane could
   not inherit the baseline (its `reason` says why): run the ordinary final
   review below; the lane tasks are ordinary tasks and are reviewed as such.
   Views also fall back when the product changed after the delta review was
   recorded (a member rebase adoption, a new member base, or another landing).
   The helper has marked the round `fell-back`: when that final review blocks,
   write PATCH-FINDINGS.md from its gaps and take the ordinary patch route. The
   landed delta waves stay as history, and the repair goes in a standard wave
   after them. For a
   quick lane with one full wave, reuse requires a committed review explicitly
   covering final scope, every success criterion and required walkthrough,
   and unchanged product and approved contracts. The helper generates FINAL.md
   as a view of that proof. Multiple waves, deep/verify-only reviews, missing
   evidence, or changed inputs require fresh final review. Existing valid final
   evidence at the current HEAD is also reused on retry.

3a. **Pre-PR review** ([ADR 0010](https://github.com/drungrin/gsd-path/blob/main/docs/adr/0010-pre-pr-external-review.md)).
   After step 3 passes the project Verify, and before any reviewer dispatch,
   run `python3 <absolute pre_pr.py> status --repo <root>` from this skill's
   bundled scripts. Add `--no-tools` when the session lacks the
   `mcp__revisor__revisar_branch` tool. The helper owns the journal,
   publication, branch retirement, the cap, and the hand-off; never
   reconstruct them in shell calls. Its result:
   - `closed`: continue with step 4, and report the returned reason once in
     the outcome.
   - `cap-reached`: ask the owner whether to close and continue to final review
     (recommended), with `close --reason <text> --owner-ruling <file>`, or to
     run one more round, with `publish --owner-ruling <file>`.
   - `pending`: resume at the stage it names, below. Without the MCP tools,
     stop and tell the owner. Never close a round whose captured findings lack
     a ruling and answers, unless the owner rules it.
   - `due`: run one round.
     1. **Objective (first round only).** For each target, write the PR title
        (a Conventional Commit), problem, and scope in the editorial language,
        from INTENT.md. Ground a member's scope in its own diff, and follow the
        identifier rules of archive step 4. Save
        `{"targets": {<target>: {"title", "problem", "scope"}}}` outside
        `.project/` and pass it to `publish --objective <file>`. Later rounds
        reuse it.
     2. **Request.** `publish` returns one request per target. For each,
        call `mcp__revisor__revisar_branch` with `repo`, `branch`, `base`,
        `objetivo`, and `branch_do_pr` exactly as returned. Then run `record
        --target <t> --execution <execucao_id> --head <head_sha>`. When a call's
        result is lost, request again and record the new id: a new request
        cancels the unfinished one.
     3. **Wait.** Use the host's own wait mechanism (a background timer or
        monitor, minutes apart), never a busy loop, and call `situacao` until
        `terminou` is true. Save the result and run `ended --target <t>
        --status-file <file>`; it retires the published branch. On a failure
        (`falhou`, `cancelada`, quota, or a tool error), ask the owner whether
        to close and continue (recommended) or to retry with `publish`. To
        drop an attempt that never got an execution, run `retire --target <t>
        --abandon`.
     4. **Capture.** For `concluida`, save the `achados` result and run
        `capture --target <t> --findings <file>`.
     5. **Ruling.** A finding is not an order. Read each captured finding
        against the code at the target's reviewed commit, and propose one
        decision with a reason grounded in the intent:
        - `corrijo`, with a group and a fix direction;
        - `contesto`, with a reason that cites `path:line` evidence existing
          at that commit;
        - `follow-up`, with a `risk` class: `security`, `data-loss`,
          `correctness`, `operations`, `docs`, or `other`.

        Ask the owner one question per round with the table, and recommend
        your proposal. A round without findings asks nothing. Write
        `{"verbatim": "<owner answer>", "findings": [{"target", "id",
        "decision", "reason", "fix_direction"?, "risk"?}]}` outside
        `.project/` and run `rule --ruling <file>`. It refuses a missing
        decision, a contestation without existing evidence, and a hand-off
        that the patch gate would refuse.
     6. **Answers.** Send every decision through `mcp__revisor__responder`, one
        call per execution, with the reason as `motivo`. Save `{"<target>":
        <responder result>}` and run `finish --responses <file>`. It writes
        `.project/review/pre-pr-<n>.md`.
        - With a `corrijo`, it also writes PATCH-FINDINGS.md, removes the
          uncommitted FINAL.md and gap reports that step 3 wrote at this HEAD,
          and sets `ship/blocked`. Present the blocked outcome, link the
          report, and return to the router, which opens plan patch mode (the
          ordinary patch route).
        - Without one, it closes the sequence. Continue with step 4.

   After the patch wave is built, ship starts again at step 1, and
   `prepare-final` proves the landing, member mergeability, and project Verify
   at the new HEAD. Then `status` decides whether a confirmation round is due.
   A patch that comes from final review never reopens the pre-PR. The `final`
   check of step 5 and the archive transaction refuse while the sequence is
   open. A leftover `pre-pr/...` branch never blocks integration. Delete one
   that no journal records only with `retire --adopt <sha> --owner-ruling
   <file>`.

4. For each numbered risk other than project Verify without a reusable output,
   dispatch one reviewer through the shared capacity-aware contract at the
   exact reviewed HEAD. Use logical task name `review_gap_<number>` and assign only
   `.project/review/final-gap-N.md`. Before each dispatch, create its distinct
   sidecar with `python3 <absolute isolation.py> isolate-verify --repo
   <absolute primary> --base <HEAD> --name review-gap-<number>` and supply the
   returned path. When `.project/review/deferred-gaps.json` records an owner
   deferral whose `risk` is this gap's risk, the brief quotes that deferral's
   id, risk, Found, Fix direction and ruling, and the
   [gap-review template](templates/gap-review.md) rule for `Deferred finding:`.
   Review commands and staged outputs run only there, never in the primary
   worktree. For native Claude reviewers, use the host's final-message
   publication contract and `isolation.py stage-review` to stage the exact
   completed report before the normal gates and collection. Do not redispatch
   a completed review just to request a report file. For every returned artifact, substitute its returned worktree,
   branch, and assigned `.project/review/...` path into `python3 <absolute isolation.py> collect-artifact --repo <primary>
   --source <worktree> --base <HEAD> --branch <branch> --source-path <assigned path>
   --destination-path <assigned path>`. If replacing an admitted stale output,
   include `--expected-destination <its recorded SHA-256>`. Require returned
   fields to match, then run `python3 <absolute isolation.py> retire --repo
   <primary> --worktree <worktree> --branch <branch>`. The helper must observe only
   the assigned artifact in each sidecar. Model-written copies into the
   primary do not count as collection.
   After every gap artifact is present, reuse a valid FINAL.md admitted by
   step 3 or create a fresh sidecar with `isolate-verify --name review-final`
   and dispatch the integration reviewer under logical task name
   `review_final`, assigning only
   `.project/review/FINAL.md`. Its complete brief includes the project Verify
   evidence from the ledger or the member milestone's gap output, every
   collected gap verdict and every recorded owner deferral bound to one, so
   Overall verdict is consistent with them, and
   PLAN.md's `## Surface contract` when INTENT.md
   names surfaces — that reviewer performs each Walkthrough and records the
   surface and what it showed on every criterion the contract lists. Collect FINAL.md and retire its sidecar through the
   same helper flow.
5. Only after `final-gap-1.md` and every dispatched reviewer artifact have
   been collected and all review sidecars retired, validate every artifact.
   Every success criterion is `met`, `not-met`, or
   `unverifiable` with checked evidence; every gap is `pass` or `blocked` with
   checked evidence. Every output must record the same exact full reviewed
   HEAD, and each numbered gap heading and Risk value must match its dispatch
   risk. Run
   `python3 <absolute check_handoffs.py> final --repo <absolute repo root>`
   before any archive question: FINAL.md needs one `### SCn — ...` block per
   INTENT success criterion, `Overall verdict: pass` requires every
   verdict `met` with a non-`none` Check or Reference and every gap `pass` or
   bound to a recorded owner deferral (step 6a), and every criterion
   listed in PLAN.md's Surface contract requires a matching `Surface` field
   and a non-`none` Check. A non-zero exit is
   `ship/blocked`; never rerun project Verify to repair the evidence (a
   host-caused command failure uses the `prepare-final --rerun` route above).
6. Redispatch one complete corrected brief for a missing or invalid reviewer
   artifact under the same logical task name, following the runtime dispatch
   contract. Before dispatch, record the invalid destination's exact SHA-256.
   Give the retry a fresh verify sidecar, collect its corrected artifact with
   the same `collect-artifact` command plus
   `--expected-destination <recorded SHA-256>`, retire the sidecar, and rerun
   the final handoff gate. If it remains invalid, set `ship/blocked` with
   the exact contract failure and a `NEEDS-USER` dispatch-failure entry. Present
   **Outcome** with the invalid output, **Review** linking that output or
   STATE.md when it is missing, and **Next** naming the required correction;
   then stop and do not invent a patch finding. A `not-met`,
   `unverifiable`, or blocked gap with valid evidence that no recorded owner
   deferral binds sets `ship/blocked`,
   writes `.project/review/PATCH-FINDINGS.md` from the patch-findings template,
   copying the full `Risk: ...` line into each gap finding's Locator, its
   `Found` field into Evidence, and its `Fix direction` field verbatim. For a
   `FINAL.md` finding, use its `SC<n>` id as Locator and copy its `Finding` and
   `Fix direction` fields verbatim. The patch validator requires these source
   field values to match exactly; do not shorten or paraphrase them. Run
   `python3 <absolute check_handoffs.py> patch --repo <absolute repo
   root>`. Present the blocked outcome, link the resolved absolute
   PATCH-FINDINGS.md path, and state that patch planning is next. The manifest
   contains exactly those FINAL.md and gap rows. When routed by an active
   `$gsd-path`, return control so its bundled plan contract opens patch mode.
   When invoked directly, stop and tell the user to explicitly invoke
   `$gsd-path`, which routes those sources to plan patch mode; do not invoke an
   explicit-only sibling skill yourself. Ship never writes tasks or PLAN.md.
   The patch build commits this prior finding set with the approved patch
   artifacts before execution.
6a. **Owner deferral of a blocked gap finding.** When every criterion is
   `met` and a blocked gap's finding lies outside the approved contract, the
   owner may defer it instead of patching it. It is the owner's decision,
   never an agent's: ask it at `ship/active` after step 5, or at `ship/blocked`
   after step 6, with **Outcome**, **Review** linking the gap artifact, and the
   patch route as the alternative. A success criterion is never deferred (only
   `$gsd-path-define` changes one), and gap 1, the project Verify, is never
   deferred. Write the owner's answer outside `.project/` as
   `{"verbatim": "<the owner's words>", "gaps": [{"gap": <N>, "class":
   "<security|data-loss|correctness|operations|docs|other>", "accept_risk":
   false, "sha256": "<sha256sum of final-gap-N.md>"}]}`, listing at once every blocking gap that no
   recorded deferral already binds (a deferral must leave the final gate passing; otherwise take
   the patch route for all of them), and run
   `python3 <absolute archive_milestone.py> defer-gap --repo <root> --ruling
   <file>` from the pinned runtime. A `security` or `data-loss` finding needs
   the owner's explicit `accept_risk: true`. The helper refuses an empty
   ruling, a failing criterion, gap 1, a gap that does not block, another
   blocking gap left unbound, and a current PATCH-FINDINGS.md that lists
   another finding. It records each finding verbatim with its SHA-256 and the
   ruling in `.project/review/deferred-gaps.json` (journaled), rewrites only
   FINAL.md's derived `Overall verdict` line to `pass`, withdraws the
   PATCH-FINDINGS.md step 6 wrote for exactly these findings, and returns STATE
   to `ship/active` with a Log event. INTENT.md, PLAN.md, tasks and wave
   reviews stay untouched, so no wave loses its review evidence. A rerun
   finishes an interrupted deferral (the router blocks on it until then) and
   is a no-op afterward. At the same HEAD do not rerun step 3 or dispatch any
   reviewer: the deferral binds the exact gap artifact. Rerun
   `check_handoffs.py final` and continue at step 7. If HEAD or a member head
   moves later, the ordinary final review runs; a gap reviewer briefed with
   the deferral declares `Deferred finding: D###` only for the same defect, and
   anything else blocks as usual. The archive keeps the record (an archive
   undo returns it to `.project/review/`), its MANIFEST Notes list each
   deferral with the ruling, and the next milestone's define imports each one
   into the parking lot with `parking.py sync`; the intent approval refuses
   until it is parked and triaged. With `Decision lenses: enforced`, record the
   `defer` lenses before naming the recommendation; the helper refuses a new
   deferral without them. Each ruling row also carries `"sha256"`, the
   `sha256sum` of the gap file the owner was shown; a report that changed
   since is refused. A milestone with a deferred gap cannot open the PR fix
   lane; a PR change request takes `snapshot --record-only` and the ordinary
   route.
7. Only when every criterion is `met`, every gap passes or is bound to a
   recorded owner deferral, project Verify passes,
   and no required discussion follow-up is pending, answer the `ship` lenses
   from [decision lenses](references/decision-lenses.md) and record the
   `lenses` Log event, then keep STATE.md at `phase:
   ship`, `status: active`, append `final gate passed; shipping approval
   pending`. Present **Outcome** with the final verdict, **Review** linking the
   resolved absolute FINAL.md path and summarizing the gap artifacts, and
   **Next** asking whether to `Archive and ship (recommended)` or `Stop for
   review`. The recommendation is grounded in the passing gates and the
   `ship` lenses; a lens may change it. Begin the
   transaction below only after approval; declining leaves review active and
   makes no archive mutation. Do not mark or report `shipped` yet.

## Archive transaction

Resolve the declared runtime with `python3 -B
<project>/.gsd-path/status_runtime.py --repo <project> --runtime-path`; use
`archive_milestone.py` and `pipeline_state.py` from that verified directory for `prepare`,
`render-manifest`, `preflight`, `record-shipment`, `validate`, `integrate`, and
`validate-integrated`. Invoke them with `python3`; the files need not be
executable. Skill-bundle copies are not the guard's trust anchor, even when
byte-identical. The archive helper is the sole MANIFEST.md and integration writer.
The persisted `STATE.archive` field is the transaction identity.

1. Normally require STATE `ship/active`, the bound build branch, and no
   non-`.project` change. The sole crash-recovery exception is
   `shipped/done` with a concrete target that is absent from HEAD; this is an
   uncommitted transaction and resumes without rewinding STATE. On a fresh
   member transaction (STATE.archive still null), first rerun
   `python3 <absolute isolation.py> member-mergeability --repo <root>`. A
   default branch that moved into a `conflict` after final review blocks
   here the same way, before STATE.archive exists. On every
   initial run or retry, run:
   `python3 <absolute archive_milestone.py> prepare --repo <root> --slug <STATE.milestone>`.
   On a fresh transaction, `prepare` refuses a `review/FINAL.md` whose
   `Reviewed HEAD` differs from current HEAD, before persisting STATE.archive
   or creating archive directories. Regenerate the final review for the current
   commit before archiving; preflight and validation retain their own checks.
   The helper strict-loads STATE.md, requires its canonical `feature/milestone-00n`
   branch with `N >= 1` to equal the next collision-free archive sequence,
   rejects any `000-*` archive entry, and writes the exact
   `.project/archive/<NNN>-<slug>` path atomically to STATE.md before moving
   anything, and then moves the active milestone. On every retry run
   the same command; it reuses STATE.archive and never recomputes N.
2. The helper requires exactly one of each active or archived top-level
   artifact, permits active and archived `research/` together only for the
   byte-identical pending DOCS-AUDIT carry-forward set — every audit
   (`DOCS-AUDIT.md`, each `DOCS-AUDIT-<member>.md`, including a removed
   member's) with a `planned: no` ruling, copied whole under its own name —
   and recreates its parent before each atomic copy. Any other collision or
   missing artifact blocks.
   For a non-off PLAN review-panel policy it also requires exactly one plan
   resolution artifact: `review/PLAN-PANEL.md` for `ready`, or the exact
   helper JSON in `review/PLAN-PANEL.skipped.json` for `skipped`. Each full or
   deep wave cycle likewise requires exactly one merged `.panel.md` artifact
   or exact `.panel.skipped.json` receipt. Configuration alone never proves
   that a panel was ready or skipped.
3. Append milestone lessons to `.project/LESSONS.md` (create it when
   missing): one line per repeat-offender criterion across this milestone's
   wave reviews and one per escalation in the STATE.md log, formatted
   `- <NNN>-<slug> — <lesson>`. Skip the file entirely when there are none.
   When a PR fix lane round is recorded, first run `python3 <absolute
   pr_fix_lane.py> restore-lessons --repo <root>`: it re-appends, once, the
   lessons the round's archive undo dropped. Do not write them again by hand.
   LESSONS.md stays in the active root across milestones — it ships inside
   the ship commit but never archives — and the planner reads it. The same
   persistence applies to program artifacts when present: CHARTER.md,
   ROADMAP.md, and a top-level program SYNTHESIS.md ship in the commit but
   never archive, and program research in `.project/program/` stays active
   untouched.
   Then run `python3 <absolute archive_milestone.py> render-manifest --repo <root>`. The helper derives final verdicts, wave/task/cycle counts,
   carry-forward count (pending ruling rows summed over every carried audit),
   and the exact archive inventory, then atomically
   replaces MANIFEST.md through its deterministic same-directory temporary.
   Never render or edit the manifest directly. `prepare` removes that exact
   temporary after a crash. If the target exists in HEAD, `prepare` and
   `render-manifest` refuse mutation and the only valid action is `validate`.
4. Prepare **editorial publications** for the coordinator when it uses PR
   integration and for every locked member using PR integration, including
   user-opened Azure external-landing PRs. Resolve `scripts/pr_editorial.py`
   and `templates/pr-editorial.json` from this skill. Run `pr_editorial.py
   context --repo <root> --archive <STATE.archive> --member <name-or-coordinator>`.
   Read archived INTENT, MANIFEST, FINAL, recorded gap output, and the reviewed
   repository diff. `editorial_language` owns the prose language independently
   of the pipeline artifacts' language. Select it with `path_config.py set
   editorial_language <en-or-pt-BR> --repo <root>`; this presentation setting
   can change during active ship without unlocking product policy.

   Author complete JSON from the editorial template: a Conventional Commit
   title describing delivered behavior, and populated problem, changes,
   scope, validation, and risks/limitations sections in the selected language.
   Keep protocol identifiers in receipts/tags rather than using `integrate:`
   or a branch name as the PR title. The title scope names the affected
   area, never the milestone (`m001`). Include recorded commands/results and
   skips. The description must work for readers without coordinator access:
   say what each milestone, task, success criterion, edge case, requirement,
   pitfall or decision means instead of citing its pipeline identifier
   (`M002`, `T004`, `SC1`, `E5`, `REQ-07`, `P-04`). `prepare` refuses a
   milestone scope and any such identifier the pipeline record defines.
   Local or temporary evidence paths cannot be published. Reuse recorded
   evidence instead of executing commands again to write copy.
   When `context` returns a `pre_pr_objective`, repeat its title, problem, and
   scope verbatim: the PR review checks the promise that the pre-PR review
   checked. A difference, including a translation after an `editorial_language`
   change, needs `"objective_change": "<reason>"` in the authored JSON, and
   `prepare` records it.

   For Azure, inspect actual work items referenced by approved intent and
   select only the items delivered by this repository. Each `work_items`
   entry has `id`, `disposition` (`complete`, `partial`, `obsolete`), `summary`,
   and acceptance `evidence`. Partial items also have `remaining`; obsolete
   items require `reason`. Judge full acceptance, not just matching titles.
   Set `target_state` when the process has multiple Completed/Removed states.
   Physical deletion is never part of this workflow.

   Run `pr_editorial.py prepare --repo <root> --archive <STATE.archive>
   --member <name-or-coordinator> --reviewed-head <reviewed-SHA> --input
   <authored-JSON>`. It binds copy and Azure acceptance snapshots to the
   recorded evidence and writes `.project/publications/<archive>/<name>.json`
   outside the immutable archive. This artifact ships with project metadata
   and is immutable once committed. The runtime publishes the copy and native
   Azure links, preserving substantive human edits on retries. Missing or
   stale editorial input blocks publication.

   Then run `python3 <absolute archive_milestone.py> preflight --repo <root>` while
   STATE is `ship/active`, or while it is `shipped/done` in the uncommitted
   crash window above. It validates Git root/branch, current target absence from
   HEAD, immutable older archives, canonical real files, exact active-root
   allowlist and carry-forward, reviewed revision, manifest metadata and
   criteria against FINAL.md, exact ordered PLAN wave task/title rows with
   non-placeholder evidence for every task and owned success criterion, actual
   cycle counts, completed Notes, and the exact file inventory. Canonical
   `wave-N.cycleC.repair-T###.json` receipts are auxiliary evidence, not review
   verdicts; their payload identity must match their filename. Same-wave repair
   tasks enter review coverage only after their receipt's source cycle, and a
   later review cycle is required. Concrete evidence may contain generic types
   such as `Result<T>` or comparisons. Markdown code spans with matching
   backtick delimiters may contain placeholder-shaped quoted evidence, such
   as `Queues unavailable: <stored reason>`. A whole value containing only
   `<record observation>` remains invalid, even inside a code span; unquoted
   template placeholders also remain invalid.
   Immediately
   before this command, recheck for an active
   `discuss/` copy created after prepare; if present, rerun `prepare`, regenerate
   MANIFEST.md by rerunning `render-manifest`, and only then preflight. Do not
   commit when it fails. A failure over a missing or non-canonical review
   artifact is never repaired by writing, splitting, or renaming a review
   file after the fact; report it and let the user rule — a new review cycle
   at the current HEAD is the only artifact-producing remedy. The archive helper independently binds every FINAL.md
   `SCn` heading id and normalized text to the archived INTENT.md; a renamed or
   easier criterion blocks even if the earlier handoff gate was bypassed.
   For a multi-repo milestone (the archive holds `build/members.json`), run
   `python3 <absolute archive_milestone.py> close-members --repo <root>`
   after preflight passes and before recording shipment. It closes each
   locked member in lock order in that member's integration mode and
   journals each one. Each member closes onto the default branch that
   MEMBERS.md records for it (`main` when its section has no
   `Default branch`); when the command reports
   `remote default must be <recorded>`, stop and report it. When it returns
   `awaiting-merge`, report the member PR
   link, stop, and rerun the same command after the user merges it; never
   merge a member PR yourself. When the user reports that the reviewer
   requested changes on that PR, follow [PR fix lane](#pr-fix-lane) below;
   its steps 1, 2 and 5 also apply when the lane does not, so every round
   answers and resolves the PR conversations. After an actual user merge, the runtime first
   validates source, landing, ancestry, and published proof tags. Only then
   does it apply the publication's Azure work-item plan: complete accepted
   delivery, keep partial items open with remaining work, or mark justified
   obsolete items Removed. It posts one project-language delivery comment
   with PR, landing commit and acceptance evidence. Revision checks preserve
   concurrent edits; service history prevents duplicate comments after a crash.
   `work-items-pending` means integration was proven but Boards synchronization
   needs retry: report its reason and resume `close-members`, without rerunning
   project Verify or merging again. Never substitute a chat acknowledgement
   for the actual Azure merge proof. When it returns `integrated`, keep its `body`
   for the ship commit below. When it refuses with
   `member reviewed HEAD reached <default> outside Path`, the member's work
   was already published past its reviewed HEAD by an earlier user-approved
   step: present the member, its reviewed HEAD, and the live default-branch
   tip, and ask the user whether to adopt that landing. Only on an explicit
   user approval rerun the same command with
   `--adopt-landed-member <member>=<live tip SHA>`; the helper then publishes
   the bound branch and an `adopted-landing` milestone tag at that tip and
   makes no merge. A mismatched or stale SHA is refused, and a later rerun
   validates the adoption without the flag. A pull-request member gets the
   same refusal when its reviewed HEAD reached the default branch through a
   pull request from another branch (for example an owner-approved smoke PR);
   the approved adoption opens no PR, since a PR with no difference cannot
   exist. An open PR from the member's bound branch blocks the adoption.
5. Only after preflight passes, record shipment through the journaled helper;
   for a program it atomically replaces both ROADMAP.md and STATE.md, setting
   the current entry to `Status: shipped` with the exact `Archive:` pointer:

   ```bash
   python3 <absolute pipeline_state.py> record-shipment --repo <root> --archive <STATE.archive> --event "archive preflight passed; shipment recorded"
   ```

   Require the returned state to be `shipped/done` with the unchanged branch
   and archive. When this was the last pending roadmap entry, use the event
   `archive preflight passed; shipment recorded; program complete` instead.
   When CHARTER.md and ROADMAP.md are both absent, this same command preserves
   the single-milestone flow and updates STATE.md only.
   Retry this exact command after interruption; it resumes its journal and is
   idempotent after completion. Stage only
   `.project/` paths, inspect the staged path list against the transaction and
   create the ship phase's one commit with exact subject
   `ship: M00N — <milestone-slug>`. For a single-repo milestone, its body has
   exactly two consecutive lines,
   `Archive: .project/archive/<NNN>-<slug>` then
   `Reviewed-HEAD: <reviewed SHA>`, with no comment lines or blank line between them.
   A multi-repo milestone's body is exactly the `body` that `close-members`
   returned: those two lines, then one `Member-Reviewed-HEAD:` and one
   `Member:` line per member.
   Write the subject, a blank line, and the body lines to a message file,
   then use `git commit -F <message-file>`. M00N and NNN come from STATE.archive.
   There is no untracked-project exception and no product or older-archive
   path may enter this commit.
6. Immediately run `python3 <absolute archive_milestone.py> validate --repo <root>`. It requires the committed shipped state, exact archive and
   manifest, valid carry-forward, no active milestone artifacts, a clean
   worktree, exactly one current-milestone commit with the canonical ship
   subject and body in first-parent history, only `.project/` paths in that
   commit, and bound-worktree HEAD exactly equal to that ship commit. Any
   later product or `.project/` commit blocks validation. A passing validate completes the
   archive transaction; record its returned archive path and full commit
   SHA, and link the archived MANIFEST.md as the final review surface. The
   milestone is not shipped until integration below passes.
7. Integrate only after the postcommit `validate` passes, with the recorded
   ship commit and exact reviewed HEAD unchanged. Run `python3 <absolute archive_milestone.py> integrate --repo <root> --slug <STATE.milestone>`.
   This helper validates the ship commit, fetches origin, requires the remote
   default to equal STATE `default_branch` (`main` when the field is absent),
   and follows the locked `STATE.integration` mode. `main` and `origin/main`
   below mean that recorded branch:

   - `direct` owns the resumable merge transaction. It creates the canonical
     named integration worktree, performs the hook-verified `--no-ff` merge,
     refuses to resolve conflicts, creates the annotated milestone tag, pushes
     main then the bound branch then the tag, and removes its worktree and
     branch. Before publishing the bound branch it reads the live origin ref:
     absence is created with an absent-ref lease, the exact ship commit is an
     idempotent success, an owner-adopted rebased milestone (archived
     `build/rebase-adoption.json`) may advance the ref from the adopted head
     to its immediate, canonical `.project/`-only ship child under an exact-SHA
     lease after the helper proves the clean ship state, receipt, and archived
     tasks, and a strict ancestor of the ship commit — a build task may have
     legitimately pushed the bound branch as a deploy pin (#464) — is adopted
     only after the user approves, by rerunning with
     `integrate --adopt-published-bound <live 40-hex SHA>`; the helper requires
     the SHA to equal the live tip exactly and fast-forwards under the same
     exact lease, and direct integration only. Every other value blocks. If
     origin/main advances
     after the local merge but rejects the push, a retry may discard and
     rebuild only the unpublished canonical merge and tag under the helper's
     existing recovery checks.
   - `pull-request` uses `gh` for GitHub.com, or `az` with the `azure-devops`
     extension for Azure DevOps Services. Require authentication for the
     matching provider. The helper selects it from the configured origin,
     including Azure SSH URLs and encoded project names; never substitute
     GitHub commands for Azure. It publishes the exact ship commit, reuses only the
     single PR from origin's bound branch at that commit or creates one with
     the prepared Conventional Commit title and editorial description in the
     project's language, without attribution or tool credits.
     Any competing PR to `main` at the ship commit blocks. While the eligible
     PR is open, the helper returns `status: awaiting-merge`. Present
     **Outcome**, link
     the returned PR as **Review**, and state in **Next** that the user must
     complete it with GitHub's merge-commit or squash method, or Azure's
     **Merge (no fast-forward)** or **Squash commit**, as permitted by branch
     policy. The existing proven GitHub rebase path below applies only to
     coordinator PRs, not general member rebase. Azure rebase is refused.
     Stop this ship invocation; Path never enables auto-merge or auto-complete,
     uses a merge queue, bypasses policy, or completes the PR. A later
     `work-items-pending` result retains the integration proof and blocks
     completion until the approved work-item synchronization succeeds; retry
     integration without rerunning reviews or tests.
     On a GitHub origin, while awaiting-merge, a red required forge check may instead be rolled
     back before anything is merged or tagged (#457): when the user rules the
     failing check must be fixed rather than merged, run
     `python3 <absolute archive_milestone.py> abandon-integration --repo <root> --slug <STATE.milestone> --finding "<one verbatim line of the failing check output>"`.
     The helper first proves the milestone is still safely reversible — the
     PR exists, is open and unmerged with its head still the ship commit, no
     `milestone/<NNN>-<slug>` tag exists on origin, the published bound
     branch is still exactly at the ship commit, and the ship commit is not
     on the remote default — then it journals the transaction, closes the PR
     without merging, deletes the published bound branch, rewinds the local
     bound branch to the reviewed pre-ship commit, restores the archived
     milestone to its active `.project/` paths, and moves STATE
     `shipped/done` to `ship/blocked` with event `published integration
     abandoned` (STATE.archive nulled so the milestone re-ships cleanly). It
     writes `.project/review/final-gap-N.md` (Gap verdict: blocked) and
     `.project/review/PATCH-FINDINGS.md` from the `--finding` text, leaving
     the rollback uncommitted for the patch-plan checkpoint exactly like
     final-review outputs. The router then routes `ship/blocked` to plan
     patch mode through the existing PATCH-FINDINGS path: fix the failing
     check, re-run the final gate, and re-ship the milestone. An Azure origin has no
     abandon-integration path; the helper refuses it. A merged PR, an
     existing milestone tag, a moved PR head, a moved bound branch, a ship
     commit already on the remote default, or a published ref that vanished
     while the pull request is still open blocks with no mutation, as does a
     `PATCH-FINDINGS.md` this transaction did not write, wherever it sits in
     the archived or restored review (an earlier cycle's file or a human
     revision): resolve that file before rerunning. On rerun after
     the user merges it, the helper requires the PR head to remain
     the ship commit and its landing to be on `origin/main` first-parent
     history as either a two-parent merge with that ship commit as second
     parent or a proven squash below. GitHub coordinator PRs also accept the
     existing rebase proof: the last of a first-parent run of single-parent
     commits whose `git patch-id --stable` values match, in order, the
     non-merge commits from the landing to the ship commit (with equal trees
     when `main` did not move). It then writes and pushes the annotated
     milestone tag containing the PR URL, ship SHA, and landing SHA. A
     milestone that was rebase-merged before this support existed recovers by
     rerunning ship. A closed unmerged PR, merge queue, moved head, duplicate
     PR, or unsupported origin blocks. GitHub and Azure squash proofs bind
     the exact human-completed PR, reviewed source, and landing. Azure must
     also identify the closing user, exact target, and supported completion
     `mergeStrategy`. A squash must have the proven target as its only parent
     and exactly the tree produced by merging the reviewed source into that
     target. Unlike Azure, GitHub
     exposes no completion `mergeStrategy`: a one-parent landing is only a
     candidate, not proof of squash. Content and provenance decide acceptance;
     an observationally equivalent one-commit rebase cannot be strictly
     distinguished and does not grant general member rebase support. Members
     reject proven multi-commit replay shapes even when the squash tree matches.
     Unavailable replay evidence blocks before publishing either tag; it is not
     a mismatch that authorizes fallback to another integration proof.
     Verification requires Git 2.38+ and uses a disposable object store without
     modifying repository objects, index, or worktree. Concurrent clean changes
     are retained; conflicts or unreviewed resolutions block. Before publishing
     the landing tag, publish the annotated `milestone-source/<NNN>-<slug>` tag
     at the original ship commit. The landing tag records `Source-Tag` as well
     as PR, ship, and landing. Validate both published tags on every retry;
     never accept an overwritten or missing source tag. Member PRs use the same
     proof with `milestone-source/<project>-<archive>`. This preserves original
     evidence through branch retirement, garbage collection, and fresh clones.
     Azure cannot use GitHub's rebase exception. The remote bound branch may be
     absent after a valid merge because the provider may auto-delete it.
   - `external-landing` on Azure DevOps Services preserves the user's manual
     PR workflow while using `az` for provenance. Publish the bound ship and
     discover the unique PR from that branch to the recorded default. If none
     exists, return `awaiting-merge` with the repository, branch, base, and
     supported `merge_methods`; ask the user to open the PR. Never create or
     merge it. An existing open PR returns its URL. The user completes it with
     Merge or Squash according to policy; use the same provenance, exact-tree,
     source-retention, and publication checks above. Its landing tag keeps
     `Mode: external-landing` and adds `Pull-Request` plus `Source-Tag` for a
     squash. No state-mode change or canonical merge message is required.
     Existing completed Git-only external proofs keep their original contract.
   - `external-landing` for other origins is for a forge where Path cannot open the review
     itself, such as GitLab, Gitea, or GitHub Enterprise Server. It needs no
     forge CLI. The helper publishes the bound branch at the exact ship commit,
     never pushes `main`, and returns `status: awaiting-merge` with `branch`,
     `merge_subject`, and `merge_body`. Present **Outcome**, and state in
     **Next** that the user must open a merge request from `branch` to `main`
     in their own forge and merge it with a merge commit. The merge commit
     message must be exactly `merge_subject`, a blank line, then `merge_body`;
     show both values verbatim in a code block. Stop this ship invocation;
     Path never opens or merges the request. The forge may delete the source
     branch after the merge. On rerun after the merge, the helper requires exactly
     one commit with that subject on `origin/main` first-parent history, that
     exact body, and two parents with the ship commit as second parent. It
     then writes and pushes the annotated milestone tag containing the ship
     SHA and landing SHA. A squash, rebase, fast-forward, or different merge
     message blocks.

   A passing run returns the same proof exposed by `validate-integrated`.
   A non-zero result blocks; rerun the exact `integrate` command to resume a
   safe partial transaction instead of repairing refs or Git state manually.
   An integration conflict is not a safe retry: the helper aborts the merge
   and leaves the closed milestone branch unchanged. Invoke
   `$gsd-path-forensics` and obtain a user-approved recovery plan before
   continuing. Never merge into or re-ship the closed branch.
   For a later validation recheck with origin network access, run
   `python3 <absolute archive_milestone.py> validate-integrated --repo <root> --slug <STATE.milestone>`.
   All integration modes refresh the remote-default and mirrored milestone-tag
   refs when an `origin` remote exists. Without that remote, validation resolves
   the existing remote-default refs locally, preserving offline direct-mode
   fixtures. PR mode also revalidates the PR identity, state, merge provenance,
   and live branch and tag publication.
   Report shipped only when the integration result passes.
   Leave the primary worktree and STATE.branch on the shipped
   `feature/milestone-00n` at the ship commit. The router owns the later handoff to a
   new milestone branch after this gate.
8. If a crash occurs before STATE's atomic rename, discard only the exact
   deterministic state temp through `prepare`. If it occurs after STATE becomes
   `shipped/done` but before commit, run `prepare` and `preflight` under the
   explicit uncommitted exception, then create the one ship commit. Resume the
   named transaction even when active final-review inputs have moved. If the
   target exists in HEAD, validate it rather than running `prepare` or creating
   another commit. Any inconsistent committed transaction blocks; never
   mutate a committed archive.
   The fourth crash window is integration. Its transaction id is the ship
   commit, and partial merge, tag, push, and cleanup states are resumed only by
   rerunning `integrate`; it reuses NNN from STATE.archive. While integration
   is pending, never report shipped or start the next milestone; route back to
   ship. An awaiting-merge milestone whose required forge checks fail may
   instead be rolled back through `abandon-integration` above; its journal
   makes every rollback step idempotent, so rerun the exact command to resume.

## Published validation recovery

Use this recovery only when STATE is `shipped/done`, the archive and ship
commit are already published, and `validate-integrated` is blocked by a defect
fixed in a newer trusted GSD Path checkout. Never run `prepare`,
`render-manifest`, `preflight`, `record-shipment`, or `integrate`, and never
edit the committed archive, STATE.md, Git history, or published refs and tags.
Only the validation checkout's local refs may be refreshed by the commands below.
Run this recovery setup from a separate checkout, outside the closed primary
worktree's guard.

1. Create separate disposable trust and validation checkouts from the same
   published origin and its default branch (checking out `STATE.branch` when
   it still exists; a rebase-merged pull request may have deleted it). This
   separation is required because an explicit runtime upgrade changes the
   trust checkout's declaration and launcher, while archive validation
   requires a clean checkout. Never use the primary worktree for either role.
   A rebase-merged milestone additionally needs the original ship commits to
   resolve — use a checkout that fetched and retained them (the primary
   always does; a clone that never fetched the bound branch does not), and a
   checkout whose originals were collected cannot carry a full validation.
2. From the trusted fixed GSD Path checkout, preview and then explicitly upgrade only the
   disposable trust checkout's managed trust anchor:

   ```bash
   node <trusted-gsd-path>/scripts/install.mjs --runtime-upgrade --dry-run --project <trust-root>
   node <trusted-gsd-path>/scripts/install.mjs --runtime-upgrade --project <trust-root>
   ```

   Confirm that the preview identifies the intended fixed version and digest.
   Upgrade changes only the disposable trust project's declaration and compatible
   launcher. For a legacy trust checkout with no declaration, use the explicit
   `--runtime-migrate` preview and migration first. Resolve the upgraded runtime:

   ```bash
   python3 -B <trust-root>/.gsd-path/status_runtime.py --repo <trust-root> --runtime-path
   ```

   Use the returned absolute directory as `<verified-runtime>` below. Stop on any
   error; do not substitute the validation checkout's older selected runtime.
3. Use only this verified upgraded runtime to refresh publication
   refs in the clean validation checkout and validate its integrated milestone:

   ```bash
   python3 -B <verified-runtime>/archive_milestone.py refresh-origin --repo <validation-root>
   python3 -B <verified-runtime>/archive_milestone.py validate-integrated --repo <validation-root> --slug <STATE.milestone>
   ```

   When the validation checkout is on the default branch after the milestone
   closed (the bound branch is gone), pass `--historical`; a rebase-merged
   landing is then accepted only through the milestone tag's Ship/Landing
   pair plus a re-proven rebase replay.

4. A pass restores the normal shipped handoff without another commit or
   publication action. Remove only the disposable checkouts. A failure is a
   new validation finding: report it with the primary worktree's archived
   MANIFEST.md and stop. Never repair an already-committed archive to satisfy
   a newer validator.

Legacy ship and integration subjects may be ignored only while scanning older
milestones. They never satisfy the current milestone transaction. Current
validation requires exactly one canonical ship commit. Direct integration
also requires the canonical integration subject and body; PR integration uses
the exact PR metadata, annotated tag metadata, and merge topology instead.

## Rules

- Judge written expectations only: INTENT.md criteria in final mode, walked
  through PLAN.md's Surface contract for every criterion covering a surface.
- Require criterion, observed result, exact file or command evidence, and fix
  direction for every failure.
- Warn on ambiguity, but do not invent stronger requirements.
- Never count `unverifiable`, an unreviewed risk, or an unvalidated archive as
  shipped.
- Never merge or back-merge into the bound branch; ship's integration is its
  only path to the default branch. Never enter the default checkout; its
  local default branch ref may lag origin.

## PR fix lane

An opt-in route for a change request on an open member pull request
([ADR 0006](https://github.com/drungrin/gsd-path/blob/main/docs/adr/0006-pr-review-fix-lane.md)).
It keeps the milestone's frame (archive undo, archive transaction, pending-close
rebind and exact-lease publication) and replaces the second complete final
review with one delta wave. The bundled `scripts/pr_fix_lane.py` owns every
step; do not reconstruct them in shell calls.

1. With STATE `ship/active`, a prepared archive and the member PR still open,
   run `python3 <absolute pr_fix_lane.py> snapshot --repo <root>`. A refusal
   names why the lane does not apply (setting `pr_fix_lane` off, a forge
   other than GitHub or Azure DevOps, single-repo integration, no active
   change request, a moved PR head, three rounds already). On Azure a change
   request is a reviewer's current vote of -5 or -10, and each item is an open
   PR thread (`T<thread id>`). For a GitHub or Azure member PR, then run the
   same command with `--record-only`: it records the items without entering the lane, so the
   ordinary route can still answer the conversations. Then use the ordinary
   route: undo the uncommitted archive with `$gsd-path-undo` and rerun final
   review. A success writes the baseline capsule and returns the review
   items; nothing in `.project/` changes. With no change request,
   `--record-only` also captures the unanswered inline comments of an
   approval or comment review on the published head: rule them (usually
   `follow-up`) and answer them with `threads` on that same head.
2. Read every item against the code at the PR head, and propose one class
   per item: `fix` (local: no change to a success criterion, interface
   contract, or design decision), `follow-up` (left for a later milestone;
   never for an item that shows a recorded criterion or gap failing), or
   `redesign`. Group the `fix` items into tasks. Ask one question with the
   classes, the selection and the grouping, recommending your proposal.
   Any selected `redesign` means the ordinary route for this round.
3. Write the answer to a file outside `.project/` as
   `{"verbatim": "<the owner's answer>", "items": [{"id", "class", "group",
   "title", "fix_direction"}]}` (title, group and fix_direction only for
   `fix`; `follow-up` items carry a `note` with the reason and a `risk`
   class for the parking lot — `security`, `data-loss`, `correctness`,
   `operations`, `docs`, or `other` — and a record-only
   round may also mark items `redesign` with their fix_direction). For a
   record-only round, run `python3 <absolute pr_fix_lane.py> rule --repo
   <root> --ruling <file>` and continue with the ordinary route. Otherwise
   run `python3 <absolute pr_fix_lane.py> start --repo <root>
   --ruling <file>`. It records the ruling, undoes the archive, writes
   `.project/review/pr-review-<n>.md` and PATCH-FINDINGS.md, and sets
   `ship/blocked`. The STATE.md Log lines the undo drops are kept verbatim in
   `.project/review/pr-fix-continuation-<n>.md`, and the lane event names it;
   do not re-record them. Route to plan patch mode; the plan contract writes
   the lane wave without a planner, then `python3 <absolute pr_fix_lane.py>
   bind --repo <root>` records the round membership before the approval.
4. After build, final review step 3 returns `lane: views` or `lane: fallback`
   as described above. The archive transaction and `close-members` run as
   usual and publish the lane landings onto the same PR. A round opened by an
   earlier runtime has no membership: the plan gate refuses it and names
   `python3 <absolute pr_fix_lane.py> fall-back --repo <root> --reason <why>`;
   run it once, then take the ordinary patch route, moving any unfinished
   lane task to a standard wave.
5. After `close-members` returns `awaiting-merge` with the new head, run
   `python3 <absolute pr_fix_lane.py> threads --repo <root>` once, in the lane
   and in a record-only round. It posts one COMMENT review that lists every
   item with its disposition. Inside that review it replies to each inline
   item: a `fix` cites the new head and is resolved; a `follow-up` gives the
   owner's reason and stays open. On Azure it replies inside each item's
   thread, sets a `fix` thread to `fixed`, and posts the list as one general
   thread created `closed`. The next milestone's define imports each
   `follow-up` into `.project/PARKING.md` with `parking.py sync`, where it must
   be planned, scheduled, or dropped. A rerun posts nothing twice and replaces a
   pending review a crash left behind. Report the PR link and stop for the
   reviewer, who checks the resolved conversations and reopens any that are
   not fixed.
6. Before `record-shipment`, run `python3 <absolute pr_fix_lane.py>
   ship-check --repo <root>`. A still-active change request blocks: report it
   and stop. A captured round whose items were never ruled also blocks: rule
   and answer them first. Only an explicit owner ruling overrides it, passed as
   `--override <file>` holding `{"head", "reviews", "verbatim"}` for the
   published head and the exact outstanding review ids (on Azure, the
   reviewer identity ids that `snapshot` recorded); record that ruling
   in the Log.

