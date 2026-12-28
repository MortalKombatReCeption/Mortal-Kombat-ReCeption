#!/usr/bin/env python3
"""Locate the pieces of an MKD native (Xbox) RW geometry inside a model item."""
import struct

def chunks(b, off, end):
    out = []
    while off + 12 <= end:
        t, sz, ver = struct.unpack_from("<3I", b, off)
        if off + 12 + sz > end:
            break
        out.append((t, off + 12, sz, ver))
        off += 12 + sz
    return out

def find_geometry(item):
    """-> dict with offsets of the geometry header, matlist, binmesh and native struct."""
    clump = chunks(item, 8, len(item))[0]
    assert clump[0] == 0x10
    for t, o, sz, v in chunks(item, clump[1], clump[1] + clump[2]):
        if t == 0x1A:  # GeometryList
            gl = chunks(item, o, o + sz)
            geo = [c for c in gl if c[0] == 0x0F][0]
            gs = chunks(item, geo[1], geo[1] + geo[2])[0]   # Struct
            assert gs[0] == 0x01
            hdr = gs[1]
            # header: flags u16, nuv u8, native u8, ntris, nverts, nmorph; then sphere(16) + 2 u32
            sub = chunks(item, hdr + 16 + 16 + 8, gs[1] + gs[2])
            r = {"hdr": hdr, "struct_end": gs[1] + gs[2]}
            for st, so, ssz, sv in sub:
                if st == 0x08: r["matlist"] = (so, ssz)
                elif st == 0x03: r["ext"] = (so, ssz)
                elif st == 0x01: r["native"] = (so, ssz)
            return r
    return None
