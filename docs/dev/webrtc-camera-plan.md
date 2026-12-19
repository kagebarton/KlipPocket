# Plan: WebRTC camera for KlipPocket

Model: Claude Sonnet 5.5

Port the WebRTC camera from Ken's octo4a fork to KlipPocket's camera server on port 8889, next
to MJPEG and snapshots. Add two switches (MJPEG, WebRTC) and let the 4400 dashboard play WebRTC.
Users add the WebRTC camera to Fluidd and Mainsail by hand, as they do the MJPEG one (ruling
2026-12-18, §1). The work is headed upstream to
Brozinga/KlipPocket; Ken decides about the pull request after the on-device GATE (§10) passes.

Context: `aquila-plan.md` §5 and Phase 3.

## 1. Decisions

From Ken's handoff (2026-12-08):

- Dependency `com.infobip:google-webrtc:1.0.0035529`, the version tuned on this phone. Not the
  newer 1.0.48246t.
- Both signaling flows: client offers (`offer` → `answer`), and server offers (`request` → server
  offer → client `answer`, plus `remote_candidate`).
- Two switches, MJPEG and WebRTC, both on by default. Both off means the camera does not start.
- License: Ken decides before any PR, not before coding (§5).

From Ken's answers (2026-12-08):

- ~~Registration: an include file~~ and ~~one listed camera, WebRTC preferred~~: both withdrawn
  2026-12-18, see below.
- **MJPEG off** stops the MJPEG stream for LAN clients (404).
  Loopback clients keep it: the app's preview tab and the dashboard's MJPEG relay. `/snapshot`
  stays on while the camera runs.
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
- **The camera session is fixed per start.** WebRTC off: today's one-output session. On: two
  outputs, WebRTC's fed every frame and dropped while nobody watches. A camera that refuses two
  outputs (some USB webcams) falls back to C11's CPU path at the MJPEG size.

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

Assumptions (say so if wrong):

- The existing **Enable camera server** switch stays as the master switch. The two new switches sit
  under it. The camera runs when the master is on and at least one stream is on.
- The dashboard's settings card gets the same two switches, since it mirrors the app's camera
  settings and is Ken's main UI (§8.8).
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
- Don't push and don't open a PR. Ken decides. (Exception: C4R's force-push, after Ken confirms.)
- From C4R on, `feat/webrtc-camera` holds no C4. Hashes C3, f5699ad, C5 and 275c35b in §11 name the
  old commits, reachable from the tag `archive/feat/webrtc-camera-c4`; C4R's row maps them to the new
  ones.
- C8 was dropped 2026-12-18: `feat/webrtc-camera` went back to C7 (d360562) and C7b (a425f65) sits
  on it. f19fcc0 is reachable from the tag `archive/feat/webrtc-camera-c8`.
- To record results here: commit the feature work first (never switch with uncommitted changes),
  `git switch aquila`, edit §11, commit with a plain sentence, `git switch feat/webrtc-camera`.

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
- The camera opens when the service starts and stays open; there is no bind-on-demand.
- `onDestroy` ends with `Process.killProcess(myPid())`. Settings changes restart the service
  (`KlipperInstance.onCameraSourceChanged`), because `:camera` only sees Prefs as they were when it
  started.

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
4. **The preview tab and the dashboard read MJPEG over loopback.** Hence MJPEG-off only refuses LAN
   clients.
5. **octo4a's camera is CameraX + NanoHTTPD; KlipPocket's is Camera2 + raw sockets.** Only
   `WebRTCManager` ports nearly verbatim. The route, the request parsing and the frame feed are
   new code.
6. **The request-line read** swallows POST bodies and stalls the server on a silent client. Browsers
   can open idle preconnect sockets, which makes the stall likelier once the server takes POSTs.
   Fixed in C1, which is needed for `/webrtc` and also fixes the pre-existing stall.
7. **`onStreamActiveStatusChanged`** exists in octo4a to bind the camera when a peer connects.
   KlipPocket keeps the camera open, so it is dropped.
8. **Prefs are cached per process.** `:camera` restarts on change (existing pattern).
9. **R8.** The AAR has no consumer rules; libwebrtc calls Java by name over JNI. Keep rules are
   needed, and the GATE runs a debug build, so a release build is only checked statically (C2).
10. **The dashboard can't reach :8889** (CSP `connect-src 'self'`; 8 KB body cap). Signaling goes
    through a new same-origin route that relays to the camera server. Video still flows directly
    between the phone and the browser.
11. **Upstream users who enable the camera** see no change in Fluidd/Mainsail on upgrade: their
    hand-added MJPEG camera keeps working (both switches default on). WebRTC is theirs to add.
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
14. **Installing on the phone for the GATE.** The Aquila Action can't build this branch (a manual
    run needs the workflow on `main`). A debug APK built on the dev machine has a different
    signature from the installed app, and uninstalling wipes the printer profile. See §10.
