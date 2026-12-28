#!/usr/bin/env python3
"""Nested section ('SEC ' big-endian GameCube / ' CES' little-endian Xbox) item access.

A section: magic, ..., u32 count at 0x10, u32 names size at 0x14, entries at 0x1C
{type, offset, size, name offset} (16 bytes each), then the names.
"""
import struct


def endian(c):
    return ">" if c[:4] == b"SEC " else "<"


def items(c):
    """[(type, name, bytes)]"""
    e = endian(c)
    n = struct.unpack_from(e + "I", c, 0x10)[0]
    nsz = struct.unpack_from(e + "I", c, 0x14)[0]
    names = c[0x1C + 16 * n:0x1C + 16 * n + nsz]
    out = []
    for i in range(n):
        t, off, sz, no = struct.unpack_from(e + "4I", c, 0x1C + 16 * i)
        out.append((t, names[no:].split(b"\0")[0].decode("latin1"), c[off:off + sz]))
    return out
