# Return a blocked build to its contract owner

Use this contract only for an active milestone at `build/blocked`: a documented
structural plan defect, or an explicit user ruling that changes approved intent.
It also covers an unapproved plan at `plan/active` or `plan/blocked` whose
finding or user ruling changes approved intent (see Plan: checkpoint and
return to Define). It does not reopen ship, archived milestones, or lookahead.
Build owns entry from a blocked build; Plan owns entry before approval; Define
owns intent corrections; Plan owns the replacement task inventory and approval.
Routing remains a caller handoff under AGENTS.md.

## Build: checkpoint and enter

1. Before asking the owner to enter recovery, answer the `recovery` lenses
   from [decision lenses](decision-lenses.md) and record the `lenses` Log
   event; state the recovery cost (an INTENT.md change sends every wave back
   to review). Record the finding or verbatim user ruling in STATE through
   its helper.
   Stop dispatch. Use the normal recovery and retirement procedures until
   every task is either unstarted `pending` with null dispatch metadata or
   proven `done`. Preserve owned uncommitted work before any retirement.
   Settle reviewers and their sidecars too. Dispatch records must have no pending
   cleanup; records with reviewer `worktree` and `branch` ownership must also
   record `cleanup_complete`. A `blocked` or `collected` outcome alone does not
   prove retirement. Records that never owned a reviewer sidecar do not require
   that retirement receipt. Use the existing dispatch retirement procedures;
   recovery does not retire sidecars itself. Never infer that a timed-out child
   stopped. Checkpoint the blocked state and artifacts using the Build
   bookkeeping contract; the primary must be clean.
2. Run `pipeline_state.py transition` with the complete current state expected,
   `--set-status active`, and the matching target and event:

   | Cause | Target | Exact event |
   | --- | --- | --- |
   | User changes a criterion, constraint, or veto | `--set-phase define` | `build intent corrections requested` |
   | Task inventory, dependency, or wave repair | `--set-phase plan` | `build plan repair requested` |

   The helper records the committed recovery base in STATE atomically. Do not
   author or edit that record. Milestone, branch, integration settings, and
   landed task contracts remain fixed throughout recovery.
3. Return to the router or name the selected explicit skill. The route names
   `corrections` for Define and `build-repair` for Plan. Other blocked-build
   failures continue through ordinary Build recovery.

## Plan: checkpoint and return to Define

Use this before plan approval, when a planner finding, gate, panel, or user
ruling shows that an INTENT.md criterion, constraint, or veto must change.
Plan cannot waive a criterion, and a Build-time ruling cannot either; approving
a plan that is known to fail a criterion only defers the same correction to a
blocked build, where every reviewed wave pays for it. Correct it now.

1. Record the finding, the user ruling verbatim, and any other ruling given
   for this plan, so they land in the checkpoint.
2. The unapproved artifacts (intent, research, synthesis, plan, task briefs,
   reviews) are uncommitted until approval, and recovery requires a clean
   primary. Commit them once with the bundled helper, not with plain Git:

   ```
   isolation.py checkpoint --repo <absolute-root> --expected-head <HEAD> \
     --subject "build: checkpoint plan before intent corrections" \
     --body "Why: <one-line reason>" --allow-path .project
   ```

   This is the only extra commit Plan makes before approval. Its committed
   STATE shows `plan/active` or `plan/blocked`, which is what proves the
   recovery base. It also works for a patch plan that a blocked final review
   reopened while HEAD still holds `ship/active`. The helper accepts it when
   the Log extends the committed one and the current plan stay opened with
   `patch plan reopened`.
3. Run `pipeline_state.py transition` with the complete current state
   expected, `--set-phase define --set-status active`, and event
   `plan intent corrections requested`. The helper records the recovery base
   with `source: plan`; the route names `corrections` for Define.