15. **The UI tests** (`connectedArm64DebugAndroidTest`) erase the app's data on the device. Never run
    them on Ken's phone; they aren't part of this plan.

## 7. Scope

**In:** the dependency and keep rules, the `/webrtc` route with both flows, the frame feed, the two
switches (app and dashboard), WebRTC in the dashboard camera tab,
strings in every locale, docs in every language, turning the JPEG frame without a second encode
(C7), the converter built with `-O2` (C7b), two 4:3 sizes (C8b), the CPU work per frame (C9-C11, §6 items 18-20), and the
GPU-surface feed with its WebRTC resolution setting (C12, built only if G18 shows the need).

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

## 8. Design

### 8.1 Camera server routes (8889)

| Request | MJPEG on | MJPEG off | WebRTC off |
|---|---|---|---|
| `GET /snapshot`, `GET /webcam/?action=snapshot` | JPEG | JPEG | JPEG |
| `/torch*` | loopback only, unchanged | same | same |
| `POST`, `OPTIONS /webrtc` | signaling (§8.3) | signaling | 404 |
| `GET /webrtc` | 405 | 405 | 404 |
| Any other `GET` (the stream) | stream | loopback: stream; LAN: 404 | per MJPEG column |
| No request line within 5 s, or EOF | close | close | close |

The camera doesn't run at all when both switches are off.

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
- drop `onStreamActiveStatusChanged` and `updateStreaming`'s callback (§6.7); keep `isStreaming`;
- reword the comment that says OctoPrint doesn't reconnect: the 15 s grace now serves Mainsail's and
  Fluidd's own retries and brief Wi-Fi drops;
- `preferH264` calls `WebRtcSignal.preferH264`;
- `pushFrame`'s `e.printStackTrace()` becomes `Log.w`. No `Log.d` and no per-frame logging anywhere.
  The `Log.i` on peer close and the `Log.w` on setup failures stay: they are operational.

Keep the constants (15 s grace, 10 s setup, 30 s connect, 3 peers), the threading rule (everything
on `peerEvents`), `frameLock`, and both encoder/decoder factory choices.

### 8.5 Frame feed (in `CameraService`)

- `private var webRtc: WebRTCManager? = null`, created and `init()`ed in `onCreate` **before**
  `ServerThread` starts, and only when WebRTC is on (C3; C2 creates it always). `ServerThread` is a
  static nested class, so pass the manager in through its constructor.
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

### 8.6 Switches

- `Prefs.isCameraMjpegEnabled` (key `camera_mjpeg`, default `true`) and
  `Prefs.isCameraWebRtcEnabled` (`camera_webrtc`, default `true`). Derived:
  `Prefs.isCameraRunning = isCameraEnabled && (mjpeg || webrtc)`.
- Rules in `utils/CameraRules.kt`, `object CameraStreams`:
  - `shouldRun(enabled, mjpeg, webrtc)`;
  - `servesStream(mjpeg, loopback) = mjpeg || loopback`.
  - (`listed` and `Service`, for the Moonraker entry, are gone with it: C4R.)
- Every place that starts the camera or shows it uses `isCameraRunning`:
  - `KlipperInstance` L454 (printer RUNNING), `ensureCameraServer` (L686), the rebind in
    `onCameraSourceChanged` (L712);
  - `NavHost` (camera tab, L78-80 and L124) and `PrintMonitorViewModel.cameraEnabled`;
  - `AndroidControlBackend.openCameraStream`;
  - `SettingsViewModel.setCameraEnabled` and `refreshCameraSwitch`, which today pass the master value
    straight to `onCameraConfigChanged` and would start the camera with both streams off. They pass
    `Prefs.isCameraRunning` instead.

  The master switch row keeps showing `isCameraEnabled`.
