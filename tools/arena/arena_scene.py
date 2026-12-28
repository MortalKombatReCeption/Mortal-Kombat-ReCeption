#!/usr/bin/env python3
"""What the arena editor app shows and edits in a project's scene.glb.

The glb stays the one place for the model AND the markers, so Blender (tools/arena/blender) and the app can both
edit it:
  COL_<id hex>_<n>   collision volume (quads, game space = glTF space, y up), extras {"mkd": {"collision": id, "order": n}}
  TRAP_<kind>_<n>    trap zone, a box, extras {"mkd": {"trap": kind, "damage": d}}
  SPAWN_P1 / P2      start points (empties), extras {"mkd": {"spawn": 1 | 2}}

  load(glb) -> SceneData       draw lists for the preview + the markers
  save_markers(glb, volumes, traps, spawns)   replaces every marker node; unused meshes / data are dropped
"""
import io
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "editor")]
import arena_build   # noqa: E402
from gltf_io import read_glb, write_glb   # noqa: E402

WALL = 0x1F
COL_COLOURS = {WALL: (1.0, 0.25, 0.25, 0.35), 1: (0.25, 0.45, 1.0, 0.35), 2: (0.25, 0.45, 1.0, 0.35)}
OTHER_COLOUR = (1.0, 0.9, 0.2, 0.35)


class Volume:
    def __init__(self, vid, quads, order=0):
        self.id, self.quads, self.order = vid, [list(map(tuple, q)) for q in quads], order

    @property
    def kind(self):
        return "wall" if self.id == WALL else "floor" if self.id in (1, 2) else "special 0x%X" % self.id


class Trap:
    def __init__(self, kind, box, damage=0.1, name="", part=0):
        self.kind, self.damage, self.name, self.part = kind, float(damage), name, int(part)
        self.x0, self.z0, self.x1, self.z1, self.y0, self.y1 = box

    def box(self):
        return (min(self.x0, self.x1), min(self.z0, self.z1), max(self.x0, self.x1), max(self.z0, self.z1),
                min(self.y0, self.y1), max(self.y0, self.y1))


