#!/usr/bin/env python3
"""Auto-rig a static model (OBJ or unskinned glTF) onto a game fighter's skeleton.

  1. the model is turned to face the template's way (+z), scaled to the template's height and put on
     its feet; left / right are told apart from the facing
  2. the template skeleton is fitted to the model: each arm chain (shoulder down) is turned so it points
     where the model's arm points (T-pose, A-pose or anything between), the legs are spread to the
     model's hip width. The fitted skeleton becomes the model's bind pose (new inverse bind matrices);
     the game's animations then move the model's arms along its own bones
  3. weights are transferred from the template's own skin: its mesh is posed into the fitted skeleton,
     and every model vertex takes the weights of its nearest template vertices (inverse distance)

usage: autorig.py <model.obj|.glb> <template fighter.ssf> <out.glb|out.ssf> [--map MAT=TEXSLOT ...] [--keep-facing]
  out.glb = rigged model to fine-tune in Blender (then gltf_io.py build); out.ssf = straight to a game file.
  textures (map_Kd of the OBJ materials / glTF base colour) are written into the template's texture items: the biggest
  images go into the biggest slots, or as given with --map <material>=<template texture name>.
Pure Python (numpy is used when present).
"""
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path[:0] = [os.path.join(HERE, "..", d) for d in ("mkda", "ssf", "gc")]
import mkd_geo      # noqa: E402
import mkd_model    # noqa: E402
import mkda_rw      # noqa: E402


# ----------------------------------------------------------------- model loading
class Model:
    """pos/nrm/uv per vertex (uv with v going down, as the game), tris [(a,b,c, material name)],
    textures {material: PIL image}"""
    def __init__(self):
        self.pos, self.nrm, self.uv, self.tris, self.textures = [], [], [], [], {}
        self.src_v = []          # OBJ vertex of each model vertex
        self.skin = None         # the model's own skin (<model>.skin.json): {"joints", "verts"}


def load_obj(path):
    m = Model()
    V, VT, VN = [], [], []
    vid = {}
    mat = "default"
    pics = {}
    folder = os.path.dirname(path)
    for line in open(path, encoding="latin1"):
        p = line.split()
        if not p:
            continue
        if p[0] == "v":
            V.append(tuple(float(x) for x in p[1:4]))
        elif p[0] == "vt":
            VT.append((float(p[1]), float(p[2]) if len(p) > 2 else 0.0))
        elif p[0] == "vn":
            VN.append(tuple(float(x) for x in p[1:4]))
        elif p[0] == "usemtl":
            mat = " ".join(p[1:])
        elif p[0] == "mtllib":
            cur = None
            mp = os.path.join(folder, " ".join(p[1:]))
            if os.path.exists(mp):
                for l2 in open(mp, encoding="latin1"):
                    q = l2.split()
                    if q and q[0] == "newmtl":
                        cur = " ".join(q[1:])
                    elif q and q[0] == "map_Kd" and cur:
                        tp = os.path.join(folder, q[-1])
                        if os.path.exists(tp):
                            from PIL import Image
                            if tp not in pics:
                                pics[tp] = Image.open(tp).convert("RGBA")
                            m.textures[cur] = pics[tp]
        elif p[0] == "f":
            idx = []
            for c in p[1:]:
                k = c.split("/")
                vi = int(k[0]); vi = vi - 1 if vi > 0 else len(V) + vi
                ti = int(k[1]) if len(k) > 1 and k[1] else None
                ti = None if ti is None else (ti - 1 if ti > 0 else len(VT) + ti)
                ni = int(k[2]) if len(k) > 2 and k[2] else None
                ni = None if ni is None else (ni - 1 if ni > 0 else len(VN) + ni)
                key = (vi, ti, ni)
                if key not in vid:
                    vid[key] = len(m.pos)
                    m.pos.append(V[vi])
                    m.src_v.append(vi)
                    u, v = VT[ti] if ti is not None else (0.0, 0.0)
                    m.uv.append((u, 1.0 - v))                 # OBJ v goes up, the game's down
                    m.nrm.append(VN[ni] if ni is not None else None)
                idx.append(vid[key])
            for j in range(1, len(idx) - 1):
                m.tris.append((idx[0], idx[j], idx[j + 1], mat))
    _fill_normals(m)
    sk = os.path.splitext(path)[0] + ".skin.json"
    if os.path.exists(sk):
        import json
        m.skin = json.load(open(sk))
        if len(m.skin.get("verts", ())) != len(V):
            m.skin = None
    return m


