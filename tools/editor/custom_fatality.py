#!/usr/bin/env python3
"""Custom fatality for an editor fighter from a glTF animation (humanoid-named skeleton, e.g. a dance).

  custom_fatality.py <game> <mod id> <anim.gltf|.glb> [options]
     --name <x>            section fat_anims_<x>.sec, function <x>_fatality (default: the mod id)
     --slot 1|2            which fatality it replaces (default 2)
     --button x|y|a|b --input forward,back,...   (default: keep the slot's current input)
     --victim <fighter.ssf>:<anim name>[@start]   the opponent's animation (default Scorpion's hara-kiri
                           HK_neckbreak_1 from frame 55), timed so that it ENDS --victim-end frames before
                           the performer's animation ends, holding its first pose until then
     --victim-end <n>      (default 30)
     --music <file>        any audio file (mp3, ogg, wav): played when the fatality starts
     --clip <index|name>   glTF animation (default 0)
     --skin <index|name>   the performer's skin in the file (default 0)
     --names auto|humanoid|japanese|words   joint names (import_skinned.py; auto = the table naming most joints)
     --paired <skin>       the clip moves BOTH people (a wrestling move, a 2-person fatality): this skin is the
                           victim. Both are retargeted from the same clip; the victim's animation is placed in the
                           victim's own frame, --distance (default 1.45 m, the game's 2-player start) in front of
                           the performer and facing him, and both fighters lose floor contact for the move
                           (n103 bits 8 / 9), so lifts stay up
     --camera "<frame>:<along>,<side>,<height>,<look along>,<look height>[,<rate>];..."   camera shots (host native
                           52 op 0xF0, roster.inc.c rs_custom_cam: metres from the performer, along = towards the
                           victim, side = the side the camera is on; frame "v" = when the victim's animation starts).
                           Default: wide side shot, close on the performer from the front at 240, wide on the victim.

What it does (layout of Midway's fatalities, see CLAUDE.md B9 "Reptile's own fatality"):
  * retargets the glTF clip onto the fighter's skeleton (retarget.py's world-rotation transfer; humanoid joint
    names -> MK bones in HUMANOID below; both bind poses must be T-poses, as Deception's fighters are);
  * builds a fatality anim section from the shared fat_anims_spinerip.sec: slot 0 = the template's 2-player start
    (places the victim 1.45 m in front), slot 1 = performer (id 0x1B4), slot 2 = victim (id 0x1B5), the others empty.
    It REPLACES the pack's own copy of fat_anims_spinerip.sec (main and alternate pack) under the new name, so the
    section count stays the same (the game finds Spine Rip in the shared fatalityanims.ssf by name);
  * adds function <x>_fatality (n728 + FF05, n34 / n35 pair, fighter lock n276 / n1413 x2 / n156, music n162,
    wait for the end) and points the slot's *_fat_data_tbl record at it;
  * roster.ini: pack names, `fatality =` line (if --input), [sounds] music line (mod:<mod id>_fat 0) and copies
    the music to mods/<id>/audio/<mod id>_fat/0_music.<ext>.
Each run changes the fighter's CURRENT files (other editor changes are kept) and is remembered in
mods/<id>/custom_fatalities.json (one entry per slot: settings, its section / function / music number, and what the
slot held before; --remove --slot n puts that back). A second run on a slot reuses its section and function name.
"""
import argparse
import json
import math
import os
import shutil
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf")]
import ces              # noqa: E402
import mkd_model        # noqa: E402
import mka_convert      # noqa: E402
import add_special      # noqa: E402
import fighters         # noqa: E402
import retarget as GR       # noqa: E402
import reptile_headbite as RH   # noqa: E402  (hold_to, ins, fighter)
import import_skinned           # noqa: E402  (joint name tables)
from gltf_io import read_glb, _read_accessor   # noqa: E402

# humanoid joint name (without a "prefix:" / a "_<n>" suffix) -> retarget.MAP name
HUMANOID = {"Hips": "pelvis", "Spine": "vertebrae2", "Spine1": "vertebrae3", "Spine2": "vertebrae4", "Neck": "neck",
          "Head": "head", "LeftShoulder": "lClavicle", "LeftArm": "lHumerus", "LeftForeArm": "lRadius",
          "LeftHand": "lWrist", "RightShoulder": "rClavicle", "RightArm": "rHumerus", "RightForeArm": "rRadius",
          "RightHand": "rWrist", "LeftUpLeg": "lFemur", "LeftLeg": "lTibia", "LeftFoot": "lMetatarsal",
          "LeftToeBase": "lPhalanges", "RightUpLeg": "rFemur", "RightLeg": "rTibia", "RightFoot": "rMetatarsal",
          "RightToeBase": "rPhalanges"}
HUMANOID_LOW = {k.lower(): v for k, v in HUMANOID.items()}     # "spine2" / "neck" (rigs from other games)
HOLD_AFTER_PROPS = 30          # frames shown after the last prop clip ends
SRC_FPS = 60.0                  # glTF clips are sampled at the game rate (exported game anims keep every frame)
F = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]
PROP_CLIP_SLOTS = (3, 11)       # fatality-section slots for prop clips (0 start pose, 1 / 2 the fighters, 12 camera)
DIRS = {"forward": 0x80000001, "back": 0x80000002, "up": 0x80000003, "down": 0x80000004}


# ------------------------------------------------------------------ glTF
def load_gltf(path):
    return read_glb(path)           # .glb or text .gltf (gltf_io joins its buffers)


