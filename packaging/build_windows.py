"""Build the Windows app folder in dist/ and, when Inno Setup is installed, the installer.

Needs the packages in requirements-app.txt plus PyInstaller. Run from any folder.
"""
import hashlib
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
NOTICES = f'''{FULL_NAME} by {AUTHOR}. Support and feature requests: {SUPPORT_EMAIL}
Licensed under the GNU General Public License v3.0. See LICENSE.txt.
Portions Copyright (C) 2026 Goggles Bridge contributors.
Not made by or affiliated with DJI. DJI and DJI Goggles are trademarks of SZ DJI Technology Co., Ltd.

This app includes:
- FFmpeg ({FFMPEG}), built by Gyan Doshi and licensed under the GPL v3.
  See ffmpeg/LICENSE.txt. Source: https://github.com/FFmpeg/FFmpeg/commit/0893feba65
- PyUSB, pywebview, pythonnet, and Python, under their own licenses.
'''


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def main():
    dist, cache = ROOT/'dist', ROOT/'packaging'/'cache'
    app = dist/APP_NAME
    archive = cache/f'{FFMPEG}.zip'
    if not archive.is_file():
        cache.mkdir(parents=True, exist_ok=True)
        print(f'Downloading {FFMPEG_URL}', flush=True)
        urllib.request.urlretrieve(FFMPEG_URL, archive)
    if sha256(archive) != FFMPEG_SHA256:
        raise SystemExit(f'{archive} does not match the pinned FFmpeg checksum. Delete it and build again')
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed', '--name', APP_NAME,
                    '--icon', str(ROOT/'packaging'/'goggle-cast.ico'),
                    '--add-data', f"{ROOT/'goggle_cast'/'app'/'ui'};goggle_cast/app/ui",
                    # PyUSB loads its backends by name at run time
                    '--hidden-import', 'usb.backend.libusb0', '--hidden-import', 'usb.backend.libusb1',
                    '--distpath', str(dist), '--workpath', str(ROOT/'build'), '--specpath', str(ROOT/'build'),
                    str(ROOT/'scripts'/'goggle_cast_app.py')], check=True, cwd=ROOT)
    (app/'ffmpeg').mkdir(exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        for member, target in ((f'{FFMPEG}/bin/ffmpeg.exe', 'ffmpeg.exe'), (f'{FFMPEG}/LICENSE', 'LICENSE.txt')):
            (app/'ffmpeg'/target).write_bytes(bundle.read(member))
    shutil.copyfile(ROOT/'LICENSE', app/'LICENSE.txt')
    (app/'NOTICES.txt').write_text(NOTICES, encoding='utf-8')
    compiler = shutil.which('iscc') or r'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
    if not Path(compiler).is_file():
        print(f'Built {app}. Install Inno Setup 6 to build the installer')
        return
    subprocess.run([compiler, f'/DVersion={__version__}', f'/DName={APP_NAME}', f'/DStem={FILE_STEM}',
                    f'/DPublisher={AUTHOR}', str(ROOT/'packaging'/'installer.iss')], check=True)
    installer = dist/f'{FILE_STEM}-{__version__}-Setup.exe'
    print(f'Built {installer}\nSHA-256: {sha256(installer)}')


if __name__ == '__main__':
    main()
