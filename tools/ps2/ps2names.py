#!/usr/bin/env python3
"""List the named items of every section of an .ssf (Xbox or PS2): ps2names.py <ssf>"""
import struct, sys
sys.path.insert(0, __file__.rsplit('/', 2)[0] + '/ssf')
import ces


def sections(path):
    d = open(path, 'rb').read()
    for k, c in enumerate(ces.top_chunks(d)):
        sec = c[1] if isinstance(c, tuple) else c
        yield k, sec


def named(sec):
    if len(sec) < 0x20:
        return []
    n, nsz = struct.unpack_from('<II', sec, 0x10)
    if n == 0 or n > 20000 or 0x1C + 16 * n + nsz > len(sec):
        return []
    names = sec[0x1C + 16 * n:0x1C + 16 * n + nsz]
    out = []
    for i in range(n):
        typ, off, sz, no = struct.unpack_from('<4I', sec, 0x1C + 16 * i)
        out.append((typ, names[no:].split(b'\0')[0].decode('latin1'), off, sz))
    return out


if __name__ == '__main__':
    for k, sec in sections(sys.argv[1]):
        for typ, nm, off, sz in named(sec):
            print(k, typ, nm, sz)
