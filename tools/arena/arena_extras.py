#!/usr/bin/env python3
"""Lighting, moving parts and pick-up weapons of an arena project (the arena editor; docs/ARENA_EDITOR.md).

project.json
  "lighting": {"on": bool, "ambient": [r, g, b], "sun": [r, g, b], "elevation": deg, "direction": deg,
               "lamps": [{"x", "y", "z", "colour": [r, g, b], "radius": m}], "fighters": bool}
      Baked into the vertex colours of the project's own parts when the arena is built (parts kept from a
      Deception arena keep the lighting they have). "fighters": the fighters get the same light (new arenas:
      their light list in the arena's script module; copies of Deception arenas keep theirs).
  "pickups": [{"name": "PU_1", "weapon": "stock:<fighter>" | "file:<file in the project>", "axis": "+z",
               "length": m, "x": x, "z": z, "damage": 1.5, "hits": 8, "turn": [x, y, z deg]}]
      Each becomes a model of the arena's pack (grip at its origin, blade along +z) and a `pickup =` line.

Node extras (scene.glb, per part; set with the 3D view's Motion button or in Blender):
  "motion": {"spin": [x, y, z deg/s], "move": [x, y, z m], "move_s": s, "swing_axis": 0|1|2, "swing": deg,
             "swing_s": s, "pivot": "middle" | "bottom" | "top" | "origin", "group": name}
      -> `motion =` lines (src/recomp/arenamove.inc.c). Parts with the same group turn about one pivot.

  arena_extras.py bake <in.glb> <out.glb> <lighting json>     (test)
  arena_extras.py weapons <game>                              stock weapons that can be picked up
"""
import io
import json
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "editor"), os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]
from gltf_io import read_glb, write_glb   # noqa: E402

DEFAULT_LIGHTING = {"on": False, "ambient": [0.45, 0.45, 0.5], "sun": [0.75, 0.72, 0.65], "elevation": 45.0,
                    "direction": 160.0, "lamps": [], "fighters": True}
# Deception's fighters whose style weapon can lie in an arena: (shown name, pack, section, item); grip at the
# origin, blade along +z (as the game's weapon styles hold them). Baraka's blades are part of his arms: left out.
STOCK_WEAPONS = [
    ("Hookswords (Kabal)", "kabal.ssf", 3, 3), ("Mugai Ryu sword (Scorpion)", "scorpion.ssf", 2, 4),
    ("Kori Blade (Sub-Zero)", "subzero.ssf", 2, 6), ("Bojutsu staff (Jade)", "jade.ssf", 3, 2),
    ("Naginata (Hotaru)", "hotaru.ssf", 3, 5), ("Kriss (Ashrah)", "ashrah.ssf", 3, 3),
    ("Broadsword (Dairou)", "dairou.ssf", 2, 4), ("Knife (Kira)", "kira.ssf", 6, 2),
    ("Kali sticks (Kobra)", "kobra.ssf", 3, 2), ("Sword (Li Mei)", "limei.ssf", 3, 2),
    ("Kwan Do (Sindel)", "sindel.ssf", 3, 5), ("Tonfa (Tanya)", "tanya.ssf", 3, 2),
    ("Tomahawk (Nightwolf)", "nightwolf.ssf", 3, 3), ("Jo staff (Bo' Rai Cho)", "boraicho.ssf", 2, 4),
    ("Axe (Ermac)", "ermac.ssf", 2, 2),
]


def lighting_of(pr_data):
    L = dict(DEFAULT_LIGHTING)
    L.update(pr_data.get("lighting") or {})
    return L


def sun_vector(L):
    """unit vector from a surface towards the sun"""
    e, d = math.radians(float(L["elevation"])), math.radians(float(L["direction"]))
    return np.array([-math.sin(d) * math.cos(e), math.sin(e), -math.cos(d) * math.cos(e)])


