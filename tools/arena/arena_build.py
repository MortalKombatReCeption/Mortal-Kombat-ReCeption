#!/usr/bin/env python3
"""glTF (.glb) scene -> arena pack (.ssf), the way back of arena_gltf.py.

  arena_build.py <scene.glb> <out.ssf> [--source <arena.ssf>] [--art <orig/mkd/art>]

--source = the pack the scene was exported from (default: the scene's own "source" extra, looked up in --art).
Its other sections (script module, animations, weapon style) are kept; section 0 is rebuilt:
  - collision from the nodes named COL_<id hex>_* (triangle pairs merged back into quads),
  - every model (BACKGROUND, and PROP_<NAME> groups) from the part nodes: a part whose mesh, extras "keep" and
    place are unchanged keeps its original native geometry and frame byte for byte; everything else is built
    anew as native geometry, stride 28 (pos, normal, colour, uv) or 36 (two uv sets), u16 strips,
  - textures: the pack's own by name; pictures of new materials are converted (power of two, at most 256).
A scene without a source uses Deception's Katakombs pack as the template (its module; its first material).
"""
import argparse
import io
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "editor"), os.path.join(HERE, "..", "mkda"),
                os.path.join(HERE, "..", "gc")]
import arena_model as am   # noqa: E402
import arena_gltf          # noqa: E402
import da_arena            # noqa: E402
import mkd_model           # noqa: E402
import mkda_rw             # noqa: E402
from gltf_io import _read_accessor, read_glb   # noqa: E402
from mkd_model import VER, _normpacked3, chunk, join_strips, padbytes, r16   # noqa: E402

ID = (1, 0, 0, 0, 1, 0, 0, 0, 1)
MARKERS = ("COL_", "TRAP_", "SPAWN_")       # not drawn: collision, trap zones, start points


# ------------------------------------------------------------------ glTF scene
def _node_local(n):
    if "matrix" in n:
        m = n["matrix"]
        return (m[0], m[1], m[2], m[4], m[5], m[6], m[8], m[9], m[10]), (m[12], m[13], m[14])
    x, y, z, w = n.get("rotation", (0, 0, 0, 1))
    s = n.get("scale", (1, 1, 1))
    t = n.get("translation", (0, 0, 0))
    # column-vector rotation matrix M; RW row-vector R = M^T, each row scaled by its axis scale
    M = (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
         2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
         2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y))
    R = tuple(M[3 * c + r] * s[r] for r in range(3) for c in range(3))
    return R, tuple(t)


def _mul(a, b):
    """RW row-vector product: a then b"""
    (r, p), (R, P) = a, b
    wp = tuple(p[0] * R[j] + p[1] * R[3 + j] + p[2] * R[6 + j] + P[j] for j in range(3))
    wr = tuple(sum(r[3 * i + k] * R[3 * k + j] for k in range(3)) for i in range(3) for j in range(3))
    return wr, wp


