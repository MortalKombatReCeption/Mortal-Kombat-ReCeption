#!/usr/bin/env python3
"""Turn an arena of MK: Deadly Alliance (Xbox) into a Deception arena mod.

  da_arena.py <folder with DA's default.xbe and <x>.ssf> <orig/mkd/art> <x> <mod folder> ["NAME"] [picture.png]

DA keeps an arena's data (model, lights, ring, camera) in a table of its executable; Deception keeps it in the
arena's script module. The module of Deception's unused Katakombs is the template: its script is emptied and its
data replaced. Model: a plain RenderWare clump -> "native" geometry, stride 28 (pos, normal, colour, uv), 36 with a
second uv set. Ring: DA's polygon, or a circle -> a wall of quads (volume id 0x1F).
What DA's startup code does is partly rebuilt from tables here (EXTRA models, SCROLL, FIRE, ...; ACTORS = animated
people, MUSIC = the arena's own music / ambience banks, read from a sndsxbox folder next to the .ssf files).
"""
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "gc"), os.path.join(HERE, "..", "ssf")]
import add_special  # noqa: E402
import ces         # noqa: E402
import gc_sec      # noqa: E402
import mka_convert  # noqa: E402
import mkd_model   # noqa: E402
import mkda_rw     # noqa: E402
import mkda_tex    # noqa: E402
import mko_write   # noqa: E402
from mkd_model import VER, _normpacked3, chunk, join_strips, padbytes, r16   # noqa: E402

BASE, TABLE, ROW, ROWS = 0x10000, 0x231750, 0x58, 25
# row of each arena in the known build's table (filled from it when it is found)
KNOWN_ROW = {'acidbath': 0, 'canvastraining': 1, 'cruins': 2, 'dragonfly': 3, 'drum_arena': 4, 'fortress': 5, 'icepalace': 6, 'kuatanpalace': 7, 'losttomb': 9, 'portal': 10, 'sb_center': 11, 'shangentrance': 12, 'shang_palace': 13, 'lavashrine': 14, 'temple': 15, 'coffintomb': 19, 'studio': 22, 'ship': 23, 'molochlair': 24}

