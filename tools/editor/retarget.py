#!/usr/bin/env python3
"""Animation retargeting onto a Deception fighter (used by custom_fatality.py, anim_to_mka.py, the character editor).

Every mapped Deception bone gets the source joint's change of WORLD rotation since the bind pose
(R_mkd(f) = C R_src(f) R_src(bind)^-1 C^-1 R_mkd(bind), C = source -> fighter space found by a least-squares fit of
the mapped joints), so both skeletons should share a bind pose (T-pose / standing). Unmapped bones keep their bind
local turn. Pelvis motion = the source pelvis displacement, scaled. Samples are resampled to the game's 60 frames a
second. A source skeleton is any object with .J (joints with .name), .bind [(R, P)] world and poses (see
custom_fatality.GltfSkel); MAP names the joints by the standard names below.
"""
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf")]
import mkd_geo           # noqa: E402
import ces               # noqa: E402
import mkd_model         # noqa: E402
import mka_convert       # noqa: E402

# standard joint name -> Deception HAnim id (+x = the fighter's left in both after the fit; checked by the fit)
MAP = {
    "pelvis": 0x1000, "vertebrae2": 0x1003, "vertebrae3": 0x1006, "vertebrae4": 0x1009, "neck": 0x100D,
    "head": 0x1010,
    "lClavicle": 0x100C, "lHumerus": 0x100F, "lRadius": 0x1014, "lWrist": 0x1018,
    "rClavicle": 0x100E, "rHumerus": 0x1011, "rRadius": 0x1015, "rWrist": 0x1019,
    "lFemur": 0x1001, "lTibia": 0x1004, "lMetatarsal": 0x1007, "lPhalanges": 0x100A,
    "rFemur": 0x1002, "rTibia": 0x1005, "rMetatarsal": 0x1008, "rPhalanges": 0x100B,
}
FPS = 60.0