def qm(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def trs(n, t=None, r=None, s=None):
    if "matrix" in n and t is None and r is None and s is None:
        return np.array(n["matrix"], float).reshape(4, 4).T
    t = np.array(t if t is not None else n.get("translation", [0, 0, 0]), float)
    r = r if r is not None else n.get("rotation", [0, 0, 0, 1])
    s = np.array(s if s is not None else n.get("scale", [1, 1, 1]), float)
    M = np.eye(4)
    M[:3, :3] = qm(r) * s
    M[:3, 3] = t
    return M


class Joint:
    def __init__(self, name, index):
        self.name, self.index = name, index


class GltfSkel:
    """The adapter retarget.retarget() expects: .J (name / index), .bind [(R, P)] world, poses [[(R, P)]]."""

    def __init__(self, path, clip=0, skin=0, names="auto"):
        d, b = load_gltf(path)
        nodes = d["nodes"]
        parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
        # joints: the skin's, else every named node under the animated ones (an armature exported without its mesh)
        skins = d.get("skins") or []
        if isinstance(skin, str) and not skin.isdigit():
            si = next((i for i, k in enumerate(skins) if k.get("name") == skin), None)
            if si is None:
                raise SystemExit("no skin %r (there are: %s)" % (skin, ", ".join(k.get("name", "?") for k in skins)))
        else:
            si = int(skin)
        skin = skins[si] if si < len(skins) else None
        jn = [nodes[j].get("name", "") for j in (skin["joints"] if skin else [])]
        if names == "auto":
            names = import_skinned.guess_names(jn) if jn else "humanoid"
        names = import_skinned.table_key(names)
        low_map = {k.lower(): k for k in GR.MAP}
        if skin:
            self.joints = skin["joints"]
        else:
            self.joints = [i for i, n in enumerate(nodes) if n.get("name") and "mesh" not in n and i in parent]
        by_id = {h: g for g, h in GR.MAP.items()}
        self.game_rig = sum(1 for j in self.joints if nodes[j].get("name", "").lower().split(":")[-1].startswith("bone_")) > 10

        # (not for the game's own rig: every joint there starts with "bone_", which is no character's name)
        pre = None if self.game_rig else import_skinned.common_prefix([nodes[j].get("name", "") for j in self.joints])

        def clean(s):
            if pre and s.startswith(pre):          # a second character in one file: "Kurt_Angle_koshi"
                s = s[len(pre):]
            s = s.split(":")[-1].split("|")[-1]
            low = s.lower()
            if low.startswith("bone_"):            # the game's own skeleton (gltf_io.py / "Import fighter")
                try:
                    return by_id.get(int(low[5:].split(".")[0], 16), s)
                except ValueError:
                    return s
            if names in ("japanese", "words"):     # romaji / plain-word rigs (import_skinned.py)
                h = (import_skinned.japanese_name if names == "japanese" else import_skinned.word_name)(s)
                return low_map.get(h or "", s)
            if "_" in s and s.rsplit("_", 1)[1].isdigit():     # Sketchfab "<name>_<n>"
                s = s.rsplit("_", 1)[0]
            return HUMANOID.get(s) or HUMANOID_LOW.get(s.lower(), s)
        self.J, jidx = [], {}
        for k, ni in enumerate(self.joints):
            self.J.append(Joint(clean(nodes[ni].get("name", "")), k))
            jidx[ni] = k
        missing = [v for v in HUMANOID.values() if v not in {j.name for j in self.J} and v != "vertebrae3"]   # middle spine: optional
        if missing:
            raise SystemExit("the skeleton lacks joints (humanoid names or the game's bone_<id>): %s" % missing)
        # animation samplers per node
        anims = d.get("animations") or []
        if str(clip).isdigit():
            an = anims[int(clip)]
        else:
            an = next((x for x in anims if x.get("name") == clip), None)
            if an is None:
                raise SystemExit("no animation %r (there are: %s)" % (clip, ", ".join(x.get("name", "?") for x in anims)))
        ch = {}
        times = set()
        for c in an["channels"]:
            s = an["samplers"][c["sampler"]]
            tt = _read_accessor(d, b, s["input"])
            vv = _read_accessor(d, b, s["output"])
            tt = [t[0] if isinstance(t, (tuple, list)) else t for t in tt]
            ch[(c["target"]["node"], c["target"]["path"])] = (np.array(tt), np.array(vv, float), s.get("interpolation", "LINEAR"))
            times.update(tt)
        self.duration = max(times)
        nf = int(round(self.duration * SRC_FPS)) + 1
        self.ft = 1.0 / SRC_FPS

        def sample(node, path, t):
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

        def world(node, t, memo):
            if node in memo:
                return memo[node]
            n = nodes[node]
            L = trs(n, sample(node, "translation", t) if t is not None else None,
                    sample(node, "rotation", t) if t is not None else None,
                    sample(node, "scale", t) if t is not None else None) if t is not None else trs(n)
            if t is not None and all((node, p) not in ch for p in ("translation", "rotation", "scale")):
                L = trs(n)
            M = world(parent[node], t, memo) @ L if node in parent else L
            memo[node] = M
            return M

        def rp(M):
            R = M[:3, :3].copy()
            U, _, Vt = np.linalg.svd(R)        # pure rotation (Sketchfab roots carry a 0.01 scale)
            return U @ Vt, M[:3, 3].copy()
        # bind: mesh node world * inverse bind matrix^-1
        if skin and "inverseBindMatrices" in skin:
            ibm = _read_accessor(d, b, skin["inverseBindMatrices"])
            mesh_node = next((i for i, n in enumerate(nodes) if n.get("skin") == si), None)
            MW = world(mesh_node, None, {}) if mesh_node is not None else np.eye(4)
            inv = [np.linalg.inv(np.array(m, float).reshape(4, 4).T) for m in ibm]
            # glTF ignores a skinned mesh node's own transform (the inverse bind matrices are world space); some
            # exports still need it. Take the reading whose joints sit nearest the nodes' rest places: under a
            # moved armature (the user's Liu Kang at x -0.9) the mesh node's offset was counted twice
            memo = {}
            rest = [world(ni, None, memo)[:3, 3] for ni in skin["joints"]]
            def off(Ms):
                return sum(float(np.linalg.norm(M[:3, 3] - r)) for M, r in zip(Ms, rest))
            with_mw = [MW @ M for M in inv]
            self.bind = [rp(M) for M in (inv if off(inv) + 1e-6 < off(with_mw) else with_mw)]
        else:                                   # rest pose of the nodes
            memo = {}
            self.bind = [rp(world(ni, None, memo)) for ni in self.joints]
        self.poses = []
        for f in range(nf):
            memo = {}
            self.poses.append([rp(world(ni, f * self.ft, memo)) for ni in self.joints])
        # floor: lowest toe over the clip (MK puts the root height above the floor)
        toes = [k for k, j in enumerate(self.J) if j.name in ("lPhalanges", "rPhalanges")]
        self.floor = min(p[k][1][1] for p in self.poses for k in toes)
        if self.game_rig:            # the game's own skeleton (exported by the editor): already game height
            self.floor = 0.0

    def pelvis_xz(self, frame=0):
        k = next(j.index for j in self.J if j.name == "pelvis")
        p = self.poses[frame][k][1]
        return np.array([p[0], 0.0, p[2]])

    def localize(self, origin, forward):
        """every pose into a frame at `origin` (floor point) whose +z is `forward` (the fighter's facing);
        the bind pose stays (it already faces +z, like Deception's)"""
        f = np.array([forward[0], 0.0, forward[2]], float)
        f /= np.linalg.norm(f)
        T = np.array([np.cross([0.0, 1.0, 0.0], f), [0.0, 1.0, 0.0], f]).T     # local -> world
        self.loc = (np.array(origin, float), T)
        for p in self.poses:
            for k in range(len(p)):
                p[k] = (T.T @ p[k][0], T.T @ (p[k][1] - origin))


def _fit_yaw(C):
    v = C @ np.array([0.0, 0.0, 1.0])
    return abs(math.atan2(v[0], v[2]))


def face_bind(skel, mkd):
    """A localized clip (paired / placed) is in the fighter's frame (+z = towards the opponent), but the bind pose
    is the glTF's own. That is right when the rig's rest pose faces +z; a rig whose rest
    pose already faces the opponent (the user's Liu Kang + victim scene: +x / -x) then got a second turn from the fit,
    which spun every position mapped through it 90 degrees (a prop from the same scene landed beside the performer,
    the root motion went sideways). Take the bind into the same frame when that leaves the smaller turn."""
    loc = getattr(skel, "loc", None)
    if loc is None:
        return
    o, T = loc
    C0 = GR.fit(skel, mkd)[0]
    old = skel.bind
    skel.bind = [(T.T @ R, T.T @ (P - o)) for R, P in old]
    C1 = GR.fit(skel, mkd)[0]
    if _fit_yaw(C1) + 0.05 < _fit_yaw(C0):
        print("  rest pose faces the opponent: taken into the fight frame (turn %.0f -> %.0f degrees)"
              % (math.degrees(_fit_yaw(C0)), math.degrees(_fit_yaw(C1))))
    else:
        skel.bind = old


_REF = {}


def opponent_skel(fighter_ssf):
    """a typical stock fighter's skeleton (Kira, pelvis 1.09 m: stock fighters are 1.065 .. 1.112) for the height
    of a 2-person clip's opponent half, which plays on whoever is the opponent"""
    roots, d = [], os.path.dirname(os.path.abspath(fighter_ssf))
    while os.path.dirname(d) != d:                    # the game folder above the mod (groups, KFighters/)
        roots.append(os.path.join(d, "orig", "mkd", "art"))
        d = os.path.dirname(d)
    roots.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "orig", "mkd", "art"))
    for root in roots:
        p = os.path.join(root, "kira.ssf")
        if os.path.exists(p):
            if p not in _REF:
                _REF[p] = GR.MkdSkel(open(p, "rb").read())
            return _REF[p]
    return None


def retarget_clip(skel, fighter_ssf, tmpl_rec, opponent=False):
    """opponent = True: the opponent half of a 2-person clip (its height follows a stock fighter's legs)"""
    mkd = GR.MkdSkel(open(fighter_ssf, "rb").read())
    face_bind(skel, mkd)
    C, s, t, err = GR.fit(skel, mkd)
    print("  skeleton fit: scale %.4f, mean joint error %.3f m" % (s, float(np.mean(err))))
    # the glTF floor is not always y 0: move the clip so its lowest toe stands on it
    for p in skel.poses:
        for k in range(len(p)):
            p[k] = (p[k][0], p[k][1] - np.array([0, skel.floor, 0]))
    skel.bind = [(R, P - np.array([0, skel.floor, 0])) for R, P in skel.bind]
    nf, rots, root = GR.retarget(skel, mkd, skel.poses, skel.ft, ground=True,
                                 ground_skel=opponent_skel(fighter_ssf) if opponent else None)
    C2, s2, t2, _ = GR.fit(skel, mkd)
    pg = next(j.index for j in skel.J if j.name == "pelvis")
    skel.fitmap = (C2, s2, skel.bind[pg][1].copy(), skel.floor, getattr(skel, "loc", None))
    return GR.build_record(tmpl_rec, nf, rots, root, bare=True), nf


def prop_glb(mdir, n):
    """the kept glTF of own prop n (model_tools.add_fat_prop: editor_models/fatprop<n>.<ext>), which must have joints"""
    import prop_rig
    for ext in (".glb", ".gltf"):
        p = os.path.join(mdir, "editor_models", "fatprop%d%s" % (n, ext))
        if os.path.exists(p):
            if not prop_rig.is_rigged(p):
                raise SystemExit("prop %d has no joints: only a glTF with an armature can play a clip" % n)
            return p
    raise SystemExit("prop %d: no glTF model kept (Own prop model... with a .glb that has an armature)" % n)


def limb_whole(src, clip, skin, names, ssf, tmpl_rec, vskel=None):
    """a clip of the opponent's skin retargeted onto the fighter's skeleton, whole body, in the opponent's frame as
    the paired half (vskel = the paired clip's opponent GltfSkel: its frame and scale are reused)"""
    lsk = GltfSkel(src, clip, skin, names)
    if vskel is not None and getattr(vskel, "loc", None) is not None:
        o_, T_ = vskel.loc
        lsk.localize(o_, T_[:, 2])
        kk = getattr(vskel, "kscale", 1.0)
        for q in lsk.poses:
            for j in range(len(q)):
                q[j] = (q[j][0], q[j][1] * kk)
        lsk.floor *= kk
    return retarget_clip(lsk, ssf, tmpl_rec)[0]


