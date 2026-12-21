# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = ['usb.backend.libusb1', 'usb.backend.libusb0']
hiddenimports += collect_submodules('av')


a = Analysis(
    ['player.py'],
    pathex=[],
    binaries=[('libusb-1.0.dll', '.')],
    datas=[('player.ico', '.'), ('Step5.mp4', '.'), ('FFmpeg-LICENSE.txt', '.'), ('ffmpeg.exe', '.')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'numpy', 'matplotlib', 'pandas', 'scipy', 'IPython', 'PIL', 'PyQt5', 'PyQt6', 'PySide2'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ElfcastPlayer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['player.ico'],
)