def load_glb(path):
    """unskinned (or skinned: the skin is ignored) glTF binary -> Model, node transforms applied"""
    import gltf_io
    doc, binary = gltf_io.read_glb(path)
    from PIL import Image
    import io
    m = Model()
    nodes = doc["nodes"]
    par = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            par[c] = i

    def local(n):
        if "matrix" in n:
            M = n["matrix"]
            return (M[0], M[1], M[2], M[4], M[5], M[6], M[8], M[9], M[10]), (M[12], M[13], M[14])
        x, y, z, w = n.get("rotation", (0, 0, 0, 1))
        sx, sy, sz = n.get("scale", (1, 1, 1))
        R = (1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w),
             2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w),
             2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y))
        R = (R[0] * sx, R[1] * sx, R[2] * sx, R[3] * sy, R[4] * sy, R[5] * sy, R[6] * sz, R[7] * sz, R[8] * sz)
        return R, tuple(n.get("translation", (0, 0, 0)))

    def world(i):
        R, P = local(nodes[i])
        while i in par:
            i = par[i]
            R2, P2 = local(nodes[i])
            P = xform(P, R2, P2)
            R = mul3(R, R2)
        return R, P
    imgs = {}
    for ni, n in enumerate(nodes):
        if "mesh" not in n:
            continue
        R, P = world(ni) if "skin" not in n else ((1, 0, 0, 0, 1, 0, 0, 0, 1), (0, 0, 0))
        for p in doc["meshes"][n["mesh"]]["primitives"]:
            at = p["attributes"]
            base = len(m.pos)
            V = gltf_io._read_accessor(doc, binary, at["POSITION"])
            m.pos += [xform(v, R, P) for v in V]
            if "NORMAL" in at:
                m.nrm += [_norm(xform(v, R, (0, 0, 0))) for v in gltf_io._read_accessor(doc, binary, at["NORMAL"])]
            else:
                m.nrm += [None] * len(V)
            m.uv += gltf_io._read_accessor(doc, binary, at["TEXCOORD_0"]) if "TEXCOORD_0" in at else [(0.0, 0.0)] * len(V)
            mat = doc["materials"][p["material"]] if "material" in p else {"name": "default"}
            mname = mat.get("name", "mat%d" % p.get("material", 0))
            t = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
            if t is not None and mname not in m.textures:
                src = doc["textures"][t["index"]].get("source")
                if src is not None and src not in imgs:
                    w, h, rgba = gltf_io._image(doc, binary, src)
                    imgs[src] = Image.frombytes("RGBA", (w, h), rgba)
                if src is not None:
                    m.textures[mname] = imgs[src]
            idx = gltf_io._read_accessor(doc, binary, p["indices"]) if "indices" in p else list(range(len(V)))
            for k in range(0, len(idx) - 2, 3):
                m.tris.append((base + idx[k], base + idx[k + 1], base + idx[k + 2], mname))
    _fill_normals(m)
    return m


def load_model(path, mesh=None):
    """OBJ (+ <model>.skin.json), or glTF: a skinned glTF goes through import_skinned.py first, so the model's own
    weights are kept for every joint the auto-rig can name (humanoid / japanese / plain-word joint names, import_skinned.py)"""
    if path.lower().endswith((".glb", ".gltf")):
        if _glb_has_skin(path):
            import tempfile
            import import_skinned
            obj = os.path.join(tempfile.mkdtemp(), "model.obj")
            import_skinned.convert(path, obj, mesh)
            return load_obj(obj)
        return load_glb(path)
    return load_obj(path)


def _glb_has_skin(path):
    import gltf_io
    doc, _ = gltf_io.read_glb(path)
    return any("skin" in n and "mesh" in n for n in doc.get("nodes", []))


def _fill_normals(m):
    if all(n is not None for n in m.nrm):
        return
    acc = [[0.0, 0.0, 0.0] for _ in m.pos]
    for a, b, c, _ in m.tris:
        A, B, C = m.pos[a], m.pos[b], m.pos[c]
        u = [B[k] - A[k] for k in range(3)]
        v = [C[k] - A[k] for k in range(3)]
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        for i in (a, b, c):
            for k in range(3):
                acc[i][k] += n[k]
    for i, n in enumerate(m.nrm):
        if n is None:
            m.nrm[i] = _norm(acc[i])


def _norm(v):
    l = math.sqrt(sum(x * x for x in v)) or 1.0
    return tuple(x / l for x in v)


# ----------------------------------------------------------------- small math (RW row vectors)
def xform(p, R, P):
    return tuple(p[0] * R[j] + p[1] * R[3 + j] + p[2] * R[6 + j] + P[j] for j in range(3))


def rot_between(a, b):
    """3x3 rows (row-vector convention: v' = v R) turning direction a onto b"""
    a, b = _norm(a), _norm(b)
    c = sum(a[k] * b[k] for k in range(3))
    ax = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    s = math.sqrt(sum(x * x for x in ax))
    if s < 1e-8:
        return (1, 0, 0, 0, 1, 0, 0, 0, 1)
    x, y, z = (q / s for q in ax)
    t = 1 - c
    # column-vector rotation M, row-vector form is its transpose
    M = (t * x * x + c, t * x * y - s * z, t * x * z + s * y,
         t * x * y + s * z, t * y * y + c, t * y * z - s * x,
         t * x * z - s * y, t * y * z + s * x, t * z * z + c)
    return (M[0], M[3], M[6], M[1], M[4], M[7], M[2], M[5], M[8])


def mul3(A, B):
    return tuple(sum(A[3 * i + k] * B[3 * k + j] for k in range(3)) for i in range(3) for j in range(3))


# ----------------------------------------------------------------- the rig
def children_of(nodes):
    par = mkd_model.hanim_parents_rw(nodes)
    ch = {i: [] for i in range(len(nodes))}
    for i, p in enumerate(par):
        if p >= 0:
            ch[p].append(i)
    return par, ch


