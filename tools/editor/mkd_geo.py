#!/usr/bin/env python3
"""Decode a Deception fighter body (legacy stride-86 layout) into a plain mesh + skeleton.

The layout is the one Midway used for the Deadly Alliance fighters it carried over, and the one every
imported fighter of this project is built in (tools/mkda/mkd_model.build_item writes it):
  - one RW clump, FrameList with an HAnim hierarchy (node id, index, flags; id bits 16-19 = limb part)
  - native geometry: mesh records {minVert, numVerts, numIndices, indexOffset} (u16 strips, absolute),
    mesh i uses material i; vertex buffer stride 86 = pos f3, weights f3, int16 3*palette index x3,
    normal f3, uv f2, tangent f3, binormal f3, normal f3
  - each material's MK extension 0x895303 lists the HAnim node indices of its bone palette
  - skin Struct: one 64-byte inverse bind matrix per HAnim node (row-vector RW matrix)
Deception's own fighters (Baraka, Scorpion...) use another, two-stream layout: not handled here yet.

Body(ssf bytes, chunk=0, item=1) -> .geo (mkda_rw.Geo, ready for mkd_model.build_item with
skin_is_node_index), .nodes, .frames, .textures, .materials
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", d) for d in ("mkda", "ssf")]
import ces          # noqa: E402
import mkd_model    # noqa: E402
import mkda_rw      # noqa: E402
import mkda_tex     # noqa: E402
import rwtree       # noqa: E402


class Frame:
    """one RW frame: local rotation rows R (9), position P (3), parent index, HAnim id (or None)"""
    def __init__(self, R, P, parent, hid):
        self.R, self.P, self.parent, self.hid = R, P, parent, hid


def frames(item):
    """[Frame] of the clump's FrameList, each with the HAnim id of its own Extension (frames without
    an HAnim entry, like the clump root, get None)"""
    tr = rwtree.tree(item)
    depth, fl, t, sz, ver = next(x for x in tr if x[2] == 0x0E)
    cl = mkda_rw.chunks(item, fl + 12, fl + 12 + sz)
    st = cl[0][1]
    n = struct.unpack_from("<I", item, st)[0]
    out = []
    for i in range(n):
        v = struct.unpack_from("<12fi", item, st + 4 + 56 * i)
        out.append(Frame(v[0:9], v[9:12], v[12], None))
    exts = [c for c in cl if c[0] == 0x03]
    for f, (et, eo, esz, ev) in zip(out, exts):
        for ct, co, csz, cv in mkda_rw.chunks(item, eo, eo + esz):
            if ct == 0x11E:
                hid = struct.unpack_from("<I", item, co + 4)[0]
                f.hid = None if (hid & 0xFFFF) == 0xFFFF else hid
    return out


def frames_to_bind(item, bind):
    """item with FrameList rotations set to the skin's bind pose (bind = {HAnim id: (R rows, P)} world, as
    Body.bind_world()). The game falls back to / mixes in the FrameList rotation, and a model rigged with
    turned bones (autorig turns the arm chains to the model's arms) otherwise keeps the base fighter's
    rotation there: in game a test model's shoulders came out 48 degrees off and the skin tore. Offsets are kept
    (they are already the bind's, in the parent's frame). Returns (item, number of frames changed)."""
    import math
    tr = rwtree.tree(item)
    depth, fl, t, sz, ver = next(x for x in tr if x[2] == 0x0E)
    st = mkda_rw.chunks(item, fl + 12, fl + 12 + sz)[0][1]
    frs = frames(item)
    world = [None] * len(frs)

    def mul(a, b):
        return tuple(sum(a[3 * i + k] * b[3 * k + j] for k in range(3)) for i in range(3) for j in range(3))

    def tp(a):
        return (a[0], a[3], a[6], a[1], a[4], a[7], a[2], a[5], a[8])
    for i, f in enumerate(frs):
        world[i] = tuple(f.R) if f.parent < 0 else mul(tuple(f.R), world[f.parent])
    out = bytearray(item)
    n = 0
    for i, f in enumerate(frs):
        h = f.hid & 0xFFFF if f.hid is not None else None
        if h is None or h not in bind:
            continue
        pw = world[f.parent] if f.parent >= 0 else (1, 0, 0, 0, 1, 0, 0, 0, 1)
        loc = mul(bind[h][0], tp(pw))
        world[i] = bind[h][0]
        d = mul(loc, tp(tuple(f.R)))
        ang = math.degrees(math.acos(max(-1.0, min(1.0, (d[0] + d[4] + d[8] - 1) / 2))))
        if ang > 0.5:
            struct.pack_into("<9f", out, st + 4 + 56 * i, *loc)
            n += 1
    return bytes(out), n


def scale_bones(item, ratio):
    """item with FrameList bone offsets scaled: ratio {HAnim id: factor} for the offset of that bone from its
    parent (the game takes bone lengths from the FrameList; animations only turn the bones)"""
    tr = rwtree.tree(item)
    depth, fl, t, sz, ver = next(x for x in tr if x[2] == 0x0E)
    st = mkda_rw.chunks(item, fl + 12, fl + 12 + sz)[0][1]
    out = bytearray(item)
    for i, f in enumerate(frames(item)):
        r = ratio.get(f.hid & 0xFFFF) if f.hid is not None else None
        if r and abs(r - 1.0) > 1e-3:
            o = st + 4 + 56 * i + 36
            struct.pack_into("<3f", out, o, *(c * r for c in struct.unpack_from("<3f", out, o)))
    return bytes(out)


def world(frames_):
    """[(R, P)] world transforms (RW row vectors: world = local * parent)"""
    W = []
    for f in frames_:
        if f.parent < 0:
            W.append((f.R, f.P))
            continue
        R, P = W[f.parent]
        r, p = f.R, f.P
        wp = tuple(p[0] * R[j] + p[1] * R[3 + j] + p[2] * R[6 + j] + P[j] for j in range(3))
        wr = tuple(sum(r[3 * a + k] * R[3 * k + b] for k in range(3)) for a in range(3) for b in range(3))
        W.append((wr, wp))
    return W


def texture_items(sec):
    """{internal texture name: item bytes} of a nested section"""
    out = {}
    for t, x, b in ces.nested_items(sec)[1]:
        if t == 3 and mkda_tex.is_texture(b):
            out[b[1:1 + b[0]].split(b"\0")[0].decode("latin1")] = b
    return out


def texture_rgba(item):
    """(w, h, RGBA bytes) of a Deception P8 texture item (level 0)"""
    d = mkda_tex.decode_mkd(item)
    P = d["palette"]
    lut = [bytes((P[4 * i + 2], P[4 * i + 1], P[4 * i], P[4 * i + 3])) for i in range(256)]
    return d["w"], d["h"], b"".join(lut[i] for i in d["pixels"])


def binmesh_materials(it, counts):
    """[material per mesh] from the first BinMesh chunk (0x50E) whose index counts match the native
    mesh records"""
    i = it.find(struct.pack("<I", 0x50E))
    while i >= 0:
        if i + 24 <= len(it):
            sz = struct.unpack_from("<I", it, i + 4)[0]
            fl, nm, ni = struct.unpack_from("<3I", it, i + 12)
            if nm == len(counts) and fl in (0, 1) and sz == 12 + 8 * nm:
                ent = [struct.unpack_from("<2I", it, i + 24 + 8 * k) for k in range(nm)]
                if [e[0] for e in ent] == list(counts):
                    return [e[1] for e in ent]
        i = it.find(struct.pack("<I", 0x50E), i + 1)
    return None


def body_item_index(items):
    """the body in a body section: the biggest model item with a stride-86 native mesh (item 1 in
    the importers' files, item 0 in Midway's Raiden, before the stride-22 helper mesh)"""
    best = None
    for k, (t, x, b) in enumerate(items):
        if t != 4 or len(b) < 64:
            continue
        try:
            T = mkd_model.Template(b)
            stride = struct.unpack_from("<10I", b, T.native)[5]
        except Exception:
            continue
        if stride == 86 and (best is None or len(b) > len(items[best][2])):
            best = k
    return 1 if best is None else best


class Body:
    def __init__(self, ssf, chunk=0, item=None):
        sec = ces.top_chunks(ssf)[chunk][1]
        self.section = sec
        items = ces.nested_items(sec)[1]
        if item is None:
            item = body_item_index(items)
        self.item_index = item
        self.item = it = items[item][2]
        T = mkd_model.Template(it)
        self.template = T
        n = T.native
        h = struct.unpack_from("<10I", it, n)
        nmesh, nv, stride = h[2] >> 16, h[4], h[5]
        if stride != 86:
            raise ValueError("body stride %d: only the legacy stride-86 layout is supported" % stride)
        self.nodes = mkd_model.hanim_nodes(it)
        self.frames = frames(it)
        self.materials = T.mats
        pal = []
        for m in T.mats:
            nodes = []
            raw = m["raw"]
            t, sz, v = struct.unpack_from("<3I", raw, 0)
            for ct, co, csz, cv in mkda_rw.chunks(raw, 12, 12 + sz):
                if ct == 0x03:
                    for et, eo, esz, ev in mkda_rw.chunks(raw, co, co + csz):
                        if et == 0x895303:
                            k = struct.unpack_from("<I", raw, eo + 12)[0]
                            nodes = list(struct.unpack_from("<%dI" % k, raw, eo + 16))
            pal.append(nodes)
        self.palettes = pal
        base = n - 0x14
        p = n + 4 + h[1]
        vb = p + (-p) % 0x80
        V = [struct.unpack_from("<3f3f3h3f2f", it, vb + stride * i) for i in range(nv)]
        g = mkda_rw.Geo()
        g.pos = [v[0:3] for v in V]
        g.nrm = [v[9:12] for v in V]
        g.uv = [[v[12:14] for v in V]]
        g.meshes, g.bidx, g.bw = [], [None] * nv, [None] * nv
        recs = [struct.unpack_from("<6I", it, n + 40 + 24 * i) for i in range(nmesh)]
        # mesh -> material: the geometry's BinMesh list {numIndices, material} (Midway's own files don't
        # keep meshes in material order: Jax's mesh 0 is material 4); bone palettes are per material
        self.mesh_mat = binmesh_materials(it, [r[2] for r in recs]) or list(range(nmesh))
        for i, (mv, cnt, ni, off, _, _) in enumerate(recs):
            strip = list(struct.unpack_from("<%dH" % ni, it, base + off))
            mat = self.mesh_mat[i]
            g.meshes.append((mat, strip))
            pl = pal[mat] if mat < len(pal) else [0]
            for vi in range(mv, mv + cnt):
                v = V[vi]
                w = list(v[3:6])
                b = [pl[min(x // 3, len(pl) - 1)] if pl else 0 for x in v[6:9]]
                g.bidx[vi] = (b[0], b[1], b[2], 0)
                g.bw[vi] = (w[0], w[1], w[2], 0.0)
        for vi in range(nv):                    # vertices no mesh uses
            if g.bidx[vi] is None:
                g.bidx[vi], g.bw[vi] = (0, 0, 0, 0), (1.0, 0.0, 0.0, 0.0)
        g.nv = nv
        g.strip = True
        g.nbones, g.maxw = T.nbones, 3
        # the skin can list more bones than the hierarchy has (importers keep the template's count);
        # vertices only use the first len(nodes)
        g.invmat = [struct.unpack_from("<16f", m) for m in T.invmat[:max(len(self.nodes), 1)]]
        g.used = list(range(T.nbones))
        g.skin_is_node_index = True
        g.skinned = True
        g.keep_materials = True
        g.mats = T.mats
        self.geo = g
        self.textures = texture_items(sec)

    def bind_world(self):
        """{HAnim id: (R rows, P)} bind-pose world transform of every skin bone, from the inverse bind
        matrices (the FrameList holds a pose, not the bind pose)"""
        out = {}
        for k, (nid, idx, fl) in enumerate(self.nodes):
            m = self.geo.invmat[k]
            r = (m[0], m[1], m[2], m[4], m[5], m[6], m[8], m[9], m[10])
            t = (m[12], m[13], m[14])
            # inverse of a rigid RW matrix: R^T, -t R^T
            R = (r[0], r[3], r[6], r[1], r[4], r[7], r[2], r[5], r[8])
            P = tuple(-(t[0] * R[j] + t[1] * R[3 + j] + t[2] * R[6 + j]) for j in range(3))
            out[nid & 0xFFFF] = (R, P)
        return out

    def triangles(self, mesh):
        """triangles of mesh number `mesh` (degenerates removed, winding as the game draws them);
        geo.meshes holds (material, strip)"""
        return mkd_model.strip_tris(self.geo.meshes[mesh][1])
