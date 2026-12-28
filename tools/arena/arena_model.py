#!/usr/bin/env python3
"""Read a Deception arena pack (stock .ssf or a mod's) into a plain scene.

Arena pack, section 0 (nested ' CES' items):
  type 6  <X>_COL          collision: u32 nvol, then per volume {u32 nquads, u32 id, nquads x {u32 4, 4 x xyz f32}}
                           id 0x1F = ring wall, 1 / 2 = floor areas, others = special walls for the stage's callback
  type 4  BACKGROUND, ...  RenderWare clumps with native ("Xbox") geometry; item starts with u32 first, u32 last
                           type-3 texture index of the item
  type 3  <X>_nnn          textures (P8 + mips); materials name them by their internal name
  type 2                   sprites for particles
Native geometry (one per RW Geometry, after its MaterialList + Extension): u32 5, u32 size, {u16 serial, u16 nmesh,
prim 6 = strips, nv, stride, vb ptr, alpha, begin, end}, nmesh x {min vertex, count, nidx, index offset, 0, 0}; the
u16 strips lie at (native + offset - 0x14); the vertex buffer at the next 0x80 boundary after the native data.
Vertex layouts: stride 68 = pos f3, BGRA, uv0, uv1, tangent/binormal/normal f3 (normal at 56); else pos f3, then
NORMPACKED3 normal if format & 0x10, BGRA colour if format & 8, then one f2 per uv set.
The BinMesh extension {numIndices, material} gives each native mesh its material.

  arena_model.py <arena.ssf> [--sum]
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", d) for d in ("mkda", "ssf", "editor")]
import add_special  # noqa: E402
import ces          # noqa: E402
import mkda_rw      # noqa: E402
import mkda_tex     # noqa: E402


def unpack_n3(p):
    return (((p << 21) & 0xFFFFFFFF) - (1 << 32 if (p << 21) & 0x80000000 else 0)) / (1 << 21) / 1023.0, \
        (((p << 10) & 0xFFFFFFFF) - (1 << 32 if (p << 10) & 0x80000000 else 0)) / (1 << 21) / 1023.0, \
        (p - (1 << 32) if p & 0x80000000 else p) / (1 << 22) / 511.0


class Geo:
    """one native geometry: per-vertex lists + meshes [(material index, u16 strip)]"""
    prim = 6
    fmt = nv = stride = 0
    raw = b""                   # the whole Geometry chunk (header included): kept for unchanged parts


class Model:
    """frames [(R 9, P 3, parent, flags)], geos [Geo], atoms [{frame, geo, flags, part, render, matfx}]"""


def _hdr(b, o):
    return struct.unpack_from("<3I", b, o)


def _texname(raw):
    for t, o, s, v in mkda_rw.chunks(raw, 12, len(raw)):
        if t == 6:
            strs = [c for c in mkda_rw.chunks(raw, o, o + s) if c[0] == 2]
            names = [raw[c[1]:c[1] + c[2]].split(b"\0")[0].decode("latin1") for c in strs]
            return (names + [""])[0], (names + ["", ""])[1]
    return "", ""


def read_geometry(item, go, gsz):
    g = Geo()
    t, ssz, _ = _hdr(item, go)
    h = go + 12
    g.fmt, g.ntri, nv, nmorph = struct.unpack_from("<4I", item, h)
    g.sphere = struct.unpack_from("<4f", item, h + 16)
    p = h + 16 + 24 * nmorph
    mats, native = None, None
    while p + 12 <= len(item):
        ct, cs, cv = _hdr(item, p)
        if ct == 8:
            mats = mkda_rw.parse_material_list(item, p + 12, cs)
        elif ct == 1 and struct.unpack_from("<I", item, p + 12)[0] == 5:
            native = p + 12
            break
        elif ct != 3:
            break
        p += 12 + cs
    if native is None:
        raise ValueError("geometry without native mesh")
    g.mats = [{"tex": _texname(m["raw"])[0], "mask": _texname(m["raw"])[1], "color": m["color"], "raw": m["raw"]}
              for m in mats or []]
    size = struct.unpack_from("<I", item, native + 4)[0]
    serial, nmesh = struct.unpack_from("<2H", item, native + 8)
    g.prim, g.nv, g.stride, _, g.alpha = struct.unpack_from("<5I", item, native + 12)
    if g.prim not in (5, 6):            # 5 = triangle list, 6 = strips
        raise ValueError("primitive type %d" % g.prim)
    recs = [struct.unpack_from("<6I", item, native + 0x28 + 24 * i) for i in range(nmesh)]
    strips = [list(struct.unpack_from("<%dH" % r[2], item, native + r[3] - 0x14)) for r in recs]
    mi = None
    try:
        import mkd_geo
        mi = mkd_geo.binmesh_materials(item[go:native], [r[2] for r in recs])
    except Exception:
        mi = None
    if mi is None:
        mi = list(range(nmesh)) if nmesh == len(g.mats) else [0] * nmesh
    g.meshes = list(zip(mi, strips))         # strips, or triangle lists when g.prim == 5
    end = native + 4 + size
    vb = end + (-end) % 0x80
    g.head = item[go - 12:end]                  # Geometry chunk up to the end of the native data
    g.vb = item[vb:vb + g.nv * g.stride]        # vertex buffer (lies on the next 0x80 boundary of the item)
    g.raw = g.head + g.vb
    g.end = vb + g.nv * g.stride + (0x7F - (-end) % 0x80)
    s = g.stride
    fmt = g.fmt
    g.pos, g.nrm, g.col, g.uv0, g.uv1 = [], [], [], [], []
    for i in range(g.nv):
        o = vb + s * i
        g.pos.append(struct.unpack_from("<3f", item, o))
        if s == 68:
            c = item[o + 12:o + 16]
            g.col.append((c[2], c[1], c[0], c[3]))
            g.uv0.append(struct.unpack_from("<2f", item, o + 16))
            g.uv1.append(struct.unpack_from("<2f", item, o + 24))
            g.nrm.append(struct.unpack_from("<3f", item, o + 56))
            continue
        q = o + 12
        if fmt & 0x10:
            g.nrm.append(unpack_n3(struct.unpack_from("<I", item, q)[0]))
            q += 4
        if fmt & 8:
            c = item[q:q + 4]
            g.col.append((c[2], c[1], c[0], c[3]))
            q += 4
        nuv = (s - (q - o)) // 8
        if nuv >= 1:
            g.uv0.append(struct.unpack_from("<2f", item, q))
        if nuv >= 2:
            g.uv1.append(struct.unpack_from("<2f", item, q + 8))
    return g


def read_model(item):
    """item = a type-4 model item (8-byte header, then the clump)"""
    m = Model()
    m.tex_range = struct.unpack_from("<2I", item, 0)
    ct, cs, cv = _hdr(item, 8)
    assert ct == 0x10, "not a clump"
    cl = mkda_rw.chunks(item, 20, 20 + cs)
    m.frames, m.geos, m.atoms = [], [], []
    for t, o, s, v in cl:
        if t == 0x0E:
            st = mkda_rw.chunks(item, o, o + s)[0]
            n = struct.unpack_from("<I", item, st[1])[0]
            for i in range(n):
                w = struct.unpack_from("<12fiI", item, st[1] + 4 + 56 * i)
                m.frames.append((w[0:9], w[9:12], w[12], w[13]))
        elif t == 0x1A:
            for gt, go, gs, gv in mkda_rw.chunks(item, o, o + s):
                if gt == 0x0F:
                    m.geos.append(read_geometry(item, go, gs))
        elif t == 0x14:
            sub = mkda_rw.chunks(item, o, o + s)
            fr, gi, fl, _ = struct.unpack_from("<4I", item, sub[0][1])
            a = {"frame": fr, "geo": gi, "flags": fl, "part": 0, "render": 0x206, "matfx": False, "raw": item[o - 12:o + s]}
            for et, eo, es, ev in mkda_rw.chunks(item, sub[-1][1], o + s) if sub[-1][0] == 3 else ():
                if et == 0x895302:
                    w = struct.unpack_from("<4I", item, eo)
                    a["part"], a["render"] = w[1], w[3]
                elif et == 0x120:
                    a["matfx"] = True
            m.atoms.append(a)
    return m


def triangles(g):
    """[(a, b, c)] of every mesh, degenerate ones dropped: [(material, [tris])]"""
    out = []
    for mi, s in g.meshes:
        t = []
        if g.prim == 5:
            t = [tuple(s[i:i + 3]) for i in range(0, len(s) - 2, 3)]
        else:
            for i in range(len(s) - 2):
                a, b, c = s[i], s[i + 1], s[i + 2]
                t.append((a, b, c) if i % 2 == 0 else (b, a, c))
        out.append((mi, [x for x in t if len(set(x)) == 3]))
    return out


def world(frames):
    """world (R, P) of every frame (RW row vectors)"""
    W = []
    for R, P, parent, *_f in frames:
        if parent < 0 or parent >= len(W):
            W.append((tuple(R), tuple(P)))
            continue
        r, p = W[parent]
        wp = tuple(P[0] * r[j] + P[1] * r[3 + j] + P[2] * r[6 + j] + p[j] for j in range(3))
        wr = tuple(sum(R[3 * a + k] * r[3 * k + b] for k in range(3)) for a in range(3) for b in range(3))
        W.append((wr, wp))
    return W


def read_collision(b):
    """[(id, [quad = 4 x (x, y, z)])]"""
    n = struct.unpack_from("<I", b, 0)[0]
    o, out = 4, []
    for _ in range(n):
        nq, vid = struct.unpack_from("<2I", b, o)
        o += 8
        quads = []
        for _ in range(nq):
            k = struct.unpack_from("<I", b, o)[0]
            pts = struct.unpack_from("<%df" % (3 * k), b, o + 4)
            quads.append([pts[3 * i:3 * i + 3] for i in range(k)])
            o += 4 + 12 * k
        out.append((vid, quads))
    return out


def write_collision(vols):
    out = struct.pack("<I", len(vols))
    for vid, quads in vols:
        out += struct.pack("<2I", len(quads), vid)
        for q in quads:
            out += struct.pack("<I", len(q)) + b"".join(struct.pack("<3f", *p) for p in q)
    return out


class Arena:
    """sections, items of section 0 [(type, name, bytes)], models {name: Model}, collision, textures"""
    def __init__(self, path):
        self.path = path
        self.data = open(path, "rb").read()
        self.sections = ces.top_chunks(self.data)
        self.items = add_special.sec_items(self.sections[0][1])
        self.models, self.collision, self.col_name = {}, [], None
        self.textures = {}          # internal name -> item
        for t, n, b in self.items:
            if self.col_name is None and (t == 6 or (t == 4 and n.upper().endswith("_COL"))):
                # Deadly Alliance packs made by da_arena.py keep it as type 4; the game finds it by name
                self.col_name, self.collision, self.col_type = n, read_collision(b), t
            elif t == 4:
                try:
                    self.models[n] = read_model(b)
                except Exception as e:      # noqa: BLE001
                    self.models[n] = e
            elif t in (2, 3) and mkda_tex.is_texture(b):
                self.textures.setdefault(b[1:1 + b[0]].split(b"\0")[0].decode("latin1"), b)


def texture_rgba(item):
    d = mkda_tex.decode_mkd(item)
    P = d["palette"]
    lut = [bytes((P[4 * i + 2], P[4 * i + 1], P[4 * i], P[4 * i + 3])) for i in range(256)]
    return d["w"], d["h"], b"".join(lut[i] for i in d["pixels"])


if __name__ == "__main__":
    a = Arena(sys.argv[1])
    print("%s: %d sections, %d items, collision %s %s" % (
        os.path.basename(a.path), len(a.sections), len(a.items), a.col_name,
        [(hex(v), len(q)) for v, q in a.collision]))
    for n, m in a.models.items():
        if isinstance(m, Exception):
            print("  %s: ERROR %s" % (n, m))
            continue
        print("  %s: %d frames, %d geos, %d atoms, %d verts, strides %s, parts %s" % (
            n, len(m.frames), len(m.geos), len(m.atoms), sum(g.nv for g in m.geos),
            sorted({g.stride for g in m.geos}), len({a["part"] & 0xFFF for a in m.atoms})))
