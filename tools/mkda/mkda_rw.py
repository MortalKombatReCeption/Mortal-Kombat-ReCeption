#!/usr/bin/env python3
"""Parse a standard (non-native) RenderWare clump from an MK: Deadly Alliance model item.

MKDA body items (top chunk [0]/[1] item 1 of e.g. artxbox/drahmin.ssf) are an 8-byte MK header
(u32 part, u32 flags) followed by one RW Clump, version stamp 0x0800FFFF:
  Clump > Struct(numAtomics) > FrameList > GeometryList > Geometry* > Atomic* > Extension

Geometry Struct (RW 3.x, pre-3.4 layout):
  u32 format (flags u16 | numUV << 16 | native << 24), numTris, numVerts, numMorph,
  3 floats surface props (ambient/specular/diffuse, only in this old version),
  [prelit colours nv*4 if flags & 8], UVs nv*8*numUV, tris numTris*8,
  per morph target: sphere(4f), hasVerts, hasNormals, verts nv*12, normals nv*12.
Extension: BinMeshPLG (0x50E) = u32 flags (1 = strips), numMeshes, totalIdx,
           per mesh (numIdx, matIdx, u32 indices)
           SkinPLG (0x116) = u32 numBones (= HAnim nodes used, indices are HAnim node indices);
           bone indices nv*4 u8; weights nv*4 f32; per bone (4 junk bytes, 16 f32 inverse matrix).
"""
import struct
import sys

def chunks(b, off, end):
    out = []
    while off + 12 <= end:
        t, sz, ver = struct.unpack_from("<3I", b, off)
        if off + 12 + sz > end:
            break
        out.append((t, off + 12, sz, ver))
        off += 12 + sz
    return out


def find(cl, t):
    return [c for c in cl if c[0] == t]


class Geo:
    pass


def parse_material_list(b, o, sz):
    cl = chunks(b, o, o + sz)
    st = find(cl, 1)[0]
    n = struct.unpack_from("<I", b, st[1])[0]
    mats = []
    for t, mo, msz, v in find(cl, 7):
        mcl = chunks(b, mo, mo + msz)
        ms = find(mcl, 1)[0]
        flags, col, unused, textured = struct.unpack_from("<I4sII", b, ms[1])
        tex = None
        for tt, to, tsz, tv in find(mcl, 6):
            tcl = chunks(b, to, to + tsz)
            strs = find(tcl, 2)
            tex = b[strs[0][1]:strs[0][1] + strs[0][2]].split(b"\0")[0].decode("latin1")
        mats.append({"color": col, "tex": tex, "raw": b[mo - 12:mo + msz]})
    return mats


