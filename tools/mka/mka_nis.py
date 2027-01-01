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


# ---------------------------------------------------------------- whole scenes (actors + cameras), Dec 28
# A NIS file is a scene: header {0xC001BABE, 0xC, size, n groups, {count, offset} x n} (Outworld Spire stairs:
# root record at 0x80, 8 items at 0x8C, 5 objects at 0x10C, 1 timeline at 0x148).
#   items   16 bytes {name hash, type hash, data offset, owner object hash}: CURVE (0x5532D4BB) curve block,
#           CLIP (0x7111C0AA) {f32 speed, f32 weight, f32 first frame, f32 LENGTH in frames (0 = to the end), u32,
#           u32 name hash, u32 name length, name} = a fighter anim (the arena's NIS_ANI_<k>__<NAME> item),
#           CUTS (0xA4E9D756) {u32, u32 camera hash} = cut to that camera
#   objects 12 bytes {hash, class, data}: ACTOR (0xBD4AD8A3: its curve block = world position + rotation in
#           degrees, written straight into the bound object (Armageddon 0x298590: obj +0xC0 pos, +0xF0 angles)),
#           CAMERA (0x8A1D66F7: block = position, look point, roll, zoom, far, ?), DIRECTOR (0x68F50BC7: the cuts)
#   timeline {scene hash, 0, count, 0} then 5-word records {parent, start (frames * 1000), 0, item hash, children}:
#           when each item starts (a child's start is relative to its parent).
# Actor names are hashed with another function than the script's (VICTIM / VICTIM_2 don't match): actors are
# bound in the order of their first start (Armageddon's own scenes bind them in that order too).
CURVE, CLIP, CUTS = 0x5532D4BB, 0x7111C0AA, 0xA4E9D756
SCRIPT_CUE = 0xAB4A6B14          # {u32 1, hash, hash, u32, u32 0x14, name}: start the arena-script function "name"
ACTOR, CAMERA, DIRECTOR = 0xBD4AD8A3, 0x8A1D66F7, 0x68F50BC7


def scene(b):
    """-> {"items": {hash: (type, off, owner)}, "objects": {hash: class}, "start": {item hash: frames}}"""
    W = lambda o: struct.unpack_from("<I", b, o)[0]
    ng = W(0x0C)
    groups = [(W(0x10 + 8 * i), W(0x14 + 8 * i)) for i in range(ng)]
    # the header's groups only describe type tables; the item / object / timeline lists follow the scene name
    p = 0x10 + 8 * ng
    # skip to the {count, offset} triplet after the type tables: find "n items, off, n objects, off, 1, off"
    best = None
    for q in range(p, min(len(b) - 24, 0x400), 4):
        ni, oi, no, oo, nt, ot = struct.unpack_from("<6I", b, q)
        if 0 < ni < 256 and 0 < no < 64 and nt == 1 and oi + 16 * ni == oo and oo + 12 * no == ot:
            best = (ni, oi, no, oo, ot); break
    if not best:
        return None
    ni, oi, no, oo, ot = best
    items = {}
    for k in range(ni):
        nm, ty, off, own = struct.unpack_from("<4I", b, oi + 16 * k)
        items[nm] = (ty, off, own)
    objects = {}
    for k in range(no):
        h, cl, off = struct.unpack_from("<3I", b, oo + 12 * k)
        objects[h] = cl
    tl = W(ot + 8)                              # timeline data offset
    sc, _, n, _ = struct.unpack_from("<4I", b, tl)
    start = {}
    p = tl + 16
    for k in range(n):
        if p + 16 > len(b):
            break
        par, t, _, it = struct.unpack_from("<IiII", b, p)
        base = start.get(par, 0.0)
        start[it] = base + t / 1000.0
        p += 20
    return {"items": items, "objects": objects, "start": start}


def clip(b, off):
    """-> (speed, first frame, LENGTH in frames (0 = to the end; not the last frame: Tekunin's lever clips have first 311,
    22), name)"""
    sp, w, first, last, _, _, ln = struct.unpack_from("<4fIII", b, off)
    return sp or 1.0, first, last, b[off + 28:off + 28 + 64].split(b"\0")[0].decode("latin1")   # the length word is not the name's


SOUND = 0x91813700                # sound record {u32 slot in the scene's <NAME>_SND id list, u32, u32 0, f32 volume, f32 pitch}


