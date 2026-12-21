# Plan: WebRTC camera for KlipPocket

Model: Claude Sonnet 5.5

Port the WebRTC camera from Ken's octo4a fork to KlipPocket's camera server on port 8889, next
to MJPEG and snapshots, and let the 4400 dashboard play WebRTC. No new switches: the camera opens
only while someone watches, and camera settings apply without restarting the camera process
(ruling 2026-12-19, §1). Users add the WebRTC camera to Fluidd and Mainsail by hand, as they do the
MJPEG one (ruling 2026-12-18, §1). The work is headed upstream to
Brozinga/KlipPocket; Ken decides about the pull request after the on-device GATE (§10) passes.

Context: `aquila-plan.md` §5 and Phase 3.

## 1. Decisions

From Ken's handoff (2026-12-08):

- Dependency `com.infobip:google-webrtc:1.0.0035529`, the version tuned on this phone. Not the
  newer 1.0.48246t.
- Both signaling flows: client offers (`offer` → `answer`), and server offers (`request` → server
  offer → client `answer`, plus `remote_candidate`).
- ~~Two switches, MJPEG and WebRTC, both on by default.~~ Withdrawn 2026-12-19, see below.
- License: Ken decides before any PR, not before coding (§5).

From Ken's answers (2026-12-08):

- ~~Registration: an include file~~ and ~~one listed camera, WebRTC preferred~~: both withdrawn
  2026-12-18, see below.
- ~~**MJPEG off** stops the MJPEG stream for LAN clients (404).~~ Withdrawn 2026-12-19 with the
  switches: the MJPEG stream is always served, to the LAN too, as upstream has it.
- **Dashboard (4400): WebRTC, with MJPEG as the fallback.**
- **Preview tab: stays on loopback MJPEG.** Ken rarely uses it; the dashboard is his main UI.

From Ken (2026-12-17):

- **The MJPEG rotation fix rides on this branch** as C7, because C2 rewrote the encode path it
  touches. It is its own upstream commit. Whether it joins the WebRTC PR or goes as a separate PR is
  decided at PR time; it does not depend on WebRTC.
- ~~**A camera frame-rate setting, Auto or fixed 24 fps**~~ (C8): built, then dropped 2026-12-18,
  see below.

From Ken (2026-12-17, after an efficiency review of C2 and octo4a's camera history). The goal of
WebRTC is to take work off the CPU so High (1920×1080) at full frame rate is usable:

- **C7 is a native one-pass converter**, not a Kotlin rotate after the copy. It turns the frame while
  copying it out of the camera's buffers, as octo4a `38e4401` does (which replaced exactly such a
  Kotlin pass). It also honours row and pixel strides (§7, pre-existing issues).
- **Three more commits** (§6 items 18-20): C9 keeps the WebRTC stream's resolution, C10 reuses the
  MJPEG output buffer, C11 hands WebRTC a frame libwebrtc encodes without converting.
- **Feeding the encoder from a GPU surface** (zero CPU copies) gets its own spec. Whether it is
  built is decided from G18's numbers, after C11.

From Ken (2026-12-17, the GPU-surface spec, C12):

- **Built only if G18 shows** less than the camera's frame rate with one viewer, or `:camera`'s
  busy threads together above about half of one core.
