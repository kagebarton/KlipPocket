---
name: feature-process
description: KlipPocket's process for a Medium or Large feature (per CLAUDE.md Work Sizes) - questioning Ken before planning, the spec/log plan layout, review lines, building upstream PR branches and retiring branches as archive tags. Load it before the first question or plan line of such a feature, when resuming one from its plan, and before building an upstream branch or retiring one.
---

# Feature process (Medium and Large)

## 1. Question Ken before planning

Ken wants to be pushed for his input; a plan built on guesses costs more than the questions.

- Read the code first, so every question is specific; never ask what the code answers.
- Ask only what changes what gets built. Anything else becomes a stated assumption Ken can overrule.
- Ask in rounds with AskUserQuestion (up to 4 a round, your recommendation first). Write no plan while a question that matters is open. "Your call" is a ruling: record your recommendation as decided and move on.
- After about three rounds, ask Ken whether to keep going or plan with what is settled.
- Cover: the problem behind the request (is this the right feature?), scope and what is out, how Ken will judge it done (that becomes the gate), the edge cases the code will meet, tradeoffs he hasn't weighed, anything in the code that contradicts the request, and which parts are upstreamable versus Aquila-only.
- Challenge: say when it looks wrong, offer a smaller or different version, and include "don't build it" when that is a real option. Don't accept a vague answer; ask again with concrete options.
- Record every answer in the plan as a dated ruling.

During a build, a spec gap that changes what Ken sees or what the printer does is a question for Ken, not a guess. Only internal gaps go on the Guessed line.

## 2. Plan files

On `aquila`, in `docs/dev/`, kebab-case names (e.g. `webrtc-camera-plan.md`). Name the executing model at the top, e.g. `Model: Claude Sonnet 5.5`.

- **Medium:** one file, a page or less: rulings, commits, how Ken will check it.
- **Large:** two files, so a cold session reads little:
  - `docs/dev/<feature>-plan.md`, the spec: goal, Ken's rulings, phases, gates, commits. Edited in place as rulings change; keep it under ~15 KB.
  - `docs/dev/<feature>-log.md`, the Results log: append-only, raw tables and full provenance, no verdicts. A cold resume reads only its last entry; read more when a decision needs it.

A gate is a check only Ken can make: a print, a look at a screen, a ruling. Passing tests is a commit condition, not a gate.

The builder ends each phase's log entry with a **Guessed** line: where the spec was silent and what it chose. Reviewers start there.

## 3. Review lines

Always include the production profile from CLAUDE.md Review Triage in the prompt.

- **Medium:** one `/code-review medium <base>..<head>` over the feature's commits, run by Opus in a fresh session.
- **Large**, for commits that add or rewrite complex logic (multi-file, new algorithm, USB/serial or concurrency code): `/code-review high <range>` naming the files, the spec section the commits build, the log's Guessed lines, and 3 finder angles, one per Self-Review axis. A simple commit: say Self-Review covers it.

## 4. Upstream branches

Sonnet's job, never Haiku's. Cut a branch from `upstream/main` named in upstream's style (`feat/...`, `fix/...`). Copy the upstreamable commits onto it one by one, in order: no merges, no squash, no plan-only or Aquila-only commits. Strip `docs/dev/` edits from mixed commits; reword messages to upstream style where needed.

Recipe that works: `git cherry-pick --no-commit <sha>`, `git rm --cached -f docs/dev/<files>` and delete those files, check for unmerged paths, `git commit -C <sha>` (or `-c` to reword). Check after every commit; don't loop blind. Build and run the unit suite on the branch before pushing. Opening the PR on Brozinga/KlipPocket is outward-facing: confirm with Ken first.

## 5. Retiring a branch

Retire a finished branch (landed or not) as an annotated tag, so its commits stay reachable:

1. `git tag -a archive/<branch> <branch> -m "Archived <date>: <why>"`, push it.
2. Check `git ls-remote origin 'refs/tags/archive/*^{}'` matches.
3. Delete the branch locally and on origin, and its worktree.
4. Repoint live references in the open-issues files; an old `on <branch>` means `archive/<branch>`.

Read old plans with `git show archive/<branch>:docs/dev/<file>.md`; search them with `git grep <term> $(git tag -l 'archive/*') -- docs/dev/`.
