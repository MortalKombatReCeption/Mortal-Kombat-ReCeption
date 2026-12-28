#!/usr/bin/env python3
"""Fatality cameras (docs/FATALITY_CAMERA.md): read the stock camera animations, evaluate them for the editor's preview
and make new ones from camera keys.

A fatality's camera = an MKA3 record in slot 12 of its fatality section (*_CAM). The engine plays it on the camera
rig (FUN_0007A500 -> FUN_00057740 / FUN_000577F0, per tick FUN_00057A50) from the fatality's start until it ends;
after that the camera stays where the animation left it. Two tracks, both on bone 0:
  type 10  camera position: per key u16 frame + 3 x s16, units 1/512 m (one key per frame)
  type 4   camera turn: per key u16 frame + 48-bit quaternion (as body animations), sparse keys
Frame ("camera space"): origin = the performer's feet when the fatality starts, +z = towards the victim, y up,
-x = the side the fight camera was on (the viewer's side). A fatality done from the right side is mirrored (z).
The camera matrix (rows right, up, at; RW row vectors) = diag(-1, 1, -1) x quat_rows(q); the camera looks along at.
The editor's preview space is the same frame (fighter at 0 facing +z, the opponent ahead)."""
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf")]
import ces          # noqa: E402
import mkd_anim     # noqa: E402

UNIT = 512.0
FLIP = ((-1, 0, 0), (0, 1, 0), (0, 0, -1))


def _tracks(rec):
    n = struct.unpack_from("<I", rec, 0x1C)[0]
    tab = [struct.unpack_from("<3I", rec, 0x3C + 12 * i) for i in range(n + 1)]
    return {(t, b): rec[o:tab[i + 1][2]] for i, (t, b, o) in enumerate(tab[:-1])}


def is_camera(rec):
    try:
        return rec[:4] == b"MKA\x03" and (10, 0) in _tracks(rec)
    except Exception:
        return False


class Camera:
    """a camera animation record: .frames, at(f) -> (position, right, up, at) in camera space (numpy-free tuples)"""

    def __init__(self, rec):
        self.rec = rec
        self.anim = mkd_anim.Anim(rec)
        self.name = self.anim.name
        self.frames = self.anim.frames
        d = _tracks(rec)[(10, 0)]
        self.pos = [tuple(v / UNIT for v in struct.unpack_from("<3h", d, k + 2)) for k in range(0, len(d) - 7, 8)]

    def at(self, f):
        f = max(0.0, min(float(f), self.frames))
        i = min(int(f), len(self.pos) - 1)
        j = min(i + 1, len(self.pos) - 1)
        u = f - int(f)
        p = tuple(a * (1 - u) + b * u for a, b in zip(self.pos[i], self.pos[j]))
        q = self.anim.rotation(0, f) or (0.0, 0.0, 0.0, 1.0)
        r = mkd_anim.quat_rows(q)
        Q = (r[0:3], r[3:6], r[6:9])
        rows = [tuple(sum(FLIP[a][k] * Q[k][b] for k in range(3)) for b in range(3)) for a in range(3)]
        return p, rows[0], rows[1], rows[2]


def stock_cameras(art):
    """[(label, record)] of every stock fatality camera (art/fatalityanims.ssf slot 12)"""
    d = open(os.path.join(art, "fatalityanims.ssf"), "rb").read()
    out = []
    for t, c in ces.top_chunks(d):
        r = ces.nested_items(c) if c[:4] == b" CES" else None
        if not r or len(r[1]) <= 12 or not is_camera(r[1][12][2]):
            continue
        b = r[1][12][2]
        out.append((label(mkd_anim.Anim(b).name), b))
    return out


def label(name):
    """FT_spinerip_CAM.mka -> spinerip (record names are cut at 19 letters: FT_axethrow_1_CAM.m)"""
    import re
    n = re.sub(r"\.m[ka]*$", "", name)
    n = re.sub(r"_(c|ca|cam|C|CA|CAM)$", "", n)
    n = re.sub(r"_(cam|CAM)\b.*$", "", n)
    return n[3:] if n.startswith("FT_") else n


def find_stock(art, key):
    """the record of a stock camera by label (case-insensitive, e.g. "spinerip")"""
    for lab, rec in stock_cameras(art):
        if lab.lower() == key.lower() or mkd_anim.Anim(rec).name.lower().startswith(key.lower()):
            return rec
    raise SystemExit("no stock fatality camera %r (see fat_camera.py list)" % key)


# ------------------------------------------------------------------ making one
def _look(pos, look, roll=0.0):
    """camera rows (right, up, at) looking from pos at look, right-handed (right = up x at), roll in degrees"""
    a = [l - p for l, p in zip(look, pos)]
    n = math.sqrt(sum(x * x for x in a)) or 1.0
    a = [x / n for x in a]
    wu = (0.0, 1.0, 0.0) if abs(a[1]) < 0.99 else (0.0, 0.0, 1.0)
    r = (wu[1] * a[2] - wu[2] * a[1], wu[2] * a[0] - wu[0] * a[2], wu[0] * a[1] - wu[1] * a[0])
    n = math.sqrt(sum(x * x for x in r)) or 1.0
    r = tuple(x / n for x in r)
    u = (a[1] * r[2] - a[2] * r[1], a[2] * r[0] - a[0] * r[2], a[0] * r[1] - a[1] * r[0])
    if roll:
        c, s = math.cos(math.radians(roll)), math.sin(math.radians(roll))
        r, u = tuple(c * x + s * y for x, y in zip(r, u)), tuple(c * y - s * x for x, y in zip(r, u))
    return r, u, tuple(a)


