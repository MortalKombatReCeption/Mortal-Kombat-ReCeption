#!/usr/bin/env python3
"""MK: Deception GameCube model items (RenderWare clump with GameCube native geometry) -> data.

Layout (learned on Baraka's COSTUME, which exists on both discs):
  MK item header 8 bytes BE (u32 part index, u32 flags); RW chunk headers are little-endian.
  Clump > FrameList (same as Xbox) > GeometryList > Geometry > Struct:
    16-byte geometry header (fmt, ntri, nv, nmorph; LE) + morph sphere,
    MaterialList, Extension (BinMeshPLG: same as Xbox), Struct = GameCube native block:
      LE u32 6 (platform), LE u32 0x1A4 (header size), LE u32 data size,
      BE {u32 16, u32 0, u32 narrays, narrays x {u32 offset, u8 attr, u8, u8 type, u8}},
      BE nmesh x {u32 offset, u32 size} display lists,
      data base = (native data start + 12 + header size) rounded up to 32: display lists, then the vertex arrays
      (attr 9 positions s16 x3 / 4096, attr 10 normals, attr 13 tex0 s16 x2).
      Display list = GX 0x98 (triangle strip), u16 count, count x (u16 pos, u16 nrm, u16 tex).
  Skin Struct follows the native block: LE u32 6, u8 numBones, numUsed, maxWeights, 0,
  usedBones[numUsed], nv x 4 u8 bone indices, nv x 4 u8 weights (/128, sum 128), then
  numBones x 64-byte inverse bind matrices (BE floats; all 115 of Baraka's match a joint).

usage: gc_model.py dump <gc.ssf> <section> <item>
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]
import mkda_rw      # noqa: E402

ATTR = {9: "pos", 10: "nrm", 11: "col", 13: "tex0"}


def find_geometry(item):
    top = mkda_rw.chunks(item, 8, len(item))[0]
    cl = mkda_rw.chunks(item, top[1], top[1] + top[2])
    gl = [c for c in cl if c[0] == 0x1A][0]
    geo = [c for c in mkda_rw.chunks(item, gl[1], gl[1] + gl[2]) if c[0] == 0x0F][0]
    gs = mkda_rw.chunks(item, geo[1], geo[1] + geo[2])[0]
    return top, cl, geo, gs


def _decode_array(item, off, n_bytes, attr, stride):
    """GX vertex array -> list of tuples. Positions s16 / 4096 (stride 6) or f32 (12); normals
    s8 / 64 (3) or f32 (12); tex0 s16 / 4096 (4) or f32 (8)."""
    if attr == 9:
        fmt, sc = (">3h", 4096.0) if stride == 6 else (">3f", 1.0)
    elif attr == 10:
        fmt, sc = (">3b", 64.0) if stride == 3 else (">3h", 16384.0) if stride == 6 else (">3f", 1.0)
    else:
        fmt, sc = (">2h", 4096.0) if stride == 4 else (">2f", 1.0)
    cnt = n_bytes // stride
    if attr == 11:
        return [tuple(c / 255.0 for c in item[off + stride * i:off + stride * i + 4]) for i in range(cnt)]
    return [tuple(c / sc for c in struct.unpack_from(fmt, item, off + stride * i)) for i in range(cnt)]


def parse(item):
    top, cl, geo, gs = find_geometry(item)
    h = gs[1]
    fmt, ntri, nv, nmorph = struct.unpack_from("<4I", item, h)
    # MaterialList, Extension, then (GameCube: perhaps past the Struct's own size, Wii always) the
    # native Struct: walked one after the other, the outer sizes are not reliable
    sub, q = [], h + 40
    while q + 12 <= len(item) and len(sub) < 3:
        t, sz, v = struct.unpack_from("<3I", item, q)
        sub.append((t, q + 12, sz, v))
        if t == 0x01:
            break
        q += 12 + sz
    out = {"fmt": fmt, "ntri": ntri, "nv": nv}
    native = None
    last_end = h + 40
    for t, o, sz, v in sub:
        last_end = o + sz
        if t == 0x08:
            out["matlist"] = (o, sz)
        elif t == 0x03:
            for t2, o2, s2, v2 in mkda_rw.chunks(item, o, o + sz):
                if t2 == 0x50E:
                    out["binmesh"] = (o2, s2)
        elif t == 0x01:
            native = (o, sz)
    if native is None:
        # the native Struct right after the Extension; its size is not covered by the geometry
        # Struct's own size (like the Xbox files), so the walker above stops before it
        t, sz, v = struct.unpack_from("<3I", item, last_end)
        assert t == 0x01, "no native block after the geometry extension"
        native = (last_end + 12, sz)
    n, nsz = native
    plat, hsize, dsize = struct.unpack_from("<3I", item, n)
    assert plat == 6, "not a GameCube native block (platform %d)" % plat
    b = n + 12
    _, _, narr = struct.unpack_from(">3I", item, b)
    arrays = {}
    order = []
    p = b + 12
    for i in range(narr):
        off, attr, a1, typ, a3 = struct.unpack_from(">IBBBB", item, p)
        arrays[ATTR.get(attr, attr)] = (off, attr, a1, typ, a3)
        order.append(ATTR.get(attr, attr))
        p += 8
    nmesh = struct.unpack_from("<I", item, out["binmesh"][0] + 4)[0]
    dls = [struct.unpack_from(">2I", item, p + 8 * i) for i in range(nmesh)]
    base = n + 12 + hsize
    base += (-base) % 32          # display lists / arrays start 32-byte aligned (GX needs it)
    offs = sorted(a[0] for a in arrays.values())
    end_of = {}
    for name, a in arrays.items():
        later = [o for o in offs if o > a[0]]
        end_of[name] = min(later) if later else (n + nsz) - base    # last array: to the block's end
    dec = {name: _decode_array(item, base + a[0], end_of[name] - a[0], a[1], a[2]) for name, a in arrays.items()}
    out["pos"] = dec["pos"]
    if arrays["pos"][2] == 6:
        # Armageddon (Wii): s16 / 1024 instead of / 4096; told by the geometry's bounding sphere
        cx, cy, cz, rad = struct.unpack_from("<4f", item, h + 16)
        far = max(((x - cx / 4) ** 2 + (y - cy / 4) ** 2 + (z - cz / 4) ** 2) ** 0.5 for x, y, z in out["pos"][:nv])
        if rad > 0.01 and 0.9 < 4 * far / rad < 1.1:
            out["pos"] = [(4 * x, 4 * y, 4 * z) for x, y, z in out["pos"]]
    out["nrm"] = dec.get("nrm", [])
    out["tex"] = dec.get("tex0", [])
    out["arrays"] = arrays
    # display lists -> strips of (pos, nrm, tex, mtx) (None for a missing attribute). Index size per
    # array = descriptor byte 3 (2 = u8, 3 = u16); hardware-skinned models (max weights 1) put a
    # direct u8 matrix index (slot * 3) in front of each vertex: detected per list by trying both.
    isz = [1 if arrays[nm][3] == 2 else 2 for nm in order]

    def walk(q, e, lead):
        mesh = []
        while q < e and item[q] in (0x98, 0x90):
            cmd = item[q]
            cnt = struct.unpack_from(">H", item, q + 1)[0]
            q += 3
            idx = []
            for j in range(cnt):
                mtx = None
                if lead:
                    mtx = item[q]
                    q += 1
                v = {}
                for nm, sz in zip(order, isz):
                    v[nm] = item[q] if sz == 1 else struct.unpack_from(">H", item, q)[0]
                    q += sz
                idx.append((v["pos"], v.get("nrm"), v.get("tex0"), mtx))
            mesh.append((cmd, idx))
        rest = item[q:e]
        ok = q <= e and not rest.strip(b"\0") and all(t[0] < len(out["pos"]) for c, l in mesh for t in l)
        return mesh, ok
    strips = []
    for off, size in dls:
        q = base + off
        mesh, ok = walk(q, q + size, False)
        if not ok:
            mesh2, ok2 = walk(q, q + size, True)
            if ok2:
                mesh = mesh2
        strips.append(mesh)
    out["dl"] = strips
    out["skinned"] = bool(fmt & 0x100)
    if not fmt & 0x100:
        # unskinned (props like Goro's SAI): one bone, every vertex fully on it, identity bind
        out["nbones"] = 1
        out["used"] = [0]
        out["skin_idx"] = [(0, 0, 0, 0)] * len(out["pos"])
        out["skin_w"] = [(1.0, 0.0, 0.0, 0.0)] * len(out["pos"])
        out["invmat"] = [struct.pack("<16f", 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)]
        return out
    # skin
    s = n + nsz
    t, ssz, ver = struct.unpack_from("<3I", item, s)
    sd = s + 12
    nbones, nused, maxw, _ = item[sd + 4:sd + 8]
    q = sd + 8
    out["used"] = list(item[q:q + nused])
    q += nused
    if maxw == 1:
        # hardware-skinned: no per-vertex arrays; the vertex's bone = used[matrix index / 3]
        out["invmat"] = [struct.pack("<16f", *struct.unpack_from(">16f", item, q + 64 * k)) for k in range(nbones)]
        out["nbones"] = nbones
        out["skin_idx"], out["skin_w"] = None, None
        out["mtx_bones"] = out["used"]
        return out
    nvs = nv                                   # skin arrays cover the declared vertex count
    per = 4
    if maxw == 2 and 8 + nused + 2 * 2 * nvs + 64 * nbones <= ssz < 8 + nused + 2 * 4 * nvs + 64 * nbones:
        per = 2                                # Wii: two bones per vertex
    pad = (0,) * (4 - per)
    out["skin_idx"] = [tuple(item[q + per * i:q + per * i + per]) + pad for i in range(nvs)]
    q += per * nvs
    out["skin_w"] = [tuple(c / 128.0 for c in item[q + per * i:q + per * i + per]) + pad for i in range(nvs)]
    q += per * nvs
    out["invmat_off"] = q                      # nbones x 64-byte inverse bind matrices, BE floats
    out["invmat"] = [struct.pack("<16f", *struct.unpack_from(">16f", item, q + 64 * k)) for k in range(nbones)]
    out["nbones"] = nbones
    out["skin_end"] = s + 12 + ssz
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "dump":
        import gc_mko
        from gc_sec import items
        it = {n: b for t, n, b in items(gc_mko.ssf_sections(a[1])[int(a[2])][1])}[a[3]]
        m = parse(it)
        print("nv %d ntri %d positions %d meshes %d strips %d bones %d" % (
            m["nv"], m["ntri"], len(m["pos"]), len(m["dl"]), sum(len(d) for d in m["dl"]), m["nbones"]))
        print("arrays", m["arrays"])
    else:
        print(__doc__)


def frame_struct(item):
    top = mkda_rw.chunks(item, 8, len(item))[0]
    for t, o, sz, v in mkda_rw.chunks(item, top[1], top[1] + top[2]):
        if t == 0x0E:
            fs = mkda_rw.chunks(item, o, o + sz)[0]
            return item[fs[1]:fs[1] + fs[2]]


def frame_ids(item):
    """HAnim node id per frame (0xFFFF = none), from the FrameList's per-frame Extensions"""
    top = mkda_rw.chunks(item, 8, len(item))[0]
    for t, o, sz, v in mkda_rw.chunks(item, top[1], top[1] + top[2]):
        if t == 0x0E:
            ids = []
            for t2, o2, s2, v2 in mkda_rw.chunks(item, o, o + sz)[1:]:
                if t2 != 0x03:
                    continue
                hid = 0xFFFF
                for t3, o3, s3, v3 in mkda_rw.chunks(item, o2, o2 + s2):
                    if t3 == 0x11E:
                        hid = struct.unpack_from("<I", item, o3 + 4)[0] & 0xFFFF
                ids.append(hid)
            return ids