# What DA's startup code of each arena does, as far as it can be said in an arena script of Deception.
# SCROLL: moving textures (part id, u, v of texture 1, u, v of texture 2, per tick).
SCROLL = {
    'shang_palace': [(1, 0.004, -0.003, 0.004, -0.005)],
    'acidbath': [(4, 0.01, 0.0, 0.0, 0.0), (5, 0.0, 0.003, 0.0, 0.0), (6, 0.0, 0.005, 0.0, 0.0)],
    'cruins': [(1, -0.001, -0.001, 0.0, 0.0), (2, 0.0, 0.001, 0.0, 0.0), (16, 0.001, 0.0, 0.0, 0.0)],
    'icepalace': [*[(i, 0, 0, 0.03, 0) for i in range(0x15, 0x1B)], (2, 0.0, -0.006, 0.0, 0.0), (6, 0.0, 0.0005, 0.0, 0.0), (7, 0.0, 0.001, 0.0, 0.0), (5, 0.0, -0.004, 0.0, 0.0), (19, 0.0, 0.006, 0.0, 0.0), (17, 0.002, 0.0, 0.0, 0.0), (1, 0.00025, 0.00075, 0.0, 0.0), (9, 0.0, 0.0015, 0.0, 0.0)],
    'lavashrine': [(1, 0.004, 0.0, 0.0, 0.0), (3, 0.0, 0.0025, 0.0, 0.001), (4, 0.0, 0.00375, 0.0, 0.0015), (15, 0.0, 0.00375, 0.0, 0.0015), (16, 0.0, 0.005, 0.0, 0.002), (21, 0.0, 0.005, 0.0, 0.002), (17, 0.0, 0.005, 0.0, 0.002), (2, 0.0, 0.005, 0.0, 0.0), (8, 0.0, 0.005, 0.0, 0.0), (22, 0.0, 0.005, 0.0, 0.0), (9, 0.0, 0.0035, 0.0, 0.0), (10, 0.0, 0.0035, 0.0, 0.0), (11, 0.0, 0.0035, 0.0, 0.0), (12, 0.0, 0.0035, 0.0, 0.0), (13, 0.0, 0.0035, 0.0, 0.0)],
    'losttomb': [(10, -0.0025, 0.0, 0.0, 0.0), (11, 0.0, 0.0025, 0.0, 0.0), (12, 0.0025, 0.0, 0.0, 0.0), (13, -0.0025, 0.0, 0.0, 0.0), (30, -0.005, 0.0, 0.0, 0.0)],
    'portal': [(12, 0.0, 0.002, 0.0, 0.0), (20, -0.004, 0.0, 0.0, 0.0), (60, -0.004, -0.002, -0.002, -0.001)],
}
# EXTRA: more models placed in the arena: item, position, turn, {part id: scroll} or 0
EXTRA = {
    'cruins': [(2, (0, 3, 18), -0.785), (3, (-10, 4.5, -21.5), 2.541), (4, (10, 4.5, -21.5), 1.78)],
    'icepalace': [(2, (0, 0, 0), 0)],
    'sb_center': [(1, (0, 0, 0), 0, {4: (0, 0.000625, 0, 0)}), (3, (0, 0, 0), 0)],
    'ship': [(1, (0, 0, 0), 0), (2, (0, 0, 0), 0, {0: (0.001, 0, 0, 0)})],
    'canvastraining': [(1, (0, 0, 0), 0)],
    'drum_arena': [(5, (4.74, 5.569, 16.87), 0), (6, (-3.0, 5.56, 17.56), 0), (9, (-8.93, 4.488, -7.9), 6.155),
                   (10, (4.85, 4.478, -12.175), 0.05), (7, (982.0, 150.0, 0.0), -0.13), (8, (1431.5, 408.0, -770.1), 0.26)],
    'temple': [(4, (0, 0, 0), 0), (5, (0, 0, 0), 0, {0: (-0.016, 0, 0, 0)}), (6, (0, 0, 0), 0, {0: (-0.016, 0, 0, 0)}),
               (8, (0, 0, 0), 0, {0: (-0.016, 0, 0, 0)})],
    'coffintomb': [(1, (0, 0, 0), 0)],
    'dragonfly': [(17, (0, 0, 0), 0)] + [(i, (x, y, z), t) for i, x, y, z, t in (
        (7, 5200, -154, -20, 0), (9, 4500, -154, -650, 0), (6, 4600, -154, 550, 0), (9, 3450, -154, 650, 0),
        (6, 3450, -154, -550, 0), (3, 2650, -154, -193, 0), (5, 1150, -154, 0, 0), (4, 0, -254, 175, 0),
        (8, 0, -154, -1000, 0), (8, 2200, -154, 1000, 3.1416))] + [(12, (0, 200, 0), 0)],
}
# ACTORS: jointed, animated models DA's arena startup code places (Drum Arena: DA 0x28660 and its tables).
# models: item name -> clump item of section 0 (built on Drahmin's sh_ WEAPON, own skeleton); anims: chunk of the
# .ssf holding the arena's MKA1 records; actors: (model, x, y, z, turn in radians, scale, speed, [anim names]).
_PI = math.pi
_C0, _C1, _C2 = ["p_crowd4_b", "p_crowd4_d", "p_crowd4_e"], ["p_crowd1_b", "p_crowd2_c", "p_crowd1_a"], ["p_crowd5"]
ACTORS = {
    'drum_arena': {
        'models': {'DA_PEASANT1': 2, 'DA_PEASANT2': 3, 'DA_DRUMMER': 4},
        'anims': 1,
        # speeds = DA's controller speed (+0x40): spectators 0.25 (0x29600), small drummers 1.0, the big drummer
        # 0.25..0.75 in its drum routine (0x29190; 0.33 = its hit strokes)
        'actors': [('DA_PEASANT%d' % (m + 1), x, y, z, t, 1.0, 0.25, (_C0, _C1, _C2)[g]) for m, g, x, y, z, t in (
            (0, 1, -12.13, 0, 13.94, 2.094), (1, 2, -12.0, 0, 8.02, 2.094), (0, 1, -3.92, 0, 15.6, _PI),
            (1, 1, -2.89, 0, 15.57, _PI), (0, 0, 3.8, 0, 16.01, _PI), (1, 0, 4.8, 0, 15.94, _PI),
            (1, 0, 3.4, 1.75, 18.05, _PI), (0, 0, -2.34, 1.75, 18.72, _PI), (1, 1, 2.25, 0, 16.2, _PI),
            (0, 0, -0.4, 0.8, 16.9, _PI), (0, 1, 1.42, 2.67, 19.08, _PI), (0, 1, 6.41, 1.75, 18.2, _PI),
            (0, 1, 7.3, 0.04, 15.47, _PI))] + [
            ('DA_DRUMMER', -14.5, 0.0, 0.0, 1.571, 2.15, 0.33, ["drum1_loop", "drum1_lhand", "drum1_rhand"]),
            ('DA_DRUMMER', 13.0, 0.6, -8.75, 2.2, 1.0, 1.0, ["drum2_a"]),
            ('DA_DRUMMER', 13.05, 0.6, 6.8, 1.4, 1.0, 1.0, ["drum2_a"])],
    },
}
# MUSIC: the arena's own DA banks (sndsxbox): music bank (+ event order for Deception's 4 music events) and ambience.
# They take the place of the borrowed music = bank (and bank 30, bg_beetle_lair, whose sound 0xA1 starts the ambience).
# MORPH: parts with two shapes blended by keyframes (DA 0xD4C30): item -> address of its key table in DA's XBE
# ({u32 last key, u32 keys}, keys {u16 frame, u8 shape a, u8 shape b, f32 weight}); written as arenas/<x>_<item>.morph.
MORPH = {'drum_arena': [(9, 0x24DDC0), (10, 0x24DE90), (5, 0x24DEF0), (6, 0x24DF58)]}
# FLARE: DA's lens flare (0x69150): address of the sun's position, address of {f32 offset, u32 texture id} pairs
FLARE = {'drum_arena': (0x24DCE0, 0x231FE8)}
# morphing parts of the arena model itself: (part id, key table, mode); DA 0xD4C30(world, part, keys, mode),
# mode 2 = back and forth (Shang Tsung's Palace soul column and its glow, startup 0x2A530)
PMORPH = {'shang_palace': [(1, 0x24E258, 2), (2, 0x24E258, 2)]}
# DA's souls (0xA1590 / 0xA1C10): circle centre x, z and the nameless sprite items (soul face, trail glow)
SOULS = {'shang_palace': (0.0, -20.0, 2, 3)}
# DA's weather rain (startup calls 0xFE000 three times in four, Nethership: emitters 0x33 / 0x34 = falling streaks,
# gameart item 0x77; 0x35 = splashes on the floor, 4x4 flipbook item 0x79): box half width, height, half depth, drops
# and splashes per tick. Rebuilt as host particles (arena.ini emit = rain / splash).
RAIN = {'ship': (7.0, 7.0, 7.0, 12.0, 2.0)}
MUSIC = {'drum_arena': ("music_drum_arena", (0, 3, 1, 2), "bg_drum_arena")}
MUSIC_BANK = {'beetlelair': 0x0D, 'courtyard': 0x1A, 'kangtomb': 0x0C, 'livingforest': 0x18, 'nexus': 0x12, 'portal': 0x19, 'thepit': 0x1B}
FIRE = ("fire_ph", "lt_fire", "ab_fire", "sp_fire_")        # flames: these textures are stand-ins for the animated fire
SLOSH = {'acidbath': [(4, 0.07)]}   # DA 0x25490: the acid pool's scroll speeds swing (arena.ini slosh =)
HIDE = {'icepalace': [*range(0x29, 0x2F), *range(0x1F, 0x25)], 'sb_center': [0x105]}
TURN = {'kuatanpalace': [(9, -0.0003), (10, 0.0007)]}
BACK = {                                        # part id: drawing layer, 0 = first (the rest is drawn by distance)
    'acidbath': {1: 0, 10: 0, 2: 1, 3: 1, 30: 1, 31: 1, 6: 2},
    'cruins': {1: 2, 2: 1, 14: 0, 15: 0, 13: 0, 12: 3, 11: 4, 10: 5, 18: 5},
    'dragonfly': {1: 0, 2: 1, 3: 2},
    'icepalace': {2: 1, 6: 2, 7: 3, 5: 3, 47: 0, 48: 0, 49: 0, 50: 0, 51: 0, 52: 0},
    'sb_center': {260: 3, 264: 1, 286: 2, 287: 1, 288: 0, 265: 4, 266: 4},
    'ship': {1: 1, 2: 1, 65: 1, 40: 0, 41: 1},
    'canvastraining': {11: 5, 17: 5, 18: 5, 19: 5, 20: 5, 1: 4, 2: 4, 3: 4, 4: 4, 10: 3, 7: 2, 8: 2, 12: 1, 21: 1, 22: 1, 23: 1, 24: 1, 25: 1, 26: 1, 27: 1, 28: 1, 29: 1, 30: 1, 9: 0},
    'portal': {25: 3, 50: 4, 12: 2, 60: 1, 30: 0},
}


