# MotionPing

**Your cameras. Your rules.**

Local intelligence. Instant alerts.

MotionPing is a Windows application that turns RTSP/RTSPS camera streams, including UniFi cameras, into intelligent motion alerts. All camera processing runs locally, with no subscriptions or cloud processing.

## Features

- Multiple live cameras with independent detection zones, alerts and drag-and-drop ordering in a responsive grid (minimum two camera slots per row).
- AI-powered vehicle and person detection with object tracking and false-positive reduction.
- Automatic detection presets with optional manual adjustments.
- Custom alert sounds and optional media pause/resume.
- JPEG snapshots and configurable MP4 event recordings (1–60 seconds).
- Live camera statistics, system tray monitoring, Start with Windows and optional seven-second live alert previews.
- Built-in updates through GitHub Releases.

## Download

[**Download the latest Windows installer**](https://github.com/jimhatesyou/MotionPing/releases/latest)

Requires 64-bit Windows. Python is bundled; no separate installation is needed. The installer is unsigned, so Windows may display a SmartScreen warning.

## Getting started

1. Run the installer and open MotionPing.
2. Add a camera using its RTSP or RTSPS stream URL. For UniFi, enable Secure RTSPS Output in the camera settings.
3. Select the camera and draw a detection zone, or choose Full frame.
4. Choose a detection mode: All motion, Vehicles only, People only, Vehicles & people, or Unknown motion.
5. Configure your alert sound and optional event captures.

Smart detection uses an optional one-time ~36 MB [YOLOX model download](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox). All motion mode requires no model. Detection is not infallible; test with your own camera views.

Closing the window keeps monitoring active in the system tray. Use **Exit** in the tray menu to stop monitoring.

## Local storage & privacy

Settings and captures are stored in `%LOCALAPPDATA%\MotionPing`. Stream URLs are encrypted for the signed-in Windows user. Captures are organized by camera into Snapshot and Video folders and are not automatically deleted.

Use authorized camera streams on a trusted network; the decoder does not enforce TLS certificate verification. MotionPing is not a safety or security system.

## Development

Build and test the Windows installer using the **Build Windows installer** workflow in GitHub Actions. For local builds, use Python 3.12 x64 and Inno Setup 6.

See [third-party notices](THIRD_PARTY_NOTICES.md) for dependency licensing and redistribution considerations.

## License & support

MIT licensed. Report bugs or suggest features through [GitHub Issues](https://github.com/jimhatesyou/MotionPing/issues).

Not affiliated with or endorsed by Ubiquiti.

Powered by [**JIMHUB STUDIOS**](https://buymeacoffee.com/jimhatesyou).