def subtree(ch, i):
    out, st = [], [i]
    while st:
        k = st.pop()
        out.append(k)
        st += ch[k]
    return out


def arm_roots(body):
    """(node index of the upper arm, of the wrist) for the +x and the -x arm of a T-pose template.
    Upper arm = first node down the chain whose joint is outside the clavicle; wrist = the joint on the
    chain farthest from it before the hand spreads into fingers."""
    bw = body.bind_world()
    pos = [bw[n[0] & 0xFFFF][1] for n in body.nodes]
    par, ch = children_of(body.nodes)
    out = {}
    for side in (1, -1):
        # the node with the largest x*side whose parent chain stays at shoulder height = finger tip;
        # walk up: wrist = the first ancestor with one child that is far from the tip
        tip = max(range(len(pos)), key=lambda i: side * pos[i][0])
        chain = []
        k = tip
        while k >= 0:
            chain.append(k)
            k = par[k]
        chain.reverse()                       # root ... tip
        upper = next(k for k in chain if side * pos[k][0] > 0.15)
        # wrist: last chain joint with exactly one child (fingers branch after it)
        wrist = upper
        for k in chain[chain.index(upper):]:
            if len(ch[k]) > 1:
                wrist = k
                break
            wrist = k
        out[side] = (upper, wrist)
    return out, pos, par, ch


def _vote(pairs):
    v = sum((1 if d > 0 else -1) for d in pairs if abs(d) > 0.01)
    return None if v == 0 else (1 if v > 0 else -1)


def skeleton_facing(skin):
    """+1 / -1 = the model faces +z / -z by its named joints (import_skinned's names), None = can't tell"""
    if not skin:
        return None
    J = {j["name"].lower(): j["pos"] for j in skin.get("joints", [])}
    d = []
    for s in "lr":
        if s + "phalanges" in J and s + "metatarsal" in J:          # toes in front of the ankle
            d.append(J[s + "phalanges"][2] - J[s + "metatarsal"][2])
        if s + "_thumb1" in J and s + "wrist" in J:                 # thumbs forward in a T-pose
            d.append(J[s + "_thumb1"][2] - J[s + "wrist"][2])
    for a, b in (("lwrist", "rwrist"), ("lfemur", "rfemur"), ("lhumerus", "rhumerus")):
        if a in J and b in J:                                        # facing +z: the left side is at +x
            d.append(J[a][0] - J[b][0])
    return _vote(d)


def template_facing(body):
    """same from the fighter's bind pose (bones 0x1007/0x100A ankle/toe, 0x1008/0x100B)"""
    try:
        bw = body.bind_world()
        P = {i & 0xFFFF: bw[i & 0xFFFF][1] for i in (0x1007, 0x100A, 0x1008, 0x100B, 0x1001, 0x1002)}
    except Exception:
        return None
    d = [P[0x100A][2] - P[0x1007][2], P[0x100B][2] - P[0x1008][2]]
    return _vote(d)