def light_words(L):
    """the fighters' light list of an arena module (da_arena.module's `ch`): ambient, sun, a weaker fill from
    the other side. Directional lights hold x / y turns (radians) of the light's object: the light shines along
    its +z after the turns, so pitch = elevation, yaw = the sun's compass direction (0xDE7E0 -> object +0xD0)."""
    F = lambda v: struct.unpack("<I", struct.pack("<f", float(v)))[0]
    amb = [max(0.15, float(v)) for v in L["ambient"]]
    sun = [float(v) for v in L["sun"]]
    e, d = math.radians(float(L["elevation"])), math.radians(float(L["direction"]))
    fill = [0.35 * v for v in sun]
    return [(1, 0, 3, *[F(v) for v in amb], F(1.0)),
            (3, 0, 1, *[F(v) for v in sun], F(1.0), F(e), F(d), 0),
            (3, 0, 1, *[F(v) for v in fill], F(1.0), F(0.35), F(d + math.pi), 0)]


# ------------------------------------------------------------------ glb helpers
class _Out:
    def __init__(self, doc, binary):
        self.doc, self.out = doc, bytearray(binary)
        for k in ("meshes", "materials", "textures", "images", "accessors", "bufferViews", "nodes", "samplers"):
            doc.setdefault(k, [])

    def view(self, data, target=None):
        self.out.extend(b"\0" * ((-len(self.out)) % 4))
        v = {"buffer": 0, "byteOffset": len(self.out), "byteLength": len(data)}
        if target:
            v["target"] = target
        self.doc["bufferViews"].append(v)
        self.out.extend(data)
        return len(self.doc["bufferViews"]) - 1

    def acc(self, arr, ctype, typ, target=34962):
        a = np.ascontiguousarray(arr, np.float32 if ctype == 5126 else np.uint32)
        d = {"bufferView": self.view(a.tobytes(), target), "componentType": ctype, "count": int(a.shape[0]), "type": typ}
        if typ == "VEC3":
            d["min"], d["max"] = a.min(0).tolist(), a.max(0).tolist()
        self.doc["accessors"].append(d)
        return len(self.doc["accessors"]) - 1

    def save(self, path):
        self.doc["buffers"] = [{"byteLength": len(self.out)}]
        write_glb(path, self.doc, bytes(self.out))


def _read_acc(doc, binary, i):
    a = doc["accessors"][i]
    v = doc["bufferViews"][a["bufferView"]]
    n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    dt = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}[a["componentType"]]
    off = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = v.get("byteStride", 0)
    size = np.dtype(dt).itemsize * n
    if stride and stride != size:
        raw = np.frombuffer(binary, np.uint8, a["count"] * stride, off).reshape(a["count"], stride)[:, :size]
        x = np.frombuffer(raw.tobytes(), dt).reshape(a["count"], n)
    else:
        x = np.frombuffer(binary, dt, a["count"] * n, off).reshape(a["count"], n)
    x = x.astype(np.float32)
    if a.get("normalized") and dt != np.float32:
        x /= float(np.iinfo(dt).max)
    return x


# ------------------------------------------------------------------ lighting
def light_at(L, pos, nrm):
    """colour factor per vertex (N x 3) for world positions / normals"""
    amb = np.array(L["ambient"], float)
    c = np.tile(amb, (len(pos), 1))
    s = sun_vector(L)
    c += np.clip(nrm @ s, 0, None)[:, None] * np.array(L["sun"], float)
    for lp in L.get("lamps") or ():
        p = np.array([lp.get("x", 0), lp.get("y", 2), lp.get("z", 0)], float)
        r = max(0.1, float(lp.get("radius", 6)))
        d = p - pos
        dist = np.linalg.norm(d, axis=1) + 1e-6
        lam = np.clip(np.einsum("ij,ij->i", nrm, d / dist[:, None]), 0, None) * 0.7 + 0.3
        f = np.clip(1.0 - dist / r, 0, None) ** 2 * lam
        c += f[:, None] * np.array(lp.get("colour", [1, 0.8, 0.5]), float)
    return c