class SceneData:
    def __init__(self, glb):
        self.path = glb
        sc = arena_build.Scene(glb)
        self.sc = sc
        self.parts = []          # [(texture key or None, pos Nx3, uv Nx2, col Nx4, idx M, alpha mode, node name)]
        self.images = {}         # texture key -> PIL RGBA
        self.volumes, self.traps, self.spawns = [], [], {}
        self.part_info = {}      # node name -> (model, part id text)
        lo, hi = np.full(3, 1e9), np.full(3, -1e9)
        d = sc.doc
        for i, n in enumerate(d.get("nodes", [])):
            nm = n.get("name", "")
            e = sc.extras(i)
            if nm.startswith("SPAWN_") or "spawn" in e:
                P = sc.world[i][1]
                k = int(e.get("spawn", 1 if nm.endswith("1") else 2))
                self.spawns[k] = (P[0], P[1], P[2])
                continue
            if "mesh" not in n:
                continue
            prims = sc.prims(n["mesh"])
            W = sc.world[i]
            if nm.startswith("COL_"):
                pts, tris = [], []
                for mi, pos, *_x, t, _acc in prims:
                    base = len(pts)
                    pts += [arena_build._xf(p, W) for p in pos]
                    tris += [tuple(base + k for k in x) for x in t]
                pts, tris = arena_build.weld(pts, tris)
                try:
                    vid = int(e.get("collision", int(nm.split("_")[1], 16)))
                except ValueError:
                    continue
                self.volumes.append(Volume(vid, arena_build.quads_from_tris(pts, tris), int(e.get("order", 1 << 30))))
                continue
            if nm.startswith("TRAP_") or "trap" in e:
                pts = [arena_build._xf(p, W) for mi, pos, *_x in prims for p in pos]
                if not pts:
                    continue
                a = np.array(pts)
                kind = e.get("trap") or (nm.split("_")[1] if nm.count("_") >= 1 else "hazard")
                self.traps.append(Trap(kind, (a[:, 0].min(), a[:, 2].min(), a[:, 0].max(), a[:, 2].max(),
                                              a[:, 1].min(), a[:, 1].max()), e.get("damage", 0.1), nm,
                                       int(str(e.get("part", 0)), 0)))
                continue
            self.part_info[nm] = (sc.group(i), str(e.get("part", "new")))
            R, P = W
            M = np.array(R, np.float64).reshape(3, 3)
            for mi, pos, nrm, col, uv0, uv1, tris, _acc in prims:
                if not tris:
                    continue
                p = np.array(pos, np.float64) @ M + np.array(P)
                key, img = None, None
                alpha = "OPAQUE"
                if mi is not None:
                    alpha = d["materials"][mi].get("alphaMode", "OPAQUE")
                    key = "m%d" % mi
                    if key not in self.images:
                        try:
                            name, img = sc.image(mi)
                        except Exception:
                            img = None
                        self.images[key] = img
                    if self.images.get(key) is None:
                        key = None
                uv = np.array(uv0, np.float32) if uv0 else np.zeros((len(p), 2), np.float32)
                c = np.array(col, np.float32) if col else np.ones((len(p), 4), np.float32)
                if mi is not None and not col:
                    f = d["materials"][mi].get("pbrMetallicRoughness", {}).get("baseColorFactor")
                    if f:
                        c[:] = f
                self.parts.append((key, p.astype(np.float32), uv, c, np.array(tris, np.uint32).reshape(-1), alpha, nm))
                lo, hi = np.minimum(lo, p.min(0)), np.maximum(hi, p.max(0))
        self.volumes.sort(key=lambda v: v.order)
        # one row of the part list = one part id (pieces of id 0 together), else one node
        self.group_of, self.groups = {}, {}
        for nm in sorted({p[6] for p in self.parts}):
            model, part = self.part_info.get(nm, ("BACKGROUND", "new"))
            try:
                pid = int(part, 16) & 0xFFFF
            except ValueError:
                pid = None
            key = ("%s part 0x%X" % ("" if model == "BACKGROUND" else model, pid)).strip() if pid else \
                  ("%s (no id)" % model if pid == 0 else nm)
            self.group_of[nm] = key
            self.groups.setdefault(key, []).append(nm)
        self.removed_saved = {self.group_of[sc.doc["nodes"][i]["name"]] for i in range(len(d.get("nodes", [])))
                              if sc.doc["nodes"][i].get("name") in self.group_of and sc.extras(i).get("removed")}
        self.edits = {}          # group key -> Edit (not saved yet)
        self._sel = []           # picked group keys (the last one is the main one): .selection
        self._group = None       # Group for a multi-selection
        self._pivot = {}
        if lo[0] > hi[0]:
            lo, hi = np.array([-10, 0, -10.0]), np.array([10, 5, 10.0])
        self.lo, self.hi = lo, hi

    def prefab_of(self, key):
        """tag (trap id) of the death-trap prefab a group's nodes came with, or None"""
        if not hasattr(self, "_prefab"):
            self._prefab = {}
            for i, n in enumerate(self.sc.doc.get("nodes", [])):
                t = self.sc.extras(i).get("prefab")
                if t and n.get("name") in self.group_of:
                    self._prefab[self.group_of[n["name"]]] = t
        return self._prefab.get(key)

    def locked(self, keys):
        """True when any of these groups came with a death trap: they stay where the trap's script needs them"""
        if isinstance(keys, str):
            keys = [keys]
        return any(self.prefab_of(k) for k in keys or ())

    def part_names(self):
        return sorted({p[6] for p in self.parts})

    # ------------------------------------------------------------- model edits
    def pivot(self, key):
        """middle of the group's footprint, at its lowest point"""
        if key not in self._pivot:
            names = set(self.groups.get(key, ()))
            pts = [p[1] for p in self.parts if p[6] in names]
            if not pts:
                return np.zeros(3)
            a = np.concatenate(pts)
            lo, hi = a.min(0), a.max(0)
            self._pivot[key] = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
        return self._pivot[key]

    def footprint(self, key):
        """(x0, z0, x1, z1) of the group before its edit"""
        names = set(self.groups.get(key, ()))
        a = np.concatenate([p[1] for p in self.parts if p[6] in names] or [np.zeros((1, 3))])
        return a[:, 0].min(), a[:, 2].min(), a[:, 0].max(), a[:, 2].max()

    def edit(self, key):
        return self.edits.setdefault(key, Edit())

    def matrix(self, key):
        """4x4 column matrix of the group's (unsaved) edit, or None"""
        e = self.edits.get(key)
        return e.matrix(self.pivot(key)) if e and not e.identity() else None

    def removed(self, key):
        e = self.edits.get(key)
        return e.removed if e and e.removed is not None else key in self.removed_saved

    @property
    def selection(self):
        return self._sel

    @selection.setter
    def selection(self, keys):
        keys = list(keys)
        if set(keys) != set(self._sel):
            self._group = None          # a new set: its move / turn / size count from now
        self._sel = keys

    def target(self, keys=None):
        """what a move / turn / resize changes: the Edit of one picked model, or a Group of several"""
        keys = list(self.selection if keys is None else keys)
        if not keys:
            return None
        if len(keys) == 1:
            return self.edit(keys[0])
        if self._group is None or set(self._group.keys) != set(keys):
            self._group = Group(self, keys)
        return self._group

    def touched(self, tgt):
        """call after changing a target's t / turn / size / removed"""
        if isinstance(tgt, Group):
            tgt.apply()

    def corners(self, key):
        """the group's bounding-box corners (8 x 3) after its edit"""
        names = set(self.groups.get(key, ()))
        pts = [p[1] for p in self.parts if p[6] in names]
        if not pts:
            return np.zeros((1, 3))
        a = np.concatenate(pts)
        lo, hi = a.min(0), a.max(0)
        c = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        M = self.matrix(key)
        return c if M is None else (M[:3, :3] @ c.T).T + M[:3, 3]

    def edited(self):
        return any(not e.identity() or (e.removed is not None and e.removed != (k in self.removed_saved))
                   for k, e in self.edits.items())


