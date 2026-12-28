#!/usr/bin/env python3
"""Props with joints and their own animations for custom fatalities (docs/FATALITY_PROPS.md section 5).

A skinned glTF (.glb / .gltf: one armature + its mesh, any number of animations) becomes a skinned sh_ model
like Mileena's veil MIL_VEIL, and each of its clips an MKA3 record for a free fatality-section slot. The game
plays it with src/recomp/fatprops.inc.c sub-op 25 (the engine's own prop animation path, 0x40410).

Skeleton rules (read from the engine, FUN_000F9990):
  * HAnim node ids 1..N in hierarchy (depth-first) order; the game is given no bone table, so node k = anim bone k;
  * every bind rotation is the identity: the game takes a joint's bind position as minus the translation of its
    inverse bind matrix and builds the bone offsets from those positions in world axes. The mesh stays exactly
    where it is; only the joints' rest orientations change, and the clips are converted to match
    (new world rotation = clip world rotation x bind rotation^-1);
  * clips move joints by rotation only (+ the root's position, type-1 track); a moving non-root joint position is
    dropped (a warning is printed);
  * joint 0 is added at the model's origin above the armature's joints: when a clip plays the game puts joint 0 at
    the prop object's origin. Held clips keep it there (the prop stays where it is held, only the joints below move,
    the root joint's own movement is dropped); free clips move it so the root joint follows its clip exactly.

    prop_rig.py info <model.glb>
    prop_rig.py build <fighter.ssf> <model.glb> <NAME> <out.ssf> [--texname <name>]
    prop_rig.py clip <model.glb> <clip> <out.mka> [--held]
"""
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf", "gc")]
import ces            # noqa: E402
import mkd_model      # noqa: E402
import mka_convert    # noqa: E402
from gltf_io import read_glb, _read_accessor   # noqa: E402

FPS = 60.0
TEMPLATE = ("mkda_drahmin.ssf", "WEAPON")      # stride-86 skinned prop template (as the DA arena actors)