def limb_record(rec, ssf, limb, name):
    """whole-body clip (standard anim bones 0..25 = nodes 0x1000 + n, as retarget_clip makes them) -> clip of a cut
    limb (FUN_0015C470 / n112 style, khan_moves.halve generalised): the limb's root bone gets its world place
    (type-1, mm, in the victim's object space) and world turn, the bones below it keep their own turns, the rest
    goes. Bone offsets = bind position differences (the game ignores bind rotations)"""
    import prop_rig
    mk = GR.MkdSkel(open(ssf, "rb").read())
    root_node = LIMB_ROOT[limb]
    fi = mk.idx.get(root_node & 0xFFFF)
    if fi is None:
        raise SystemExit("the fighter's skeleton has no joint %#x (limb %d)" % (root_node, limb))
    tr = mka_convert.tracks(rec)
    data = {(t, b): rec[o:tr[i + 1][2]] for i, (t, b, o) in enumerate(tr[:-1])}
    nf = struct.unpack_from("<I", rec, 0x18)[0]
    anim = __import__("mkd_anim").Anim(rec)
    fr = mk.fr
    bone_of = lambda i: ((fr[i].hid & 0xFFFF) - 0x1000) if fr[i].hid is not None and 0x1000 <= (fr[i].hid & 0xFFFF) < 0x1100 else None
    chain = []
    i = fi
    while i >= 0:
        chain.append(i)
        i = fr[i].parent
    chain.reverse()
    sub = set()
    for i in range(len(fr)):
        j = i
        while j >= 0 and j != fi:
            j = fr[j].parent
        if j == fi and i != fi:
            sub.add(i)
    pk, rk = b"", b""
    prev = None
    for f in range(nf + 1):
        R, P = None, None
        for i in chain:
            b = bone_of(i)
            q = anim.rotation(b, f) if b is not None and (4, b) in data else (0.0, 0.0, 0.0, 1.0)
            L = np.array(__import__("mkd_anim").quat_rows(q)).reshape(3, 3).T
            if R is None:
                R, P = L, np.array(anim.translation(f), float)
            else:
                P = P + R @ (mk.W0[i][1] - mk.W0[fr[i].parent][1])
                R = R @ L
        q = prop_rig.mat_q(R)
        if prev is not None and q @ prev < 0:
            q = -q
        prev = q
        pk += struct.pack("<H3h", f, *[int(round(max(-32.0, min(32.0, float(c))) * 1000)) for c in P])
        rk += struct.pack("<H", f) + prop_rig.pack_q(q)
    rb = bone_of(fi)
    keep = [(4, bone_of(i), data[(4, bone_of(i))]) for i in sorted(sub) if bone_of(i) is not None and (4, bone_of(i)) in data]
    return prop_rig.mka_record(name, nf, [(1, rb, pk), (4, rb, rk)] + keep), nf


def scene_map(skel, start=0):
    """(point fn(p, k), rotation fn(R, k), scale): a point / world rotation of the glTF scene the performer's clip
    came from, at prop-clip frame k of a clip started at fatality frame `start` -> the performer's frame in the game
    (his object: floor point, +z = towards the victim), the same mapping his own clip went through (the paired
    clips' per-frame fight-line correction, localize, floor shift, retarget.fit's turn and scale, pelvis origin).
    Props made in the same Blender scene line up with him through it (prop_rig.clip_record)"""
    C, s, gb, floor, loc = skel.fitmap
    o, T = loc if loc is not None else (np.zeros(3), np.eye(3))
    st = getattr(skel, "steady", None)

    def fix(k):
        if not st:
            return None
        return st[max(0, min(len(st) - 1, start + int(k)))]

    def point(p, k=0):
        p = np.asarray(p, float)
        f = fix(k)
        if f is not None:
            R, m, m0 = f
            q = R @ (p - m) + m0
            q[1] = p[1]
            p = q
        q = T.T @ (p - o)
        q[1] -= floor
        r = s * (C @ (q - gb))
        r[1] += s * gb[1]
        return r

    def rot(R, k=0):
        f = fix(k)
        R = np.asarray(R, float)
        if f is not None:
            R = f[0] @ R
        return C @ T.T @ R
    return point, rot, s


# ------------------------------------------------------------------ anim records
def delay(z, n, total):
    """record z started n frames later (first key held before), then held to `total` frames"""
    tr = mka_convert.tracks(z)
    datas = []
    for i, (t, b, o) in enumerate(tr[:-1]):
        d = z[o:tr[i + 1][2]]
        k = RH.KEY_SIZE[t]
        keys = [d[j:j + k] for j in range(0, len(d), k)]
        out = []
        if t == 1:                      # dense: one key per frame
            out += [struct.pack("<H", f) + keys[0][2:] for f in range(n)]
        elif t in (1, 4, 3) or t not in (5, 6, 7):
            out.append(struct.pack("<H", 0) + keys[0][2:])
        for kk in keys:
            f = struct.unpack_from("<H", kk)[0] + n
            if t not in (1,) and f == 0 and out:
                continue
            out.append(struct.pack("<H", f) + kk[2:])
        datas.append(b"".join(out))
    head = bytearray(z[:0x3C])
    nf0 = struct.unpack_from("<I", z, 0x18)[0]
    struct.pack_into("<I", head, 0x18, nf0 + n)
    off = 0x3C + 12 * len(tr)
    table, body = b"", b""
    for (t, b, o), dd in zip(tr[:-1], datas):
        table += struct.pack("<3I", t, b, off + len(body))
        body += dd
    table += struct.pack("<3I", 0, 0, off + len(body))
    rec = head + table + body + z[tr[-1][2]:]
    struct.pack_into("<I", rec, 0x20, mka_convert.state_size(bytes(rec)))
    rec = bytes(rec)
    return RH.hold_to(rec, total) if total > nf0 + n else rec


def cut_front(z, start):
    """drop the first `start` frames (keys before it; the pose at `start` = the nearest earlier key)"""
    if not start:
        return z
    tr = mka_convert.tracks(z)
    datas = []
    for i, (t, b, o) in enumerate(tr[:-1]):
        d = z[o:tr[i + 1][2]]
        k = RH.KEY_SIZE[t]
        keys = [d[j:j + k] for j in range(0, len(d), k)]
        before = [kk for kk in keys if struct.unpack_from("<H", kk)[0] <= start]
        after = [kk for kk in keys if struct.unpack_from("<H", kk)[0] > start]
        out = []
        if before and t not in (5, 6, 7):
            out.append(struct.pack("<H", 0) + before[-1][2:])
        out += [struct.pack("<H", struct.unpack_from("<H", kk)[0] - start) + kk[2:] for kk in after]
        datas.append(b"".join(out))
    head = bytearray(z[:0x3C])
    struct.pack_into("<I", head, 0x18, struct.unpack_from("<I", z, 0x18)[0] - start)
    off = 0x3C + 12 * len(tr)
    table, body = b"", b""
    for (t, b, o), dd in zip(tr[:-1], datas):
        table += struct.pack("<3I", t, b, off + len(body))
        body += dd
    table += struct.pack("<3I", 0, 0, off + len(body))
    rec = head + table + body + z[tr[-1][2]:]
    struct.pack_into("<I", rec, 0x20, mka_convert.state_size(bytes(rec)))
    return bytes(rec)


def find_anim(ssf, name):
    d = open(ssf, "rb").read()
    for t, c in ces.top_chunks(d):
        if c[:4] != b" CES":
            continue
        r = ces.nested_items(c)
        for tt, x, b in (r[1] if r else ()):
            if b[:3] == b"MKA" and mka_convert.name(b).lower().startswith(name.lower()[:19]):
                return b
    raise SystemExit("no animation %s in %s" % (name, ssf))


def spinerip_template(art):
    d = open(os.path.join(art, "fatalityanims.ssf"), "rb").read()
    for t, c in ces.top_chunks(d):
        r = ces.nested_items(c) if c[:4] == b" CES" else None
        if r and any(b[:3] == b"MKA" and mka_convert.name(b).startswith("FT_spinerip_1_2plyr") for tt, x, b in r[1]):
            return c
    raise SystemExit("fat_anims_spinerip.sec not found in fatalityanims.ssf")


# ------------------------------------------------------------------ script
DEFAULT_CAMERA = "0:0.7,3.6,1.4,0.7,1.0;240:1.3,1.2,1.3,0,1.1,0.04;v:0.9,3.2,1.3,1.2,0.8"


def shots(spec, victim_start):
    out = []
    for part in [x for x in spec.split(";") if x.strip()]:
        fr, nums = part.split(":")
        fr = max(0, victim_start - 20) if fr.strip() == "v" else int(fr)
        v = [float(x) for x in nums.split(",")]
        out.append((fr, (v + [0.0])[:6]))
    return sorted(out)


GORE_DEFAULT = (0, 0.06, 0.035, 120)        # limb 0 = head; thrown up / out (m per tick); the stump pumps 120 ticks


def floor_frame(vskel, nf, lead=3):
    """game frame just before the victim's head reaches the floor in a 2-person clip (first fall of the head below
    a third of its standing height, after being well above it), or None"""
    hj = next((j.index for j in vskel.J if j.name == "head"), None)
    if hj is None or len(vskel.poses) < 2:
        return None
    hs = [p[hj][1][1] - vskel.floor for p in vskel.poses]
    h0 = max(hs[0], 0.5)
    up = False
    for f, h in enumerate(hs):
        if h > 0.6 * h0:
            up = True
        elif up and h < 0.35 * h0:
            return max(0, int(round(f / float(len(hs) - 1) * nf)) - lead)
    return None