def frame_world(item, endian="<"):
    """like mkd_model.frame_world, without parsing the (GameCube native) geometry"""
    import mkd_model
    fs = frame_struct(item)
    n = struct.unpack_from(endian + "I", fs, 0)[0]
    W = []
    for i in range(n):
        v = struct.unpack_from(endian + "12fi", fs, 4 + 56 * i)
        r, p, par = v[0:9], v[9:12], v[12]
        if par < 0:
            W.append((r, p))
        else:
            R, P = W[par]
            wp = tuple(p[0] * R[j] + p[1] * R[3 + j] + p[2] * R[6 + j] + P[j] for j in range(3))
            wr = tuple(sum(r[3 * a + k] * R[3 * k + b] for k in range(3)) for a in range(3) for b in range(3))
            W.append((wr, wp))
    ids = frame_ids(item)
    return {ids[i]: W[i] for i in range(n) if ids[i] != 0xFFFF}


def to_geo(item):
    """GameCube model item -> (mkda_rw.Geo-like object for mkd_model.build_item, FrameList chunk
    bytes, hierarchy nodes, frame_world). One output vertex per (position, normal, tex) index
    triple of the display lists; skin weights are per position."""
    import mkd_model
    m = parse(item)
    g = mkda_rw.Geo()
    g.mats = mkda_rw.parse_material_list(item, *m["matlist"])
    bo = m["binmesh"][0]
    flags, nmesh, tot = struct.unpack_from("<3I", item, bo)
    q = bo + 12
    mesh_mat = []
    for _ in range(nmesh):
        ni, mi = struct.unpack_from("<2I", item, q)
        mesh_mat.append(mi)
        q += 8                                     # native geometry: counts + material only
    vid = {}
    g.pos, g.nrm, uv = [], [], []
    g.bidx, g.bw = [], []

    def vert(t):
        if t not in vid:
            pi, ni, ti, mtx = t
            vid[t] = len(g.pos)
            g.pos.append(m["pos"][pi])
            g.nrm.append(m["nrm"][ni] if ni is not None and ni < len(m["nrm"]) else (0.0, 0.0, 1.0))
            uv.append(m["tex"][ti] if ti is not None and ti < len(m["tex"]) else (0.0, 0.0))
            if m.get("skin_idx"):
                g.bidx.append(m["skin_idx"][pi] if pi < len(m["skin_idx"]) else (0, 0, 0, 0))
                g.bw.append(m["skin_w"][pi] if pi < len(m["skin_w"]) else (1.0, 0.0, 0.0, 0.0))
            else:
                k = (mtx or 0) // 3
                used = m.get("mtx_bones") or [0]
                g.bidx.append((used[k] if k < len(used) else used[0], 0, 0, 0))
                g.bw.append((1.0, 0.0, 0.0, 0.0))
        return vid[t]
    g.meshes = []
    for k, dl in enumerate(m["dl"]):
        for cmd, idx in dl:
            vs = [vert(t) for t in idx]
            if cmd == 0x98:
                g.meshes.append((mesh_mat[k], vs))
            else:                                   # 0x90 triangles -> 3-vertex strips
                for j in range(0, len(vs) - 2, 3):
                    g.meshes.append((mesh_mat[k], vs[j:j + 3]))
    g.uv = [uv]
    g.nv = len(g.pos)
    g.strip = True
    g.nbones, g.maxw = m["nbones"], 4
    g.invmat = m["invmat"]
    g.used = m["used"]
    g.skin_is_node_index = True
    g.skinned = m["skinned"]
    g.keep_materials = True
    # FrameList: already MKD format on the GameCube (same as Xbox): copy the chunk as is
    top = mkda_rw.chunks(item, 8, len(item))[0]
    fl = None
    for t, o, sz, v in mkda_rw.chunks(item, top[1], top[1] + top[2]):
        if t == 0x0E:
            fl = item[o - 12:o + sz]
    return g, fl, mkd_model.hanim_nodes(item), frame_world(item)