class Edit:
    """move (metres), turn about y (degrees), size (factor) about the group's pivot; removed = True / False /
    None (unchanged)"""
    def __init__(self):
        self.t, self.turn, self.size, self.removed = [0.0, 0.0, 0.0], 0.0, 1.0, None

    def identity(self):
        return not any(self.t) and not self.turn and self.size == 1.0

    def matrix(self, pivot):
        a = math.radians(self.turn)
        c, s = math.cos(a), math.sin(a)
        R = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) * self.size
        M = np.eye(4)
        M[:3, :3] = R
        M[:3, 3] = np.asarray(pivot) + np.array(self.t) - R @ np.asarray(pivot)
        return M


class Group:
    """one move / turn / resize for several picked models, about the middle of all of them (footprint middle at
    their lowest point, when the selection was made). Each model's Edit = this change after its edit back then."""
    def __init__(self, sd, keys):
        self.sd, self.keys = sd, list(keys)
        self.base = {k: _copy_edit(sd.edits.get(k)) for k in self.keys}
        a = np.concatenate([sd.corners(k) for k in self.keys])
        lo, hi = a.min(0), a.max(0)
        self.centre = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
        self.t, self.turn, self.size = [0.0, 0.0, 0.0], 0.0, 1.0

    @property
    def removed(self):
        return all(self.sd.removed(k) for k in self.keys)

    @removed.setter
    def removed(self, v):
        for k in self.keys:
            self.sd.edit(k).removed = v
            if self.base[k] is not None:
                self.base[k].removed = v

    def footprint(self):
        a = np.concatenate([self.sd.corners(k) for k in self.keys])
        return a[:, 0].min(), a[:, 2].min(), a[:, 0].max(), a[:, 2].max()

    def apply(self):
        g = math.radians(self.turn)
        c, s = math.cos(g), math.sin(g)
        Rg = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) * self.size
        C = self.centre
        for k in self.keys:
            b = self.base[k] or Edit()
            p = self.sd.pivot(k)
            A = b.matrix(p)
            e = self.sd.edit(k)
            e.turn = (b.turn + self.turn) % 360
            e.size = round(b.size * self.size, 4)
            off = Rg @ A[:3, 3] + C - Rg @ C + np.array(self.t)
            a = math.radians(e.turn)
            ca, sa = math.cos(a), math.sin(a)
            A2 = np.array([[ca, 0, sa], [0, 1, 0], [-sa, 0, ca]]) * e.size
            e.t = [float(v) for v in off - p + A2 @ p]


