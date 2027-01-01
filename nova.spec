# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs

datas = [("assets/nova.ico", "assets")]
binaries = []
hiddenimports = [
    "win32com.client",
    "win32clipboard",
    "win32con",
    "win32gui",
    "win32process",
    "pythoncom",
    "comtypes",
    "pycaw",
    "pycaw.pycaw",
    "screen_brightness_control",
    "uiautomation",
    "pypdf",
    "truststore",
    "requests",
    "psutil",
    "PIL",
    "PIL.Image",
    "PIL.ImageGrab",
    "sqlite3",
    "imaplib",
]

for pkg in ("vosk", "piper_tts", "sounddevice", "faster_whisper", "ctranslate2"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

a = Analysis(
    ["launch_nova.pyw"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["matplotlib", "tkinter", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NOVA",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon="assets/nova.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="NOVA",
)
