# PyInstaller spec: onedir bundle with PyQt6 native UI.
# Build: scripts/build_release.sh
# Requires: pacman qt6-base python-pyqt6 (see README).

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

block_cipher = None
root = Path(SPECPATH)
src = root / "src"

hidden = collect_submodules("ticker")
hidden += collect_submodules("uvicorn")
hidden += collect_submodules("fastapi")
hidden += collect_submodules("starlette")
hidden += collect_submodules("httpx")

pyqt_datas, pyqt_binaries, pyqt_hidden = collect_all("PyQt6")
hidden += pyqt_hidden

a = Analysis(
    [str(src / "ticker" / "main.py")],
    pathex=[str(src)],
    binaries=pyqt_binaries,
    datas=pyqt_datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ticker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ticker",
)
