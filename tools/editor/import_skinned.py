#!/usr/bin/env python3
"""A skinned glTF character (one mesh of a .glb, with its own skeleton) -> OBJ + MTL + PNG textures + <model>.skin.json
for the editor's auto-rig (autorig.py keeps the model's own weights for every joint it can name).

  import_skinned.py <in.glb> <out.obj> [--mesh <name or index>] [--names auto|humanoid|japanese|words]

Joint names are translated to autorig's names (SKIN_NAMES: pelvis, vertebrae2, lhumerus, ..., fingers as
l_thumb1 ...). Joints with no Deception counterpart (twist bones, face bones, helper bones) give their weights to
the nearest named ancestor, so every vertex keeps the model's own skinning. Vertex positions and joint positions are
the skin's bind pose (inverse bind matrices), metres, as the file has them.

Name tables (the old name mixamo still works):
  humanoid  the common humanoid names (Hips, Spine, Spine1, Spine2, Neck, Head, LeftShoulder, LeftArm, LeftForeArm,
            LeftHand, LeftUpLeg, LeftLeg, LeftFoot, LeftToeBase, LeftHandThumb1 ...; "prefix:" and "_<n>" ignored)
  japanese  romaji joint words (koshi waist, mune chest, kubi neck, atama head, sakotsu clavicle, ninoude upper arm,
            kote forearm, te hand, yubi<finger><joint> fingers 0 thumb .. 4 little, momo thigh, sune shin, ashi foot,
            tsumasaki toes; l_ / r_ = left / right; "_x" = twist bones, "_d" = helper bones), optionally prefixed
            "Opponent_"
  words     plain-word names: a side word (left / right / l / r) + a part word (thigh, knee, shoulder, elbow, wrist,
            finger ...), e.g. "arm left shoulder 2_049", "thigh.L", "UpperArm_R", "upperarm_l", "Bip01 L Thigh"
  <profile>  a skeleton profile: tools/editor/data/skeletons/*.json and every folder in MKD_SKELETON_DIRS
          (the editor adds <game>/skeletons): {"name": "...", "joints": {"<joint name>": "<standard name>"}};
          joint names are compared lower-case, without a shared prefix and without a trailing "_<number>"

Whatever table is used, body joints it could not name are then found by the skeleton's SHAPE (`shape_guess`): the
pelvis is where the two legs split (the two lowest chain ends), the arms are the chains that reach furthest
sideways from the upper spine, the head is the top; knee / elbow = the joint nearest the middle of the limb, ankle
= the last joint clearly above the toes, wrist = where the fingers branch. What it guessed is saved as a profile in
MKD_SKELETON_SAVE (the editor: <game>/skeletons/guessed_<model>.json): fix a line there and import again.
"""
import argparse
import io
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from gltf_io import read_glb, _read_accessor   # noqa: E402

FINGERS = ("thumb", "index", "middle", "ring", "pinky")
JAPANESE = {"root": "pelvis", "koshi": "vertebrae2", "mune": "vertebrae4", "kubi": "neck", "atama": "head",
        "sakotsu": "clavicle", "ninoude": "humerus", "kote": "radius", "te": "wrist",
        "momo": "femur", "sune": "tibia", "ashi": "metatarsal", "tsumasaki": "phalanges"}
HUMANOID = {"hips": "pelvis", "spine": "vertebrae2", "spine1": "vertebrae3", "spine2": "vertebrae4", "neck": "neck",
          "head": "head", "leftshoulder": "lclavicle", "leftarm": "lhumerus", "leftforearm": "lradius",
          "lefthand": "lwrist", "rightshoulder": "rclavicle", "rightarm": "rhumerus", "rightforearm": "rradius",
          "righthand": "rwrist", "leftupleg": "lfemur", "leftleg": "ltibia", "leftfoot": "lmetatarsal",
          "lefttoebase": "lphalanges", "rightupleg": "rfemur", "rightleg": "rtibia", "rightfoot": "rmetatarsal",
          "righttoebase": "rphalanges"}