- `AppState`: flows for the two switches and a `cameraRunning` flow, refreshed where `cameraEnabled`
  is.
- Changing either switch calls a new `KlipperInstance.onCameraStreamsChanged()`: stop the service if
  it is bound, then bind it again if `isCameraRunning`. That covers on→off, off→on and a restart for
  `:camera` to read the new Prefs.
- Settings UI (`ConfigScreen`, camera section): two `KlipSwitchRow`s right under **Enable camera
  server**, then the hint as `bodyMedium` / `InkMuted` text, as `ObicoServerHint` is shown.

Strings (`values*/strings.xml`). Check the wording against each locale's existing word for
"printer" and adjust if it differs:

| Name | values | es-rES | pt-rBR | ru | zh | zh-rTW |
|---|---|---|---|---|---|---|
| `CameraMjpeg` | MJPEG stream | Transmisión MJPEG | Stream MJPEG | Поток MJPEG | MJPEG 视频流 | MJPEG 影像串流 |
| `CameraWebRtc` | WebRTC stream | Transmisión WebRTC | Stream WebRTC | Поток WebRTC | WebRTC 视频流 | WebRTC 影像串流 |
| `CameraStreamsHint` | MJPEG off stops the stream for other devices; this app and the dashboard keep it. With both off, the camera does not start. | Con MJPEG desactivado, los demás dispositivos no reciben la transmisión; esta app y el panel la siguen recibiendo. Con ambos desactivados, la cámara no se inicia. | Com o MJPEG desativado, outros dispositivos não recebem o stream; este app e o Dashboard continuam recebendo. Com os dois desativados, a câmera não inicia. | Если MJPEG выключен, другие устройства не получают поток; это приложение и Dashboard продолжают его получать. Если оба выключены, камера не запускается. | 关闭 MJPEG 后，其他设备无法获取视频流；本应用和 Dashboard 仍可使用。两者都关闭时，摄像头不会启动。 | 關閉 MJPEG 後，其他裝置無法取得影像串流；本應用程式和 Dashboard 仍可使用。兩者皆關閉時，相機不會啟動。 |

The hint's text changed on 2026-12-18 (ruling in §1): the old one said Fluidd and Mainsail get the
listed camera. "Dashboard" follows each locale's `FirmwareWebSection` ("Panel" in es-rES).

### 8.7 Moonraker registration

None (ruling 2026-12-18). The design that stood here (an include file written before every printer
start, a LAN-address picker, a network watcher that restarted an idle Moonraker) is in
`archive/feat/webrtc-camera-c4` and in this file's history before the ruling. `moonraker.conf`,
`default.conf`, `MoonrakerConfig.kt` and `BaseMoonrakerService.kt` stay as upstream has them.

### 8.8 Dashboard

- `AndroidControlBackend`:
  - the settings `camera` object gains `mjpeg` and `webrtc`;
  - `applySetting` handles `cameraMjpeg` and `cameraWebRtc` through the same `SettingsViewModel`
    setters as the app;
  - `camera()` gains `running` and `webrtc` (on and running);
  - `openCameraStream` checks `isCameraRunning`.
- New `ControlBackend.webRtcSignal(body: String): CameraReply?`, with
  `data class CameraReply(status, contentType, body)`; null when the camera server can't be reached.
  The Android side posts the body to `127.0.0.1:8889/webrtc` (`HTTP/1.0`, connect timeout 1.5 s as
  `openCameraStream` uses, read timeout 15 s, longer than the 10 s setup timeout) and parses the
  answer with `CameraHttp.readLine`/`readHeaders`. Don't write another HTTP reader.
- `FirmwareWebServer`: `POST /api/camera/webrtc`, authenticated and guarded like the other camera
  POSTs. It is exempt from the 8 KB JSON pre-parse (as `/api/upload` is), takes at most 64 KB (413),
  and passes the reply's status, type and body through. 503 when `webRtcSignal` returns null.