def _copy_edit(e):
    if e is None:
        return None
    n = Edit()
    n.t, n.turn, n.size, n.removed = list(e.t), e.turn, e.size, e.removed
    return n


def _colm(W):
    """RW row-vector world (R, P) -> 4x4 column matrix"""
    R, P = W
    M = np.eye(4)
    M[:3, :3] = np.array(R, float).reshape(3, 3).T
    M[:3, 3] = P
    return M


def save_models(glb, sd):
    """writes the part edits of `sd` into the nodes of `glb`: new placements, and extras "removed" """
    doc, binary = read_glb(glb)
    sc = arena_build.Scene(glb)
    nodes = doc.get("nodes", [])
    new_world = {}
    for i, n in enumerate(nodes):
        key = sd.group_of.get(n.get("name"))
        M = sd.matrix(key) if key else None
        if M is not None:
            new_world[i] = M @ _colm(sc.world[i])
        if key and key in sd.edits and sd.edits[key].removed is not None:
            ex = n.setdefault("extras", {})
            m = sc.extras(i)
            if sd.edits[key].removed:
                m["removed"] = True
            else:
                m.pop("removed", None)
            ex["mkd"] = m

    def world(i):
        return new_world[i] if i in new_world else _colm(sc.world[i])
    for i, Mw in new_world.items():
        L = np.linalg.inv(world(sc.parent[i])) @ Mw if i in sc.parent else Mw
        n = nodes[i]
        for k in ("translation", "rotation", "scale"):
            n.pop(k, None)
        n["matrix"] = [float(v) for v in L.T.reshape(-1)]          # column major
    # children of a moved node (not moved themselves) keep their world place
    for i, n in enumerate(nodes):
        if i not in new_world and sc.parent.get(i) in new_world:
            L = np.linalg.inv(world(sc.parent[i])) @ _colm(sc.world[i])
            for k in ("translation", "rotation", "scale"):
                n.pop(k, None)
            n["matrix"] = [float(v) for v in L.T.reshape(-1)]
    tmp = glb + ".tmp"
    write_glb(tmp, doc, binary)
    os.replace(tmp, glb)


# ------------------------------------------------------------------ writing markers back
def _box_mesh(x0, z0, x1, z1, y0, y1):
    v = [(x, y, z) for y in (y0, y1) for z in (z0, z1) for x in (x0, x1)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return v, [t for q in f for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))]


def ring_quads(radius=9.0, sides=24, bottom=-3.0, top=10.0, cx=0.0, cz=0.0):
    """a ring wall like da_arena.ring: its corners on a circle a bit bigger so the flat sides are at `radius`"""
    r = radius / math.cos(math.pi / sides)
    pts = [(cx + r * math.cos(2 * math.pi * i / sides), cz + r * math.sin(2 * math.pi * i / sides)) for i in range(sides)]
    return wall_quads(pts + pts[:1], bottom, top, inside=(cx, cz))


def wall_quads(path, bottom=-3.0, top=10.0, inside=(0.0, 0.0)):
    """a wall along a polyline [(x, z)]: one quad per segment, in the game's order (bottom a, top a, top b,
    bottom b; the stock ring walls go round with the angle going down), so its face (dz, 0, -dx) for a -> b points
    at `inside` (the arena's middle)"""
    out = []
    for a, b in zip(path, path[1:]):
        dx, dz = b[0] - a[0], b[1] - a[1]
        mx, mz = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if dz * (inside[0] - mx) - dx * (inside[1] - mz) < 0:
            a, b = b, a
        out.append([(a[0], bottom, a[1]), (a[0], top, a[1]), (b[0], top, b[1]), (b[0], bottom, b[1])])
    return out