- **WebRTC gets its own resolution setting**, the same presets as Camera resolution (five after C8b), default Medium (safe for
  weaker phones' encoders; Ken picks High).
- **MJPEG keeps the Camera resolution setting**, which now sizes MJPEG, snapshots and timelapse
  only; a hint says so.
- ~~**The camera session is fixed per start.** WebRTC off: today's one-output session. On: two
  outputs, WebRTC's fed every frame and dropped while nobody watches.~~ Changed 2026-12-19 with the
  switches gone: no WebRTC viewer, one output; a WebRTC viewer, two (§9 C12). A camera that refuses
  two outputs (some USB webcams) falls back to C11's CPU path at the MJPEG size.

From Ken (2026-12-18, after the smoke test, §11 finding 3):

- **No generated Moonraker camera entry.** The app writes no `[webcam]` section, no include file and no
  line in `moonraker.conf`, and picks no LAN address. Users add the WebRTC camera by hand in Mainsail
  or Fluidd (camera-streamer WebRTC, `http://<ip>:8889/webrtc`), as they already add the MJPEG one.
  Why: a camera from config can't be deleted or edited in Mainsail; upstream users would get a second
  tile next to their own camera and an edited `moonraker.conf`; the stale-address handling had grown
  a network watcher and Moonraker restarts; and it was about a quarter of the branch. A third switch
  for it was considered and rejected: it keeps all of that and adds a setting.
- **The branch is rebuilt without C4** (C4R, §9), not reverted: f5699ad mixes C4 hardening with C3
  fixes, and the upstream PR should not add code only to delete it. The old tip stays reachable as
  `archive/feat/webrtc-camera-c4`.

From Ken (2026-12-18, the range-stretched WebRTC picture, §11 smoke finding 1):

- **Fixed in C11's native converter**, not as a Kotlin commit now: the scaling rides the copy C11
  already makes, at almost no cost, where a Kotlin pass would turn today's bulk copy into a per-byte
  loop on `IO_POOL`. Until C11 the WebRTC picture stays stretched; that is known, not a finding.

From Ken (2026-12-18, 4:3 sizes):

- **Two 4:3 sizes in the Camera resolution setting**, 1280×960 and 1440×1080, as new entries after
  High (C8b, §6 item 21). No separate aspect setting: the fewest places touched. On this branch, as
  its own upstream commit, next to C7b.

From Ken (2026-12-18, after the frame-rate tests, §11 "Frame rate tests"):

- **C8 is dropped.** On the Redmi the camera's auto-exposure holds ISO near 590 (of 1600) and
  lengthens the exposure instead, ignoring a fixed range's lower end; in good light a 24-24 range
  only caps it at 24 where Auto gives 30. The record template and the video intent change nothing.
  The commit (f19fcc0, never pushed) is kept as the tag `archive/feat/webrtc-camera-c8`.
- **Dim-light frame rate is answered with light on the bed**, not software. Manual exposure (33 ms,
  ISO about 990) gave 30 fps at the same brightness, but an app-run exposure loop is not built.
- **C7b: the converter is built with `-O2`.** Debug builds (Ken's CI APKs) compiled it at `-O0`; at
  rotation 90 that dropped every other frame. Its own upstream commit, after C7.

From Ken (2026-12-19, after the reopen test, §11 "Reopen test"). Goal: leave upstream's UI as it is.

- **No MJPEG and WebRTC switches.** The branch is rebuilt without them (C3R, §9), not reverted, as C4R
  did: the upstream PR should not add settings only to delete them. The old tip stays reachable as
  `archive/feat/webrtc-camera-switches`. Both streams are always offered while **Enable camera
  server** is on; MJPEG is served to the LAN as upstream serves it.
- **The camera opens only while someone watches** (C7e, §8.12), as octo4a does, in the same PR as
  WebRTC: with no off switch, this is what keeps WebRTC and the camera cheap. A viewer is an MJPEG or
  snapshot client, a connected WebRTC peer, or the torch being on (Ken uses it rarely, so keeping
  the camera open while it is lit costs little). The camera closes **10 s** after the last stream
  viewer leaves and **60 s** after the last snapshot, so periodic snapshots (timelapse, Obico,
  OctoEverywhere) don't reopen it each time.
- **A snapshot that finds a cold camera waits for the exposure to settle** (C7f), at most about 2 s.
  The reopen test's first frame was clearly underexposed.
- **libwebrtc loads on the first `/webrtc` request** (C7d) and stays loaded for the life of
  `:camera`. Users who never use WebRTC never load it.
- **Camera settings apply in place** (C7c, §8.10): camera choice, rotation, resolution and zoom
  reach the running `:camera` instead of restarting it. Why: a restart with the screen dozing gets
  `CAMERA_DISABLED` and never retries (§11 G16 and "Frame rate tests"), while a reopen inside the
  running process works (§11 "Reopen test"). Its own commit, before on-demand, so on-demand builds on
  one reopen path.
- **A refused open is logged and retried when the next viewer arrives.** No fallback to a restart.
  **Amended 2026-12-19 after the C7c-C7f review (Ken: "go with your recommendations"):** while someone
  watches, a failed camera (refused open, error, disconnect, failed session) is also tried again by
  itself: at once, then after 5 s, doubling up to 60 s; the count starts over once the camera has run
  10 s. A snapshot with no frame after 10 s is answered 503. Why: a stream that died froze its viewers
  (the dashboard relay keeps one connection) and waiting snapshots leaked a thread each. (e9737ba)
- **A fresh `:camera` started while the phone sleeps** (printer start from the dashboard, boot
  autostart) is not fixed here. GATE G28 measures it; it goes to `docs/dev/open-issues.md`, and is
  fixed only if it fails and the fix is cheap.
- **Order:** C3R, then C7c-C7f, then C6 (moved: it documents the final behaviour), then C8b-C12. G18's
  CPU numbers are then measured with the final camera lifecycle. C12's session rule becomes "no WebRTC
  viewer, one output" (§9 C12), to be specced in detail when C12 is built.

Assumptions (say so if wrong):

- ~~The two new switches sit under **Enable camera server**~~ and ~~the dashboard's settings card gets
  them~~: withdrawn 2026-12-19. **Enable camera server** stays as upstream has it, and is the only
  camera on/off control.
- While the camera is closed, `:camera` keeps its foreground notification, its wake and Wi-Fi locks
  and its listening socket: no visible change, and the socket must answer to open the camera.
- A Mainsail or Fluidd tab left open keeps the camera on. That is the point of a viewer; the docs
  say so (C6).
- **WebRTC bitrate ceiling 8 Mbit/s** (C9), below the 10-14 Mbit/s MJPEG measured at 720p (§11).
  The browser's bandwidth estimate still governs under it.

## 2. State

- Repo `/home/ken/projects/KlipPocket`. Code goes on `feat/webrtc-camera`, cut from `main` at
  `a67453b` (Brozinga PR #36 merge). On 2026-12-08, `main` = `origin/main` = Brozinga's `main`
  (checked with the GitHub compare API: 0 ahead, 0 behind). No `upstream` remote; don't add one.
- This plan lives on `aquila` only. The feature branch stays code-only (CLAUDE.md, Branches).
- `aquila` does not touch `Prefs.kt`, `CameraService.kt` or anything else this plan edits, except
  `app/build.gradle`, where it adds `klipper_dwin_display` to the add-on lists. That is a different
  hunk from the dependency line here, so no conflict.
- Don't push and don't open a PR. Ken decides. (Exceptions: C4R's and C3R's force-pushes, after Ken
  confirms; and the throwaway `test/...` branches that build an APK for the phone, which Ken asks for
  per test and which are deleted after. On 2026-12-19 `test/camera-reopen` was pushed for the reopen
  test without asking first; it is deleted.)
- From C4R on, `feat/webrtc-camera` holds no C4. Hashes C3, f5699ad, C5 and 275c35b in §11 name the
  old commits, reachable from the tag `archive/feat/webrtc-camera-c4`; C4R's row maps them to the new
  ones.
- C8 was dropped 2026-12-18: `feat/webrtc-camera` went back to C7 (d360562) and C7b (a425f65) sits
  on it. f19fcc0 is reachable from the tag `archive/feat/webrtc-camera-c8`.
- From C3R on, `feat/webrtc-camera` holds no switches. Hashes 45d85df, 553e97a, 2871b1d, bf2e778,
  59d5132, d360562 and a425f65 in §11 name the commits before it, reachable from the tag
  `archive/feat/webrtc-camera-switches`; C3R's row maps them to the new ones.
- To record results here: commit the feature work first (never switch with uncommitted changes),
  `git switch aquila`, edit §11, commit with a plain sentence, `git switch feat/webrtc-camera`. If the
  switch is refused because of untracked files that `aquila` tracks (such as
  `app/src/main/klipper_dwin_display/`), edit `aquila` in a worktree instead
  (`git worktree add <scratchpad>/aquila-wt aquila`, commit there, `git worktree remove`).

## 3. Source

`github.com/kagebarton/octo4a`, branch `master` at `4dbc2c9`. Clone it into your own scratchpad
(the planning session's clone is gone).

| File | What to take |
|---|---|
| `app/app/src/main/java/com/octo4a/camera/WebRTCManager.kt` (359 lines) | Nearly verbatim (§8.4) |
| `app/app/src/main/java/com/octo4a/camera/MJpegServer.kt`, `serveWebRTC()` | The protocol only. KlipPocket has no NanoHTTPD on 8889, so the HTTP side is rewritten (§8.2, §8.3) |
| `app/app/src/main/java/com/octo4a/camera/CameraService.kt`, `sendFrame()` | The idea only: push NV21 frames when a peer is connected, skip work nobody watches (§8.5) |

**Provenance.** The base is `ed0e3c2` "Add WebRTC streaming support" by yulonger
(`yulonger@outlook.com`, 2026-02-27, from `github.com/yurhett/octo4a`). That commit is a squash of a
side history which also holds yurhett's switch to the Infobip build (`5b92cde`) and a
`copilot-swe-agent[bot]` commit that matched the signaling to camera-streamer (`0139a76`). Ken
merged it at `158741d` and tuned it from `28e6c71` to `0f05604` (2026-10-03/04).

The handoff's range `186ee23..0f05604` excludes `186ee23` itself in git notation, and `8085bde` and
`bfae88f` already lie inside it. What ports, by Ken's commit:

| Commit | Change | In KlipPocket |
|---|---|---|
| `28e6c71`, `45df838` | Encode only for protocols someone watches (idle skip) | Ported as the frame gate (§8.5) |
| `186ee23` | Answer client offers (OctoPrint flow), Unified Plan, stream id | Ported |
| `cdf2703`, `0f05604` | Prefer H.264 in both flows | Ported (`preferH264`) |
| `bfae88f` | Malformed `/webrtc` requests can't kill the app | Ported to the new route (§8.3) |
| `4d6c60e` | 15 s grace for a DISCONNECTED peer | Ported |
| `3c58de1` | Safe peer disposal, setup and connect timeouts, peer cap | Ported |
| `3fa88ea`, `cafd892` | Free WebRTC on destroy; application context | Ported |
| `d0db31f` | No EGL context, no internal tracer | Ported |
| `8085bde` | Server holds the manager; smaller `/webrtc` | Shape followed |
| `bdeeaa1`, `b31443d`, `38e4401`, `72627cd`, `da41303`, `a27b23b`, `a631b3b` | CameraX cropping, native NV21 conversion, MJPEG frame handling, bind counting | Not ported: KlipPocket uses Camera2 and its own MJPEG path |

## 4. What the code does today

Facts the design rests on (all at `a67453b` unless noted).

**Camera server** (`service/CameraService.kt`, 800 lines, own `:camera` process):

- A raw `ServerSocket` on 8889 (`ServerThread`, L698-728), not NanoHTTPD. The accept thread reads
  the request line with a throwaway `BufferedReader` (L717-719). That reader buffers past the first
  line, so a POST's headers and body would be lost. A client that connects and sends nothing blocks
  every later connection.
- Routes come from `CameraHttp` (in `utils/CameraRules.kt`): `/torch*` (loopback only),
  `/snapshot` and `/webcam/?action=snapshot` (one JPEG), anything else gets the MJPEG stream. All
  answers are `HTTP/1.0`, `Connection: close`, `Access-Control-Allow-Origin: *`.
- Frames: Camera2 `ImageReader` (YUV_420_888, 4 images) on the camera thread. When no MJPEG or
  snapshot client is connected the frame is dropped (L551). Otherwise one frame at a time goes to
  the single-thread `IO_POOL`, is copied into an NV21-ordered array (Y, then the V and U planes) and
  compressed to JPEG. Rotation is applied to the JPEG afterwards (`Prefs.cameraRotation`).
- The camera opens when the service starts and stays open; there is no bind-on-demand. The sensor
  runs at up to 30 fps all the time, and frames nobody watches are fetched and dropped. (Changed by
  C7e.)
- `onDestroy` ends with `Process.killProcess(myPid())`. Settings changes restart the service
  (`KlipperInstance.onCameraSourceChanged`), because `:camera` only sees Prefs as they were when it
  started. (Changed by C7c.) Four settings do this: camera choice, rotation, resolution and zoom;
  their setters in `Prefs` fire `CameraSourceChangedEvent`. Torch and focus already reach the
  running `:camera` as broadcasts with extras (`ACTION_TOGGLE_FLASHLIGHT`, `ACTION_TAP_FOCUS`,
  `ACTION_RESET_FOCUS`, `ACTION_TOGGLE_FOCUS`, sent with `KlipperApp.PERMISSION`), handled on the UI
  thread by `CameraService.receiver`.

**Who reads the camera:**

| Consumer | How |
|---|---|
| App preview tab (`ui/screens/CameraPreviewScreen.kt`) | MJPEG from `127.0.0.1:8889` |
| Dashboard camera tab (`firmwareweb/AndroidControlBackend.openCameraStream`) | MJPEG from `127.0.0.1:8889`, relayed on `/api/camera/stream` |
| Flash (`utils/CameraTorchClient.kt`, Moonraker power device) | `/torch/*` on `127.0.0.1:8889` |
| Fluidd / Mainsail | Whatever camera the user added by hand (docs/webcam.md); the app lists none |
| Timelapse (`moonraker_timelapse`) | The first Moonraker webcam's `snapshot_url`; with none, `http://127.0.0.1:8889/snapshot` |
| Obico (`CompanionConfig.kt`: `disable_video_streaming = True`) | Snapshots only. Prefers a webcam whose service contains `mjpeg`; otherwise takes a `webrtc` one's `snapshot_url` |
| OctoEverywhere | Rewrites a `.../webrtc` stream URL to `.../stream` and probes it for MJPEG |

**Moonraker config:** `BaseMoonrakerService` writes `moonraker.conf` from
`assets/moonraker/default.conf` only when the file is missing (L143-161), in the `:moonraker_N`
process. The template has no `[webcam]`. The vendored Moonraker (v0.11.0):

- supports `[include file]`, but a missing file is a fatal config error;
- resolves a relative webcam URL to `http://127.0.0.1` on **port 80** (Obico does the same).

**Frontends** (the bundled versions, Mainsail v2.19.0 and Fluidd v1.37.5, read from source):

- Both resolve a relative `stream_url` against the page's origin. That is WebService on 4408 /
  4409 / 4410, which forwards only `/printer|api|access|machine|server` to Moonraker and nothing to
  the camera.
- Both show every enabled webcam by default ('all').
- Mainsail `webrtc-camerastreamer`: the first `request` POST has no Content-Type (no CORS
  preflight). The `answer` and `remote_candidate` POSTs send `application/json` (preflight). It
  sends ICE candidates only when the reply contains `iceServers`. On a 500 it retries without STUN.
  It restarts the stream 5 s after the connection goes `failed` or `disconnected`.
- Fluidd `webrtc-camerastreamer`: every POST sends `application/json` (preflight). It requires
  `Content-Type: application/json` on the offer reply. It sends candidates when the reply's
  `iceServers` is an array. It retries 2 s after a signaling failure.
- Mainsail's MJPEG client appends `?timestamp=...` (or `&timestamp=`); the server ignores it.

**Dashboard (4400):** a CSP with `connect-src 'self'` (`FirmwareWebRules.CSP`), so its page cannot
POST to :8889. JSON bodies are capped at 8 KB and pre-parsed before routing
(`FirmwareWebServer`, L97-102). State-changing calls need the `x-klippocket` guard header. Its
texts come from `scripts/gen_firmware_web_i18n.py` (5 languages, no Spanish).

**Build:** flavors `armv7`, `arm64`, `x86_64` with `abiFilters`; `minSdk 21`; release is R8-minified
with `proguard-rules.pro`; native libraries are packed compressed (no packaging override).

**The AAR** (checked 2026-12-08): no minSdk, no consumer ProGuard rules, no `javax.annotation`
references. `jni/` also carries `.ninja_log`, `.ninja_deps` and `libwebrtc.jar`, which packaging
should ignore (check, C2).

| ABI | `libjingle_peerconnection_so.so` | gzip estimate |
|---|---|---|
| armeabi-v7a | 5.95 MB | 3.6 MB |
| arm64-v8a | 9.20 MB | 4.2 MB |
| x86_64 | 11.56 MB | 4.7 MB |
| x86 | 11.28 MB | not built |

## 5. License

octo4a is AGPL-3.0; KlipPocket is GPL-3.0. GPLv3 §13 permits combining GPL code with AGPLv3 code
in one work, but the AGPL parts keep their terms. That includes the AGPL's own §13: users who
interact with a modified version over a network must be offered its source, and `/webrtc` is
exactly such interaction. KlipPocket already ships two AGPL programs, moonraker-obico and
OctoEverywhere, but as separate programs; this port compiles AGPL-derived code into the app itself.

Ken's own octo4a commits are his to relicense. yulonger's base is not, nor yurhett's and the
Copilot-agent lines folded into it. Options for Ken, before any PR:

1. Ask yulonger (and yurhett) to license their part under GPL-3.0 as well.
2. Keep the ported files under AGPL-3.0 with a header saying so, and state it in the PR and README.
3. Rewrite the base parts from the camera-streamer protocol without the octo4a code. The tuning is
   Ken's, but this is the most work.

Upstream's maintainer may decline AGPL code either way. This is not legal advice.

What the builder does now: a one-line provenance comment at the top of `WebRTCManager.kt`. No
license header until Ken decides. C2's commit message names yulonger, the source repository, the
commit and the license, and ends with `Co-authored-by: yulonger <yulonger@outlook.com>` (the email
is public in octo4a's history).

## 6. Conflicts and contradictions

1. **The app lists no camera in Moonraker** (ruling 2026-12-18). Users add cameras by hand; Mainsail
   and Fluidd store them in Moonraker's database, where they can be edited and deleted.
2. **Relative URLs can't work.** Browsers would resolve them to WebService's port, and Moonraker,
   Obico and timelapse to port 80. So the docs give absolute URLs with the phone's LAN address, for
   the stream and the snapshot alike, and advise a DHCP reservation for the phone. Keeping the address
   current is the user's, as it already is for MJPEG.
3. **"Obico needs MJPEG"**: it needs `/snapshot`, not the stream, and it uses a WebRTC camera's
   `snapshot_url` when no MJPEG camera exists. `/snapshot` stays on while the camera runs. A WebRTC
   camera added by hand needs its snapshot URL filled in (absolute) for Obico and timelapse; the docs
   say so.
4. **The preview tab and the dashboard read MJPEG over loopback.** This was why MJPEG-off only
   refused LAN clients; with the switches gone (2026-12-19) every client gets the stream.
5. **octo4a's camera is CameraX + NanoHTTPD; KlipPocket's is Camera2 + raw sockets.** Only
   `WebRTCManager` ports nearly verbatim. The route, the request parsing and the frame feed are
   new code.
6. **The request-line read** swallows POST bodies and stalls the server on a silent client. Browsers
   can open idle preconnect sockets, which makes the stall likelier once the server takes POSTs.
   Fixed in C1, which is needed for `/webrtc` and also fixes the pre-existing stall.
7. **`onStreamActiveStatusChanged`** exists in octo4a to bind the camera when a peer connects.
   C2 dropped it, as KlipPocket kept the camera open. C7e brings back a callback of that kind
   (`onStreamingChanged`), because the camera now opens on demand.
8. **Prefs are cached per process.** `:camera` restarts on change (existing pattern). C7c replaces the
   restart for the four camera settings with a broadcast carrying the new values (§8.10); the restart
   stays for **Enable camera server** and the camera permission.
9. **R8.** The AAR has no consumer rules; libwebrtc calls Java by name over JNI. Keep rules are
   needed, and the GATE runs a debug build, so a release build is only checked statically (C2).
10. **The dashboard can't reach :8889** (CSP `connect-src 'self'`; 8 KB body cap). Signaling goes
    through a new same-origin route that relays to the camera server. Video still flows directly
    between the phone and the browser.
11. **Upstream users who enable the camera** see no change in Fluidd/Mainsail on upgrade: their
    hand-added MJPEG camera keeps working, and no setting is added. WebRTC is theirs to add.
12. **camera-streamer's `keepalive` data channel** (`keepAlive: true` in the request) is not
    implemented. Neither frontend needs it; liveness comes from ICE state, the 15 s grace and the
    30 s connect timeout.
13. **With both protocols watched,** the JPEG encode paces WebRTC frames, because `IO_POOL` handles
    one frame at a time. Accepted; WebRTC alone runs at the camera's rate. With a rotation set, the
    JPEG pass is several times slower (16): C7 shortens it. The GPU-surface feed (C12) would take
    WebRTC off `IO_POOL` entirely.
16. **MJPEG with a rotation runs at about 4-6 fps on the Redmi** (2026-12-17, 1280×720, rotation 90;
    §11). Each frame is encoded to JPEG, then decoded, turned and encoded again by `rotateJpeg`, all on
    the single `IO_POOL` thread, which sat near one full core. Ken's mount needs rotation 90, so it is
    not the rare case the code comment assumes. WebRTC is unaffected (rotation is metadata), but the
    preview tab, the dashboard's MJPEG fallback, snapshots, timelapse and OctoEverywhere all use
    MJPEG. Fixed in C7.
17. **Dim light lowers the frame rate for every stream.** The capture asks for the fastest
    available fps range, which on the Redmi's back camera is 7-30, so auto-exposure lengthens
    frames in dim light. Ken's printer at rotation 0: 12 fps with the room light off, 20 fps with it
    on (exposure 83 ms and 50 ms; §11). Neither CPU nor Wi-Fi was the limit. The camera also offers
    fixed 15, 20, 24 and 30. C8 added a setting for fixed 24 and was dropped: the camera ignores
    the range's lower end (§1, 2026-12-18). Answered by light on the bed.
18. **libwebrtc lowers the resolution on its own.** This AAR's `HardwareVideoEncoder` reports H.264
    quality-scaler thresholds (QP 24/37) whenever automatic resize is on, which it is for a camera
    source. With the default degradation preference (keep frame rate) and libwebrtc's default
    bitrate ceiling, a noisy or detailed 1080p picture is scaled down. octo4a `0f05604` saw VP8 settle
    at 768×576 from 1024×768. Fixed in C9 (keep resolution, higher ceiling); the AAR has
    `RtpParameters.degradationPreference` and `Encoding.maxBitrateBps`.
19. **Every WebRTC frame is converted and allocated once per viewer.** `NV21Buffer.toI420()`
    allocates a new direct buffer (`JavaI420Buffer.allocate`) and converts into it; the encoder then
    copies that into the codec's input (`YuvFormat.fillBuffer`). Per frame and per viewer: one
    allocation and two full-frame passes, on top of `nv21Of`'s copy. octo4a `b31443d` measured
    per-frame allocations of this size at about 0.3 cores. `JavaI420Buffer.toI420()` only retains
    itself, so a pooled, wrapped I420 frame skips the allocation and the conversion. Fixed in C11.
20. **The JPEG output stream is new each frame.** `ByteArrayOutputStream` starts at 32 bytes and
    doubles up to the frame's size, then `toByteArray` copies it again. octo4a `72627cd` keeps one.
    Here the bytes are still being written to viewers while the next frame encodes, so C10 pools
    two and gives them back through `deliverFrame`'s release callback, which is `{}` today.
21. **Medium and High are 16:9; the sensor is 4:3.** Upstream's presets are 640×480, 1280×720 and
    1920×1080. The Redmi's back sensor is 4208×3120 active (4:3), so the two larger presets are crops
    of its view; at Ken's rotation 90 they cut the sides of the upright picture. The back camera
    offers YUV 1280×960 and 1440×1080, every size at 30 fps (§11, "Camera sizes on the Redmi").
    `onOpened` takes the offered size nearest the preset, so a camera without them gets a near one.
    C8b adds them.
22. **The camera never rests.** It opens with `:camera` and stays open (§4): the sensor and ISP run
    and warm the phone even with no viewer. octo4a binds the camera on the first viewer and unbinds it
    10 s after the last (5 min after a still capture). C7e does the same with Camera2 (§8.12).
23. **A camera setting changed while the phone dozes loses the camera** (§11 G16, "Frame rate
    tests"): the restarted `:camera` is refused (`CAMERA_DISABLED`) until the app comes to the
    foreground, and does not retry. The dashboard changes these settings from a laptop while the phone
    sleeps, so this is the common case, not a rare one. A reopen inside the running process is allowed
    (§11 "Reopen test"). Fixed by C7c.
24. **The first frames after a cold open are dark** while auto-exposure converges: about 0.4 s to the
    first frame, normal by about 4 s (§11 "Reopen test"). Streams brighten within a second; a
    snapshot would keep the dark frame. Fixed by C7f.
25. **The repeating request has one capture callback.** Tap-to-focus sets `focusSaveCallback` on it
    (§4); C7f's exposure check needs results too, so both share one callback.
14. **Installing on the phone for the GATE.** The Aquila Action can't build this branch (a manual
    run needs the workflow on `main`). A debug APK built on the dev machine has a different
    signature from the installed app, and uninstalling wipes the printer profile. See §10.
    Since 2026-12-19 `ci-check.yml` also uploads the arm64 debug APK re-signed with Ken's key
    (artifact `KlipPocket-arm64`), so one CI run gives both the test results and the phone build.
15. **The UI tests** (`connectedArm64DebugAndroidTest`) erase the app's data on the device. Never run
    them on Ken's phone; they aren't part of this plan.

## 7. Scope

**In:** the dependency and keep rules, the `/webrtc` route with both flows, the frame feed, WebRTC
in the dashboard camera tab, strings in every locale, docs in every language, turning the JPEG
frame without a second encode (C7), the converter built with `-O2` (C7b), camera settings applied in
place (C7c), libwebrtc loaded on the first request (C7d), the camera open only while watched (C7e)
with snapshots that wait for the exposure (C7f), two 4:3 sizes (C8b), the CPU work per frame
(C9-C11, §6 items 18-20), and the GPU-surface feed with its WebRTC resolution setting (C12, built
only if G18 shows the need). ~~The two switches (app and dashboard)~~: withdrawn 2026-12-19.

**Out:** WebRTC in the app's preview tab (stays loopback MJPEG). STUN/TURN and remote viewing
(the reply's `iceServers` is empty; WebRTC is LAN-only, and remote viewers use OctoEverywhere or Obico
with MJPEG and snapshots). The keepalive data channel. Audio. Upgrading the library. Proxying camera
paths through WebService. Any camera entry in Moonraker written by the app, from config or through
its database (ruling 2026-12-18), and with it any LAN-address picking.

**Pre-existing issues seen:**

- The NV21 copy assumes interleaved chroma (pixel stride 2) and a row stride equal to the width.
  Both MJPEG and WebRTC inherit it. It holds on the Redmi Note 4 at 640×480. Fixed by C7's
  converter, which reads the strides; the GATE watches 720p and 1080p for skew or wrong colors.

Not fixed here (candidate for `docs/dev/open-issues.md`):

- `ServerThread.run` rethrows any exception, which kills `:camera` (e.g. port 8889 already in use).
- A fresh `:camera` started while the phone sleeps (printer start from the dashboard, boot
  autostart) may be refused the camera until the app comes forward (§1, 2026-12-19). G28 measures it.
- Turning **Enable camera server** off and on quickly can bind the dying `:camera` process, which
  Android then restarts only after a crash backoff. C3's fix (553e97a) waited for the old process to
  exit; it goes with C3R, because without the switches only this master switch restarts `:camera`.
  Pre-existing upstream.

## 8. Design

### 8.1 Camera server routes (8889)

| Request | Answer |
|---|---|
| `GET /snapshot`, `GET /webcam/?action=snapshot` | JPEG (opens the camera if closed; C7f waits for the exposure) |
| `/torch*` | loopback only, unchanged |
| `POST`, `OPTIONS /webrtc` | signaling (§8.3); 404 if libwebrtc failed to load (C7d) |
| `GET /webrtc` | 405 |
| Any other `GET` (the stream) | stream, to loopback and LAN alike |
| No request line within 5 s, or EOF | close |

The MJPEG-off and WebRTC-off columns went with the switches (2026-12-19). The server listens while
**Enable camera server** is on; the camera itself opens only while someone watches (§8.12).

### 8.2 Request handling

- The accept loop only accepts and hands each socket to `REQUEST_POOL` (a cached pool of daemon
  threads named `beam_camera_request`).
- A request task sets `tcpNoDelay` and a 5 s read timeout. It reads the request line byte by byte
  with `CameraHttp.readLine` (ASCII, at most 2 KB, CR/LF stripped, no read-ahead), so headers and
  body stay in the socket. Then it routes:
  - torch → `answerTorch` (unchanged);
  - `/webrtc` → `answerWebRtc` (§8.3);
  - stream or snapshot → `CameraHandlerThread`, as today.
  - A null line (timeout, EOF, IO error) closes the socket instead of starting a stream. Update the
    comment on `isSnapshotRequest`, which promises the stream for a missing line;
    `isSnapshotRequest(null)` itself stays `false`.
- For `/webrtc`: `CameraHttp.readHeaders` (lower-cased names, at most 8 KB in total). A POST needs a
  `Content-Length` (411 without one) of at most 64 KB (413). Read exactly that many bytes, with the
  same 5 s timeout.
- The whole task is wrapped in `try`/`catch`, and the socket is closed in `finally`.
  `StackOverflowError` from org.json is caught in the parser (§8.3). Nothing may escape a pool
  thread, because an uncaught throwable kills `:camera`.

### 8.3 Signaling

Pure parts in a new `utils/WebRtcRules.kt` (`object WebRtcSignal`). The socket handling goes in a
new `service/CameraWebRtcRoute.kt` (`internal fun answerWebRtc(...)`), so `CameraService.kt` doesn't
grow; it follows the `answerTorch` precedent.

| Client sends | Server does | Reply (200, `application/json`) |
|---|---|---|
| `{"type":"request", ...}` (`iceServers`, `keepAlive` ignored) | `createOffer()` | `{"type":"offer","sdp":...,"id":...,"iceServers":[]}` |
| `{"type":"offer","sdp":...}` | `answerOffer(sdp)` | `{"type":"answer","sdp":...,"id":...}` |
| `{"type":"answer","id":...,"sdp":...}` | `processAnswer(id, sdp)` | `{}` |
| `{"type":"remote_candidate","id":...,"candidates":[{candidate,sdpMid,sdpMLineIndex},...]}` | `addIceCandidate` for each; skip null entries and empty `candidate` strings | `{}` |
| `OPTIONS` | preflight | 204 with `Access-Control-Allow-Methods: POST, OPTIONS` and `Access-Control-Allow-Headers: *` |
| Anything else, malformed or too deep JSON | | 400 |
| Offer or answer creation failed | | 500 (`text/plain`) |

Every answer: `HTTP/1.0`, `Connection: close`, `Access-Control-Allow-Origin: *`, a byte-exact
`Content-Length`. CORS must be on error answers too, or browsers can't read the status (Mainsail's
STUN fallback depends on reading the 500).

`WebRtcSignal`:

- `parse(body): Message?`, with `Message` = `Request | Offer(sdp) | Answer(id, sdp) |
  Candidates(id, list)`. It catches `JSONException` and `StackOverflowError` and returns null.
- The reply builders.
- `preferH264(sdp)`, moved out of the manager so it can be tested.

A candidate that arrives before the answer is applied fails in libwebrtc. That is harmless: the
browser's checks against the server's host candidates find it as peer-reflexive. Don't buffer
candidates.

### 8.4 `WebRTCManager` port

New file `service/WebRTCManager.kt`. Take octo4a's file as is, except:

- package, and a one-line provenance comment (§5);
- `STREAM_ID = "klippocket"`;
- drop `onStreamActiveStatusChanged` and `updateStreaming`'s callback (§6.7); keep `isStreaming`
  (C7e adds a callback back, §8.12);
- reword the comment that says OctoPrint doesn't reconnect: the 15 s grace now serves Mainsail's and
  Fluidd's own retries and brief Wi-Fi drops;
- `preferH264` calls `WebRtcSignal.preferH264`;
- `pushFrame`'s `e.printStackTrace()` becomes `Log.w`. No `Log.d` and no per-frame logging anywhere.
  The `Log.i` on peer close and the `Log.w` on setup failures stay: they are operational.

Keep the constants (15 s grace, 10 s setup, 30 s connect, 3 peers), the threading rule (everything
on `peerEvents`), `frameLock`, and both encoder/decoder factory choices.

### 8.5 Frame feed (in `CameraService`)

- `private var webRtc: WebRTCManager? = null`, created and `init()`ed in `onCreate` **before**
  `ServerThread` starts (C2). `ServerThread` is a static nested class, so pass the manager in through
  its constructor. C7d makes it lazy: created on the first `/webrtc` request (§8.11).
- `onDestroy`: `webRtc?.release()` before the process is killed. It won't finish, and doesn't need
  to; it is there so the code stays correct if the kill ever goes.
- Gate (L551): `toJpeg = handlerThreads.isNotEmpty()`, `toWebRtc = webRtc?.isStreaming == true`.
  Drop the frame when neither is wanted or `encoding` is already set.
- On `IO_POOL`:
  - WebRTC first: take an array, copy the planes, then
    `pushFrame(array, img.width, img.height, Prefs.cameraRotation) { give(array) }`.
  - Then JPEG, if wanted: take a second array, copy, compress, give it back, as today.
  - Two arrays, as octo4a does, rather than one shared array with a reference count.
- Replace the per-callback `bufferStack` with a small thread-safe pool: `take(size)` returns a pooled
  array only if its size matches exactly, else allocates; `give` keeps at most 3. libwebrtc returns
  arrays from its own threads, sometimes after `pushFrame` returns. Pull the plane copy into one
  function used by both paths.
- WebRTC rotation travels as frame metadata; the browser turns the picture. Zoom and resolution
  apply already, since both paths share the Camera2 frames.
- This is C2's shape. C7 replaces the plane copy with the native converter (MJPEG frames come out
  turned), C10 pools the JPEG output, and C11 changes the WebRTC frame from an NV21 array to a pooled
  I420 buffer. C12, if built, gives WebRTC its own camera output and keeps C11's path as the fallback.

### 8.6 Switches: removed (ruling 2026-12-19)

The MJPEG and WebRTC switches (`Prefs.isCameraMjpegEnabled`, `isCameraWebRtcEnabled`,
`isCameraRunning`, `CameraStreams`, `KlipperInstance.onCameraStreamsChanged`, the two rows in the app
and the dashboard, and the `CameraMjpeg`, `CameraWebRtc` and `CameraStreamsHint` strings) are taken
out by C3R. Their design is in `archive/feat/webrtc-camera-switches` and in this file's history
before the ruling. What took their place: the camera opens only while watched (§8.12), libwebrtc loads
on the first request (§8.11), and settings apply in place (§8.10). A pref `camera_mjpeg` or
`camera_webrtc` left on a phone from a test build is never read; no migration.

### 8.7 Moonraker registration

None (ruling 2026-12-18). The design that stood here (an include file written before every printer
start, a LAN-address picker, a network watcher that restarted an idle Moonraker) is in
`archive/feat/webrtc-camera-c4` and in this file's history before the ruling. `moonraker.conf`,
`default.conf`, `MoonrakerConfig.kt` and `BaseMoonrakerService.kt` stay as upstream has them.

### 8.8 Dashboard

- `AndroidControlBackend`: no new settings and no `running` or `webrtc` field (C3R took out
  `mjpeg`, `webrtc`, `cameraMjpeg`, `cameraWebRtc` and `running`); `openCameraStream` and the relay
  check `isCameraEnabled`, as upstream does.
- New `ControlBackend.webRtcSignal(body: String): CameraReply?`, with
  `data class CameraReply(status, contentType, body)`; null when the camera server can't be reached.
  The Android side posts the body to `127.0.0.1:8889/webrtc` (`HTTP/1.0`, connect timeout 1.5 s as
  `openCameraStream` uses, read timeout 15 s, longer than the 10 s setup timeout) and parses the
  answer with `CameraHttp.readLine`/`readHeaders`. Don't write another HTTP reader.
- `FirmwareWebServer`: `POST /api/camera/webrtc`, authenticated and guarded like the other camera
  POSTs. It is exempt from the 8 KB JSON pre-parse (as `/api/upload` is), takes at most 64 KB (413),
  and passes the reply's status, type and body through. 503 when `webRtcSignal` returns null.
- `assets/firmware_web/app.js`, camera tab:
  - when the browser has `RTCPeerConnection`, play WebRTC in a `<video autoplay muted playsinline>` that is reused across
    renders like `camImg`. The flow is Mainsail's server-offer flow over the `api()` helper:
    `request` → offer → `RTCPeerConnection({iceServers: []})` → recvonly video transceiver →
    trickle `remote_candidate` → answer;
  - fall back to today's MJPEG `<img>` when the relay answers 404 or 503, on `failed`, or when not
    connected 10 s after the answer. Stay on MJPEG until the tab is opened again. (The first WebRTC
    viewer after a cold start pays libwebrtc's load and the camera's open, well inside the 10 s);
  - `stopStream` closes the peer connection and clears `srcObject`;
  - `tapFocus` uses `videoWidth`/`videoHeight` for the video;
  - a small muted label under the view says `WebRTC` or `MJPEG` (protocol names, not translated);
  - `cam.enabled` false keeps the `cameraOff` box, as upstream.
- Settings card: unchanged from upstream. `scripts/gen_firmware_web_i18n.py` and `i18n.js`: no new
  names (C3R takes `CameraMjpeg CameraWebRtc CameraStreamsHint` back out of `FROM_APP`).

### 8.9 Frame rate (C8): removed

C8 is dropped (§1, 2026-12-18). Its design is in `git show archive/feat/webrtc-camera-c8` and in this
file's history.

### 8.10 Camera settings in place (C7c)

Why: §6 item 23; ruling 2026-12-19.

- `utils/CameraRules.kt`: `data class CameraSettings(val cameraId: String?, val rotation: Int,
  val width: Int, val height: Int, val zoom: Float)` (`cameraId` null = auto), and
  `CameraSettings.change(old, new): SettingsChange`, `enum class SettingsChange { NONE, ZOOM, REOPEN }`:
  camera id or size differ → `REOPEN`; else zoom differs → `ZOOM`; else `NONE` (rotation alone needs
  nothing beyond the new value).
- `Prefs.cameraSettings` (a `val`) builds one from the four prefs.
- `CameraService` companion: `ACTION_CAMERA_SETTINGS`, and `settingsIntent(s)` / `settingsFrom(intent)`
  with one extra per field (`camera_id` absent for auto).
- Sender: `KlipperInstance.onCameraSourceChanged` no longer restarts `:camera`. If the server is bound
  it sends `settingsIntent(Prefs.cameraSettings)` with `KlipperApp.PERMISSION`, as the torch does; if
  not, nothing (the next start reads the prefs). The four setters' "restart story" comments in
  `Prefs` say the values now travel by broadcast.
- Receiver: `CameraService.receiver` takes the new action and posts to `cameraHandler`:
  `change = CameraSettings.change(settings, new)`, then `settings = new`, then
  - `REOPEN`: if a camera is open, `closeActiveCamera()`, `activeCameraId = null`, `openSelectedCamera()`
    (from C7e: only if someone watches);
  - `ZOOM`: `CameraZoom.apply` on the open session's request builder, then `setRepeatingRequest`;
  - `NONE`: nothing.
- `CameraService` reads the four values only from `@Volatile private var settings`, set from
  `Prefs.cameraSettings` in `onCreate`: `resolveCameraId`, the availability callback's auto check,
  `onOpened`'s size, the zoom in `onConfigured` and `focusAt`, the rotation for both encoders and
  `CameraFocus.region`. Also check what else runs in `:camera` and reads them, e.g.
  `CameraFlash.isSupportedForSelectedCamera` from `answerTorch`, and pass the id in. Done-check:
  `git grep -nE 'Prefs\.(cameraId|cameraRotation|cameraWidth|cameraHeight|cameraZoom|cameraResolution)'
  -- app/src/main/java/ru/ytkab0bp/beamklipper/service` prints only the `onCreate` line.
- Unchanged: **Enable camera server** and the camera permission still start and stop the process;
  the torch and focus broadcasts.

### 8.11 libwebrtc on the first request (C7d)

Why: ruling 2026-12-19. Without a WebRTC switch, every user would otherwise load libwebrtc's native
library and threads.

- `utils/CameraRules.kt`: `class OnceOrNull<T : Any>(create: () -> T)`, thread-safe:
  `get()` creates on the first call and returns the same object after; a throw (such as
  `UnsatisfiedLinkError`) makes it return null from then on, without retrying.
- `CameraService`: `webRtc` becomes `OnceOrNull { WebRTCManager(applicationContext).also { it.init() } }`;
  a failure logs one `Log.w`. `ServerThread` takes a `() -> WebRTCManager?` and calls it only on a
  `/webrtc` request, so `answerWebRtc` gets the manager or null (404, as before).
- The frame gate and `onDestroy` read the manager only if it was made (`OnceOrNull.peek()`), so they
  never load it.
- `init()` posts to `peerEvents`; the first `createOffer` or `answerOffer` queues behind it on the
  same single thread, so the first request needs no extra wait.
- It stays loaded until `:camera` ends (ruling): no release when idle.

### 8.12 Camera on demand (C7e, C7f)

Why: §6 items 22 and 24; ruling 2026-12-19. octo4a's `CameraService` counts users per CameraX use case
(`initUseCase`/`deinitUseCase`) and unbinds on a timer. Camera2 here has one session, so instead of
a reference count the service asks who watches whenever that may have changed.

**C7e, the lifecycle:**

- Wanted: `handlerThreads.isNotEmpty()` (MJPEG and snapshot clients, the preview tab and the
  dashboard's relay among them) or the manager made and `isStreaming`, or `Prefs.isFlashlightEnabled`
  as `:camera` holds it (§1: a lit torch is a viewer).
- `onDemandChanged()` posts `updateDemand()` to `cameraHandler`. It is called when a
  `CameraHandlerThread` joins `handlerThreads` and when it quits, from the manager's new
  `onStreamingChanged` (fired on `peerEvents` when `isStreaming` flips, and from `release()`), and from
  the torch broadcast. A snapshot client also sets `lastSnapshotAt = SystemClock.elapsedRealtime()`
  when it joins.
- `updateDemand()`, on `cameraHandler` only:
  - wanted: cancel a pending close; if no camera is open or opening (`activeCameraId == null`),
    `openSelectedCamera()`;
  - not wanted, camera open: (re)schedule the close after
    `CameraDemand.closeDelayMs(now, lastSnapshotAt)`. When it fires, ask again; still not wanted:
    `closeActiveCamera()`, `activeCameraId = null`, one `Log.i`.
- `utils/CameraRules.kt`, `object CameraDemand`: `STREAM_GRACE_MS = 10_000`,
  `SNAPSHOT_GRACE_MS = 60_000`, `closeDelayMs(now, lastSnapshotAt) = max(STREAM_GRACE_MS,
  lastSnapshotAt + SNAPSHOT_GRACE_MS - now)` (no snapshot yet: `STREAM_GRACE_MS`).
- `onCreate` no longer opens the camera: it opens with the first viewer.
- USB webcam attached: if no camera is open, nothing (the next open resolves the id); if one is open
  in auto mode, switch as today.
- `onDisconnected`: close, then `updateDemand()` (reopens, with the new id, only if wanted).
  `onError` and a failed `openCamera` (`CameraAccessException`, `SecurityException`): close, log, and
  do **not** reopen from there: a lasting refusal such as `CAMERA_DISABLED` would loop. (Superseded by
  e9737ba, §1 amendment: retried with a capped backoff while someone watches.) The next
  demand event tries again (§1). Accepted: a viewer already waiting when the open fails waits for the
  next event.
- Torch: the receiver sets the pref and updates an open session as today, then `onDemandChanged()`.
  Torch on with no viewer opens the camera, and `onConfigured` already sets `FLASH_MODE` from the pref.
- Focus broadcasts with the camera closed: `focusAt` and `resetFocus` already return when there is no
  session; `ACTION_TOGGLE_FOCUS` saves the prefs, which `onConfigured` applies at the next open. Check
  each for a `!!` on a null builder.
- Unchanged: the frame gate (frames during the grace are still dropped unencoded), the notification,
  the wake and Wi-Fi locks, the socket.

**C7f, snapshots after a cold open:**

- `@Volatile private var exposureReady`, false when a camera opens; `configuredAt` set in
  `onConfigured`.
- One `CaptureCallback` for the repeating request, used by every `setRepeatingRequest` (§6 item 25):
  it sets `exposureReady` once `CameraDemand.exposureSettled(aeState, msSinceConfigured)` holds, and
  carries `focusSaveCallback`'s logic, which no longer swaps callbacks.
- `exposureSettled`: `CONTROL_AE_STATE` null (the camera doesn't report it, as some USB webcams), or
  `CONVERGED`, `FLASH_REQUIRED` or `LOCKED`, or `msSinceConfigured >= EXPOSURE_WAIT_MAX_MS` (2000).
- `deliverFrame`: while `!exposureReady`, snapshot (`oneShot`) recipients are left for a later frame;
  stream viewers get every frame, so a stream starts at once and brightens.

## 9. Commits

Done: C0-C5, C4R, C6 (59d5132), C7, C7b. **Order from here (2026-12-19):** C3R, C7c, C7d, C7e, C7f,
the early check on the phone (§10), C6 rewritten, C8b, C9, C10, C11, then C12 if G18 calls for it.
The sections below stay where they were; C3R sits after C4R and C7c-C7f after C7b.

Rules for every commit:

- Upstream conventional style. Tests ride with the code.
- No debug logging: no new `Log.d`, `println` or `printStackTrace`.
- Run `./gradlew :app:testArm64DebugUnitTest` and `./gradlew :app:assembleArm64Debug`, then read
  `git diff --cached` against this section, before committing.
- Unit tests follow the existing style: pure rules in plain JUnit (`CameraRulesTest`,
  `MoonrakerConfigTest`), Prefs readers against `FakeSharedPreferences` (`PrefsTest`), setters under
  Robolectric (`PrefsSettersTest`). `org.json` is real in unit tests (`testImplementation
  org.json:json`). Nothing that loads libwebrtc can run in a JVM test; the manager is covered by
  review and the GATE.

### C0. Baseline (no commit)

Steps:

1. `git switch feat/webrtc-camera`; check it is at `a67453b` and clean.
2. Set up per `docs/build-app.md` if needed (`./scripts/setup.sh`).
3. Run `./gradlew :app:testArm64DebugUnitTest` and
   `python3 -m unittest discover -s app/src/test/python -v`.
4. Build `assembleArm64Debug`, `assembleArmv7Debug`, `assembleAmd64Debug` and `assembleRelease`.
   Note each APK's size in bytes (`app/build/outputs/apk/<abi>/<type>/`).

Done: both test suites pass; four builds; sizes noted for §11.

Stop if anything fails, and report it to Ken: the baseline is broken before any change.

### C1. `fix(camera): read each camera request on its own thread`

Files: `service/CameraService.kt` (`ServerThread`, a request task, `REQUEST_POOL`),
`utils/CameraRules.kt` (`CameraHttp.readLine`, comment on `isSnapshotRequest`),
`test/.../utils/CameraRulesTest.kt`.

Steps: §8.2 without the `/webrtc` branch. The commit body says that a client which connects and
sends nothing no longer blocks the server, and that such a client is now closed after 5 s instead of
getting the stream.

Tests (`CameraHttp.readLine`):

- CRLF and bare LF lines;
- EOF before any byte returns null; EOF mid-line returns the partial line;
- longer than the max returns null;
- **the bytes after the line stay unread** (the next read returns the header bytes);
- non-ASCII bytes don't throw.

Done: tests pass, arm64 debug builds.

Review: with C2. Stop: no, go on to C2.

### C2. `feat(camera): stream the camera over WebRTC`

Files:

- `app/build.gradle`: `implementation 'com.infobip:google-webrtc:1.0.0035529'`, with the other
  `implementation` lines.
- `app/proguard-rules.pro`: `-keep class org.webrtc.** { *; }`, with a comment that libwebrtc calls
  Java by name over JNI.
- New `service/WebRTCManager.kt` (§8.4), `service/CameraWebRtcRoute.kt` (§8.2-8.3),
  `utils/WebRtcRules.kt`.
- `utils/CameraRules.kt`: `CameraHttp.readHeaders`, `isWebRtcRequest`, and the response builders
  (JSON, preflight, plain status).
- `service/CameraService.kt`: the manager's lifecycle, the route branch, the frame feed and buffer
  pool (§8.5).
- New `test/.../utils/WebRtcRulesTest.kt`; additions to `CameraRulesTest.kt`.

The manager is always created in this commit; C3 adds the switch.

Commit body: what it does (both flows, H.264 preference, peer limits and timeouts). Provenance:
"Ported from octo4a: WebRTCManager and the /webrtc signaling, by yulonger
(github.com/yurhett/octo4a, ed0e3c2, AGPL-3.0), tuned in kagebarton/octo4a (28e6c71 to 0f05604)."
Last line: `Co-authored-by: yulonger <yulonger@outlook.com>`.

Tests:

- `WebRtcSignal.parse`:
  - each type;
  - `request` with `iceServers` and `keepAlive`;
  - `offer` without `sdp` → null; `answer` without `id` → null;
  - candidates with a null entry, an empty `candidate`, and a missing `sdpMid`;
  - unknown type → null; malformed JSON → null;
  - 30 000 nested `[` → null, without throwing.
- Replies:
  - the offer reply has `type`, `sdp`, `id`, and `iceServers` as an empty array (Mainsail and
    Fluidd only send candidates when it is present);
  - the answer reply's shape.
- `preferH264`:
  - H.264 payload types move to the front of `m=video` in their original order, and the rest keep
    theirs;
  - no H.264 → unchanged;
  - `m=audio` untouched; two `m=video` lines; CRLF kept.
- `CameraHttp`:
  - `readHeaders`: lower-cased names; stops at the blank line; over 8 KB → null.
  - `isWebRtcRequest`: `POST /webrtc`, `OPTIONS /webrtc` and `/webrtc?x=1` match; `/webrtcx` and
    `/webcam/webrtc` don't.
  - A `POST /webrtc` line is neither a snapshot nor a torch request.
  - The JSON response has the CORS header, the content type, a byte-exact `Content-Length` for
    non-ASCII bodies, and `Connection: close`.
  - The preflight has the Allow headers and 204.

Done-check, beyond tests and the arm64 build:

1. `assembleRelease` succeeds. In `app/build/outputs/mapping/release/mapping.txt`, `org.webrtc`
   classes map to themselves (`grep -E '^org\.webrtc\.[^ ]+ -> ' mapping.txt | awk '$1 != $3'` prints
   nothing). If R8 reports missing classes from `org.webrtc`, add only the matching `-dontwarn`
   lines.
2. `unzip -l` each APK: `lib/<abi>/libjingle_peerconnection_so.so` is present for that ABI only, and
   there is no `.ninja_*` or `libwebrtc.jar`.
3. Build the three debug flavors and the release, and compute each APK's growth over C0. Record the
   table in §11 (on aquila).

Review due (C1..C2, concurrency, new native lifecycle). The line, with real hashes filled in:

```
/code-review high <C1>^..<C2> on feat/webrtc-camera
Files: service/CameraService.kt, service/CameraWebRtcRoute.kt, service/WebRTCManager.kt, utils/CameraRules.kt, utils/WebRtcRules.kt, app/build.gradle, app/proguard-rules.pro
Correctness: replies match Mainsail 2.19 / Fluidd 1.37.5 in both flows (preflight, JSON type, id, iceServers, CORS on errors); NV21 size and rotation; each pooled array given back exactly once
Simplicity: only what KlipPocket uses is ported (no stream-active callback, no octo4a names); one HTTP line/header reader shared by all routes
Robustness: accept loop never blocks; peerEvents single-thread rule; release() vs pushFrame under frameLock; libwebrtc's late frame release vs the pool; socket timeouts and body caps; nothing escapes a pool thread; a failed native load leaves MJPEG working
Production profile: one user (Ken), one Redmi Note 4 on Kalico wired to one Voxelab Aquila, web UIs over the home LAN. Drop findings that need another printer, several printers on one phone, or untrusted users on the network.
```

Stop: give the checkpoint (CLAUDE.md, Checkpoints) and wait for Ken.

### C3. Removed (ruling 2026-12-19)

Was `feat(camera): add MJPEG and WebRTC switches` (45d85df after C4R), fixed in 553e97a. Taken out by
C3R; the code stays in `archive/feat/webrtc-camera-switches`.

### C4. Removed (ruling 2026-12-18)

Was `feat(camera): list the camera in Moonraker for Fluidd and Mainsail` (faa8389), hardened in
f5699ad. Taken out by C4R; the code stays in `archive/feat/webrtc-camera-c4`.

### C5. `feat(dashboard): play the camera over WebRTC`

(Titled `... and add the stream switches` until C3R, which takes the switch parts out: see C3R step 4.
The spec below is as built; the switch bits it names are gone.)

Files: `firmwareweb/ControlBackend.kt`, `firmwareweb/AndroidControlBackend.kt`,
`firmwareweb/FirmwareWebServer.kt`, `assets/firmware_web/app.js`,
`scripts/gen_firmware_web_i18n.py`, `assets/firmware_web/i18n.js` (regenerated),
`test/.../firmwareweb/FirmwareWebServerTest.kt` (its fake `ControlBackend` gains `webRtcSignal`).

Steps: §8.8.

Tests:

- `/api/camera/webrtc` needs the session and the guard header, and passes the body through verbatim.
- It returns the relayed status, type and body; 503 when the fake returns null; 413 over 64 KB.
- A 9 KB body is accepted (the JSON cap doesn't apply).
- `cameraMjpeg` and `cameraWebRtc` settings reach the backend.
- `python3 -m unittest discover -s app/src/test/python -v` passes (i18n current, `node --check
  app.js`).

Done: Kotlin and Python tests, build.

Review due (new client logic and a new relay):

```
/code-review medium <C5> on feat/webrtc-camera
Files: firmwareweb/AndroidControlBackend.kt, firmwareweb/ControlBackend.kt, firmwareweb/FirmwareWebServer.kt, assets/firmware_web/app.js, scripts/gen_firmware_web_i18n.py
Correctness: the page's signaling matches §8.3; fallback to MJPEG on 404/503/failed/timeout; tap-to-focus on the video; settings round-trip
Simplicity: the relay reuses CameraHttp's reader; one stream-start path with a single fallback branch
Robustness: the relay's timeouts and body cap; the 8 KB JSON pre-parse exemption is limited to this route; stopStream always closes the peer; no leaked retries after leaving the tab
Production profile: one user (Ken), one Redmi Note 4 on Kalico wired to one Voxelab Aquila, web UIs over the home LAN. Drop findings that need another printer, several printers on one phone, or untrusted users on the network.
```

Stop: checkpoint, wait for Ken.

### C4R. Rebuild the branch without C4 (no new upstream commit)

Why: §1, ruling 2026-12-18. Runs after the smoke test (done, §11) and before C6, which lands on the
rebuilt branch. Start from `feat/webrtc-camera` at
275c35b, clean. No interactive rebase: cherry-pick onto a new branch.

Steps:

1. `git tag -a archive/feat/webrtc-camera-c4 275c35b -m "Archived 2026-12-18: feat/webrtc-camera
   before the generated Moonraker camera entry (C4) was taken out"`. Don't push yet.
2. `git switch -c webrtc-rebuild c2aed47`.
3. **C3** from 1a26910: `git cherry-pick --no-commit 1a26910`, then:
   - `utils/CameraRules.kt`: remove `enum class Service` and `listed`, and their comments;
   - `CameraRulesTest.kt`: remove the three `listed` tests and the `moonrakerName` test;
   - the six `strings.xml`: `CameraStreamsHint` takes §8.6's new text.

   Commit with 1a26910's message, the parenthesis reading `(shouldRun, servesStream)`; keep its
   trailer.
4. **Skip faa8389.**
5. **C3 fixes** from f5699ad, without its C4 parts: `git cherry-pick --no-commit f5699ad`, resolve
   the modify/delete conflicts by removing C4's files, then restore to `HEAD` every file it should
   not touch. What stays:
   - as in f5699ad: `firmwareweb/AndroidControlBackend.kt`, `assets/firmware_web/app.js`,
     `assets/firmware_web/i18n.js`, `scripts/gen_firmware_web_i18n.py`, `FirmwareWebServerTest.kt`;
   - `utils/Prefs.kt`: the three switch setters' `commit()` and their comment (there is no
     `lastLanHost` to keep);
   - `KlipperInstance.kt`: the camera-exit wait only (`CAMERA_EXIT_WAIT_MS`, `cameraExitDeadline`,
     `cameraBindRetry`, `isCameraProcessAlive`, the changes in `bindCameraServer` and
     `unbindCameraServer`, imports `ActivityManager` and `SystemClock`). Not the
     `ensureIncludeFile` fallback, the `refreshCameraEntries()` call, the refresh executor or the
     `Executors` import;
   - `ui/screens/CameraPreviewScreen.kt`: hide the address with MJPEG off
     (`AppState.cameraMjpegEnabled`, `CameraStreams.servesStream(mjpeg, loopback = false)`), but keep
     upstream's address list (`NetworkInterface` loop, `addresses.forEach`). Its diff from upstream
     is the `if (lanStream)` wrap, the flow and their imports.

   Nothing from `AndroidManifest.xml`, `KlipperApp.kt`, `BaseMoonrakerService.kt`,
   `MoonrakerConfig.kt` or C4's new files and tests. Message:
   `fix(camera): save the stream switches before restarting the camera, and show them on the
   dashboard`, its body f5699ad's last three bullets, its trailer kept.
6. **C5**: `git cherry-pick 8fefb29`; run `scripts/gen_firmware_web_i18n.py` so `i18n.js` carries the
   new hint, and `git commit --amend --no-edit`.
7. **C5 review fix**: `git cherry-pick 275c35b`.
8. Checks, all must hold:
   - `git diff 275c35b HEAD --stat` lists only C4's deleted files and tests, `MoonrakerConfig.kt`
     and its test, `default.conf`, `BaseMoonrakerService.kt`, `KlipperApp.kt`,
     `AndroidManifest.xml`, `KlipperInstance.kt`, `Prefs.kt`, `PrefsSettersTest.kt`,
     `CameraPreviewScreen.kt`, `CameraRules.kt`, `CameraRulesTest.kt`, the six `strings.xml` and
     `i18n.js`.
   - `git diff a67453b HEAD --` `default.conf`, `AndroidManifest.xml`, `MoonrakerConfig.kt`,
     `MoonrakerConfigTest.kt`, `BaseMoonrakerService.kt`, `KlipperApp.kt` prints nothing.
   - `git grep -n -E 'LanAddress|MoonrakerWebcam|lastLanHost|WEBCAM_INCLUDE|klippocket_webcam|refreshCameraEntries|listed\(|moonrakerName' HEAD -- app scripts`
     prints nothing.
   - Every rebuilt commit compiles (`:app:compileArm64DebugKotlin`, or a CI run per commit if this
     machine can't build). The tip passes the full unit suite and the Python tests, and the six APKs
     build (CI on `ci/webrtc-c4r` = the tip + the CI workflow commit, as before).
9. Stop and ask Ken, naming each action: push the tag (then check `git ls-remote origin
   'refs/tags/archive/*^{}'`), `git branch -f feat/webrtc-camera webrtc-rebuild`, and
   `git push --force-with-lease=feat/webrtc-camera:275c35b origin feat/webrtc-camera`. Then delete
   `webrtc-rebuild`.
10. On `aquila`, §11: a C4R row mapping old to new hashes (C3, C3 fixes, C5, C5 fix), with the CI
    run and test counts.

Ken's phone, once, by hand (no migration code: no release had C4): in Mainsail, remove
`[include klippocket_webcam.conf]` from `moonraker.conf`, save and restart, then delete
`config/klippocket_webcam.conf` and add the WebRTC camera by hand. Deleting the file first stops
Moonraker from starting. The unused `camera_last_lan_host` pref is harmless.

Review: Self-Review covers it; step 8 is the check. No new logic.

### C3R. Rebuild the branch without the switches (no new upstream commit)

Why: §1, ruling 2026-12-19. Runs first, before C7c. Start from `feat/webrtc-camera` at a425f65
(C7b), clean. No interactive rebase: cherry-pick onto a new branch, as C4R did.

Steps:

1. `git tag -a archive/feat/webrtc-camera-switches a425f65 -m "Archived 2026-12-19:
   feat/webrtc-camera before the MJPEG and WebRTC switches were taken out"`. Don't push yet.
2. `git switch -c webrtc-rebuild c2aed47` (C2 and its review fix).
3. **Skip 45d85df (C3) and 553e97a (C3 fixes)** entirely. 553e97a's wait for the old `:camera` to
   exit goes with them (§7, not fixed here).
4. **C5** from 2871b1d: `git cherry-pick --no-commit 2871b1d`. It was written on top of C3 and
   553e97a, so expect conflicts in `app.js` and `AndroidControlBackend.kt`; resolve them to the base,
   then take out every switch part:
   - `AndroidControlBackend.webRtcSignal`: checks `Prefs.isCameraEnabled`, not `isCameraRunning`;
   - `app.js`: `cam.running` becomes `cam.enabled` (upstream's test in `startStream`, and the
     protocol label's); WebRTC is tried when `!camMjpegOnly && window.RTCPeerConnection`, without
     `cam.webrtc`; no `CameraStreamsHint` box; no `cameraMjpeg` or `cameraWebRtc` rows (they came
     with 553e97a, so check none came along);
   - `gen_firmware_web_i18n.py`: `FROM_APP` without `CameraMjpeg CameraWebRtc CameraStreamsHint`;
     run it, so `i18n.js` has none of them;
   - `FirmwareWebServerTest.kt`: drop the `cameraMjpeg` settings test.

   Commit as `feat(dashboard): play the camera over WebRTC`, with 2871b1d's body minus the switch
   sentences and the settings-card hint line; keep its trailer.
5. **C5 review fix** from bf2e778: `git cherry-pick --no-commit bf2e778`; drop the
   `.put("webrtc", Prefs.isCameraWebRtcEnabled)` line. What stays is `startStream`'s tab check and its
   page test. Commit as `fix(dashboard): start the camera stream only on the camera tab`, the body
   being the second half of bf2e778's (the `startStream` sentences); keep its trailer.
6. **Skip 59d5132 (C6)** here: it returns, rewritten, after C7f (§9 C6).
7. **C7**: `git cherry-pick d360562`. Where C3's lines in `CameraService.kt` meet (the manager's
   creation, the route branch), keep the base's lines.
8. **C7b**: `git cherry-pick a425f65`.
9. Checks, all must hold:
   - `git diff a425f65 HEAD --stat` lists only files that C3, 553e97a or C6 touched. C5's other
     files (`FirmwareWebServer.kt`, `ControlBackend.kt`, `CameraRelayTest.kt`,
     `test_firmware_web_page.py`) and C7's native files don't appear.
   - `git diff a67453b HEAD --` `utils/Prefs.kt`, `ui/state/AppState.kt`,
     `ui/state/SettingsViewModel.kt`, `ui/screens/ConfigScreen.kt`, `ui/NavHost.kt`,
     `ui/state/PrintMonitorViewModel.kt`, `ui/screens/CameraPreviewScreen.kt`, `KlipperInstance.kt`
     and the six `strings.xml` prints nothing: upstream's UI is untouched.
   - `git grep -n -E 'isCameraRunning|isCameraMjpegEnabled|isCameraWebRtcEnabled|CameraStreams|onCameraStreamsChanged|CameraStreamsHint|CameraMjpeg|camera_mjpeg|camera_webrtc|cam\.running|cam\.webrtc|cameraMjpeg' HEAD -- app scripts`
     prints nothing, and `git grep -n -w -E 'CameraWebRtc|cameraWebRtc' HEAD -- app scripts` too.
   - Every rebuilt commit compiles (CI per commit, as C4R did: `ci/webrtc-c3r-1` and so on). The tip
     passes the full unit suite and the Python tests, and the six APKs build.
10. Stop and ask Ken, naming each action: push the tag (then check `git ls-remote origin
    'refs/tags/archive/*^{}'`), `git branch -f feat/webrtc-camera webrtc-rebuild`, and
    `git push --force-with-lease=feat/webrtc-camera:a425f65 origin feat/webrtc-camera`. Then delete
    `webrtc-rebuild`.
11. On `aquila`, §11: a C3R row mapping old to new hashes (C5, C5 fix, C7, C7b), with the CI runs and
    test counts.

Ken's phone: nothing by hand. The `camera_mjpeg` and `camera_webrtc` prefs left by the test builds
are never read (§8.6).

Review: Self-Review covers it; step 9 is the check. No new logic.

### C6. `docs(camera): document WebRTC and the camera running on demand`

Moved by C3R: it now comes after C7f, so it documents the final behaviour. Rewrite it from 59d5132
(`git cherry-pick --no-commit 59d5132`, then edit): the "Streams: MJPEG and WebRTC" section becomes a
section on when the camera runs (only while someone watches: a viewer, a snapshot, the torch; it
closes 10 s after the last viewer and 60 s after the last snapshot; a Mainsail tab left open keeps it
on; a snapshot after a rest takes up to about 2 s; libwebrtc loads on the first WebRTC viewer; camera
settings apply without restarting the camera). Take out the switch troubleshooting line, the
Dashboard settings-row text about the switches, and the OctoEverywhere pages' "needs MJPEG on" (four
languages each). The rest of the spec below stands. Was `docs(camera): document WebRTC and the stream
switches` (59d5132).

Files: `docs/webcam.md` and `docs/{es,pt-br,zh-Hans}/webcam.md`; `docs/dashboard.md` and its three
translations (one paragraph). Check `docs/obico.md`, `docs/octoeverywhere.md` and
`docs/timelapse.md` (and their translations) for "add the camera in Fluidd/Mainsail" steps and
update them.

`webcam.md`:

- ~~A "Streams: MJPEG and WebRTC" section: the two switches~~: replaced by the "when the camera runs"
  section above. Also say what each stream serves.
- "Adding it to Fluidd or Mainsail" stays, and gains WebRTC (ruling 2026-12-18): service type as
  the bundled frontends label camera-streamer WebRTC (read the label from their source under
  `assets/`, don't guess), stream URL `http://<device-ip>:8889/webrtc`, snapshot URL
  `http://<device-ip>:8889/snapshot`. Say the snapshot URL must be the full address, because
  timelapse and Obico take it from the camera. Keep the MJPEG camera as a second one, or switch an
  existing camera's type. Give the phone a fixed address (DHCP reservation), since both URLs carry it.
- Addresses: add `/webrtc`.
- Troubleshooting:
  - WebRTC tile stays black: same LAN, UDP not blocked, VPNs;
  - camera stopped after the phone's address changed: edit the camera's URLs, or reserve the address.
- Keep the existing images; don't add new screenshots.

Done: the Markdown links resolve (relative paths exist); every language has the same sections.

Review: Self-Review covers it. Stop: no, go on to C8b.

### C7. `fix(camera): rotate the frame while copying it out of the camera`

Why: §6 item 16, and the stride assumption in §7. One pass from the camera's buffers to an upright
NV21 frame, instead of a copy, an encode, a decode, a turn and a second encode. octo4a `38e4401`
did the same and removed a Kotlin rotate pass, so this plan doesn't add one.

Files: `app/CMakeLists.txt`; new `app/src/main/jni/camera_frame.c`, `camera_frame.h`,
`camera_frame_jni.c`; new `utils/CameraFrameNative.kt`; `service/CameraService.kt`; new
`app/src/test/native/camera_frame_test.c` and `app/src/test/python/test_camera_frame.py`.

Source: the converter loop is Ken's code in octo4a `38e4401` (`walkRow`, `yuv420toNv21` in
`app/app/src/main/cpp/yuv2rgb.cpp`; `git blame` there shows those lines as kagebarton, so §5 doesn't
apply to them). Port only those lines, without the crop (KlipPocket picks the camera size, so the
frame is never cropped). Write the JNI wrapper new; don't copy the rest of that file.

Steps:

1. `camera_frame.c` (plain C, no JNI, so a host compiler builds it):
   `void camera_frame_to_nv21(const uint8_t *y, const uint8_t *u, const uint8_t *v, int y_row_stride,
   int uv_row_stride, int uv_pixel_stride, int width, int height, int rotation, uint8_t *out)`.
   Writes the frame turned clockwise by `rotation` (0, 90, 180, 270) as tight NV21: `out` is
   `width * height * 3 / 2` bytes, `height` wide for 90 and 270. Clockwise matches
   `Matrix.postRotate`, which `rotateJpeg` uses today. Unturned Y rows are copied whole; when the
   chroma is already NV21 (`uv_pixel_stride == 2` and `u == v + 1`), unturned chroma rows are too.
   Width and height must be even.
2. `camera_frame_jni.c`: `CameraFrameNative.toNv21(y, u, v: ByteBuffer, yRowStride, uvRowStride,
   uvPixelStride, width, height, rotation: Int, out: ByteArray): Boolean`. Returns false, writing
   nothing, when a buffer isn't direct, `out` is shorter than the frame, `rotation` is not one of the
   four, or width or height is odd. Writes into `out` with `GetPrimitiveArrayCritical`.
3. `CMakeLists.txt`: `add_library(camera_frame SHARED ...)`, like `beeper`. `CameraFrameNative`
   loads it in its `init`, as `SerialNative` does.
4. `CameraService`: `nv21Of(img, rotation)` takes `framePool.take(w * h * 3 / 2)`, calls the
   converter with the plane strides from `img.planes`, and returns the array. On false, give the
   array back, log once per camera open (`Log.w`), and drop the frame. The JPEG branch passes
   `Prefs.cameraRotation` and builds the `YuvImage` with the swapped size for 90 and 270. The
   WebRTC branch passes 0 and keeps sending the rotation as metadata (until C11).
5. Delete `rotateJpeg`, its comment at the call site, the `Bitmap`, `BitmapFactory` and `Matrix`
   imports (only it uses them, checked on c2aed47), and `nv21Of`'s rewind comment if the rewinds go
   (the converter reads by address, not by buffer position).

Tests: `camera_frame_test.c` calls `camera_frame_to_nv21` directly; `test_camera_frame.py` builds it
with the host `cc -fsanitize=address,undefined` into a temp directory and runs it. It skips when no
`cc` is found. On frames such as 4×2 and 2×4 with every byte distinct:

- 0, 90, 180 and 270 against hand-written expected arrays, Y and V/U both;
- the same with padded rows (row stride larger than the width) and with planar chroma (pixel
  stride 1, separate U and V buffers): same output as the tight NV21 input;
- 90 then 270 gives back the original; 180 twice too;
- V/U pairs stay together (V never lands in a U slot).

Done: Kotlin and Python tests, build.

Review: with C11. Stop: no, go on to C7b.

### C7b. `fix(camera): build the frame converter with -O2`

Why: §1 (2026-12-18). Debug builds compile native code at `-O0`; at Medium and rotation 90 the MJPEG
stream delivered 10.7 fps from a 17 fps sensor, and 16.1 fps with `-O2` (§11 "Frame rate tests").

Files: `app/CMakeLists.txt` (`target_compile_options(camera_frame PRIVATE -O2)` and a two-line
comment).

Tests: `test_camera_frame.py` (its own `-O1` build with ASan and UBSan); the native test also passes
when built at `-O2` with the sanitizers. The JVM suite does not load native code.

Done: built in CI as part of the probe build (run 50427227755, the same line), tests above.
Review: Self-Review covers it (one build flag). Stop: no, go on to C7c (after C3R).

### C7c. `fix(camera): apply camera settings without restarting the camera process`

Why: §6 item 23; §1, 2026-12-19.

Files: `utils/CameraRules.kt`, `utils/Prefs.kt`, `service/CameraService.kt`, `KlipperInstance.kt`,
`utils/CameraFlash.kt` (if `answerTorch` needs the id passed in); tests `CameraRulesTest`,
`PrefsTest`, and a Robolectric test for the intent round trip.

Steps: §8.10. The commit body says that the dashboard can change these settings while the phone
sleeps, and that the camera used to be refused after such a change.

Tests:

- `CameraSettings.change`: camera id changed, auto to pinned and back, size changed → `REOPEN`; zoom
  only → `ZOOM`; rotation only, and nothing changed → `NONE`; id and zoom together → `REOPEN`.
- `settingsIntent` / `settingsFrom` round trip, auto (null id) included.
- `Prefs.cameraSettings` reads the four stored values (and the resolution's size).

Done: tests and build; the done-check grep in §8.10.

Review: with C7f. Stop: no, go on to C7d.

### C7d. `perf(camera): load WebRTC on the first signaling request`

Why: §8.11; §1, 2026-12-19.

Files: `utils/CameraRules.kt` (`OnceOrNull`), `service/CameraService.kt`; `CameraRulesTest`.

Steps: §8.11.

Tests (`OnceOrNull`): creates once and returns the same object; two threads racing get the same
object, and `create` ran once; a throwing `create` gives null, then null again without a second call;
`peek()` is null before the first `get()` and doesn't create.

Done: tests and build. On the next phone build, G7 checks that libwebrtc isn't loaded before a
WebRTC viewer.

Review: with C7f. Stop: no, go on to C7e.

### C7e. `feat(camera): open the camera only while someone watches`

Why: §6 item 22; §1, 2026-12-19. Source of the idea: octo4a `CameraService`
(`initUseCase`/`deinitUseCase`, `UNBIND_STREAM_DELAY_MS`), Ken's code; nothing is copied.

Files: `service/CameraService.kt`, `service/WebRTCManager.kt` (`onStreamingChanged`),
`utils/CameraRules.kt` (`CameraDemand`); `CameraRulesTest`.

Steps: §8.12, C7e part. The commit body names what counts as a viewer, the two grace times, and that
a refused open is tried again by the next viewer.

Tests (`CameraDemand.closeDelayMs`): no snapshot → 10 s; a snapshot 5 s ago → 55 s; 55 s ago → 10 s;
70 s ago → 10 s; a snapshot "in the future" (clock quirk) → at most 60 s.

Done: tests and build.

Review: with C7f. Stop: no, go on to C7f.

### C7f. `fix(camera): hold a snapshot until the exposure settles`

Why: §6 items 24 and 25; §1, 2026-12-19.

Files: `service/CameraService.kt`, `utils/CameraRules.kt` (`exposureSettled`,
`EXPOSURE_WAIT_MAX_MS`); `CameraRulesTest`.

Steps: §8.12, C7f part.

Tests (`CameraDemand.exposureSettled`): null state → true; `CONVERGED`, `FLASH_REQUIRED`, `LOCKED`
→ true; `SEARCHING`, `PRECAPTURE`, `INACTIVE` before 2000 ms → false, at 2000 ms → true.

Done: tests and build.

Review due (C7c..C7f: a new camera lifecycle, threads, broadcasts across processes):

```
/code-review high <C7c>^..<C7f> on feat/webrtc-camera
Files: service/CameraService.kt, service/WebRTCManager.kt, utils/CameraRules.kt, utils/Prefs.kt, utils/CameraFlash.kt, KlipperInstance.kt
Spec: docs/dev/webrtc-camera-plan.md on aquila, §1 (2026-12-19), §8.10-8.12, C7c-C7f
Correctness: every reader of the four camera settings in :camera uses the in-process copy; REOPEN, ZOOM and NONE as specified; the camera opens on the first viewer of each kind (MJPEG, snapshot, WebRTC peer, torch) and closes 10 s / 60 s after the last; a snapshot after a cold open is not sent before the exposure settles or 2 s pass; tap-to-focus still saves its focus with the shared callback
Simplicity: one demand check instead of reference counts; one capture callback; the restart path is left only for the master switch and the permission
Robustness: updateDemand only on cameraHandler; no reopen loop on onError or a refused open; a close scheduled before a new viewer is cancelled; libwebrtc made once, never by the frame gate or onDestroy; broadcasts after onDestroy are ignored
Production profile: one user (Ken), one Redmi Note 4 on Kalico wired to one Voxelab Aquila, web UIs over the home LAN. Drop findings that need another printer, several printers on one phone, or untrusted users on the network.
```

Stop: give the checkpoint, then the early check on the phone (§10, "Early check after C7f"), then C6.

### C8. Removed (ruling 2026-12-18)

A fixed 24 fps setting (f19fcc0). Dropped before any push; kept as `archive/feat/webrtc-camera-c8`.

### C8b. `feat(camera): add 4:3 sizes to the resolution setting`

Why: §6 item 21; ruling 2026-12-18.

Files: `utils/Prefs.kt`, `utils/SettingsRules.kt`, `firmwareweb/AndroidControlBackend.kt`,
`res/values*/strings.xml` (6 locales); tests `PrefsTest`, `PrefsSettersTest`, `SettingsRulesTest`.

Steps:

- `Prefs`: `CAMERA_RESOLUTION_MEDIUM_4_3 = 3`, `CAMERA_RESOLUTION_HIGH_4_3 = 4`; append
  `1280 to 960` and `1440 to 1080` to `CAMERA_RESOLUTION_PRESETS`. Appended, so stored values 0-2
  keep their meaning. The default stays Low; the comment on the presets names the two new ones.
- `CameraResolutions.nameRes`: the two new strings.
- `AndroidControlBackend`: the resolution options come from `CAMERA_RESOLUTION_PRESETS.indices`, and
  `applySetting("cameraResolution")` accepts a value in those indices, not `0..2`. The picker lists
  them in index order: Low, Medium, High, Medium 4:3, High 4:3.
- No change to `CameraService`, the native converter or WebRTC: they take whatever size the camera
  opens at.

Strings (keep each locale's word for Medium and High; existing labels unchanged):

| Name | values | es-rES | pt-rBR | ru | zh | zh-rTW |
|---|---|---|---|---|---|---|
| `CameraResolutionMedium43` | Medium 4:3 (1280×960) | Media 4:3 (1280×960) | Média 4:3 (1280×960) | Среднее 4:3 (1280×960) | 中 4:3（1280×960） | 中 4:3（1280×960） |
| `CameraResolutionHigh43` | High 4:3 (1440×1080) | Alta 4:3 (1440×1080) | Alta 4:3 (1440×1080) | Высокое 4:3 (1440×1080) | 高 4:3（1440×1080） | 高 4:3（1440×1080） |

Tests:

- Stored 3 and 4 map to 1280×960 and 1440×1080; 0-2 unchanged.
- Out of range clamps to the last preset (now High 4:3): update the two clamp tests
  (`PrefsTest`, `PrefsSettersTest`) to expect the last index, not `CAMERA_RESOLUTION_HIGH`.
- `nameRes`: each of the five has its own string.

Done: tests and build. Review: Self-Review covers it (a few lines, no new logic). Stop: no, go on
to C9.

### C9. `fix(camera): keep the WebRTC stream at the camera's resolution`

Why: §6 item 18.

Files: `service/WebRTCManager.kt`.

Steps:

1. A private `keepResolution(pc: PeerConnection)`: for each of `pc.senders`, read `parameters`, set
   `degradationPreference = RtpParameters.DegradationPreference.MAINTAIN_RESOLUTION` and every
   encoding's `maxBitrateBps = MAX_BITRATE_BPS`, and write it back with `setParameters`. If that
   returns false, or `encodings` is empty, `Log.w` once for that peer.
2. Call it in both flows from the `setLocalDescription` success callback, where the encodings exist.
   It runs on `peerEvents`, like every other peer call.
3. `MAX_BITRATE_BPS = 8_000_000`, with a one-line comment: the ceiling, not a target; the browser's
   bandwidth estimate still governs under it (§1).

Tests: none in the JVM (libwebrtc doesn't load there). Covered by review and G17.

Done: build.

Review: with C11. Stop: no, go on to C10.

### C10. `fix(camera): reuse the MJPEG output buffer across frames`

Why: §6 item 20.

Files: `utils/CameraRules.kt`; `service/CameraService.kt`; `CameraRulesTest`.

Steps:

1. `CameraRules.kt`: `class JpegOutput(initial: Int) : ByteArrayOutputStream(initial)` with
   `val bytes: ByteArray get() = buf` (the backing array; the frame is its first `size()` bytes), and
   `class JpegOutputPool(max: Int = 2)`: `take()` returns a pooled one after `reset()`, else a new
   `JpegOutput(256 * 1024)`; `give` keeps at most `max`. Thread-safe like `FrameBufferPool`.
2. The JPEG branch compresses into `jpegPool.take()` and calls
   `deliverFrame(out.bytes, out.size()) { jpegPool.give(out) }`. No `toByteArray`.
3. `deliverFrame`: a viewer whose `handler.post` returns false (its thread has quit) counts as done,
   so the release callback still runs once every viewer is through.

Tests (`JpegOutputPool`): a given output comes back from `take` with size 0; at most `max` are kept;
`bytes` holds what was written, with `size()` its length.

Done: tests and build.

Review: with C11. Stop: no, go on to C11.

### C11. `fix(camera): hand WebRTC frames it can encode without converting`

Why: §6 item 19. A pooled I420 frame that libwebrtc uses as is: no allocation and no conversion per
viewer, one copy into each viewer's encoder. Also the range fix (§1, ruling 2026-12-18; §11 smoke
finding 1): the camera's frames are full range (dataspace JFIF, 0x8c20000 in `dumpsys
media.camera`), H.264 is taken as limited range, so the I420 output is scaled on the way.

Files: `app/src/main/jni/camera_frame.c`, `camera_frame.h`, `camera_frame_jni.c`;
`utils/CameraFrameNative.kt`; `utils/CameraRules.kt`; `service/CameraService.kt`;
`service/WebRTCManager.kt`; `camera_frame_test.c`; `CameraRulesTest`.

Steps:

1. Converter: `camera_frame_to_i420(...)`, same inputs as `camera_frame_to_nv21` without rotation
   (WebRTC keeps rotation as metadata). Writes tight I420: Y (stride `width`), then U, then V
   (stride `width / 2`). One chroma loop serves both outputs: it takes a U and a V destination and
   an output step (NV21: V at `base`, U at `base + 1`, step 2; I420: two planes, step 1). No second
   copy of the row walk.
   Range: the I420 output goes through two 256-entry tables, `static const`, built from
   `Y' = 16 + round(Y * 219 / 255)` and `C' = 128 + round((C - 128) * 224 / 255)` (so 0-255 becomes
   16-235 for Y, 16-240 for U and V, and 128 stays 128). The lookup sits in the same loops; the NV21
   output (MJPEG, which is full range like JFIF) is not scaled.
2. JNI: `CameraFrameNative.toI420(y, u, v: ByteBuffer, yRowStride, uvRowStride, uvPixelStride,
   width, height, out: ByteBuffer): Boolean`; false when `out` isn't direct or is too small, as in C7.
3. `FrameBufferPool` becomes `FrameBufferPool<T>(max, allocate: (Int) -> T, sizeOf: (T) -> Int)`,
   same rule (exact size or allocate; keep at most `max`). `framePool` is the `ByteArray` one;
   `i420Pool` uses `ByteBuffer::allocateDirect` and `capacity()`.
4. `WebRTCManager.pushFrame(frame: ByteBuffer, width, height, rotation, release)`: slices the three
   planes (`duplicate`, position and limit, `slice`) and wraps them with `JavaI420Buffer.wrap`,
   passing `release`. Pushes as today, `buffer.release()` in the `finally`. `NV21Buffer` is no longer
   used; org.webrtc types stay inside the manager.
5. `CameraService`'s WebRTC branch: take a buffer from `i420Pool`, convert, push with
   `{ i420Pool.give(frame) }`. On false: give it back and drop the frame, as in C7. The JPEG branch is
   unchanged.

Tests:

- `camera_frame_test.c`: I420 output against expected arrays on tight NV21, padded and planar
  inputs; each I420 value is the NV21 value of the same frame through the tables.
- The tables: Y 0 → 16, 255 → 235; U/V 0 → 16, 128 → 128, 255 → 240; both never decrease.
- `FrameBufferPool<ByteBuffer>`: a buffer of the same capacity is reused, another capacity is
  dropped; the `ByteArray` tests still pass.

Done: Kotlin and Python tests, build.

Review due (C7..C11: new native code, the frame path, libwebrtc's late release, and a setting across
the app and the dashboard):

```
/code-review high <C7>^..<C11> on feat/webrtc-camera
Files: app/src/main/jni/camera_frame.c, camera_frame_jni.c, app/CMakeLists.txt, utils/CameraFrameNative.kt, utils/CameraRules.kt, service/CameraService.kt, service/WebRTCManager.kt, utils/Prefs.kt, utils/SettingsRules.kt, firmwareweb/AndroidControlBackend.kt, app/src/test/native/camera_frame_test.c, app/src/test/python/test_camera_frame.py
Spec: docs/dev/webrtc-camera-plan.md on aquila, §6 items 16-21, C7-C11 (C7b, C8b; C8 removed). C7c-C7f and C6 lie in this range but were reviewed on their own: drop findings in their code
Correctness: the converter turns clockwise like Matrix.postRotate, honours row and pixel strides, keeps V/U pairs, swaps the size for 90/270, and writes no byte past the frame; I420 plane offsets and strides match JavaI420Buffer.wrap; the range tables apply to I420 only, never to the MJPEG frame; MAINTAIN_RESOLUTION and the bitrate land on the sender in both flows; stored resolutions 0-2 keep their meaning
Simplicity: rotateJpeg and its imports gone; one row walk and one chroma loop for both outputs; one generic FrameBufferPool
Robustness: every pooled array, direct buffer and JPEG output given back at most once, including when libwebrtc releases late or a viewer's thread has quit; the JNI checks (direct buffers, sizes, rotation, even sizes) before writing; a converter failure drops the frame without killing :camera; applySetting rejects resolutions outside the presets
Production profile: one user (Ken), one Redmi Note 4 on Kalico wired to one Voxelab Aquila, web UIs over the home LAN. Drop findings that need another printer, several printers on one phone, or untrusted users on the network.
```

Stop: build the arm64 debug APK at the final HEAD and give its path. Record in §11, on aquila:
final hashes, sizes, test counts, and "GATE pending". Then give the GATE handoff (§10) to Ken. The
builder does not run the GATE. G18's numbers decide whether C12 is built (§1).

### C12. `feat(camera): feed WebRTC from its own camera output on the GPU`

Build only if G18 meets the trigger in §1; otherwise it stays specced and the PR goes without it.

Why: §6 item 13. The camera renders into a `SurfaceTexture`; each viewer's hardware encoder draws
that texture into its input surface. No CPU copy, nothing on `IO_POOL`, and WebRTC at its own size.

Checked in the AAR (2026-12-17):

- `HardwareVideoEncoder.encode` resets the codec whenever a frame's kind (texture or bytes) differs
  from its mode, and with an EGL context it starts in texture mode. So a session never mixes kinds.
  A session that only pushes bytes costs one reset, which makes the fallback workable.
- The camera writes the sensor turn (and a front camera's mirror) into the texture's transform.
  libwebrtc's `Camera2Session` undoes it with the package-private
  `CameraSession.createTextureBufferWithModifiedTransformMatrix`. The public
  `TextureBufferImpl.applyTransformMatrix(m, w, h)` takes the same matrix: `preTranslate(0.5, 0.5)`,
  `preScale(-1, 1)` if front-facing, `preRotate(-sensorOrientation)`, `preTranslate(-0.5, -0.5)`.
  Rotation then stays metadata, as today.
- The Redmi's screen is 1920×1080, so its preview size is 1080p. Every hardware level guarantees
  a GPU output plus a YUV reader, both at preview size. USB webcams have no such guarantee, hence
  the fallback. The Redmi's level is unchecked: step 4 logs it.

Files: `service/WebRTCManager.kt`, `service/CameraService.kt`, `utils/Prefs.kt`,
`utils/CameraRules.kt`, `ui/state/AppState.kt`, `ui/state/SettingsViewModel.kt`,
`ui/screens/ConfigScreen.kt`, `firmwareweb/AndroidControlBackend.kt`, `assets/firmware_web/app.js`,
`scripts/gen_firmware_web_i18n.py`, `assets/firmware_web/i18n.js` (regenerated),
`res/values*/strings.xml` (6 locales); tests `PrefsTest`, `PrefsSettersTest`, `CameraRulesTest`.

Steps:

1. Setting: `Prefs.cameraWebRtcResolution`, key `camera_webrtc_resolution`, default
   `CAMERA_RESOLUTION_MEDIUM`, with `cameraWebRtcWidth`/`Height`. Copy `cameraResolution`'s path
   end to end (normalizer, setter event and the in-place broadcast of C7c, with two more
   `CameraSettings` fields whose change is `REOPEN`, `AppState`, `SettingsViewModel`, the
   dashboard's `camera.webrtcResolution` and `applySetting("cameraWebRtcResolution")`, an `app.js`
   `selectRow`, `FROM_APP`). `ConfigScreen`: a row under **Camera resolution** with the same picker
   and the same three option labels, and `CameraResolutionHint` under the Camera resolution row.
2. `CameraRules.closestSize(sizes: List<Pair<Int, Int>>, width, height): Pair<Int, Int>?`:
   `onOpened`'s nearest-size pick moved out unchanged, used for both outputs.
3. `WebRTCManager`:
   - `init()`: `EglBase.create()`; its context goes to `DefaultVideoEncoderFactory` (the decoder
     factory stays without one; nothing is received). Create
     `SurfaceTextureHelper.create("webrtc_camera", eglContext)` and `startListening` on the sink
     below. Replace d0db31f's no-EGL comment with one line on why the context is back.
   - `cameraSurface(width, height, sensorOrientation, frontFacing, rotation): Surface`:
     `setTextureSize`, `setFrameRotation(rotation)`, keep the matrix above, return a new `Surface`
     on the helper's texture. `closeCameraSurface()` releases that `Surface`.
   - Sink, on the helper's thread: return when not streaming (the helper releases the frame).
     Otherwise apply the matrix, then call `onFrameCaptured` under `frameLock`, as `pushFrame` does.
   - `release()`: `stopListening`, `dispose` the helper, then `EglBase.release()`, after the factory.
   - `pushFrame` (C11) stays for the fallback.
4. (Changed 2026-12-19, to spec in detail when C12 is built: with no WebRTC switch the session has
   the WebRTC output only while a WebRTC peer is streaming. When the first peer connects and after the
   last one leaves, plus C7e's stream grace, the session is rebuilt inside the open camera. Until then
   it is today's one-output session.) `CameraService.onOpened`: when a WebRTC peer is streaming and
   this camera id is not marked refused, add
   `cameraSurface(...)` at `closestSize` of `getOutputSizes(SurfaceTexture::class.java)` to the
   session's outputs and to the repeating request, and set `gpuFeed = true`. Log once per open: camera
   id, `INFO_SUPPORTED_HARDWARE_LEVEL`, both sizes.
5. The reader callback: `toWebRtc = !gpuFeed && webRtc?.isStreaming == true`. Every session feeds
   WebRTC from exactly one path.
6. Fallback: `onConfigureFailed`, or an `IllegalArgumentException` from `createCaptureSession`,
   with the WebRTC output in. Then `Log.w`, mark the camera id refused for the life of the process,
   close and reopen. The reader-only session feeds WebRTC through C11 at the MJPEG size.
7. `closeActiveCamera`: `closeCameraSurface()` after the session closes; `gpuFeed = false`.

Nothing is deleted: C11's path is the fallback.

Range: no scaling here. The GPU samples the camera's texture as RGB, and the encoder's input
surface converts that to its own YUV range. G21 checks it the way §11 smoke finding 1 measured it.

Strings (check the wording against each locale's existing camera strings, as the switch strings
were checked; that table is in `archive/feat/webrtc-camera-switches`' era of this file):

| Name | values | es-rES | pt-rBR | ru | zh | zh-rTW |
|---|---|---|---|---|---|---|
| `CameraWebRtcResolution` | WebRTC resolution | Resolución de WebRTC | Resolução do WebRTC | Разрешение WebRTC | WebRTC 分辨率 | WebRTC 解析度 |
| `CameraResolutionHint` | Sizes MJPEG, snapshots and timelapse. WebRTC has its own resolution. | Define el tamaño de MJPEG, las capturas y el timelapse. WebRTC tiene su propia resolución. | Define o tamanho do MJPEG, das capturas e do timelapse. O WebRTC tem sua própria resolução. | Задаёт размер MJPEG, снимков и таймлапса. У WebRTC своё разрешение. | 用于 MJPEG、快照和延时摄影。WebRTC 有单独的分辨率设置。 | 用於 MJPEG、快照和縮時攝影。WebRTC 有獨立的解析度設定。 |

Assumed (say so if wrong): the new row reuses the Low/Medium/High labels, including Low's
"best for remote/OctoEverywhere"; the helper lives as long as the process, with a new `Surface`
per camera open.

Tests: Prefs default Medium, out-of-range values normalized, setter as `cameraResolution`;
`closestSize` exact, nearest and empty (null); Python tests (i18n current, `node --check app.js`).
The texture path has no JVM test (EGL doesn't run there): G20-G23.

Done: Kotlin and Python tests, build.

Review due (EGL and a second camera output, threads and the fallback):

```
/code-review high <C12>^..<C12> on feat/webrtc-camera
Files: service/WebRTCManager.kt, service/CameraService.kt, utils/Prefs.kt, utils/CameraRules.kt, ui/state/AppState.kt, ui/state/SettingsViewModel.kt, ui/screens/ConfigScreen.kt, firmwareweb/AndroidControlBackend.kt, assets/firmware_web/app.js
Spec: docs/dev/webrtc-camera-plan.md on aquila, §1 (2026-12-17 C12 rulings), C12
Correctness: the transform matches Camera2Session's (mirror only for front-facing, -sensorOrientation); frame size and rotation metadata as with C11; a session never pushes both texture and byte frames; the setting applies in place like resolution does (C7c); the session gains and loses the WebRTC output with the first and last WebRTC viewer
Simplicity: closestSize shared by both outputs; the setting copies cameraResolution's path; no second frame gate
Robustness: helper, EglBase, Surface and session released in order on close, reopen and destroy; frames dropped while nobody streams are released once; the fallback reopens once per camera id, not in a loop
Production profile: one user (Ken), one Redmi Note 4 on Kalico wired to one Voxelab Aquila, web UIs over the home LAN. Drop findings that need another printer, several printers on one phone, or untrusted users on the network.
```

Stop: build the arm64 debug APK, record C12 in §11 with "GATE pending", and give Ken G20-G23.

## 10. GATE: on the Redmi Note 4

Ken runs it with the phone. Production profile: one user, the Redmi Note 4 on Kalico wired to the
Aquila, home LAN. **The PR is held until every item passes**, with results recorded in §11.

**Install without losing the setup.**

1. Check the installed app's signer:
   `adb shell pm path com.brozinga.klippocket`, `adb pull` the APK, `apksigner verify
   --print-certs`.
2. Install only an APK signed with the same key. Either re-sign the builder's arm64 debug APK with
   Ken's key (the `apksigner sign` command from `.github/workflows/build-aquila-apk.yml`), or build it
   through that Action from a test branch that has the workflow file. Preferred since 2026-12-19:
   push a `ci/*` branch holding `aquila` + a merge of `feat/webrtc-camera` + the CI workflow commit.
   `ci-check.yml` runs the tests and uploads the re-signed arm64 debug APK
   (`gh run download <id> -n KlipPocket-arm64`), so the phone build needs no second 15-minute run
   through `build-aquila-apk.yml`. A `ci/*` branch of the feature alone gives an installable APK
   too, but without the DWIN display code from `aquila`.
3. Never uninstall, which wipes the printer profile. If a reinstall can't be avoided, download
   `printer.cfg` and `moonraker.conf` through Moonraker first.
4. Run `adb shell sync` after setup (aquila plan, Phone bring-up).
5. Logs: `adb logcat -s beam_camera WebRTCManager`.

**Checks.** Rotation 0 unless stated; Low (640×480) unless stated.

| # | Check | Pass when |
|---|---|---|
| G1 | Settings after upgrade | No MJPEG or WebRTC switch and no streams hint, in the app or the dashboard settings card; the camera settings look as upstream's (rewritten 2026-12-19) |
| G2 | No generated entry (C4R) | After C4R's one-time cleanup and a printer start: no `klippocket_webcam.conf` in `config/`, no include line in `moonraker.conf`, Moonraker starts, and Mainsail lists only the cameras added by hand |
| G3 | Mainsail, LAN browser | A camera added by hand as camera-streamer WebRTC at `http://<ip>:8889/webrtc`, snapshot `http://<ip>:8889/snapshot`, plays; it can be edited and deleted; `chrome://webrtc-internals` shows H264 outbound at the camera's resolution; note latency next to MJPEG |
| G4 | Fluidd | Same as G3 |
| G5 | Dashboard (4400) | Camera tab shows `WebRTC` and plays; tap-to-focus lands on the tapped spot at rotation 0 and 90; flash works |
| G6 | MJPEG still works | `http://<ip>:8889/` streams in a browser; preview tab plays; `/snapshot` returns a JPEG; a timelapse frame is taken; Obico (if enabled) gets snapshots |
| G7 | libwebrtc on demand (C7d; rewritten 2026-12-19) | After a printer start and MJPEG viewers only, `adb shell grep -c libjingle /proc/<pid of :camera>/maps` is 0; after the first WebRTC viewer it is not 0, and the picture shows within the dashboard's 10 s |
| G8 | ~~MJPEG off, WebRTC on~~ | Removed 2026-12-19 with the switches. `http://<ip>:8889/` streams to the laptop, as G6 checks |
| G9 | The camera rests (C7e; rewritten 2026-12-19) | With no viewer, `adb shell dumpsys media.camera` lists no open device for the app; one MJPEG viewer opens it (logcat open line), and 10 s after it leaves the camera closes; a lone `/snapshot` opens it and it closes about 60 s later; the same for a WebRTC viewer, and for the preview tab |
| G10 | Settings in place (C7c; rewritten 2026-12-19) | Phone screen off and dozing, a viewer on the laptop: change rotation, zoom, resolution and camera from the dashboard, one at a time. `:camera` keeps its pid (`pidof`), no `CAMERA_DISABLED` in logcat, and each change shows in the picture (resolution and camera after a reopen of under a second) |
| G11 | Recovery (reworded 2026-12-20) | Wi-Fi off on the viewing laptop for 10 s: Mainsail shows TRY AGAIN (its own limit, §11 "Phase 8 fixes"); after TRY AGAIN the stream plays again. A loss of 5 s or less with the interface up: the stream comes back by itself. Closing the tab: "Closing WebRTC peer" in logcat within 30 s. Four viewers on one page: with three peers open, a new one closes the first peer that is in its disconnect grace or not yet connected, else the oldest; no crash; three play |
| G12 | Printer timing under load (added: aquila plan Risk 1) | A soak pass of `gxp_cold_x9.gcode` (or a real print) with Mainsail on WebRTC throughout: no "Timer too close" or "Lost communication", `srtt` in the 2026-12-06 band (7-13 ms), retransmits comparable; note `:camera` CPU from `top` |
| G13 | Boot | Reboot with autostart: the hand-added WebRTC camera plays in Mainsail and the dashboard plays |
| G14 | Medium (1280×720), then High (1920×1080) | WebRTC and MJPEG pictures upright, not skewed, correct colors, at rotation 0 and 90. Range (C11): luma percentiles of a WebRTC screenshot are within a few levels of a `/snapshot` taken at the same time, measured as in §11 smoke finding 1 |
| G15 | MJPEG with rotation (C7): Medium, rotation 90, no WebRTC viewer | From a laptop, `timeout 10 curl -s -o s.bin http://<ip>:8889/stream; grep -ac "Content-Type: image/jpeg" s.bin` gives clearly more than the 59 frames in §11; the picture faces the same way as before C7, is not mirrored, and has correct colors; repeat at rotation 180 and 270; `/snapshot` faces the same way; note the `IO_POOL` thread's CPU in `top -H` |
| G16 | Converter speed (C7b): Medium, rotation 90, no WebRTC viewer, one `curl` | Frames in 10 s at the laptop are at least 90% of the sensor rate, read from `android.sensor.frameDuration` in `adb shell dumpsys media.camera` during the count (before C7b: 107 from a 17.1 fps sensor; with `-O2`: 161). Note the `IO_POOL` thread's CPU |
| G17 | Resolution held (C9): High, rotation 0, WebRTC only, Mainsail in Chrome | In `chrome://webrtc-internals`, the inbound video's frame width and height stay 1920×1080 for 2 minutes, with the room light on and off; note the bitrate. Repeat in Firefox (`about:webrtc`) |
| G18 | CPU at High (C11): rotation 90, WebRTC only, no MJPEG client | `top -H` on `:camera` with one viewer, then two: note each busy thread's CPU, the fps the browser shows, and the sensor rate from `android.sensor.frameDuration` (the camera's frame rate in §1's trigger; about 17 fps in the room light, 30 with light on the bed). These numbers decide whether the GPU-surface feed is built (§1) |
| G19 | Rotation stays metadata | In the G17 session's SDP (offer and answer, both browsers), `urn:3gpp:video-orientation` is listed; the inbound frame is landscape at rotation 90 while the picture shows upright. If it is missing, note the browser: libwebrtc then turns frames on the CPU |
| G20 | CPU with the GPU feed (C12, if built): G18's setup, WebRTC resolution High | logcat's open line shows two outputs and the hardware level (record it); `top -H` on `:camera` with one viewer, then two, next to G18's numbers; the browser shows the camera's frame rate; note `dumpsys battery` temperature after 10 minutes, next to the same after C11 |
| G21 | Picture with the GPU feed (C12) | WebRTC upright, not mirrored, correct colors, facing the same way as MJPEG at rotation 0, 90, 180 and 270; G19 still holds; dashboard tap-to-focus lands on the tapped spot at 0 and 90; range as in G14 |
| G22 | Two sizes (C12): WebRTC High, Camera resolution Low | Inbound frame 1920×1080 in `chrome://webrtc-internals` while `/snapshot` is 640×480; a WebRTC and an MJPEG viewer play together; after the upgrade the WebRTC row reads Medium, app and dashboard; the hint shows under Camera resolution |
| G23 | One output without a WebRTC viewer, and the fallback (C12) | MJPEG viewers only: logcat shows a one-output session; a WebRTC viewer joins: two outputs, and both play; it leaves: one output again after the stream grace. With a USB webcam, if one is at hand: either two outputs, or the refused line and WebRTC still plays at the MJPEG size. Without one: "not checked" (rewritten 2026-12-19) |
| G24 | 4:3 sizes (C8b) | The setting lists five sizes in the app and the dashboard; a saved Low, Medium or High is unchanged after the upgrade. At Medium 4:3 and High 4:3, rotation 0 and 90: `dumpsys media.camera` shows the ImageReader at 1280x960 / 1440x1080; `/snapshot` has that size (turned at 90); the WebRTC inbound frame matches; the picture is upright with correct colors and shows more of the scene than its 16:9 neighbour |
| G25 | Snapshot after a rest (C7f) | Camera closed for over 70 s: `/snapshot` answers within about 2.5 s, and its mean luma is within a few levels of a `/snapshot` taken 10 s later (the reopen test's first frame was clearly darker, §11) |
| G26 | Torch with no viewer (C7e) | No viewer; torch on through Moonraker's power device or the dashboard: the LED lights (the camera opens); torch off: the camera closes about 10 s later |
| G27 | Snapshot users don't thrash (C7e) | A print with timelapse (and Obico, if enabled): logcat's open lines stay few, the camera staying open while snapshots come less than 60 s apart; note how many opens per hour |
| G28 | Fresh `:camera` while the phone sleeps (open issue, §7) | (a) Screen off and dozing, start the printer from the dashboard, then open a viewer from the laptop; (b) reboot with autostart, leave the screen off, then a viewer. Record whether the camera opens or `CAMERA_DISABLED` shows. A failure is recorded in `docs/dev/open-issues.md`, not a GATE fail |
| G29 | Reopen while dozing (C7e) | Camera closed and the screen dozing for 10 minutes: a Mainsail viewer and the dashboard both get a picture, as in §11 "Reopen test" |
| G30 | USB webcam while the camera rests (C7e) | If a webcam is at hand: plug it in with no viewer, no camera opens; a viewer then gets the webcam (auto mode). Without one: "not checked" |

Not covered on device: the release build's R8 rules (checked statically in C2).

### Early smoke test (after C5, before C6)

Decided 2026-12-18, with Ken. C1..C5 hold everything WebRTC needs, and C7 and C8 change only the MJPEG
rotation and the frame rate. So a short run on the phone now finds a WebRTC bug while it is one fix, not
after C7 and C8 are stacked on top. The dashboard player has only run against a mocked peer connection,
and libwebrtc, the H.264 encoder and Mainsail's client have never met on the Redmi. The full GATE stays
after C8.

Build under test: `feat/webrtc-camera` at 275c35b (C5 and its review fix). Same install rules as the
GATE above: same signing key, never uninstall.

Run G1, G2, G3 or G4, G5, G7, G8, as written in the table then (G2, G3 and G7 checked the generated
entry; they now read as rewritten after C4R). Leave G9..G16 for the GATE: G12 should run
once, on the final build, and G15 and G16 test C7 and C8, which do not exist yet.

The APK: CI (`ci-check.yml`) builds the APKs but uploads none. `build-aquila-apk.yml` builds the arm64
debug APK and re-signs it with Ken's key, but runs only on a push to `aquila` that touches the workflow
file, or by hand once the file is on `main`. Ken decides how to get a build: a test branch off `aquila`
holding the feature commits, or another way. Do not push the feature commits to `aquila` itself.

Record the results in §11, "Smoke test (after C5)". A failure becomes a fix commit on the feature
branch before C6 starts. C6 follows once Ken says the smoke test is done.

### Early check after C7f (before C6)

Decided 2026-12-19, with Ken. C7c-C7f change when the camera opens and how settings reach it; C8b-C12
build on that. A short run on the phone finds a lifecycle bug before the CPU work is stacked on top,
as the smoke test did for WebRTC.

Build: a throwaway `test/...` branch = `aquila` + a merge of `feat/webrtc-camera` at C7f + the
one-line workflow change, built by `build-aquila-apk.yml`, installed with `adb install -r` (same key,
never uninstall); the branch is deleted after. Ken asks for the push (§2).

Run G1, G5, G6, G7, G9, G10, G25, G26, G28, G29, and G30 if a webcam is at hand. G27 needs a print:
run it if one is going, else leave it for the GATE.

Record the results in §11, "Early check (after C7f)". A failure becomes a fix commit before C6.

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
| C12 | | | Built only if G18 meets §1's trigger |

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

### GATE (date, app build hash)

Pending (2026-12-19). Build under test: `feat/webrtc-camera` at e6123c7 (C11, with C8b-C10 below it), as the arm64 debug APK of CI run 50544876802 on `ci/webrtc-c8b` (63d4e58), signed with Ken's debug key. Not installed yet.

| # | Result | Notes |
|---|---|---|
| G1-G19 | | |
| G20-G23 | | only if C12 is built |
| G24 | | |
| G25-G30 | | G8 removed 2026-12-19; G28 is recorded, not passed or failed |

## 12. Risks

1. **Host timing.** H.264 runs on the hardware encoder, but `:camera` gains libwebrtc's threads.
   Klippy runs in its own process, so a WebRTC crash can't take it down, but load can. G12 checks.
2. ~~Stale address~~: withdrawn with the generated entry (ruling 2026-12-18); the user owns the
   camera's URLs, as for MJPEG.
3. **The 2021 library.** It has known CVEs. The server receives no media, so the attack surface is
   SDP, ICE, DTLS and RTCP from LAN peers. Outside the production profile; worth a line in the PR.
4. **Release build.** R8 is verified only statically.
5. **License** (§5): may block the upstream PR.
6. **Frontend clients.** The two frontends' clients were read from source, not run against this
   server. G3 and G4 are the real check. (The generated `mjpegstreamer` entry this risk named is
   gone with C4R.)
7. **A reopen refused on other phones.** The Redmi allowed every reopen in the background (§11
   "Reopen test"), but upstream users run other phones and Android versions. If one refuses, its
   camera stays closed until the app comes forward; a viewer gets nothing meanwhile. Logged, and
   retried by the next viewer (§1). Worth a line in the PR.
8. **A first picture a little later.** Each viewer after a rest waits for the camera to open (about
   0.4 s), a snapshot up to about 2 s more for the exposure, and the first WebRTC viewer for libwebrtc
   to load. G7, G25 and G29 measure it.
9. **The camera opens without anyone looking.** Timelapse, Obico and OctoEverywhere keep it open
   while they take snapshots, and a forgotten browser tab keeps it open for good. That is today's
   behaviour, so no worse; G27 counts the opens.
