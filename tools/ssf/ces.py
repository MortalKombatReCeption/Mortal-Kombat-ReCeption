#!/usr/bin/env python3
"""Midway " CES" archive reader for MK: Deadly Alliance (MKDA) and MK: Deception (MKD).

Top level (.ssf):
  MKDA: count @0x10, entries @0x18: (kind, off, size)            12 bytes each
  MKD : "0.2\\0" @0x14, count @0x10, entries @0x20: (off, size, 0x350000, kind)  16 bytes
Nested sections (inside a top-level chunk) are CES archives too:
  MKDA: count @0x10, total @0x14, ? @0x18, entries @0x1C: (off, size, type)       12 bytes
  MKD : count @0x10, ? @0x14, total @0x18, ? @0x1C, entries @0x20: (off, size, idx, type) 16 bytes

Usage: ces.py tree <file.ssf> [depth]
"""
import struct
import sys

MAGIC = b" CES"


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def top_chunks(d):
    """[(kind, bytes)] for a whole .ssf file."""
    cnt = u32(d, 0x10)
    out = []
    if d[0x14:0x18] == b"0.2\0":
        for i in range(cnt):
            off, sz, _, kind = struct.unpack_from("<4I", d, 0x20 + i * 16)
            out.append((kind, d[off:off + sz]))
    else:
        for i in range(cnt):
            kind, off, sz = struct.unpack_from("<3I", d, 0x18 + i * 12)
            out.append((kind, d[off:off + sz]))
    return out


def is_mkd_nested(c):
    # MKD nested archives keep the total size at 0x18; MKDA keeps it at 0x14.
    return len(c) >= 0x20 and u32(c, 0x18) == len(c) or (len(c) >= 0x20 and u32(c, 0x14) < 0x10000 and u32(c, 0x18) > 0x10000)


def nested_items(c):
    """[(type, extra, bytes)] for a nested CES section, either version."""
    if len(c) < 0x20 or c[:4] != MAGIC:
        return None
    cnt = u32(c, 0x10)
    if cnt == 0 or cnt > 100000:
        return None
    # Try MKD layout first (16-byte entries at 0x20), validate offsets.
    def try_layout(base, step, fmt):
        items = []
        for i in range(cnt):
            if base + (i + 1) * step > len(c):
                return None
            f = struct.unpack_from(fmt, c, base + i * step)
            if step == 16:
                off, sz, idx, typ = f
            else:
                off, sz, typ = f
                idx = None
            if off > len(c) or off + sz > len(c):
                return None
            items.append((typ, idx, c[off:off + sz]))
        return items
    mkd = try_layout(0x20, 16, "<4I")
    mkda = try_layout(0x1C, 12, "<3I")
    if mkd and (not mkda or u32(c, 0x18) >= u32(c, 0x14)):
        return ("mkd", mkd)
    if mkda:
        return ("mkda", mkda)
    return ("mkd", mkd) if mkd else None


def name_of(b):
    """Texture items start with a length-prefixed name like b'\\x06Dtorso'."""
    if len(b) > 2 and 1 <= b[0] < 40:
        s = b[1:1 + b[0]]
        if all(32 <= x < 127 for x in s.rstrip(b"\x00\x80")):
            return s.rstrip(b"\x00\x80").decode("latin1")
    return ""


def tree(path, depth=2):
    d = open(path, "rb").read()
    for ci, (kind, c) in enumerate(top_chunks(d)):
        print(f"[{ci}] kind {kind} size {len(c):#x} {c[:4]!r}")
        if depth < 2:
            continue
        r = nested_items(c)
        if not r:
            continue
        ver, items = r
        for ii, (typ, idx, b) in enumerate(items):
            print(f"    {ver}[{ii:2}] type {typ:#x} idx {idx} size {len(b):#7x} {name_of(b):14} {b[:16].hex(' ')}")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "tree":
        tree(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 2)
    else:
        print(__doc__)