def qmat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def mat_q(m):
    """3x3 rotation -> (x, y, z, w)"""
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = ((m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s)
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = (0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s)
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = ((m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s)
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = ((m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s)
    q = np.array(q)
    return q / np.linalg.norm(q)



class MkdSkel:
    def __init__(self, ssf):
        self.body = mkd_geo.Body(ssf, 0)
        bw = self.body.bind_world()
        self.fr = self.body.frames
        self.W0 = []          # bind world (column convention) per frame
        for f in self.fr:
            h = f.hid & 0xFFFF if f.hid is not None else None
            if h is not None and h in bw:
                R, P = bw[h]
                self.W0.append((np.array(R).reshape(3, 3).T, np.array(P)))
            elif f.parent < 0:
                self.W0.append((np.array(f.R).reshape(3, 3).T, np.array(f.P)))
            else:
                PR, PP = self.W0[f.parent]
                R = np.array(f.R).reshape(3, 3).T
                self.W0.append((PR @ R, PR @ np.array(f.P) + PP))
        self.L0 = []          # bind local
        for i, f in enumerate(self.fr):
            R, P = self.W0[i]
            if f.parent < 0:
                self.L0.append((R, P))
            else:
                PR, PP = self.W0[f.parent]
                self.L0.append((PR.T @ R, PR.T @ (P - PP)))
        self.idx = {(f.hid & 0xFFFF): i for i, f in enumerate(self.fr) if f.hid is not None}


def fit(src, mkd):
    """similarity source bind -> fighter bind over the mapped joints: (C, s, t)"""
    A, B = [], []
    names = {j.name: j.index for j in src.J}
    for n, h in MAP.items():
        if n in names and h in mkd.idx:
            A.append(src.bind[names[n]][1])
            B.append(mkd.W0[mkd.idx[h]][1])
    A, B = np.array(A), np.array(B)
    ca, cb = A.mean(0), B.mean(0)
    a, bb = A - ca, B - cb
    U, S, Vt = np.linalg.svd(bb.T @ a)
    D = np.eye(3)
    D[2, 2] = np.sign(np.linalg.det(U @ Vt))
    C = U @ D @ Vt
    s = (S * np.diag(D)).sum() / (a ** 2).sum()
    t = cb - s * C @ ca
    err = np.linalg.norm((s * (C @ A.T)).T + t - B, axis=1)
    return C, s, t, err


def foot_travel(src, poses, C, s):
    """cumulative forward travel (fighter space, m) per source frame of an in-place walk: the planted (lower)
    foot's backward motion; index nsrc = one more step across the loop seam"""
    n = {j.name: j.index for j in src.J}
    feet = [n["lPhalanges"], n["rPhalanges"]]
    cum = [0.0]
    N = len(poses)
    for f in range(N):
        a, b = poses[f], poses[(f + 1) % N]
        ft_ = min(feet, key=lambda j: a[j][1][1] + b[j][1][1])
        d = s * (C @ (b[ft_][1] - a[ft_][1]))
        cum.append(cum[-1] + max(0.0, -d[2]))
    return cum


# Weapon styles carry the weapons' own rotation tracks: bone 0x10000 (right hand's weapon) and 0x20000 (left),
# in the fighter's space, not relative to the hand. They must follow the new hands, or the blades keep the old
# animation's directions. GRIP = rows of the weapon's axes in the hand bone's axes (average of Quan Chi's
# broadsword stance and walks: thumb side forward in both hands).
GRIP = {
    0x10000: (0x1019, ((-0.509, -0.828, 0.234), (0.860, -0.500, 0.101), (0.034, 0.253, 0.967))),
    0x20000: (0x1018, ((0.535, 0.811, -0.237), (-0.825, 0.562, 0.058), (0.181, 0.165, 0.970))),
}


def retarget(src, mkd, poses, ft, n_out=None, reverse=False, loop=False, speed=1.0, warp=None, travel=False, log=print):
    """warp = (source strike frame, game frame of the strike): the source clip is time-warped in two pieces so its
    strike lands on that frame and it ends on frame n_out (the old animation's length: MK's attack
    scripts open the hit window at fixed frames)"""
    """-> (frames, {anim bone: [quat per frame 0..frames]}, [pelvis local mm per frame])"""
    C, s, t, err = fit(src, mkd)
    names = {j.name: j.index for j in src.J}
    nsrc = len(poses)
    dur = (nsrc if loop else nsrc - 1) * ft / speed
    nf = n_out or max(2, int(round(dur * FPS)))
    send = nsrc if loop else nsrc - 1
    gb = src.bind
    rots, root = {}, []
    order = list(range(len(mkd.fr)))
    tgt = {}
    for n, h in MAP.items():
        if n in names and h in mkd.idx:
            tgt[mkd.idx[h]] = names[n]
    cum = foot_travel(src, poses, C, s) if travel else None
    z0 = None
    for k in range(nf + 1):
        u = k / float(nf)
        if reverse:
            u = 1.0 - u
        x = u * send
        if warp:
            sp, dh = warp
            x = (k / float(dh)) * sp if k <= dh else sp + (k - dh) / float(max(1, nf - dh)) * (send - sp)
        f0 = int(math.floor(x)) % nsrc
        f1 = (f0 + 1) % nsrc if loop else min(f0 + 1, nsrc - 1)
        w = x - math.floor(x)
        W = []
        for i in order:
            f = mkd.fr[i]
            if i in tgt:
                g = tgt[i]
                q0 = mat_q(poses[f0][g][0])
                q1 = mat_q(poses[f1][g][0])
                if q0 @ q1 < 0:
                    q1 = -q1
                qg = q0 * (1 - w) + q1 * w
                Rg = qmat(qg / np.linalg.norm(qg))
                R = C @ Rg @ gb[g][0].T @ C.T @ mkd.W0[i][0]
            else:
                R = None
            if f.parent < 0:
                LR, LP = mkd.L0[i]
                W.append((R if R is not None else LR, LP))
            else:
                PR, PP = W[f.parent]
                LR, LP = mkd.L0[i]
                if R is None:
                    R = PR @ LR
                W.append((R, PR @ LP + PP))
            if f.hid is not None and 0x1000 <= (f.hid & 0xFFFF) < 0x101A:
                bone = (f.hid & 0xFFFF) - 0x1000
                PR = W[f.parent][0] if f.parent >= 0 else np.eye(3)
                rots.setdefault(bone, []).append(mat_q(PR.T @ W[i][0]))
        for wb, (hid, g) in GRIP.items():
            rots.setdefault(wb, []).append(mat_q(W[mkd.idx[hid]][0] @ np.array(g).T))
        # pelvis: MK keeps the root (pelvis) position in floor space (floor y = 0, like the source's), so
        # its height is the source pelvis height scaled; sideways / forward = source displacement, scaled
        pg = names["pelvis"]
        p0 = poses[f0][pg][1] * (1 - w) + poses[f1][pg][1] * w
        P = s * (C @ (p0 - gb[pg][1]))
        P[1] += s * gb[pg][1][1]
        if cum is not None:
            # walk: the root moves on as far as the planted foot slides back (MK moves the fighter by it)
            i0 = int(math.floor(x))
            z = cum[min(i0, len(cum) - 1)] + (cum[min(i0 + 1, len(cum) - 1)] - cum[min(i0, len(cum) - 1)]) * (x - i0)
            if z0 is None:
                z0 = z
            P[2] += z - z0
        root.append(P)
    return nf, rots, root


def pack_q(q):
    v = 0
    for j, c in enumerate(q):
        x = int(round(max(-1.0, min(1.0, c)) * 2047)) & 0xFFF
        v |= x << (12 * j)
    return v.to_bytes(6, "little")


def build_record(tmpl, nf, rots, root, bare=False):
    """MKA3 record from a template record: body rotations (bones 0-25) and root motion replaced, the
    template's other tracks (weapon bones, hand / face poses, events) kept"""
    n = struct.unpack_from("<I", tmpl, 0x1C)[0]
    tab = [struct.unpack_from("<3I", tmpl, 0x3C + 12 * i) for i in range(n + 1)]
    tracks = []
    has = {b for t, b, o in tab[:-1] if t == 4}
    rots = {b: v for b, v in rots.items() if b < 26 or b in has}      # weapon tracks only where the old one had them
    for i, (ty, bone, off) in enumerate(tab[:-1]):
        data = tmpl[off:tab[i + 1][2]]
        if ty == 4 and (bone < 26 or bone in rots):
            continue
        if ty == 1 and bone == 0:
            continue
        if bare:
            continue
        tracks.append((ty, bone, data))
    new = []
    keys = []
    for k, P in enumerate(root):
        mm = [int(round(max(-32.0, min(32.0, c)) * 1000)) for c in P]
        keys.append(struct.pack("<H3h", k, *mm))
    new.append((1, 0, b"".join(keys)))
    for bone in sorted(rots):
        if bone == 9:
            continue        # the game never rotates bone 9 (chest); its turn is in the children
        prev = None
        out = []
        for k, q in enumerate(rots[bone]):
            if prev is not None and q @ prev < 0:
                q = -q
            prev = q
            out.append(struct.pack("<H", k) + pack_q(q))
        new.append((4, bone, b"".join(out)))
    # same order as Midway's: high bones (weapon), root, body, then the rest
    hi = [x for x in tracks if x[0] == 4]
    rest = [x for x in tracks if x[0] != 4]
    hi += [x for x in new if x[0] == 4 and x[1] >= 26]
    new = [x for x in new if not (x[0] == 4 and x[1] >= 26)]
    allt = hi + new + rest
    head = bytearray(tmpl[:0x3C])
    if bare:
        head[0x24:0x3C] = bytes(0x18)
    struct.pack_into("<I", head, 0x18, nf)
    struct.pack_into("<I", head, 0x1C, len(allt))
    pos = 0x3C + 12 * (len(allt) + 1)
    table, body = b"", b""
    for ty, bone, data in allt:
        table += struct.pack("<3I", ty, bone, pos + len(body))
        body += data
        while len(body) % 4:
            body += b"\0"
    end = pos + len(body)
    table += struct.pack("<3I", 0, 0, end)
    rec = bytes(head) + table + body + (b"" if bare else tmpl[tab[-1][2]:])
    rec = bytearray(rec)
    struct.pack_into("<I", rec, 0x20, mka_convert.state_size(bytes(rec)))
    # +0x30: total root travel x, y, z in mm * 32 (what the game moves the fighter by per cycle)
    if len(root) > 1:
        tr = [int(round((root[-1][c] - root[0][c]) * 1000 * 32)) for c in range(3)]
        struct.pack_into("<3i", rec, 0x30, *tr)
    return bytes(rec)