class Xbe:
    def __init__(self, path):
        x = open(path, "rb").read()
        self.info = "%s: %d bytes, %s" % (path, len(x), "XBE" if x[:4] == b"XBEH" else "NOT an XBE (starts %r)" % x[:8])
        self.img = bytearray(0x440000)
        n, sh = struct.unpack_from("<2I", x, 0x11C)
        for i in range(n):
            f, va, vs, ro, rs = struct.unpack_from("<5I", x, sh - BASE + 56 * i)
            if va + rs < BASE + len(self.img):
                self.img[va - BASE:va - BASE + rs] = x[ro:ro + rs]

    def u(self, a, n=1):
        r = struct.unpack_from("<%dI" % n, self.img, a - BASE)
        return r[0] if n == 1 else r

    def f(self, a, n):
        return struct.unpack_from("<%df" % n, self.img, a - BASE)

    def s(self, a):
        e = self.img.find(b"\0", a - BASE)
        return self.img[a - BASE:e].decode("latin1")

    def ok(self, a):
        return 0x230000 < a < BASE + len(self.img)

    delta = 0                                   # how far this XBE's data sits from the one the tables were read from

    def row_name(self, a):
        w = self.u(a, 22)
        if not self.ok(w[0]) or not self.ok(w[1]) or not self.ok(self.u(w[1])):
            return None, w
        return self.s(self.u(w[1])).lower(), w

    def arena(self, name):
        want = name.lower() + ".sec"
        for r in range(ROWS):
            n, w = self.row_name(TABLE + ROW * r)
            if n == want:
                return TABLE + ROW * r, w
        # another build of the game: look for a row whose name pointer chain ends at "<name>.sec"
        # (a string that only ends with it, e.g. "bgnd_<name>.sec", counts too)
        img, low = bytes(self.img), bytes(self.img).lower()
        i = low.find(want.encode() + b"\0")
        while i >= 0:
            st = img.rfind(b"\0", 0, i) + 1
            if i - st < 16:
                sa = struct.pack("<I", st + BASE)
                j = img.find(sa)
                while j >= 0:
                    if j % 4 == 0:
                        pa = struct.pack("<I", j + BASE)
                        k = img.find(pa)
                        while k >= 0:
                            if k % 4 == 0 and k >= 4:
                                a = k - 4 + BASE
                                n, w = self.row_name(a)
                                if n and n.endswith(want):
                                    Xbe.delta = a - (TABLE + ROW * KNOWN_ROW.get(name.lower(), 0)) if name.lower() in KNOWN_ROW else 0
                                    print("%s: arena table row found at %X (another build of the game, shift %+X)" % (name, a, Xbe.delta))
                                    return a, w
                            k = img.find(pa, k + 1)
                    j = img.find(sa, j + 1)
            i = low.find(want.encode() + b"\0", i + 1)
        import hashlib
        raise SystemExit("no arena %s (%s; loaded image md5 %s; \"%s\" in it: %s)" % (
            name, self.info, hashlib.md5(img).hexdigest()[:12], want, low.find(want.encode()) >= 0))

    def lights(self, a):
        out = []
        while self.ok(a) and len(out) < 8:
            p = self.u(a)
            if not self.ok(p):
                break
            out.append(self.u(p, 10))
            a += 4
        return out


def da_items(b):
    n = struct.unpack_from("<I", b, 16)[0]
    return [b[o:o + s] for o, s, t in (struct.unpack_from("<3I", b, 0x1C + 12 * i) for i in range(n))]


# ------------------------------------------------------------------ model
def parse_geo(b, go, gsz):
    """Like mkda_rw.parse_geometry, but takes several morph targets (the first one is used)."""
    g = mkda_rw.Geo()
    cl = mkda_rw.chunks(b, go, go + gsz)
    p = cl[0][1]
    fmt, ntri, nv, nmorph = struct.unpack_from("<4I", b, p)
    p += 16 + 12
    g.flags, g.numuv, g.nv = fmt & 0xFF, (fmt >> 16) & 0xFF or (2 if fmt & 0x80 else 1 if fmt & 4 else 0), nv
    g.prelit = None
    if fmt & 8:
        g.prelit = b[p:p + 4 * nv]
        p += 4 * nv
    g.uv = []
    for _ in range(g.numuv):
        g.uv.append([struct.unpack_from("<2f", b, p + 8 * i) for i in range(nv)])
        p += 8 * nv
    p += 8 * ntri
    g.pos, g.nrm, g.morphs = None, None, []
    for k in range(nmorph):
        sph = struct.unpack_from("<4f", b, p)
        hv, hn = struct.unpack_from("<2I", b, p + 16)
        p += 24
        pos = [struct.unpack_from("<3f", b, p + 12 * i) for i in range(nv)] if hv else None
        p += 12 * nv if hv else 0
        nrm = [struct.unpack_from("<3f", b, p + 12 * i) for i in range(nv)] if hn else None
        p += 12 * nv if hn else 0
        g.morphs.append(pos)
        if k == 0:
            g.sphere, g.pos, g.nrm = sph, pos, nrm
    assert p == cl[0][1] + cl[0][2], "geometry size"
    ml = mkda_rw.find(cl, 8)[0]
    g.mats = [(b[o - 12:o + s]) for t, o, s, v in mkda_rw.chunks(b, ml[1], ml[1] + ml[2]) if t == 7]
    ext = mkda_rw.find(cl, 3)[0]
    g.meshes = []
    for t, o, sz, v in mkda_rw.chunks(b, ext[1], ext[1] + ext[2]):
        if t == 0x50E:
            flags, nm, tot = struct.unpack_from("<3I", b, o)
            q = o + 12
            for _ in range(nm):
                ni, mi = struct.unpack_from("<2I", b, q)
                idx = list(struct.unpack_from("<%dI" % ni, b, q + 8))
                q += 8 + 4 * ni
                if flags != 1:
                    idx = join_strips([idx[i:i + 3] for i in range(0, ni, 3)])
                g.meshes.append((mi, idx))
    return g


CONT = {3, 6, 7, 8}


def restamp(raw):
    """A material: Deception's version stamp, and its longer MK extension."""
    out = b""
    for t, o, s, v in mkda_rw.chunks(raw, 0, len(raw)):
        body = raw[o:o + s]
        if t == 0x895303:
            w = struct.unpack_from("<2I", body)
            body = struct.pack("<4IfII", 5, w[1], 0, 0xFFFFFFFF, 5.0, 0, 0x208)
        elif t == 0x120:
            body = matfx(body)
        elif t in CONT:
            body = restamp(body)
        out += chunk(t, body)
    return out


