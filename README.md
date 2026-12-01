# MotionPing

**v1.0.0 — First public release**

**Your cameras. Your rules.**

Local intelligence. Instant alerts.

Motion-triggered audio alerts for RTSP/RTSPS cameras.

Powered by [JIMHUB STUDIOS](https://buymeacoffee.com/jimhatesyou).

Local Windows motion alerts for UniFi and other RTSP/RTSPS cameras. Define an independent polygon on each camera, choose a chime, and monitor from the tray. Optional local AI object filtering. Optional local event snapshots and short recordings. No cloud camera processing, continuous recording, gate control, or account login.

## Install

1. Download `MotionPing_Setup_v1.0.0.exe` from [GitHub Releases](https://github.com/jimhatesyou/MotionPing/releases) and run the installer. No separately installed Python is required. Install under your own Windows user account. The installer is unsigned; Windows may show SmartScreen warnings. Smart detection can still download its optional AI model on first use.
2. Open MotionPing from the Start menu. Existing source-based installations: exit from the tray first, then install the EXE; settings and captures remain in `%LOCALAPPDATA%\MotionPing`. The older `MotionPing.zip` release remains available for source-based updater compatibility (`Setup.cmd` and Python required). Remove old shortcuts after confirming the new install works.
3. Add a camera; paste its RTSP or RTSPS URL and name it. For UniFi, enable Secure RTSPS Output and copy the stream URL from the camera's settings. Use a stream you are authorized to access.
4. Open a camera card, click Draw zone, click at least three corners, then click the first dot to close the polygon. Drag any dot to adjust the shape, then Save zone. To adjust a saved zone, drag a dot or click Edit zone; Redraw starts a new boundary and Cancel restores the saved shape. Right-click undoes the last corner. Choose Full frame to monitor the whole image without deleting the saved polygon. Choose Custom zone and save to switch back. Adjust sensitivity, detection interval, minimum motion duration, cooldown, volume, WAV/MP3 sound and Pause media during alert for each camera. Each camera is monitored independently, even when another camera is open.
5. Settings enables startup in the system tray. X hides the window; tray menu > Exit ends monitoring. Startup is at user sign-in, not before login.

## Interface

Add camera is placed beside the live count, the right sidebar animates between a compact System status view and full-height camera configuration, the interval tick labels align with the slider handle, and wheel scrolling does not change sliders or numeric settings. The camera cards are clickable without a separate Configure button. Each displays session connection stability, continuous connected uptime (HH:MM:SS), and today’s accepted motion alerts with icon labels and tooltips. The Captures gallery icon opens the local captures folder from the top toolbar. Zone controls share one row (Edit zone, Full frame, Clear zone), with Save/Cancel/Redraw during editing. Demo is no longer exposed in the interface. The tray has a checked Start with Windows action synchronized with Settings and a Check for updates action. Footer branding and version are grouped on the right.

Dashboard cards adapt to the aspect ratio of each camera (up to 400 × 300 logical pixels), without cropping or stretching, and wrap into new rows when space is limited. They retain their last known aspect ratio while reconnecting. The dashboard shows saved zones with a translucent mint outline/fill, or amber while motion is active. The overlay follows the fitted video image, including portrait cameras, and can be hidden in Settings. Dashboard zones are read-only; edit them by clicking a camera card. The header uses icon-only pause/resume, captures, update and settings controls with tooltips. The application and tray use the Zone-inspired vector identity.

Minimum motion and alert cooldown use editable numeric fields with explicit minus/plus buttons. The original ranges, precision and step sizes are unchanged. All application-styled Qt scrollbars use slim rounded handles, transparent tracks, and no arrow buttons. Sensitivity and volume sliders use transparent widget backgrounds so only the track and handle appear.

The tray menu has wider rows, more padding, and a context-aware Pause all / Resume all action.

### Persistent dashboard sidebar

The dashboard uses a full-window topographic background with translucent camera cards and a permanent right-hand panel. Click a camera card to show its complete settings in that panel while the other cameras stay visible and continue monitoring. Detection area, detection mode, timing, sound, captures, connection and enable/remove controls remain available. The sidebar fades into System status after 45 seconds without interaction; mouse/keyboard activity resets the timeout, and an active zone edit, pressed mouse button or modal dialog defers it. Use System status to return immediately. No close button is needed. Switching away from an unsaved zone requires confirmation. Windows-native dialogs retain their native appearance.

System status shows application uptime, live camera count, per-camera current connected uptime, observed session connection stability (live time divided by observed enabled stream time), observed interruptions, accepted motion alerts today and last alert this session. Disabled/demo streams and long unobserved sampling gaps are excluded from stability. Daily alert counts persist in local settings, rolling over at local midnight. Demo and test sounds do not increment the daily count. Connection statistics are diagnostic observations, not a network-level guarantee, and reset on restart.

The public release includes an original procedural contour background, embedded in the application file.

### Detection interval

Each camera has a stepped Detection interval slider: 0.25, 0.5, 0.65 (default), 1, 2, 3, 5, 7.5, or 10 seconds. The recommended interval is selected by detection mode; unlock Motion detection to customize it. This controls the age of the comparison frame, not how frequently the detector runs. The detector uses the available history as it fills, and resets its history when the interval changes or the stream reconnects. Longer intervals can help slow movement cross the change threshold, but may prolong motion after a subject stops or leaves, merge nearby events, or increase lighting-related changes. Start with 0.65–1 second for faster traffic and 3–5 seconds for slow trucks; test on site. This version uses one selected comparison interval, not multi-interval detection.

## Detection modes

Each camera has independent area and detection settings. All motion (the default, including migrated cameras) uses the original pixel-based detector with no model download. Vehicles only, People only, Vehicles & people and Unknown motion use optional smart filtering. Motor vehicles include cars, motorcycles, buses and trucks; bicycles are not motor vehicles. Unknown means motion for which no qualifying person or vehicle was recognized, not a guarantee that neither is present.

First enabling smart detection prompts for a one-time approximately 36 MB model download. The model is downloaded from the official OpenCV Zoo Hugging Face repository, SHA-256 checked, and stored in `%LOCALAPPDATA%\MotionPing\models`. It is loaded on a shared CPU worker; frames never leave the PC. A single model services all cameras. Smart detection uses full-frame object inference while zone motion is active. The box center or bottom center must be within the selected zone and changed pixels must overlap the box. Consecutive observations are associated into short-lived object tracks, and consistent movement of the same recognized class is required before a person or vehicle alert. Recognition can still misclassify objects or miss an event, particularly very brief movement, close obstructions, overlapping subjects or poor lighting. If the model cannot load, smart alerts are withheld (including Unknown motion); Retry AI model or select All motion. The synthetic demo is not a test of vehicle or person recognition. CPU load and alert latency depend on camera count and PC speed. Use a lower resolution stream where suitable.

Model provenance: [OpenCV Zoo YOLOX](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox), Apache-2.0 licensed; [official model file and hash](https://huggingface.co/opencv/opencv_zoo/blob/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx). MotionPing source is MIT; the model is downloaded separately and is not included in release archives. No new Python packages are required for AI.

### Recommended detection presets

Motion detection controls are locked by default. Changing the detection mode applies its preset and locks the controls; click the lock to customize, or click again to restore the preset. Existing cameras adopt the recommended values on first launch of this version. Unlocking persists across restarts. Zone, capture, volume and media settings are independent.

| Mode | Sensitivity | Interval | Minimum motion | Cooldown |
| --- | --- | --- | --- | --- |
| All motion | 65% | 0.65 s | 0.4 s | 12 s |
| Vehicles only | 85% | 3 s | 0.2 s | 15 s |
| People only | 85% | 1 s | 0.2 s | 10 s |
| Vehicles & people | 85% | 2 s | 0.2 s | 12 s |
| Unknown motion | 65% | 1 s | 0.4 s | 12 s |

These are engineering starting points, not measured optimal values. Higher sensitivity and shorter minimum duration let AI inspect more candidates; the class threshold is unchanged. Recognized person boxes are excluded from vehicle motion evidence to reduce false vehicle alerts when someone walks in front of a stationary car. The tracker also rejects substantial pedestrian overlap and requires consistent movement. Occlusion and classification errors remain possible. Test with actual camera views.

### Smart detection safeguards

- Zone motion wakes the existing YOLOX model. Inference uses the entire image; it does not crop the detection polygon. A shared worker schedules at most one pending inference per camera. All motion mode remains unchanged.
- A lightweight per-camera bounding-box tracker associates detections of the same broad class across observations. At least three consecutive observations, sufficient displacement/scale change, consistent direction and evidence of motion inside the selected zone are required. A newly appearing/reappearing detection alone cannot trigger a vehicle or person alert. Vehicle tracks with substantial recognized person overlap are discarded. Unknown motion requires three unclassified observations. These safeguards are not a guarantee of classification accuracy.
- A low-resolution full-frame scene guard checks for broad, spatially distributed image changes and holds smart alerts until about 1.2 seconds after the last such change. A recognized very close person also initiates the hold in Vehicles only mode. Pending results and old image history are discarded; a fresh reference is built on recovery. Previously accepted alert cooldowns are retained. The status reads Stabilizing scene during the hold. The guard can suppress genuine motion during camera obstruction or a very large, rapid scene change, including a close vehicle or person.
- The selected comparison interval, presets, captures, media policy and existing zones remain unchanged. No extra controls, dependencies or model download are needed. Confirming across multiple observations adds latency and can miss a very brief crossing, especially with CPU inference shared between cameras. Tracking is active during candidate evaluation and returns to idle after acceptance or the motion episode ends; this version does not include a tracking overlay or simultaneous multiple comparison intervals.
- Synthetic tests cover stationary trucks, moving trucks, pedestrian overlap, camera cover/uncover, tracking jitter and zone restriction. Live recognition, false-positive rate and Windows performance must be evaluated with real camera footage.

## Event captures

Open each camera's configuration sidebar and enable **Save midpoint snapshot** and/or **Record video** under Event captures. Both are off by default, including on upgrade. Only events that pass the existing detection mode, zone, minimum motion and cooldown rules and trigger an alert are saved. Test chimes and demo motion do not save footage. Candidates are temporarily buffered in memory from the first active motion frame so the beginning is retained even if smart detection takes time to confirm. Rejected candidates are discarded. The existing 1.5-second quiet/rearm grace groups brief interruptions in the same event.

A JPEG is selected near the midpoint of the complete event when it finishes (approximate for very long motion episodes). Set the recording duration per camera from 1–60 seconds (default 10). With Stop when motion ends enabled (default), the clip ends when motion stops or the configured limit is reached, whichever comes first. Uncheck it to record the full selected duration from motion onset even if motion stops. In fixed-duration mode, at most four trailing clips are buffered per camera; if that limit is exceeded the oldest is finalized early. The clip can be saved while a long event is still active; the snapshot is saved after motion ends. Recording uses the full camera image (not the detection polygon), no audio, up to 1280 pixels on the longest edge, 8 fps and MPEG-4 Part 2 video in an MP4 container. Actual durations are rounded to frame timing; gaps may repeat the last captured frame. Detection interval affects how long the pixel detector reports motion, not the recording cap. Pausing, editing the zone, changing detection mode, disconnecting, or exiting finalizes an accepted in-progress event using the available frames. A bounded writer queue handles file encoding separately; failures are reported in the camera settings.

Click **Captures** on the dashboard to open `%LOCALAPPDATA%\MotionPing\Captures`, or **Open captures folder** in a camera's settings to open that camera's named subfolder. Existing hashed folders are migrated on startup; changing the camera name moves its folder and preserves files. Duplicate names receive a numeric suffix, and Windows-invalid characters are replaced. JPEG snapshots are saved in `Snapshot` and MP4 recordings in `Video` under each named camera folder. Existing loose images and MP4s are sorted into these subfolders on startup without overwriting files; conflicting names get a numeric suffix. Unrelated files and incomplete `.part` captures are left alone. Both subfolders move with the camera folder when renamed. JPEG/MP4 files have timestamped names with the camera name and matching event IDs. Captures are not automatically deleted; periodically review and remove old files to manage disk space. Files are stored locally and are not encrypted by MotionPing; protect the PC and folder appropriately. Removing a camera does not delete its saved captures. No new packages or external accounts are required. MP4 encoding and camera UI still require testing on Windows.

## Audio

Media pausing is independent for each camera and off for new cameras. Use the checkbox under Alert sound, and Test to exercise the same playback policy as motion alerts. When migrating from internal development builds, each existing camera inherits the previous global media-pause preference unless it already has an explicit value. The global checkbox is removed. Short chimes can play over music while longer custom MP3/WAV alerts can interrupt it. Local custom sound files must remain accessible.

The Windows media transport API targets the current media session, as the keyboard media keys do, but uses separate pause/play requests. Only a session reporting Playing that accepts Pause is eligible to resume. It waits 0.5 seconds after pause completes and 0.5 seconds after actual chime completion. Spotify, Apple Music, browsers and other players must expose compatible Windows media controls. Remote playback, apps that do not expose controls, and multiple simultaneous players may not be controlled. A user manually changing playback mid-alert, a player rejecting resume, or forced termination can leave media paused; resume it manually if necessary. A shared queue serializes alerts and suppresses pending duplicates from the same camera. Default audio output is used. The application does not transmit any audio to another PC by itself.

## Privacy and security

Settings are stored in `%LOCALAPPDATA%\MotionPing\settings.json`, outside the application/repository. Stream URLs are encrypted for the signed-in Windows user using DPAPI; do not publish URLs, tokens, settings, or private camera footage. TLS certificate verification is not enforced by the decoder: use a trusted LAN. Plain RTSP fallback is opt-in. Motion detection is not a safety/security system and can false-trigger from lighting, weather, reflections, or motion of any object. Do not rely on it for gate safety. More streams require more CPU and network bandwidth; start with two lower-resolution streams.

## Updates / publishing (maintainer)

The Windows x64 installer packages Python, Qt, OpenCV, PyAV and Windows media integration with PyInstaller, then Inno Setup. Its application files live under `%LOCALAPPDATA%\Programs\MotionPing`; settings, model and captures remain separate. An installed app checks for a version-matched `MotionPing_Setup_vX.Y.Z.exe`, validates the GitHub asset SHA-256 digest, downloads it to a temporary directory and launches the installer after confirmation. The installer waits for the old process, updates the installation and restarts the application. Source-based builds continue to use `MotionPing.zip` with the original validated ZIP updater. The v0.9.0 source-based personal test therefore updates to v1.0.0 source, not the EXE automatically; install the EXE separately to switch channels. Settings and captures are retained. The update log is `%LOCALAPPDATA%\MotionPing\update.log`. Only trust the intended publisher; a digest is not a digital code signature.

Run the **Build Windows installer** workflow manually on GitHub Actions to compile and smoke-test without publishing. The workflow produces a downloadable artifact containing the EXE, legacy ZIP and SHA-256 files. On Windows with Python 3.12 x64 and Inno Setup 6 installed, `python -m pip install -r requirements.txt pyinstaller` then `python build_windows.py` and `python build_release.py` builds locally. To publish, review the bundled library licenses and required source materials, test the installer on real Windows hardware, then run the workflow from `main` with **Publish the tested build as a GitHub release** selected (or create and push a matching `v1.0.0` tag). The workflow publishes both installer and legacy ZIP assets. Do not manually publish the same tag first. The first build is unsigned. See `THIRD_PARTY_NOTICES.md` for redistribution considerations.

## Development

`python -m unittest discover -s tests -v` runs detector, media-control and update validation tests. Windows live camera, sound, tray, installer and updater testing are required before release. Not affiliated with or endorsed by Ubiquiti or any media provider.
