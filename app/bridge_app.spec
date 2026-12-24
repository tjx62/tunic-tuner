# -*- mode: python ; coding: utf-8 -*-
# One-file, windowed TunicBridge (TunicBridge.exe on Windows). From the repo root:
#   python -m PyInstaller app/bridge_app.spec
import os, sys

APP = SPECPATH                          # app/
ROOT = os.path.dirname(APP)
sys.path.insert(0, ROOT)

from PyInstaller.utils.hooks import collect_submodules
from app import picker_site, tray

# the exe's icon is the tray's own drawing, so no binary file is kept in the repo
os.makedirs(workpath, exist_ok=True)
icon = os.path.join(workpath, 'TunicBridge.ico')
tray._image().save(icon)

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
    pyz, a.scripts, a.binaries, a.datas, [],
    name='TunicBridge',
    console=False,
    icon=icon if sys.platform == 'win32' else None,
    upx=False,                          # packed exes set off virus scanners more often
)
