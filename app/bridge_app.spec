# -*- mode: python ; coding: utf-8 -*-
# Windowed TunicBridge. Windows: a one-folder build (dist/TunicBridge/TunicBridge.exe next to _internal/), shipped as
# a zip, so nothing is unpacked to %TEMP% at start (a self-unpacking one-file exe looks like malware to scanners).
# Linux: one file (dist/TunicBridge; no scanner problem there, and one file is easier to download). From the repo root:
#   python -m PyInstaller app/bridge_app.spec
import os, sys

APP = SPECPATH                          # app/
ROOT = os.path.dirname(APP)
sys.path.insert(0, ROOT)
ONEDIR = sys.platform == 'win32'

from PyInstaller.utils.hooks import collect_submodules
from app import picker_site, tray
from app.version import VERSION

# the exe's icon is the tray's own drawing, so no binary file is kept in the repo
os.makedirs(workpath, exist_ok=True)
icon = os.path.join(workpath, 'TunicBridge.ico')
tray._image().save(icon)

# the exe's version resource (Details tab): the version comes from app/version.py, so there is one number to keep
version_file = None
if sys.platform == 'win32':
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                     VarFileInfo, VarStruct, VSVersionInfo)
    parts = [int(x) for x in VERSION.split('.')[:4]]
    numbers = tuple(parts + [0] * (4 - len(parts)))
    info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0),
        kids=[StringFileInfo([StringTable('040904B0', [
            StringStruct('CompanyName', 'tunic-tuner'),
            StringStruct('FileDescription', 'Tunic Bridge: sends the picker\'s tunic colors to your game'),
            StringStruct('FileVersion', VERSION),
            StringStruct('InternalName', 'TunicBridge'),
            StringStruct('LegalCopyright', 'Copyright (c) tunic-tuner'),
            StringStruct('OriginalFilename', 'TunicBridge.exe'),
            StringStruct('ProductName', 'Tunic Bridge'),
            StringStruct('ProductVersion', VERSION)])]),
            VarFileInfo([VarStruct('Translation', [0x409, 1200])])])
    version_file = os.path.join(workpath, 'version_info.txt')
    with open(version_file, 'w', encoding='utf-8') as f:
        f.write(str(info))

# pystray picks its backend at run time, so name it; python-xlib loads its extensions the same way
hidden = collect_submodules('bridge')
if sys.platform == 'win32':
    hidden += ['pystray._win32']
elif sys.platform == 'darwin':
    hidden += ['pystray._darwin']
else:
    hidden += ['pystray._xorg'] + collect_submodules('Xlib')

a = Analysis(
    [os.path.join(APP, 'bridge_app.py')],
    pathex=[ROOT],
    # the picker's files: the list tools/build_pages.py builds the hosted site from, under picker/ (the .glb models
    # are embedded in app3d.js, so nothing is bundled twice)
    datas=[(os.path.join(APP, 'ui'), os.path.join('app', 'ui'))]
          + [(src, os.path.normpath(os.path.join('picker', dst))) for src, dst in picker_site.bundle_files()],
    hiddenimports=hidden + ['tools.build_pages'],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, *([] if ONEDIR else [a.binaries, a.datas]), [],
    exclude_binaries=ONEDIR,
    name='TunicBridge',
    console=False,
    icon=icon if sys.platform == 'win32' else None,
    version=version_file,
    upx=False,                          # packed exes set off virus scanners more often
)
if ONEDIR:
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='TunicBridge')
