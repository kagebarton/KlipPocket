# 使用摄像头 / USB 摄像头

**语言: [English](../webcam.md) · [Português (BR)](../pt-br/webcam.md) · [Español](../es/webcam.md) · [简体中文](webcam.md)**

KlipPocket 可以推送实时摄像头画面用于监控打印——可以是设备自带的摄像头，也可以
是通过 OTG/集线器连接的 USB UVC 摄像头。

<p align="center"><img src="../images/camera-octoeverywhere-settings.png" alt="设置页面显示摄像头区块" width="336"></p>

## 启用

1. **设置 → 摄像头 → 启用摄像头服务器。**
2. **摄像头来源**可以选择使用哪个摄像头：
   - **自动**（默认）——优先使用插入的 USB 摄像头而非内置摄像头，服务器运行时
     插拔摄像头会实时切换。
   - 或者固定某一个摄像头。对于每个方向有多个镜头的设备（后置的
     主/超广角/长焦，有时前置也有两个），每个镜头会单独列出，并标注 35mm 等效
     焦距——例如 "后置摄像头 1（26mm）" 对比 "后置摄像头 2（14mm）"——和手机宣传
     用的是同一个数字，所以真的能区分开。
3. **摄像头旋转**在 0°/90°/180°/270° 之间循环，适用于横放或倒置安装的手机。
4. **MJPEG 视频流**和 **WebRTC 视频流**选择摄像头提供哪些视频流（见下面的
   “视频流：MJPEG 与 WebRTC”一节）。两者默认都开启。

画面会通过 `http://<设备-ip>:8889/`（MJPEG 推流）、
`http://<设备-ip>:8889/webrtc`（WebRTC）和
`http://<设备-ip>:8889/snapshot`（单张 JPEG）提供；webcam 风格的地址
`http://<设备-ip>:8889/webcam/?action=stream` 和
`http://<设备-ip>:8889/webcam/?action=snapshot` 会返回相同的视频流和快照，供需要它们的工具使用。与 Fluidd/Mainsail 自己使用
的端口无关。

### 视频流：MJPEG 与 WebRTC

除快照外，摄像头可以提供两种实时视频：

- **MJPEG**（`/`）是一连串 JPEG 图片。所有浏览器和工具都能播放，但占用大量带宽
  和手机 CPU，且随分辨率增加而增加。
- **WebRTC**（`/webrtc`）是通过 UDP 在局域网内发送的 H.264 视频。在相同分辨率和
  帧率下，对手机和网络的负担更小，分辨率越高越明显。Fluidd 和 Mainsail 用
  camera-streamer 的 WebRTC 服务类型播放，[Dashboard](dashboard.md) 则自行播放。

可以在 **设置 → 摄像头** 中关闭其中任何一个（**MJPEG 视频流**和 **WebRTC 视频
流**开关；Dashboard 的设置标签页里有同样两个）：

| MJPEG | WebRTC | 结果 |
|---|---|---|
| 开 | 开 | 两者都提供（默认）。 |
| 关 | 开 | 网络上其他设备访问 MJPEG 地址会得到“未找到”。应用的预览标签页和 Dashboard 仍有画面，`/snapshot` 仍可用。 |
| 开 | 关 | `/webrtc` 地址返回“未找到”。Dashboard 改用 MJPEG。 |
| 关 | 关 | 即使**启用摄像头服务器**已开启，摄像头也不会启动。 |

**启用摄像头服务器**仍是总开关：它关闭时，无论另外两个开关如何，都不会运行任何
东西。应用的预览标签页通过手机本机连接显示 MJPEG 流，所以关闭 MJPEG 后仍可使用。
更改开关会让摄像头服务器短暂重启。

### 实时预览标签页

启用摄像头服务器后，顶部栏 Logs 旁会出现**摄像头标签页**，显示实时画面 ——
与 Fluidd/Mainsail 收到的完全一致（含旋转、分辨率和缩放），无需打开浏览器即可确认取景。
首次使用时应用会请求**摄像头权限**（启用服务器时也会请求）。离开标签页即断开预览，不用时没有任何开销。
摄像头服务器取决于**启用摄像头服务器**开关而非打印机：即使没有任何打印机在运行，预览也能使用。

<p align="center"><img src="../images/camera-preview-tab.png" alt="实时预览标签页（1×）与 2× 缩放下的同一画面" width="288"> <img src="../images/camera-preview-zoom.png" alt="实时预览标签页（1×）与 2× 缩放下的同一画面" width="288"></p>

### 缩放

**设置 → 摄像头 → 摄像头缩放**在各缩放档位间循环（1×、1.5×、2×、3× … 最高 10×）。
只提供**所选摄像头真正支持**的档位 —— 手机的超广角、长焦和 USB 摄像头的限制各不相同 ——
切换摄像头来源后列表会随之更新。若摄像头不支持缩放，该行显示"此摄像头不支持"。修改缩放会短暂重启摄像头服务器。

