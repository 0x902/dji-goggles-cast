"""Build the Windows app folder in dist/ and, when Inno Setup is installed, the installer.

Needs the packages in requirements-app.txt plus PyInstaller. Run from any folder.

The build downloads both FFmpeg builds. To use copies already on this computer instead, for example on a slow
connection, pass --ffmpeg-exe and --compat-exe; each must sit next to (or one folder below) its LICENSE file.
"""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from goggle_cast import __version__
from goggle_cast.app.brand import APP_NAME, AUTHOR, FILE_STEM, FULL_NAME, SUPPORT_EMAIL

# the FFmpeg build GoggleCast is tested with; its gfxcapture repeats frames on a still screen, release 9.0 does not
FFMPEG = 'ffmpeg-2026-11-05-git-0893feba65-essentials_build'
FFMPEG_URL = f'https://github.com/GyanD/codexffmpeg/releases/download/2026-11-05-git-0893feba65/{FFMPEG}.zip'
FFMPEG_SHA256 = '763ca14d6896b4d8aabde8ff90be4f1428f8a21bd43e438a371be6d7ebf891a6'
# the compatibility build the app falls back to when the main one's encoder won't start, as on GTX 10-series
# drivers. Pinned by the SHA-256 of its ffmpeg.exe, since the release publishes no archive checksum
COMPAT = 'ffmpeg-8.1.1-full_build'
COMPAT_URL = f'https://github.com/GyanD/codexffmpeg/releases/download/8.1.1/{COMPAT}.zip'
COMPAT_EXE_SHA256 = '09948d4cdd0650da6ff5a87577469f2a218dc2615ae379f8f734d24c49de0f73'
NOTICES = f'''{FULL_NAME} by {AUTHOR}. Support and feature requests: {SUPPORT_EMAIL}
Licensed under the GNU General Public License v3.0. See LICENSE.txt.
Portions Copyright (C) 2026 Goggles Bridge contributors.
Not made by or affiliated with DJI. DJI and DJI Goggles are trademarks of SZ DJI Technology Co., Ltd.

This app includes:
- FFmpeg ({FFMPEG}), built by Gyan Doshi and licensed under the GPL v3.
  See ffmpeg/LICENSE.txt. Source: https://github.com/FFmpeg/FFmpeg/commit/0893feba65
- FFmpeg 8.1.1 ({COMPAT}), built by Gyan Doshi and licensed under the GPL v3.
  See ffmpeg/compat/LICENSE.txt. Source: https://github.com/FFmpeg/FFmpeg/tree/n8.1.1
- PyUSB, pywebview, pythonnet, and Python, under their own licenses.
'''


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def fetch(url, path):
    """Download once into the cache. With curl, a dropped or stalled connection resumes instead of hanging."""
    if path.is_file():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + '.part')
    print(f'Downloading {url}', flush=True)
    curl = shutil.which('curl')
    if curl:
        # restart a transfer that drops below 10 KB/s for 30 seconds, resuming from the partial file
        subprocess.run([curl, '-L', '--fail', '--retry', '20', '--retry-all-errors', '--retry-delay', '3',
                        '--speed-limit', '10000', '--speed-time', '30', '-C', '-', '-o', str(partial), url], check=True)
    else:
        urllib.request.urlretrieve(url, partial)
    partial.replace(path)
    return path


def local_license(exe):
    """The LICENSE next to a local ffmpeg.exe, or in the folder above its bin folder."""
    for folder in (exe.parent, exe.parent.parent):
        for name in ('LICENSE', 'LICENSE.txt'):
            if (folder/name).is_file():
                return (folder/name).read_bytes()
    raise SystemExit(f'No FFmpeg LICENSE found next to {exe}')


