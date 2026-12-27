# Results log: WebRTC camera for KlipPocket

Model: Claude Sonnet 5.5

Append-only record of the checks and measurements for `webrtc-camera-plan.md` (the spec: decisions,
design, commits, GATE checks G1-G30). Raw numbers and provenance only; the verdicts are in the plan.
Until 2026-12-21 this was §11 of the plan, so "§11" and `§11 "<entry>"` anywhere in the plan, the
open issues and the commits mean this file. Entries are grouped by topic and run roughly in time order;
the latest is "MID instead of RTX". New entries go before "GATE (date, app build hash)", which is the GATE's
record, filled in when Ken runs it.

## 11. Results

### Baseline (C0)

| Item | Value |
|---|---|
| Kotlin unit tests | 588 run, 0 failed, 4 skipped |
| Python tests | pass (count not captured) |
| Where | GitHub Actions, `ci/webrtc-baseline` = `main` at `a67453b` + a CI workflow commit (run 49866718154, 2026-12-16). The first run failed in the Kotlin test step before any test ran; the log was unreadable and the identical rerun passed, cause unknown |

### APK size

| APK | C0 (bytes) | C2 (bytes) | Growth |
|---|---|---|---|
| arm64 debug | 62,557,571 | 67,228,813 | +4,671,242 (7.5%) |
| armv7 debug | 61,379,358 | 65,313,957 | +3,934,599 (6.4%) |
| x86_64 debug | 65,787,783 | 71,160,446 | +5,372,663 (8.2%) |
| arm64 release | 49,436,051 | 53,777,681 | +4,341,630 (8.8%) |
| armv7 release | 48,389,513 | 52,130,965 | +3,741,452 (7.7%) |
| x86_64 release | 52,585,476 | 57,473,271 | +4,887,795 (9.3%) |

### Commits

