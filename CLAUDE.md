# CLAUDE.md

KlipPocket: Android app (Kotlin/Jetpack Compose, some Java) that runs Klipper or Kalico, Moonraker and the web UIs on a phone wired to a printer over USB. This is Ken's fork of Brozinga/KlipPocket, which is still active. The fork runs one printer, a Voxelab Aquila with its DWIN screen, from a Redmi Note 4 (plan: `docs/dev/aquila-plan.md`). A change useful beyond this printer goes upstream as a pull request, so the fork stays small: keep edits to upstream files minimal and separate from Aquila-only work.

## Code Style

- Code clarity over docs; concise KDoc on public APIs that explains "why", not "how"
- Follow the surrounding code's style; in upstream files, match upstream exactly
- Python scripts (`scripts/`): type hints in modern syntax (`str | None`)
- No emoji

## Refactoring

Refactor only code you're touching, when it's hard to follow, does too much (a class per responsibility, a function past ~50 lines), or a pattern reaches its third copy. In upstream files, refactor only as part of a change headed upstream. Delete what the change supersedes, old methods and their tests included; never comment code out.

## Testing

JUnit unit tests in `app/src/test` (no device needed); Compose UI tests in `app/src/androidTest`. Test business logic and integration, skip trivial getters/setters. A firmware or `printer.cfg` change is tested on the printer, and the result goes in the plan.

## Self-Review

Before calling a change done, review your own diff:

- **Correctness** — does it do what it intended?
- **Simplicity** — simplest thing that works; no dead code, duplicate logic, speculative abstraction, unrequested scope, or handling for impossible states; reuse helpers; single source of truth
- **Robustness** — catch specific exceptions, log rather than swallow; `use {}` / context managers for resources; no races/TOCTOU; safe edge/metachar inputs; no hardcoded paths

## Design Proposals

For a larger feature from Ken (one that would get a plan or span several commits), ask before planning or coding: scope, success criteria, unweighed tradeoffs, and anything in the code that contradicts it. Push back when it looks wrong. If nothing is open, say so in one line and list your assumptions.

## Checkpoints

At a commit with its plan entry written, or a phase/GATE boundary (never mid-commit), say which apply, each with a ready-to-paste prompt (≤10 lines, paths and hashes, not prose):

- **`/clear` or `/compact`** — `/clear` if a cold session can resume from the plan, its log, and git. Offer `/compact` only when context would be lost (open decisions and their options, approaches ruled out), as one line in a fenced block: `/compact Keep: ...` with branch + HEAD, next step, and the lost context. Nothing else in the block, or it pastes as a message.
- **Review due** — for commits that add or rewrite complex logic (multi-file, new algorithm, USB/serial or concurrency code; for a simple one, say Self-Review covers it): the exact `/code-review` line with commit range, files, and 3 finder angles, one per Self-Review axis. Run it only when asked; `/code-review ultra` is Ken's to launch, never yours.
- **Model handoff** (Sonnet to Opus for a GATE, Opus to Fable) — branch + HEAD, plan file and section, what's done (not to redo), next step, where to stop.

## Review Triage

**Production profile:** one user (Ken); one phone (Redmi Note 4) running Kalico, wired over USB to one Voxelab Aquila; web UIs reached over the home LAN. Write it into every `/code-review` prompt. A finding whose scenario needs anything else (another printer or board, several printers on one phone, untrusted users on the network) is dropped in one line: not fixed, not logged. Findings in upstream code that would hit any KlipPocket user are not dropped: they become upstream issue or PR candidates.

End every code review by sorting surviving findings, each with a one-line recommendation (fix now, fold into the next commit, or log in `docs/dev/open-issues.md`):

- **Critical** — wrong output, data loss, crash, race, or anything that can move the printer or heat it unexpectedly; fix before anything else lands.
- **Easy** — a few-line fix, no design question; fix now.
- **Worthwhile** — larger or touches a design decision; say the cost and whether now or later.
- **From open issues** — `docs/dev/open-issues.md` entries in the reviewed files that are now Easy (skip ruled, out-of-scope, recorded-not-fixed), by heading; "none" if none.

For the rest, propose an open-issues entry for any real one not worth fixing now; drop the others in one line saying how many and why.

## Communication

- Plain language. Lead with the consequence: what is decided, blocked, or Ken's call. Keep a number only when it *is* the finding; describe mechanisms by what they do.
- Plan vocabulary (gate letters, phase numbers) is shared language. Code-level detail (arithmetic, tables, constant names, metric breakdowns) stays in the plan's results until Ken asks.
- Simplify the relay, never the record: plan entries keep raw tables, full provenance, and no verdicts.

## Commits

- Group by feature, not file—each commit coherent and self-contained. Tests ride with the code they exercise.
- Before committing: build or compile the changed code, strip debug logging, and read `git diff --cached` against what you intended.
- Commits headed upstream use upstream's conventional style (`feat(scope): ...`, `fix(...)`); fork-only commits use a plain sentence.

## Branches and Archive Tags

- `main` tracks `upstream/main`; fork work runs on its own branch (currently `aquila`). Upstream contributions go on a separate branch cut from `upstream/main`, holding only the upstreamable commits, with no plan docs.
- Retire a finished branch (landed or not) as an annotated tag, since it is the only home of its plan docs: `git tag -a archive/<branch> <branch> -m "Archived <date>: <why>"`, push it, check `git ls-remote origin 'refs/tags/archive/*^{}'` matches, then delete the branch locally and on origin. Repoint live references in `docs/dev/open-issues.md`; an old `on <branch>` means `archive/<branch>`.
- Read old plans with `git show archive/<branch>:docs/dev/<file>.md`; search them with `git grep <term> $(git tag -l 'archive/*') -- docs/dev/`.

## Environment

Build and test commands are in `docs/build-app.md`. Unit tests: `./gradlew :app:testArm64DebugUnitTest`. Firmware builds run in Docker (`firmware/`, `scripts/build_*_firmware.sh`; see `docs/build-firmware.md`).

## Plans

Store in `docs/dev/` with descriptive kebab-case names (e.g., `aquila-plan.md`). Name the executing model at top, e.g. `Model: Claude Sonnet 5.5`.
