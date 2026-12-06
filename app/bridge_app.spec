# -*- mode: python ; coding: utf-8 -*-
# One-file, windowed TunicBridge (TunicBridge.exe on Windows). From the repo root:
#   python -m PyInstaller app/bridge_app.spec
import os, sys

APP = SPECPATH                          # app/
ROOT = os.path.dirname(APP)
sys.path.insert(0, ROOT)

from PyInstaller.utils.hooks import collect_submodules
from app import tray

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
    datas=[(os.path.join(APP, 'ui'), os.path.join('app', 'ui'))],
    hiddenimports=hidden,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name='TunicBridge',
    console=False,
    icon=icon if sys.platform == 'win32' else None,
    upx=False,                          # packed exes set off virus scanners more often
)
