#!/usr/bin/env python3
"""CI check (Windows job): the installed PyInstaller's bootloader was compiled here, not taken from the prebuilt wheel.

The Windows build installs PyInstaller from its source distribution with PYINSTALLER_COMPILE_BOOTLOADER=1. Quietly
falling back to the wheel's prebuilt bootloader (the one every scanner has seen in thousands of other exes) would
defeat the point, so this downloads the wheel of the same version and fails when the installed runw.exe is its twin.
"""
import hashlib, importlib.metadata, subprocess, sys, tempfile, zipfile
from pathlib import Path

import PyInstaller

EXES = ('run.exe', 'runw.exe')


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main():
    version = importlib.metadata.version('pyinstaller')
    folder = Path(PyInstaller.__file__).parent / 'bootloader'
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, '-m', 'pip', 'download', '--no-deps', '--only-binary=:all:', '-d', tmp,
                        '--platform', 'win_amd64', 'pyinstaller==' + version], check=True)
        wheel = next(Path(tmp).glob('pyinstaller-*.whl'))
        with zipfile.ZipFile(wheel) as z:
            prebuilt = {Path(n).name: sha256(z.read(n)) for n in z.namelist()
                        if '/bootloader/Windows-64bit-intel/' in '/' + n and Path(n).name in EXES}
    bad = False
    for name in EXES:
        mine = list(folder.glob('Windows-*/' + name))
        if not mine or name not in prebuilt:
            print('MISSING: %s (installed: %s, in the wheel: %s)' % (name, bool(mine), name in prebuilt))
            bad = True
            continue
        built = sha256(mine[0].read_bytes())
        same = built == prebuilt[name]
        print('%s %s: %s %s the prebuilt wheel (%s)' % (name, version, built[:16], 'EQUALS' if same else 'differs from', prebuilt[name][:16]))
        bad = bad or same
    if bad:
        print('BOOTLOADER CHECK FAILED: not compiled from source here', file=sys.stderr)
        return 1
    print('Bootloader compiled from source on this runner (PyInstaller %s)' % version)
    return 0


if __name__ == '__main__':
    sys.exit(main())
