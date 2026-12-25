"""Build a local macOS bundle with a native launcher and its own app identity."""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
import shutil

from setuptools import setup


ROOT = Path(__file__).resolve().parent
APP = ROOT / 'dist/Pomodoro Pet.app'

with TemporaryDirectory(prefix='pomodoro-build-') as staging:
    original_args = sys.argv[:]
    try:
        os.chdir(ROOT)
        sys.argv = [__file__, 'py2app', '--alias', '--dist-dir', staging]
        setup(
            name='Pomodoro Pet',
            version='1.1.0',
            app=['app.py'],
            options={'py2app': {'plist': {
                'CFBundleName': 'Pomodoro Pet',
                'CFBundleDisplayName': 'Pomodoro Pet',
                'CFBundleIdentifier': 'local.kyle.pomodoro-pet',
                'LSUIElement': True,
                'LSMinimumSystemVersion': '13.0',
                'NSHighResolutionCapable': True,
            }}},
            packages=[],
        )
    finally:
        sys.argv = original_args
    bundle, = Path(staging).glob('*.app')
    APP.parent.mkdir(exist_ok=True)
    if APP.exists():
        shutil.rmtree(APP)
    shutil.move(bundle, APP)

print(APP)