<p align="center"><img src="../images/camera-settings-zoom.png" alt="摄像头设置中新增的“摄像头缩放”一行" width="288"></p>

### 点击对焦

在**摄像头预览标签页**中，点击画面上的任意位置即可对该处对焦。黄色方框会标出
请求对焦的位置，向该点收缩后淡出。镜头会对该区域对焦一次并保持，Fluidd/Mainsail
接收的是同一路画面，因此也会看到新的对焦效果。

<p align="center"><img src="../images/camera-tap-focus.png" alt="点击后带有黄色对焦方框的摄像头预览" width="288"></p>

- 适用于硬件支持指定区域对焦的摄像头（大多数手机摄像头）。如果所选摄像头不支持
  （许多 USB 摄像头只有固定或连续对焦），预览下方的提示会显示“此摄像头不支持
  点击对焦。”，点击不会有任何效果，也不会出错。
- 即使设置了**旋转**和**缩放**，点击的位置依然准确。
- **对焦会被记住。** 镜头对焦完成后，应用会保存该对焦，因此重启应用或手机都不会丢失。如果对焦已经合适，无需任何操作。
- 切换到**另一个摄像头**会忘记已保存的对焦（需要重新对焦）。点击预览下方的**重置对焦**可手动忘记，例如移动摄像头之后。
- 通过手动对焦设置更改对焦也会替换已保存的对焦。
- 点击后该摄像头会切换为单次自动对焦；应用设置中的对焦模式会在下次摄像头重启时重新生效。
- 旧设备（Android 5.0+）也可使用：仅使用标准 Camera2 对焦控制，并会先检查摄像头上报的能力再启用。

### 闪光灯（手机补光）

如果摄像头带闪光灯（通常是后置摄像头），应用和 Dashboard 的**摄像头标签页**会显示
**打开闪光灯 / 关闭闪光灯**按钮，用来给打印件补光，状态会被记住。没有闪光灯的摄像头
（前置、USB 摄像头）会显示“此摄像头没有闪光灯。”

要在 **Fluidd/Mainsail** 中切换，请把它作为电源设备加入打印机的 `moonraker.conf`，
它会和其他设备一起显示，可在那里开关：

```ini
[power phone_flash]
type: http
on_url: http://127.0.0.1:8889/torch/on
off_url: http://127.0.0.1:8889/torch/off
status_url: http://127.0.0.1:8889/torch/status
response_template:
  {% set resp = http_request.last_response().json() %}
  {resp["state"]}
```

闪光灯只在摄像头服务器开启时才会亮。`/torch/on`、`/torch/off`、`/torch/toggle`、
`/torch/status` 只响应手机本机（打印机的 Moonraker），不响应网络中的其他设备。

#### 宏（可选）

G-code 本身不能发起 HTTP 请求，但 Klipper 可以让 Moonraker 切换电源设备。把下面内容加入
`printer.cfg` 并执行 `RESTART`：

```ini
[gcode_macro FLASH_ON]
gcode:
  {action_call_remote_method("set_device_power", device="phone_flash", state="on")}

[gcode_macro FLASH_OFF]
gcode:
  {action_call_remote_method("set_device_power", device="phone_flash", state="off")}

[gcode_macro FLASH_TOGGLE]
gcode:
  {action_call_remote_method("set_device_power", device="phone_flash", state="toggle")}
```

它们会作为按钮出现在 Fluidd/Mainsail 的宏面板中；也可以在 `PRINT_START` 中调用 `FLASH_ON`、
在 `PRINT_END` 中调用 `FLASH_OFF`，只在打印期间补光。`device=` 的名称必须与上面的
`[power phone_flash]` 一致（名称中不要有空格）。

开关出现的位置：**Fluidd** 在顶部栏的电源菜单；**Mainsail** 在页眉的电源菜单，以及仪表盘的
**Power** 面板（需在界面设置中启用）。修改 `moonraker.conf` 后请重启 Moonraker。

### USB 摄像头支持

这依赖设备通过 Android 标准 Camera2 API 将 USB 摄像头暴露为外部摄像头
（`LENS_FACING_EXTERNAL`），大多数基于 AOSP 的设备自 Android 9 起支持此特性，
但部分厂商定制的相机框架不会暴露它。在相机 HAL 没有实现外部摄像头 provider 的设备上，USB UVC 摄像头可能在系统/USB 层面
被识别，但不会通过 Camera2 暴露。这种情况下应用会正常回退到内置摄像头；更接近原生
AOSP 的设备（部分 Android 电视盒/平板）更可能暴露该摄像头。

## 添加到 Fluidd 或 Mainsail

Fluidd 和 Mainsail 的摄像头列表来自同一个地方——该打印机配置在 Moonraker 中的
摄像头设置——所以你只需要在其中**任意一个**里添加一次，两边都会显示。

**在 Fluidd 中：** 齿轮图标（设置）→ **Cameras** → **+ Add Camera**：