def parse_geometry(b, go, gsz):
    g = Geo()
    cl = chunks(b, go, go + gsz)
    st = cl[0]
    p = st[1]
    fmt, ntri, nv, nmorph = struct.unpack_from("<4I", b, p)
    p += 16
    g.flags = fmt & 0xFFFF
    g.numuv = (fmt >> 16) & 0xFF or (1 if fmt & 4 else 0)
    g.native = (fmt >> 24) & 0xFF
    assert not g.native
    # old-style surface props (RW < 3.4)
    p += 12
    g.prelit = None
    if g.flags & 8:
        g.prelit = [b[p + 4 * i:p + 4 * i + 4] for i in range(nv)]
        p += 4 * nv
    g.uv = []
    for k in range(g.numuv):
        g.uv.append([struct.unpack_from("<2f", b, p + 8 * i) for i in range(nv)])
        p += 8 * nv
    g.tris = []
    for i in range(ntri):
        a, c = struct.unpack_from("<2I", b, p + 8 * i)
        g.tris.append((a >> 16, a & 0xFFFF, c >> 16, c & 0xFFFF))  # v0 v1 v2 mat
    p += 8 * ntri
    sph, hv, hn = struct.unpack_from("<4f", b, p), *struct.unpack_from("<2I", b, p + 16)
    p += 24
    g.sphere = sph
    g.pos = [struct.unpack_from("<3f", b, p + 12 * i) for i in range(nv)] if hv else None
    p += 12 * nv if hv else 0
    g.nrm = [struct.unpack_from("<3f", b, p + 12 * i) for i in range(nv)] if hn else None
    p += 12 * nv if hn else 0
    assert p == st[1] + st[2], (hex(p), hex(st[1] + st[2]))
    g.nv, g.ntri = nv, ntri
    g.mats = parse_material_list(b, *find(cl, 8)[0][1:3])
    ext = find(cl, 3)[0]
    for t, o, sz, v in chunks(b, ext[1], ext[1] + ext[2]):
        if t == 0x50E:
            flags, nm, tot = struct.unpack_from("<3I", b, o)
            q = o + 12
            g.strip = flags == 1
            g.meshes = []
            for _ in range(nm):
                ni, mi = struct.unpack_from("<2I", b, q)
                q += 8
                g.meshes.append((mi, list(struct.unpack_from("<%dI" % ni, b, q))))
                q += 4 * ni
        elif t == 0x116:
            # MKDA (old RW skin): u32 numBones, then indices/weights, per bone 4 bytes + matrix
            nb = struct.unpack_from("<I", b, o)[0]
            assert sz == 4 + nv * 20 + nb * 68, ("unexpected SkinPLG layout", sz, nv, nb)
            q = o + 4
            g.nbones, g.maxw = nb, 4
            g.used = []
            g.bidx = [tuple(b[q + 4 * i:q + 4 * i + 4]) for i in range(nv)]
            q += 4 * nv
            g.bw = [struct.unpack_from("<4f", b, q + 16 * i) for i in range(nv)]
            q += 16 * nv
            g.invmat = []
            for i in range(nb):
                q += 4
                g.invmat.append(b[q:q + 64])
                q += 64
            g.skin_tail = b[q:o + sz]
    return g


def parse_clump(item):
    """-> dict(frames=(off,size) of FrameList chunk, geos=[Geo], atomics=[(frame, geo)])"""
    top = chunks(item, 8, len(item))[0]
    assert top[0] == 0x10
    cl = chunks(item, top[1], top[1] + top[2])
    r = {"geos": [], "atomics": []}
    for t, o, sz, v in cl:
        if t == 0x0E:
            r["framelist"] = (o - 12, sz + 12)
            fs = chunks(item, o, o + sz)[0]
            r["nframes"] = struct.unpack_from("<I", item, fs[1])[0]
            r["frame_struct"] = item[fs[1]:fs[1] + fs[2]]
        elif t == 0x1A:
            for gt, go, gsz, gv in chunks(item, o, o + sz):
                if gt == 0x0F:
                    r["geos"].append(parse_geometry(item, go, gsz))
        elif t == 0x14:
            a = chunks(item, o, o + sz)[0]
            r["atomics"].append(struct.unpack_from("<4I", item, a[1]))
    return r


if __name__ == "__main__":
    sys.path[:0] = [__file__.rsplit("/", 2)[0] + "/ssf"]
    import ces
    d = open(sys.argv[1], "rb").read()
    ci, ii = int(sys.argv[2]), int(sys.argv[3])
    it = ces.nested_items(ces.top_chunks(d)[ci][1])[1][ii][2]
    c = parse_clump(it)
    print("frames", c["nframes"], "atomics", c["atomics"])
    for g in c["geos"]:
        print("geo flags %#x nv %d ntri %d uv %d mats %s" % (g.flags, g.nv, g.ntri, g.numuv, [(m["tex"], m["color"].hex()) for m in g.mats]))
        print("  meshes", [(mi, len(ix)) for mi, ix in g.meshes], "strip", g.strip)
        if hasattr(g, "used"):
            print("  skin bones %d used %d maxw %d tail %d" % (g.nbones, len(g.used), g.maxw, len(g.skin_tail)), g.used[:40])
