# CLAUDE.md

KlipPocket: Android app (Kotlin/Jetpack Compose, some Java) that runs Klipper or Kalico, Moonraker and the web UIs on a phone wired to a printer over USB. This is Ken's fork of Brozinga/KlipPocket, which is still active. The fork runs one printer, a Voxelab Aquila with its DWIN screen, from a Redmi Note 4 (its finished plan is archived: `git show archive/aquila-plan:docs/dev/aquila-plan.md`). A change useful beyond this printer goes upstream as a pull request, so the fork stays small: keep edits to upstream files minimal and separate from Aquila-only work.

## Code Style

- Code clarity over docs; concise KDoc on public APIs that explains "why", not "how"
- Follow the surrounding code's style; in upstream files, match upstream exactly
- Python scripts (`scripts/`): type hints in modern syntax (`str | None`)
- No emoji

## Refactoring

Refactor only code you're touching, when it's hard to follow, does too much (a class per responsibility, a function past ~50 lines), or a pattern reaches its third copy. In upstream files, refactor only as part of a change headed upstream. Delete what the change supersedes, old methods and their tests included; never comment code out.

## Testing

JUnit unit tests in `app/src/test` (no device needed); Compose UI tests in `app/src/androidTest`. Test business logic and integration, skip trivial getters/setters. A firmware or `printer.cfg` change is tested on the printer, and the result goes in the plan.

No computer of Ken's builds Android locally; the fork's CI runs the whole unit suite on every push. A phase ends on a green run. Read a failure with `gh run view <id> -R kagebarton/KlipPocket --log-failed | tail -40`; the test count is in the `kotlin-tests` annotation.

## Test Data

For work that drives the printer (firmware, `printer.cfg`, the DWIN display, PC-harness and printer runs), on this PC. The scratchpad holds nothing worth keeping: it is wiped on reboot.

- **While working:** logs, kits and experiments go in `.local/` at the repo root (ignored via `.git/info/exclude`, this checkout only).
- **When a plan entry cites it:** trim the raw data to the lines that matter into `docs/dev/test-data/<date>-<topic>.log` and commit it with the entry, which names the file. Replay or model scripts go in `docs/dev/pc-harness/`. Both are fork-only. Test data rides with its plan on the feature branch and is archived with it; harness scripts land on `aquila` as tools.
- App work done elsewhere keeps its usual habits; `.local/` may not exist there.

## Self-Review

Before calling a change done, review your own diff:

- **Correctness** — does it do what it intended?
- **Simplicity** — simplest thing that works; no dead code, duplicate logic, speculative abstraction, unrequested scope, or handling for impossible states; reuse helpers; single source of truth
- **Robustness** — catch specific exceptions, log rather than swallow; `use {}` / context managers for resources; no races/TOCTOU; safe edge/metachar inputs; no hardcoded paths

## Work Sizes

Size every change before starting and say which size you picked; Ken can overrule. Anything touching USB/serial, concurrency, firmware, `printer.cfg`, or what can move or heat the printer is Large unless Ken says otherwise.

- **Small** (1-2 commits, no design question: a UI tweak, an open-issues fix): **Sonnet**, on `aquila` or a short branch, Self-Review only. No plan, no gate, no archive tag.
- **Medium** (a few commits in one area: a dashboard panel, a settings screen): **Opus** questions Ken and writes a plan of a page or less; **Sonnet** builds; **Opus**, in a fresh session, runs one `/code-review medium`.
- **Large** (multi-phase; USB/serial, concurrency, firmware; anything checked on the printer): **Opus** questions Ken, specs, reads gates, reviews; **Sonnet** builds, fixes findings, opens upstream PRs and retires; **Fable** gives a second read only when Ken asks.
- **Chores** (moving or rewording open-issues entries, version bumps): **Haiku**. Landing, tagging, upstream branches and retiring push and delete on origin: Sonnet, never Haiku.

For Medium and Large, load the `feature-process` skill before the first question or plan line, and when resuming one.