def bake(glb_in, glb_out, L, log=print):
    """copy of the scene whose own parts' vertex colours are multiplied by the lighting (markers, sky, parts
    kept from a Deception arena and pick-up weapons left alone)"""
    import arena_build
    sc = arena_build.Scene(glb_in)
    doc, binary = read_glb(glb_in)
    o = _Out(doc, binary)
    n = 0
    for i, node in enumerate(doc.get("nodes", [])):
        nm = node.get("name", "")
        e = sc.extras(i)
        if "mesh" not in node or nm.startswith(arena_build.MARKERS) or e.get("sky") or e.get("geo") \
                or {"trap", "spawn", "pickup"} & set(e) or e.get("nolight"):
            continue
        R, P = sc.world[i]
        M = np.array(R, float).reshape(3, 3)
        Ninv = np.linalg.inv(M).T
        mesh = json.loads(json.dumps(doc["meshes"][node["mesh"]]))      # own copy: meshes can be shared
        for prim in mesh["primitives"]:
            at = prim["attributes"]
            if "POSITION" not in at:
                continue
            pos = _read_acc(doc, binary, at["POSITION"]).astype(float)
            wp = pos @ M + np.array(P)
            if "NORMAL" in at:
                nr = _read_acc(doc, binary, at["NORMAL"]).astype(float) @ Ninv
                nr /= np.linalg.norm(nr, axis=1)[:, None] + 1e-9
            else:
                nr = np.tile([0.0, 1.0, 0.0], (len(pos), 1))
            col = _read_acc(doc, binary, at["COLOR_0"]) if "COLOR_0" in at else np.ones((len(pos), 4), np.float32)
            if col.shape[1] == 3:
                col = np.concatenate([col, np.ones((len(col), 1), np.float32)], 1)
            col = col.astype(float)
            col[:, :3] = np.clip(col[:, :3] * light_at(L, wp, nr), 0, 1)
            at["COLOR_0"] = o.acc(col, 5126, "VEC4")
        doc["meshes"].append(mesh)
        node["mesh"] = len(doc["meshes"]) - 1
        n += 1
    o.save(glb_out)
    log("lighting baked into %d parts" % n)
    return n


# ------------------------------------------------------------------ pick-up weapons
def _stock_weapon_parts(game, label):
    import mkd_geo
    from PIL import Image
    row = next((w for w in STOCK_WEAPONS if w[0] == label or w[1] == label), None)
    if not row:
        raise ValueError("no stock weapon %s" % label)
    path = os.path.join(game, "orig", "mkd", "art", row[1])
    B = mkd_geo.Body(open(path, "rb").read(), row[2], row[3])
    g = B.geo
    pos, nrm, uv = np.array(g.pos, float), np.array(g.nrm, float), np.array(g.uv[0], float)
    by_mat = {}
    for mat, strip in g.meshes:
        t = by_mat.setdefault(mat, [])
        for k in range(len(strip) - 2):
            a, b, c = strip[k], strip[k + 1], strip[k + 2]
            if a == b or b == c or a == c:
                continue
            t.append((a, b, c) if k % 2 == 0 else (b, a, c))
    out = []
    for mat, tris in by_mat.items():
        tex = B.materials[mat]["tex"] if mat < len(B.materials) else ""
        img = None
        if tex in B.textures:
            w, h, px = mkd_geo.texture_rgba(B.textures[tex])
            img = Image.frombytes("RGBA", (w, h), px)
        out.append({"pos": pos, "nrm": nrm, "uv": uv, "tris": np.array(tris, np.int64), "image": img,
                    "tex": tex or "weapon"})
    return out


