# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
import os

from PySide6.QtCore import QLibraryInfo

app_dir = Path(SPECPATH).resolve()
project_dir = app_dir
build_name = os.environ.get("CARTOGRAPHY_BUILD_NAME", "Cartography v1")
qt_translations = Path(
    QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
).resolve()
qt_spanish_catalog = qt_translations / "qtbase_es.qm"
if not qt_spanish_catalog.is_file():
    raise RuntimeError("The Qt Spanish translation catalog is missing.")
version_file = os.environ.get("CARTOGRAPHY_VERSION_FILE")
if not version_file or not Path(version_file).is_file():
    raise RuntimeError("The Cartography version resource is missing.")

a = Analysis(
    ["app.py"],
    pathex=[
        str(app_dir),
        str(project_dir / "tools" / "respawn"),
        str(project_dir),
    ],
    binaries=[],
    datas=[
        (str(app_dir / "Cartography.ico"), "."),
        (str(app_dir / "DroidSans.ttf"), "."),
        (str(app_dir / "assets" / "cartography-icon.png"), "assets"),
        (str(app_dir / "assets" / "home-banner.png"), "assets"),
        (str(app_dir / "assets" / "pencil.png"), "assets"),
        (str(app_dir / "assets" / "default_thumbnail.png"), "assets"),
        (str(app_dir / "assets" / "checkbox-check.png"), "assets"),
        (str(app_dir / "assets" / "startup-splash.png"), "assets"),
        (str(app_dir / "assets" / "northstar_fd_runtime.zip"), "assets"),
        (
            str(app_dir / "assets" / "lava_fire" / "fire-red-64.png"),
            "assets/lava_fire",
        ),
        (
            str(app_dir / "assets" / "lava_fire" / "LICENSE.txt"),
            "assets/lava_fire",
        ),
        (str(qt_spanish_catalog), "."),
    ],
    hiddenimports=["tools.respawn.texture_packs"],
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
    name=build_name,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    icon=str(app_dir / "Cartography.ico"),
    runtime_tmpdir=None,
    console=False,
    version=version_file,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