def japanese_name(n):
    n = re.sub(r"^opponent_", "", n.lower())
    m = re.match(r"^([lr])_yubi(\d)(\d)$", n)
    if m:
        return "%s_%s%d" % (m.group(1), FINGERS[int(m.group(2))], int(m.group(3)) + 1)
    m = re.match(r"^([lr])_([a-z]+)$", n)
    if m and m.group(2) in JAPANESE:
        return m.group(1) + JAPANESE[m.group(2)]
    return JAPANESE.get(n) if n in ("root", "koshi", "mune", "kubi", "atama") else None


def humanoid_name(n):
    n = re.sub(r"^.*:", "", n)
    n = re.sub(r"_\d+$", "", n).lower()
    if n in HUMANOID:
        return HUMANOID[n]
    m = re.match(r"^(left|right)hand(thumb|index|middle|ring|pinky)(\d)$", n)
    if m:
        return "%s_%s%s" % (m.group(1)[0], m.group(2), m.group(3))
    return None


# plain-word joint names ("leg left thigh_03" / "arm right shoulder 2_049", "thigh.L", "UpperArm_R", "upperarm_l",
# "Bip01 L Thigh"): side word + part word
WORD_PARTS = [  # (words that must all appear, standard name without side), first match wins
    (("finger", "1"), "thumb"), (("thumb",), "thumb"), (("index",), "index"), (("middle", "finger"), "middle"),
    (("ring",), "ring"), (("pinky",), "pinky"), (("little",), "pinky"), (("finger",), "index"),
    (("shoulder", "2"), "humerus"), (("upperarm",), "humerus"), (("upper", "arm"), "humerus"),
    (("shoulder",), "clavicle"), (("clavicle",), "clavicle"), (("collar",), "clavicle"),
    (("forearm",), "radius"), (("lowerarm",), "radius"), (("lower", "arm"), "radius"), (("elbow",), "radius"),
    (("wrist",), "wrist"), (("hand",), "wrist"),
    (("thigh",), "femur"), (("upleg",), "femur"), (("upper", "leg"), "femur"),
    (("calf",), "tibia"), (("shin",), "tibia"), (("knee",), "tibia"), (("lowerleg",), "tibia"),
    (("lower", "leg"), "tibia"),
    (("ankle",), "metatarsal"), (("foot",), "metatarsal"), (("toe",), "phalanges"), (("ball",), "phalanges"),
]
WORD_MID = [
    (("pelvis",), "pelvis"), (("hips",), "pelvis"), (("hip",), "pelvis"),
    (("spine", "lower"), "vertebrae2"), (("spine", "middle"), "vertebrae3"), (("spine", "upper"), "vertebrae4"),
    (("spine", "1"), "vertebrae3"), (("spine", "2"), "vertebrae4"), (("spine",), "vertebrae2"),
    (("chest",), "vertebrae4"), (("neck", "upper"), "head"), (("neck",), "neck"), (("head",), "head"),
]
FACE_WORDS = ("eye", "brow", "lid", "lip", "mouth", "jaw", "cheek", "nose", "tongue", "teeth", "ear")


def _words(n):
    n = re.sub(r"^.*[:|]", "", n.lower())
    n = re.sub(r"[_ .]*\d{2,}$", "", n)              # trailing node numbers ("_049")
    n = re.sub(r"([a-z])([0-9])", r"\1 \2", n)
    n = re.sub(r"([0-9])([a-z])", r"\1 \2", n)
    return re.split(r"[^a-z0-9]+", n)


def word_name(n):
    w = _words(n)
    if not w or any(any(f in x for f in FACE_WORDS) for x in w) or "root" in w:
        return None
    side = "l" if ("left" in w or "l" in w) else "r" if ("right" in w or "r" in w) else ""
    sw = set(w)
    if side:
        num = next((x for x in reversed(w) if x.isdigit()), None)
        for need, part in WORD_PARTS:
            if all(any(x == q or (len(q) > 1 and q in x) for x in sw) for q in need):
                if part in FINGERS:
                    seg = re.search(r"\d([abc])$", n.lower().split("_")[0])
                    k = "abc".index(seg.group(1)) + 1 if seg else (int(num) if num and num in "123" else 1)
                    return "%s_%s%d" % (side, part, k)
                return side + part
        return None
    for need, part in WORD_MID:
        if all(any(x == q or (len(q) > 1 and q in x) for x in sw) for q in need):
            return part
    return None


