#!/usr/bin/env python3
"""RenderWare binary stream chunk tree (type, size, version) for MK model items.

MK model items start with 8 bytes (u32 lod/part index, u32 flags) and then a RW chunk.
MKDA stamps version 0x0800FFFF, MKD 0x1803FFFF (RW 3.6).
"""
import struct
import sys

NAMES = {
    0x01: "Struct", 0x02: "String", 0x03: "Extension", 0x06: "Texture", 0x07: "Material",
    0x08: "MaterialList", 0x0E: "FrameList", 0x0F: "Geometry", 0x10: "Clump", 0x14: "Atomic",
    0x1A: "GeometryList", 0x116: "SkinPLG", 0x11E: "HAnimPLG", 0x50E: "BinMeshPLG",
    0x510: "NativeDataPLG", 0x253F2FE: "Frame(name)", 0x11D: "Pipeline?",
}
CONTAINERS = {0x03, 0x07, 0x08, 0x0E, 0x0F, 0x10, 0x14, 0x1A, 0x06}


def walk(b, off, end, depth, out, maxdepth=8):
    while off + 12 <= end:
        t, sz, ver = struct.unpack_from("<3I", b, off)
        if sz > end - off - 12 or (ver & 0xFFFF) != 0xFFFF and ver not in (0x1803FFFF, 0x0800FFFF):
            out.append((depth, off, None, sz, ver))
            return
        out.append((depth, off, t, sz, ver))
        if t in CONTAINERS and depth < maxdepth:
            walk(b, off + 12, off + 12 + sz, depth + 1, out, maxdepth)
        off += 12 + sz


def tree(item, start=8):
    out = []
    walk(item, start, len(item), 0, out)
    return out


def show(item, start=8, limit=200):
    for depth, off, t, sz, ver in tree(item, start)[:limit]:
        nm = NAMES.get(t, "?") if t is not None else "<bad>"
        print(f"{'  ' * depth}{off:#07x} {"-" if t is None else hex(t):>8} {nm:14} size {sz:#7x} ver {ver:#010x}")