**Tell Ken to switch.** You can't change your own model. When the next piece of work belongs to a different model than the one you are (after sizing, at a phase boundary, a gate, a review or a chore), stop before starting it and give, in one fenced block: `/clear`, `/model <name>`, then the cold-resume prompt (branch + HEAD, plan file and section, what's done, next step, where to stop). Don't do the other model's work because you happen to be here.

## Checkpoints

At a commit, or a phase/GATE boundary (never mid-commit), say which apply, each with a ready-to-paste prompt (≤10 lines, paths and hashes, not prose):

- **`/clear` or `/compact`** — `/clear` if a cold session can resume from the plan, its log, and git. Offer `/compact` only when context would be lost (open decisions and their options, approaches ruled out), as one line in a fenced block: `/compact Keep: ...` with branch + HEAD, next step, and the lost context. Nothing else in the block, or it pastes as a message.
- **Review due** — per Work Sizes; the exact line is in `feature-process`. Small: say Self-Review covers it. Run a review only when asked; `/code-review ultra` is Ken's to launch, never yours.
- **Model switch** — per Work Sizes.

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
- Plan vocabulary (gate letters, phase numbers) is shared language. Code-level detail (arithmetic, tables, constant names, metric breakdowns) stays in the plan until Ken asks: simplify the relay, never the record.

## Commits

- Group by feature, not file—each commit coherent and self-contained. Tests ride with the code they exercise.
- Before committing: strip debug logging and read `git diff --cached` against what you intended. Android code is compiled and tested by CI after the push, not here; build or run firmware and Python changes locally first.
- Commits headed upstream use upstream's conventional style (`feat(scope): ...`, `fix(...)`); fork-only commits use a plain sentence.

## Environment

Build and test commands are in `docs/build-app.md`. Unit tests: `./gradlew :app:testArm64DebugUnitTest`, run by CI (`.github/workflows/build-aquila-apk.yml`: tests, then the signed arm64 APK, on every push to `aquila`, `feat/**` and `fix/**` except docs-only ones). Firmware builds run in Docker (`firmware/`, `scripts/build_*_firmware.sh`; see `docs/build-firmware.md`).

## Branches, Plans and Open Issues

Ken works from two computers: `git fetch origin` before touching a branch, and never leave its commits only here.

- **`main`** mirrors `upstream/main` and nothing else (`git push origin upstream/main:main`).
- **`aquila`** is the landing branch and the fork's GitHub default: finished work only, plus the Aquila config, fork CI and open issues. It picks up upstream by merging `main` in; never rebase it.
- **Features:** each Medium or Large one gets its own branch cut from `aquila`, carrying its plan, log and cited test data. It lands on `aquila` when Ken calls it done. Nothing goes upstream until Ken decides. Starting, landing, upstream branches and archive tags are in `feature-process`.
- **Pushing:** push your branch at every phase end and gate, and before a session stops with commits unpushed (or say why not). Force-pushes, deleting branches and anything on Brozinga/KlipPocket need Ken's OK.
- **Phone builds:** the phone holds one APK. A test build is one feature branch (which already holds `aquila`); the artifact of its push run is the phone build (`redmi-phone-test`). Dispatch the workflow by hand only for a ref nobody pushed (a combined branch, a tag, an upstream branch). Two features at once means a throwaway combined branch, deleted after the test.
- **`printer.cfg`:** `aquila`'s `firmware/printer-configs/voxelab-aquila-kalico.cfg` is what the phone runs. A feature's test edits go on the phone only for its test, and its log says when the phone went back to `aquila`'s copy.
- **DWIN screen:** the master copy (module, tests, virtual screen, card, issues) is <https://github.com/kagebarton/klipper-dwin-display>. Change the screen there, then run `scripts/sync_dwin.sh <ref>` here and raise `addons_version`, or the phone keeps the old module. `aquila` takes only tags.
- **Open issues:** `docs/dev/open-issues.md` opens with **Open branches** (each open branch, what it's for, where it stands), then the issues. Past ~20 KB, split the issues into area files under `docs/dev/open-issues/` and keep the file as their index.