def matfx(b):
    """The second-texture effect holds RenderWare chunks between its words."""
    out, i = b"", 0
    while i + 4 <= len(b):
        if i + 12 <= len(b) and struct.unpack_from("<I", b, i)[0] == 6 and struct.unpack_from("<I", b, i + 8)[0] == 0x0800FFFF:
            s = struct.unpack_from("<I", b, i + 4)[0]
            out += restamp(b[i:i + 12 + s])
            i += 12 + s
        else:
            out += b[i:i + 4]
            i += 4
    return out


def native_geo(g, serial, at):
    """The Geometry chunk; `at` = its offset in the item (vertices lie on a 0x80 boundary)."""
    mats = [restamp(m) for m in g.mats]
    mlist = chunk(8, chunk(1, struct.pack("<I", len(mats)) + b"\xff" * (4 * len(mats))) + b"".join(mats))
    meshes = [m for m in g.meshes if len(m[1]) >= 3]
    n, nv = len(meshes), g.nv
    assert nv < 65536
    ext = chunk(3, chunk(0x50E, struct.pack("<3I", 1, n, sum(len(s) for _, s in meshes)) +
                         b"".join(struct.pack("<2I", len(s), mi) for mi, s in meshes)))
    pre = g.prelit or b"\xff" * (4 * nv)
    two = g.numuv >= 2
    stride = 36 if two else 28
    uv0 = g.uv[0] if g.uv else [(0.0, 0.0)] * nv
    nrm = g.nrm or [(0.0, 1.0, 0.0)] * nv
    pre = bytearray(pre)
    pre[0::4], pre[2::4] = pre[2::4], pre[0::4]        # DA: RGBA, native vertices: BGRA
    vb = bytearray()
    for i in range(nv):
        vb += struct.pack("<3fI4s2f", *g.pos[i], _normpacked3(nrm[i]), pre[4 * i:4 * i + 4], *uv0[i])
        if two:
            vb += struct.pack("<2f", *g.uv[1][i])
    alpha = int(any(a < 255 for a in pre[3::4]))
    fmt = 0x01000000 | (0x20000 if two else 0x10000) | (g.flags & 0x7F & ~0x04 | (0x80 if two else 0x04)) | 0x1A
    if alpha:           # lit geometry takes its alpha from the material, unlit from the vertices
        fmt &= ~0x20
    head = struct.pack("<4I4f2I", fmt, sum(len(s) - 2 for _, s in meshes), nv, 1, *g.sphere, 0, 0)

    hdr_end = 0x28 + 24 * n
    off = r16(hdr_end + 0x14)
    recs, idx = b"", bytearray()
    last = off
    for mi, s in meshes:
        idx += b"\0" * (off - 0x14 - hdr_end - len(idx))
        recs += struct.pack("<6I", min(s), max(s) - min(s) + 1, len(s), off, 0, 0)
        idx += struct.pack("<%dH" % len(s), *s)
        last = off + 2 * len(s)
        off = r16(last)
    size = r16(last) - 0x14 + (8 if n % 2 == 0 else 0)
    data_end = 4 + size
    idx += b"\0" * (data_end - hdr_end - len(idx))
    nat = struct.pack("<2I", 5, size) + struct.pack("<HH6I", serial, n, 6, nv, stride, 0, alpha, 0x6600BC) + \
        struct.pack("<I", 0x6600BC + 24 * n) + recs + idx[:data_end - hdr_end]
    pos = at + 12 + 12 + len(head) + len(mlist) + len(ext) + 12 + len(nat)
    pd = (-pos) % 0x80
    tail = padbytes(pd) + bytes(vb) + padbytes(0x7F - pd)
    body = head + mlist + ext + chunk(1, nat + tail)
    return chunk(0x0F, chunk(1, body))


def morph_targets(item):
    """positions of morph targets 0 and 1 of a clump's single geometry"""
    top = mkda_rw.chunks(item, 8, len(item))[0]
    cl = mkda_rw.chunks(item, top[1], top[1] + top[2])
    gl = [c for c in cl if c[0] == 0x1A][0]
    t, go, gs, v = [c for c in mkda_rw.chunks(item, gl[1], gl[1] + gl[2]) if c[0] == 0x0F][0]
    p = mkda_rw.chunks(item, go, go + gs)[0][1]
    fmt, ntri, nv, nmorph = struct.unpack_from("<4I", item, p)
    nuv = (fmt >> 16) & 0xFF or (2 if fmt & 0x80 else 1 if fmt & 4 else 0)
    p += 28 + (4 * nv if fmt & 8 else 0) + 8 * nv * nuv + 8 * ntri
    out = []
    for k in range(nmorph):
        hv, hn = struct.unpack_from("<2I", item, p + 16)
        p += 24
        out.append([struct.unpack_from("<3f", item, p + 12 * i) for i in range(nv)] if hv else None)
        p += 12 * nv * (bool(hv) + bool(hn))
    assert nmorph >= 2 and out[0] and out[1], "no second shape"
    return out[0], out[1]


def read_clump(item):
    top = mkda_rw.chunks(item, 8, len(item))[0]
    cl = mkda_rw.chunks(item, top[1], top[1] + top[2])
    fl = [c for c in cl if c[0] == 0x0E][0]
    fs = mkda_rw.chunks(item, fl[1], fl[1] + fl[2])[0]
    nf = struct.unpack_from("<I", item, fs[1])[0]
    frames = [bytearray(item[fs[1] + 4 + 56 * i:fs[1] + 60 + 56 * i]) for i in range(nf)]
    gl = [c for c in cl if c[0] == 0x1A][0]
    src = [parse_geo(item, o, s) for t, o, s, v in mkda_rw.chunks(item, gl[1], gl[1] + gl[2]) if t == 0x0F]
    atoms = []
    for t, o, s, v in cl:
        if t != 0x14:
            continue
        sub = mkda_rw.chunks(item, o, o + s)
        a = list(struct.unpack_from("<4I", item, sub[0][1]))
        w1 = 0
        for et, eo, es, ev in mkda_rw.chunks(item, mkda_rw.find(sub, 3)[0][1], o + s):
            if et == 0x895302:
                w1 = struct.unpack_from("<2I", item, eo)[1]
        atoms.append([a, w1])
    return frames, src, atoms


def tex_names(mats):
    out = set()
    for m in mats:
        for t, o, s, v in mkda_rw.chunks(m, 12, len(m)):
            if t == 6:
                for t2, o2, s2, v2 in mkda_rw.chunks(m, o, o + s):
                    if t2 == 2:
                        out.add(m[o2:o2 + s2].split(b"\0")[0].decode("latin1"))
    return out