from fatality_fx import BONES, FX, FX_NAMES, EFFECTS, LIMBS, LIMB_ROOT, GORE_IDX, PROP_MAX   # noqa: E402  (effect tables shared with the editor)


def _bone(x, default):
    x = (x or "").strip().lower()
    return default if not x else BONES[x] if x in BONES else int(x, 0)


def _prop_event(kind, arg):
    """op words for the prop / gore model / weapon effects (src/recomp/fatprops.inc.c sub-ops 13..24)"""
    head, _, part = arg.partition("@")
    hv = [x.strip() for x in head.split(",") if x.strip()]
    pv = [x.strip() for x in part.split(",")]
    bone = _bone(pv[0], 0x19) if part else 0x19
    nums = [float(x) for x in pv[1:] if x]
    if kind == "weapon":
        what = (hv[0] if hv else "out").lower()
        left = 1 if any(x.lower() == "left" for x in hv[1:] + pv[1:]) else 0
        if what == "out":
            return [17, left]
        if what in ("hide", "show"):
            return [18, left, 1 if what == "hide" else 0]
        if what == "stick":
            return [19, left, _bone(pv[0], 9)]
        raise SystemExit("weapon:%s? (out, hide, show, stick@<part>)" % what)
    if kind.startswith("gore"):
        name = (hv[0] if hv else "").lower()
        if name not in GORE_IDX:
            raise SystemExit("unknown gore model %r (one of %s)" % (name, ", ".join(GORE_IDX)))
        k = GORE_IDX[name]
        if kind == "gore":
            who = 1 if len(hv) > 1 and hv[1].lower() in ("them", "victim", "opponent") else 0
            o = (nums + [0.0] * 3)[:3]
            return [13, k, who, bone, F(o[0]), F(o[1]), F(o[2])]
        if kind == "gorethrow":
            up, out = ([float(x) for x in hv[1:3]] + [0.08, 0.05])[:2] if len(hv) > 1 else (0.08, 0.05)
            return [15, k, F(up), F(out)]
        if kind == "gorestick":
            return [16, k, _bone(pv[0], 9)]
        return [14, k]
    n = int(hv[0]) if hv else 0
    if not 0 <= n < PROP_MAX:
        raise SystemExit("prop number %d (0..%d)" % (n, PROP_MAX - 1))
    if kind == "prop":
        who = 1 if len(hv) > 1 and hv[1].lower() in ("them", "victim", "opponent") else 0
        o = (nums + [0.0] * 6)[:6]
        return [20, n, who, bone] + [F(x) for x in o]
    if kind == "propthrow":
        return [22, n, F(nums[0] if nums else 0.2), _bone(pv[0], 9)]
    if kind == "propstick":
        return [23, n, _bone(pv[0], 9)]
    if kind == "propdrop":
        return [24, n]
    return [21, n]


def prop_anchor(opts):
    """propanim options me / them [turn=<deg>] [off=<x>/<y>/<z>] -> None (the fatality's Blender scene) or
    (who, turn deg, (x, y, z)): the prop's own glTF origin at that fighter's feet when the clip starts, its +z
    (front) towards the other fighter turned by `turn`, moved by off (m: x = the fighter's left/right, z = towards
    the other fighter)"""
    who = "them" if "them" in opts else "me" if "me" in opts else None
    if not who:
        return None
    turn, off = 0.0, (0.0, 0.0, 0.0)
    for o in opts:
        if o.startswith("turn="):
            turn = float(o[5:])
        elif o.startswith("off="):
            v = [float(x) for x in o[4:].split("/")] + [0.0, 0.0, 0.0]
            off = tuple(v[:3])
    return (who, turn, off)


def anchor_map(anchor):
    """(point fn, rotation fn, scale 1) for an anchored prop clip: the prop's file space -> axes of the fighter it
    stands at (performer's axes: +z towards the opponent; at the opponent the prop is turned round to face back)"""
    who, turn, off = anchor
    a = math.radians(turn + (180.0 if who == "them" else 0.0))
    c, sn = math.cos(a), math.sin(a)
    Ry = np.array([[c, 0, sn], [0, 1, 0], [-sn, 0, c]])
    o = np.array(off, float)
    if who == "them":                 # off is given towards the other fighter: flip x / z with the half turn
        o = np.array([-o[0], o[1], -o[2]])
    return (lambda p, k=0: Ry @ np.asarray(p, float) + o), (lambda R, k=0: Ry @ np.asarray(R, float)), 1.0


def file_frame(text, fps):
    """an effect's frame: game frames (60 a second), or "b<n>" = frame n of the glTF file (its Blender timeline at
    `fps`, e.g. b141 at 24 fps = game frame 352)"""
    t = str(text).strip().lower()
    if t[:1] == "b":
        if not fps:
            raise SystemExit("effect at %r: the file's frame rate is unknown (give a game frame)" % text)
        return int(round(float(t[1:]) * 60.0 / fps))
    return int(t)