def fit(model, body, keep_facing=False, log=print):
    """Turn / scale the model onto the template; returns the fitted bind world {node index: (R, P)}."""
    tp = body.geo.pos
    ty0, ty1 = min(p[1] for p in tp), max(p[1] for p in tp)
    P = model.pos
    y0, y1 = min(p[1] for p in P), max(p[1] for p in P)
    # facing: the feet stick out to the front (toes); compare the low vertices' z spread
    def toe_dir(pts, ylo, yh):
        low = [p for p in pts if p[1] < ylo + 0.04 * yh]
        zc = sorted(p[2] for p in pts)[len(pts) // 2]
        return sum(p[2] - zc for p in low) / max(1, len(low))
    flip = False
    if not keep_facing:
        # the model's own skeleton says it best (toes / thumbs forward, left side); the mesh's toes are a guess
        # that fails for boots that stick out at the heel as far as at the front
        mdir = skeleton_facing(model.skin)
        tdir = template_facing(body)
        how = "skeleton"
        if mdir is None:
            mdir, how = (1 if toe_dir(P, y0, y1 - y0) > 0 else -1), "feet"
        if tdir is None:
            tdir = 1 if toe_dir(tp, ty0, ty1 - ty0) > 0 else -1
        flip = mdir != tdir
        log("facing from the %s: model %s, fighter %s" % (how, "+z" if mdir > 0 else "-z", "+z" if tdir > 0 else "-z"))
    s = (ty1 - ty0) / (y1 - y0)
    xc = (min(p[0] for p in P) + max(p[0] for p in P)) / 2
    zc = sum(p[2] for p in P) / len(P)
    tzc = sum(p[2] for p in tp) / len(tp)
    out = []
    for x, y, z in P:
        x, z = x - xc, z - zc
        if flip:
            x, z = -x, -z
        out.append((x * s, (y - y0) * s + ty0, z * s + tzc))
    model.pos = out
    if model.skin:
        for j in model.skin["joints"]:
            x, y, z = j["pos"]
            x, z = x - xc, z - zc
            if flip:
                x, z = -x, -z
            j["fit"] = (x * s, (y - y0) * s + ty0, z * s + tzc)
    if flip:
        model.nrm = [(-n[0], n[1], -n[2]) for n in model.nrm]
    log("model: %d vertices, %d triangles, scale %.4f%s" % (len(out), len(model.tris), s, ", turned to face +z" if flip else ""))

    # ---- fit the arms
    bw = body.bind_world()
    world = {i: bw[n[0] & 0xFFFF] for i, n in enumerate(body.nodes)}
    roots, pos, par, ch = arm_roots(body)
    for side, (upper, wrist) in roots.items():
        sh = pos[upper]
        reach = pos[wrist][0] * side - sh[0] * side
        # the model's arm: vertices beyond the shoulder, above the hips; hand = farthest 3% from the
        # shoulder joint among them
        arm = [p for p in out if side * p[0] > side * sh[0] + 0.05 * reach and p[1] > sh[1] - 0.9 * reach]
        if len(arm) < 20:
            log("  arm %+d: not found, left as is" % side)
            continue
        d = sorted(arm, key=lambda p: -sum((p[k] - sh[k]) ** 2 for k in range(3)))
        far = d[:max(5, len(d) // 33)]
        hand = tuple(sum(p[k] for p in far) / len(far) for k in range(3))
        own = skin_joint(model, body.nodes[wrist][0] & 0xFFFF)
        if own:
            hand = own                                   # the model's own wrist joint
        want = tuple(hand[k] - sh[k] for k in range(3))
        have = tuple(pos[wrist][k] - sh[k] for k in range(3))
        R = rot_between(have, want)
        ang = math.degrees(math.acos(max(-1, min(1, sum(_norm(have)[k] * _norm(want)[k] for k in range(3))))))
        log("  arm %+d: turned %.0f degrees down to the model's arm" % (side, ang))
        for k in subtree(ch, upper):
            r, p = world[k]
            # rotate about the shoulder joint: p' = (p - sh) R + sh, r' = r R
            q = tuple(p[j] - sh[j] for j in range(3))
            q = xform(q, R, (0, 0, 0))
            world[k] = (mul3(r, R), tuple(q[j] + sh[j] for j in range(3)))
    return world


def transfer_weights(model, body, fitted, k=6, log=print):
    """per model vertex: [(node index, weight)] x <= 3, from the template's skin posed into `fitted`"""
    g = body.geo
    bw = body.bind_world()
    old = {i: bw[n[0] & 0xFFFF] for i, n in enumerate(body.nodes)}
    inv_old = {i: _inv(*old[i]) for i in old}
    # posed template vertices
    src = []
    for vi, p in enumerate(g.pos):
        acc = [0.0, 0.0, 0.0]
        for b, w in zip(g.bidx[vi], g.bw[vi]):
            if w <= 0:
                continue
            q = xform(xform(p, *inv_old[b]), *fitted[b])
            for j in range(3):
                acc[j] += w * q[j]
        src.append((tuple(acc), [(b, w) for b, w in zip(g.bidx[vi], g.bw[vi]) if w > 0]))
    cell = 0.05
    grid = {}
    for i, (p, _) in enumerate(src):
        grid.setdefault(tuple(int(math.floor(c / cell)) for c in p), []).append(i)
    res = []
    for p in model.pos:
        c = [int(math.floor(x / cell)) for x in p]
        r, cand = 0, []
        while len(cand) < k and r < 40:
            cand = [i for dx in range(-r, r + 1) for dy in range(-r, r + 1) for dz in range(-r, r + 1)
                    for i in grid.get((c[0] + dx, c[1] + dy, c[2] + dz), ())]
            r += 1
        best = sorted(cand, key=lambda i: sum((src[i][0][j] - p[j]) ** 2 for j in range(3)))[:k]
        acc = {}
        for i in best:
            d = math.sqrt(sum((src[i][0][j] - p[j]) ** 2 for j in range(3))) + 1e-4
            for b, w in src[i][1]:
                acc[b] = acc.get(b, 0.0) + w / (d * d)
        top = sorted(acc.items(), key=lambda x: -x[1])[:3]
        tot = sum(w for _, w in top) or 1.0
        res.append([(b, w / tot) for b, w in top])
    log("weights: from %d template vertices" % len(src))
    return res


# ----------------------------------------------------------------- the model's own skin
# joint names of other games' skeletons -> Deception's standard bones (+x = the fighter's left)
SKIN_NAMES = {
    "pelvis": 0x1000, "hips": 0x1000, "vertebrae1": 0x1003, "vertebrae2": 0x1003, "vertebrae3": 0x1006,
    "vertebrae4": 0x1009, "spine": 0x1003, "spine1": 0x1006, "spine2": 0x1009, "chest": 0x1009,
    "neck": 0x100D, "head": 0x1010, "jaw": 0x0001,
    "lclavicle": 0x100C, "lhumerus": 0x100F, "lradius": 0x1014, "lwrist": 0x1018,
    "rclavicle": 0x100E, "rhumerus": 0x1011, "rradius": 0x1015, "rwrist": 0x1019,
    "lfemur": 0x1001, "ltibia": 0x1004, "lmetatarsal": 0x1007, "lphalanges": 0x100A,
    "rfemur": 0x1002, "rtibia": 0x1005, "rmetatarsal": 0x1008, "rphalanges": 0x100B,
}
FINGER = ("index", "ring", "middle", "pinky", "thumb")


def _skin_target(name):
    """Deception bone id for a joint name, "finger:<hand id>" for finger joints, None = not a body joint"""
    n = name.lower()
    if n in SKIN_NAMES:
        return SKIN_NAMES[n]
    if n[:1] in "lr" and any(f in n for f in FINGER):
        return "finger:%d" % (0x1018 if n[0] == "l" else 0x1019)
    return None


LR = {0x100C: 0x100E, 0x100F: 0x1011, 0x1014: 0x1015, 0x1018: 0x1019, 0x1001: 0x1002, 0x1004: 0x1005,
      0x1007: 0x1008, 0x100A: 0x100B}
LR.update({v: k for k, v in list(LR.items())})


def _sided(j, t):
    """left/right by where the fitted joint is (+x = the fighter's left), not by its name: the source game's
    left may be the other side after fitting"""
    p = j.get("fit")
    if p is None or abs(p[0]) < 0.02:
        return t
    left = p[0] > 0
    if isinstance(t, str):
        return "finger:%d" % (0x1018 if left else 0x1019)
    if t in LR and (t in (0x100C, 0x100F, 0x1014, 0x1018, 0x1001, 0x1004, 0x1007, 0x100A)) != left:
        return LR[t]
    return t


def skin_joint(model, hid):
    """fitted position of the model's own joint that maps to Deception bone `hid`, or None"""
    if not model.skin:
        return None
    for j in model.skin["joints"]:
        if "fit" in j and _sided(j, _skin_target(j["name"])) == hid:
            return j["fit"]
    return None


def skin_lengths(model, body, fitted, log=print):
    """stretch the fitted skeleton's limb segments to the model's own joint distances (a mapped joint and its
    nearest mapped ancestor; bones in between scale the same, bones below keep their offsets)"""
    par, ch = children_of(body.nodes)
    mapped = {}
    for hid in list(SKIN_NAMES.values()) + list(LR):
        p = skin_joint(model, hid)
        i = next((k for k, n in enumerate(body.nodes) if n[0] & 0xFFFF == hid), None)
        if p is not None and i is not None:
            mapped[i] = p
    # finger bones: the model's own knuckles / finger joints (same finger, same place along it; finger_chains), so a
    # curled hand bends the model's fingers where they really bend (a test model: knuckles 6 cm past the base's)
    fing = finger_targets(model, body, fitted, ch)
    mapped.update(fing)
    # aim each leg at the model's own ankle (turn the thigh's subtree about the hip), as fit() does for arms
    fitted = dict(fitted)
    for hip, ankle in ((0x1001, 0x1007), (0x1002, 0x1008)):
        hi = next((k for k, n in enumerate(body.nodes) if n[0] & 0xFFFF == hip), None)
        ai = next((k for k, n in enumerate(body.nodes) if n[0] & 0xFFFF == ankle), None)
        if hi is None or ai is None or ai not in mapped:
            continue
        sh = fitted[hi][1]
        have = tuple(fitted[ai][1][k] - sh[k] for k in range(3))
        want = tuple(mapped[ai][k] - sh[k] for k in range(3))
        R = rot_between(have, want)
        for k in subtree(ch, hi):
            r, p = fitted[k]
            q = xform(tuple(p[j] - sh[j] for j in range(3)), R, (0, 0, 0))
            fitted[k] = (mul3(r, R), tuple(q[j] + sh[j] for j in range(3)))
    ratio = {}
    limb = {0x1014, 0x1018, 0x1015, 0x1019, 0x1004, 0x1007, 0x100A, 0x1005, 0x1008, 0x100B}
    for i in mapped:
        if body.nodes[i][0] & 0xFFFF not in limb and i not in fing:
            continue                                 # chain roots (shoulders, hips) stay where the fit put them
        a = par[i]
        while a >= 0 and a not in mapped:
            a = par[a]
        if a < 0:
            continue
        d0 = sum((fitted[i][1][k] - fitted[a][1][k]) ** 2 for k in range(3)) ** 0.5
        d1 = sum((mapped[i][k] - mapped[a][k]) ** 2 for k in range(3)) ** 0.5
        if d0 > 1e-3:
            r = max(0.6, min(1.6, d1 / d0))
            k = i
            while k != a:
                ratio[k] = r
                k = par[k]
    out = dict(fitted)
    order = sorted(range(len(body.nodes)), key=lambda i: _depth(par, i))
    for i in order:
        p = par[i]
        if p < 0:
            continue
        r = ratio.get(i, 1.0)
        off = tuple(fitted[i][1][k] - fitted[p][1][k] for k in range(3))
        out[i] = (fitted[i][0], tuple(out[p][1][k] + off[k] * r for k in range(3)))
    n = sum(1 for r in ratio.values() if abs(r - 1) > 0.01)
    log("bone lengths: %d bones stretched to the model's own joints (%d finger bones placed on its fingers)" % (n, len(fing)))
    return out


def _depth(par, i):
    d = 0
    while par[i] >= 0:
        i, d = par[i], d + 1
    return d


FINGER_ORDER = ("thumb", "index", "middle", "ring", "pinky")


def finger_chains(body, fitted, ch, hand):
    """the base skeleton's finger chains of a hand, in the order thumb, index, middle, ring, pinky, or None.
    Thumb = the chain starting nearest the wrist; the others by the distance of their first bone from the thumb's
    (the index finger is next to the thumb). Each chain = node indices from the knuckle to the tip."""
    roots = ch.get(hand, [])
    chains = []
    for r in roots:
        c, k = [r], r
        while len(ch.get(k, [])) == 1:
            k = ch[k][0]
            c.append(k)
        chains.append(c)
    if len(chains) != 5:
        return None
    dist = lambda a, b: math.sqrt(sum((a[q] - b[q]) ** 2 for q in range(3)))
    hp = fitted[hand][1]
    thumb = min(chains, key=lambda c: dist(fitted[c[0]][1], hp))
    rest = sorted((c for c in chains if c is not thumb), key=lambda c: dist(fitted[c[0]][1], fitted[thumb[0]][1]))
    return [thumb] + rest


def finger_targets(model, body, fitted, ch):
    """{base finger bone node: fitted position of the model's matching finger joint} for both hands"""
    out = {}
    if not model.skin:
        return out
    J = model.skin["joints"]
    node_of = {n[0] & 0xFFFF: i for i, n in enumerate(body.nodes)}
    for hid in (0x1018, 0x1019):
        hand = node_of.get(hid)
        chains = finger_chains(body, fitted, ch, hand) if hand is not None else None
        if not chains:
            continue
        for ji, j in enumerate(J):
            if "fit" not in j or _sided(j, _skin_target(j["name"])) != "finger:%d" % hid:
                continue
            fo = _finger_of(J, ji)
            if not fo:
                continue
            c = chains[FINGER_ORDER.index(fo[0])]
            k = min(len(c) - 1, int(fo[1] * len(c) / float(fo[2])))
            if c[k] not in out:                     # the first model joint on that bone = where it bends
                out[c[k]] = tuple(j["fit"])
    return out


def _finger_of(J, ji):
    """(finger name, segment 0.., number of segments of that finger in the model) from the model's joint names"""
    n = J[ji]["name"].lower()
    f = next((x for x in FINGER_ORDER if x in n), None)
    if f is None:
        return None
    seg, k = 0, J[ji]["parent"]
    while k >= 0 and f in J[k]["name"].lower():
        seg, k = seg + 1, J[k]["parent"]
    total = seg + 1
    kids = [i for i, j in enumerate(J) if j["parent"] == ji and f in j["name"].lower()]
    while kids:
        total += 1
        kids = [i for i, j in enumerate(J) if j["parent"] == kids[0] and f in j["name"].lower()]
    return f, seg, total


def skin_weights(model, body, fitted, auto, log=print):
    """per model vertex [(node index, weight)] x <= 3 from the model's own skin: joints mapped by name,
    fingers to the nearest finger bone of that hand, face joints to the head; joints that are not part of
    a body (cloth, kilt, hair chains) hand their share to the auto-rig's weights of that vertex"""
    J = model.skin["joints"]
    node_of = {n[0] & 0xFFFF: i for i, n in enumerate(body.nodes)}
    _, ch = children_of(body.nodes)
    target = {}
    n_fing = 0
    for ji, j in enumerate(J):
        t, k = _skin_target(j["name"]), ji
        while t is None and J[k]["parent"] >= 0 and J[k]["name"].lower()[:2] == "jo" and J[k]["name"].lower()[:5] != "joint":
            k = J[k]["parent"]                      # face joints (JOLbrowIN...) follow their parent: the head
            t = _skin_target(J[k]["name"])
        t = _sided(j, t)
        if isinstance(t, str):                      # finger: the same finger and segment of that hand
            hand = node_of.get(int(t.split(":")[1]))
            chains = finger_chains(body, fitted, ch, hand) if hand is not None else None
            fo = _finger_of(J, ji)
            if chains and fo:
                # by finger, then by place along it (a model with 3 segments on a base with 2: 0, 1, 1); nearest
                # bone by position picked neighbouring fingers on hands longer than the base's (thumb ->
                # index, pinky -> ring; fists then bent the fingers sideways, user report Jan 1 2027)
                c = chains[FINGER_ORDER.index(fo[0])]
                t = c[min(len(c) - 1, int(fo[1] * len(c) / float(fo[2])))]
                n_fing += 1
            else:
                cand = [c for c in subtree(ch, hand) if c != hand] if hand is not None else []
                p = j.get("fit")
                t = min(cand, key=lambda c: sum((fitted[c][1][q] - p[q]) ** 2 for q in range(3))) if cand and p else hand
            target[ji] = t
        elif t is not None and t in node_of:
            target[ji] = node_of[t]
        elif t is not None and 0x1010 in node_of:
            target[ji] = node_of[0x1010]
    n_auto = 0
    res = []
    for vi in range(len(model.pos)):
        acc, rest = {}, 0.0
        for jn, w in model.skin["verts"][model.src_v[vi]]:
            if jn in target:
                acc[target[jn]] = acc.get(target[jn], 0.0) + w
            else:
                rest += w
        if rest > 0:
            n_auto += 1
            for b, w in auto[vi]:
                acc[b] = acc.get(b, 0.0) + rest * w
        top = sorted(acc.items(), key=lambda x: -x[1])[:3]
        tot = sum(w for _, w in top) or 1.0
        res.append([(b, w / tot) for b, w in top])
    log("weights: the model's own skin (%s), %d joints mapped (%d finger joints by finger), %d vertices partly auto-rigged (cloth)"
        % (model.skin.get("source", "skin.json"), len(target), n_fing, n_auto))
    return res


def _inv(R, P):
    T = (R[0], R[3], R[6], R[1], R[4], R[7], R[2], R[5], R[8])
    return T, tuple(-(P[0] * T[j] + P[1] * T[3 + j] + P[2] * T[6 + j]) for j in range(3))


# ----------------------------------------------------------------- textures
def atlas_extra(model, nslots, log=print):
    """More pictures than slots: the biggest nslots-1 stay, every other one goes into one atlas picture
    (shelf-packed, 2 px edge). A material whose UVs run past 0..1 (tiled teeth, fingers) gets the picture
    repeated over its UV range inside its cell. Its vertices' UVs are moved into the cell; a vertex
    shared with another material is copied first."""
    import math as _m
    from PIL import Image
    pics = []
    for mat, im in model.textures.items():
        if all(im is not p for p in pics):
            pics.append(im)
    if len(pics) <= nslots:
        return
    pics.sort(key=lambda p: -(p.size[0] * p.size[1]))
    small = pics[nslots - 1:]
    mats = {m: im for m, im in model.textures.items() if any(im is p for p in small)}
    # each small material's UV range (v as the game: going down)
    rng = {}
    for a, b, c, mat in model.tris:
        if mat in mats:
            r = rng.setdefault(mat, [9e9, 9e9, -9e9, -9e9])
            for i in (a, b, c):
                u, v = model.uv[i]
                r[0], r[1], r[2], r[3] = min(r[0], u), min(r[1], v), max(r[2], u), max(r[3], v)
    cells = []
    for mat, im in mats.items():
        r = rng.get(mat, [0, 0, 1, 1])
        u0, v0 = _m.floor(r[0] + 1e-3), _m.floor(r[1] + 1e-3)
        nu, nv = max(1, _m.ceil(r[2] - 1e-3) - u0), max(1, _m.ceil(r[3] - 1e-3) - v0)
        w, h = im.size
        sc = 1.0
        while w * nu * sc > 256 or h * nv * sc > 256:
            sc *= 0.5
        cw, ch = max(4, int(w * sc)), max(4, int(h * sc))
        tile = im.convert("RGBA").resize((cw, ch), Image.LANCZOS) if (cw, ch) != (w, h) else im.convert("RGBA")
        cell = Image.new("RGBA", (cw * nu, ch * nv))
        for i in range(nu):
            for j in range(nv):
                cell.paste(tile, (i * cw, j * ch))
        cells.append((mat, cell, u0, v0, nu, nv))
    cells.sort(key=lambda c: -c[1].size[1])
    W = 256
    while True:
        x = y = rowh = 0
        place = {}
        for mat, cell, *_ in cells:
            cw, ch = cell.size[0] + 4, cell.size[1] + 4
            if x + cw > W:
                x, y, rowh = 0, y + rowh, 0
            place[mat] = (x + 2, y + 2)
            x, rowh = x + cw, max(rowh, ch)
        H = 1 << max(3, (y + rowh - 1).bit_length())
        if H <= W or W >= 1024:
            break
        W *= 2
    # solid background unless one of the packed pictures really has cut-out parts: a transparent background
    # made the whole atlas "see-through" (alpha test), and filtering let it eat into small cells
    cut = any(c[1].getchannel("A").getextrema()[0] < 128 for c in cells)
    atlas = Image.new("RGBA", (W, H), (0, 0, 0, 0 if cut else 255))
    for mat, cell, *_ in cells:
        px, py = place[mat]
        e = cell.resize((cell.size[0] + 4, cell.size[1] + 4), Image.NEAREST)   # edge bleed for filtering
        atlas.paste(e, (px - 2, py - 2))
        atlas.paste(cell, (px, py))
    owner = {}
    for t, (a, b, c, mat) in enumerate(model.tris):
        new = []
        for i in (a, b, c):
            if mat in mats and owner.setdefault(i, mat) != mat:
                model.pos.append(model.pos[i]); model.nrm.append(model.nrm[i]); model.uv.append(model.uv[i])
                model.src_v.append(model.src_v[i])
                i = len(model.pos) - 1
                owner[i] = mat
            new.append(i)
        model.tris[t] = (new[0], new[1], new[2], mat)
    info = {c[0]: c for c in cells}
    for i, mat in owner.items():
        if mat not in info:
            continue
        _, cell, u0, v0, nu, nv = info[mat]
        px, py = place[mat]
        u, v = model.uv[i]
        model.uv[i] = ((px + (u - u0) / nu * cell.size[0]) / W, (py + (v - v0) / nv * cell.size[1]) / H)
    for mat in mats:
        model.textures[mat] = atlas
    log("textures: %d pictures for %d slots, %d small ones packed into one %dx%d atlas" % (len(pics), nslots, len(small), W, H))


def _is_stump(tex):
    """dismemberment caps (texture "stump"): the game shows that material only once a limb is cut off, so a
    model part put into that slot is invisible"""
    return "stump" in tex.lower()


def texture_slots(body, model, mapping=None, log=print):
    """-> {model material: template texture name}, {template texture name: (w, h, RGBA)}: the biggest
    pictures go into the biggest slots unless --map says otherwise; sizes become powers of two"""
    from PIL import Image
    mapping = dict(mapping or {})
    used = [m["tex"] for m in body.materials if m["tex"] and m["tex"] in body.textures and not _is_stump(m["tex"])]
    slots = sorted(dict.fromkeys(used), key=lambda n: -len(body.textures[n]))
    pics = []
    for mat, im in model.textures.items():
        if all(im is not p for p in pics):
            pics.append(im)
    by_img = {}
    for im in sorted(pics, key=lambda p: -(p.size[0] * p.size[1])):
        given = [mapping[m] for m, p in model.textures.items() if p is im and m in mapping]
        name = given[0] if given else next((s for s in slots if s not in by_img.values()), None)
        if name is None:
            raise SystemExit("more textures than the template has slots (%d)" % len(slots))
        by_img[id(im)] = name
    mat_tex = {m: by_img.get(id(p)) for m, p in model.textures.items()}
    out = {}
    for im in pics:
        name = by_img[id(im)]
        w = 1 << max(3, min(9, round(math.log2(im.size[0]))))
        h = 1 << max(3, min(9, round(math.log2(im.size[1]))))
        pic = im.resize((w, h), Image.LANCZOS) if im.size != (w, h) else im
        out[name] = (w, h, pic.tobytes())
        log("texture %dx%d -> slot %s (%dx%d)" % (im.size[0], im.size[1], name, w, h))
    return mat_tex, out


# ----------------------------------------------------------------- build
def rig(model_path, template_path, mapping=None, keep_facing=False, log=print):
    """-> (template Body, Geo on its skeleton, fitted rest pose {HAnim id: (R, P)}, textures)"""
    ssf = open(template_path, "rb").read()
    body = mkd_geo.Body(ssf)
    model = load_model(model_path)
    if not mapping:
        used = {m["tex"] for m in body.materials if m["tex"] and m["tex"] in body.textures and not _is_stump(m["tex"])}
        atlas_extra(model, len(used), log)
    fitted = fit(model, body, keep_facing, log)
    if model.skin:
        fitted = skin_lengths(model, body, fitted, log)
    weights = transfer_weights(model, body, fitted, log=log)
    if model.skin:
        weights = skin_weights(model, body, fitted, weights, log)
    mat_tex, images = texture_slots(body, model, mapping, log)
    fallback = next(m["tex"] for m in body.materials if m["tex"] and not _is_stump(m["tex"]))
    g = mkda_rw.Geo()
    g.pos, g.nrm, g.uv = model.pos, model.nrm, [model.uv]
    g.bidx = [tuple(b for b, w in ws) + (0,) * (4 - len(ws)) for ws in weights]
    g.bw = [tuple(w for b, w in ws) + (0.0,) * (4 - len(ws)) for ws in weights]
    mats, mi_of = [], {}
    for a, b, c, mat in model.tris:
        if mat not in mi_of:
            mi_of[mat] = len(mats)
            mats.append({"tex": mat_tex.get(mat) or fallback, "color": b"\xff\xff\xff\xff"})
    g.mats = mats
    g.meshes = [(mi_of[mat], [a, b, c]) for a, b, c, mat in model.tris]
    g.nv = len(g.pos)
    bind = {body.nodes[i][0] & 0xFFFF: fitted[i] for i in fitted}
    return body, g, bind, images


def build(model_path, template_path, out_path, mapping=None, keep_facing=False, log=print):
    """out_path .glb = rigged model for Blender; .ssf = finished fighter file (via the same .glb)"""
    import tempfile
    import gltf_io
    body, g, bind, images = rig(model_path, template_path, mapping, keep_facing, log)
    glb = out_path if out_path.lower().endswith(".glb") else os.path.join(tempfile.mkdtemp(), "rigged.glb")
    gltf_io.export_body(body, glb, os.path.basename(template_path), geo=g, bind=bind, images=images)
    log("rigged model: %s" % glb)
    if not out_path.lower().endswith(".glb"):
        gltf_io.build_ssf(template_path, glb, out_path, log=log)


def main(a):
    if len(a) < 3:
        raise SystemExit(__doc__)
    mapping, keep = {}, False
    rest = []
    i = 3
    while i < len(a):
        if a[i] == "--map":
            k, v = a[i + 1].split("=", 1)
            mapping[k] = v
            i += 2
        elif a[i] == "--keep-facing":
            keep = True
            i += 1
        else:
            rest.append(a[i]); i += 1
    build(a[0], a[1], a[2], mapping, keep)


if __name__ == "__main__":
    main(sys.argv[1:])
