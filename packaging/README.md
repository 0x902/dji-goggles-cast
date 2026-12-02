# Package the desktop app

The app is a pywebview window over the stream engine. Its code is in `goggle_cast/app/`, and its interface is plain HTML, CSS, and JavaScript in `goggle_cast/app/ui/`. Names, the credit, and the support email are in `goggle_cast/app/brand.py`.

## Build on Windows

Install the app's dependencies, PyInstaller, and [Inno Setup 6](https://jrsoftware.org/isdl.php). Then run the build script from the repository root:

```powershell
python -m pip install -r requirements-app.txt pyinstaller==6.22.3
python packaging/build_windows.py
```

The script writes the app folder to `dist/GoggleCast/` and the installer to `dist/GoggleCast-VERSION-Setup.exe`. Without Inno Setup, it builds only the folder.

The build downloads a pinned FFmpeg build and checks its SHA-256.

To check that a built app starts, run it with `--self-test`. It opens a hidden window, waits for the interface to draw, and exits with code 0.

## Build on macOS

On a Mac with Apple silicon, install the app's dependencies, PyInstaller, and Apple's command-line developer tools. Then run the build script:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-app.txt pyinstaller==6.22.3
.venv/bin/python packaging/build_macos.py
```

The script writes `dist/GoggleCast.app` and `dist/GoggleCast-VERSION.dmg`. The app runs on macOS 12.3 and later. Build it with Python from python.org.

The script signs with the first Developer ID Application certificate in the keychain. To pick another, set `GOGGLES_SIGNING_IDENTITY`. Without a certificate, the app is signed ad hoc. To notarize the disk image, set `GOGGLES_NOTARY_PROFILE` to a `notarytool` keychain profile.

## Icons

The logo is `goggle_cast/app/ui/icon.svg`. After changing it, update `packaging/make_icons.py` to match and run `python packaging/make_icons.py`.

## Preview the interface

Serve `goggle_cast/app/ui/` with any local web server and open `index.html?demo`. To hold one state, add `&state=streaming`, `waiting`, `noreply`, `unplugged`, `nodriver`, `noscreen`, `fresh`, or `error`. To see the Mac window, add `&mac`.