def gore_events(spec, floor_at, clips=None, fps=None):
    """"<frame|floor>:<effect>;..." -> [(frame, text, op words after 0xF5)]. Effects:
         head | rarm | larm | rleg | lleg | torso | <limb #> [,<up>,<out>,<pump ticks>]   limb flies off
         explode                                       the whole body bursts apart
         hand:<limb>[,right|left][,<x>,<y>,<z>]        limb ripped off into the performer's hand (offset in the hand)
         fx:<name>[@<part>]                            blood_fx effect (FX_NAMES) at a body part
         spray[@<part>][,<bits>]                       blood spray (bits 1, 2, 7 spurts, 0x18 gush)
         puddle[@<part>]                               blood puddle under a body part
         snd:<group>                                   shared fight sound (fatality_fx.SND_GROUPS, e.g. 11 squirt)
         scream:g<group> | scream:<voice>              the opponent screams (voice group or one voice 0..91)
         say:g<group> | say:<voice>                    the fighter's own voice
         gore:<model>,me|them@<part>[,x,y,z]          gameart gore model (fatality_fx.GORE_MODELS) held on a bone
         gorethrow:<model>[,<up>,<out>]  gorestick:<model>@<part>  goregone:<model>   ... thrown / stuck in the
                                                       opponent's part / gone
         weapon:out|hide|show[,left]   weapon:stick@<part>[,left]   the fighter's weapon (weapon style)
         prop:<n>,me|them@<part>[,x,y,z[,ax,ay,az]]   own prop EDPROP<n> (sh_ model, model_tools.add_fat_prop) held
         propthrow:<n>@<part>[,<speed>]  propstick:<n>@<part>  propdrop:<n>  propgone:<n>   ... flies at the
                                                       opponent's part and sticks / sticks / falls / gone
         limbanim:<limb>,<clip>[,skin=<name>][,loop][,<speed>]   the opponent's limb comes off and plays a clip of
                                                       the fatality's glTF (the opponent's skin of a paired file, or
                                                       skin=), in the opponent's frame as the paired half
         propanim:<n>,<clip>[,held][,loop][,<speed>][,me|them[,turn=<deg>][,off=<x>/<y>/<z>]]
                                                       own prop with joints or object animation (prop_rig.py) plays
                                                       a clip of its glTF; me / them = the prop's own file origin at
                                                       that fighter's feet, front towards the other (prop_anchor);
                                                       free = placed in the fighter's frame as in the Blender scene
                                                       the fatality clip came from (clip frame 0 at this frame);
                                                       held = stays on its bone / where it sticks, only its joints
                                                       move; loop = starts again (else holds its last frame)
       parts: head neck chest pelvis rhand lhand (or a bone slot number); offsets in the bone's space (m)
       clips: dict filled with (prop, clip, held, start frame) -> fatality-section slot (3..11) for the propanim
       records"""
    out = []
    clips = {} if clips is None else clips
    for part in [x for x in (spec or "").split(";") if x.strip()]:
        fr, _, rest = part.partition(":")
        fr = fr.strip()
        if fr == "floor":
            if floor_at is None:
                raise SystemExit("effect at 'floor': the victim's head never reaches the floor in this clip (give a frame)")
            fr = floor_at
        else:
            fr = file_frame(fr, fps)
        rest = rest.strip() or "head"
        kind, _, arg = rest.partition(":")
        v = [x.strip() for x in (arg if arg else kind).split(",")]
        k0 = kind.split(",")[0].split("@")[0].strip().lower()
        if k0 in ("gore", "gorethrow", "gorestick", "goregone", "prop", "propthrow", "propstick", "propdrop",
                  "propgone", "weapon"):
            out.append((fr, "%s %s" % (k0, arg), _prop_event(k0, arg)))
            continue
        if k0 == "limbanim":
            hv = [x.strip() for x in arg.split(",") if x.strip()]
            if len(hv) < 2:
                raise SystemExit("limbanim:<limb>,<clip>[,skin=<name>][,loop][,<speed>]")
            limb = LIMBS.get(hv[0].lower(), None)
            if limb is None:
                limb = int(hv[0]) if hv[0].isdigit() else None
            if limb is None or not 0 <= limb <= 14 or limb == 13:
                raise SystemExit("unknown limb %r (one of %s)" % (hv[0], ", ".join(LIMBS)))
            clip = hv[1]
            opts = hv[2:]
            skin = next((x.split("=", 1)[1] for x in opts if x.lower().startswith("skin=")), None)
            loop = any(x.lower() == "loop" for x in opts)
            speed = next((float(x) for x in opts if x.replace(".", "", 1).isdigit()), 1.0)
            key = ("limb", limb, clip, skin)
            if key not in clips:
                if len(clips) >= PROP_CLIP_SLOTS[1] - PROP_CLIP_SLOTS[0] + 1:
                    raise SystemExit("at most %d prop / limb clips per fatality" % (PROP_CLIP_SLOTS[1] - PROP_CLIP_SLOTS[0] + 1))
                clips[key] = PROP_CLIP_SLOTS[0] + len(clips)
            out.append((fr, "limb %d comes off and plays %s%s" % (limb, clip, " looping" if loop else ""),
                        [26, limb, clips[key], 2 if loop else 0, F(speed)]))
            continue
        if k0 == "propanim":
            hv = [x.strip() for x in arg.split(",") if x.strip()]
            if len(hv) < 2:
                raise SystemExit("propanim:<prop>,<clip>[,held][,loop][,<speed>]")
            n, clip = int(hv[0]), hv[1]
            if not 0 <= n < PROP_MAX:
                raise SystemExit("prop number %d (0..%d)" % (n, PROP_MAX - 1))
            opts = [x.lower() for x in hv[2:]]
            held, loop = "held" in opts, "loop" in opts
            speed = next((float(x) for x in opts if x.replace(".", "", 1).isdigit()), 1.0)
            anchor = prop_anchor(opts)
            if held and anchor:
                raise SystemExit("propanim: a held clip stays where the prop is held (no me / them)")
            key = (n, clip, held, 0 if held else int(fr)) + ((anchor,) if anchor else ())
            if key not in clips:
                if len(clips) >= PROP_CLIP_SLOTS[1] - PROP_CLIP_SLOTS[0] + 1:
                    raise SystemExit("at most %d prop clips per fatality" % (PROP_CLIP_SLOTS[1] - PROP_CLIP_SLOTS[0] + 1))
                clips[key] = PROP_CLIP_SLOTS[0] + len(clips)
            out.append((fr, "prop %d plays %s%s%s%s" % (n, clip, " (held)" if held else "", " looping" if loop else "",
                                                     " at %s's feet" % ("the opponent" if anchor[0] == "them" else "the fighter")
                                                     if anchor else ""),
                        [25, n, clips[key], (1 if held else 0) | (2 if loop else 0) |
                         ({"them": 4, "me": 8}[anchor[0]] if anchor else 0), F(speed), F(1.0)]))
            continue
        if k0 == "explode":
            out.append((fr, "body bursts apart", [2]))
        elif k0 == "hand":
            limb = LIMBS.get(v[0].lower(), None)
            limb = int(v[0], 0) if limb is None else limb
            side = v[1].lower() if len(v) > 1 and v[1].lower() in ("left", "right") else "right"
            nums = [float(x) for x in v[2 if len(v) > 1 and v[1].lower() in ("left", "right") else 1:]] + [0.0] * 3
            out.append((fr, "limb %d into the %s hand" % (limb, side),
                        [3, limb, 0x18 if side == "left" else 0x19, F(nums[0]), F(nums[1]), F(nums[2])]))
        elif k0 == "fx":
            name, _, b = v[0].partition("@")
            if name not in FX_NAMES:
                raise SystemExit("unknown effect %r (one of %s)" % (name, ", ".join(FX_NAMES)))
            out.append((fr, "effect %s at bone %d" % (name, _bone(b, 0x0D)), [4, FX_NAMES.index(name), _bone(b, 0x0D)]))
        elif k0 in ("snd", "scream", "say"):
            d = arg.strip().lower()
            if k0 == "snd":
                out.append((fr, "sound group %s" % d, [7, int(d, 0)]))
            elif d.startswith("g"):
                out.append((fr, "%s voice group %s" % ("opponent screams:" if k0 == "scream" else "fighter:", d[1:]),
                            [8 if k0 == "scream" else 12, int(d[1:], 0)]))
            else:
                out.append((fr, "%s voice %s" % ("opponent says" if k0 == "scream" else "fighter says", d),
                            [9 if k0 == "scream" else 10, int(d, 0)]))
        elif k0 in ("spray", "puddle"):
            b = rest.split(",")[0].partition("@")[2]
            if k0 == "spray":
                bits = int(rest.split(",")[1], 0) if "," in rest else 0x18
                out.append((fr, "blood spray at bone %d" % _bone(b, 0x0D), [5, bits, _bone(b, 0x0D)]))
            else:
                out.append((fr, "puddle under bone %d" % _bone(b, 9), [6, _bone(b, 9)]))
        else:
            limb = LIMBS.get(v[0].lower(), None)
            limb = int(v[0], 0) if limb is None else limb
            nums = [float(x) for x in v[1:]]
            g = list(GORE_DEFAULT)
            g[0] = limb
            g[1:1 + len(nums[:3])] = nums[:3]
            out.append((fr, "limb %d flies off (up %.3f, out %.3f), neck pumps %d ticks" % (g[0], g[1], g[2], int(g[3])),
                        [0, g[0], F(g[1]), F(g[2]), int(g[3])]))
    return sorted(out, key=lambda e: e[0])


def root_y0(rec):
    """frame-0 root (pelvis) height of an MKA3 record, m above the floor (type-1 track, keys u16 frame + 3 x s16 mm)"""
    o = 0x3C
    while o + 12 <= len(rec):
        t, bone, off = struct.unpack_from("<3I", rec, o)
        if t == 0:
            break
        if t == 1:
            return struct.unpack_from("<H3h", rec, off)[2] / 1000.0
        o += 12
    return None


def script(perf_end, music_id, cams=(), free_height=False, place=None, gore=(), heights=None):
    ins, fighter = RH.ins, RH.fighter
    w = ins(728) + ins(0xFF000005, 0xD, 0)
    w += ins(34, 0x1B4, 0x23)                  # performer: the custom animation
    w += ins(35, 0x1B5, 0x23)                  # victim
    if place:                                  # 2-person clip: victim exactly `place` m in front (native 52 op 0xF2)
        # + both bodies' frame-0 heights (the game only adds the root track's changes to where they stand)
        w += ins(52, 0xF2, F(place), *([F(heights[0]), F(heights[1])] if heights and None not in heights else []))
    w += ins(276, F(1.0))
    w += fighter(0x10) + ins(1413, RH.PH, F(1.0))
    w += fighter(0x28) + ins(1413, RH.PH, F(1.0))
    if free_height:                            # lifts / throws: no floor contact (object flags 0x100 / 0x200, n103)
        for off in (0x04, 0x1C):
            for bit in (8, 9):
                w += fighter(off) + ins(103, RH.PH, bit, 0)
    # no n156 here: it waits for the 'in' pair (n34 / n35) to finish, i.e. the whole custom animation
    if music_id:
        w += ins(162, music_id)
    # camera shots (native 52 op 0xF0) and gore (op 0xF5: limb off, thrown, neck blood, puddle where it lands),
    # in frame order: n129 waits until the performer's animation reaches that frame
    ev = [(fr, 0, v) for fr, v in cams] + [(fr, 1, g[-1]) for fr, *g in gore]
    for fr, kind, v in sorted(ev, key=lambda e: (e[0], e[1])):
        if fr > 0:
            w += ins(129, F(float(fr)))
        if kind == 0:
            w += ins(52, 0xF0, *[F(x) for x in v])
        else:
            w += ins(52, 0xF5, *v)
    w += ins(129, F(perf_end))
    w += ins(156)
    return w + [0]


PAIRED_CAMERA = "0:0.7,3.8,1.5,0.7,1.1;150:0.2,3.4,2.0,0.9,1.4,0.04;330:1.5,3.2,1.2,1.6,0.6,0.04"


def fat_table(m, art):
    """index of the module's *_fat_data_tbl proc; a fighter without fatalities (the plain DA bases of new
    fighters) gets an empty one shaped like Scorpion's, linked from player data field 33"""
    ti = [i for i, q in enumerate(m.procs) if m.name(q[0]).endswith("_fat_data_tbl")]
    if ti:
        return ti[0]
    k, dm = add_special.main_module(open(os.path.join(art, "scorpion.ssf"), "rb").read())
    dp = next(i for i, q in enumerate(dm.procs) if dm.name(q[0]).endswith("_fat_data_tbl")) + 1
    ddesc, dnf, dcnt = dm.proc_desc(dp)
    pdi = next(i for i, q in enumerate(m.procs) if m.name(q[0]).endswith("_player_data"))
    stem = m.name(m.procs[pdi][0])[:-len("_player_data")]
    fp = m.add_proc(stem + "_fat_data_tbl", ddesc, bytes(4 * dnf * dcnt), dcnt)
    struct.pack_into("<I", m.data, 4 * (m.procs[pdi][2] + 33), fp)
    print("  new %s_fat_data_tbl (player data field 33)" % stem)
    return fp - 1


