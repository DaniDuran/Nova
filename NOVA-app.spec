# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

root = Path(SPECPATH)

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[
        (str(root / "nova_app" / "database" / "schema.sql"), "nova_app/database"),
        (str(root / "nova_app" / "database" / "migrations" / "002_parqueaderos_accesibles.sql"), "nova_app/database/migrations"),
        (str(root / "nova_app" / "database" / "migrations" / "003_tipos_residente_y_fases.sql"), "nova_app/database/migrations"),
        (str(root / "nova_app" / "assets"), "nova_app/assets"),
        (str(root / "templates"), "templates"),
        (str(root / "docs"), "docs"),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="NOVA-app",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
