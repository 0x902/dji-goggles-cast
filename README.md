<p align="center">
  <img src="docs/images/icon.png" width="96" alt="">
</p>

<h1 align="center">GoggleCast for DJI Goggles</h1>

<p align="center">Fly your sim in your DJI goggles.</p>

GoggleCast streams your Windows or Mac screen to DJI Goggles 2 or DJI Goggles Integra over a USB cable, so you can fly Liftoff, Uncrashed, or any other simulator in your goggles. The goggles keep their stock firmware and show the stream in Virtual Flight mode. Your simulator and controller run on the computer.

Made by Yasir. For support or feature requests, email [ui.yazir@gmail.com](mailto:ui.yazir@gmail.com).

GoggleCast is not made by or affiliated with DJI.

## Supported goggles

| Goggles | Tested firmware |
| --- | --- |
| DJI Goggles 2 | 01.11.00.00, 01.12.00.00, 01.14.00.00 |
| DJI Goggles Integra | 01.09.00.00 |

## Use the app on Windows

1. Install [DJI Assistant 2 (Consumer Drones Series)](https://www.dji.com/downloads/softwares/dji-assistant-2-consumer-drones-series) for its USB driver.
2. Run `GoggleCast-VERSION-Setup.exe`. The installer isn't signed, so Windows might show a SmartScreen warning.
3. Connect the goggles with a **USB-A to USB-C** data cable. A USB-C to USB-C cable doesn't work, because the goggles take the USB host role.
4. On the goggles, open **More > DJI Virtual Flight** and wait for it to load.
5. Open GoggleCast. After the guided setup, streaming starts by itself whenever the goggles are plugged in. Turn off **Start automatically** to start it yourself.

- **Source:** stream a whole **Display**, or just one **Window**, such as your sim, so pop-ups and other apps never show in the goggles. GoggleCast remembers the program, waits for it to open, and finds its window again after a restart.
- **Quality:** *Smooth* (100 fps, lowest delay), *Balanced* (75 fps), or *Sharp* (60 fps, most detail per frame). Fine-tune frame rate and bitrate under **Advanced**.
- **Hotkey:** press **Ctrl+Alt+G** in any app, including your sim, to start or stop streaming.
- **Tray:** closing the window keeps GoggleCast running in the system tray. Turn on **Start with Windows** and it's ready whenever you plug in the goggles. To quit, right-click the tray icon and select **Quit**.

The app needs 64-bit Windows 10 or 11, an NVIDIA GPU with NVENC or an AMD GPU with AMF, and the Microsoft Edge WebView2 Runtime, which Windows 11 includes.

### Troubleshooting

- **Black bars on the sides or top:** your screen isn't 16:9 (for example 1920 × 1200). Turn on **Fill goggles**.
- **Screen capture failed:** update your GPU driver. GoggleCast includes a second FFmpeg build for older NVIDIA cards (GTX 10-series) and switches to it by itself, so this usually means the driver is missing or very old. Or try **Capture method > Desktop Duplication**.
- **The goggles stopped answering:** turn the goggles off and on, reconnect the cable, open **More > DJI Virtual Flight**, and then start streaming.
- **Stutter or blocky video:** pick a lower frame rate or bitrate, use a short cable, and plug it directly into the computer rather than a hub.

## Run from source

Windows needs Python 3.10 or later and FFmpeg (`winget install Gyan.FFmpeg`). macOS needs Python 3.10 or later, Apple's command-line developer tools, and [Homebrew](https://brew.sh) for libusb.

```powershell
python -m pip install -r requirements-app.txt
python scripts/goggle_cast_app.py
```

To use a specific FFmpeg, set the `GOGGLECAST_FFMPEG` environment variable to its path.

### Command line

```powershell
python -m pip install -r requirements.txt
python scripts/stream_desktop.py
```

The default is 1920x1080 at a 100 fps target. Press **Ctrl+C** to stop. Logs go to `work/logs/`.

| Option | Values |
| --- | --- |
| `--fps` | `60`, `75`, `90`, `100` |
| `--bitrate-mbps` | `8`, `10`, `12`, `16`, `20`, `24`. On Windows, also `30`, `32`, and `40` |
| `--display` | Monitor index, starting at `0` |
| `--hide-cursor` | Hide the mouse pointer |
| `--window` | Windows: stream one app window by program name, such as `Liftoff.exe` |
| `--fill` | Windows: crop screens that aren't 16:9 to fill the goggles |
| `--capture` | Windows: `gfxcapture` or `ddagrab`. macOS: `screencapturekit` or `avfoundation` |
| `--encoder` | Windows: `nvenc` or `amf` |

Run `python scripts/stream_desktop.py --help` for all options.

## Build

See [packaging/README.md](packaging/README.md) to build the Windows installer or the Mac app.

## Run tests

```powershell
python -m unittest discover -s tests
```

## License

GoggleCast is licensed under the [GNU General Public License v3.0 only](LICENSE) (`GPL-3.0-only`).

Copyright (C) 2026 Yasir. Portions Copyright (C) 2026 Goggles Bridge contributors.

DJI and DJI Goggles are trademarks of SZ DJI Technology Co., Ltd.