def convert_model(item, extra, ntex, log, talpha=None):
    """-> model item, [(part id, flame texture)]; extra = [(item, position, turn)]: their part ids get + 0x100 * n.
    talpha = {texture name (lower case): highest alpha in it}"""
    frames, src, atoms = read_clump(item)
    for n, (it, (x, y, z), turn) in enumerate(extra):
        fr, sr, at = read_clump(it)
        f0, g0 = len(frames), len(src)
        c, s = math.cos(turn), math.sin(turn)
        frames.append(bytearray(struct.pack("<12fiI", c, 0, -s, 0, 1, 0, s, 0, c, x, y, z, 0, 0)))
        for k, f in enumerate(fr):
            parent = struct.unpack_from("<i", f, 48)[0]
            struct.pack_into("<i", f, 48, f0 if parent < 0 else f0 + 1 + parent)
            frames.append(f)
        src += sr
        for a, w1 in at:
            atoms.append([[a[0] + f0 + 1, a[1] + g0, a[2], a[3]], (w1 & 0x80000000) | ((w1 & 0xFF) + 0x100 * (n + 1))])
    fires, seen, free = [], {}, 0xE00
    for q in atoms:
        hit = [t for t in tex_names(src[q[0][1]].mats) if any(f in t.lower() for f in FIRE)]
        if hit:
            if sum(1 for r in atoms if r[1] & 0xFFF == q[1] & 0xFFF) > 1 or not q[1] & 0xFFF:
                q[1] = (q[1] & 0x80000000) | free
                free += 1
            # one quad = a billboard (Deception's native 776 turns it to the camera); several quads spread around the
            # part's origin (Acid Bath's wall torches) stay as they are, as in DA, or the whole group swings round
            fires += [(q[1] & 0xFFF, t, src[q[0][1]].nv <= 4) for t in hit]
    thin = []           # light beams, glows, fog, blowing sand: must not hide what is drawn after them
    talpha = talpha or {}
    for q in atoms:
        g = src[q[0][1]]
        names = [t.lower() for t in tex_names(g.mats) if t]
        by_vertex = q[1] >> 31 and g.prelit and sum(g.prelit[3::4]) < 200 * g.nv
        by_texture = names and all(talpha.get(t, 255) < 200 for t in names)     # see-through everywhere
        if not (by_vertex or by_texture):
            continue
        if not q[1] & 0xFFF or sum(1 for r in atoms if r[1] & 0xFFF == q[1] & 0xFFF) > 1:
            if not q[1] & 0xFFF or by_texture:      # an id of its own, so the script can reach it
                q[1] = (q[1] & 0x80000000) | free
                free += 1
        thin.append(q[1] & 0xFFF)
    fl = struct.pack("<I", len(frames)) + b"".join(frames)
    out = bytearray(struct.pack("<2I", 0, ntex - 1)) + b"\0" * 12
    out += chunk(1, struct.pack("<3I", len(atoms), 0, 0)) + chunk(0x0E, chunk(1, fl) + chunk(3, b"") * len(frames))
    gl_at = len(out)
    out += b"\0" * 12 + chunk(1, struct.pack("<I", len(src)))
    for k, g in enumerate(src):
        out += native_geo(g, 0x40 + k, len(out))
    struct.pack_into("<3I", out, gl_at, 0x1A, len(out) - gl_at - 12, VER)
    for a, w1 in atoms:
        fx = any(b"\x20\x01\0\0" in m and struct.pack("<2I", 4, 4) in m for m in src[a[1]].mats)
        e = (chunk(0x120, struct.pack("<I", 1)) if fx else b"") + chunk(0x895302, struct.pack("<4I", 3, w1, 0, 0x206))
        out += chunk(0x14, chunk(1, struct.pack("<4I", *a)) + chunk(3, e))
    out += chunk(3, b"")
    struct.pack_into("<3I", out, 8, 0x10, len(out) - 20, VER)
    out += padbytes((-len(out)) % 0x80)
    log("model: %d frames, %d parts, %d vertices, flames %s" % (len(frames), len(src), sum(g.nv for g in src), fires))
    return bytes(out), fires, sorted(set(thin))


# ------------------------------------------------------------------ ring
def ring(pts, y0, y1):
    """wall quads, seen like Deception's: bottom a, top a, top b, bottom b with the angle going down"""
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    if area > 0:
        pts = pts[::-1]
    out = struct.pack("<3I", 1, len(pts), 0x1F)
    for i, (x, z) in enumerate(pts):
        u, w = pts[(i + 1) % len(pts)]
        out += struct.pack("<I12f", 4, x, y0, z, x, y1, z, u, y1, w, u, y0, w)
    return out


# ------------------------------------------------------------------ section, module, pack
def section(entries):
    names, recs, body = b"", [], bytearray()
    n = len(entries)
    nlen = sum(len(e[1]) + 1 for e in entries)
    start = (0x1C + 16 * n + nlen + 0x7F) & ~0x7F
    for t, nm, b in entries:
        while (start + len(body)) % 0x80:
            body += b"\0"
        recs.append((t, start + len(body), len(b), len(names)))
        names += nm.encode("latin1") + b"\0"
        body += b
    body += b"\0" * ((-len(body)) % 0x80)
    out = b" CES" + struct.pack("<6I", 4, 0, 0xFD, n, nlen, start + len(body))
    for r in recs:
        out += struct.pack("<4I", *r)
    out += names
    out += b"\0" * (start - len(out))
    return bytes(out + body)