- `assets/firmware_web/app.js`, camera tab:
  - when `cam.webrtc`, play WebRTC in a `<video autoplay muted playsinline>` that is reused across
    renders like `camImg`. The flow is Mainsail's server-offer flow over the `api()` helper:
    `request` → offer → `RTCPeerConnection({iceServers: []})` → recvonly video transceiver →
    trickle `remote_candidate` → answer;
  - fall back to today's MJPEG `<img>` when WebRTC is off, when the relay answers 404 or 503, on
    `failed`, or when not connected 10 s after the answer. Stay on MJPEG until the tab is opened
    again;
  - `stopStream` closes the peer connection and clears `srcObject`;
  - `tapFocus` uses `videoWidth`/`videoHeight` for the video;
  - a small muted label under the view says `WebRTC` or `MJPEG` (protocol names, not translated);
  - `cam.enabled` false keeps the `cameraOff` box. Enabled but not running (both switches off)
    shows `CameraStreamsHint`.
- Settings card: two `switchRow`s after `EnableCamera`, then the hint.
- `scripts/gen_firmware_web_i18n.py`: add `CameraMjpeg CameraWebRtc CameraStreamsHint` to
  `FROM_APP`, then run it (the Python tests check the file is current).

### 8.9 Frame rate (C8): removed

C8 is dropped (§1, 2026-12-18). Its design is in `git show archive/feat/webrtc-camera-c8` and in this
file's history.

## 9. Commits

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

### C3. `feat(camera): add MJPEG and WebRTC switches`

Files:

- `utils/Prefs.kt`, `utils/CameraRules.kt` (`CameraStreams`).
- `ui/state/AppState.kt`, `ui/state/SettingsViewModel.kt`, `ui/screens/ConfigScreen.kt`,
  `ui/NavHost.kt`, `ui/state/PrintMonitorViewModel.kt`.
- `KlipperInstance.kt`; `service/CameraService.kt` (create the manager only when WebRTC is on; route
  gating per §8.1); `firmwareweb/AndroidControlBackend.kt` (`openCameraStream` gate only; the rest is
  C5).
- `res/values*/strings.xml` (6 locales, §8.6).
- Tests: `PrefsTest`, `PrefsSettersTest`, `CameraRulesTest`.

Steps: §8.6 and the route gating in §8.1. The loopback check uses `sock.inetAddress.isLoopbackAddress`,
as `answerTorch` does. With WebRTC off, `/webrtc` answers 404 with CORS.

Tests:

- Defaults: both switches on.
- Setters store and read back.
- `isCameraRunning` is false with both off, and false without the camera permission.
- `shouldRun`: full truth table (8 cases).
- `servesStream`: 4 cases.
- (`listed` tests: removed in C4R.)

Done: tests and build.

Review: with C4. Stop: no, go on to C4.

### C4. Removed (ruling 2026-12-18)

Was `feat(camera): list the camera in Moonraker for Fluidd and Mainsail` (faa8389), hardened in
f5699ad. Taken out by C4R; the code stays in `archive/feat/webrtc-camera-c4`.

### C5. `feat(dashboard): play the camera over WebRTC and add the stream switches`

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

### C6. `docs(camera): document WebRTC and the stream switches`

Files: `docs/webcam.md` and `docs/{es,pt-br,zh-Hans}/webcam.md`; `docs/dashboard.md` and its three
translations (one paragraph). Check `docs/obico.md`, `docs/octoeverywhere.md` and
`docs/timelapse.md` (and their translations) for "add the camera in Fluidd/Mainsail" steps and
update them.

`webcam.md`:

- A "Streams: MJPEG and WebRTC" section: the two switches, what each serves, MJPEG off (LAN only;
  the preview tab and the dashboard keep working), both off.
