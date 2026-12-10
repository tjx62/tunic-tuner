#!/usr/bin/env python3
"""Turn raw section dumps into an IPS patch of the game's code: make_ips.py OUT ADDRESS=FILE ...

IPS offsets count from the start of the code, which the game loads at 0x00100000."""
import struct, sys

CODE_BASE = 0x00100000


def ips(chunks):
    """chunks: [(address, bytes)], each under 64 KB."""
    out = b'PATCH'
    for address, data in sorted(chunks):
        out += struct.pack('>I', address - CODE_BASE)[1:] + struct.pack('>H', len(data)) + data
    return out + b'EOF'


if __name__ == '__main__':
    chunks = []
    for arg in sys.argv[2:]:
        address, path = arg.split('=', 1)
        with open(path, 'rb') as f:
            chunks.append((int(address, 16), f.read()))
    with open(sys.argv[1], 'wb') as f:
        f.write(ips(chunks))