def scene_sounds(b, snd):
    """the scene's timed sounds: [(frame, Armageddon sound id, volume)] from its sound records (start frames from the
    timeline) and the <NAME>_SND item (u32 sound ids, 0-terminated)"""
    s = scene(b)
    if not s or not snd:
        return []
    ids = [v for v in struct.unpack_from("<%dI" % (len(snd) // 4), snd) if v]
    out = []
    for h, (ty, off, own) in s["items"].items():
        if ty == SOUND and off + 20 <= len(b):
            k, _, _, vol, _ = struct.unpack_from("<IIIff", b, off)
            if k < len(ids):
                out.append((s["start"].get(h, 0.0), ids[k], vol))
    return sorted(out)


def bake_scene(b, anim_root, names=(), func_no=None, parents=None, sounds=()):
    """-> (MKDNIS03 bytes, [(actor name, clip name or "")]) or None.
    anim_root(clip) -> (frame count, root(frame) -> (x, y, z) m) for fighter clips (NIS_ANI items), None for others.
    names: strings the arena script may bind (actor objects are named by nis_hash of them).
    MKDNIS03: u32 frames, u32 actors, u32 camera (0/1), u32 locator actor (-1 = none: the scene is in world space;
    else every actor and the camera are relative to that actor's bound object), actors x {char name[32],
    char clip[48] (fighter clips joined by +), u32 kind (1 fighter anims, 2 other clip (not played), 0 none)}, then per frame: per actor
    {f32 on, x, y, z (a fighter: the pelvis), rx, ry, rz (rad), clip index * 4096 + anim frame}, camera {f32 on, pos xyz, look xyz}.
    An actor with several curves / clips uses the latest one that has started.
    parents: {actor: parent actor}: the actor's curve is in the parent's space (position + y turn of the parent's
    curve at that frame). Prison's grate scene: the VICTIM's fan-room path is relative to the corner fan (DUMMY_FAN);
    in scene space it lies in the arena's middle, behind the camera, so the victim seemed to vanish."""
    import math
    from nis_hash import h as nh
    s = scene(b)
    if not s:
        return None
    it, ob, st = s["items"], s["objects"], s["start"]
    nmap = {nh(x): x for x in names}
    acts, cams, cuts = [], {}, []
    for hsh, (ty, off, own) in it.items():
        if ty == CURVE and ob.get(own) == CAMERA:
            cams[own] = (st.get(hsh, 0.0), block(b, off))
        elif ty == CUTS:
            cuts.append((st.get(hsh, 0.0), struct.unpack_from("<I", b, off + 4)[0]))
    for a in (x for x, c in ob.items() if c == ACTOR):
        blk = sorted(((st.get(x, 0.0), block(b, off)) for x, (ty, off, own) in it.items() if own == a and ty == CURVE),
                     key=lambda q: q[0])
        cl = sorted(((st.get(x, 0.0),) + clip(b, off) for x, (ty, off, own) in it.items() if own == a and ty == CLIP),
                    key=lambda q: q[0])
        if not blk:
            continue
        acts.append([nmap.get(a, "%08X" % a), blk, cl])
    acts.sort(key=lambda q: min(x[0] for x in q[1] + q[2]))
    cuts.sort()
    end = 0.0
    for a in acts:
        a.append({})
        for cs, sp, first, last, cname in a[2]:
            r = anim_root(cname)
            a[3][cname] = r
            nf = r[0] if r else int(first + (last or 1))
            end = max(end, cs + (last or (nf - first)) / sp)
        for bs, bo in a[1]:
            end = max(end, bs + length(bo))
    for cs, co in cams.values():
        end = max(end, cs + length(co))
    n = int(math.ceil(end)) + 1
    names_of = {}                                       # actor -> its fighter clips in order (frame = k * 4096 + frame)
    for name, blk, cl, roots in acts:
        names_of[name] = []
        for q in cl:
            if roots.get(q[4]) and q[4] not in names_of[name]:
                names_of[name].append(q[4])
    loc = next((i for i, a in enumerate(acts) if a[0] == "LOCATOR"), -1)
    pick = lambda lst, f: ([q for q in lst if q[0] <= f] or lst[:1])[-1] if lst else None
    out = []
    parents = parents or {}
    for f in range(n):
        row0 = len(out)
        for name, blk, cl, roots in acts:
            t0 = min(x[0] for x in blk + cl)
            if f < t0:
                out += [0.0] * 8
                continue
            bs, bo = pick(blk, f)
            lt = max(0.0, f - bs)
            P = [value(bo[0][k], lt) for k in range(3)]
            R = [math.radians(value(bo[1][k], lt)) for k in range(3)] if len(bo) > 1 else [0.0, 0.0, 0.0]
            fr = -1.0
            c = pick(cl, f)
            if c:
                cs, sp, first, last, cname = c
                r = roots.get(cname)
                nf = r[0] if r else int(first + (last or 1))
                fr = min(first + sp * max(0.0, f - cs), (first + last) if last else nf, nf - 1.0)
                if r:                                   # a fighter: the object is the pelvis
                    x, y, z = r[1](fr)
                    cy, sy = math.cos(R[1]), math.sin(R[1])
                    P = [P[0] + cy * x + sy * z, P[1] + y, P[2] - sy * x + cy * z]
                    fr += 4096.0 * names_of[name].index(cname)
            out += [1.0] + P + R + [fr]
        for k, (name, blk, cl, roots) in enumerate(acts):
            par = parents.get(name)
            j = next((i for i, a in enumerate(acts) if a[0] == par), None) if par else None
            if j is None or j == k:
                continue
            a, q = row0 + 8 * k, row0 + 8 * j
            if out[a] < 0.5 or out[q] < 0.5:
                continue
            x, y, z = out[a + 1:a + 4]
            cy, sy = math.cos(out[q + 5]), math.sin(out[q + 5])
            out[a + 1:a + 4] = [out[q + 1] + cy * x + sy * z, out[q + 2] + y, out[q + 3] - sy * x + cy * z]
            out[a + 5] += out[q + 5]
        cam = None
        for t, hh in cuts:
            if f >= t and hh in cams:
                cam = hh
        if cam is None and len(cams) == 1:
            cam = next(iter(cams))
        if cams:
            if cam is not None:
                cs, co = cams[cam]
                lt = max(0.0, f - cs)
                out += [1.0] + [value(co[0][k], lt) for k in range(3)] + [value(co[1][k], lt) for k in range(3)]
            else:
                out += [0.0] * 7
    meta = []
    for name, blk, cl, roots in acts:
        fc = names_of[name][:4]
        cname = "+".join(fc) if fc else (cl[-1][4] if cl else "")
        kind = 1 if fc else 2 if cl else 0
        meta.append((name, cname, kind))
    hdr = b"MKDNIS03" + struct.pack("<3Ii", n, len(acts), 1 if cams else 0, loc)
    for name, cname, kind in meta:
        hdr += name.encode("latin1")[:31].ljust(32, b"\0") + cname.encode("latin1")[:47].ljust(48, b"\0") + struct.pack("<I", kind)
    # script cues (item type 0xAB4A6B14 {u32 1, hash, hash, u32, u32 0x14, name}: start that arena-script function at
    # its frame, e.g. the Prison grate scene's fan_break): optional block after the rows,
    # "CUES" u32 count, count x {f32 frame, u32 function # (filled by the caller via func_no), char name[40]}
    cues = []
    for hsh, (ty, off, own) in it.items():
        if ty == SCRIPT_CUE:
            nm = b[off + 20:off + 20 + 64].split(b"\0")[0].decode("latin1")
            fno = func_no(nm) if func_no else 0
            if nm and fno:
                cues.append((st.get(hsh, 0.0), fno, nm))
    cues.sort()
    tail = b""
    if cues:
        tail = b"CUES" + struct.pack("<I", len(cues)) + b"".join(
            struct.pack("<fI", t, fno) + nm.encode("latin1")[:39].ljust(40, b"\0") for t, fno, nm in cues)
    # timed sounds: "SNDS" u32 count, count x {f32 frame, u32 sound id (ours), f32 volume}
    if sounds:
        tail += b"SNDS" + struct.pack("<I", len(sounds)) + b"".join(struct.pack("<fIf", t, sid, v) for t, sid, v in sounds)
    return hdr + struct.pack("<%df" % len(out), *out) + tail, meta


def mka_root(a):
    """converted (MKA3) anim -> (frame count, root(frame) -> (x, y, z) m): the type-1 track on bone 0 (one key per
    frame, s16 mm)"""
    nf = struct.unpack_from("<I", a, 0x18)[0]
    p, root = 0x3C, None
    while True:
        ty, bo, off = struct.unpack_from("<3I", a, p)
        p += 12
        if ty == 0 and bo == 0:
            break
        if ty == 1 and bo == 0:
            root = off
    def f(fr):
        if root is None:
            return (0.0, 0.0, 0.0)
        i = max(0, min(nf, int(fr)))
        j = min(nf, i + 1)
        u = fr - i
        a0 = struct.unpack_from("<3h", a, root + 8 * i + 2)
        a1 = struct.unpack_from("<3h", a, root + 8 * j + 2)
        return tuple((a0[k] + (a1[k] - a0[k]) * u) / 1000.0 for k in range(3))
    return nf, f