def _file_weapon_parts(path, axis="+z", length=0.9):
    """an OBJ / glb weapon: blade along `axis`, grip = the end of the handle (the low end along the axis);
    moved so the grip is at the origin and the blade points along +z, scaled to `length` metres"""
    from PIL import Image
    parts = []
    if path.lower().endswith(".obj"):
        import autorig
        m = autorig.load_obj(path)
        P, N, U = np.array(m.pos, float), np.array(m.nrm, float), np.array(m.uv, float)
        for mat in sorted({t[3] for t in m.tris}):
            tris = np.array([t[:3] for t in m.tris if t[3] == mat], np.int64)
            parts.append({"pos": P, "nrm": N, "uv": U, "tris": tris, "image": m.textures.get(mat), "tex": mat[:31]})
    else:
        import arena_build
        sc = arena_build.Scene(path)
        for i, node in enumerate(sc.doc.get("nodes", [])):
            if "mesh" not in node:
                continue
            R, Pw = sc.world[i]
            M = np.array(R, float).reshape(3, 3)
            for mi, pos, nrm, col, uv0, uv1, tris, _a in sc.prims(node["mesh"]):
                if not tris:
                    continue
                img = None
                if mi is not None:
                    try:
                        img = sc.image(mi)[1]
                    except Exception:
                        img = None
                parts.append({"pos": np.array(pos, float) @ M + np.array(Pw), "tris": np.array(tris, np.int64),
                              "nrm": (np.array(nrm, float) @ M) if nrm else np.tile([0, 1.0, 0], (len(pos), 1)),
                              "uv": np.array(uv0, float) if uv0 else np.zeros((len(pos), 2)), "image": img,
                              "tex": "pickup%d" % len(parts)})
    if not parts:
        raise ValueError("no model in %s" % path)
    k = "xyz".index(axis[-1])
    sgn = -1.0 if axis.startswith("-") else 1.0
    allp = np.concatenate([p["pos"] for p in parts])
    lo, hi = allp.min(0), allp.max(0)
    mid = (lo + hi) / 2
    grip = mid.copy()
    grip[k] = lo[k] if sgn > 0 else hi[k]
    span = max(1e-6, hi[k] - lo[k])
    s = float(length) / span
    # axes: k -> z (with sign), the other two keep their order
    others = [a for a in range(3) if a != k]
    for p in parts:
        q = (p["pos"] - grip) * s
        nq = np.stack([q[:, others[0]], q[:, others[1]], sgn * q[:, k]], 1)
        nn = np.stack([p["nrm"][:, others[0]], p["nrm"][:, others[1]], sgn * p["nrm"][:, k]], 1)
        if sgn < 0:                     # a mirror: keep the triangles facing out
            p["tris"] = p["tris"][:, [0, 2, 1]]
        p["pos"], p["nrm"] = nq, nn
    return parts


def weapon_parts(game, project_dir, pu):
    w = pu.get("weapon", "")
    if w.startswith("stock:"):
        parts = _stock_weapon_parts(game, w[6:])
    elif w.startswith("file:"):
        parts = _file_weapon_parts(os.path.join(project_dir, w[5:]), pu.get("axis", "+z"), pu.get("length", 0.9))
    else:
        raise ValueError("pick-up %s: no weapon" % pu.get("name"))
    from PIL import Image
    for k, p in enumerate(parts):
        if p["image"] is None:
            p["image"] = Image.new("RGBA", (8, 8), (180, 180, 180, 255))
        p["image"] = p["image"].convert("RGBA")
        if w.startswith("stock:"):                  # a fighter weapon's alpha is its gloss mask, not see-through
            p["image"].putalpha(255)
        p["tex"] = ("%s_%d" % (pu["name"], k))[:31]
        p["name"] = "%s_%d" % (pu["name"], k)
        p["col"] = np.ones((len(p["pos"]), 4))
        p["blend"] = False
        p["extras"] = {"model": pu["name"], "pickup": True}
    if parts:
        parts.append(marker_part(pu["name"], parts))
    return parts


def marker_name(name):
    return (name + "_MK")[:23]