def _qm(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _trs(n, t=None, r=None, s=None):
    if "matrix" in n and t is None and r is None and s is None:
        return np.array(n["matrix"], float).reshape(4, 4).T
    M = np.eye(4)
    M[:3, :3] = _qm(r if r is not None else n.get("rotation", [0, 0, 0, 1])) * \
        np.array(s if s is not None else n.get("scale", [1, 1, 1]), float)
    M[:3, 3] = np.array(t if t is not None else n.get("translation", [0, 0, 0]), float)
    return M


def _rp(M):
    U, _, Vt = np.linalg.svd(M[:3, :3])
    R = U @ Vt
    if np.linalg.det(R) < 0:
        U[:, -1] *= -1
        R = U @ Vt
    return R, M[:3, 3].copy()


def mat_q(m):
    import retarget
    return retarget.mat_q(m)


def pack_q(q):
    v = 0
    for j, c in enumerate(q):
        v |= (int(round(max(-1.0, min(1.0, float(c))) * 2047)) & 0xFFF) << (12 * j)
    return v.to_bytes(6, "little")


class Rig:
    """.nodes [glTF node or None (added top joint)], .parent [index], .Rb / .Pb bind (world), .names,
    mesh: .pos .nrm .uv .joints (node index x4) .weights (x4) .tris [(a, b, c, material)], .mats [PIL image],
    .clips [name]"""

    def __init__(self, path, mesh=None):
        self.path = path
        d, b = read_glb(path)
        self.doc, self.bin = d, b
        nodes = d["nodes"]
        self.gpar = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
        cand = [i for i, n in enumerate(nodes) if "mesh" in n and "skin" in n]
        scene = scene_props(d) if mesh is None else []
        self.rigid = not cand or bool(scene)
        self.in_scene = bool(cand) and bool(scene)     # a prop inside a fatality's own scene (fighters left out)
        if self.rigid:
            # no armature: every node from a scene root down to a mesh is a joint and each mesh moves with its own
            # node (Blender object animation: a whole cabinet falling, a door swinging on a child object)
            meshes = scene or [i for i, n in enumerate(nodes) if "mesh" in n]
            if not meshes:
                raise ValueError("%s has no mesh" % path)
            js = set()
            for m in meshes:
                q = m
                while q is not None:
                    js.add(q)
                    q = self.gpar.get(q)
            joints = sorted(js)
            skin, si = None, None
            cand = meshes
        else:
            si = nodes[cand[0] if mesh is None else int(mesh)]["skin"]
            skin = d["skins"][si]
            joints = list(skin["joints"])
        if skin is not None and "inverseBindMatrices" in skin:
            ibm = np.array(_read_accessor(d, b, skin["inverseBindMatrices"]), float).reshape(-1, 4, 4)
            bind = {j: _rp(np.linalg.inv(m.T)) for j, m in zip(joints, ibm)}
        else:
            bind = {j: _rp(self._world(j, None, {})) for j in joints}
        jset = set(joints)

        def jpar(j):
            q = self.gpar.get(j)
            while q is not None and q not in jset:
                q = self.gpar.get(q)
            return q
        kids = {j: [] for j in joints}
        roots = []
        for j in joints:
            p = jpar(j)
            (kids[p] if p is not None else roots).append(j)
        order = []

        def dfs(j):
            order.append(j)
            for c in kids[j]:
                dfs(c)
        for r in roots:
            dfs(r)
        # joint 0 = a top joint at the model's origin: the game puts joint 0 at the object's origin when a clip plays,
        # so a held prop keeps its place on the bone; free clips move it (clip_record solves it from the root joint)
        self.nodes = [None] + order
        idx = {j: k for k, j in enumerate(self.nodes) if j is not None}
        self.parent = [-1 if j is None else (idx[jpar(j)] if jpar(j) is not None else 0) for j in self.nodes]
        self.root = 1                                   # the clip's own root joint (the first top joint of the armature)
        self.Rb = [np.eye(3) if j is None else bind[j][0] for j in self.nodes]
        self.Pb = [np.zeros(3) if j is None else bind[j][1] for j in self.nodes]
        # object animation: each joint turns about the middle of its own mesh (node space), not the node's origin.
        # A joint on the same spot as its parent (a mesh whose origin is the file's origin, the usual case) was
        # never drawn by the game while a clip played (zero-length bone)
        self.piv = {}
        if self.rigid:
            for k, j in enumerate(self.nodes):
                if j is None or "mesh" not in nodes[j]:
                    continue
                lo, hi = None, None
                for prim in d["meshes"][nodes[j]["mesh"]]["primitives"]:
                    acc = d["accessors"][prim["attributes"]["POSITION"]]
                    if "min" in acc and "max" in acc:
                        a0, a1 = np.array(acc["min"], float), np.array(acc["max"], float)
                        lo = a0 if lo is None else np.minimum(lo, a0)
                        hi = a1 if hi is None else np.maximum(hi, a1)
                if lo is not None:
                    self.piv[j] = (lo + hi) / 2
                    M = self._world(j, None, {})
                    self.Pb[k] = M[:3, :3] @ self.piv[j] + M[:3, 3]
        self.names = ["top" if j is None else nodes[j].get("name", "joint%d" % k) for k, j in enumerate(self.nodes)]
        skin_to_node = {k: idx[j] for k, j in enumerate(joints)}
        # mesh(es) using this skin: vertices are in bind space (the mesh node's own transform does not apply)
        from PIL import Image
        import io
        self.pos, self.nrm, self.uv, self.joints, self.weights, self.tris, self.mats = [], [], [], [], [], [], []
        matkey = {}
        for ni in cand:
            if not self.rigid and nodes[ni]["skin"] != si:
                continue
            Mn = self._world(ni, None, {}) if self.rigid else None
            for prim in d["meshes"][nodes[ni]["mesh"]]["primitives"]:
                a = prim["attributes"]
                base = len(self.pos)
                P = np.array(_read_accessor(d, b, a["POSITION"]), float).reshape(-1, 3)
                n = len(P)
                N = np.array(_read_accessor(d, b, a["NORMAL"]), float).reshape(-1, 3) if "NORMAL" in a else None
                UV = _read_accessor(d, b, a["TEXCOORD_0"]) if "TEXCOORD_0" in a else [(0.0, 0.0)] * n
                J = np.array(_read_accessor(d, b, a["JOINTS_0"]), int).reshape(-1, 4) if "JOINTS_0" in a else np.zeros((n, 4), int)
                W = np.array(_read_accessor(d, b, a["WEIGHTS_0"]), float).reshape(-1, 4) if "WEIGHTS_0" in a else \
                    np.tile([1.0, 0, 0, 0], (n, 1))
                if self.rigid:                       # mesh local -> world at rest, all weight on its own node
                    P = P @ Mn[:3, :3].T + Mn[:3, 3]
                    if N is not None:
                        N = N @ np.linalg.inv(Mn[:3, :3])
                        N = N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
                    J = np.tile([joints.index(ni), 0, 0, 0], (n, 1))
                    W = np.tile([1.0, 0, 0, 0], (n, 1))
                self.pos += [tuple(p) for p in P]
                self.uv += [tuple(u) for u in UV]
                self.joints += [tuple(skin_to_node.get(int(x), 0) for x in jj) for jj in J]
                self.weights += [tuple(float(x) for x in w) for w in W]
                mk = prim.get("material", -1)
                if mk not in matkey:
                    matkey[mk] = len(self.mats)
                    self.mats.append(self._picture(mk, Image, io))
                m = matkey[mk]
                I = [int(x[0]) if isinstance(x, (tuple, list)) else int(x) for x in _read_accessor(d, b, prim["indices"])] \
                    if "indices" in prim else list(range(n))
                tri = [(base + I[i], base + I[i + 1], base + I[i + 2], m) for i in range(0, len(I) - 2, 3)]
                self.tris += tri
                if N is None:
                    acc = np.zeros((n, 3))
                    for i0, i1, i2, _ in tri:
                        f = np.cross(P[i1 - base] - P[i0 - base], P[i2 - base] - P[i0 - base])
                        for i in (i0, i1, i2):
                            acc[i - base] += f
                    N = acc / np.maximum(np.linalg.norm(acc, axis=1, keepdims=True), 1e-9)
                self.nrm += [tuple(x) for x in N]
        self.clips = [a.get("name", "clip%d" % k) for k, a in enumerate(d.get("animations") or [])]

    # ---- glTF helpers
    def _picture(self, mk, Image, io):
        d, b = self.doc, self.bin
        if mk is None or mk < 0:
            return Image.new("RGBA", (8, 8), (180, 180, 180, 255))
        mat = d["materials"][mk]
        pbr = mat.get("pbrMetallicRoughness", {})
        t = pbr.get("baseColorTexture")
        if t is not None:
            try:
                import gltf_io
                w, h, px = gltf_io._image(d, b, d["textures"][t["index"]]["source"])
                return Image.frombytes("RGBA", (w, h), px)
            except Exception:
                pass
        c = pbr.get("baseColorFactor", [0.7, 0.7, 0.7, 1.0])
        return Image.new("RGBA", (8, 8), tuple(int(max(0.0, min(1.0, v)) * 255) for v in c))

    def _channels(self, clip):
        d, b = self.doc, self.bin
        anims = d.get("animations") or []
        if str(clip).isdigit() and int(clip) < len(anims):
            an = anims[int(clip)]
        else:
            an = next((x for x in anims if x.get("name") == clip), None)
            if an is None:
                raise SystemExit("no animation %r in %s (there are: %s)" % (clip, self.path, ", ".join(self.clips)))
        ch = {}
        for c in an["channels"]:
            s = an["samplers"][c["sampler"]]
            tt = [t[0] if isinstance(t, (tuple, list)) else t for t in _read_accessor(d, b, s["input"])]
            vv = np.array(_read_accessor(d, b, s["output"]), float)
            ch[(c["target"]["node"], c["target"]["path"])] = (np.array(tt, float), vv, s.get("interpolation", "LINEAR"))
        return ch

    @staticmethod
    def _sample(ch, node, path, t):
        if (node, path) not in ch:
            return None
        T, V, mode = ch[(node, path)]
        if mode == "CUBICSPLINE":
            V = V.reshape(len(T), 3, -1)[:, 1]
        if t <= T[0]:
            return V[0]
        if t >= T[-1]:
            return V[-1]
        i = int(np.searchsorted(T, t)) - 1
        w = (t - T[i]) / (T[i + 1] - T[i]) if mode != "STEP" else 0.0
        a, c = V[i], V[i + 1]
        if path == "rotation":
            if a @ c < 0:
                c = -c
            q = a * (1 - w) + c * w
            return q / np.linalg.norm(q)
        return a * (1 - w) + c * w

    def _world(self, node, t, memo, ch=None):
        if node in memo:
            return memo[node]
        n = self.doc["nodes"][node]
        if ch is not None and any((node, p) in ch for p in ("translation", "rotation", "scale")):
            L = _trs(n, self._sample(ch, node, "translation", t), self._sample(ch, node, "rotation", t),
                     self._sample(ch, node, "scale", t))
        else:
            L = _trs(n)
        M = self._world(self.gpar[node], t, memo, ch) @ L if node in self.gpar else L
        memo[node] = M
        return M

    def _pose(self, j, t, memo, ch):
        M = self._world(j, t, memo, ch)
        R, P = _rp(M)
        if j in self.piv:                    # the joint sits at the mesh's middle (moves with the node)
            P = M[:3, :3] @ self.piv[j] + M[:3, 3]
        return R, P

    def duration(self, clip):
        ch = self._channels(clip)
        return max([float(T[-1]) for T, V, m in ch.values()] + [0.0])

    def world_poses(self, clip):
        """[[(R, P) per node] per frame at 60 fps] in the glTF world"""
        ch = self._channels(clip)
        dur = max([float(T[-1]) for T, V, m in ch.values()] + [0.0])
        nf = max(2, int(round(dur * FPS)) + 1)
        out = []
        moved = set()
        for f in range(nf):
            memo = {}
            out.append([(np.eye(3), np.zeros(3)) if j is None else self._pose(j, f / FPS, memo, ch) for j in self.nodes])
        # joints whose distance to their parent changes: the game can't move them (only the root moves)
        for k in range(1, len(self.nodes)):
            p = self.parent[k]
            if p <= 0:
                continue
            L0 = np.linalg.norm(self.Pb[k] - self.Pb[p])
            for fr in out[::max(1, nf // 20)]:
                if abs(np.linalg.norm(fr[k][1] - fr[p][1]) - L0) > max(0.01, 0.05 * L0):
                    moved.add(self.names[k])
                    break
        self.moved_joints = sorted(moved)
        return out

    # ---- building
    def framelist(self):
        """(FrameList chunk, hierarchy nodes) like Mileena's MIL_VEIL: clump root frame, a frame holding the
        hierarchy (id -1), then one frame per joint (HAnim ids 1..N in node order), identity rotations"""
        n = len(self.nodes)
        kids = [[c for c in range(n) if self.parent[c] == k] for k in range(n)]
        recs = struct.pack("<12f2i", 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, -1, 3)
        recs += struct.pack("<12f2i", 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 3)
        for k in range(n):
            p = self.parent[k]
            P = self.Pb[k] - (self.Pb[p] if p >= 0 else 0.0)
            recs += struct.pack("<12f2i", 1, 0, 0, 0, 1, 0, 0, 0, 1, *[float(x) for x in P], (p + 2) if p >= 0 else 1, 3)
        nodes = []
        for k in range(n):
            p = self.parent[k]
            sib = kids[p] if p >= 0 else [c for c in range(n) if self.parent[c] < 0]
            fl = (2 if (sib and sib[-1] != k) or p < 0 else 0) | (1 if not kids[k] else 0)
            nodes.append((k + 1, k, fl))
        hier = struct.pack("<5I", 0x100, 0xFFFFFFFF, n, 0, 0x24) + b"".join(struct.pack("<3I", *x) for x in nodes)
        exts = mkd_model.chunk(0x03, b"") + mkd_model.chunk(0x03, mkd_model.chunk(0x11E, hier))
        for k in range(n):
            exts += mkd_model.chunk(0x03, mkd_model.chunk(0x11E, struct.pack("<3I", 0x100, k + 1, 0)))
        fl_chunk = mkd_model.chunk(0x0E, mkd_model.chunk(0x01, struct.pack("<I", n + 2) + recs) + exts)
        par = mkd_model.hanim_parents_rw(nodes)
        assert par == self.parent, (par, self.parent)
        return fl_chunk, nodes

    def geo(self, texnames):
        class G:
            pass
        g = G()
        g.pos, g.nrm, g.uv = self.pos, self.nrm, [self.uv]
        g.mats = [{"tex": t, "color": b"\xb4\xb4\xb4\xff"} for t in texnames]
        g.meshes = [(m, [a, b, c]) for a, b, c, m in self.tris]
        g.bidx = self.joints
        g.bw = self.weights
        g.nbones = len(self.nodes)
        g.skin_is_node_index = True
        g.invmat = [mkd_model.inv_matrix((1, 0, 0, 0, 1, 0, 0, 0, 1), tuple(self.Pb[k])) for k in range(len(self.nodes))]
        return g

    def sphere(self):
        """bounding sphere round the object's origin wide enough for everywhere the mesh goes. The game culls a
        prop by its geometry sphere at the object (the fighter's feet / the fatality origin), not where the clip
        has moved the joints: a cabinet from the fatality's own scene, 5 m up and beside the origin in its bind
        pose, was never drawn while it fell onto the opponent."""
        P = np.array(self.pos, float) if self.pos else np.zeros((1, 3))
        far = float(np.max(np.linalg.norm(P, axis=1)))
        return (0.0, 1.0, 0.0), max(12.0, 2.0 * far + 6.0)

    def build_item(self, template_item, texnames, log=print):
        fl, nodes = self.framelist()
        fw = {k + 1: ((1, 0, 0, 0, 1, 0, 0, 0, 1), tuple(float(x) for x in self.Pb[k])) for k in range(len(self.nodes))}
        src_item = b"\0" * 8 + mkd_model.chunk(0x10, mkd_model.chunk(0x01, struct.pack("<3I", 0, 0, 0)) + fl)
        item, info = mkd_model.build_item(template_item, src_item, src={"geos": [self.geo(texnames)]},
                                          src_framelist=(fl, nodes), src_fw=fw, src_skeleton=True, log=lambda *a: None,
                                          sphere=self.sphere())
        item = bytearray(item)
        k = item.find(struct.pack("<I", 0x895302))
        if k >= 0:
            struct.pack_into("<I", item, k + 16, 0)        # part 0: the weapon template's part 1 is hidden outside weapon styles
        log("skinned prop: %d joints, %d verts, %d materials" % (len(self.nodes), info["nv"], len(texnames)))
        return bytes(item)

    # ---- clips
    def _joint_worlds(self, fr, f, mapping, held):
        """world (R, P) of every joint in the game's terms (identity binds) for one sampled frame: free = in the
        mapped space (the performer's frame, metres), joint 0 solved so the root joint lands where the clip has it;
        held = in the prop's own space, root joint at its bind place, joint 0 at the origin"""
        n = len(self.nodes)
        Mp, Mr, s = mapping if mapping else (lambda p, f=0: p, lambda R, f=0: R, 1.0)
        r = self.root
        out = [None] * n
        Rr = fr[r][0] @ self.Rb[r].T
        for k in range(1, n):
            R = fr[k][0] @ self.Rb[k].T
            if held:
                out[k] = (Rr.T @ R, self.Pb[r] + Rr.T @ (fr[k][1] - fr[r][1]))
            else:
                out[k] = (Mr(R, f), Mp(fr[k][1], f))
        if held:
            out[0] = (np.eye(3), np.zeros(3))
        else:
            # joint 0 stays unturned: the game does not apply a turn on a prop's top joint (it takes the object's
            # yaw), so the root joint carries the whole world turn and its bind offset is not turned. With joint 0
            # turned, a prop placed away from the scene origin (the cabinet 0.9 m beside the performer's scene
            # spot, 5 m up) landed 90 degrees off, beside the performer instead of on the opponent
            out[0] = (np.eye(3), out[r][1] - s * (self.Pb[r] - self.Pb[0]))
        return out

    def clip_record(self, clip, mapping=None, held=False, name=None):
        """clip -> (MKA3 record, frames). mapping = (point fn(p, k), rotation fn(R, k), scale): the glTF world into
        the performer's frame (custom_fatality.scene_map), root track divided by the scale (the game scales the
        object). held: the prop stays where it is (on a bone / stuck): only the joints below its root joint move"""
        poses = self.world_poses(clip)
        nf = len(poses) - 1
        n = len(self.nodes)
        s = mapping[2] if mapping else 1.0
        rots = {k: [] for k in range(n)}
        root = []
        for f, fr in enumerate(poses):
            jw = self._joint_worlds(fr, f, mapping, held)
            for k in range(n):
                p = self.parent[k]
                rots[k].append(mat_q(jw[p][0].T @ jw[k][0]) if p >= 0 else mat_q(jw[k][0]))
            root.append(jw[0][1] / s)
        body = []
        keys = b"".join(struct.pack("<H3h", f, *[int(round(max(-32.0, min(32.0, float(c))) * 1000)) for c in P])
                        for f, P in enumerate(root))
        body.append((1, 0, keys))
        for k in range(n):
            prev, out = None, b""
            for f, q in enumerate(rots[k]):
                if prev is not None and q @ prev < 0:
                    q = -q
                prev = q
                out += struct.pack("<H", f) + pack_q(q)
            body.append((4, k, out))
        return mka_record(name or ("%s.mka" % clip)[:19], nf, body), nf

    def pose_at(self, clip_poses, f, mapping=None, held=False):
        """joint world (R, P) at frame f for the preview: the same numbers the game evaluates (identity binds),
        in the performer's frame (mapping) or the prop's own space (held: model origin = where it is held)"""
        f = max(0, min(int(round(f)), len(clip_poses) - 1))
        return self._joint_worlds(clip_poses[f], f, mapping, held)

    def parts(self, joint_world=None):
        """preview parts [{pos, nrm, uv, tris, image, tex}] (fat_prop_models' format) posed by joint world (R, P)
        (None = as built)"""
        if joint_world is None:
            joint_world = [(np.eye(3), self.Pb[k]) for k in range(len(self.nodes))]
        pos = self.skin(joint_world)
        nrm = self.skin([(R, np.zeros(3)) for R, P in joint_world], np.array(self.nrm, float), normals=True)
        uv = np.array(self.uv, float)
        out = []
        for m, img in enumerate(self.mats):
            tris = [(a, b, c) for a, b, c, mm in self.tris if mm == m]
            if tris:
                out.append({"pos": pos, "nrm": nrm, "uv": uv, "tris": np.array(tris, np.int64),
                            "image": img, "tex": "%s_%d" % (os.path.basename(self.path), m)})
        return out

    def skin(self, joint_world, V=None, normals=False):
        """CPU skinning: vertex positions for joint world transforms (identity binds: v -> R (v - Pb) + P);
        normals=True: V are directions (only turned)"""
        V = np.array(self.pos, float) if V is None else V
        out = np.zeros_like(V)
        J = np.array(self.joints, int)
        W = np.array(self.weights, float)
        W = W / np.maximum(W.sum(1, keepdims=True), 1e-9)
        for c in range(4):
            for k in set(J[:, c].tolist()):
                m = (J[:, c] == k) & (W[:, c] > 0)
                if not m.any():
                    continue
                R, P = joint_world[k]
                if normals:
                    out[m] += W[m, c:c + 1] * (V[m] @ np.asarray(R).T)
                else:
                    out[m] += W[m, c:c + 1] * ((V[m] - self.Pb[k]) @ np.asarray(R).T + np.asarray(P))
        return out


def mka_record(name, nf, tracks):
    """MKA3 record from [(type, bone, key bytes)]"""
    head = bytearray(0x3C)
    head[0:4] = b"MKA\x03"
    nm = name.encode()[:19]
    head[4:4 + len(nm)] = nm
    struct.pack_into("<I", head, 0x18, nf)
    struct.pack_into("<I", head, 0x1C, len(tracks))
    pos = 0x3C + 12 * (len(tracks) + 1)
    table, body = b"", b""
    for ty, bone, data in tracks:
        table += struct.pack("<3I", ty, bone, pos + len(body))
        body += data
        while len(body) % 4:
            body += b"\0"
    table += struct.pack("<3I", 0, 0, pos + len(body))
    rec = bytearray(bytes(head) + table + body)
    struct.pack_into("<I", rec, 0x20, mka_convert.state_size(bytes(rec)))
    return bytes(rec)


def template_item(art):
    import add_special
    d = open(os.path.join(art, TEMPLATE[0]), "rb").read()
    return next(b for t, n, b in add_special.sec_items(ces.top_chunks(d)[2][1]) if n == TEMPLATE[1])


def scene_props(d):
    """unskinned mesh nodes with object animation (on the node or a parent) in a file that also holds skinned
    fighters: a fatality's own Blender scene with its props (the arcade cabinet next to the two fighters). Those
    meshes are the prop; the fighters are not part of it."""
    nodes = d.get("nodes", [])
    if not any("skin" in n and "mesh" in n for n in nodes):
        return []
    par = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    moving = {c["target"].get("node") for a in d.get("animations") or [] for c in a.get("channels", [])}
    out = []
    for i, n in enumerate(nodes):
        if "mesh" not in n or "skin" in n:
            continue
        q = i
        while q is not None and q not in moving:
            q = par.get(q)
        if q is not None:
            out.append(i)
    return out


def is_rigged(path):
    """an armature, or object animation (clips on the mesh nodes or their parents): built as a prop with joints"""
    try:
        d, _ = read_glb(path)
    except Exception:
        return False
    if any("skin" in n and "mesh" in n for n in d.get("nodes", [])):
        return True
    return bool(d.get("animations"))


def main(a):
    if a[:1] == ["info"] and len(a) == 2:
        r = Rig(a[1])
        print("%d joints: %s" % (len(r.nodes), ", ".join("%s<-%s" % (n, r.names[p] if p >= 0 else "-")
                                                        for n, p in zip(r.names, r.parent))))
        print("%d verts, %d triangles, %d materials; clips: %s" % (len(r.pos), len(r.tris), len(r.mats),
                                                                 ", ".join("%s (%.2f s)" % (c, r.duration(c)) for c in r.clips)))
    elif a[:1] == ["clip"] and len(a) >= 4:
        r = Rig(a[1])
        rec, nf = r.clip_record(a[2], held="--held" in a)
        open(a[3], "wb").write(rec)
        print("%s: %d frames, %d bytes%s" % (a[3], nf, len(rec), ("; joints that move apart (dropped): %s" % r.moved_joints)
                                            if r.moved_joints else ""))
    elif a[:1] == ["build"] and len(a) >= 5:
        import prop_model
        prop_model.build(a[1], a[2], a[3], a[4], texname=a[a.index("--texname") + 1] if "--texname" in a else None)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