def common_prefix(names):
    """a prefix every joint name shares and that ends in '_' or ':' (a second character in one file:
    "Kurt_Angle_koshi"), or ''"""
    names = [n for n in names if n]
    if len(names) < 5:
        return ""
    p = os.path.commonprefix(names)
    cut = max(p.rfind("_"), p.rfind(":"))
    return p[:cut + 1] if cut >= 2 else ""


def strip_prefix(names):
    p = common_prefix(names)
    return [n[len(p):] if p and n.startswith(p) else n for n in names]


def guess_names(names):
    low = [n.lower() for n in strip_prefix(names)]
    if any(re.sub(r"^opponent_", "", n) in ("koshi", "atama", "kubi") for n in low):
        return "japanese"
    mix = sum(1 for n in low if humanoid_name(n))
    wrd = sum(1 for n in low if word_name(n))
    return "words" if wrd > mix else "humanoid"


NAME_TABLES = {"humanoid": humanoid_name, "japanese": japanese_name, "words": word_name, "none": lambda n: None}
OLD_NAMES = {"mixamo": "humanoid"}     # what the tables were called before (saved settings)
NAMES_CHOICES = ("auto", "humanoid", "japanese", "words", "mixamo")


def table_key(names):
    """a --names value (old names allowed) -> the table name now in use"""
    names = OLD_NAMES.get(names, names)
    return names if names in NAME_TABLES or names == "auto" else "auto"   # other retired names: guess


# old function names (Blender add-ons / scripts written before the rename)
mixamo_name = humanoid_name
STANDARD = set(["pelvis", "vertebrae2", "vertebrae3", "vertebrae4", "neck", "head"] +
               [sd + p for sd in "lr" for p in ("clavicle", "humerus", "radius", "wrist", "femur", "tibia",
                                                "metatarsal", "phalanges")])
CORE = [sd + p for sd in "lr" for p in ("humerus", "radius", "wrist", "femur", "tibia", "metatarsal")] + \
       ["pelvis", "vertebrae4", "head"]


def norm_name(n, prefix=""):
    if prefix and n.startswith(prefix):
        n = n[len(prefix):]
    n = re.sub(r"^.*[:|]", "", n).lower()
    n = re.sub(r"[_ .]+\d+$", "", n)
    return re.sub(r"\s+", " ", n).strip()


def profile_dirs():
    d = [os.path.join(HERE, "data", "skeletons")]
    d += [x for x in os.environ.get("MKD_SKELETON_DIRS", "").split(os.pathsep) if x]
    return d


def load_profiles():
    """{profile name: {normalized joint name: standard name}}, later folders override earlier ones"""
    out = {}
    for d in profile_dirs():
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.lower().endswith(".json"):
                continue
            try:
                j = json.load(open(os.path.join(d, fn), encoding="utf-8"))
                m = {norm_name(k): v for k, v in (j.get("joints") or {}).items() if v}
                out[j.get("name") or fn[:-5]] = m
            except Exception as e:      # a broken user file must not stop the import
                print("skeleton profile %s: %s (skipped)" % (fn, e))
    return out


def pick_table(names):
    """(table name, translate function): the profile / built-in table naming the most joints"""
    pre = common_prefix(names)
    low = [n.lower() for n in strip_prefix(names)]
    cands = {"humanoid": humanoid_name, "japanese": japanese_name, "words": word_name}
    for pn, m in load_profiles().items():
        cands["profile:" + pn] = (lambda mm: (lambda n: mm.get(norm_name(n))))(m)
    best, bfn, bn = "humanoid", humanoid_name, -1
    for k, fn in cands.items():
        got = sum(1 for n in low if fn(n) in STANDARD or (fn(n) or "").startswith(("l_", "r_")))
        if k == "japanese" and not any(re.sub(r"^opponent_", "", n) in ("koshi", "atama", "kubi") for n in low):
            got = min(got, 0)
        if got > bn or (got == bn and got > 0 and k.startswith("profile:")):
            best, bfn, bn = k, fn, got
    return best, bfn


HELPER = re.compile(r"(^|[^a-z])(ik|pole|target|socket|ctrl|control|helper|twist|roll|nub|end|attach|prop|weapon)"
                    r"([^a-z]|$)|_x$|_d$|twist|pole|target", re.I)