def victim_anim(a, art, nf):
    """--victim <file>:<anim>[@start]: timed to end --victim-end frames before the performer's end"""
    vf, vn = a.victim.split(":", 1)
    vstart = 0
    if "@" in vn:
        vn, vstart = vn.split("@")
        vstart = int(vstart)
    vrec = cut_front(mka_convert.retarget(find_anim(os.path.join(art, vf) if not os.path.isabs(vf) else vf, vn)), vstart)
    vlen = struct.unpack_from("<I", vrec, 0x18)[0]
    lead = max(0, nf - a.victim_end - vlen)
    print("  performer %d frames; victim %s from frame %d: %d frames, starts at %d" % (nf, vn, vstart, vlen, lead))
    return delay(vrec, lead, nf + 60), lead


# ------------------------------------------------------------------ the file a fatality was made from
KEEP_DIR = "editor_models"


def find_source(game, mod, path, kept=None):
    """the glTF a fatality was made from: its own path, else the copy kept in the mod (keep_source), else the same
    file somewhere in the game folder (the path was written on another computer, or the game folder moved)"""
    if path and os.path.exists(path):
        return path
    if kept:
        k = os.path.join(fighters.mod_path(game, mod), kept)
        if os.path.exists(k):
            return k
    if path:
        parts = [q for q in str(path).replace("\\", "/").split("/") if q]
        for n in range(1, min(6, len(parts))):
            c = os.path.join(game, *parts[-n:])
            if os.path.exists(c):
                return c
    return None


def keep_source(mdir, slot, src):
    """copy the fatality's glTF into mods/<id>/editor_models/fatality<slot>/ (a .gltf with its .bin and pictures),
    so its effects, sounds and input can be changed later without the original file; returns the copy's path
    relative to the mod folder"""
    rel = os.path.join(KEEP_DIR, "fatality%d" % slot, os.path.basename(src))
    dst_dir = os.path.join(mdir, KEEP_DIR, "fatality%d" % slot)
    if os.path.abspath(src).startswith(os.path.abspath(dst_dir) + os.sep):
        return rel                                           # made from the kept copy itself
    tmp = dst_dir + ".new"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    shutil.copyfile(src, os.path.join(tmp, os.path.basename(src)))
    if src.lower().endswith(".gltf"):
        try:
            g = json.load(open(src, encoding="utf-8"))
            for it in (g.get("buffers") or []) + (g.get("images") or []):
                u = it.get("uri")
                if u and not u.startswith("data:"):
                    from urllib.parse import unquote
                    f = os.path.join(os.path.dirname(src), unquote(u))
                    if os.path.exists(f):
                        o = os.path.join(tmp, unquote(u))
                        os.makedirs(os.path.dirname(o), exist_ok=True)
                        shutil.copyfile(f, o)
        except Exception as e:
            print("  (the .gltf's own files were not all kept: %s)" % e)
    shutil.rmtree(dst_dir, ignore_errors=True)
    os.rename(tmp, dst_dir)
    return rel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("game")
    ap.add_argument("mod")
    ap.add_argument("anim")
    ap.add_argument("--name")
    ap.add_argument("--slot", type=int, default=2)
    ap.add_argument("--button")
    ap.add_argument("--input")
    ap.add_argument("--victim", default="scorpion.ssf:HK_neckbreak_1@55")
    ap.add_argument("--victim-end", type=int, default=30)
    ap.add_argument("--music")
    ap.add_argument("--clip", default="0")
    ap.add_argument("--camera")
    ap.add_argument("--camera-anim", dest="camera_anim",
                    help='the game\'s own fatality camera (fat_camera.py): "stock:<name>" (a stock fatality\'s camera, '
                         'fat_camera.py list) or "<frame>:x,y,z,look x,look y,look z[,roll];..." (metres from the '
                         'performer\'s feet, +z towards the victim, -x the viewer\'s side); replaces --camera')
    ap.add_argument("--skin", default="0")
    ap.add_argument("--names", default="auto", choices=import_skinned.NAMES_CHOICES)
    ap.add_argument("--paired", metavar="SKIN")
    ap.add_argument("--distance", type=float, default=None)
    ap.add_argument("--gore", help='effects "<frame|floor>:<effect>;..." e.g. "floor:head" or "200:explode" '
                    '(see gore_events)')
    ap.add_argument("--remove", action="store_true")
    a = ap.parse_args()
    run(a)


def run(a, log=print):
    """apply / remove one slot's custom fatality on the fighter's CURRENT files (style swaps, own animations and
    other editor changes made since are kept). custom_fatalities.json remembers each slot's settings, the section
    and function it uses and what the slot held before (restored by --remove)."""
    global print
    old_print, print = print, log
    try:
        mdir = fighters.mod_path(a.game, a.mod)
        jpath = os.path.join(mdir, "custom_fatalities.json")
        done = json.load(open(jpath)) if os.path.exists(jpath) else {}
        key = str(a.slot)
        if a.remove:
            ent = done.pop(key, None)
            if ent:
                restore(a.game, a.mod, a.slot, ent)
        else:
            prev = done.get(key, {})
            given = a.anim
            src = find_source(a.game, a.mod, a.anim, prev.get("anim_kept"))
            if not src:
                raise SystemExit("the animation file is gone: %s" % a.anim)
            a.anim = src
            entry = {k: v for k, v in vars(a).items() if k not in ("game", "mod", "remove")}
            for k in ("anim", "music"):
                if entry.get(k) and os.path.exists(entry[k]):
                    entry[k] = os.path.abspath(entry[k])
            entry["prev"] = prev.get("prev") or snapshot(a.game, a.mod, a.slot)
            # the two slots need their own section / function names
            x = (prev.get("name") or a.name or a.mod).lower()       # a rerun keeps its section / function
            if any((o.get("name") or a.mod).lower() == x for k_, o in done.items() if k_ != key):
                x = "%s%d" % (x, a.slot)
            entry["name"] = x
            entry["old_sec"] = prev.get("sec") or ("fat_anims_%s.sec" % (prev.get("name") or a.mod).lower() if prev else None)
            entry["music_id"] = prev.get("music_id")
            info = apply(argparse.Namespace(game=a.game, mod=a.mod, **{k: v for k, v in entry.items() if k != "prev"}))
            entry.update(info)
            entry.pop("old_sec", None)
            entry["anim_kept"] = keep_source(mdir, a.slot, src)
            kdir = os.path.abspath(os.path.join(mdir, KEEP_DIR)) + os.sep
            if prev.get("anim") and (entry["anim"].startswith(kdir) or not (given and os.path.exists(given))
                                     or os.path.abspath(given) != os.path.abspath(src)):
                entry["anim"] = prev["anim"]                 # remade from the kept copy: remember the user's file
            done[key] = entry
        json.dump(done, open(jpath, "w"), indent=1)
        print("done: %s" % mdir)
    finally:
        print = old_print


def _roster(mdir):
    rpath = os.path.join(mdir, "roster.ini")
    lines = open(rpath).read().split("\n")
    get = lambda k: next((l.split("=", 1)[1].strip() for l in lines if l.split("=")[0].strip() == k), None)
    files = [get("file")] + ([get("alt_file")] if get("alt_file") else [])
    return rpath, lines, get, files


def _fat_key(slot):
    """roster key + fatality number of a slot: 1 / 2 = `fatality`, 4 / 5 = the second character's (sidekick
    fighters: records 4 / 5 of the 6-record table, `partner_fatality = <button> 1|2 ...`)"""
    return ("partner_fatality", slot - 3) if slot > 3 else ("fatality", slot)


def _fat_line(lines, slot):
    key, n = _fat_key(slot)
    return next((j for j, l in enumerate(lines) if l.split("=")[0].strip() == key and l.split()[3:4] == [str(n)]), None)