def _inv(m):
    """inverse of an RW matrix with possible scale"""
    R, P = m
    a, b, c, d, e, f, g, h, i = R
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    inv = ((e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det,
           (f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det,
           (d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det)
    return inv, tuple(-(P[0] * inv[j] + P[1] * inv[3 + j] + P[2] * inv[6 + j]) for j in range(3))


def _xf(p, m):
    R, P = m
    if R == ID and P == (0, 0, 0):
        return tuple(p)
    return (p[0] * R[0] + p[1] * R[3] + p[2] * R[6] + P[0], p[0] * R[1] + p[1] * R[4] + p[2] * R[7] + P[1],
            p[0] * R[2] + p[1] * R[5] + p[2] * R[8] + P[2])


def _close(a, b, eps=1e-4):
    return all(abs(x - y) <= eps * max(1.0, abs(y)) for x, y in zip(a[0] + a[1], b[0] + b[1]))


class Scene:
    def __init__(self, path):
        self.doc, self.bin = read_glb(path)
        d = self.doc
        self.world = {}
        parent = {}
        for i, n in enumerate(d.get("nodes", [])):
            for c in n.get("children", []):
                parent[c] = i

        def w(i):
            if i not in self.world:
                loc = _node_local(d["nodes"][i])
                self.world[i] = _mul(loc, w(parent[i])) if i in parent else loc
            return self.world[i]
        for i in range(len(d.get("nodes", []))):
            w(i)
        self.parent = parent
        ex = (d.get("scenes") or [{}])[d.get("scene", 0)].get("extras", {}).get("mkd", {})
        self.source = ex.get("source")

    def extras(self, i):
        e = self.doc["nodes"][i].get("extras", {})
        m = e.get("mkd", {})
        if isinstance(m, str):      # Blender writes a property group it can't keep as a dict as its repr
            import ast
            try:
                m = ast.literal_eval(m)
            except (ValueError, SyntaxError):
                m = {}
        if not m:
            m = {k[4:]: v for k, v in e.items() if k.startswith("mkd_")}
        return m

    def group(self, i):
        """model name of a node: its own extras, or a PROP_<NAME> ancestor, else BACKGROUND"""
        m = self.extras(i).get("model")
        if m:
            return m
        j = i
        while j in self.parent:
            j = self.parent[j]
            nm = self.doc["nodes"][j].get("name", "")
            if nm.startswith("PROP_"):
                return nm[5:]
        return "BACKGROUND"

    def prims(self, mi):
        """[(material index, pos, nrm, col, uv0, uv1, tris)] of a mesh"""
        out = []
        for p in self.doc["meshes"][mi]["primitives"]:
            if p.get("mode", 4) != 4:
                continue
            a = p["attributes"]
            pos = _read_accessor(self.doc, self.bin, a["POSITION"])
            get = lambda k: _read_accessor(self.doc, self.bin, a[k]) if k in a else None
            col = get("COLOR_0")
            if col and len(col[0]) == 3:
                col = [c + (1.0,) for c in col]
            idx = _read_accessor(self.doc, self.bin, p["indices"]) if "indices" in p else list(range(len(pos)))
            tris = [tuple(idx[k:k + 3]) for k in range(0, len(idx) - 2, 3)]
            out.append((p.get("material"), pos, get("NORMAL"), col, get("TEXCOORD_0"), get("TEXCOORD_1"), tris,
                        a["POSITION"]))
        return out

    def image(self, mat_index):
        """(texture name, (w, h, RGBA) or None) of a glTF material"""
        if mat_index is None:
            return None, None
        m = self.doc["materials"][mat_index]
        name = (m.get("extras", {}).get("mkd", {}) or {}).get("texture") or m.get("extras", {}).get("mkd_texture")
        t = m.get("pbrMetallicRoughness", {}).get("baseColorTexture")
        img = None
        if t is not None:
            tex = self.doc["textures"][t["index"]]
            im = self.doc["images"][tex["source"]]
            name = name or im.get("name") or m.get("name")
            if "bufferView" in im:
                v = self.doc["bufferViews"][im["bufferView"]]
                raw = self.bin[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]
                from PIL import Image
                img = Image.open(io.BytesIO(raw)).convert("RGBA")
        elif not name:
            return None, None
        return name, img


# ------------------------------------------------------------------ native geometry
def signature(tris_pos):
    """compare meshes regardless of how Blender split or reordered the vertices"""
    n = len(tris_pos)
    s = [0.0] * 9
    for t in tris_pos:
        for k in range(9):
            s[k] += t[k]
    return n, tuple(round(v / max(n, 1), 3) for v in s)


def geo_signature(g):
    tp = []
    for mi, tris in am.triangles(g):
        for t in tris:
            p = [g.pos[i] for i in t]
            uv = [g.uv0[i] if g.uv0 else (0.0, 0.0) for i in t]
            tp.append((sum(q[0] for q in p), sum(q[1] for q in p), sum(q[2] for q in p),
                       sum(q[0] for q in uv), sum(q[1] for q in uv), 0, 0, 0, 0))
    return signature(tp)


def mkda_rw_chunks(raw):
    """children of a material chunk and of its extensions"""
    out = []
    for t, o, s, v in mkda_rw.chunks(raw, 12, len(raw)):
        out.append((t, o, s, v))
        if t == 3:
            out += mkda_rw.chunks(raw, o, o + s)
    return out


def native_geometry(G, serial, at):
    """G: dict pos/nrm/col(RGBA 0-255)/uv0/uv1/meshes [(mat index, [tris])]/mats [raw]; at = offset in the item"""
    nv = len(G["pos"])
    assert nv < 65536
    mats = G["mats"]
    mlist = chunk(8, chunk(1, struct.pack("<I", len(mats)) + b"\xff" * (4 * len(mats))) + b"".join(mats))
    meshes = [(mi, join_strips([list(t) for t in tris])) for mi, tris in G["meshes"] if tris]
    n = len(meshes)
    ext = chunk(3, chunk(0x50E, struct.pack("<3I", 1, n, sum(len(s) for _, s in meshes)) +
                         b"".join(struct.pack("<2I", len(s), mi) for mi, s in meshes)))
    two = G["uv1"] is not None
    stride = 36 if two else 28
    vb = bytearray()
    for i in range(nv):
        r, g, b, a = G["col"][i]
        vb += struct.pack("<3fI4B2f", *G["pos"][i], _normpacked3(G["nrm"][i]), b, g, r, a, *G["uv0"][i])
        if two:
            vb += struct.pack("<2f", *G["uv1"][i])
    alpha = int(any(c[3] < 255 for c in G["col"]))
    fmt = 0x01000000 | (0x20000 if two else 0x10000) | (0x80 if two else 0x04) | 0x01 | 0x02 | 0x08 | 0x10 | 0x20 | 0x40
    if alpha:
        fmt &= ~0x20
    xs = [p[0] for p in G["pos"]]
    ys = [p[1] for p in G["pos"]]
    zs = [p[2] for p in G["pos"]]
    c = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2)
    rad = max(math.dist(c, p) for p in G["pos"]) if nv else 0.0
    head = struct.pack("<4I4f2I", fmt, sum(len(s) - 2 for _, s in meshes), nv, 1, *c, rad, 0, 0)
    hdr_end = 0x28 + 24 * n
    off = r16(hdr_end + 0x14)
    recs, idx = b"", bytearray()
    last = off
    for mi, s in meshes:
        idx += b"\0" * (off - 0x14 - hdr_end - len(idx))
        recs += struct.pack("<6I", min(s), max(s) - min(s) + 1, len(s), off, 0, 0)
        idx += struct.pack("<%dH" % len(s), *s)
        last = off + 2 * len(s)
        off = r16(last)
    size = r16(last) - 0x14 + (8 if n % 2 == 0 else 0)
    data_end = 4 + size
    idx += b"\0" * (data_end - hdr_end - len(idx))
    nat = struct.pack("<2I", 5, size) + struct.pack("<HH6I", serial, n, 6, nv, stride, 0, alpha, 0x6600BC) + \
        struct.pack("<I", 0x6600BC + 24 * n) + recs + idx[:data_end - hdr_end]
    pos = at + 12 + 12 + len(head) + len(mlist) + len(ext) + 12 + len(nat)
    pd = (-pos) % 0x80
    body = head + mlist + ext + chunk(1, nat + padbytes(pd) + bytes(vb) + padbytes(0x7F - pd))
    return chunk(0x0F, chunk(1, body))


def split_geo(G, limit=60000):
    """pieces of at most `limit` vertices, whole triangles each"""
    out, cur = [], None
    for mi, tris in G["meshes"]:
        for t in tris:
            if cur is None or len(cur["map"]) + 3 > limit:
                cur = {"pos": [], "nrm": [], "col": [], "uv0": [], "uv1": [] if G["uv1"] is not None else None,
                       "meshes": [], "mats": G["mats"], "map": {}}
                out.append(cur)
            if not cur["meshes"] or cur["meshes"][-1][0] != mi:
                cur["meshes"].append((mi, []))
            nt = []
            for v in t:
                if v not in cur["map"]:
                    cur["map"][v] = len(cur["pos"])
                    for k in ("pos", "nrm", "col", "uv0"):
                        cur[k].append(G[k][v])
                    if cur["uv1"] is not None:
                        cur["uv1"].append(G["uv1"][v])
                nt.append(cur["map"][v])
            cur["meshes"][-1][1].append(tuple(nt))
    return out


def kept_geometry(g, at):
    """the original geometry, its vertex buffer moved to the 0x80 boundary that follows at its new place"""
    head = bytearray(g.head)
    pos = at + len(head)
    pd = (-pos) % 0x80
    out = head + padbytes(pd) + g.vb + padbytes(0x7F - pd)
    struct.pack_into("<I", out, 4, len(out) - 12)
    return bytes(out)


def model_item(parts, tex_range, base_frames=None):
    """parts: [{frame: (R, P) world | int (index in base_frames), geo: bytes-builder, atom: dict}]"""
    frames = [(ID, (0.0, 0.0, 0.0), -1, 3)] if not base_frames else list(base_frames)
    root = (frames[0][0], frames[0][1])
    if tex_range[1] < tex_range[0]:
        raise ValueError("a model of the arena has no textures: give it at least one picture")
    out = bytearray(struct.pack("<2I", *tex_range)) + b"\0" * 12
    fidx = []
    for p in parts:
        if isinstance(p["frame"], int):
            fidx.append(p["frame"])
            continue
        loc = _mul(p["frame"], _inv(root)) if base_frames else p["frame"]
        frames.append((loc[0], loc[1], 0, 3))
        fidx.append(len(frames) - 1)
    out += chunk(1, struct.pack("<3I", len(parts), 0, 0))
    fl = struct.pack("<I", len(frames)) + b"".join(struct.pack("<12fiI", *R, *P, par, fl) for R, P, par, fl in frames)
    out += chunk(0x0E, chunk(1, fl) + chunk(3, b"") * len(frames))
    gl_at = len(out)
    out += b"\0" * 12 + chunk(1, struct.pack("<I", len(parts)))
    for k, p in enumerate(parts):
        out += p["geo"](0x40 + k, len(out))
    struct.pack_into("<3I", out, gl_at, 0x1A, len(out) - gl_at - 12, VER)
    for k, p in enumerate(parts):
        a = p["atom"]
        e = (chunk(0x120, struct.pack("<I", 1)) if a.get("matfx") else b"") + \
            chunk(0x895302, struct.pack("<4I", 3, a["part"] & 0xFFFFFFFF, 0, a.get("render", 0x206)))
        out += chunk(0x14, chunk(1, struct.pack("<4I", fidx[k], k, a.get("flags", 5), 0)) + chunk(3, e))
    out += chunk(3, b"")
    struct.pack_into("<3I", out, 8, 0x10, len(out) - 20, VER)
    out += padbytes((-len(out)) % 0x80)
    return bytes(out)


# ------------------------------------------------------------------ collision
def quads_from_tris(pts, tris):
    """merge triangles sharing an edge (a, c) as (a, b, c) + (a, c, d) back into quads (a, b, c, d)"""
    left = list(tris)
    out = []
    while left:
        a, b, c = left.pop(0)
        hit = None
        for k, (x, y, z) in enumerate(left):
            for t in ((x, y, z), (y, z, x), (z, x, y)):
                if t[0] == a and t[1] == c:             # (a, c, d)
                    hit = (k, t[2])
                    break
            if hit:
                break
        if hit:
            left.pop(hit[0])
            out.append([pts[a], pts[b], pts[c], pts[hit[1]]])
        else:
            out.append([pts[a], pts[b], pts[c], pts[c]])
    return out


def weld(pos, tris, eps=1e-5):
    key, out, remap = {}, [], []
    for p in pos:
        k = tuple(round(v / eps) for v in p)
        if k not in key:
            key[k] = len(out)
            out.append(p)
        remap.append(key[k])
    return out, [tuple(remap[i] for i in t) for t in tris]


def part_ops(flags_of):
    """part flags (node extras) -> (scroll rows, no-depth-write part ids, other startup-script calls)
    scroll = [u, v, u2, v2] per tick (native 774); nozwrite (780); billboard (776, turns to the camera);
    layer = drawing layer, 0 first (987); hidden (792); spin (825); pulse (782); fire = animated flames (785)"""
    scroll, thin, ops = [], [], []
    for pid, e in sorted(flags_of.items()):
        sc = e.get("scroll")
        if sc and any(float(v) for v in sc):
            sc = [float(v) for v in list(sc) + [0, 0, 0, 0]][:4]
            scroll.append((pid, *sc))
        if e.get("nozwrite"):
            thin.append(pid)
        if e.get("billboard"):
            ops.append((776, pid))
        if e.get("layer") not in (None, "", -1):
            ops.append((987, pid, int(e["layer"])))
        if e.get("hidden"):
            ops.append((792, pid))
        if e.get("spin") and any(float(v) for v in e["spin"]):     # (x, y, z) radians per tick (825)
            ops.append((825, pid, *[float(v) for v in e["spin"]]))
        if e.get("pulse"):                                       # (ticks, scale, ticks, scale): glow (782)
            a, b, c, d_ = e["pulse"]
            ops.append((782, pid, int(a), float(b), int(c), float(d_)))
        if e.get("fire"):                                        # (texture, speed, type): animated flames (785)
            t, sp, ty = e["fire"]
            ops.append((785, pid, str(t), float(sp), 0, int(ty)))
    return scroll, thin, ops


# ------------------------------------------------------------------ build
def build(glb, out, source=None, art=None, log=print, rebuild=False, char_lights=None):
    """char_lights: the fighters' light list of a new arena's module (arena_extras.light_words), None = Katakombs'"""
    sc = Scene(glb)
    art = art or os.path.join(HERE, "..", "..", "orig", "mkd", "art")
    if not source and sc.source and os.path.exists(os.path.join(art, sc.source)):
        source = os.path.join(art, sc.source)
    tmpl_path = source or os.path.join(art, "katakombs.ssf")
    A = am.Arena(tmpl_path)
    new_arena = not source
    d = sc.doc

    # texture items: the pack's own (in their order), new ones made from the scene's pictures
    type3 = [(n, b) for t, n, b in A.items if t == 3]
    tex_of_item = {}
    for n, b in type3:
        tex_of_item[n] = b[1:1 + b[0]].split(b"\0")[0].decode("latin1")
    known = {v.lower(): k for k, v in tex_of_item.items()}
    if new_arena:
        type3, known = [], {}
    tmpl_tex = next(b for t, n, b in A.items if t == 3)
    tmpl_mat = None
    bgm = A.models.get("BACKGROUND")
    for g in bgm.geos if not isinstance(bgm, Exception) else ():
        for m in g.mats:
            if m["tex"] and not m["mask"] and g.stride == 28 and not any(t == 0x120 for t, o, s_, v in mkda_rw_chunks(m["raw"])):
                tmpl_mat = m["raw"]
                break
        if tmpl_mat:
            break
    new_tex = []                    # (item name, internal name, item bytes)
    by_picture = {}
    stem = (os.path.splitext(os.path.basename(out))[0]).upper()

    def texture_for(name, img):
        if not name:
            return ""
        if name.lower() in known or any(nm.lower() == name.lower() for nm, _, _ in new_tex):
            return name
        if img is None:
            log("material texture %s: no picture in the scene and not in the pack" % name)
            return name
        key = (img.size, img.tobytes())
        if key in by_picture:              # the same picture under another material name
            return by_picture[key]
        w, h = img.size
        p2 = lambda v: max(8, min(256, 1 << max(0, (v - 1).bit_length() - (0 if v & (v - 1) == 0 else 0))))
        nw, nh = p2(w), p2(h)
        if (nw, nh) != (w, h):
            img = img.resize((nw, nh))
        px = [[img.getpixel((x, y)) for x in range(nw)] for y in range(nh)]
        import gc_tex
        iname = name[:31]
        item = gc_tex.to_xbox_item(iname, nw, nh, px, tmpl_tex)
        new_tex.append(("%s_%03d" % (stem, len(type3) + len(new_tex)), iname, item))
        log("new texture %s (%dx%d)" % (iname, nw, nh))
        by_picture[key] = iname
        return iname

    mat_cache = {}

    # the pack's own materials by (texture, mask): a rebuilt part keeps its material's settings (texture
    # filtering, MK extension). Not those with a MatFX effect (bump / env map floors need their stride-68
    # vertices, which a rebuilt part doesn't have).
    own_mats = {}
    for mm in A.models.values():
        for g in (mm.geos if not isinstance(mm, Exception) else ()):
            for m in g.mats:
                if not any(t == 0x120 for t, o, s_, v in mkda_rw_chunks(m["raw"])):
                    own_mats.setdefault((m["tex"].lower(), m["mask"].lower(), m["color"]), m["raw"])

    def material(mi):
        if mi in mat_cache:
            return mat_cache[mi]
        name, img = sc.image(mi)
        tex = texture_for(name, img)
        mx = (d["materials"][mi].get("extras", {}).get("mkd") or {}) if mi is not None else {}
        col = (d["materials"][mi].get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1])
               if mi is not None else [1, 1, 1, 1])
        key = ((tex or "").lower(), str(mx.get("mask", "")).lower(),
               bytes(max(0, min(255, round(v * 255))) for v in col))
        if not new_arena and key in own_mats:
            mat_cache[mi] = own_mats[key]
            return mat_cache[mi]
        raw = bytearray(mkd_model.material_chunk(tmpl_mat, tex or "", mask=""))
        # material Struct: flags, colour, unused, textured
        st = raw.find(struct.pack("<I", 1), 12)
        struct.pack_into("<4B", raw, st + 16, *[max(0, min(255, round(v * 255))) for v in col])
        struct.pack_into("<I", raw, st + 24, 1 if tex else 0)
        mat_cache[mi] = bytes(raw)
        return mat_cache[mi]

    # part nodes per model
    groups = {}
    used_parts = set()
    for i, n in enumerate(d.get("nodes", [])):
        if "mesh" not in n or n.get("name", "").startswith(MARKERS) or {"trap", "spawn"} & set(sc.extras(i)):
            continue
        groups.setdefault(sc.group(i), []).append(i)
        e = sc.extras(i)
        if "part" in e:
            used_parts.add((int(e["part"], 0) if isinstance(e["part"], str) else int(e["part"])) & 0xFFF)
    free_part = [max(used_parts | {0xE00}) + 1]

    models = {}
    flags_of = {}
    stats = {"kept": 0, "built": 0, "pids": {}}
    for mname, nodes in groups.items():
        om = A.models.get(mname) if not new_arena else None
        om = None if isinstance(om, Exception) else om
        W = am.world(om.frames) if om else []
        parts = []
        for i in nodes:
            e = sc.extras(i)
            wm = sc.world[i]
            prims = sc.prims(d["nodes"][i]["mesh"])
            num = lambda v: int(v, 0) if isinstance(v, str) else int(v)
            atom = {"part": num(e.get("part", 0)), "render": int(e.get("render", 0x206)), "flags": int(e.get("flags", 5)),
                    "matfx": bool(e.get("matfx", False))}
            if e.get("removed"):
                # removed in the editor: a part of the source pack stays (its script may name it) but isn't drawn
                # (atomic flag 4 = render); a new one is left out
                if "geo" not in e:
                    continue
                atom["flags"] &= ~4
            if "part" not in e:
                atom["part"] = free_part[0]
                free_part[0] += 1
            flags_of[atom["part"] & 0xFFF] = e
            stats["pids"][d["nodes"][i].get("name", "")] = atom["part"] & 0xFFF
            og, same_frame = None, None
            if om and "geo" in e and int(e["geo"]) < len(om.geos):
                og = om.geos[int(e["geo"])]
                # still in its place: keep its frame (and with it the frame hierarchy the script may turn)
                same_frame = next((a["frame"] for a in om.atoms if a["geo"] == int(e["geo"]) and _close(W[a["frame"]], wm)), None)
                if e.get("keep") != arena_gltf.geo_hash(og):
                    og = None
            if og is not None and (not rebuild or str(e.get("geo")) in os.environ.get("MKD_ARENA_KEEP", "").split(",")):
                # same mesh? (in the part's own space)
                tp = []
                for mi, pos, nrm, col, uv0, uv1, tris, acc in prims:
                    for t in tris:
                        if len(set(t)) < 3:
                            continue
                        p = [pos[k] for k in t]
                        uv = [uv0[k] if uv0 else (0.0, 0.0) for k in t]
                        tp.append((sum(q[0] for q in p), sum(q[1] for q in p), sum(q[2] for q in p),
                                   sum(q[0] for q in uv), sum(q[1] for q in uv), 0, 0, 0, 0))
                if signature(tp) == geo_signature(og):
                    parts.append({"frame": same_frame if same_frame is not None else wm,
                                  "geo": (lambda g: lambda serial, at: kept_geometry(g, at))(og), "atom": atom})
                    stats["kept"] += 1
                    continue
            # new geometry, in the part's own space (the node matrix becomes its frame)
            G = {"pos": [], "nrm": [], "col": [], "uv0": [], "uv1": [], "meshes": [], "mats": []}
            # a stride-68 floor's second uv set belongs to its bump / reflection effect, which a rebuilt part loses
            any_uv1 = any(p[5] for p in prims) and int(e.get("stride", 0)) != 68
            mat_slot = {}
            bases = {}
            for mi, pos, nrm, col, uv0, uv1, tris, acc in prims:
                if acc in bases:            # primitives sharing one vertex set (one per material)
                    base = bases[acc]
                    if mi not in mat_slot:
                        mat_slot[mi] = len(G["mats"])
                        G["mats"].append(material(mi))
                    G["meshes"].append((mat_slot[mi], [tuple(base + k for k in t) for t in tris if len(set(t)) == 3]))
                    continue
                base = bases[acc] = len(G["pos"])
                G["pos"] += pos
                G["nrm"] += nrm or [(0.0, 1.0, 0.0)] * len(pos)
                G["col"] += [tuple(max(0, min(255, round(v * 255))) for v in c) for c in col] if col else [(255, 255, 255, 255)] * len(pos)
                if mi is not None and d["materials"][mi].get("alphaMode") == "BLEND":
                    # a see-through picture: the geometry's alpha flag (set by a vertex alpha below 255) turns
                    # blending on for the part
                    G["col"][-1] = G["col"][-1][:3] + (min(G["col"][-1][3], 254),)
                G["uv0"] += uv0 or [(0.0, 0.0)] * len(pos)
                if any_uv1:
                    G["uv1"] += uv1 or uv0 or [(0.0, 0.0)] * len(pos)
                if mi not in mat_slot:
                    mat_slot[mi] = len(G["mats"])
                    G["mats"].append(material(mi))
                G["meshes"].append((mat_slot[mi], [tuple(base + k for k in t) for t in tris if len(set(t)) == 3]))
            if not any_uv1:
                G["uv1"] = None
            if not G["pos"]:
                continue
            if len(G["pos"]) >= 65536:      # u16 indices: split into several parts of the same id
                log("part %s has %d vertices: split" % (d["nodes"][i].get("name"), len(G["pos"])))
                for H in split_geo(G):
                    parts.append({"frame": wm, "geo": (lambda H: lambda serial, at: native_geometry(H, serial, at))(H),
                                  "atom": dict(atom)})
                stats["built"] += 1
                continue
            atom["matfx"] = any(t == 0x120 for m in G["mats"] for t, o, s_, v in mkda_rw_chunks(m))
            if e.get("scroll") and any(float(v) for v in e["scroll"]):
                atom["matfx"] = True        # native 774's UV scroll is a MatFX effect
            if atom["render"] == 0x202:     # the bump-mapped floor pipeline needs stride-68 vertices
                atom["render"] = 0x206
            parts.append({"frame": same_frame if same_frame is not None else wm, "geo": (lambda G: lambda serial, at: native_geometry(G, serial, at))(G), "atom": atom})
            stats["built"] += 1
        models[mname] = (parts, om)

    # texture ranges: the pack's own order; new textures go right after BACKGROUND's
    orig_rng = {n: (A.models[n].tex_range if n in A.models and not isinstance(A.models[n], Exception) else None)
                for n in models}
    bg_last = orig_rng.get("BACKGROUND", (0, len(type3) - 1))[1] if not new_arena else -1
    ins = bg_last + 1
    nt = len(new_tex)
    type3_new = type3[:ins] + [(nm, b) for nm, _, b in new_tex] + type3[ins:]
    ents = []
    vols = []
    for i, n in enumerate(d.get("nodes", [])):
        nm = n.get("name", "")
        if not nm.startswith("COL_") or "mesh" not in n:
            continue
        e = sc.extras(i)
        try:
            vid = int(e.get("collision", int(nm.split("_")[1], 16)))
        except ValueError:
            log("collision node %s: no id, skipped" % nm)
            continue
        pts, tris = [], []
        for mi, pos, *_x, t, _acc in sc.prims(n["mesh"]):
            base = len(pts)
            pts += [_xf(p, sc.world[i]) for p in pos]
            tris += [tuple(base + k for k in x) for x in t]
        pts, tris = weld(pts, tris)
        vols.append((int(e.get("order", 1 << 30)), vid, quads_from_tris(pts, tris)))
    vols.sort(key=lambda v: v[0])
    col_name = A.col_name if not new_arena else stem + "_COL"
    if not vols:
        log("no collision in the scene: a ring of radius 9 is used")
        r = 9 / math.cos(math.pi / 24)
        vols = [(0, 0x1F, am.read_collision(da_arena.ring(
            [(r * math.cos(math.pi * i / 12), r * math.sin(math.pi * i / 12)) for i in range(24)], -3.0, 10.0))[0][1])]
    col = am.write_collision([(vid, q) for _, vid, q in vols])
    seen_models = set()
    for t, n, b in (A.items if not new_arena else [(6, col_name, b""), (4, "BACKGROUND", b"")]):
        if n == col_name and t in (4, 6):
            ents.append((t, n, col))
        elif t == 4 and n in models:
            parts, om = models[n]
            rng = orig_rng.get(n) or (0, max(len(type3_new) - 1, 0))
            if n == "BACKGROUND":
                rng = (rng[0] if not new_arena else 0, (rng[1] if not new_arena else -1) + nt)
            elif rng[0] > bg_last:
                rng = (rng[0] + nt, rng[1] + nt)
            ents.append((4, n, model_item(parts, rng, om.frames if om else None)))
            seen_models.add(n)
        elif t == 4 and not new_arena:
            ents.append((t, n, b))      # a model the scene leaves out: kept (scripts may load it)
        elif t == 3:
            continue
        else:
            ents.append((t, n, b))
    for n in models:
        if n not in seen_models:
            # a new model (pick-up weapons): after the pack's last model, the game expects its items grouped by
            # type (models, sprites, textures); a model after the type-2 sprites crashed the stage load (SIGFPE)
            parts, om = models[n]
            at = max([k + 1 for k, e in enumerate(ents) if e[0] == 4] or [len(ents)])
            ents.insert(at, (4, n, model_item(parts, (0, max(len(type3_new) - 1, 0)))))
    ents += [(3, n, b) for n, b in type3_new]
    sec0 = da_arena.section(ents)
    data = open(tmpl_path, "rb").read()
    if new_arena:
        to, ts = struct.unpack_from("<2I", data, 0x30)
        scroll, thin, ops = part_ops(flags_of)
        row = {"scroll": scroll, "thin": thin, "near": 0.25, "far": 600.0, "cam": (0.7, 0.7853981, 1.5707963)}   # Katakombs camera
        mko = da_arena.module(data[to:to + ts], stem.lower() + ".sec", col_name, row, None, char_lights, stem.lower(), [], ops)
        res = da_arena.ssf(data, [(2, sec0), (2, mko)])
    else:
        if part_ops({k: v for k, v in flags_of.items() if not v.get("sky")}) != ([], [], []):
            log("part flags (scroll, no depth write, billboard, layer) of a stock arena's parts are not written yet: "
                "its own script module is kept")
        res = mkd_model.rebuild_ssf(data, {0: sec0})
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    open(out, "wb").write(res)
    log("%s: %d parts kept, %d built, %d new textures, %d collision volumes" % (
        os.path.basename(out), stats["kept"], stats["built"], nt, len(vols)))
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("glb")
    ap.add_argument("out")
    ap.add_argument("--source")
    ap.add_argument("--art")
    ap.add_argument("--rebuild", action="store_true", help="build every part anew (test of the writer)")
    a = ap.parse_args()
    build(a.glb, a.out, a.source, a.art, rebuild=a.rebuild)
