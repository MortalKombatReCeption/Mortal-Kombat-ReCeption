#!/usr/bin/env python3
"""Deception animations (MKA3 records) -> skeleton poses, for the editor's previewer and glTF export.

Record: +0x18 frames, +0x1C tracks, table at 0x3C of {type, anim bone, data offset} + terminator.
Track types used here:
  1  root translation: per key u16 frame + 3 x s16 mm (one key per frame)
  4  rotation: per key u16 frame + 48-bit packed quaternion, 4 x 12-bit signed x y z w / 2047
Anim bone k = the fighter's *_bones table entry k (legacy fighters: HAnim id 0x1000 + k for the body).
A rotation key replaces the bone's local rotation; local offsets stay the bind pose's (root: + type 1).
"""
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf")]
import ces          # noqa: E402


class Anim:
    def __init__(self, rec, name=""):
        self.rec = rec
        self.name = name or rec[4:24].split(b"\0")[0].decode("latin1")
        self.frames = struct.unpack_from("<I", rec, 0x18)[0]
        n = struct.unpack_from("<I", rec, 0x1C)[0]
        tab = [struct.unpack_from("<3I", rec, 0x3C + 12 * i) for i in range(n + 1)]
        self.rot, self.root, self.pos = {}, [], {}
        for i, (t, b, o) in enumerate(tab[:-1]):
            d = rec[o:tab[i + 1][2]]
            if t == 4:
                keys = []
                for k in range(0, len(d) - 7, 8):
                    v = int.from_bytes(d[k + 2:k + 8], "little")
                    c = [(v >> (12 * j)) & 0xFFF for j in range(4)]
                    q = [(x - 4096 if x >= 2048 else x) / 2047.0 for x in c]
                    keys.append((struct.unpack_from("<H", d, k)[0], _unit(q)))
                self.rot[b] = keys
            elif t == 1:
                self.pos[b] = [struct.unpack_from("<H3h", d, k) for k in range(0, len(d) - 7, 8)]
                if b == 0:
                    self.root = self.pos[b]

    def rotation(self, bone, f):
        keys = self.rot.get(bone)
        if not keys:
            return None
        lo = 0
        for i, (kf, q) in enumerate(keys):
            if kf <= f:
                lo = i
        (fa, a) = keys[lo]
        if lo + 1 >= len(keys) or fa >= f:
            return a
        fb, b = keys[lo + 1]
        if sum(x * y for x, y in zip(a, b)) < 0:
            b = [-x for x in b]
        u = (f - fa) / float(fb - fa)
        return _unit([x * (1 - u) + y * u for x, y in zip(a, b)])

    def position(self, bone, f):
        """type-1 key of any bone (metres; a cut limb's clip moves its root bone with one), or None"""
        keys = self.pos.get(bone)
        if not keys:
            return None
        k = keys[min(int(f), len(keys) - 1)]
        return (k[1] / 1000.0, k[2] / 1000.0, k[3] / 1000.0)

    def translation(self, f):
        if not self.root:
            return None
        k = self.root[min(int(f), len(self.root) - 1)]
        return (k[1] / 1000.0, k[2] / 1000.0, k[3] / 1000.0)


def _unit(q):
    n = math.sqrt(sum(v * v for v in q)) or 1.0
    return [v / n for v in q]


def quat_rows(q):
    """quaternion (x, y, z, w) -> RW row-vector 3x3 (v' = v R)"""
    x, y, z, w = q
    return (1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w),
            2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w),
            2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y))


def anims_in(ssf):
    """[(section index, item index, Anim)] of every MKA record in a fighter pack"""
    out = []
    for si, (k, c) in enumerate(ces.top_chunks(ssf)):
        if c[:4] != b" CES":
            continue
        n = ces.nested_items(c)
        if not n:
            continue
        for ii, (t, x, b) in enumerate(n[1]):
            if b[:4] == b"MKA\x03" and len(b) > 0x48:
                try:
                    out.append((si, ii, Anim(b)))
                except Exception:
                    pass
    return out


def bones_table(ssf):
    """anim bone k -> HAnim id, from the fighter's main script module (proc '<x>_bones'), or None"""
    import mko_write
    for k, c in ces.top_chunks(ssf):
        if c[:4] == b" CES" or len(c) < 64:
            continue
        try:
            m = mko_write.Module(c)
        except Exception:
            continue
        best = None
        for i, p in enumerate(m.procs):
            nm = m.name(p[0])
            if not (nm.endswith("_bones") or nm.endswith("_bone_list")) or p[3] < 20:
                continue
            w = list(struct.unpack_from("<%dI" % p[3], m.data, 4 * p[2]))
            if w[0] != 0x1000:              # flipped / shadow / weapon tables hold slot numbers
                continue
            if best is None or "_alt_" not in nm:
                best = best if (best and "_alt_" not in best[0]) else (nm, w)
        if best:
            return best[1]
    return None


def pose(body, anim, f, bones_table=None):
    """{frame index: (R rows, P)} world transforms of the body's frames at anim frame f.
    bones_table: anim bone k -> HAnim id (default 0x1000 + k)"""
    import mkd_geo
    bw = body.bind_world()
    fr = body.frames
    # bind-pose local transforms
    W0 = []
    for f_ in fr:
        if f_.hid is not None and (f_.hid & 0xFFFF) in bw:
            W0.append(bw[f_.hid & 0xFFFF])
        elif f_.parent < 0:
            W0.append((f_.R, f_.P))
        else:
            W0.append(mkd_geo_mul(f_.R, f_.P, *W0[f_.parent]))
    slot = {}
    for k in range(len(bones_table) if bones_table else 64):
        hid = bones_table[k] if bones_table else 0x1000 + k
        if hid != 0xFFFFFFFF and (hid & 0xFFFF) not in slot:
            slot[hid & 0xFFFF] = k
    out = []
    for i, f_ in enumerate(fr):
        if f_.parent < 0:
            R, P = W0[i]
        else:
            R, P = mkd_geo_mul(*W0[i], *mkd_geo_inv(*W0[f_.parent]))
        k = slot.get(f_.hid & 0xFFFF) if f_.hid is not None else None
        if k is not None:
            q = anim.rotation(k, f)
            if q is not None:
                R = quat_rows(q)
            if k == 0:
                t = anim.translation(f)
                if t is not None:
                    P = t
        out.append((R, P) if f_.parent < 0 else mkd_geo_mul(R, P, *out[f_.parent]))
    return out


def mkd_geo_mul(r, p, R, P):
    wp = tuple(p[0] * R[j] + p[1] * R[3 + j] + p[2] * R[6 + j] + P[j] for j in range(3))
    wr = tuple(sum(r[3 * a + k] * R[3 * k + b] for k in range(3)) for a in range(3) for b in range(3))
    return wr, wp


def mkd_geo_inv(R, P):
    T = (R[0], R[3], R[6], R[1], R[4], R[7], R[2], R[5], R[8])
    return T, tuple(-(P[0] * T[j] + P[1] * T[3 + j] + P[2] * T[6 + j]) for j in range(3))
