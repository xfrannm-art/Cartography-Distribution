# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PySide6.QtCore import QLibraryInfo

app_dir = Path(SPECPATH).resolve()
qt_translations = Path(
    QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
).resolve()
qt_spanish_catalog = qt_translations / "qtbase_es.qm"
if not qt_spanish_catalog.is_file():
    raise RuntimeError("The Qt Spanish translation catalog is missing.")

a = Analysis(
    ["CartographyInstaller.py"],
    pathex=[str(app_dir)],
    binaries=[],
    datas=[
        (str(app_dir / "Cartography.ico"), "."),
        (str(qt_spanish_catalog), "."),
    ],
    hiddenimports=[],
    hookspath=[],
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
    name="Cartography Setup",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    icon=str(app_dir / "Cartography.ico"),
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
