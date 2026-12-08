@AGENTS.md

## Fork maintenance

Repository-only. `AGENTS.md` is installed into every consumer project, so rules
for maintaining this fork live here instead.

- The fork uses `X.Y.Z.N` versions. `X.Y.Z` is the version of the upstream
  source most recently synchronized into the fork; local changes never bump
  those three components. `N` is this fork's revision and increases for each
  fork release. Never reset or decrement `N`, including after an upstream sync.
  For example: `1.6.0.1`, `1.6.0.2`, then `1.7.0.3` after synchronizing
  upstream `1.7.0`.
- Keep `package.json`, both root version fields in `package-lock.json`, the
  README fork notice, and `FORK.md` consistent. Do not change the separately
  versioned desktop app or rewrite historical upstream release evidence.
  Update fork revision metadata directly: upstream `npm version` and
  `release:bump` assume three-component SemVer and must not decide fork bumps.
- After each fork release commit (`chore(fork): release X.Y.Z.N`), run
  `python3 scripts/dev/consumer_upgrade.py announce`. It records the release in
  `~/.gsd-path/fork-release.json`. A consumer router then stops right after its
  next milestone boundary transition and prints the
  `consumer_upgrade.py apply --project <root>` command to run on the host.
  Never announce from any other commit.
- On that same release commit, publish it to npm with
  `node scripts/dev/publish_fork.mjs` (try `--dry-run` first). It publishes
  `@drungrin/gsd-path@X.Y.Z-fork.N` under `latest`, keeps `X.Y.Z.N` in the
  published `gsdPathVersion`, and refuses a dirty tree or any other commit.
  npm's two-factor prompt needs a terminal: when the publish stops for it, ask
  the user to run the same command themselves. Never publish from any other
  commit, and never publish the upstream name `@opengsd/gsd-path`.
- Maintain `FORK.md` as the history of differences from upstream. Every fork
  delivery records its fork version, upstream base, behavior changes, relevant
  implementation commit links, validation, and known limits. Record upstream
  submission or merge links when they exist, so changes can later be
  contributed without including unrelated fork bookkeeping. Never invent a
  commit hash or claim an upstream submission that did not happen.
- Always split a fork change by upstream applicability. Before committing,
  check the affected code against the latest `upstream/main`. A fix or
  feature that also applies to code present upstream goes in its own commit
  with its tests, free of fork-only code and fork bookkeeping, so it can be
  proposed upstream as is. Fork-only code goes in separate commits. `FORK.md`
  names which implementation commits apply upstream.
- When a session analysis, consumer run, or fork change shows that a fork
  decision makes the outcome worse than upstream behavior (more blocks,
  rulings, failures, review cycles, or cost), tell the user plainly with the
  evidence, even when not asked, so they can decide whether to revert it.
  Never revert a fork decision on your own.
- Before every fork change, check whether its scenario already happened:
  read the `FORK.md` entries for earlier fixes that trace back to the same
  fork decision. When two or more fixes treat symptoms of one decision, stop
  patching. Present the decision itself to the user, with the evidence and
  the review panel, and propose changing it before another symptom fix. Name
  the recurrence in the change's `FORK.md` entry.
- This repository is public. Tests, fixtures, and documentation use synthetic
  organizations, projects, repository names, and accounts. Never copy private
  identifiers, credentials, personal filesystem paths, or content from a
  consumer project into tracked files, commit messages, or `FORK.md`.
- This fork has a single maintainer and takes no pull requests. Do not open,
  draft, or propose one. Integrate finished branches into `main` locally, and
  push only when asked. Consumer projects keep their `pull-request`
  integration mode.
- Scale verification to the change. For a narrow change, run the affected
  test modules, the Node tests (`npm test`) and `npm run test:sync`. Before a
  release that a consumer will install, an upstream sync, or a broad change,
  also run the full Python suite, the daemon suite (`npm run test:daemon`) and
  `npm run check:locks`. Run the full Python suite in eight parallel shards
  (about nine minutes instead of about forty serially), with standard input
  closed, because some guard tests hang on an open standard input:
  `for i in 0 1 2 3 4 5 6 7; do node scripts/dev/py.mjs -m tests.ci_shard $i 8 < /dev/null > /tmp/shard-$i.log 2>&1 & done; wait`.
  Record what ran in the release's `FORK.md` validation.
- Branch names, commits, and PR text follow the Git metadata rule in
  `skills/gsd-path/references/operating-rules.md`. The runtime enforces it for
  everything it generates or publishes; keep that enforcement and its tests in
  `tests/test_git_metadata_policy.py` when changing branch, commit, or PR code.

## Agent skills

Repository-only: `docs/agents/` configures this source repository and is not installed into consumer projects.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `CONTEXT.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