def shape_guess(jpos, jpar, have, jnames=None):
    """{joint index: standard name} for body joints by skeleton shape (y up), only names not in `have`.
    jpos: bind positions, jpar: parent index or -1 (inside the skin)"""
    n = len(jpos)
    P = np.array(jpos, float)
    kids = {k: [] for k in range(n)}
    for k, p in enumerate(jpar):
        if p >= 0:
            kids[p].append(k)
    lo, hi = P[:, 1].min(), P[:, 1].max()
    H = max(hi - lo, 1e-3)

    def path(k):
        out = []
        while k >= 0:
            out.append(k)
            k = jpar[k]
        return out[::-1]

    def lca(a, b):
        pa, pb = path(a), path(b)
        c = -1
        for x, y in zip(pa, pb):
            if x != y:
                break
            c = x
        return c

    def chain(a, b):    # joints after a, down to b (a must be an ancestor of b), merging near-duplicates
        pb = path(b)
        seg = pb[pb.index(a) + 1:] if a in pb else pb
        out = []
        for k in seg:
            if helper[k] or (out and np.linalg.norm(P[k] - P[out[-1]]) < 0.01 * H):
                continue
            out.append(k)
        return out
    helper = [bool(jnames and HELPER.search(jnames[k] or "")) for k in range(n)]
    # chain ends: leaves, ignoring helper joints (IK targets / poles / sockets hanging off the root)
    real = lambda k: not helper[k] and not (jpar[k] >= 0 and jpar[jpar[k]] < 0 and not kids[k] and P[k, 1] < lo + 0.1 * H)
    leaves = [k for k in range(n) if real(k) and not any(real(c) for c in kids[k])]
    if len(leaves) < 5:
        return {}
    res = {}
    # legs: the lowest chain end, and the lowest one on another branch well to the side
    L1 = min(leaves, key=lambda k: P[k, 1])
    others = [k for k in leaves if abs(P[k, 0] - P[L1, 0]) > 0.05 * H and P[lca(k, L1), 1] > lo + 0.3 * H]
    if not others:
        return {}
    L2 = min(others, key=lambda k: P[k, 1])
    pelvis = lca(L1, L2)
    if pelvis < 0:
        return {}
    res[pelvis] = "pelvis"
    legs = set()
    for leaf in (L1, L2):
        c = chain(pelvis, leaf)
        legs |= set(path(leaf)) - set(path(pelvis))
        sd = "l" if P[leaf, 0] > P[pelvis, 0] else "r"
        if len(c) < 2:
            continue
        foot = c[-1]
        ank = [k for k in c[1:] if P[k, 1] > P[foot, 1] + 0.03 * H]
        ankle = ank[-1] if ank else c[-1]
        res[c[0]] = sd + "femur"
        ia = c.index(ankle)
        mid = (P[c[0], 1] + P[ankle, 1]) / 2
        if ia >= 2:
            res[min(c[1:ia], key=lambda k: abs(P[k, 1] - mid))] = sd + "tibia"
        res[ankle] = sd + "metatarsal"
        if ia + 1 < len(c):
            res[c[ia + 1]] = sd + "phalanges"
    # arms: the chain ends furthest to each side, above the pelvis, not on the legs
    up = [k for k in leaves if k not in legs and P[k, 1] > P[pelvis, 1]]
    if len(up) < 3:
        return res
    A1, A2 = max(up, key=lambda k: P[k, 0]), min(up, key=lambda k: P[k, 0])
    top = lca(A1, A2)
    if top < 0 or top in legs:
        return res
    for k in chain(lca(pelvis, top), top)[:-1][:2]:      # some rigs hang the spine beside the pelvis, not under it
        res.setdefault(k, "vertebrae2" if "vertebrae2" not in res.values() else "vertebrae3")
    res[top] = "vertebrae4"
    arms = set()
    for leaf in (A1, A2):
        c = chain(top, leaf)
        arms |= set(path(leaf)) - set(path(top))
        sd = "l" if P[leaf, 0] > P[top, 0] else "r"
        if len(c) < 3:
            continue
        wi = next((i for i, k in enumerate(c) if i >= 2 and len(kids[k]) >= 2), max(2, len(c) - 2))
        wi = min(wi, len(c) - 1)
        ks = [x for x in kids[c[wi]] if not helper[x]]
        fore = np.linalg.norm(P[c[wi]] - P[c[wi - 1]])
        if wi + 1 < len(c) and len(ks) >= 2 and min(np.linalg.norm(P[x] - P[c[wi]]) for x in ks) > max(0.7 * fore, 0.1 * H):
            wi += 1         # the finger roots start together, far out: the hand is there (no wrist joint)
        wrist = c[wi]
        # the shoulder joint: the first one clearly out from the spine (a collarbone starts at the spine)
        si = next((i for i in range(wi - 1) if abs(P[c[i], 0] - P[top, 0]) > 0.1 * H), 0)
        midp = (P[c[si]] + P[wrist]) / 2
        ei = min(range(si + 1, wi), key=lambda i: np.linalg.norm(P[c[i]] - midp)) if wi > si + 1 else None
        if ei is None:
            continue
        res[wrist] = sd + "wrist"
        res[c[ei]] = sd + "radius"
        res[c[si]] = sd + "humerus"
        if si >= 1:
            res[c[si - 1]] = sd + "clavicle"
        for f in kids[wrist]:       # fingers: every joint under the wrist
            for i, k in enumerate(chain(wrist, max((x for x in range(n) if f in path(x)), key=lambda x: len(path(x))))):
                res.setdefault(k, "%s_index%d" % (sd, min(i + 1, 3)))
    # head: the highest end above the upper spine, off the arms
    hs = [k for k in leaves if k not in arms and k not in legs and top in path(k) and k != top]
    if hs:
        c = chain(top, max(hs, key=lambda k: P[k, 1]))
        if c:
            res[c[0]] = "neck" if len(c) > 1 else "head"
            if len(c) > 1:
                res[c[1]] = "head"
    return {k: v for k, v in res.items() if v not in have}


