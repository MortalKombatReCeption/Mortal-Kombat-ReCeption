"""MK: Armageddon NIS camera scripts (`*_NSB` items, e.g. subway.ssf section 3 SUBWAY_INTRO_NSB).

File: u32 0xC001BABE, ... u32 count / offset of an entry table at 0x50 (entries {u32, name hash, type hash, offset});
type 0x5532D4BB = a curve block.
Curve block at B: u32 n objects, n x {u32 name hash, u32 offset}; object at B + offset: u32 n channels,
n x {u32 channel hash (0x831B3EB1 x, 0xB345C6A7 y, 0x83D97F9E z, 0xA90AE5E1 a single value), u32, u32 offset};
curve at B + offset: u32 n keys, n x {u32 time (frames * 1000), u32 key type, u32 data offset (from B)}.
Key types: 0x8F64DE40 linear {v0} (to the next key's value), 0x089AACB9 Hermite {v0, v0, v1, out tangent,
in tangent} (tangents per second, 60 frames a second), 0x18D7D852 hold {v}.
SUBWAY_INTRO_NSB blocks (in table order): 0 camera (object 0 position, 1 look point, 2 roll, 3 zoom), 1 the NIS train
(0 position, 1 rotation in degrees), 2 / 3 the left / right door (position relative to the train), 4 a shorter camera.
"""
import struct

LIN, HERM, HOLD = 0x8F64DE40, 0x089AACB9, 0x18D7D852
# entry types seen: curve block, and others (sound lists, anims, events: not decoded)
KNOWN = {0x5532D4BB, 0x91813700, 0xA4E9D756, 0xB537EE43, 0x6D850EDF, 0x2B9BCB22, 0x490FB114, 0x46BB8E3E, 0xC13E334C,
         0xEC8E1C0B, 0xEB7CA8A9, 0xA2C3FAD8}
AXES = (0x831B3EB1, 0xB345C6A7, 0x83D97F9E)


def entries(b):
    """the entry table: 16-byte entries {u32, u32 name hash, u32 type hash, u32 offset}. Its place differs between
    files (the header lists type groups first), so it is found by scanning for curve-block entries whose offset
    holds a sane object list; the run of 16-byte entries around the first one is the table."""
    n = len(b)
    W = lambda o: struct.unpack_from("<I", b, o)[0]
    def sane(off):
        if off < 0x40 or off + 4 > n or off % 4:
            return False
        k = W(off)
        return 0 < k < 64 and off + 4 + 8 * k <= n
    first = next((p for p in range(0x40, n - 16, 4) if W(p + 8) == 0x5532D4BB and sane(W(p + 12))), None)
    if first is None:
        return []
    p = first
    while p - 16 >= 0x40 and W(p - 16 + 12) < n and W(p - 16 + 8) in KNOWN:
        p -= 16
    out = []
    while p + 16 <= n and W(p + 8) in KNOWN and W(p + 12) < n:
        out.append(struct.unpack_from("<IIII", b, p))
        p += 16
    return out


def blocks(b):
    """offsets of the curve blocks, in table order"""
    return [e[3] for e in entries(b) if e[2] == 0x5532D4BB]


def _curve(b, B, o):
    n = struct.unpack_from("<I", b, o)[0]
    ks = []
    for k in range(n):
        t, ty, do = struct.unpack_from("<III", b, o + 4 + 12 * k)
        nv = 5 if ty == HERM else 1
        ks.append((t / 1000.0, ty, struct.unpack_from("<%df" % nv, b, B + do)))
    return ks


def block(b, B):
    """[[channel curve, ...] per object]"""
    objs = []
    for i in range(struct.unpack_from("<I", b, B)[0]):
        h, off = struct.unpack_from("<II", b, B + 4 + 8 * i)
        o = B + off
        chans = []
        for c in range(struct.unpack_from("<I", b, o)[0]):
            ch, _, co = struct.unpack_from("<III", b, o + 4 + 12 * c)
            chans.append(_curve(b, B, B + co))
        objs.append(chans)
    return objs


