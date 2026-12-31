# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['setup_app.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('../dist/payload.zip', '.'),
        ('../assets/aura.ico', 'assets'),
        ('../assets/logo_mark.png', 'assets'),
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
    name='AuraLauncher_Setup_0.9.8',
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
    version='setup_version_info.txt',
    icon=['../assets/aura.ico'],
)