def save_profile(model, jnames, mapped, folder):
    """the joint names -> standard names now in use, as an editable profile"""
    os.makedirs(folder, exist_ok=True)
    name = "guessed_" + re.sub(r"[^A-Za-z0-9_]+", "_", os.path.splitext(os.path.basename(model))[0])
    pre = common_prefix(jnames)
    j = {"name": name, "note": "guessed by the skeleton's shape; fix any line and import the model again. "
         "Standard names: pelvis vertebrae2-4 neck head, l/r + clavicle humerus radius wrist femur tibia "
         "metatarsal phalanges, l_/r_ + thumb|index|middle|ring|pinky + 1-3; \"\" = not a body joint",
         "joints": {norm_name(n, pre): (m or "") for n, m in zip(jnames, mapped)}}
    path = os.path.join(folder, name + ".json")
    json.dump(j, open(path, "w", encoding="utf-8"), indent=1)
    return path


def node_world(doc):
    nodes = doc["nodes"]
    par = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}

    def local(n):
        if "matrix" in n:
            return np.array(n["matrix"], float).reshape(4, 4).T
        x, y, z, w = n.get("rotation", (0, 0, 0, 1))
        R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        M = np.eye(4)
        M[:3, :3] = R * np.array(n.get("scale", (1, 1, 1)), float)
        M[:3, 3] = n.get("translation", (0, 0, 0))
        return M
    W = {}

    def world(i):
        if i not in W:
            W[i] = (world(par[i]) if i in par else np.eye(4)) @ local(nodes[i])
        return W[i]
    return world, par