def marker_part(name, parts, margin=0.06, bar=0.018):
    """a green frame (the 12 edges of a box round the weapon's own bounds, model <name>_MK): the game shows it
    while the weapon lies on the floor, turned with it (arenamove.inc.c). Solid bars, no see-through faces:
    a blended face would hide the weapon inside or be painted over by the floor."""
    from PIL import Image
    pos = np.concatenate([np.asarray(p["pos"], float) for p in parts])
    lo, hi = pos.min(0) - margin, pos.max(0) + margin
    V, N, U, T = [], [], [], []

    def cube(a, b):
        for ax in range(3):
            for sgn in (-1, 1):
                i, j = [k for k in range(3) if k != ax]
                base = len(V)
                for (ua, ub) in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    v = [0.0, 0.0, 0.0]
                    v[ax] = b[ax] if sgn > 0 else a[ax]
                    v[i] = b[i] if ua else a[i]
                    v[j] = b[j] if ub else a[j]
                    V.append(v)
                    n = [0.0, 0.0, 0.0]
                    n[ax] = float(sgn)
                    N.append(n)
                    U.append([0.5, 0.5])
                T.extend([[base, base + 1, base + 2], [base, base + 2, base + 3]])

    for ax in range(3):                               # 4 edges along each axis
        i, j = [k for k in range(3) if k != ax]
        for ci in (lo[i], hi[i]):
            for cj in (lo[j], hi[j]):
                a, b = np.zeros(3), np.zeros(3)
                a[ax], b[ax] = lo[ax] - bar, hi[ax] + bar
                a[i], b[i] = ci - bar, ci + bar
                a[j], b[j] = cj - bar, cj + bar
                cube(a, b)
    img = Image.new("RGBA", (8, 8), (70, 255, 90, 255))
    return {"pos": np.asarray(V, float), "nrm": np.asarray(N, float), "uv": np.asarray(U, float),
            "tris": np.asarray(T), "image": img, "tex": marker_name(name), "name": marker_name(name),
            "col": np.ones((len(V), 4)), "blend": False, "extras": {"model": marker_name(name), "pickup": True}}


def append_parts(glb_in, glb_out, parts):
    """copy of the scene with these parts as nodes (dicts as arena_sky.parts + "name", "extras")"""
    doc, binary = read_glb(glb_in)
    o = _Out(doc, binary)
    if not doc["samplers"]:
        doc["samplers"].append({"wrapS": 10497, "wrapT": 10497})
    root = doc["scenes"][doc.get("scene", 0)].setdefault("nodes", [])
    for p in parts:
        bio = io.BytesIO()
        p["image"].save(bio, "PNG")
        doc["images"].append({"bufferView": o.view(bio.getvalue()), "mimeType": "image/png", "name": p["tex"]})
        doc["textures"].append({"source": len(doc["images"]) - 1, "sampler": 0, "name": p["tex"]})
        doc["materials"].append({"name": p["tex"], "doubleSided": True, "alphaMode": "BLEND" if p.get("blend") else "OPAQUE",
                                 "pbrMetallicRoughness": {"baseColorTexture": {"index": len(doc["textures"]) - 1},
                                                          "metallicFactor": 0.0}})
        attr = {"POSITION": o.acc(p["pos"], 5126, "VEC3"), "NORMAL": o.acc(p["nrm"], 5126, "VEC3"),
                "COLOR_0": o.acc(p["col"], 5126, "VEC4"), "TEXCOORD_0": o.acc(p["uv"], 5126, "VEC2")}
        idx = o.acc(np.asarray(p["tris"]).reshape(-1), 5125, "SCALAR", 34963)
        doc["meshes"].append({"name": p["name"], "primitives": [{"attributes": attr, "indices": idx, "mode": 4,
                                                                "material": len(doc["materials"]) - 1}]})
        doc["nodes"].append({"name": p["name"], "mesh": len(doc["meshes"]) - 1, "extras": {"mkd": dict(p["extras"])}})
        root.append(len(doc["nodes"]) - 1)
    o.save(glb_out)


def pickup_lines(pickups):
    out = []
    for pu in pickups or ():
        t = pu.get("turn") or [0, 0, 0]
        out.append("pickup  = %s %.3f %.3f %.2f %d %.1f %.1f %.1f" % (
            pu["name"], float(pu.get("x", 0)), float(pu.get("z", 0)), float(pu.get("damage", 1.5)),
            int(pu.get("hits", 8)), *[float(v) for v in t]))
    return out