<p align="center"><img src="../images/fluidd-cameras-settings.png" alt="Fluidd 的摄像头设置区块" width="1280"></p>

| 字段 | 值 |
|---|---|
| 名称 | 任意，例如 "USB 摄像头" |
| Service | `MJPEG-Streamer` |
| Stream URL | `http://<设备-ip>:8889/`（或 `http://<设备-ip>:8889/webcam/?action=stream`） |
| Snapshot URL | `http://<设备-ip>:8889/snapshot`（或 `http://<设备-ip>:8889/webcam/?action=snapshot`） |

只有在手机本机浏览器中查看 Fluidd 时才用 `127.0.0.1`；从其他设备访问时，使用
手机的局域网 IP（就是你 Fluidd/Mainsail 网址里已经用的那个）。

<p align="center"><img src="../images/fluidd-dashboard-webcam.png" alt="带实时摄像头的 Fluidd 仪表盘" width="1280"></p>

**在 Mainsail 中：** 对应的添加摄像头表单在 **Machine → Webcams** 下，使用
service 类型 `UV4L-MJPEG`，配合上面同样的 stream/snapshot 地址。由于配置是共
享的，只在 Fluidd 里添加一次就够了——下面是在 Fluidd 添加一次后，同一个摄像头
已经在 Mainsail 仪表盘上实时显示的效果：

<p align="center"><img src="../images/mainsail-dashboard-webcam.png" alt="带实时摄像头的 Mainsail 仪表盘" width="1280"></p>

一旦在这里配置好，OctoEverywhere 也会自动使用这同一个摄像头——参见
[`octoeverywhere.md`](octoeverywhere.md)。

### 添加 WebRTC 摄像头

KlipPocket 不会替你在 Moonraker 配置中添加任何摄像头，所以 WebRTC 摄像头要像
MJPEG 那样手动添加。它需要 **WebRTC 视频流**开关处于开启状态。在 Fluidd
（**Cameras → + Add Camera**）或 Mainsail（**Machine → Webcams**）中：

| 字段 | 值 |
|---|---|
| 名称 | 任意，例如 "USB 摄像头 WebRTC" |
| Service | `WebRTC (camera-streamer)` |
| Stream URL | `http://<设备-ip>:8889/webrtc` |
| Snapshot URL | `http://<设备-ip>:8889/snapshot` |

- **快照地址要写完整**，带上手机的 IP，不能只写路径。延时摄影和 Obico 从摄像头
  条目中获取快照。
- 可以把 MJPEG 摄像头保留为第二个摄像头，也可以打开已有的摄像头，修改它的服务
  类型和地址。
- 两个地址都带有手机的 IP。给手机设一个**固定地址**（在路由器里做 DHCP 保留），
  这样路由器分配新地址时它们不会失效。如果地址还是变了，请修改摄像头的地址。

## 故障排查

- **WebRTC 摄像头画面一直是黑的（Fluidd/Mainsail），或 Dashboard 画面下方显示
  “MJPEG”而不是“WebRTC”：** WebRTC 通过 UDP 在手机和浏览器之间传送视频，请确认
  两者在同一局域网、路由器或防火墙没有拦截它们之间的 UDP，并且浏览器所在设备没有
  开 VPN。确认 **WebRTC 视频流**开关已开启。视频是 H.264：如果手机没有硬件
  H.264 编码器，WebRTC 可能无法启动，只剩 MJPEG。几秒钟没有画面后，Dashboard 会
  自动切换到 MJPEG。
- **手机地址变化后摄像头不能用了：** 在 Fluidd/Mainsail 中修改摄像头的流地址和快
  照地址，或在路由器里给手机设固定地址。
- **OctoEverywhere 没有实时视频：** 它以 MJPEG 方式读取摄像头，即使 Fluidd/
  Mainsail 里的摄像头是 WebRTC 的。请开启 **MJPEG 视频流**开关。
- **Fluidd/Mainsail 拒绝该摄像头/显示错误，但流地址在普通浏览器标签页或 `curl`
  中都正常：** 这曾是一个真实的 bug（已修复），`/snapshot` 发送了错误的
  `Content-Type`。确认你使用的版本已包含修复——响应应为
  `Content-Type: image/jpeg`，而不是 `multipart/x-mixed-replace`。
- **只有通过 OctoEverywhere 查看时画面卡顿/缓慢（本地正常）：** 默认的
  分辨率/画质/帧率已经针对此场景做过调整（实测 640x480、约 14fps 时约为
  117KB/s，而旧的 720p 默认值约为 1.25MB/s）——经云端中继的连接带宽比局域网
  受限得多。如果对你的上行带宽来说仍然太慢，或者你想要更高画质，FPS 上限和
  分辨率是可以调整的（源码中的 `CameraService`/`Prefs.cameraWidth`/
  `cameraHeight`）——目前还没有对应的界面控件。