def convert(src, out_obj, mesh=None, names="auto", log=print):
    doc, binary = read_glb(src)
    nodes = doc["nodes"]
    world, par = node_world(doc)
    cand = [(i, n) for i, n in enumerate(nodes) if "mesh" in n and "skin" in n]
    if not cand:
        raise ValueError("no skinned mesh in %s" % src)
    if mesh is None:
        ni, nd = cand[0]
    elif str(mesh).isdigit():
        ni, nd = cand[int(mesh)]
    else:
        ni, nd = next((c for c in cand if c[1].get("name") == mesh or doc["meshes"][c[1]["mesh"]].get("name") == mesh),
                      (None, None))
        if ni is None:
            raise ValueError("no skinned mesh %r (there are: %s)" % (mesh, ", ".join(
                doc["meshes"][c[1]["mesh"]].get("name", str(c[0])) for c in cand)))
    skin = doc["skins"][nd["skin"]]
    joints = skin["joints"]
    jnames = [nodes[j].get("name", "joint%d" % k) for k, j in enumerate(joints)]
    if "inverseBindMatrices" in skin:
        ibm = np.array(_read_accessor(doc, binary, skin["inverseBindMatrices"]), float).reshape(-1, 4, 4)
        bind = [np.linalg.inv(m.T) for m in ibm]
    else:
        bind = [world(j) for j in joints]
    if names == "auto":
        table, tr = pick_table(jnames)
    else:
        table = table_key(names)
        tr = NAME_TABLES.get(table, humanoid_name)
    mapped = [tr(n) for n in strip_prefix(jnames)]
    # body joints the names didn't give: found by the skeleton's shape
    jx = {j: k for k, j in enumerate(joints)}
    jpar = []
    for j in joints:
        q = par.get(j)
        while q is not None and q not in jx:
            q = par.get(q)
        jpar.append(jx[q] if q is not None else -1)
    have = {m for m in mapped if m in STANDARD}
    shaped = {}
    if any(c not in have for c in CORE):
        shaped = {k: v for k, v in shape_guess([b[:3, 3] for b in bind], jpar, have, jnames).items() if not mapped[k]}
        for k, v in shaped.items():
            mapped[k] = v
        if shaped:
            log("joint names gave %d body joints; %d more found by the skeleton's shape (%s)"
                % (len(have), len(shaped), ", ".join(sorted(v for v in shaped.values() if "_" not in v))))
            if os.environ.get("MKD_SKELETON_SAVE"):
                log("guessed skeleton saved: %s (fix it and import again)"
                    % save_profile(src, jnames, mapped, os.environ["MKD_SKELETON_SAVE"]))
    missing = [c for c in CORE if c not in set(mapped)]
    if missing:
        log("warning: no joint found for %s: those parts are auto-rigged from the template" % ", ".join(missing))
    # unnamed joints -> nearest named ancestor inside the skin
    jidx = {j: k for k, j in enumerate(joints)}
    owner = []
    for k, j in enumerate(joints):
        q = j
        while q is not None and (q not in jidx or mapped[jidx[q]] is None):
            q = par.get(q)
        owner.append(jidx[q] if q is not None else k)
    keep = sorted({o for o in owner})
    new = {o: i for i, o in enumerate(keep)}
    out_joints = []
    for o in keep:
        j = joints[o]
        q = par.get(j)
        while q is not None and (q not in jidx or jidx[q] not in new):
            q = par.get(q)
        out_joints.append({"name": mapped[o] or jnames[o], "source": jnames[o],
                           "parent": new[jidx[q]] if q is not None else -1,
                           "pos": [round(float(v), 6) for v in bind[o][:3, 3]]})
    # mesh
    folder = os.path.dirname(os.path.abspath(out_obj))
    os.makedirs(folder, exist_ok=True)
    base = os.path.splitext(os.path.basename(out_obj))[0]
    from PIL import Image
    V, VT, VN, verts, faces, mats = [], [], [], [], [], {}
    for pi, prim in enumerate(doc["meshes"][nd["mesh"]]["primitives"]):
        a = prim["attributes"]
        pos = np.array(_read_accessor(doc, binary, a["POSITION"]), float).reshape(-1, 3)
        nrm = np.array(_read_accessor(doc, binary, a["NORMAL"]), float).reshape(-1, 3) if "NORMAL" in a else None
        uv = np.array(_read_accessor(doc, binary, a["TEXCOORD_0"]), float).reshape(-1, 2) if "TEXCOORD_0" in a else None
        J = np.array(_read_accessor(doc, binary, a["JOINTS_0"]), int).reshape(-1, 4)
        Wt = np.array(_read_accessor(doc, binary, a["WEIGHTS_0"]), float).reshape(-1, 4)
        if Wt.max() > 1.5:          # normalized ints
            Wt = Wt / Wt.sum(1, keepdims=True)
        idx = (np.array(_read_accessor(doc, binary, prim["indices"]), int).reshape(-1) if "indices" in prim
               else np.arange(len(pos)))
        mode = prim.get("mode", 4)
        if mode == 5:
            tri = [(idx[i], idx[i + 1], idx[i + 2]) if i % 2 == 0 else (idx[i + 1], idx[i], idx[i + 2])
                   for i in range(len(idx) - 2)]
        else:
            tri = [tuple(idx[i:i + 3]) for i in range(0, len(idx) - 2, 3)]
        mname = "mat%d" % pi
        if "material" in prim:
            M = doc["materials"][prim["material"]]
            mname = re.sub(r"[^A-Za-z0-9_]+", "_", M.get("name") or "mat%d" % prim["material"])
            t = (M.get("pbrMetallicRoughness") or {}).get("baseColorTexture")
            if t is not None and mname not in mats:
                img = doc["images"][doc["textures"][t["index"]]["source"]]
                if "bufferView" in img:
                    bv = doc["bufferViews"][img["bufferView"]]
                    data = binary[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
                    pic = Image.open(io.BytesIO(data)).convert("RGBA")
                else:
                    pic = Image.open(os.path.join(os.path.dirname(src), img["uri"])).convert("RGBA")
                fn = "%s_%s.png" % (base, mname)
                pic.save(os.path.join(folder, fn))
                mats[mname] = fn
            mats.setdefault(mname, None)
        off = len(V)
        V += pos.tolist()
        VT += (uv if uv is not None else np.zeros((len(pos), 2))).tolist()
        VN += (nrm if nrm is not None else np.tile([0.0, 1.0, 0.0], (len(pos), 1))).tolist()
        for k in range(len(pos)):
            w = {}
            for jj, ww in zip(J[k], Wt[k]):
                if ww > 1e-4:
                    o = new[owner[jj]]
                    w[o] = w.get(o, 0.0) + float(ww)
            s = sum(w.values()) or 1.0
            verts.append([[o, round(v / s, 4)] for o, v in sorted(w.items(), key=lambda x: -x[1])])
        faces.append((mname, [(a_ + off, b_ + off, c_ + off) for a_, b_, c_ in tri if len({a_, b_, c_}) == 3]))
    with open(os.path.join(folder, base + ".mtl"), "w") as f:
        for m, fn in mats.items():
            f.write("newmtl %s\nKd 1 1 1\n%s\n" % (m, ("map_Kd " + fn) if fn else ""))
    with open(out_obj, "w") as f:
        f.write("# %s (%s)\nmtllib %s.mtl\n" % (os.path.basename(src), doc["meshes"][nd["mesh"]].get("name", ""), base))
        for p in V:
            f.write("v %.6f %.6f %.6f\n" % tuple(p))
        for t in VT:
            f.write("vt %.6f %.6f\n" % (t[0], 1.0 - t[1]))       # glTF v goes down, OBJ up
        for n in VN:
            f.write("vn %.5f %.5f %.5f\n" % tuple(n))
        for m, tris in faces:
            f.write("usemtl %s\n" % m)
            for t in tris:
                f.write("f %s\n" % " ".join("%d/%d/%d" % (i + 1, i + 1, i + 1) for i in t))
    sj = os.path.splitext(out_obj)[0] + ".skin.json"
    json.dump({"source": "%s (%s names%s)" % (os.path.basename(src), table, ", shape" if shaped else ""),
               "joints": out_joints, "verts": verts},
              open(sj, "w"))
    named = sum(1 for o in keep if mapped[o])
    log("%s: %d vertices, %d triangles, %d materials; skeleton %d joints (%s names): %d named, %d folded into them"
        % (os.path.basename(out_obj), len(V), sum(len(t) for m, t in faces), len(mats), len(joints), table, named,
           len(joints) - len(keep)))
    return out_obj


def main(a):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("glb")
    ap.add_argument("obj")
    ap.add_argument("--mesh")
    ap.add_argument("--names", default="auto", choices=NAMES_CHOICES)
    o = ap.parse_args(a)
    convert(o.glb, o.obj, o.mesh, o.names)


if __name__ == "__main__":
    main(sys.argv[1:])
