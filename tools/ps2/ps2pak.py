#!/usr/bin/env python3
"""MK: Deception PS2 MKDA.PAK reader.

Header (LE): ' KAP', u32 version 0x100, u32 count, u32 table offset, u32 table size.
Table: count x {u32 name offset (into the name block, which starts after one more 12-byte end entry), u32 data offset, u32 size}, then names.

  ps2pak.py list <MKDA.PAK>
  ps2pak.py extract <MKDA.PAK> <out dir> [name ...]   (no names = every file)
"""
import os, struct, sys


def entries(path, base=0):
    """[(name, offset, size)]; base = where the pack starts in the file (inside a disc image)"""
    with open(path, 'rb') as f:
        f.seek(base)
        h = f.read(0x14)
        if h[:4] != b' KAP':
            raise SystemExit('not a KAP pack')
        n, toff, tsz = struct.unpack_from('<III', h, 8)
        f.seek(base + toff)
        t = f.read(tsz + 0x2000)   # names run past the stated size
    names = t[n * 12 + 12:]   # one end entry after the table
    out = []
    for i in range(n):
        no, off, size = struct.unpack_from('<III', t, i * 12)
        nm = names[no:names.index(b'\0', no)].decode('latin1')
        out.append((nm, off, size))
    return out


def main(a):
    if len(a) < 2 or a[0] not in ('list', 'extract'):
        raise SystemExit(__doc__)
    ents = entries(a[1])
    if a[0] == 'list':
        for nm, off, size in ents:
            print(f'{size:10d} {off:#010x} {nm}')
        return
    want = set(x.lower() for x in a[3:])
    os.makedirs(a[2], exist_ok=True)
    with open(a[1], 'rb') as f:
        for nm, off, size in ents:
            if want and nm.lower() not in want:
                continue
            f.seek(off)
            with open(os.path.join(a[2], nm), 'wb') as o:
                o.write(f.read(size))
            print('wrote', nm, size)


if __name__ == '__main__':
    main(sys.argv[1:])