def value(ks, t):
    if t <= ks[0][0]:
        return ks[0][2][0]
    for i, (t0, ty, v) in enumerate(ks):
        if i + 1 >= len(ks) or t < ks[i + 1][0]:
            if i + 1 >= len(ks) or ty not in (LIN, HERM):     # hold, and 0xF4367C91 (once, Bell Tower): kept
                return v[0]
            t1, _, v1 = ks[i + 1]
            s = (t - t0) / (t1 - t0)
            if ty == LIN:
                return v[0] + (v1[0] - v[0]) * s
            p0, p1, m0, m1 = v[0], v[2], v[3], v[4]
            dt = (t1 - t0) / 60.0
            s2, s3 = s * s, s * s * s
            return (2 * s3 - 3 * s2 + 1) * p0 + (s3 - 2 * s2 + s) * dt * m0 + (-2 * s3 + 3 * s2) * p1 + (s3 - s2) * dt * m1
    return ks[-1][2][0]


def length(objs):
    return max(ks[-1][0] for o in objs for ks in o)


def bake_intro(b):
    """-> MKDCAM01 file for arena.inc.c: u32 frames, u32 floats per frame (18), then per frame: camera xyz, look xyz,
    train xyz, train yaw (degrees), left door xyz (world), right door xyz (world), roll, zoom"""
    import math
    bl = blocks(b)
    cam, train, dl, dr = (block(b, o) for o in bl[:4])
    n = int(math.ceil(max(length(cam), length(train)))) + 1
    rows = []
    for f in range(n):
        v3 = lambda o: [value(o[k], f) for k in range(3)]
        cp, lp = v3(cam[0]), v3(cam[1])
        tp, rot = v3(train[0]), v3(train[1])
        a = math.radians(rot[1])
        ca, sa = math.cos(a), math.sin(a)
        doors = []
        for d in (dl, dr):
            x, y, z = v3(d[0])                       # relative to the train, turned with it about y
            doors += [tp[0] + ca * x + sa * z, tp[1] + y, tp[2] - sa * x + ca * z]
        roll = value(cam[2][0], f) if len(cam) > 2 else 0.0
        zoom = value(cam[3][0], f) if len(cam) > 3 else 0.0
        rows += cp + lp + tp + [rot[1]] + doors + [roll, zoom]
    return b"MKDCAM01" + struct.pack("<II", n, 18) + struct.pack("<%df" % len(rows), *rows)


def camera_block(b):
    """the camera's curve block: objects position, look point, roll, zoom ([3, 3, 1, 1] channels)"""
    for ob in (block(b, o) for o in blocks(b)):
        if len(ob) >= 4 and [len(x) for x in ob[:4]] == [3, 3, 1, 1]:
            return ob
    return None                         # Tekunin Prison's PRISON_INTO: prop motion, no camera


def bake_camera(b):
    """-> MKDCAM01 like bake_intro, camera only (model columns 0)"""
    import math
    cam = camera_block(b)
    n = int(math.ceil(length(cam))) + 1
    rows = []
    for f in range(n):
        v3 = lambda o: [value(o[k], f) for k in range(3)]
        roll = value(cam[2][0], f) if len(cam) > 2 else 0.0
        zoom = value(cam[3][0], f) if len(cam) > 3 else 0.0
        rows += v3(cam[0]) + v3(cam[1]) + [0.0] * 10 + [roll, zoom]
    return b"MKDCAM01" + struct.pack("<II", n, 18) + struct.pack("<%df" % len(rows), *rows)


if __name__ == "__main__":
    import sys
    d = open(sys.argv[1], "rb").read()
    for o in blocks(d):
        print("block 0x%x" % o)
        for i, ob in enumerate(block(d, o)):
            print("  object", i, [[(round(t, 1), round(v[0], 3)) for t, ty, v in ks] for ks in ob])