4. Define then follows "Define and Plan: prepare before editing" below. After
   the corrected intent is approved, the lane re-enters its normal phases and
   Plan approves with the normal checkpoint, which closes the recovery. There
   is no `build-repair` mode on this path, unless the recovery base already
   holds landed tasks (a patch plan reopened from ship). Then the route names
   `build-repair`, and Plan follows "Plan build-repair" below.

## Define and Plan: prepare before editing

Run the bundled `pipeline_state.py prepare-build-recovery --repo <absolute-root>`
before changing any recovery artifact. This repeatable operation preserves the
old review directory under `plan/build-recovery-<base>/review` and starts a fresh
active review directory. STATE's recorded base owns an interrupted move; rerun
this command to finish it. The helper validates the preserved bytes against Git.
Do not remove, rewrite, or use the preserved reviews as current approval.

**Define corrections.** Read the existing intent and governing program artifacts.
Interview only the requested change; append the user's words under
`## Corrections`, revise the affected intent, and present the delta for approval.
Keep the milestone identity. Reclassify the lane using the normal lane rules.
After approval, use the normal `define/active → define/done` transition and route
from the approved lane. Standard intent goes through Research and Decide again;
quick and milestone intent use their existing evidence gates. A program charter
or roadmap conflict still requires its legal owner gate; this path cannot waive it.

**Plan build-repair.** Read the corrected intent, current synthesis, existing plan,
task files, and recovery base. Use the normal planner, lint, panel, and approval
gates. Repair the remaining task inventory as needed, including split, rename,
dependency, or wave changes. Keep IDs ordered and contiguous. Preserve every
landed task file byte-for-byte, including its recorded base and proof. Any new
work to satisfy a corrected criterion belongs in new pending tasks, not rewritten
landed contracts. A wave appended for repair tasks, which carry
`## Review findings`, uses the heading
`## Wave <M> — fix wave <N> cycle <C> review findings`, naming the review cycle
whose findings or cap ruling it repairs; a later review cycle of wave N judges
it. A plan-only recovery must not change approved intent.

## Approve and return to Build

Use normal `pipeline_state.py approve --kind plan --expected-head <HEAD>`.
Neither `--patch` nor `--defer-checkpoint` is legal for recovery. The helper
checks landed-task preservation and restored intent ownership, restores review
evidence only for unchanged contracts, and creates the normal journaled plan
checkpoint. A failed approval leaves recovery open.

A wave keeps its review evidence when INTENT.md, its own `## Wave N` section,
its task files, and every other non-wave PLAN.md section are byte-identical to
the recovery base. INTENT.md also matches when it is exactly the
migrate-corrections renumbering of the base: its `- <date>:` entries under
`## Corrections` numbered as `- C<n> <date>: <ruling>` in file order (#551).
Plan-only recovery accepts the same renumbering. Two edits are exempt: the value of the `max_review_cycles`
and `wave_budget` lines in `## Config`, and all of `## Dependency notes`. In
`## Config` only those two values may change; any other edit there, a comment
edit included, drops the evidence of every wave, as does any other non-wave
edit. A `- review_panel:` line that is added, removed, or changed anywhere in
PLAN.md also drops the evidence of every wave. The approval result reports
this in `recovery_reviews`: `restored` lists the waves that kept their evidence, and
`review_again` lists each wave that lost it, with the reason. Review every
`review_again` wave again after build resumes; completion refuses a wave
without a passing review.

Return through `plan/done → build/active` with event `build started`. The dispatch
driver uses a separate record directory for this recovery base, while retaining
the milestone budget ledger. Resume only from the new approved task inventory.
Unchanged wave evidence remains usable; changed waves need review in the new
record directory. A changed wave restarts at review cycle 1, but recovery does
not refill its review budget: `review_findings.py collect` counts the blocked
cycles kept under `plan/build-recovery-<base>/review/` toward
`max_review_cycles` and toward the redesign checkpoint, as
[build-native](build-native.md) step 7 describes. Retained task Verify receipts remain historical evidence for
their original task and base, never proof for a changed task. Final review still
requires current-HEAD evidence before shipment.