def floor_quad(x0, z0, x1, z1, y=0.0):
    return [[(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]]


def save_markers(glb, volumes, traps, spawns):
    doc, binary = read_glb(glb)
    nodes = doc.get("nodes", [])

    def marker(n):
        nm = n.get("name", "")
        e = n.get("extras", {}).get("mkd", {})
        if isinstance(e, str):
            e = {"trap": 1} if "'trap'" in e or "'spawn'" in e or "'collision'" in e else {}
        return nm.startswith(("COL_", "TRAP_", "SPAWN_")) or any(k in e for k in ("trap", "spawn", "collision"))
    keep = [i for i, n in enumerate(nodes) if not marker(n)]
    remap = {o: k for k, o in enumerate(keep)}
    new_nodes = []
    for o in keep:
        n = dict(nodes[o])
        if "children" in n:
            n["children"] = [remap[c] for c in n["children"] if c in remap]
            if not n["children"]:
                del n["children"]
        new_nodes.append(n)
    doc["nodes"] = new_nodes
    for s in doc.get("scenes", []):
        s["nodes"] = [remap[c] for c in s.get("nodes", []) if c in remap]
    # drop meshes / materials / accessors / views nobody uses any more, then rebuild the buffer
    used_mesh = sorted({n["mesh"] for n in new_nodes if "mesh" in n})
    mmap = {o: k for k, o in enumerate(used_mesh)}
    doc["meshes"] = [doc["meshes"][o] for o in used_mesh]
    for n in new_nodes:
        if "mesh" in n:
            n["mesh"] = mmap[n["mesh"]]
    used_mat = sorted({p["material"] for m in doc["meshes"] for p in m["primitives"] if "material" in p})
    matmap = {o: k for k, o in enumerate(used_mat)}
    doc["materials"] = [doc["materials"][o] for o in used_mat]
    for m in doc["meshes"]:
        for p in m["primitives"]:
            if "material" in p:
                p["material"] = matmap[p["material"]]
    used_tex = sorted({t["index"] for m in doc["materials"] for t in _tex_refs(m)})
    tmap = {o: k for k, o in enumerate(used_tex)}
    if "textures" in doc:
        doc["textures"] = [doc["textures"][o] for o in used_tex]
        for m in doc["materials"]:
            for t in _tex_refs(m):
                t["index"] = tmap[t["index"]]
    used_img = sorted({t["source"] for t in doc.get("textures", [])})
    imap = {o: k for k, o in enumerate(used_img)}
    if "images" in doc:
        doc["images"] = [doc["images"][o] for o in used_img]
        for t in doc.get("textures", []):
            t["source"] = imap[t["source"]]
    acc_used = set()
    for m in doc["meshes"]:
        for p in m["primitives"]:
            acc_used.update(p["attributes"].values())
            if "indices" in p:
                acc_used.add(p["indices"])
            for tg in p.get("targets", []):
                acc_used.update(tg.values())
    acc_used = sorted(acc_used)
    amap = {o: k for k, o in enumerate(acc_used)}
    accs = [doc["accessors"][o] for o in acc_used]
    for m in doc["meshes"]:
        for p in m["primitives"]:
            p["attributes"] = {k: amap[v] for k, v in p["attributes"].items()}
            if "indices" in p:
                p["indices"] = amap[p["indices"]]
            if "targets" in p:
                p["targets"] = [{k: amap[v] for k, v in tg.items()} for tg in p["targets"]]
    views_used = sorted({a["bufferView"] for a in accs if "bufferView" in a} |
                        {im["bufferView"] for im in doc.get("images", []) if "bufferView" in im})
    out = bytearray()
    views = []
    vmap = {}
    for o in views_used:
        v = dict(doc["bufferViews"][o])
        raw = binary[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]
        out += b"\0" * ((-len(out)) % 4)
        v["byteOffset"] = len(out)
        v["buffer"] = 0
        out += raw
        vmap[o] = len(views)
        views.append(v)
    for a in accs:
        if "bufferView" in a:
            a["bufferView"] = vmap[a["bufferView"]]
    for im in doc.get("images", []):
        if "bufferView" in im:
            im["bufferView"] = vmap[im["bufferView"]]
    doc["accessors"], doc["bufferViews"] = accs, views

    # the new markers
    def add_view(data, target):
        nonlocal out
        out += b"\0" * ((-len(out)) % 4)
        views.append({"buffer": 0, "byteOffset": len(out), "byteLength": len(data), "target": target})
        out += data
        return len(views) - 1

    def add_mesh(name, pts, tris, colour):
        pts = [tuple(float(c) for c in p) for p in pts]
        pv = add_view(struct.pack("<%df" % (3 * len(pts)), *[c for p in pts for c in p]), 34962)
        lo = [min(p[k] for p in pts) for k in range(3)]
        hi = [max(p[k] for p in pts) for k in range(3)]
        accs.append({"bufferView": pv, "componentType": 5126, "count": len(pts), "type": "VEC3", "min": lo, "max": hi})
        flat = [i for t in tris for i in t]
        iv = add_view(struct.pack("<%dI" % len(flat), *flat), 34963)
        accs.append({"bufferView": iv, "componentType": 5125, "count": len(flat), "type": "SCALAR"})
        doc.setdefault("materials", []).append({"name": name.lower(), "alphaMode": "BLEND", "doubleSided": True,
                                                "pbrMetallicRoughness": {"baseColorFactor": list(colour), "metallicFactor": 0.0}})
        doc["meshes"].append({"name": name, "primitives": [{"attributes": {"POSITION": len(accs) - 2},
                                                            "indices": len(accs) - 1, "mode": 4,
                                                            "material": len(doc["materials"]) - 1}]})
        return len(doc["meshes"]) - 1

    root = doc["scenes"][doc.get("scene", 0)].setdefault("nodes", [])
    counts = {}
    for k, v in enumerate(volumes):
        if not v.quads:
            continue
        pts, tris = [], []
        for q in v.quads:
            b = len(pts)
            pts += list(q)
            tris += [(b, b + j, b + j + 1) for j in range(1, len(q) - 1)]
        n = counts.get(v.id, 0)
        counts[v.id] = n + 1
        name = "COL_%X_%d" % (v.id, n)
        mi = add_mesh(name, pts, tris, COL_COLOURS.get(v.id, OTHER_COLOUR))
        doc["nodes"].append({"name": name, "mesh": mi, "extras": {"mkd": {"collision": v.id, "order": k}}})
        root.append(len(doc["nodes"]) - 1)
    for k, t in enumerate(traps):
        x0, z0, x1, z1, y0, y1 = t.box()
        pts, tris = _box_mesh(x0, z0, x1, z1, y0, y1)
        name = "TRAP_%s_%d" % (t.kind, k)
        mi = add_mesh(name, pts, tris, (1.0, 0.5, 0.0, 0.3))
        doc["nodes"].append({"name": name, "mesh": mi, "extras": {"mkd": {"trap": t.kind, "damage": t.damage,
                                                                                  "part": "0x%X" % t.part}}})
        root.append(len(doc["nodes"]) - 1)
    for k in sorted(spawns):
        x, y, z = spawns[k]
        doc["nodes"].append({"name": "SPAWN_P%d" % k, "translation": [float(x), float(y), float(z)],
                             "extras": {"mkd": {"spawn": k}}})
        root.append(len(doc["nodes"]) - 1)
    doc["buffers"] = [{"byteLength": len(out)}]
    tmp = glb + ".tmp"
    write_glb(tmp, doc, bytes(out))
    os.replace(tmp, glb)


def _tex_refs(m):
    out = []
    pbr = m.get("pbrMetallicRoughness", {})
    for k in ("baseColorTexture", "metallicRoughnessTexture"):
        if k in pbr:
            out.append(pbr[k])
    for k in ("normalTexture", "occlusionTexture", "emissiveTexture"):
        if k in m:
            out.append(m[k])
    return out


if __name__ == "__main__":
    s = SceneData(sys.argv[1])
    print("%d draw parts, %d images, %d volumes, %d traps, spawns %s, bounds %s %s" % (
        len(s.parts), len(s.images), len(s.volumes), len(s.traps), s.spawns, s.lo.round(1), s.hi.round(1)))
    for v in s.volumes:
        print("  volume %s: %d quads" % (v.kind, len(v.quads)))