def module(tmpl, sec_name, col_name, row, bg, ch, x, fires, extra_ops=()):
    """extra_ops: more startup-script calls [(native, args...)] (the arena editor's part flags)"""
    m = mko_write.Module(tmpl)

    def string(s):
        while len(m.s4c) % 16:
            m.s4c += b"\0"
        o = len(m.s4c) + 1
        m.s4c += s.encode() + b"\0"
        while len(m.s4c) % 16:
            m.s4c += b"\0"
        return o

    def words(p):
        return p[2] * 4
    P = {m.name(p[0]): p for p in m.procs}
    F = lambda v: struct.unpack("<I", struct.pack("<f", v))[0]
    d = words(P["KataKombs_data"])
    put = lambda at, i, v: struct.pack_into("<I", m.data, at + 4 * i, v)
    put(d, 0, string(sec_name))
    put(d, 1, F(row["near"]))
    put(d, 2, F(row["far"]))
    for i in range(3, 6):
        put(d, i, 0)
    put(d, 8, F(100.0))
    put(d, 9, 0)
    for i in range(10, 14):
        put(d, i, 0)
    put(d, 29, string(col_name))
    put(d, 35, 0)
    p = words(P["KataKombs_particles"])
    put(p, 0, 0)
    lv = words(P["KataKombs_levels"])
    for i, v in enumerate(row["cam"]):
        put(lv, 21 + i, F(v))
    # lights: ambient + up to two others, for the arena and for the fighters
    idx = lambda n: [i + 1 for i, q in enumerate(m.procs) if m.name(q[0]) == n][0]

    def light(w):
        if w[0] == 1:
            return m.add_proc("da_light", AMB, struct.pack("<7I", 1, 0, 3, *w[3:7]), 1)
        return m.add_proc("da_light", DIR, struct.pack("<10I", 3, 0x77 if w[1] else 0, 1, *w[3:10]), 1)
    AMB = m.proc_desc(idx("KataKombs_ambient_light1"))[0]
    DIR = m.proc_desc(idx("KataKombs_char_light1"))[0]
    sets = {}
    lift = lambda L: L and [(*w[:3], *(max(v, F(.2)) for v in w[3:6]), *w[6:]) if w[0] == 1 else w for w in L]   # not pitch dark
    bg, ch = lift(bg), lift(ch)
    if not ch:
        ch = [(3, 0, 1, F(.8), F(.8), F(.8), F(1.0), F(.6), F(1.5), 0)]
    if ch and not any(w[0] == 1 for w in ch):        # fighters lit from one side only would be black on the other
        ch = [next((w for w in bg or () if w[0] == 1), (1, 0, 3, F(.22), F(.22), F(.22), F(1.0)))] + list(ch)
    for nm, L in (("KataKombs_bgnd_lights", bg), ("KataKombs_char_lights", ch)):
        if L is None:
            continue
        s = [0, 0, 0]
        for w in L:
            if w[0] == 1 and not s[0]:
                s[0] = w
            elif w[0] != 1:
                for k in (1, 2):
                    if not s[k]:
                        s[k] = w
                        break
        sets[nm] = s
    for nm, s in sets.items():
        at = words(P[nm])
        for k, w in enumerate(s):
            put(at, k, light(w) if w else 0)
    # the startup script
    code = []

    def op(native, *args):
        code.extend([native, len(args) | (len(code) + 1) << 16, *args])
    op(773)                                                     # make the parts known by their ids
    if row.get("ambient"):
        op(162, 0xA1)                                           # bank 30's first sound = the arena's own ambience
    for pid in HIDE.get(x, ()):
        op(792, pid)
    for pid, *uv in row["scroll"]:
        op(774, pid, *[F(v) for v in uv], 0)
    for pid, v in TURN.get(x, ()):
        op(825, pid, 0, F(v), 0)
    for k, (pid, t, face) in enumerate(fires):
        op(785, pid, string(t.lower()), F(0.5 - 0.02 * (k % 5)), k * 4 % 16, 0)
        if face:
            op(776, pid)
    for pid in row['thin']:
        op(780, pid)
    for pid, layer in BACK.get(x, {}).items():
        op(987, pid, layer)
    for e in extra_ops:            # (a str = a string of the module, a float = f32)
        op(*[string(v) if isinstance(v, str) else F(v) if isinstance(v, float) else v for v in e])
    f = m.func_index("startup_KataKombs")
    m.funcs[f - 1][1] = len(m.code) // 4
    m.code += struct.pack("<%dI" % (len(code) + 1), *code, 0)
    return m.build()


def ssf(tmpl, parts):
    """a Deception .ssf with these (kind, bytes) sections; tmpl = one to take the header from"""
    out = bytearray(tmpl[:0x800])
    struct.pack_into("<I", out, 0x10, len(parts))
    out[0x20:0x800] = bytes(0x7E0)
    for i, (k, b) in enumerate(parts):
        out += b"\0" * ((-len(out)) % 0x800)
        struct.pack_into("<4I", out, 0x20 + 16 * i, len(out), len(b), 0, k)
        out += b
    end = len(out)
    out += b"\0" * ((-end) % 0x800)
    struct.pack_into("<2I", out, 0x18, len(out), len(out)) if False else struct.pack_into("<I", out, 0x18, len(out))
    return bytes(out)


# every arena: name in the menu (Deception has a Kuatan Palace, a Portal and a Fortress of its own), music
ARENAS = {
    'acidbath': ('Acid Bath', 'thepit'), 'canvastraining': ('Wu Shi Academy', 'courtyard'), 'cruins': ('House of Pekara', 'kangtomb'),
    'dragonfly': ('Dragonfly', 'livingforest'), 'drum_arena': ('Drum Arena', 'courtyard'), 'fortress': ("Quan Chi's Keep", 'portal'),
    'icepalace': ('Lin Kuei Temple', 'nexus'), 'kuatanpalace': ('Kuatan Throne Room', 'courtyard'), 'losttomb': ('Lost Tomb', 'kangtomb'),
    'portal': ('DA Portal', 'portal'), 'sb_center': ('Lung Hai Temple', 'courtyard'), 'shangentrance': ('Palace Grounds', 'livingforest'),
    'shang_palace': ("Shang Tsung's Palace", 'nexus'), 'lavashrine': ('Lava Shrine', 'beetlelair'), 'temple': ('Sarna Ruins', 'kangtomb'),
    'coffintomb': ('Coffin Tomb', 'kangtomb'), 'studio': ('Photo Studio', 'nexus'), 'ship': ('Nethership', 'livingforest'),
    'molochlair': ("Moloch's Lair", 'beetlelair'),
}