- "Adding it to Fluidd or Mainsail" stays, and gains WebRTC (ruling 2026-12-18): service type as
  the bundled frontends label camera-streamer WebRTC (read the label from their source under
  `assets/`, don't guess), stream URL `http://<device-ip>:8889/webrtc`, snapshot URL
  `http://<device-ip>:8889/snapshot`. Say the snapshot URL must be the full address, because
  timelapse and Obico take it from the camera. Keep the MJPEG camera as a second one, or switch an
  existing camera's type. Give the phone a fixed address (DHCP reservation), since both URLs carry it.
- Addresses: add `/webrtc`.
- Troubleshooting:
  - WebRTC tile stays black: same LAN, UDP not blocked, VPNs; the WebRTC switch is on;
  - camera stopped after the phone's address changed: edit the camera's URLs, or reserve the address;
  - OctoEverywhere needs MJPEG on for live video.
- Keep the existing images; don't add new screenshots.

Done: the Markdown links resolve (relative paths exist); every language has the same sections.

Review: Self-Review covers it. Stop: no, go on to C7.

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
Review: Self-Review covers it (one build flag). Stop: no, go on to C8b.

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
Spec: docs/dev/webrtc-camera-plan.md on aquila, §6 items 16-21, C7-C11 (C7b, C8b; C8 removed)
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
   end to end (normalizer, setter event and `:camera` bounce, `AppState`, `SettingsViewModel`, the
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
4. `CameraService.onOpened`: when WebRTC is on and this camera id is not marked refused, add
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

Strings (same locale check as §8.6):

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
Correctness: the transform matches Camera2Session's (mirror only for front-facing, -sensorOrientation); frame size and rotation metadata as with C11; a session never pushes both texture and byte frames; the setting bounces :camera like resolution does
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
   through that Action from a test branch that has the workflow file.
3. Never uninstall, which wipes the printer profile. If a reinstall can't be avoided, download
   `printer.cfg` and `moonraker.conf` through Moonraker first.
4. Run `adb shell sync` after setup (aquila plan, Phone bring-up).
5. Logs: `adb logcat -s beam_camera WebRTCManager`.

**Checks.** Rotation 0 unless stated; Low (640×480) unless stated.

| # | Check | Pass when |
|---|---|---|
| G1 | Settings after upgrade | Both switches present and on; hint shown; dashboard settings card shows them too |
| G2 | No generated entry (C4R) | After C4R's one-time cleanup and a printer start: no `klippocket_webcam.conf` in `config/`, no include line in `moonraker.conf`, Moonraker starts, and Mainsail lists only the cameras added by hand |
| G3 | Mainsail, LAN browser | A camera added by hand as camera-streamer WebRTC at `http://<ip>:8889/webrtc`, snapshot `http://<ip>:8889/snapshot`, plays; it can be edited and deleted; `chrome://webrtc-internals` shows H264 outbound at the camera's resolution; note latency next to MJPEG |
| G4 | Fluidd | Same as G3 |
| G5 | Dashboard (4400) | Camera tab shows `WebRTC` and plays; tap-to-focus lands on the tapped spot at rotation 0 and 90; flash works |
| G6 | MJPEG still works (both on) | `http://<ip>:8889/` streams in a browser; preview tab plays; `/snapshot` returns a JPEG; a timelapse frame is taken; Obico (if enabled) gets snapshots |
| G7 | WebRTC off | Camera restarts; the hand-added WebRTC camera stops and an MJPEG camera plays in Mainsail; dashboard shows `MJPEG`; `POST /webrtc` → 404 |
| G8 | MJPEG off, WebRTC on | `http://<ip>:8889/` → 404 from a laptop; preview tab still plays; dashboard still WebRTC; `/snapshot` works |
| G9 | Both off | Camera notification gone; camera tab hidden; both back on restores everything |
| G10 | Switches hold | Settings survive an app restart and a phone reboot |
| G11 | Recovery | Laptop Wi-Fi off for 10 s: stream comes back by itself. Closing the tab: "Closing WebRTC peer" in logcat within 30 s. Four viewers: oldest evicted, no crash |
| G12 | Printer timing under load (added: aquila plan Risk 1) | A soak pass of `gxp_cold_x9.gcode` (or a real print) with Mainsail on WebRTC throughout: no "Timer too close" or "Lost communication", `srtt` in the 2026-12-06 band (7-13 ms), retransmits comparable; note `:camera` CPU from `top` |
| G13 | Boot | Reboot with autostart: the hand-added WebRTC camera plays in Mainsail and the dashboard plays |
| G14 | Medium (1280×720), then High (1920×1080) | WebRTC and MJPEG pictures upright, not skewed, correct colors, at rotation 0 and 90. Range (C11): luma percentiles of a WebRTC screenshot are within a few levels of a `/snapshot` taken at the same time, measured as in §11 smoke finding 1 |
| G15 | MJPEG with rotation (C7): Medium, rotation 90, WebRTC off or no WebRTC viewer | From a laptop, `timeout 10 curl -s -o s.bin http://<ip>:8889/stream; grep -ac "Content-Type: image/jpeg" s.bin` gives clearly more than the 59 frames in §11; the picture faces the same way as before C7, is not mirrored, and has correct colors; repeat at rotation 180 and 270; `/snapshot` faces the same way; note the `IO_POOL` thread's CPU in `top -H` |
| G16 | Converter speed (C7b): Medium, rotation 90, WebRTC off, one `curl` | Frames in 10 s at the laptop are at least 90% of the sensor rate, read from `android.sensor.frameDuration` in `adb shell dumpsys media.camera` during the count (before C7b: 107 from a 17.1 fps sensor; with `-O2`: 161). Note the `IO_POOL` thread's CPU |
| G17 | Resolution held (C9): High, rotation 0, WebRTC only, Mainsail in Chrome | In `chrome://webrtc-internals`, the inbound video's frame width and height stay 1920×1080 for 2 minutes, with the room light on and off; note the bitrate. Repeat in Firefox (`about:webrtc`) |
| G18 | CPU at High (C11): rotation 90, WebRTC only, no MJPEG client | `top -H` on `:camera` with one viewer, then two: note each busy thread's CPU, the fps the browser shows, and the sensor rate from `android.sensor.frameDuration` (the camera's frame rate in §1's trigger; about 17 fps in the room light, 30 with light on the bed). These numbers decide whether the GPU-surface feed is built (§1) |
| G19 | Rotation stays metadata | In the G17 session's SDP (offer and answer, both browsers), `urn:3gpp:video-orientation` is listed; the inbound frame is landscape at rotation 90 while the picture shows upright. If it is missing, note the browser: libwebrtc then turns frames on the CPU |
| G20 | CPU with the GPU feed (C12, if built): G18's setup, WebRTC resolution High | logcat's open line shows two outputs and the hardware level (record it); `top -H` on `:camera` with one viewer, then two, next to G18's numbers; the browser shows the camera's frame rate; note `dumpsys battery` temperature after 10 minutes, next to the same after C11 |
| G21 | Picture with the GPU feed (C12) | WebRTC upright, not mirrored, correct colors, facing the same way as MJPEG at rotation 0, 90, 180 and 270; G19 still holds; dashboard tap-to-focus lands on the tapped spot at 0 and 90; range as in G14 |
| G22 | Two sizes (C12): WebRTC High, Camera resolution Low | Inbound frame 1920×1080 in `chrome://webrtc-internals` while `/snapshot` is 640×480; a WebRTC and an MJPEG viewer play together; after the upgrade the WebRTC row reads Medium, app and dashboard; the hint shows under Camera resolution |
| G23 | WebRTC off and the fallback (C12) | WebRTC switch off: logcat shows a one-output session and MJPEG plays. With a USB webcam, if one is at hand: either two outputs, or the refused line and WebRTC still plays at the MJPEG size. Without one: "not checked" |
| G24 | 4:3 sizes (C8b) | The setting lists five sizes in the app and the dashboard; a saved Low, Medium or High is unchanged after the upgrade. At Medium 4:3 and High 4:3, rotation 0 and 90: `dumpsys media.camera` shows the ImageReader at 1280x960 / 1440x1080; `/snapshot` has that size (turned at 90); the WebRTC inbound frame matches; the picture is upright with correct colors and shows more of the scene than its 16:9 neighbour |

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
| C8b | | | |
| C9 | | | |
| C10 | | | |
| C11 | | | |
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
   off") is the only change proposed. Not decided.
5. **Not checked:** G9 (Ken turned both streams off afterwards but I did not read the include file or
   the notification in that state), G10 to G23.

### GATE (date, app build hash)

| # | Result | Notes |
|---|---|---|
| G1-G19 | | |
| G20-G23 | | only if C12 is built |
| G24 | | |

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
   server. G3, G4 and G7 are the real check. (The generated `mjpegstreamer` entry this risk named is
   gone with C4R.)