def local_version(exe):
    run = subprocess.run([str(exe), '-hide_banner', '-version'], capture_output=True, text=True, errors='replace')
    return (run.stdout.splitlines() or [''])[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--ffmpeg-exe', type=Path, help=f'a local ffmpeg.exe from {FFMPEG}')
    parser.add_argument('--compat-exe', type=Path, help=f'a local ffmpeg.exe from {COMPAT}')
    args = parser.parse_args()
    dist, cache = ROOT/'dist', ROOT/'packaging'/'cache'
    app = dist/APP_NAME
    if args.ffmpeg_exe:
        # a local copy can't be checked against the archive checksum, so check that it is that exact build
        build = FFMPEG.removeprefix('ffmpeg-')
        if build not in local_version(args.ffmpeg_exe):
            raise SystemExit(f'{args.ffmpeg_exe} is not FFmpeg {build}')
        main_exe, main_license = args.ffmpeg_exe.read_bytes(), local_license(args.ffmpeg_exe)
    else:
        archive = fetch(FFMPEG_URL, cache/f'{FFMPEG}.zip')
        if sha256(archive) != FFMPEG_SHA256:
            raise SystemExit(f'{archive} does not match the pinned FFmpeg checksum. Delete it and build again')
        with zipfile.ZipFile(archive) as bundle:
            main_exe, main_license = bundle.read(f'{FFMPEG}/bin/ffmpeg.exe'), bundle.read(f'{FFMPEG}/LICENSE')
    if args.compat_exe:
        compat_exe, compat_license = args.compat_exe.read_bytes(), local_license(args.compat_exe)
    else:
        compat = fetch(COMPAT_URL, cache/f'{COMPAT}.zip')
        with zipfile.ZipFile(compat) as bundle:
            compat_exe = bundle.read(f'{COMPAT}/bin/ffmpeg.exe')
            compat_license = bundle.read(f'{COMPAT}/LICENSE')
    if hashlib.sha256(compat_exe).hexdigest() != COMPAT_EXE_SHA256:
        raise SystemExit('The FFmpeg 8.1.1 ffmpeg.exe does not match the pinned checksum')
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed', '--name', APP_NAME,
                    '--icon', str(ROOT/'packaging'/'goggle-cast.ico'),
                    '--add-data', f"{ROOT/'goggle_cast'/'app'/'ui'};goggle_cast/app/ui",
                    # PyUSB loads its backends by name at run time
                    '--hidden-import', 'usb.backend.libusb0', '--hidden-import', 'usb.backend.libusb1',
                    # pystray picks its Windows tray backend at run time
                    '--hidden-import', 'pystray._win32',
                    '--distpath', str(dist), '--workpath', str(ROOT/'build'), '--specpath', str(ROOT/'build'),
                    str(ROOT/'scripts'/'goggle_cast_app.py')], check=True, cwd=ROOT)
    (app/'ffmpeg').mkdir(exist_ok=True)
    (app/'ffmpeg'/'ffmpeg.exe').write_bytes(main_exe)
    (app/'ffmpeg'/'LICENSE.txt').write_bytes(main_license)
    (app/'ffmpeg'/'compat').mkdir(exist_ok=True)
    (app/'ffmpeg'/'compat'/'ffmpeg.exe').write_bytes(compat_exe)
    (app/'ffmpeg'/'compat'/'LICENSE.txt').write_bytes(compat_license)
    shutil.copyfile(ROOT/'LICENSE', app/'LICENSE.txt')
    (app/'NOTICES.txt').write_text(NOTICES, encoding='utf-8')
    # winget installs Inno Setup per user; the classic installer puts it in Program Files
    compiler = shutil.which('iscc') or next(
        (str(path) for path in (Path(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Inno Setup 6', 'ISCC.exe'),
                                Path(r'C:\Program Files (x86)\Inno Setup 6\ISCC.exe')) if path.is_file()),
        r'C:\Program Files (x86)\Inno Setup 6\ISCC.exe')
    if not Path(compiler).is_file():
        print(f'Built {app}. Install Inno Setup 6 to build the installer')
        return
    subprocess.run([compiler, f'/DVersion={__version__}', f'/DName={APP_NAME}', f'/DStem={FILE_STEM}',
                    f'/DPublisher={AUTHOR}', str(ROOT/'packaging'/'installer.iss')], check=True)
    installer = dist/f'{FILE_STEM}-{__version__}-Setup.exe'
    print(f'Built {installer}\nSHA-256: {sha256(installer)}')


if __name__ == '__main__':
    main()
