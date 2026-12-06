# Archive — <NNN>-<milestone-slug>

<!-- Written at ship time by $gsd-path-ship final. The archive's table of
     contents: a future audit must be able to reconstruct the milestone
     from this file. Append-only once written. The validator requires
     "Final verdict:" to be exactly the string shown below. In Carried
     forward, N counts pending ruling rows summed over every carried audit
     (DOCS-AUDIT.md and each DOCS-AUDIT-<member>.md, including a removed
     member's), not files. -->

Milestone: <name>
Shipped: <date>
Final verdict: all criteria met; project verify passed
Waves: <n>  Tasks: <n> done / <n> total  Review cycles used: <per wave, e.g. 1/2/1>
Carried forward: <none, or "N DOCS-AUDIT ruling(s)">

## Success criteria at ship

<!-- Evidence is copied verbatim from FINAL.md; escape a literal pipe as
     \| so the row keeps its three cells. -->

| Criterion | Verdict | Evidence |
|-----------|---------|----------|
| <criterion copied from FINAL.md> | met | <FINAL Reference; else Check; else Observed> |

## Contents

<!-- Every file moved into this archive, one per line, relative paths. -->
- intent/INTENT.md
- research/...
- plan/PLAN.md
- tasks/...
- review/...

## Notes

<!-- Anything the next milestone should know: escalations that shaped the
     build, accepted drift, known debt. Write at least one substantive bullet;
     use "none" if clean. render-manifest writes one `Deferred D### ...`
     bullet per owner-deferred final gap finding; the validator requires
     exactly those bullets. -->
- <note>