| Commit | Hash | Tests | Review |
|---|---|---|---|
| C1 | 4b51d05 | 594 run, 0 failed, 4 skipped (588 + 6 new); Python pass; six APKs build (CI run on `ci/webrtc-c1`, 2026-12-16; two earlier runs failed on a compile slip and a test slip of mine, one on a Maven Central 429) reviewed with C2 |
| C2 | cb2aaa0 | 625 run, 0 failed, 4 skipped (594 + 31 new); six APKs build; each APK holds `libjingle_peerconnection_so.so` for its own ABI only and no `.ninja_*` or `libwebrtc.jar` (CI run on `ci/webrtc-c2`, 2026-12-16; one compile slip of mine, then green; four reruns for Maven Central 429s, two of them Robolectric's android-all download failing 96 tests) `/code-review high` C1^..C2 (Opus): 2 findings, both fixed in c2aed47 (rewind the frame planes before each copy, so a JPEG after WebRTC no longer reads empty buffers; read the request headers on every route, so snapshot and torch replies don't reset the connection) |
| C3 | 1a26910 | 634 run, 0 failed, 4 skipped (625 + 9 new); Python pass; six APKs build; packaging and R8 results as for C2 (CI run on `ci/webrtc-c3`, 2026-12-18, green on the first run) | reviewed with C4 (`/code-review medium` C3^..C4; fixes in f5699ad) |
| C4 | faa8389 | 659 run, 0 failed, 4 skipped (634 + 25 new); Python pass; six APKs build (CI run on `ci/webrtc-c4`, 2026-12-18, green on the first run) | `/code-review medium` C3^..C4: findings fixed in f5699ad (see below) |
| C3-C4 review fix | f5699ad | 665 run, 0 failed, 4 skipped (659 + 6 new); six APKs build; arm64 debug 67,240,274 bytes; packaging and R8 results as for C2 (CI run on `ci/webrtc-c4b`, 2026-12-18, green on the first run) | covered by the C3..C4 review |
| C5 | 8fefb29 | 675 run, 0 failed, 4 skipped (665 + 10 new: 6 in `FirmwareWebServerTest`, 4 in the new `CameraRelayTest`); Python 218 run, 0 failed, 8 skipped (the `node --check` test is skipped without node here; app.js syntax checked with deno, and the player's signaling order, fallbacks and cleanup run against a mocked peer connection, not a browser); six APKs build; arm64 debug 67,248,748 bytes; packaging and R8 results as for C2 (CI run on `ci/webrtc-c5`, 2026-12-18, green on the first run) | `/code-review medium` 8fefb29: finding fixed in 275c35b (see the next row) |
| C5 review fix | 275c35b | 675 run, 0 failed, 4 skipped (CI run on `ci/webrtc-c6` = 275c35b + the CI workflow, 2026-12-18, green); the commit also adds a page test to `test_firmware_web_page.py`, not run on this machine | covered by the C5 review. `/api/camera` now carries `webrtc` (C5 left it out, so the tab always fell back to MJPEG), and `startStream` returns unless the Camera tab is open |
| C4R | bf2e778 (tip) | 640 run, 0 failed, 4 skipped (675 minus C4's 35); Python 219 run, 0 failed, 8 skipped (run here); six APKs build; arm64 debug 67,240,848 bytes; packaging and R8 results as for C2 (CI runs on `ci/webrtc-c4r-1`, `-2`, `-3` and `ci/webrtc-c4r`, one per rebuilt commit, 2026-12-18, all green on the first run; the branches are deleted). Kotlin tests per commit: 630 at C3 and at the C3 fixes, 640 at C5 and at the C5 fix | Self-Review (step 8's checks all hold). Old to new hashes: C3 1a26910 to 45d85df, C3 fixes f5699ad to 553e97a, C5 8fefb29 to 2871b1d, C5 review fix 275c35b to bf2e778; faa8389 (C4) skipped. Old tip kept as `archive/feat/webrtc-camera-c4` (pushed, checked); `feat/webrtc-camera` force-pushed to bf2e778 with Ken's approval. The Python run counts one page test more than C5's row, added by 275c35b |
| C6 | 59d5132 | Docs only: no build or tests run. Markdown links in the 12 changed files resolve, and the four `webcam.md` files have the same 12 headings | Self-Review. Service-type label read from the bundled frontends (Fluidd v1.37.5, Mainsail v2.19.0, downloaded from the release zips): `WebRTC (camera-streamer)` in both. Also changed beyond the plan's list: the Dashboard settings row and Camera paragraph, plus `POST /api/camera/webrtc` in the API list (four languages), and the OctoEverywhere page's Webcam section (four languages: needs MJPEG on). `obico.md`, `simplyprint.md` and `timelapse.md` need no change: they read the snapshot, which stays on. Not changed, upstream wording: the table says Fluidd's service is `MJPEG-Streamer`, but Fluidd v1.37.5 labels it `MJPEG Stream` (Mainsail's `MJPEG-Streamer` and `UV4L-MJPEG` match). Not checked: that Fluidd or Mainsail play the `/webrtc` camera (G-gate job, on the phone). Guessed: the Spanish, Portuguese and Chinese texts are mine, written from the app's own string wording |
| C7 | d360562 | 640 run, 0 failed, 4 skipped (no new Kotlin test: the JVM can't load the native library, so the converter is tested on the host); Python 220 run, 0 failed, 8 skipped (219 + 1 new, `test_camera_frame.py`, run here; it builds the C test with `-fsanitize=address,undefined`); six APKs build; arm64 debug 67,243,358 bytes (C4R: 67,240,848); each APK holds `libjingle_peerconnection_so.so` for its own ABI only and no junk files; R8 ran (CI run 50408856621 on `ci/webrtc-c7` = d360562 + the CI workflow, 2026-12-18, green on the first run; the branch is deleted). The C test was checked to fail: with V and U swapped (291 checks fail) and with 90 and 270 swapped (96 fail) | Self-Review (the staged diff read against §9 C7 before the commit). `/code-review` with C11, as planned. `libcamera_frame.so` is in the arm64 APK built for G15 (the other ABIs' APKs were not opened). G15 ran on the phone and passes: see "G15: MJPEG with rotation (C7)" below. **Guessed:** (1) the converter refuses a frame whose plane is shorter than its strides need, or whose stride is smaller than a row, not only the cases in step 2: a skewed camera then costs a dropped frame and a log line, not a native crash that kills `:camera`; that check is a C function, `camera_frame_check`, so the host test covers it. (2) The JPEG step moved into its own `jpegOf(img)` so the frame loop stays flat; the quality comment moved with it, unchanged. (3) The "refused" log line is reset in `onOpened`, and says the size, rotation and strides. (4) The unturned-row copies are keyed on `rotation == 0`, not on the step being 1 or 2 (octo4a's test), which reads as the same thing but doesn't depend on a stride happening to equal 1 or 2. (5) `camera_frame` is not linked to the log library: it logs nothing. Also: the converter reads by address, so the plane rewinds and their comment are gone, as step 5 said. |
| C8 (dropped 2026-12-18, `archive/feat/webrtc-camera-c8`) | f19fcc0 | 648 run, 0 failed, 4 skipped (640 + 8 new: 5 in `CameraRulesTest`, 1 in `PrefsTest`, 1 in `PrefsSettersTest`, 1 in `SettingsRulesTest`); Python 220 run, 0 failed (CI); six APKs build; arm64 debug 67,253,125 bytes (C7: 67,243,358); each APK holds `libjingle_peerconnection_so.so` for its own ABI only and no junk files (CI run 50417494112 on `ci/webrtc-c8` = f19fcc0 + the CI workflow, 2026-12-18, green on the first run; the branch is deleted). Run here: Python 210 passed, 8 skipped, 2 failed (`test_bootloader_fakes.py` `HidAgainstHidFlash` `test_1k_pages` and `test_2k_pages_are_completed_with_an_extra_sector`, which fail the same way on d360562 without C8; CI passes them); `app.js` parses (deno; `node` is not installed here) | Self-Review (the staged diff read against §9 C8 before the commit). `/code-review` with C11, as planned. G16 ran on the phone, and its Fixed 24 part does not pass: see "G16" below. **Guessed:** (1) the option list lives in `Prefs.CAMERA_FIXED_FPS_OPTIONS` and the 0-or-24 rule in `PrefValues.fixedFps(value, options)`, so a third rate is one list entry. (2) The dashboard's `cameraFrameRate` setting rejects a value outside that list with 400 `value`, as the other selects do. (3) The Auto cap of 30 became a private constant in `CameraRules`. (4) No Spanish name in `i18n.js`: the generator has no `es` table, as for the other camera strings. |
| C7b | a425f65 | `test_camera_frame.py` passes (1 test, its own `-O1` ASan/UBSan build); the native test also passes built at `-O2` with ASan/UBSan. Gradle not run here (no SDK on this PC); the same `CMakeLists.txt` line built in CI in the probe APK (run 50427227755, green). C7b sits on d360562 after C8 was dropped | Self-Review (one build flag). **Guessed:** plain `-O2` for every build type, not only Debug: simpler, and the release flags were not checked |
| C3R | 027bd29 (tip) | 634 run, 0 failed, 4 skipped (625 at C2, plus C5's 10 new minus the `cameraMjpeg`/`cameraWebRtc` settings test, which went with the switches); Python 220 run, 0 failed, 8 skipped (run here: 218 at C5, 219 at the C5 fix, 220 at C7; the native converter test also passes); six APKs build; arm64 debug 67,236,022 bytes (C4R: 67,240,848; C7: 67,243,358); each APK holds `libjingle_peerconnection_so.so` for its own ABI only and no junk files; R8: 420 `org.webrtc` classes per mapping, 30 renamed, as in the C2 notes (CI run 50513882965 on `ci/webrtc-c3r` = 027bd29 + the CI workflow, 2026-12-19, green on the first run; the branch is deleted). **Per-commit CI was skipped on Ken's say-so (tip only)**: 849a93c, aa6a924 and 6234bbe were not compiled on their own, only the tip | Self-Review (step 9's checks all hold). `git diff a425f65 HEAD --stat` lists only files that 45d85df, 553e97a or 59d5132 touched; the UI files of step 9 show 0 diff lines against a67453b; both switch greps print nothing; the C4R grep for a generated entry finds only the vendored OctoEverywhere plugin's own `MoonrakerWebcamHelper` and an unrelated test name; `default.conf`, the manifest, `KlipperApp.kt`, `MoonrakerConfig.kt` and its test and `BaseMoonrakerService.kt` show no diff against a67453b. Old to new hashes: C5 2871b1d to 849a93c, C5 review fix bf2e778 to aa6a924, C7 d360562 to 6234bbe, C7b a425f65 to 027bd29; 45d85df (C3), 553e97a (C3 fixes) and 59d5132 (C6) skipped. Old tip kept as `archive/feat/webrtc-camera-switches` (pushed, checked with `ls-remote`); `feat/webrtc-camera` force-pushed to 027bd29 with Ken's approval. **Differed from the plan:** (1) the lease was `feat/webrtc-camera:bf2e778`, not `:a425f65`, because origin held bf2e778 (C7, C7b and C6 were never pushed); bf2e778 stays reachable from the archive tag. (2) The plan's §2 says there is no `upstream` remote; one exists (Brozinga), untouched. **Done beyond the plan's list:** `AndroidControlBackend.openCameraStream` and `webRtcSignal` check `isCameraEnabled`; a comment in `app.js` that said "WebRTC is off" now says libwebrtc did not load; C5's commit message and the C5 fix's message drop the switch sentences. Conflicts resolved to the base: `app.js`, `i18n.js`, `gen_firmware_web_i18n.py`, `AndroidControlBackend.kt` (C5) and `app.js`, `AndroidControlBackend.kt` (C5 fix); C7 and C7b applied cleanly. Left alone: local `test/webrtc-smoke` and `origin/test/webrtc-smoke`. |
| C7c | 9daa9f3 | Committed by an earlier session; CI ran on the tip only, after the review fixes (see the review-fix row): not compiled on its own | reviewed with C7f |
| C7d | d433f70 | Committed by an earlier session; CI ran on the tip only, after the review fixes (see the review-fix row): not compiled on its own | reviewed with C7f |
| C7e | ec7230c | Committed by an earlier session; CI ran on the tip only, after the review fixes (see the review-fix row): not compiled on its own | reviewed with C7f |
| C7f | 96a1199 | Committed by an earlier session; CI ran on the tip only, after the review fixes (see the review-fix row): not compiled on its own | `/code-review high` 9daa9f3^..96a1199: 9 findings, none dropped, all fixed in a580d37..e9737ba |
| C7c-C7f review fixes | a580d37, e224736, 8080365, 7e4c390, f80dfe5, 78306b2, e9737ba (tip) | 667 run, 0 failed, 4 skipped (634 at C3R; C7c-C7f and the fixes add 33); Python 220 run, 0 failed; six APKs build; each holds `libjingle_peerconnection_so.so` for its own ABI only, no junk; R8 420 `org.webrtc` classes, 30 renamed; arm64 debug 67,247,070 bytes (CI run 50521036413 on `ci/webrtc-c7-fixes` = e9737ba + the CI workflow, 2026-12-19, green on the first run; tip only, as Ken ruled) | Findings: (1) the frame reader closed under a frame being converted: closed on IO_POOL now (a580d37); (6) a request during onCreate read the unset cameraManager, (9) a settings broadcast during onCreate was lost: reordered (e224736); (4) 1x left the old crop region on pre-Android-11 cameras (8080365); (7) a pending focus tap and (8) stale capture results crossed into the next session, plus the delayed refocus: session guard and reset on close (7e4c390); (2) the torch kept a camera without a flash open (f80dfe5); (3) a failed libwebrtc load gave a broken manager, not 404 (78306b2, no unit test: needs the native library); (5) a camera that failed froze its viewers: retry with backoff and snapshot timeout, a design call Ken approved (e9737ba). #8 as written is likely unreachable (the framework drops results after close); fixed as hardening. From open issues: none. The C7f stop still applies: checkpoint, early phone check (add: flip resolution and camera about 20 times while MJPEG and WebRTC stream, for #1), then C6 |
| C6 (rewritten, after C7f) | | | was 59d5132 |
| C8b | e6fda40 | 667 run, 0 failed, 4 skipped (no new test method: the clamp tests and the name test now cover five presets, and stored 3 and 4 map to 1280×960 and 1440×1080); Python 220 run, 0 failed; six APKs build; arm64 debug 67,248,167 bytes (e9737ba: 67,247,070); each APK holds `libjingle_peerconnection_so.so` for its own ABI only, no junk; R8 420 `org.webrtc` classes, 30 renamed; signer digest 43dca23b…9ac9ae2 (CI run 50541518756 on `ci/webrtc-c8b` = e6fda40 + the CI workflow 21fc046, 2026-12-19, green on the first run) | Self-Review covers it. Reviewed with C11 |
| C9 | 147f202 | No Kotlin test (libwebrtc doesn't load in the JVM): covered by review and G17. Compiled in CI with C10 (run 50543407694 on `ci/webrtc-c8b` at 2ce1634, 2026-12-19, green on the first run; C9 and C10 ran together, as Ken chose to batch CI runs, and the branch took them as cherry-picks e860791 and 2ce1634). `keepResolution` skips senders without a video track, so the answer flow's inactive audio transceiver gets no warning | Reviewed with C11 |
| C10 | 87c3fb9 | 670 run, 0 failed, 4 skipped (667 + 3 new `JpegOutputPool`/`JpegOutput` tests in `CameraRulesTest`); Python 220 run, 0 failed; six APKs build; arm64 debug 67,248,055 bytes (CI run 50543407694, see C9) | Reviewed with C11 |
| C11 | e6123c7 (tip) | 671 run, 0 failed, 4 skipped (670 + 1 new: `FrameBufferPool` of direct buffers); Python 220 run, 0 failed, 43 skipped in CI (the C converter test passes there and here, built with `-fsanitize=address,undefined`: I420 output equals the scaled NV21 output for 9 sizes in 4 layouts, every table entry matches an independent integer formula, Y 0 to 16 and 255 to 235, U and V 0 to 16, 128 to 128, 255 to 240, no entry decreases, NV21 output unscaled, guard bytes untouched, and all C7 rotation cases unchanged); six APKs build; arm64 debug 67,249,773 bytes (C10: 67,248,055); each APK holds `libjingle_peerconnection_so.so` for its own ABI only, no junk; R8 420 `org.webrtc` classes, 30 renamed; signer digest 43dca23b8d16850fd3f77f597e45d0f2496699dfb95685287510437377ac9ae2, Ken's debug key (CI run 50544876802 on `ci/webrtc-c8b` = 63d4e58 = e6123c7 + the CI workflow, cherry-picked C9, C10 and C11 as e860791, 2ce1634 and 63d4e58, 2026-12-19, green on the first run; the APK is the artifact `KlipPocket-arm64`) | `/code-review high` 6234bbe^..e6123c7 (Opus; C7 to C11, with the brief from C11's section): no findings. **GATE pending.** The C11 stop is reached: the arm64 debug APK above is the build under test. Not yet measured: the range-stretch fix (G17 reads the picture), WebRTC CPU (G18, which decides C12) |
| Converter without lookup tables | f158c61 | 671 run, 0 failed, 4 skipped; `camera_frame_test` extended to every value of both scalings on all four layouts (CI run 50644043221 on `ci/webrtc-cpu`, 2026-12-20, green; see "CPU and start-bitrate fixes after C11") | Not reviewed |
| 3 Mbit/s bitrate ceiling | 0259eb5 | As f158c61 (same run, one constant) | Not reviewed |
| NEON limited-range loops | b4958c0 | 671 run, 0 failed, 4 skipped; `camera_frame_test` gains I420 cases at five widths and two heights (CI run 50654746534 on `ci/webrtc-neon`, 2026-12-20, green); the NEON body also passes on the phone | Not reviewed |
| Start estimate 1 Mbit/s | d32456a | 671 run, 0 failed, 4 skipped (CI run 50670440721 on `ci/webrtc-start`, 2026-12-20, green); replaced by 2.5 Mbit/s in f04f8f5 | Not reviewed |
| Firefox without RTX | 79336d3 | 689 run, 0 failed, 4 skipped (CI run 50696932074, with the lock's 11 tests; see "Phase 8 fixes") | Not reviewed |
| Start estimate 2.5 Mbit/s | f04f8f5 | As above | Not reviewed |
| C12 | not built | | Skipped on Ken's say-so, 2026-12-21. G18's trigger read yes (81 % of a core with one viewer), but the cycle comparison with octo4a found no extra work in KlipPocket: the gap was the converter tables and the 8 Mbit/s ceiling, both fixed (f158c61, 0259eb5, NEON b4958c0) |

### MJPEG with rotation, before C7

2026-12-17, installed app 0.0.12 (`aquila` build; its camera code is `main`'s), Medium (1280×720),
rotation 90, one viewer on the LAN.

| Item | Value |
|---|---|
| Frames in a 10 s `curl` of `/stream` | 59 (about 6 fps; Ken sees about 4 with his viewers open) |
| Frame size | about 115 KB |
| `IO_POOL` thread (`pool-2-thread-1`, `:camera`) | 79% of one core in `top -H`; the phone otherwise mostly idle |

### Frame rate in dim light, before C8

2026-12-17, same build, Medium, rotation 0 (Mainsail turns the picture), AE range 7-30 (the app's
pick). From the `curl` count, `top -H` and `dumpsys media.camera`.

| Light | Frames | Exposure (= frame time) | `IO_POOL` thread | Stream |
|---|---|---|---|---|
| Room light off | 142 in 12 s (about 12 fps) | 83 ms | 28% of one core | about 10 Mbit/s |
| Room light on | 238 in 12 s (about 20 fps) | 50 ms | 36% of one core | about 14 Mbit/s |

### Camera sizes on the Redmi

2026-12-18, `adb shell dumpsys media.camera`, back camera (id 0, the one the app had open, at
1280x720). Raw dump not kept.

| Item | Value |
|---|---|
| Active array | 4208×3120 (4:3) |
| YUV sizes at 4:3 up to 1600 wide | 640×480, 1280×960, 1440×1080, 1600×1200 (and 2048×1536 up to 4160×3120) |
| YUV sizes at 16:9 | 1280×720, 1920×1080 (and larger) |
| Minimum frame duration | 33.3 ms for every listed size (30 fps) |

### G15: MJPEG with rotation (C7)

2026-12-18, Redmi Note 4, app 0.0.12 installed over the old build with `adb install -r` (same Android Debug
key, no uninstall). Build: `test/webrtc-g15` at 5d0dd7a = `aquila` 74e9532 + a merge of `feat/webrtc-camera`
d360562 (C7) + a one-line workflow change (CI run 50414886620, green; the branch is deleted, and
rebuilt the same way for the next gate); `libcamera_frame.so` is in the APK.
Medium (1280x720), laptop on the LAN, `timeout 10 curl -s -o s.bin http://192.168.1.3:8889/stream`, frames
counted with `grep -ac "Content-Type: image/jpeg"`. CPU from `top -H -b` on `:camera`, one sample taken
while `curl` streamed; whether a WebRTC viewer was connected was not checked. Room light level not noted.

| Rotation | Frames in 10 s | `IO_POOL` thread | Per frame | JPEG |
|---|---|---|---|---|
| 90, before C7 (above) | 59 | 79% of one core | about 134 ms | about 115 KB |
| 90 | 107, 118, 119 (three runs) | 63% | about 55 ms | 720x1280, 79 KB |
| 180 | 112 | 53% | about 48 ms | 1280x720, 101 KB |
| 270 | 112 | 63% | about 56 ms | 720x1280, 95 KB |

Every other `:camera` thread was at 3% or less. `/snapshot` answered 200 at each angle, at about the size of a
stream frame. The 180 and 270 frames are the 90 frame turned a further 90 and 180 degrees (bed, blower fan
and small fan in the places a pure turn puts them). Ken confirmed the pictures face the same way as before
C7, not mirrored, with correct colors (2026-12-18). Not compared by eye: the `/snapshot` image's direction.

**G15 passes.** About 2x the frames at about 40% of the CPU per frame. The rate is below the roughly 20 fps
of §11 "Frame rate in dim light" (rotation 0, room light on); whether the light or the encode limits it was
not measured, and C8 is where that is looked at.

### G16: frame rate (C8)

2026-12-18, Redmi Note 4, app 0.0.12 installed over the old build with `adb install -r` (same key, no uninstall). Build:
`test/webrtc-g16` = `aquila` 128923c + a merge of `feat/webrtc-camera` f19fcc0 (C8) + a one-line workflow change (CI run
50419666416, green; the branch is deleted). Set through the dashboard's API (`POST /api/settings`), which also shows the
row is there. Rotation 0, WebRTC off, one `curl` on the laptop, `timeout 10 curl -s -o s.bin http://192.168.1.3:8889/stream`,
frames counted with `grep -ac "Content-Type: image/jpeg"`; three runs each. **Room light: whatever it was at about 19:45 local, not
controlled and not noted** (the sensor read ISO 565-587 and a 58 ms exposure in Auto, so the scene was dim to the camera). The
phone's own settings (rotation 90, Medium, Auto) were put back afterwards.

| Setting | Size | Frames in 10 s | `IO_POOL` thread | `dumpsys media.camera`, latest result |
|---|---|---|---|---|
| Auto | Medium | 168, 169, 169 | 37% of one core | `aeTargetFpsRange [7 30]`, exposure 58.3 ms, frame duration 58.4 ms |
| Fixed 24 | Medium | 175, 176, 176 | 34% | `[24 24]`, exposure 56.2 ms, frame duration 56.2 ms, ISO 587 |
| Fixed 24 | Low (640x480) | 175, 176, 176 | 18% | not read |
| Auto | Low | 169, 169, 170 | 16% | `[7 30]`, exposure 58.3 ms, ISO 565 |
| Fixed 24, from the phone to itself (`nc` on 127.0.0.1) | Medium | 176 | not read | not read |

What this shows, and what it does not:

- The setting is in the dashboard (default 0, options Auto and Fixed 24), a value of 30 is refused (400), the stored
  value is read back as 24 and as 0, and `dumpsys` shows `[24 24]` in the request after choosing Fixed 24.
- **Fixed 24 did not give 24 fps here.** It gave about 17.6 fps against Auto's 16.9. The camera's own result frames show
  why: with the range at `[24 24]` the exposure was still 56 ms (17.8 fps), not 41.7 ms or less. This phone's camera
  service did not hold the fixed range in this light. The same count came from the phone's own loopback, and at Low
  with the CPU at 18%, so the network and the encode are not the limit.
- **Not measured:** the room light on (G16 asks for it), the room light off, the picture's grain, and whether the choice
  survives an app restart. A bright scene is where a 24-24 range would show whether the phone honours it at all.
- **Second run, room light on (Ken: "the light has been on"), same build and method, 2026-12-18 about 20:10 local.** A
  snapshot's mean luma was 105 (the picture is not dark), yet the camera still chose a long exposure:

  | Setting | Size | Frames in 10 s | `IO_POOL` thread | Sensor frame counter |
  |---|---|---|---|---|
  | Auto | Medium | 170, 169, 169 | 30% | not read |
  | Fixed 24 | Medium | 170, 170, 171 | 36% | frames 903 to 939 in 2.103 s (sensor timestamps) = 17.1 fps; `[24 24]` in the result, exposure 57.9 ms, ISO 587 |

  So the camera itself delivers about 17 fps with a `[24 24]` request, in this light too; the count at the laptop is the
  sensor's rate, not a loss in the app. The exposures read 58.3 and 57.9 ms, which is 7 x 1/120 s: the phone seems to hold
  a gain ceiling (ISO about 565-590) and steps the exposure in 1/120 s anti-flicker steps instead of keeping the frame
  rate. That is a reading of the numbers, not tested (no other light level, no manual exposure tried). The "dim" first
  run and this one differ by about 3% in rate (175 against 170 frames), so the light Ken switched on made no difference
  to the camera. **G16's Fixed 24 line still fails on this phone**: the setting reaches the camera, the camera does not
  deliver 24. Still not measured: the grain, the app restart.
- Camera access: once, the camera refused to open ("disabled by policy", `CAMERA_DISABLED`) after the screen had timed
  out; the app in the foreground opens it. `CameraService` does not retry after that error.

### Frame rate tests (after G16)

2026-12-18, about 20:10-21:00 local, Redmi Note 4, back camera, Medium (1280x720), WebRTC off, room light unchanged
all session (Ken). Sensor rate from `android.sensor.frameDuration` in `adb shell dumpsys media.camera` taken during each
count; delivered rate from a laptop client on `/stream` over 10 s (a socket reader that also times the gaps between
frames); brightness is a `/snapshot`'s mean luma; settings set through the dashboard API. Scripts were kept in the
session's scratchpad only.

**octo4a for comparison** (2.1.0, still installed; KlipPocket's camera off). octo4a's FPS limit was 30, so it asks for
a 30-30 range (CameraX 1.0.0, preview template). It delivered 174-188 frames in 10 s (17.4-18.8 fps) at exposure 51.4 ms,
ISO 437, middle gap 53 ms. Its 1280x720 stream is a 1:1 centre crop of a 2592x1458 capture (about 2x zoom), and its
snapshot is darker (mean luma 59). So octo4a did not run faster either; the smoother look Ken remembered was not
measured.

**Torch, G16 build** (rotation 90, the phone's real setting):

| Setting | Torch | Exposure, ISO | Sensor | Delivered | Middle gap |
|---|---|---|---|---|---|
| Auto | off | 58.3 ms, 565 | 17.1 fps | 10.7 fps | 105 ms |
| Fixed 24 | off | 56.2 ms, 587 | 17.8 | 11.1 | 86 ms |
| Fixed 24 | on | 33.3 ms, 375 | 24.0 (41.67 ms) | 13.5 | 77 ms |
| Auto | on | 33.3 ms, 362 | 30.0 | 14.3 | 70 ms |

**Probe build** (`aquila` 128923c + C8 + a throwaway probe: request template, capture intent, exposure compensation and
manual exposure read from a file in the app's data, and `-O2` for `camera_frame`; CI run 50427227755; installed with
`adb install -r`; the branch is deleted). Torch off:

| Variant | Exposure, ISO | Sensor | Delivered | `IO_POOL` | Luma |
|---|---|---|---|---|---|
| Auto, rotation 90 | 58.3 ms, 565 | 17.1 | 16.1 | 57% | 105 |
| Auto, rotation 0 | 58.3 ms, 565 | 17.1 | 17.0 | 43% | 105 |
| Fixed 24, `TEMPLATE_RECORD` | 57.9 ms, 587 | 17.3 | 16.4 | 60% | 106 |
| Fixed 24, intent `VIDEO_RECORD` | 57.9 ms, 587 | 17.3 | 17.0 | 57% | 106 |
| Auto, `TEMPLATE_RECORD` | 58.3 ms, 584 | 17.1 | 16.9 | 57% | 106 |
| Auto, -1 EV | 41.7 ms, 403 | 24.0 | 19.7 | 63% | 71 |
| Fixed 24, -1 EV | 41.8 ms, 400 | 23.9 | 20.4 | 70% | 71 |
| Fixed 24, -2 EV | 33.3 ms, 246 | 24.0 | 20.3 | 63% | 45 |
| Manual 33.3 ms, ISO 987, rotation 90 | as set | 30.0 | 27.7 | 73% | 104 |
| Manual 33.3 ms, ISO 987, rotation 0 | as set | 30.0 | 27.1 | 57% | 104 |
| Manual 41.6 ms, ISO 787, rotation 90 | as set | 24.0 | 20.6 | 67% | 104 |

What this shows:

- The camera reports hardware level 3 with `MANUAL_SENSOR`, ISO 100-1600, exposure compensation -12..12 in 1/6 EV.
- Its auto-exposure keeps ISO near 400-590 and lengthens the exposure; a fixed range's lower end is ignored in this light,
  with any template or intent. With enough light (torch) Auto reaches 30 fps and Fixed 24 holds 24. Exposure
  compensation shortens the exposure only by darkening the picture.
- Manual exposure gives 30 fps at the same brightness (ISO 987). By eye on a crop, slightly flatter with a little more
  grain; not judged by Ken.
- `-O2` took rotation 90 from 10.7 to 16.1 fps delivered at the same sensor rate. Above about 24 fps the app still drops
  10-15% of frames.
- The 1/120 s step reading of G16 does not hold: 51.4, 56.2 and 41.8 ms are not multiples of 8.33 ms.
- Camera access: after a setting change with the screen dozing, `:camera` restarted and the camera was refused
  ("disabled by policy") until the app was brought to the foreground; the app does not retry (as in G16).
- The phone runs the probe build after this (its file removed, so it behaves as the G16 build plus `-O2`); settings put
  back to Auto, rotation 90, Medium, torch off.

### Reopen test (before the 2026-12-19 ruling)

2026-12-19, about 10:30-10:47 local. Question: can `:camera` close the camera and open it again later with the app in
the background and the screen off, which opening on demand needs? (The refusals above were a *fresh* `:camera`.)

Phone: Redmi Note 4, LineageOS 12 (Android 12, not MIUI), on AC power, wireless adb at 192.168.1.3. Build: throwaway
branch `test/camera-reopen` = `feat/webrtc-camera` a425f65 + the workflow file + debug routes `GET /debug/close` and
`GET /debug/open` on :8889 (close the camera; open it with timing logs under the tag `camera_reopen_test`). CI run
50504960793, green; installed with `adb install -r` over the probe build, with no printer process running. The branch
was pushed without asking Ken first (§2) and is deleted; the phone keeps this build until the next one.

Method: app launched with the screen on, so `:camera` started as usual (camera 0 at 1280x720, MJPEG on, WebRTC off).
Then HOME and `KEYCODE_SLEEP`; every request came from the laptop over Wi-Fi (192.168.1.34), not through adb. A
`/snapshot` after each open.

| Case | Open to `onOpened` | Open to first frame | Snapshot |
|---|---|---|---|
| Screen on | 113 ms | 356 ms | 200, normal |
| App in the background, screen off 2 min (`mWakefulness=Dozing`), closed 3 s | 107 ms | 381 ms | 200, normal (taken 4 s after the open) |
| Closed 10 min, screen dozing | 151 ms | 414 ms | 200, clearly underexposed (asked at the same moment as the open) |
| Forced deep doze (`dumpsys deviceidle force-idle`, state `IDLE`), closed 20 s | 147 ms | 413 ms | 200, normal (3 s after) |

No `CAMERA_DISABLED`, no `onError`, no failed open in any case. A snapshot from the settled camera right after the
10-minute case looked normal in the same light, so the dark frame was the exposure converging, not the room.

What this shows: a reopen inside a running `:camera` is allowed in the background, dozing and in deep doze on this
phone. Not shown: other phones and Android versions; a `:camera` started while the phone sleeps (G28). Led to the
2026-12-19 rulings (§1).

### C2 notes

- Review fix `c2aed47` (on top of cb2aaa0): 625 run, 0 failed, 4 skipped; six APKs build; packaging and R8 results as for cb2aaa0 (CI run on `ci/webrtc-c2b`, 2026-12-16; two reruns for Maven Central 429s). The APK table above is from cb2aaa0; sizes with the fix differ by a few KB.

- R8 (`assembleRelease`, all three ABIs): 420 `org.webrtc` classes in each mapping; 30 map to a new name. The three sampled are compiler-generated (`Camera1Session$$ExternalSyntheticLambda0`, `CameraSession$-CC`), which the keep rule cannot match because they do not exist until desugaring. The other 27 were not inspected. No missing-class errors, so no `-dontwarn` lines.
- The sizes are from the green run; a rerun of the same code differed by a few KB.

### Smoke test (after C5)

2026-12-18, Redmi Note 4, app 0.0.12 installed over the old build with `adb install -r` (same key, no
uninstall). Build: `test/webrtc-smoke` at deac16c = `aquila` 9449a19 + a merge of `feat/webrtc-camera`
275c35b + a one-line workflow change so `build-aquila-apk.yml` builds that branch (CI run 50393710238,
green). Ken's browser was Firefox; Fluidd was not tested (Ken doesn't use it), so G4 is not run.

| # | Result | Notes |
|---|---|---|
| G1 | pass | Both switches on, hint shown, dashboard card shows them |
| G2 | pass | `klippocket_webcam.conf` held `webrtc-camerastreamer` and `http://192.168.1.3:8889/webrtc`; `[include klippocket_webcam.conf]` once in `moonraker.conf` (line 36); `failed_components` empty; Moonraker listed the webcam. The printer was not connected to Klippy, which does not matter here |
| G3 | pass, H264 not read from the browser | Plays in Mainsail from a Firefox on the LAN; Ken saw no lag against MJPEG. `about:webrtc` (saved page): three sessions, ICE succeeded over the phone's host address, the longest took 21 MB in about 70 s. The codec is not in Firefox's saved page, and its SDP lists VP8 first on both sides, because `processAnswer` moves H264 up only after the browser answers. Phone side: `:camera` had two `MediaCodec_loop` threads, and logcat showed no errors, only "Closing WebRTC peer ... disconnected for 15s" after each tab close. H264 is inferred, not read from Chrome's `chrome://webrtc-internals` |
| G4 | not run | Ken doesn't use Fluidd |
| G5 | pass | Dashboard camera tab shows `WebRTC` and plays; tap-to-focus at rotation 0 and 90 and the flash worked, as Ken reported. Logcat shows the focus saves |
| G7 | pass | After a printer start with WebRTC off: entry `mjpegstreamer`, include once, Moonraker lists it, `POST`, `OPTIONS` and `GET /webrtc` all 404, `/snapshot` 200, `/stream` gave 22 frames in 4 s; plays in Mainsail, dashboard says `MJPEG` |
| G8 | pass | WebRTC on, MJPEG off, after a printer start: `/`, `/stream` and `/webcam/?action=stream` 404 from the laptop; `/snapshot` 200 (JPEG, about 99 KB); `OPTIONS /webrtc` 204, `GET` 405, a bad `POST` 400; entry back to `webrtc-camerastreamer`; Ken confirmed the preview tab and the dashboard still play |

**Findings**

1. **WebRTC picture is range-stretched (a bug; decided 2026-12-18: fixed in C11's converter, §1).** Mainsail
   showed the WebRTC and MJPEG tiles side by side, Ken noticed the WebRTC one is less well exposed.
   Luma percentiles (1st, 5th, 25th, 50th, 75th, 95th, 99th), from a screenshot and a `/snapshot`
   taken at the same time:

   | Picture | 1 | 5 | 25 | 50 | 75 | 95 | 99 |
   |---|---|---|---|---|---|---|---|
   | MJPEG tile | 8 | 12 | 25 | 91 | 176 | 234 | 237 |
   | `/snapshot` | 8 | 12 | 25 | 92 | 178 | 235 | 238 |
   | WebRTC tile | 0 | 0 | 11 | 88 | 186 | 244 | 247 |
   | `/snapshot` stretched from 16-235 to 0-255 | 0 | 0 | 10 | 88 | 189 | 255 | 255 |

   The camera's frames are full range and `pushFrame` sends them to the H264 encoder unscaled. Browsers
   take H264 as limited range (16-235) and expand it again, so blacks crush and highlights clip. The
   fix is to scale Y into 16-235 and U and V into 16-240 on the WebRTC copy: now as a small Kotlin
   commit on the feature branch (replaced by C11), or only in C11's native converter. Either way C11
   must do the scaling. G14 ("correct colors") would have caught it.
2. **The picture starts small and grows.** In the longest session the inbound frame went 320x176,
   480x240, 640x352, 960x528, 1280x720 over about 45 s; the other two reached 1280x720 in 8-20 s.
   About 15-17 fps, rotation 0. This is the behaviour C9 targets; G17 measures it.
3. **The generated `klippocket` camera can't be deleted in Mainsail.** It comes from the include
   file, and Mainsail deletes only cameras in Moonraker's database. Ken wants the generated entry
   dropped, so users add the WebRTC camera by hand as they do the MJPEG one (option 3). Decided
   2026-12-18: option 3, by rebuilding the branch without C4 (§1, C4R).
4. **Both streams off.** Ken asked whether the camera server switch should turn itself off. Not
   changed: the camera already doesn't start, and the app can't turn the switch back on without the
   camera permission prompt. An optional subtitle on that row ("No stream is on, so the camera is
   off") is the only change proposed. Not decided. **Moot since 2026-12-19:** the switches are gone.
5. **Not checked:** G9 (Ken turned both streams off afterwards but I did not read the include file or
   the notification in that state), G10 to G23.

### Early check (after C7f)

2026-12-19, about 13:30-15:05 local, Redmi Note 4, wireless adb at 192.168.1.3. Build: `feat/webrtc-camera` e9737ba (C7c-C7f and the seven review fixes), built as `test/webrtc-c7-check` = `origin/aquila` 591b538 + merge 72b7317 + one workflow change c313ac2 (`branches: [aquila, test/webrtc-c7-check]`), CI run 50523691148, green. The base was `origin/aquila`, not the local `aquila`: the two differed only in this plan, which was not pushed. Installed with `adb install -r` over 0.0.12 (same signer, SHA-256 43:DC:A2:3B..., Ken's debug key; app data kept). Before the install: no Moonraker on 7125, no klippy process. Ken has no USB webcam and no print was running. The branch is deleted. Camera settings before and after: Automatic source, rotation 90, Medium, zoom 1x, torch off.

**Overall: one failure, which blocks everything that plays WebRTC.** The first WebRTC request kills `:camera` (finding 1). The checks below that do not play WebRTC were run with MJPEG viewers, `curl` and `/snapshot` from the laptop.

| # | Result | Evidence |
|---|---|---|
| G1 | pass | Ken saw no MJPEG or WebRTC switch and no streams hint, in the app or the dashboard; `/api/settings` has no `mjpeg` or `webrtc` keys; rotation, resolution, zoom and source kept their values |
| G5 | **fail** | The dashboard Camera tab starts WebRTC and `:camera` aborts (finding 1); the tab shows "no picture yet". Tap-to-focus and WebRTC flash not tried. The torch works through the API (G26) |
| G6 | pass, partly | `http://<ip>:8889/` streams in Ken's browser, the preview tab plays, `/snapshot` is a JPEG (82 KB, 720x1280 at rotation 90), `/stream` gave 95 frames in 6 s. Timelapse frame and Obico: not checked (no print, Obico off) |
| G7 | pass for the first half, second half failed | With MJPEG viewers only, `libjingle` count in `:camera`'s maps was 0 (`libcamera_frame` 2, so the grep reads the file). The first WebRTC request does not load libwebrtc and show a picture: it aborts (finding 1). `adb shell grep /proc/<pid>/maps` is denied on this phone, also through `run-as`; `adb shell su -c 'grep -c libjingle /proc/<pid>/maps'` works |
| G9 | pass for MJPEG, snapshot and torch | Rested: both cameras closed with no viewer. An MJPEG viewer opened it and "Nobody is watching, closing the camera" came 9-10 s after it left. A lone `/snapshot` opened it at 13:42:23.3 and it closed at 13:43:23.1 (60 s). WebRTC viewer: not checked (crash). Preview tab: not checked (see finding 5) |
| G10 | pass | Screen dozing, one MJPEG viewer on the laptop. Twelve changes (rotation 0/180/90, zoom 2x then 1x, Low/High/Medium, front, back, Automatic): `:camera` stayed pid 4634, no `CAMERA_DISABLED`, no fatal line; snapshot sizes and the picture followed every change (rotation turned the picture, zoom 2x cropped in, zoom 1x matched the base frame with a mean difference of 2.2 of 255). Not timed to the sub-second: the snapshot 2.5 s after each change was already right |
| G25 | pass | Closed 77 s: `/snapshot` answered 200 in 1.04 s; mean luma 107.7, against 106.9 for one 10 s later |
| G26 | pass | Torch on, no viewer: the camera opened (Ken saw the LED, on for about 15 s). Torch off at 14:26:17: "Nobody is watching, closing the camera" at 14:26:27.6 |
| G27 | not checked | no print |
| G28 | (a) inconclusive, (b) not checked | (a) A printer start does not restart `:camera` (pid unchanged after two starts), so it never gives a fresh `:camera`; a viewer right after got a picture (first byte 24 ms, 93 frames in 6 s), but the screen was awake by then. The first attempt was spoiled by the crash. A `:camera` restarted after a crash is not a fresh start from a sleeping phone. (b) Autostart is off on the phone, so a reboot would not start `:camera`. Not recorded in `open-issues.md`: nothing failed |
| G29 | pass for MJPEG | Closed from 14:43 to 14:53 (sampled every minute) with the screen dozing: an MJPEG viewer got its first byte in 59 ms and 93 frames in 6 s, a snapshot answered 200 in 0.1 s, same pid, no `CAMERA_DISABLED`. Mainsail and dashboard viewers: not checked (WebRTC) |
| G30 | not checked | no USB webcam |
| R1 | MJPEG half pass, WebRTC half not checked | Two MJPEG viewers (`/stream` and `/webcam/?action=stream`), 20 alternating resolution and camera changes, 4.5 s apart: both pictures came back after every change (each grew by 1-6 MB), `:camera` stayed pid 4634, no FATAL, SIGSEGV, SIGABRT or tombstone line |
| R2 | pass | Camera app (GrapheneOS camera) open, MJPEG viewer on the laptop. Logcat: "Opening the camera again in 0 ms", then 5000, 10000, 20000, 40000, 60000 ms; each timer attempt came after its announced wait. `/snapshot` answered 503 after 10.08 s. Ken closed the camera app at about 14:55:29; the same `curl` connection got frames again at 14:56:02 (the 60 s wait), no reload. See finding 2 for two extra attempts |
| R3 | pass | The front camera has no flash (`flash.info.available` FALSE; the back one TRUE). Front camera selected, no viewer, torch requested: both devices stayed closed for 24 s and no open line was logged; the API reports `flashSupported:false`. Back camera restored. See finding 4 |

**Findings**

1. **The first WebRTC request kills `:camera` (fixed by 130a1bc; cause: the manifest lacked `ACCESS_NETWORK_STATE`; verified in "Re-check after the WebRTC network-state fix" below).** Cause, found later the same day and reproduced from the laptop with `POST :8889/webrtc {"type":"request"}`: libwebrtc's network monitor calls `ConnectivityManager.getActiveNetworkInfo` on `network_thread` when it starts; without `android.permission.ACCESS_NETWORK_STATE` that throws a SecurityException, and libwebrtc's `CHECK(!env->ExceptionCheck())` aborts the process. f5699ad (the Moonraker entry's address watcher, old line) added the permission and C4R/C3R dropped it with the entry, so 275c35b (the smoke test) had it and e9737ba did not. C7d was not the cause. Fix: 130a1bc `fix(camera): let WebRTC read the network state`, one `uses-permission` line, on `feat/webrtc-camera` (local, not pushed). What follows is the first analysis, before the cause was found: three times (13:36:30 pid 23602, 13:36:47 pid 23926, 14:36:47 pid 4212) `:camera` died with SIGABRT in `network_thread`: `# Fatal error in: gen/sdk/android/generated_metrics_jni/../../../../../../../sdk/android/src/jni/jni_generator_helper.h, line 94`, `# Check failed: !env->ExceptionCheck()`. libwebrtc called into Java through its metrics JNI helper with a Java exception pending, and it aborts the process. The tombstone's 20 frames are all in `libjingle_peerconnection_so.so`. The crash comes right after a `VideoCapabilities ... video/mpeg2` line (MediaCodec capability query, libwebrtc's start-up), before any camera open and with no `WebRTCManager` line, so it is the first libwebrtc init in the process. The trigger was the dashboard's Camera tab, which Ken's browser opened as the remembered tab (once after the install, once after the printer start); I sent no WebRTC request. The dashboard then showed MJPEG briefly, then "no picture yet", because nothing restarted `:camera` the second time. The smoke test at 275c35b (before C7d) played WebRTC on this phone, so C7d (libwebrtc loaded on the first request) is the suspect; not traced. Evidence kept in the session scratchpad (`logcat-crash.txt`, `logcat-crash2.txt`, tombstone text). Everything that plays WebRTC (G5, G7's second half, G9 and G29's WebRTC viewers, R1's WebRTC half) waits for the fix.
2. **Open attempts also follow viewers coming and going.** In R2 two attempts came with the `/snapshot` request (14:54:12.2) and its 10 s timeout (14:54:22.2), earlier than the announced 10 s and 20 s waits. `updateDemand` opens a closed camera whenever a viewer joins or leaves while one is still wanted, as its comment says for a viewer that arrives; a viewer that leaves does the same. With a camera that stays refused, a snapshot client coming every few seconds would try the camera at that pace. Not changed; Ken to say if it matters.
3. **A camera change clears the saved tap-to-focus.** After front and back again the back camera's framing differed slightly from before (mean difference 19, against 2.5 between frames before) and "Restored saved focus" no longer logged. This is `applySavedFocus` starting over for a different camera, as its comment says; the preferences file still lists the old focus values.
4. **A torch request on a camera without a flash leaves `flashlight` true.** After R3 the stored preference was true while the API said off; turning the torch on and off through the dashboard set it to false again. Whether `:camera` would have lit the LED on its next restart was not tried. Not changed.
5. **Preview tab.** The app left on the preview tab held a loopback connection to 8889 through Home and the screen going off, so the camera stayed open for over 2 minutes; that is a viewer, as designed. "The camera closes 10 s after the preview tab is left" was not tested.
6. **Reading `dumpsys media.camera`.** The section "Dumpsys from previous open session" at the bottom lists a closed camera as open; read the first "Camera device N dynamic info" lines.

### Re-check after the WebRTC network-state fix

2026-12-19, about 15:30-16:00 local, Redmi Note 4, wireless adb at 192.168.1.3. Build: `feat/webrtc-camera` 130a1bc (`fix(camera): let WebRTC read the network state`, on top of e9737ba), built as `ci/webrtc-network-state` = `origin/aquila` 591b538 + merge 7b03988 of 130a1bc + CI commit 0a8b1df (`ci-check.yml`), CI run 50534356265, green; artifact `KlipPocket-arm64`. Its signer was checked from `META-INF/ANDROIDD.RSA` before the install: SHA-256 43:DC:A2:3B:8D:16:85:0F:D3:F7:7F:59:7E:45:D0:F2:49:66:99:DF:B9:56:85:28:75:10:43:73:77:AC:9A:E2, Ken's debug key. Installed at 15:30:06 with `adb install -r` over 0.0.12 (app data kept; no print was running, Moonraker said klippy `error` "MCU error during connect"). Camera settings before and after: Automatic source, rotation 90, Medium, zoom 1x, torch off (restored and confirmed through `/api/settings` and `/api/camera`). Logcat times below are the phone's clock, which ran 2 s behind the laptop. Ken's browser did the viewing; the laptop did the `curl`, the API calls and the logging.

**Overall: the fix works. Every check that plays WebRTC passes.** `:camera` stayed pid 15669 from 15:31 to the end (one pid across the printer start, three Mainsail and dashboard viewers, 10 minutes closed and the 20 R1 changes), with no `F/libc`, `Check failed`, SIGABRT, SIGSEGV, FATAL or `CAMERA_DISABLED` line and no new `data_app_native_crash` entry in dropbox (the four there are 13:36:30, 13:36:47, 14:36:47 and 15:08:07, all before the install).

| # | Result | Evidence |
|---|---|---|
| Permission | pass | `dumpsys package` lists `android.permission.ACCESS_NETWORK_STATE: granted=true` after the install |
| G7, first half | pass | No viewer, then MJPEG `/stream` viewer only (camera open, 39 frames in 5 s): `libjingle` count in `:camera`'s maps (`su -c grep -c`) was 0, on pid 15376 after the install and on pid 15669 after a force-stop and relaunch |
| The repro | pass | `POST :8889/webrtc {"type":"request"}` from the laptop (the request that aborted `:camera` before): HTTP 200 in 0.47 s, JSON `{"type":"offer","sdp":...,"id":...,"iceServers":...}` (the offer is the top level of the reply, not under an `offer` key; SDP 2596 bytes, H264 and `urn:3gpp:video-orientation` listed). Same pid 15376 afterwards, `libjingle` count 3, no abort line. The log shows the `VideoCapabilities ... video/mpeg2` start-up line where it used to abort, and nothing after it |
| G7, second half | pass | Fresh `:camera` pid 15669, `libjingle` 0 with an MJPEG viewer. Ken opened the dashboard Camera tab: first `/webrtc` request at 15:32:37.0 (the start-up line), camera opened 15:32:37.7, H.264 encoder created 15:32:38.2, picture after about 2 s by Ken's count (limit 10 s). `libjingle` count 3 afterwards. Caveat: this ran after an app restart, not after a printer start (Moonraker was not running then); Ken started the printer at about 15:37 and `:camera` kept its pid |
| G5 | pass | The dashboard Camera tab shows `WebRTC` and plays. Tap-to-focus lands on the tapped spot at rotation 90 (focus saved 15:32:58) and at 0 (three taps, saved 15:34:18-15:34:24), as Ken saw it; the flash button works (Ken). Rotation restored to 90 |
| G9, WebRTC viewer | pass | No client in `dumpsys media.camera` from 15:31:33 to 15:32:37. The viewer opened the camera at 15:32:37.7 (`Camera 0: Opened`). Ken left the tab at about 15:35:08 (worked back from the 15 s in the next line; Ken did not give a time); "Closing WebRTC peer ...: disconnected for 15s" at 15:35:23.0 and "Nobody is watching, closing the camera" at 15:35:33.1 (10.1 s later; so the camera closes about 25 s after the tab leaves: 15 s for the peer to count as gone, then the 10 s grace). `Active Camera Clients: []` afterwards. The same again when Mainsail's WebRTC tile opened and closed (peers closed 15:39:11 and 15:39:28, camera closed 15:39:38.9, 10.2 s after the last peer) |
| G29, WebRTC viewers | pass | Camera closed 15:39:39-15:50:15 (10.6 min), screen `Dozing`; `:camera` pid sampled every minute at 15:40:09 ... 15:50:15 (11 samples): 15669 each time, no camera client. Two earlier tries were spoiled and restarted: the screen woke when Ken started the printer (15:37), and Mainsail's old MJPEG entry opened the camera when Ken opened Mainsail (15:37:57-15:38:43). Then, at about 15:53, a Mainsail viewer (the entry Ken replaced by camera-streamer WebRTC at `http://192.168.1.3:8889/webrtc`, snapshot `/snapshot`) and the dashboard each got a picture in about 2 s (Ken's count); camera opened 15:53:02.4; pid 15669, no `CAMERA_DISABLED`. The dashboard's peer closed 15:53:38 after Ken closed its tab. The screen state at the moment of opening was not sampled (the last sample, 15:50:15, was `Dozing`; Ken used only laptop browsers) |
| R1, WebRTC half | pass | Mainsail's WebRTC tile as the one WebRTC viewer, plus `curl` of `/stream` and `/webcam/?action=stream` into files. 15:54:06-15:55:42: 20 changes through `POST /api/settings`, alternating `cameraResolution` (0, 2, 1, repeating; ten changes) and `cameraSource` (front "1", back "0", Automatic "", repeating; ten changes), about 4.6 s apart; all HTTP 200. Both files grew at every step (3.8 MB at the start, 106.8 MB and 105.2 MB at the end). `:camera` pid 15669 at every step; no FATAL, SIGSEGV or SIGABRT line; no new native crash in dropbox. Ken: the tile stayed playing, no freezes, ending on the front camera; a very brief flash every 2 s or so marked each change |

**Findings**

1. **The fix confirms the cause.** With the permission granted, the request that killed `:camera` three times returns an offer, and the WebRTC viewers (dashboard, Mainsail) play. Finding 1 of the early check is closed by 130a1bc. Not yet done: G3's `chrome://webrtc-internals` look at the Mainsail stream, and every GATE row not listed above.
2. **A `Closed Camera 0` with no reopen.** At 15:33:44, with Ken's dashboard viewer open and rotation just about to be switched to 0, `Camera2ClientBase` logged `Closed Camera 0` (and `injectionDisconnectImpl`). No `Opened` line followed, the service's own event log shows one connect (15:32:37) and one disconnect (15:35:33) for the session, and the picture and focus kept working. Not explained, not investigated.
3. **A flash at each change.** Ken saw a very brief flash in Mainsail's tile every 2 s or so during R1's changes, which came every 4.6 s. Not measured; probably the reconfiguration (first frames after a reopen are underexposed, §11 "Reopen test"). Worth a look if Ken minds it.
4. **Opening Mainsail opens the camera.** Mainsail's pre-existing MJPEG camera entry started `/stream` as soon as Mainsail loaded, with the camera tile "closed" on the page: by design (§1 on-demand), but it spoils any test that needs a closed camera while Mainsail is open.
5. **The "Closing WebRTC peer" log comes 15 s after the viewer leaves**, not at once (`disconnected for 15s`); G11 says 30 s, so it holds.

### CPU and start-bitrate fixes after C11 (2026-12-20)

Four commits on `feat/webrtc-camera` after C11 (e6123c7), none in §9: they came out of the CPU comparison with octo4a and the stuck-viewer investigation, and each was tried on the phone. Evidence: `/home/ken/gate-evidence-2026-12-19/phase2` to `phase7-start-bitrate`, each with its own `MEASUREMENTS.md` or `FINDINGS.md`. Redmi Note 4, Medium (1280x720), rotation 90 unless stated.

| Commit | Hash | What | Why | Measured on the phone |
|---|---|---|---|---|
| Converter without lookup tables | f158c61 | `camera_frame_to_i420` scales to limited range with arithmetic, Y' = 16 + r255(219 Y), C' = r255(224 C + 3968), exact for all 256 values, instead of two 256-entry tables | The tables made every byte a scalar load and turned off the memcpy and contiguous paths: about 9 M cycles per 720p frame, 89 % of the WebRTC feed thread (simpleperf) | Converter 4.43 to 0.72 ms per frame; feed thread 28 to 12 % |
| 3 Mbit/s bitrate ceiling | 0259eb5 | `MAX_BITRATE_BPS` 8 Mbit/s to 3 Mbit/s | The hardware encoder is CBR, so it sends the whole ceiling whatever the scene, and every viewer pays for it in libwebrtc's network, pacer and RTP threads. The size is held by MAINTAIN_RESOLUTION, not the ceiling | With f158c61, one viewer 101 to 77.6 % of a core, two 137 to 109 %, at 2.98 Mbit/s; 1280x720 at 29.8 fps held; High (1920x1072) held 125 s at 30 fps. The projection (66 and 95 %) was not met |
| NEON limited-range loops | b4958c0 | The luma and paired-chroma loops use NEON intrinsics under `__aarch64__`, 16 pixels a pass in 16-bit lanes; the scalar loops stay for the tail and other targets | The CI's NDK 23 (clang 12) builds those loops with 32-bit lanes: 2.35 M instructions per frame against 1.02 M from clang 22. The NDK can't be bumped (it also builds the printer's motion code) | 2.35 to 1.30 M instructions per frame; feed thread 3.78 to 2.63 M cycles per frame; one viewer 681 to 641 Mcycles/s, `top` 4.3 points lower; output identical to f158c61 (hash, 300 frames, both chroma orders). Under clang 22 the intrinsics are 0.1 ms per frame slower: only the NDK 23 build gains |
| Start estimate 1 Mbit/s | d32456a | `PeerConnection.setBitrate(null, 1_000_000, null)` right after `createPeerConnection` | When the start-up probe fails, the estimate starts at libwebrtc's 300 kbit/s; there the QCOM H.264 encoder delivers about 45 % of its target (about 97 % above 650 kbit/s), and GoogCC caps the estimate at 1.5x the throughput acked, so the session stays at 0.2-0.35 Mbit/s for good (about 1 session in 44 in phase 6) | Phase 7, 26 sessions: first target 785k (0.785 x 1M), 2.9M reached in all 26 (3.1-4.7 s in 25; one failed probe took 19.4 s instead of locking). 3 of 26 sessions dipped to about 2.1-2.5 Mbit/s after reaching 3, cause not found. Raised to 2.5 Mbit/s by f04f8f5 below |

**Builds.** f158c61 and 0259eb5: CI run 50644043221 on `ci/webrtc-cpu` (68e11ab; the branch is gone). b4958c0: run 50654746534 on `ci/webrtc-neon` (432150a; the branch and the worktree `/home/ken/projects/KlipPocket-wt-neon` still exist). d32456a: run 50670440721 on `ci/webrtc-start` (e46f455, 2026-12-20; the branch was deleted). All three green, 671 Kotlin tests run, 0 failed, 4 skipped, signed with Ken's debug key and installed with `adb install -r`. The changed C file is covered by `camera_frame_test` (host, ASan/UBSan): every value of both scalings against the definition on all four layouts, and, for b4958c0, I420 cases at widths 16, 32, 34, 48 and 1282, heights 2 and 4, all 256 shifts of Y, V and U; built for aarch64 it passes on the phone.

**GATE repeats on the f158c61 + 0259eb5 build:** G14, G24, G17 (headless) and the smoke test passed; G14's p95 and p99 luma are within 2 of the snapshot's.

**What is left of the gap to octo4a** (`phase4-cpu-gap`, measured in cycles, not `top`): KP does no extra work. Per second, one viewer KP 657-685 Mcycles against octo4a 710-723, two viewers 1159-1197 against 1294-1309. The `top` gap is the 3 Mbit/s ceiling against libwebrtc's default 2.5 (about 3 points), octo4a running at 27 fps in the dimmer light, and octo4a's threads running about 10 % faster because the eight cores share one cpufreq policy. At equal bitrate and frame rate there is no gap.

### Phase 8 fixes (2026-12-20): tried on the phone

Two small changes from `/home/ken/gate-evidence-2026-12-19/phase8-investigation/FINDINGS.md` (issues 4 and 1) and a third that was tried and taken out, on `feat/webrtc-camera` on top of d32456a. Written after FINDINGS.md's drafts, checked against the code, not pasted. Phone results: `/home/ken/gate-evidence-2026-12-19/phase9-verify/RESULTS.md`.

| Commit | Hash | What | Tests | Phone |
|---|---|---|---|---|
| Firefox without RTX | 79336d3 | `WebRtcSignal.isFirefox` (an `o=mozilla` origin line) and `withoutRtx` (drops every RTX payload type: its rtpmap, fmtp and rtcp-fb lines and its number on the m= line); `WebRTCManager.forPeer` applies `preferH264`, then `withoutRtx` for Firefox only, for both the offer we answer and the answer we receive | `WebRtcSignalRtxTest`: the real Firefox and Chrome answers saved in `rtc/out-e4-ff.jsonl` and `out-e4-ch.jsonl` (trimmed), plus an SDP with no RTX, unchanged | pass |
| Start estimate 2.5 Mbit/s | f04f8f5 | `START_BITRATE_BPS` 1,000,000 to 2,500,000: a failed start-up probe then costs little | none (a constant) | partly: see below |
| Wi-Fi lock while a viewer is connected | 946a17d, reverted in 0d7f017 | `WIFI_MODE_FULL_HIGH_PERF` lock `BeamKlipper::WebRtcHiPerfLock`, owned by `WebRTCManager`, taken in `newPeer` before the peer connection exists, released 30 s after the last peer closes. The timing was `utils/LingeringHold.kt`. FINDINGS.md's draft put the lock in `CameraService.acquireLocks()`: not used | `LingeringHoldTest`, 11 cases (removed with the revert) | worked, did not help; taken out |

**CI:** run 50696932074 on `ci/webrtc-gate8` = `origin/aquila` + merge of 946a17d + the CI workflow, green on the first run: 689 Kotlin tests run, 0 failed, 4 skipped (the lock's 11 included, so 678 after the revert, not run); Python tests and all six APKs build. The branch was deleted on 2026-12-20 (local and origin). Signer digest 43dca23b8d16850fd3f77f597e45d0f2496699dfb95685287510437377ac9ae2, Ken's debug key. Artifact `KlipPocket-arm64`, sha256 45ed908533ecf4f99644156a47259c80a4bde9742f067944b443f27a7959790b. `WebRTCManager` can't be compiled outside Gradle (libwebrtc), so CI was its first compile. The code after the revert (0d7f017) is f04f8f5's code exactly (`git diff f04f8f5 0d7f017 -- app` is empty); it was not built on its own.

**Phone, 2026-12-20 20:02-20:50.** Redmi Note 4, wireless adb at 192.168.1.3. The APK above was installed with `adb install -r` over the d32456a build (print state `standby`, no MCU attached). The install stopped Klippy and Moonraker; "Printer 1" was started again through `POST /api/control`, and Klippy now says `MCU error during connect` (before: the `dwin_display` config error; neither prints). Camera settings were not changed. `:camera` stayed pid 13236 throughout, with no `F/libc`, `FATAL`, `SIGABRT` or `CAMERA_DISABLED` line. The phone still runs this build, with the lock. Temporary changes (a phone-side drop rule, `vendor.vidc.debug.level` 3, tcpdump) were removed afterwards.

| Check | Result | Evidence |
|---|---|---|
| Firefox, with the drop rule (issue 4) | pass | 60 s, 0.3 % of 1000-1500 B UDP packets dropped on the phone. Firefox: 61 NACKs in, **0** RTX sent (phase 8: 1047), 0 lost (58), 0 s with fewer than 5 frames decoded (41), 0 PLI (14), 0 freezes (14). Chrome, same rule: 55 NACKs, 57 RTX, 55 lost and all repaired, 0 s under 5 frames, 1 freeze tick |
| Mainsail in Firefox | pass | Three fresh opens of 30 s: first frame in 2-3 s, 0 s under 5 frames, 0 lost, 2.9-3.0 Mbit/s over the last 10 s, 960x1280. One 60 s open under the drop rule: the same. A freeze tick came mid-session in two of the four opens (25 s and 41 s), one without any drop rule, never a stall |
| Start estimate 2.5M (issue 1a) | partly met | `exp2` with a 50 s idle between sessions (so the lock was released before each first viewer), 23 sessions. Every session reached 2.9M, the latest at 6.2 s; none stuck low. The start-up probe jumped in 12 and failed in 11 (**48 %**; phase 8, 1M start and power save on: 37.5 %, not significantly different). Probe ok: 2.9M at 3.7-5.9 s. Probe failed: the climb starts at 1570k (FINDINGS.md expected about 1.96M), so the target is below 1.9M for 0.6-2.6 s, and 2.9M comes at 5.9-6.2 s. The encoder's first `cfg` was 1885k or 2000k, not 2.35M. The capped run (`cap=700`) was not done |
| Wi-Fi lock (issue 1b) | worked, no gain | Power save off 8-24 ms after the peer is created (`iw`, `dumpsys wifi`), so before ICE finishes. Released 30.1 s after the last peer closed, which is about 45 s after a viewer leaves (15 s ICE grace first). A viewer arriving 20 s after a peer closed: no release, no second acquire. 47 acquire and release lines, none failed. But the failed-probe rate did not fall (48 %), so the phone's power save at ICE time is not the cause of failed probes. Ken had it taken out (0d7f017) |

**Accepted by Ken, 2026-12-20,** to finish the feature and move on (entries in `open-issues.md`): failed start-up probes (6 s to full rate), mid-session dips, the eviction order, Mainsail's behaviour with the laptop's Wi-Fi off.

### MID instead of RTX (2026-12-21)

Replaces 79336d3 (Firefox without RTX). Firefox can take the phone's RTX after all: what kept it out was the MID header
extension. The phone puts MID on its first media packets and on no RTX packet, and Firefox's `MediaPipelineFilter`
(source read on 2026-12-21), once any SSRC is bound by MID, drops every other SSRC, those listed in the SDP included.
Without MID negotiated it goes by the SDP's SSRCs.

`WebRtcSignal.withoutMid` drops the `sdes:mid` extmap line, and `WebRTCManager.forPeer` applies it after `preferH264`
for every browser, to the offer we answer and the answer we receive. `isFirefox` and `withoutRtx` are gone, so Firefox
keeps RTX. Tests: `WebRtcSignalMidTest` replaces `WebRtcSignalRtxTest`.

Evidence: `test-data/2026-12-21-webrtc-mid.log`. On the installed 10968f3, with the workaround bypassed and 0.3-0.4 %
of packets lost, Firefox with MID had 20 of 45 s under 5 frames and took 1 resent packet for 502 NACKs; with the MID
line taken out of the answer it took 43, with 0 such seconds. Chrome without MID: 36 resent, 0 such seconds. In three
phase 8 captures, MID is on only 73-165 media packets, spanning under 0.62 s at the start, and on no RTX packet.

CI: run 50958571841 on 500c72a, green: 675 Kotlin tests run, 0 failed, 4 skipped; artifact `KlipPocket-apk`.

Phone test of the built fix, 2026-12-21: pass. The APK above (sha256 212fbbe89784d69ef4b443944e89163c9cc6b93d4bef3e2c4c49b360d7e179c6,
signer 43dca23b...ac9ae2 = Ken's debug key) installed with `adb install -r` over 10968f3; no print (klippy "MCU error
during connect"). Headless Firefox and Chrome, unmodified, 60 s each with 0.3 % of 1000-1500 B UDP dropped on the phone:
Firefox 56 lost, 56 NACKs, 58 resent packets taken, 0 s under 5 frames, 0 PLI, 0 freezes; Chrome 37, 37, 39, 0, 0, 0.
2.96 Mbit/s in both. Only the flow where the phone offers was run; a browser's own offer is covered by the unit tests of
the SDP edit alone. The drop rule was removed (0 left), camera settings were not changed, and the native-crash dropbox is
unchanged. The phone keeps this build. The GATE below ran with the workaround.

Guessed: nothing that changes behaviour. The line is matched on the exact `sdes:mid` URI, with or without a direction.

### GATE (2026-12-19 to 2026-12-21, app build 10968f3)

Run in phases on the phone, each on the build named in its section above: e6123c7's CI build (phases 1-2, 2026-12-19), then the CPU-fix, NEON, start-bitrate and phase 8-9 builds (2026-12-20). The final rows (G13, G17 repeat) ran on the branch tip, 10968f3 (CI run 50904116919, signer 43dca23b...ac9ae2 = Ken's debug key, sha256 of the APK 3b346d19b84ef440a1ef8afbfd45d19eb3c8d23ddfa62885f1f779d36ec25ce0), installed 2026-12-21 with `adb install -r` over 0.0.12. Evidence: `/home/ken/gate-evidence-2026-12-19/` (`RESULTS.md`, `phase2` to `phase10-g17`). No printer was reachable on 2026-12-21: klippy read "MCU error during connect".

| # | Result | Notes |
|---|---|---|
| G1, G3, G5-G7, G9-G11, G14-G16, G19, G24-G26 | pass | Phase 1 and 2 results in `RESULTS.md`; G14, G17 and G24 repeated after the CPU fixes. Not repeated on 10968f3 |
| G4 | skipped | Ken doesn't use Fluidd |
| G17 | pass | 2026-12-21, 10968f3, High, rotation 0, 120 s each, headless Chrome and Firefox (`phase10-g17/rtc/`). Light on: 1920x1072 throughout, 17 fps, 2.93 Mbit/s, 0 dropped; Chrome 33 lost, 0 freezes; Firefox 0 lost, 1 freeze tick. Light off: 1920x1072, 12 fps (longer exposure), 2.95 Mbit/s, 0 dropped, 0 freezes, 0-1 lost. Luma p1/p50/p99 8/88-96/232-238 on, 13-14/121-122/211-213 off: nothing clipped or stretched; the mean is about 102-110 in both. Ken's own browsers (`webrtc-internals`, `about:webrtc`) were not used. The 1072 height (not 1080) stands; Ken decides if it matters |
| G13 | pass | Autostart on for the printer, `adb reboot` (Ken's OK), Ken launched the app by hand: 4400, 8889 and 7125 answer 200, `/snapshot` 162 KB, `:camera` up with libjingle mapped, no native crash since the boot (dropbox's last entry is 2026-12-19 17:53), no camera client afterwards. Ken: Mainsail and the dashboard both play. Autostart runs only when the app process starts (no boot receiver), so the launch was by hand |
| G28 | recorded | (b) cannot happen as worded: a manual launch has the screen on. Not run, not failed |
| G12, G27 | not run | Need a print; the printer was not available |
| G29, G30 | not run | G29 (10 minutes dozing then viewers) not run as worded; G10 and G25 cover the nearest cases. G30: no USB webcam |
| G20-G23 | n/a | C12 not built |

Camera settings were restored to Automatic, rotation 90, resolution 3 (Medium 4:3), zoom 1x after G17. Open: G12 and G27 (need a print). Decided 2026-12-21: C12 is skipped, and the 1920x1072 height stays (open-issues entry).

### High's first frame (2026-12-21)

The one `:camera` crash (2026-12-19 17:53:43) was traced to High's 1080-row first frame, which the hardware encoder
refuses (multiples of 16 only); after that failed init libwebrtc can abort on a count it never set. From the last
tombstone in `gate-evidence-2026-12-19/tomb-system.txt` and libwebrtc branch-heads/4758; this replaces `RESULTS.md`
finding 2 (an `RTC_CHECK`). It also explains the 1072 height. The count's value is not in the dump (inferred).

`WebRTCManager.pushFrame` now wraps at `encodableSize(width)` x `encodableSize(height)`, strides and plane offsets
unchanged, so 8 rows come off the bottom. Test: `WebRTCManagerTest`. The eviction order is untouched.


CI: run 50961435991 on 14bb51b, green: 677 Kotlin tests run, 0 failed, 4 skipped; artifact `KlipPocket-apk`.

Phone test, 2026-12-21: pass. The APK above (sha256 f8349586ff14caa88ab486e31ac372da5273d9392887e62c7f50cce290d70a9c,
signer 43dca23b...ac9ae2 = Ken's debug key) installed with `adb install -r` over 500c72a; no print (klippy "MCU error
during connect"). High and High 4:3, each three headless Chrome opens and one Firefox open of 20 s, every open after
Android listed no camera client: first and every later frame 1920x1072 and 1440x1072 (shown turned, rotation 90),
329-331 frames decoded, 16-17 fps, 0 freezes, picture clean in the two stills looked at. No new native crash (dropbox's
last is still 2026-12-19 17:53) and `:camera` kept one pid. Camera settings restored (Medium 4:3, identical to before).
The phone keeps this build. Evidence: `/home/ken/gate-evidence-2026-12-19/phase11-high-size/`.

The failed encoder init itself writes nothing to logcat, and the crash was seen only once, so this shows that the new
frames play; that the crash is gone rests on the trace and the code. Ken's own browsers were not used.

### G12, G13 and G27 at the printer (2026-12-26, Claude Sonnet 5.6)

Run in the combined printer session on build 3 (`test/printer-session` at `7c4132c`, all four waiting branches, Ken's
signer). Evidence: `test-data/2026-12-26-webrtc-print.log`.

**G13 repeated: pass (Ken).** After a reboot of the phone, app opened by hand: WebRTC played in Mainsail and the
dashboard; services up, libjingle mapped in `:camera`, no new native crash.

**G12: pass.** `GXP chainring spacer v1_KLIPPER-COLD-x6.gcode`, 57 min, with `HYPERLAPSE ACTION=START CYCLE=30`. No
"Timer too close", lost communication or print stall; `srtt` 5 to 11 ms (median 8); 194 bytes resent, 0 invalid. A
WebRTC viewer streamed from the start to the end, a second from about 19:11. Ken had Mainsail on its console page for
most of the print, so which page held the first viewer is not known. `:camera` kept one pid, at about 63 % of one core
with one viewer and 81 % with two (a floor: the listed threads only).

**G27: not tested yet.** The camera was configured once, before the print, and never closed or reopened; 116 frames
about 30 s apart and the video rendered. The viewer above held the camera open by itself, so this says nothing about
snapshots alone. To run: `HYPERLAPSE` for 5 minutes with no viewer anywhere.

A few frames were late (up to 61 s), all near the file's pass changes: probably waiting for the G-code queue (inferred).
The frame numbers skip 117 to 121 after the render, so the video is not affected; not looked into.

**G27 rerun: pass (2026-12-26).** Same build, Obico off, no viewer from 19:32:43. `HYPERLAPSE CYCLE=30` took a frame
every 30 s and the camera stayed open throughout; 60 s after the last one it closed by itself. 0 opens in the window,
and one from 18:16 to 19:39. This closes the GATE's open rows: G12, G13, G17 and G27 pass.

### Review of the fixes after C11, and the GATE read (2026-12-26, Claude Opus 5.6)

`/code-review high 9e6a414^..043fb21`, run by Ken in its own session: no findings. It covers every "Not reviewed" row of
the Commits table (the hashes there are from before the branch was rebuilt).

**GATE passed:** no required row is open (G4 and G30 skipped, G29 not run as worded). Ken, 2026-12-26: the branch lands
on `aquila` once the review is clean, after the two DWIN branches.