def _quat(rows):
    """rows (RW row vectors) -> quaternion (x, y, z, w) with mkd_anim.quat_rows(q) == rows"""
    m = rows
    t = m[0][0] + m[1][1] + m[2][2]
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        w, x, y, z = 0.25 * s, (m[1][2] - m[2][1]) / s, (m[2][0] - m[0][2]) / s, (m[0][1] - m[1][0]) / s
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2
        w, x, y, z = (m[1][2] - m[2][1]) / s, 0.25 * s, (m[0][1] + m[1][0]) / s, (m[2][0] + m[0][2]) / s
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2
        w, x, y, z = (m[2][0] - m[0][2]) / s, (m[0][1] + m[1][0]) / s, 0.25 * s, (m[1][2] + m[2][1]) / s
    else:
        s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2
        w, x, y, z = (m[0][1] - m[1][0]) / s, (m[2][0] + m[0][2]) / s, (m[1][2] + m[2][1]) / s, 0.25 * s
    return (x, y, z, w)


def _pack48(q):
    v = 0
    for j, c in enumerate(q):
        i = int(round(max(-1.0, min(1.0, c)) * 2047)) & 0xFFF
        v |= i << (12 * j)
    return v.to_bytes(6, "little")


def parse_keys(spec):
    """"<frame>:x,y,z,lx,ly,lz[,roll];..." -> [(frame, pos, look, roll)] sorted (metres, camera space)"""
    out = []
    for part in [x for x in (spec or "").split(";") if x.strip()]:
        fr, _, nums = part.partition(":")
        v = [float(x) for x in nums.split(",")]
        if len(v) < 6:
            raise SystemExit("camera key %r: frame:x,y,z,look x,look y,look z[,roll]" % part)
        out.append((int(fr), tuple(v[0:3]), tuple(v[3:6]), v[6] if len(v) > 6 else 0.0))
    return sorted(out, key=lambda k: k[0])


def _smooth(keys, f, idx):
    """value idx of the keys at frame f: eased (smoothstep) from key to key, held before / after"""
    if f <= keys[0][0]:
        return keys[0][idx]
    for a, b in zip(keys, keys[1:]):
        if a[0] <= f <= b[0]:
            u = (f - a[0]) / float(max(1, b[0] - a[0]))
            u = u * u * (3 - 2 * u)
            if idx == 3:
                return a[3] * (1 - u) + b[3] * u
            return tuple(x * (1 - u) + y * u for x, y in zip(a[idx], b[idx]))
    return keys[-1][idx]


def sample(keys, f):
    """(position, right, up, at) of own camera keys at frame f (what make_record writes)"""
    p = _smooth(keys, f, 1)
    r, u, a = _look(p, _smooth(keys, f, 2), _smooth(keys, f, 3))
    return p, r, u, a


def make_record(keys, frames, name="FT_custom_CAM.mka", template=None):
    """MKA3 camera record from camera keys, `frames` long (header copied from a stock camera)"""
    frames = max(2, int(frames))
    pos = b""
    first = last = None
    for f in range(frames + 1):
        p = sample(keys, f)[0]
        k = tuple(int(round(max(-32767, min(32767, x * UNIT)))) for x in p)
        first = first or k
        last = k
        pos += struct.pack("<H3h", f, *k)
    rot = b""
    step = 2
    for f in list(range(0, frames, step)) + [frames]:
        p, r, u, a = sample(keys, f)
        rows = (r, u, a)
        q = _quat([tuple(sum(FLIP[x][k] * rows[k][y] for k in range(3)) for y in range(3)) for x in range(3)])
        rot += struct.pack("<H", f) + _pack48(q)
    hdr = bytearray(template[:0x3C] if template else bytes(0x3C))
    if not template:
        hdr[0:4] = b"MKA\x03"
        struct.pack_into("<I", hdr, 0x20, 16)
    nm = name.encode()[:19]
    hdr[4:24] = nm + bytes(20 - len(nm))
    struct.pack_into("<I", hdr, 0x18, frames)
    struct.pack_into("<I", hdr, 0x1C, 2)
    struct.pack_into("<I", hdr, 0x20, 16)
    struct.pack_into("<3i", hdr, 0x30, *[(b - a) * 64 for a, b in zip(first, last)])
    o = 0x3C + 12 * 3
    tab = struct.pack("<3I", 10, 0, o) + struct.pack("<3I", 4, 0, o + len(pos)) + \
        struct.pack("<3I", 0, 0, o + len(pos) + len(rot))
    rec = bytes(hdr) + tab + pos + rot
    return rec + bytes(-len(rec) % 4)


def main(a):
    art = os.path.join(a[1] if len(a) > 1 else ".", "orig", "mkd", "art")
    if a and a[0] == "list":
        for lab, rec in stock_cameras(art):
            print("%-24s %5d frames" % (lab, mkd_anim.Anim(rec).frames))
    else:
        raise SystemExit("fat_camera.py list [<game>]")


if __name__ == "__main__":
    main(sys.argv[1:])