def snapshot(game, mod, slot):
    """what the slot holds now: each costume's fat_data_tbl record + the roster fatality line"""
    mdir = fighters.mod_path(game, mod)
    art = os.path.join(game, "orig", "mkd", "art")
    rpath, lines, get, files = _roster(mdir)
    recs = []
    for f_ in files:
        d = open(os.path.join(mdir, "files", f_), "rb").read()
        k, m = add_special.main_module(d)
        ti = next((i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_fat_data_tbl")), None)
        if ti is None:
            recs.append(None)
            continue
        nm_, doff, widx, count = m.procs[ti]
        r = 6 * (slot - 1)
        w = list(struct.unpack_from("<%dI" % (6 * count), m.data, 4 * widx))
        recs.append(w[r:r + 6] if r + 6 <= len(w) else None)
    j = _fat_line(lines, slot)
    return {"records": recs, "line": lines[j] if j is not None else None}


def restore(game, mod, slot, ent):
    """--remove: the slot's record and input as they were before the first custom fatality on it (the section and
    function stay in the pack, unused)"""
    mdir = fighters.mod_path(game, mod)
    rpath, lines, get, files = _roster(mdir)
    prev = ent.get("prev") or {"records": [], "line": None}
    for n, f_ in enumerate(files):
        p = os.path.join(mdir, "files", f_)
        d = open(p, "rb").read()
        k, m = add_special.main_module(d)
        ti = next((i for i, q in enumerate(m.procs) if m.name(q[0]).endswith("_fat_data_tbl")), None)
        if ti is None:
            continue
        nm_, doff, widx, count = m.procs[ti]
        words = list(struct.unpack_from("<%dI" % (6 * count), m.data, 4 * widx))
        r = 6 * (slot - 1)
        old = prev["records"][n] if n < len(prev.get("records", [])) and prev["records"][n] else [0] * 6
        if r + 6 <= len(words):
            words[r:r + 6] = old
            m.set_proc_words(ti + 1, words, count)
            open(p, "wb").write(mkd_model.rebuild_ssf(d, {k: m.build()}))
    j = _fat_line(lines, slot)
    if j is not None:
        if prev.get("line"):
            lines[j] = prev["line"]
        else:
            del lines[j]
    elif prev.get("line"):
        lines.insert(next(i for i, l in enumerate(lines) if l.startswith("name")) + 1, prev["line"])
    lines = _drop_music(lines, slot)
    open(rpath, "w").write("\n".join(lines).rstrip("\n") + "\n")
    print("fatality %d: back to what it was" % slot)


def _drop_music(lines, slot):
    """remove the slot's music line (and its comment)"""
    sid = None
    for l in lines:
        t = l.strip()
        if t.startswith("; custom fatality %d music = sound " % slot):
            sid = t.rsplit(" ", 1)[1].lower()
    if sid is None:
        return lines
    return [l for l in lines if not l.strip().startswith("; custom fatality %d music" % slot)
            and l.split("=")[0].strip().lower() != sid]


def steady_pair(skel, vskel, window=10, log=print, turn=False):
    """keep the pair on the fight line: wrestling clips walk and circle round the ring, but the game keeps both
    fighters' objects where the move started (the camera and the fight line stay put), so the bodies wandered off
    to the side and the move ended off the line. Every frame of BOTH skeletons gets the same turn about the up axis
    and shift (contact between them is kept exactly): the line between the pelvises keeps its frame-0 direction,
    the midpoint stays at the frame-0 midpoint. The angle is smoothed and taken from frames where they are apart"""
    n = min(len(skel.poses), len(vskel.poses))
    a = [skel.pelvis_xz(f) for f in range(n)]
    b = [vskel.pelvis_xz(f) for f in range(n)]
    ang, wt = [], []
    for f in range(n):
        d = b[f] - a[f]
        ang.append(math.atan2(d[0], d[2]))
        wt.append(max(0.0, min(1.0, (float(np.linalg.norm(d)) - 0.3) / 0.5)))
    # the turn to undo = the SLOW part of the line's turning only (walking / circling round the ring). A fast
    # swing (more than max_rate a frame, e.g. the victim carried over the performer's head in a carry over the head or a
    # suplex, where the pelvises cross and the line turns ~180 degrees in a few frames) or frames where they are
    # too close for a direction are real motion: undoing them spun both bodies round mid-move (user report
    # Jan 1 2027, a paired move flipped at frame 117 and broke its prop)
    max_rate = math.radians(3.0)
    cum, acc = [0.0], 0.0
    for f in range(1, n):
        dl = math.atan2(math.sin(ang[f] - ang[f - 1]), math.cos(ang[f] - ang[f - 1]))
        if wt[f] >= 0.5 and wt[f - 1] >= 0.5 and abs(dl) <= max_rate:
            acc += dl
        cum.append(acc)
    sm = []
    for f in range(n):                              # smoothed, so the correction never jitters
        g0, g1 = max(0, f - window), min(n, f + window + 1)
        sm.append(ang[0] + sum(cum[g0:g1]) / float(g1 - g0))
    sm[0] = ang[0] + cum[0]
    th0, m0 = ang[0], (a[0] + b[0]) * 0.5
    turned = 0.0
    steady = []
    for f in range(n):
        # turn = False (default since Jan 1 2027, user's call): the clip keeps its own directions, only the pair's
        # midpoint is held in place; the fatality camera frames the move, and any turning here spun bodies mid-move
        al = th0 - sm[f] if turn else 0.0
        al = math.atan2(math.sin(al), math.cos(al))
        turned = max(turned, abs(al))
        ca, sa = math.cos(al), math.sin(al)
        R = np.array([[ca, 0.0, sa], [0.0, 1.0, 0.0], [-sa, 0.0, ca]])
        m = (a[f] + b[f]) * 0.5
        steady.append((R, m.copy(), m0.copy()))
        for sk in (skel, vskel):
            p = sk.poses[f]
            for k in range(len(p)):
                q = p[k][1] - m
                q = R @ q + m0
                q[1] = p[k][1][1]
                p[k] = (R @ p[k][0], q)
    for sk in (skel, vskel):        # frames past the shorter clip: hold the last correction
        for f in range(n, len(sk.poses)):
            sk.poses[f] = list(sk.poses[n - 1])
    skel.steady = vskel.steady = steady      # props from the same scene get the same correction (scene_map)
    log("  kept on the fight line: turned up to %d degrees, shifted up to %.2f m"
        % (round(math.degrees(turned)), max(float(np.linalg.norm((a[f] + b[f]) * 0.5 - m0)) for f in range(n))))


def paired_skels(skel, anim, clip, vskin, names, fighter_ssf, distance=None, steady=True):
    """the victim half of a 2-person clip: (victim GltfSkel, distance the game places it in front). Both skeletons
    are moved into their own fighter's frame. The performer's frame = where he stands at frame 0, facing the victim;
    the victim's = in front of him, facing him (where the game's 2-player start / script op 0xF2 / 0xF3 puts him)"""
    vskel = GltfSkel(anim, clip, vskin, names)
    if steady:
        steady_pair(skel, vskel)
    o, ov = skel.pelvis_xz(), vskel.pelvis_xz()
    fwd = ov - o
    dist = float(np.linalg.norm(fwd))
    if dist < 0.05:
        raise SystemExit("the two skeletons start at the same place")
    fwd /= dist
    # both halves must use ONE scale (the performer's fit), or the carry drifts apart: the victim's poses are
    # pre-scaled by sp / sv, so its retarget (which scales by sv) ends up at sp
    mk = GR.MkdSkel(open(fighter_ssf, "rb").read())
    sp, sv = GR.fit(skel, mk)[1], GR.fit(vskel, mk)[1]
    place = distance if distance else dist * sp
    skel.localize(o, fwd)
    vskel.localize(o + fwd * dist, -fwd)
    k = sp / sv
    vskel.kscale = k
    for q in vskel.poses:
        for j in range(len(q)):
            q[j] = (q[j][0], q[j][1] * k)
    vskel.floor *= k
    print("  paired: victim %.2f m away in the scene, placed %.2f m in front in the game (scale %.3f / %.3f)"
          % (dist, place, sp, sv))
    return vskel, place


def apply(a):
    if a.camera is None:
        a.camera = PAIRED_CAMERA if a.paired else DEFAULT_CAMERA
    mdir = fighters.mod_path(a.game, a.mod)
    art = os.path.join(a.game, "orig", "mkd", "art")
    x = (a.name or a.mod).lower()
    sec_name = "fat_anims_%s.sec" % x
    old_sec = getattr(a, "old_sec", None)
    rpath = os.path.join(mdir, "roster.ini")
    lines = open(rpath).read().split("\n")
    get = lambda k: next((l.split("=", 1)[1].strip() for l in lines if l.split("=")[0].strip() == k), None)
    files = [get("file")] + ([get("alt_file")] if get("alt_file") else [])
    packs = ["pack"] + (["alt_pack"] if get("alt_pack") else [])
    # the performer's animation, on the main costume's skeleton
    skel = GltfSkel(a.anim, a.clip, a.skin, a.names)
    print("glTF clip: %.2f s, %d joints" % (skel.duration, len(skel.J)))
    vskel, place = (paired_skels(skel, a.anim, a.clip, a.paired, a.names, os.path.join(mdir, "files", files[0]), a.distance)
                    if a.paired else (None, None))
    main_ssf = os.path.join(mdir, "files", files[0])
    nf_est = max(2, int(round(skel.duration * GR.FPS)))
    prop_clips = {}
    import gltf_io
    src_fps = gltf_io.source_fps(*gltf_io.read_glb(a.anim), clip=a.clip) if a.anim.lower().endswith((".glb", ".gltf")) else None
    if src_fps:
        print("  the file is animated at %s frames a second (its frame n = game frame n x %.2f)" % (src_fps, 60.0 / src_fps))
    gore = gore_events(getattr(a, "gore", None), floor_frame(vskel, nf_est) if vskel is not None else None, prop_clips,
                       fps=src_fps)
    for fr, text, w in gore:
        print("  effect at frame %d: %s" % (fr, text))
    tmpl_sec = spinerip_template(art)
    tmpl_rec = [b for t, n, b in add_special.sec_items(tmpl_sec) if b[:3] == b"MKA"][1]
    perf, nf = retarget_clip(skel, main_ssf, tmpl_rec)
    # the victim's animation
    if vskel is not None:
        vrec, _ = retarget_clip(vskel, main_ssf, tmpl_rec, opponent=True)
        vrec = delay(vrec, 0, nf + 600)          # held long after: the victim stays where the move left it
        lead = 0
        print("  performer and victim: %d frames (paired clip)" % nf)
    else:
        vrec, lead = victim_anim(a, art, nf)
    n = struct.unpack_from("<I", tmpl_sec, 0x10)[0]
    rep = {i: b"" for i in range(1, n)}
    rep[1], rep[2] = perf, vrec
    slot_frames = {}                           # fatality section slot -> clip frames (free prop / limb clips)
    if prop_clips:                             # own props with joints: their clips, in the performer's frame
        import prop_rig
        for key, slot in sorted(prop_clips.items(), key=lambda x: x[1]):
            if key[0] == "limb":
                _, limb, clip, lskin = key
                whole = limb_whole(a.anim, clip, lskin or (a.paired if a.paired else a.skin), a.names, main_ssf,
                                   tmpl_rec, vskel)
                rep[slot], pf = limb_record(whole, main_ssf, limb, ("FT_l%d_%s" % (limb, clip))[:19])
                print("  limb %d clip %s -> slot %d (%d frames)" % (limb, clip, slot, pf))
                slot_frames[slot] = pf
                continue
            pn, clip, held, start = key[:4]
            src = prop_glb(mdir, pn)
            rig = prop_rig.Rig(src)
            mp = anchor_map(key[4]) if len(key) > 4 else scene_map(skel, start)
            if os.environ.get("MKD_DBG_SCENEMAP"):
                for q in ((-0.9, 0, 0), (0.9, 0, 0), (0.9, 5, 0), (0, 0, 1)):
                    print("  scene_map %s -> %s" % (q, np.round(mp[0](q, 0), 3)))
                print("  fitmap C=%s\n T=%s o=%s" % (np.round(skel.fitmap[0], 3).tolist(),
                      np.round(skel.fitmap[4][1], 3).tolist() if skel.fitmap[4] else None,
                      np.round(skel.fitmap[4][0], 3).tolist() if skel.fitmap[4] else None))
            rep[slot], pf = rig.clip_record(clip, None if held else mp, held, name=("FT_p%d_%s" % (pn, clip))[:19])
            if not held:
                slot_frames[slot] = pf
            print("  prop %d clip %s -> slot %d (%d frames%s)%s" % (pn, clip, slot, pf, ", held" if held else "",
                  ("; joints moving apart are dropped: %s" % ", ".join(rig.moved_joints)) if rig.moved_joints else ""))
        for fr, text, w in gore:
            if w[0] == 25 and not (w[3] & 12):       # anchored props keep their own size
                w[5] = F(skel.fitmap[1])
    clip_end = 0                               # last frame a free (not looping) prop / limb clip plays to
    for fr, text, w in gore:
        if w[0] in (25, 26) and w[2] in slot_frames and not (w[3] & 2) and not (w[0] == 25 and w[3] & 1):
            sp = struct.unpack("<f", struct.pack("<I", w[4]))[0] or 1.0
            clip_end = max(clip_end, int(fr) + int(math.ceil(slot_frames[w[2]] / sp)))
    if clip_end + HOLD_AFTER_PROPS > nf:
        # a prop clip still running when the fighters' clip ends (the user's arcade cabinet lands 45 frames after
        # it): the performer holds his last pose, the script waits for the clips (n129 counts his frames)
        total = clip_end + HOLD_AFTER_PROPS
        rep[1] = delay(rep[1], 0, total)
        print("  props play to frame %d: the fatality lasts %d frames (was %d)" % (clip_end, total, nf))
        nf = total
    cam_anim = getattr(a, "camera_anim", None)
    if cam_anim:                               # slot 12 = the engine's fatality camera (docs/FATALITY_CAMERA.md)
        import fat_camera
        if cam_anim.startswith("stock:"):
            rep[12] = fat_camera.find_stock(art, cam_anim[6:])
            print("  camera: stock %s (%d frames)" % (cam_anim[6:], fat_camera.Camera(rep[12]).frames))
        else:
            keys = fat_camera.parse_keys(cam_anim)
            rep[12] = fat_camera.make_record(keys, nf, "FT_%s_CAM.mka" % x[:8])
            print("  camera: %d own keys over %d frames" % (len(keys), nf))
    sec = mkd_model.rebuild_section(tmpl_sec, rep)
    # music
    music_id = 0
    if a.music:
        import audio as AU
        music_id = getattr(a, "music_id", None) or AU.free_block(a.game, 0x10)
        bank = (a.mod + "_fat%d" % a.slot)[:23]
        bdir = os.path.join(mdir, "audio", bank)
        os.makedirs(bdir, exist_ok=True)
        have = [f for f in os.listdir(bdir) if f.startswith("0_music")]
        if os.path.exists(a.music) and os.path.dirname(os.path.abspath(a.music)) != os.path.abspath(bdir):
            data = open(a.music, "rb").read()
            for old in os.listdir(bdir):
                os.remove(os.path.join(bdir, old))
            open(os.path.join(bdir, "0_music" + os.path.splitext(a.music)[1].lower()), "wb").write(data)
        elif not have and not os.path.exists(a.music):
            raise SystemExit("the music file is gone: %s" % a.music)
    # each costume's pack: the section replaces the copy of fat_anims_spinerip.sec, function + record
    for f_, pk in zip(files, packs):
        p = os.path.join(mdir, "files", f_)
        d = open(p, "rb").read()
        secs = fighters.parse_pack(get(pk))
        names = [s[0] for s in secs]
        si = next((names.index(c) for c in (old_sec, sec_name, "fat_anims_spinerip.sec") if c and c in names), None)
        if si is None and len(names) >= 22:
            raise SystemExit("%s already has 22 sections (the game's limit) and no copy of fat_anims_spinerip.sec to replace" % f_)
        k, m = add_special.main_module(d)
        code = script(nf - 1, music_id, () if cam_anim else shots(a.camera, lead), free_height=bool(a.paired), place=place,
                      heights=(root_y0(vrec), root_y0(perf)) if place else None,
                      gore=[(min(fr, nf - 2), t, w) for fr, t, w in gore])
        fn = m.func_index("%s_fatality" % x)
        if fn:                      # a new version of our own function: in its old place if it fits, else appended
            w0 = m.funcs[fn - 1][1]
            room = min([f[1] for f in m.funcs if f[1] > w0] + [len(m.code) // 4]) - w0
            if len(code) <= room:
                m.code[4 * w0:4 * (w0 + room)] = struct.pack("<%dI" % room, *(list(code) + [0] * (room - len(code))))
            else:
                m.funcs[fn - 1][1] = len(m.code) // 4
                m.code += struct.pack("<%dI" % len(code), *code)
        else:
            fn = m.add_func("%s_fatality" % x, code)
        ti = fat_table(m, art)
        nm_, doff, widx, count = m.procs[ti]
        words = list(struct.unpack_from("<%dI" % (6 * count), m.data, 4 * widx))
        r = 6 * (a.slot - 1)
        words[r:r + 6] = [add_special.add_string(m, sec_name.encode()), fn, 0, F(2.0), F(4.0), 0x20]
        m.set_proc_words(ti + 1, words, count)
        if si is not None:          # the pack's copy of the shared Spine Rip section (or our older one) becomes ours
            open(p, "wb").write(mkd_model.rebuild_ssf(d, {k: m.build(), si: sec}))
            secs[si] = (sec_name, secs[si][1])
        else:                       # a pack without one (new fighters): one more section
            out = mkd_model.append_sections(mkd_model.rebuild_ssf(d, {k: m.build()}), [(3, sec)])      # top kind 3 = anims (roster type 2)
            open(p, "wb").write(out)
            si = len(secs)
            secs.append((sec_name, 2))
        for j, l in enumerate(lines):
            if l.split("=")[0].strip() == pk:
                lines[j] = "%s = %s" % (pk, fighters.pack_str(secs))
        print("  %s: function #%d %s_fatality, fatality %d record, section %d -> %s" % (f_, fn, x, a.slot, si, sec_name))
    # roster: input, music
    if a.input:
        dirs = " ".join(a.input.replace(",", " ").split())
        key, n = _fat_key(a.slot)
        new = "%s = %s %d %s window=50" % (key, a.button or "x", n, dirs)
        j = _fat_line(lines, a.slot)
        if j is not None:
            lines[j] = new
        else:
            lines.insert(next(j for j, l in enumerate(lines) if l.startswith("name")) + 1, new)
    lines = _drop_music(lines, a.slot)
    if music_id:
        sline = "0x%x = mod:%s 0 1 5" % (music_id, bank)
        if "[sounds]" not in [l.strip() for l in lines]:
            lines += ["", "[sounds]"]
        j = [l.strip() for l in lines].index("[sounds]")
        lines[j + 1:j + 1] = ["; custom fatality %d music = sound 0x%x" % (a.slot, music_id), sline]
    open(rpath, "w").write("\n".join(lines).rstrip("\n") + "\n")
    return {"sec": sec_name, "music_id": music_id or None, "frames": nf}


if __name__ == "__main__":
    main()
