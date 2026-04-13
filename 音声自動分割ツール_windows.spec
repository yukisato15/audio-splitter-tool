# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs


hiddenimports = [
    "customtkinter",
    "tkinterdnd2",
    "pydub.pyaudioop",
    "pydub.scipy_effects",
    "webrtcvad",
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "av",
    "tokenizers",
    "huggingface_hub",
]

datas = []
for package in [
    "customtkinter",
    "tkinterdnd2",
    "faster_whisper",
    "tokenizers",
]:
    datas += collect_data_files(package)

datas.append(("ffmpeg/bin/ffmpeg.exe", "ffmpeg/bin"))
datas.append(("ffmpeg/bin/ffprobe.exe", "ffmpeg/bin"))

binaries = []
for package in [
    "ctranslate2",
    "onnxruntime",
    "av",
]:
    binaries += collect_dynamic_libs(package)


a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=['.'],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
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
    name="音声自動分割ツール",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
)