def main(da, art, x, mod, title=None, picture=None, log=print):
    xbe = Xbe(os.path.join(da, "default.xbe"))
    addr, w = xbe.arena(x)
    d = open(os.path.join(da, x.lower() + ".ssf"), "rb").read()
    k, o, s = struct.unpack_from("<3I", d, 0x18)
    items = da_items(d[o:o + s])
    f = struct.unpack("<22f", struct.pack("<22I", *w))
    model = items[w[2] & 0xFFFF]
    texs, talpha, tnames, titem = [], {}, [], {}
    for ii, it in enumerate(items):
        if 2 < it[0] < 40 and mkda_tex.is_texture(it):
            titem[ii] = len(texs)
            texs.append(mkda_tex.convert_item(it))
            t = mkda_tex.decode_mkda(it)
            nm = it[1:1 + it[0]].split(b"\0")[0].decode("latin1").lower()
            tnames.append(nm)
            talpha[nm] = max(talpha.get(nm, 0), max(t["palette"][4 * p + 3] for p in set(t["pixels"])))
    bg = xbe.lights(w[9]) if xbe.ok(w[9]) else None
    ch = xbe.lights(w[10]) if xbe.ok(w[10]) else None
    log("%s: %s at %X, radius %.1f, lights %s / %s, %d textures" % (
        x, xbe.s(w[0]), addr, f[16], bg and [tuple(q[:3]) for q in bg], ch and [tuple(q[:3]) for q in ch], len(texs)))
    if w[17]:
        c = items[w[17] & 0xFFFF]
        n = struct.unpack_from("<I", c)[0]
        P = [struct.unpack_from("<3f", c, 4 + 12 * i) for i in range(n)]
        pts = [(p[0], p[2]) for p in P]
        log("ring: %d points, y %.2f" % (n, P[0][1]))
    else:
        r = f[16] / math.cos(math.pi / 24)
        pts = [(r * math.cos(math.pi * i / 12), r * math.sin(math.pi * i / 12)) for i in range(24)]
    tmpl = open(os.path.join(art, "katakombs.ssf"), "rb").read()
    to, ts = struct.unpack_from("<2I", tmpl, 0x30)
    stem = "da_" + x.lower()
    col = stem.upper() + "_COL"
    ex = EXTRA.get(x.lower(), [])
    scroll = list(SCROLL.get(x.lower(), []))
    for n, e in enumerate(ex):
        scroll += [(pid + 0x100 * (n + 1), *uv) for pid, uv in (e[3] if len(e) > 3 else {}).items()]
    model, fires, thin = convert_model(model, [(items[e[0]], e[1], e[2]) for e in ex], len(texs), log, talpha)
    row = {"scroll": scroll, "thin": thin, "near": f[3], "far": max(f[4], 600), "cam": f[12:15]}
    ents = [(4, col, ring(pts, -3.0, 10.0)), (4, "BACKGROUND", model)]
    # sound banks: the arena's own music and ambience, if the DA disc's sndsxbox folder is there
    banks, snd = [], None
    if x.lower() in MUSIC:
        mb, order, amb = MUSIC[x.lower()]
        snd = next((p for p in (os.path.join(da, "sndsxbox"), da) if os.path.exists(os.path.join(p, mb + ".mbx"))), None)
        if snd:
            import da_music
            out_snd = os.path.join(mod, "files", "sndsxbox")
            da_music.convert(snd, mb, out_snd, "da_" + mb, order)
            banks.append((MUSIC_BANK[ARENAS[x.lower()][1]], "da_" + mb))
            if amb and os.path.exists(os.path.join(snd, amb + ".mbx")):
                da_music.convert(snd, amb, out_snd, "da_" + amb)
                banks.append((30, "da_" + amb))
                row["ambient"] = 1
            log("sound banks: %s" % banks)
        else:
            log("no sndsxbox/%s.mbx next to the DA files: the arena keeps the borrowed music" % mb)
    # jointed, animated models (spectators, drummers) and their animations
    actor_lines = ""
    A = ACTORS.get(x.lower())
    if A:
        dr = open(os.path.join(art, "mkda_drahmin.ssf"), "rb").read()
        wtmpl = [b for t, n, b in add_special.sec_items(ces.top_chunks(dr)[2][1]) if n == "WEAPON"][0]
        for name, item in A['models'].items():
            mdl, info = mkd_model.build_item(wtmpl, items[item], src_skeleton=True, log=lambda *a: None)
            mdl = bytearray(mdl)
            ti = sorted({tnames.index(m["tex"].lower()) for g in mkda_rw.parse_clump(items[item])["geos"] for m in g.mats})
            assert ti == list(range(ti[0], ti[-1] + 1)), ti
            struct.pack_into("<2I", mdl, 0, ti[0], ti[-1])        # the range of its textures among the type-3 items
            k = mdl.find(struct.pack("<I", 0x895302))
            struct.pack_into("<I", mdl, k + 16, 0)                 # part 0: the weapon template's part 1 is hidden outside weapon styles
            ents.append((4, name, bytes(mdl)))
            log("actor model %s: item %d, %d vertices" % (name, item, info["nv"]))
        recs = {mka_convert.name(z).lower().replace(".mka", ""): z for z in da_items(ces.top_chunks(d)[A['anims']][1]) if z[:4] == b"MKA1"}
        os.makedirs(os.path.join(mod, "arenas"), exist_ok=True)
        used = sorted({a for act in A['actors'] for a in act[7]})
        # DA's arena anims number bones by HAnim node id (bone 0 = the root node), Deception's by the node's place
        # in the hierarchy list (= bone slot of a prop, FUN_000F9990): renumber the tracks
        orders = {tuple(n & 0xFFFF for n, i_, f_ in mkd_model.mkd_framelist(items[item])[1]) for item in A['models'].values()}
        assert len(orders) == 1, "actor models with different skeletons"
        order = orders.pop()
        slot = {(0 if nid == max(order) else nid): k for k, nid in enumerate(order)}
        for a in used:
            m = bytearray(mka_convert.convert(recs[a]))
            o = 0x3C
            while struct.unpack_from("<I", m, o)[0]:
                b = struct.unpack_from("<I", m, o + 4)[0]
                if (b & 0xFFFF) in slot:
                    struct.pack_into("<I", m, o + 4, (b & ~0xFFFF) | slot[b & 0xFFFF])
                o += 12
            open(os.path.join(mod, "arenas", "%s_%s.mka" % (x.lower(), a)), "wb").write(bytes(m))
        for name, ax, ay, az, t, sc, sp, an in A['actors']:
            actor_lines += "actor   = %s %.3f %.3f %.3f %.1f %.2f %.2f %s\n" % (
                name, ax, ay, az, math.degrees(t), sc, sp, " ".join("%s_%s.mka" % (x.lower(), a) for a in an))
    # swaying banners and the lens flare
    for item, kt in MORPH.get(x.lower(), ()):
        kt += xbe.delta
        last, kp = xbe.u(kt, 2)
        if last > 255 or kp != kt - 8 * (last + 1):
            log("morph keys for item %d not found at %X: left out" % (item, kt))
            continue
        keys = [(xbe.u(kp + 8 * k) & 0xFFFF, xbe.f(kp + 8 * k + 4, 1)[0]) for k in range(last + 1)]
        t0, t1 = morph_targets(items[item])
        os.makedirs(os.path.join(mod, "arenas"), exist_ok=True)
        fn = "%s_%d.morph" % (x.lower(), item)
        with open(os.path.join(mod, "arenas", fn), "wb") as fo:
            fo.write(b"MKDM" + struct.pack("<2I", len(t0), len(keys)))
            fo.write(b"".join(struct.pack("<3f", *v) for v in t0 + t1))
            fo.write(b"".join(struct.pack("<If", fr, wt) for fr, wt in keys))
        actor_lines += "morph   = %s\n" % fn
    for pid, kt, mode in PMORPH.get(x.lower(), ()):
        kt += xbe.delta
        last, kp = xbe.u(kt, 2)
        if last > 255 or kp != kt - 8 * (last + 1):
            log("morph keys for part %d not found at %X: left out" % (pid, kt))
            continue
        keys = [(xbe.u(kp + 8 * k) & 0xFFFF, xbe.f(kp + 8 * k + 4, 1)[0]) for k in range(last + 1)]
        if mode == 2:                       # back and forth: the keys again, backwards
            end = keys[-1][0]
            keys += [(2 * end - fr, wt) for fr, wt in reversed(keys[:-1])]
        _, msrc, matoms = read_clump(items[w[2] & 0xFFFF])
        geos = [msrc[q[0][1]] for q in matoms if q[1] & 0xFF == pid]
        if not geos or len(geos[0].morphs) < 2 or not geos[0].morphs[1]:
            log("part %d has no second shape: morph left out" % pid)
            continue
        t0, t1 = geos[0].morphs[0], geos[0].morphs[1]
        os.makedirs(os.path.join(mod, "arenas"), exist_ok=True)
        fn = "%s_part%d.morph" % (x.lower(), pid)
        with open(os.path.join(mod, "arenas", fn), "wb") as fo:
            fo.write(b"MKDM" + struct.pack("<2I", len(t0), len(keys)))
            fo.write(b"".join(struct.pack("<3f", *v) for v in t0 + t1))
            fo.write(b"".join(struct.pack("<If", fr, wt) for fr, wt in keys))
        actor_lines += "morph   = %s\n" % fn
    if x.lower() in SOULS:
        cx, cz, si, ti = SOULS[x.lower()]
        sn = []
        for it_ in (si, ti):
            if it_ not in titem:
                titem[it_] = len(texs)
                texs.append(mkda_tex.convert_item(items[it_]))
                tnames.append("soul_%d" % it_)
            sn.append("%s_%03d" % (stem.upper(), titem[it_]))
        actor_lines += "souls   = %.1f %.1f %s %s\n" % (cx, cz, sn[0], sn[1])
    if x.lower() in FLARE:
        sp, lp = FLARE[x.lower()]
        sp, lp = sp + xbe.delta, lp + xbe.delta
        sun, fl = xbe.f(sp, 3), []
        for k in range(8):
            off, tid = xbe.f(lp + 8 * k, 1)[0], xbe.u(lp + 8 * k + 4)
            if not tid or tid >> 16 != 0xFE or (tid & 0xFFFF) >= len(items) or not mkda_tex.is_texture(items[tid & 0xFFFF]):
                break
            if (tid & 0xFFFF) not in titem:     # DA's flare pictures have no names: add them after the others
                titem[tid & 0xFFFF] = len(texs)
                texs.append(mkda_tex.convert_item(items[tid & 0xFFFF]))
                tnames.append("flare_%d" % (tid & 0xFFFF))
            fl.append("%.2f %s_%03d" % (off, stem.upper(), titem[tid & 0xFFFF]))
        if fl:
            actor_lines += "flare   = %.1f %.1f %.1f  %s\n" % (*sun, "  ".join(fl))
    if x.lower() in RAIN:
        ga = os.path.join(da, "gameart.ssf")
        if os.path.exists(ga):
            gi = ces.nested_items(ces.top_chunks(open(ga, "rb").read())[0][1])[1]
            rn = []
            for gk in (0x77, 0x79):
                titem[("ga", gk)] = len(texs)
                texs.append(mkda_tex.convert_item(gi[gk][2]))
                tnames.append("rain_%x" % gk)
                rn.append("%s_%03d" % (stem.upper(), titem[("ga", gk)]))
            hx, hy, hz, rate, srate = RAIN[x.lower()]
            actor_lines += "emit    = rain %s 1 1 1 0.9 %g 60 %g,%g,%g\n" % (rn[0], rate, hx, hy, hz)
            actor_lines += "emit    = splash %s 4 4 16 0.35 %g 16 %g,0,%g\n" % (rn[1], srate, hx, hz)
        else:
            log("no gameart.ssf next to the DA files: the rain is left out")
    for pid, amp in SLOSH.get(x.lower(), ()):
        actor_lines += "slosh   = %d %g\n" % (pid, amp)
    bank_lines = "".join("bank    = %d %s\n" % b for b in banks)
    ents += [(3, "%s_%03d" % (stem.upper(), i), t) for i, t in enumerate(texs)]
    mko = module(tmpl[to:to + ts], stem + ".sec", col, row, bg, ch, x.lower(), fires)
    out = ssf(tmpl, [(2, section(ents)), (2, mko)])
    os.makedirs(os.path.join(mod, "files", "art"), exist_ok=True)
    open(os.path.join(mod, "files", "art", stem + ".ssf"), "wb").write(out)
    title = title or ARENAS[x.lower()][0]
    open(os.path.join(mod, "mod.ini"), "w").write(
        "[mod]\nname = Arenas from Deadly Alliance\nversion = 0.2\nauthor = \n"
        "description = The arenas of Mortal Kombat: Deadly Alliance, made from your own disc. "
        "To switch off a single one, put a - in front of its .ini file's name in the arenas folder.\n")
    os.makedirs(os.path.join(mod, "arenas"), exist_ok=True)
    drift = ""
    if x.lower() == 'dragonfly':       # the land it flies over
        for n, e in enumerate(ex[1:11]):
            c = math.cos(e[2])
            for pid in sorted({q[1] & 0xFF for q in read_clump(items[e[0]])[2]}):
                lo, hi = sorted(((-6000 - e[1][0]) * c, (2480 - e[1][0]) * c))
                drift += "drift   = %x %.2f %.0f %.0f\n" % (pid + 0x100 * (n + 2), 0.75 * c, lo, hi)
    open(os.path.join(mod, "arenas", x.lower() + ".ini"), "w").write(
        "[arena]\nname    = %s\nfile    = art/%s.ssf\nmodule  = %s.mko\nimage   = %s.png\nmusic   = %s\n%s%s%s" % (
            title.upper(), stem, stem, x.lower(), ARENAS[x.lower()][1], drift, bank_lines, actor_lines))
    if picture and os.path.exists(picture):
        open(os.path.join(mod, "arenas", x.lower() + ".png"), "wb").write(open(picture, "rb").read())


if __name__ == "__main__":
    if sys.argv[1] == "--all":          # <DA folder> <orig/mkd/art> <mods folder> [picture folder]
        for x in ARENAS:
            pic = sys.argv[5:] and os.path.join(sys.argv[5], x + ".png")
            main(sys.argv[2], sys.argv[3], x, os.path.join(sys.argv[4], "da_arenas"), None, pic or None)
    else:
        main(*sys.argv[1:])