# ------------------------------------------------------------------ motion
def set_node_extras(glb, names, patch):
    """merge `patch` into the mkd extras of these nodes (value None = remove that key)"""
    import arena_build
    sc = arena_build.Scene(glb)
    doc, binary = read_glb(glb)
    names = set(names)
    n = 0
    for i, node in enumerate(doc.get("nodes", [])):
        if node.get("name") not in names:
            continue
        m = sc.extras(i)
        for k, v in patch.items():
            if v is None:
                m.pop(k, None)
            else:
                m[k] = v
        ex = node.setdefault("extras", {})
        for k in [k for k in ex if k.startswith("mkd_")]:
            del ex[k]
        ex["mkd"] = m
        n += 1
    tmp = glb + ".tmp"
    write_glb(tmp, doc, binary)
    os.replace(tmp, glb)
    return n


def motion_active(m):
    return bool(m) and (any(float(v) for v in m.get("spin", [0, 0, 0])) or
                        (any(float(v) for v in m.get("move", [0, 0, 0])) and float(m.get("move_s", 0)) > 0) or
                        (float(m.get("swing", 0)) and float(m.get("swing_s", 0)) > 0))


def motion_lines(glb, pids, log=print):
    """`motion =` lines for the scene's parts with a "motion" extra. pids: node name -> part id (the build's)"""
    import arena_build
    sc = arena_build.Scene(glb)
    groups = {}
    for i, node in enumerate(sc.doc.get("nodes", [])):
        m = sc.extras(i).get("motion")
        if "mesh" not in node or not motion_active(m) or node.get("name") not in pids:
            continue
        if sc.group(i) != "BACKGROUND":
            log("%s: only parts of the arena's main model can move (this one is in %s)" % (node.get("name"), sc.group(i)))
            continue
        g = groups.setdefault(m.get("group") or node["name"], {"m": m, "pids": set(), "pts": []})
        g["pids"].add(pids[node["name"]])
        R, P = sc.world[i]
        M = np.array(R, float).reshape(3, 3)
        for mi, pos, *_x in sc.prims(node["mesh"]):
            if pos:
                g["pts"].append(np.array(pos, float) @ M + np.array(P))
    out = []
    for name, g in groups.items():
        m = g["m"]
        a = np.concatenate(g["pts"]) if g["pts"] else np.zeros((1, 3))
        lo, hi = a.min(0), a.max(0)
        pv = {"bottom": [(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2],
              "top": [(lo[0] + hi[0]) / 2, hi[1], (lo[2] + hi[2]) / 2],
              "origin": [0.0, 0.0, 0.0]}.get(m.get("pivot"), list((lo + hi) / 2))
        if m.get("pivot_at"):
            pv = [float(v) for v in m["pivot_at"]]
        sp, mv = [float(v) for v in m.get("spin", [0, 0, 0])], [float(v) for v in m.get("move", [0, 0, 0])]
        for pid in sorted(g["pids"]):
            out.append("motion  = %X %.3f %.3f %.3f %.3f %.3f %.3f %.3f %.3f %.3f %.3f %d %.2f %.3f" % (
                pid, *pv, *sp, *mv, float(m.get("move_s", 0)), int(m.get("swing_axis", 2)), float(m.get("swing", 0)),
                float(m.get("swing_s", 0))))
    if out:
        log("%d moving parts" % len(out))
    return out


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "bake":
        L = lighting_of({"lighting": json.load(open(sys.argv[4]))})
        bake(sys.argv[2], sys.argv[3], L)
    elif len(sys.argv) >= 3 and sys.argv[1] == "weapons":
        for row in STOCK_WEAPONS:
            ps = _stock_weapon_parts(sys.argv[2], row[0])
            a = np.concatenate([p["pos"] for p in ps])
            print("%-30s %d parts, %d triangles, z %.2f..%.2f" % (row[0], len(ps), sum(len(p["tris"]) for p in ps), a[:, 2].min(), a[:, 2].max()))
    else:
        print(__doc__)
