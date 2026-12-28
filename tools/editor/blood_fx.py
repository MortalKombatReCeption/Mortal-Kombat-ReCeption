"""The game's blood particle effects (blood_fx.mko, in every fighter pack), run outside the game for the editor's
preview. A port of the parts of MK: Deception's particle system the blood effects use.

How the game does it (read from the XBE, Dec 26 2026):
* blood_fx.mko's `*_fx` functions register each effect under a short name (native 1601 = generic effect, 1603 =
  sprite burst) from a data proc:
    generic {name, flags, &texture {NAME, cells, cell rate, ?}, &emitter {x, y, z offset, emitter function #},
             &behaviours [function #...], rate (new particles a tick), life, max particles, 0, 0}
    burst   {name, flags, TEXTURE NAME, &emitter, &size rows, 0, &colour rows, 6 x 0.0, life (ticks), rate, max, 0, 0}
* the emitter function runs once per new particle and fills its registers (spawn instruction lists, 0x251xxx):
    1620 reg a b c        uniform in the box +-(a, b, c) / 2           (K = 2.0 at 0x3810C0)
    1623 reg cx cy cz a b c   centre + box +-(a, b, c) / 2
    1628 reg r            uniform in a sphere of radius r
    1631 dst src cx cy cz lo hi   dst = direction from (cx, cy, cz) to src * uniform(lo, hi)
    1616 reg c r          uniform scalar c +- r / 2;  1633 reg v  constant;  1617 reg r g b a  colour
    1618 / 1634 / 1635    set values;  1625 n  the emitter emits for n ticks;  1626 rate cells ?  flipbook
* each behaviour function runs every tick for the particles in its group (0x256xxx ops + 0x2515C0 triggers):
    1657 a b   a += b          1659 reg x y z  reg += (x, y, z)     1660 reg v  reg += v
    1664 dst src t0 t1 v0 v1   alpha = lerp(v0, v1, (src - t0) / (t1 - t0))
    1665 dst src t n 0 rows    colour from the rows over src in 0..t
    1666 dst src rate cells 0  flipbook cell from src
    1668 pos vel counter k     floor bounce: vy = -vy * k, counter - 1
    1654 pos reg               onto the floor
    1672 reg v  kill when reg > v;     1673 p  kill p % a tick;   1675 reg v  when reg > v: next group
    1676 reg v  when reg < v: next group;   1678 pos floor  below the floor: next group;   1679 pos floor  kill
    1658 / 1671 keep a field (the game double-buffers);  1674 decal count limit (not used here)
  registers: 0x100 position, 0x101 colour, 0x102 size, 0x103 turn, 0x104 flipbook cell, 0x300 velocity,
  0x301 age (ticks), 0x307 bounce counter, 0x309 stamp, 0x500 / 0x202 the floor.
* FUN_0015E400 (blood spray) bits -> effects: 1 bltrsh, 2 bltrlg, 4 bltrin, 8 bdexsw, 0x10 bdexfs, 0x200 bdgpdn,
  0x400 bdgpup; FUN_0015E360 puddle = blpuddle / blpuddle2 on the floor under a bone.
Simulation is per game tick (one animation frame), positions in metres; emitters follow the bone they are on.
"""
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in ("../mkda", "../ssf"):
    _p = os.path.normpath(os.path.join(HERE, _p))
    if _p not in sys.path:
        sys.path.insert(0, _p)

SPRAY_BITS = [(1, "bltrsh"), (2, "bltrlg"), (4, "bltrin"), (8, "bdexsw"), (0x10, "bdexfs"), (0x200, "bdgpdn"),
              (0x400, "bdgpup")]
DECALS = {"blsplat", "blsplat2", "blpuddle", "blpuddle2", "blsmash", "blfoot"}
MAX_TICKS = 1200


def _f(v):
    return struct.unpack("<f", struct.pack("<I", v & 0xFFFFFFFF))[0]


class Effect:
    def __init__(self, name):
        self.name = name
        self.kind = "gen"
        self.tex, self.cells, self.cell_rate = None, 1, 0.0
        self.offset = (0.0, 0.0, 0.0)
        self.emit = []              # [(native, args)]
        self.groups = []            # [[(native, args)]]
        self.rate, self.life, self.maxp = 1.0, 0, 100
        self.sizes, self.colours = [0.1], [(255, 255, 255, 255)]
        self.flat = name in DECALS


class Library:
    """the blood effects + sprites of a fighter pack (bytes of the .ssf)"""

    def __init__(self, pack):
        import ces
        import mko_write
        import add_special
        self.effects = {}
        self.tex_items = {}
        self._rgba = {}
        tops = ces.top_chunks(pack)
        for k, b in tops:
            if b[:4] == b" CES":
                try:
                    for t, n, it in add_special.sec_items(b):
                        if t == 2 and n:
                            self.tex_items.setdefault(n.upper(), it)
                except Exception:
                    pass
                continue
            try:
                m = mko_write.Module(b)
            except Exception:
                continue
            names = [m.name(p[0]) for p in m.procs]
            if "blood_effect" in names:
                self._read(m, names, mko_write)
                break

    # ------------------------------------------------------------------ module
    def _read(self, m, names, mko_write):
        def recs(idx):              # 1-based proc -> [[values]] (typed: str / float / proc # / func #)
            n, b, x, y = m.procs[idx - 1]
            d = m.desc[b:]
            types = list(d[4:4 + d[3]])
            out, w = [], x
            for _ in range(y):
                row = []
                for t in types:
                    v = struct.unpack_from("<I", m.data, 4 * w)[0]
                    w += 1
                    if t == 4:
                        row.append(m.s4c[v - 1:].split(b"\0")[0].decode("latin1") if v else "")
                    elif t in (1, 2):
                        row.append(_f(v) if t == 2 else v)
                    else:
                        row.append(v)
                out.append(row)
            return out

        def code(fidx):
            w = mko_write.function_words(m, fidx)
            out, i = [], 0
            while i < len(w) and w[i]:
                argc = w[i + 1] & 0xFFFF
                out.append((w[i], [w[i + 2 + j] for j in range(argc)]))
                i += 2 + argc
            return out
        procs = {n: i + 1 for i, n in enumerate(names)}
        for pname, pi in procs.items():
            if not (pname.endswith("_effect") or pname.endswith("_effect_long") or pname.endswith("_effect_info")):
                continue
            r = recs(pi)[0]
            if not r or not isinstance(r[0], str) or not r[0]:
                continue
            e = Effect(r[0])
            try:
                if isinstance(r[2], str):           # burst
                    e.kind = "burst"
                    e.tex = r[2].upper()
                    em = recs(r[3])[0]
                    e.sizes = [row[0] for row in recs(r[4])] if r[4] else [0.1]
                    e.colours = [tuple(row) for row in recs(r[6])] if r[6] else [(255, 255, 255, 255)]
                    e.life, e.rate, e.maxp = r[13], r[14], int(r[15])
                else:
                    tx = recs(r[2])[0]
                    e.tex, e.cells, e.cell_rate = tx[0].upper(), int(tx[1]), float(tx[2])
                    em = recs(r[3])[0]
                    e.groups = [code(row[0]) for row in recs(r[4])]
                    e.rate, e.life, e.maxp = r[5], r[6], int(r[7])
                e.offset = tuple(em[:3])
                e.emit = code(em[3])
                for nat, a in e.emit:
                    if nat == 1626:
                        e.cell_rate, e.cells = _f(a[0]), int(a[1])
            except Exception:
                continue
            e.colour_rows = {}                      # colour tables named by 1665 (proc #)
            for g in e.groups:
                for nat, a in g:
                    if nat == 1665 and len(a) > 5:
                        try:
                            e.colour_rows[a[5]] = [tuple(x) for x in recs(a[5])]
                        except Exception:
                            pass
            self.effects[e.name] = e

    def rgba(self, name):
        """(w, h, bytes) of a sprite, or None"""
        if name not in self._rgba:
            it = self.tex_items.get((name or "").upper())
            r = None
            if it is not None:
                try:
                    import mkd_geo
                    r = mkd_geo.texture_rgba(it)
                except Exception:
                    r = None
            self._rgba[name] = r
        return self._rgba[name]


# ---------------------------------------------------------------------- one running effect
class Instance:
    def __init__(self, eff, rng, start, anchor, floor=0.0):
        """anchor(tick) -> 4x4 row-vector matrix of the bone (world), or a fixed matrix"""
        self.e, self.rng, self.start, self.anchor, self.floor = eff, rng, start, anchor, floor
        self.emit_left = None
        for nat, a in eff.emit:
            if nat == 1625:
                self.emit_left = int(round(_f(a[0])))
        n0 = 0
        self.pos = np.zeros((n0, 3))
        self.vel = np.zeros((n0, 3))
        self.col = np.zeros((n0, 4))
        self.size = np.zeros(n0)
        self.rot = np.zeros(n0)
        self.cell = np.zeros(n0)
        self.age = np.zeros(n0)
        self.cnt = np.zeros(n0)
        self.grp = np.zeros(n0, np.int32)
        self.acc = 0.0

    def _spawn(self, t):
        e, rng = self.e, self.rng
        if self.emit_left is not None:
            if self.emit_left <= 0:
                return
            self.emit_left -= 1
        self.acc += float(e.rate)
        n = int(self.acc)
        self.acc -= n
        n = min(n, max(0, e.maxp - len(self.age)))
        if n <= 0:
            return
        pos = np.zeros((n, 3))
        vel = np.zeros((n, 3))
        col = np.full((n, 4), 255.0)
        size = np.full(n, float(e.sizes[0]) if e.kind == "burst" else 0.1)
        rot = np.zeros(n)
        cell = np.zeros(n)
        cnt = np.zeros(n)
        if e.kind == "burst":
            col[:] = e.colours[0]
        regs = {0x100: pos, 0x300: vel}

        def box(c, r):
            return np.array(c) + (rng.random((n, 3)) - 0.5) * np.array(r)
        for nat, a in e.emit:
            fa = [_f(x) for x in a]
            reg = a[0] if a else 0
            if nat == 1620 and reg in regs:
                regs[reg][:] = box((0, 0, 0), fa[1:4])
            elif nat == 1623 and reg in regs:
                regs[reg][:] = box(fa[1:4], fa[4:7])
            elif nat == 1628 and reg in regs:
                d = rng.normal(size=(n, 3))
                d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
                regs[reg][:] = d * (rng.random((n, 1)) ** (1 / 3.0)) * fa[1]
            elif nat == 1631 and reg in regs and a[1] in regs:
                d = regs[a[1]] - np.array(fa[2:5])
                ln = np.linalg.norm(d, axis=1, keepdims=True)
                rnd = rng.normal(size=(n, 3))
                d = np.where(ln > 1e-6, d / np.maximum(ln, 1e-9), rnd / np.linalg.norm(rnd, axis=1, keepdims=True))
                regs[reg][:] = d * (fa[5] + rng.random((n, 1)) * (fa[6] - fa[5]))
            elif nat in (1616, 1633):
                v = (fa[1] + (rng.random(n) - 0.5) * fa[2]) if nat == 1616 else np.full(n, fa[1])
                if reg == 0x102:
                    size = v
                elif reg == 0x103:
                    rot = v
            elif nat == 1617 and reg == 0x101:
                col[:] = a[1:5]
            elif nat == 1634 and reg == 0x307:
                cnt[:] = a[1]
        M = self.anchor(t)
        R = M[:3, :3]
        pos = (pos + np.array(self.e.offset)) @ R + M[3, :3]
        vel = vel @ R
        if e.flat:                                  # decals lie on the floor under the emitter
            pos[:, 1] = self.floor + 0.005
        self.pos = np.concatenate([self.pos, pos])
        self.vel = np.concatenate([self.vel, vel])
        self.col = np.concatenate([self.col, col])
        self.size = np.concatenate([self.size, size])
        self.rot = np.concatenate([self.rot, rot])
        self.cell = np.concatenate([self.cell, cell])
        self.age = np.concatenate([self.age, np.zeros(n)])
        self.cnt = np.concatenate([self.cnt, cnt])
        self.grp = np.concatenate([self.grp, np.zeros(n, np.int32)])

    def _keep(self, alive):
        for k in ("pos", "vel", "col", "size", "rot", "cell", "age", "cnt", "grp"):
            setattr(self, k, getattr(self, k)[alive])

    def step(self, t):
        """one game tick (t = ticks since the start of the clip)"""
        e = self.e
        if len(self.age):
            self.age += 1
            if e.kind == "burst":
                self.pos += self.vel
                life = max(1.0, float(e.life))
                f = np.clip(self.age / life, 0, 1)
                self.size = _rows(e.sizes, f)
                self.col = _rows(e.colours, f, 4)
                if e.cells > 1 and e.cell_rate:
                    self.cell = np.floor(self.age * e.cell_rate) % e.cells
                self._keep(self.age <= life)
            else:
                self._behave()
        self._spawn(t)

    def _behave(self):
        e, rng = self.e, self.rng
        kill = np.zeros(len(self.age), bool)
        move = np.zeros(len(self.age), bool)
        fl = self.floor
        for g, ops in enumerate(e.groups):
            m = (self.grp == g) & ~kill
            if not m.any():
                continue
            for nat, a in ops:
                fa = [_f(x) for x in a]
                reg = a[0] if a else 0
                if nat == 1657 and reg == 0x100 and a[1] == 0x300:
                    self.pos[m] += self.vel[m]
                elif nat == 1659:
                    v = np.array(fa[1:4])
                    if reg == 0x300:
                        self.vel[m] += v
                    elif reg == 0x100:
                        self.pos[m] += v
                elif nat == 1660:
                    if reg == 0x102:
                        self.size[m] = np.maximum(self.size[m] + fa[1], 0)
                    elif reg == 0x103:
                        self.rot[m] += fa[1]
                elif nat == 1664 and reg == 0x101:
                    t0, t1 = fa[2], fa[3]
                    f = np.clip((self.age[m] - t0) / max(t1 - t0, 1e-6), 0, 1)
                    self.col[m, 3] = a[4] + (a[5] - a[4]) * f
                elif nat == 1665 and reg == 0x101:
                    rows = e.colour_rows.get(a[5]) or [(255, 255, 255, 255)]
                    f = np.clip(self.age[m] / max(fa[2], 1e-6), 0, 1)
                    self.col[m] = _rows(rows, f, 4)
                elif nat == 1666 and reg == 0x104:
                    self.cell[m] = np.floor(self.age[m] / max(fa[2], 1e-6)) % max(1, a[3])
                elif nat == 1668:
                    below = m & (self.pos[:, 1] < fl)
                    self.pos[below, 1] = fl
                    self.vel[below, 1] = -self.vel[below, 1] * fa[3]
                    self.vel[below, 0] *= 0.7
                    self.vel[below, 2] *= 0.7
                    self.cnt[below] -= 1
                elif nat == 1654:
                    self.pos[m, 1] = fl + 0.005
                elif nat == 1655 and reg == 0x301:
                    self.age[m] = fa[1]
                elif nat == 1672 and reg == 0x301:
                    kill |= m & (self.age > fa[1])
                elif nat == 1673:
                    kill |= m & (rng.random(len(self.age)) * 100 < fa[0])
                elif nat == 1675 and reg == 0x301:
                    hit = m & (self.age > fa[1])
                    self.age[hit] = fa[1]
                    move |= hit
                elif nat == 1676:
                    src = self.cnt if reg == 0x307 else self.age
                    move |= m & (src < fa[1])
                elif nat in (1678, 1679) and reg == 0x100:
                    hit = m & (self.pos[:, 1] < fl)
                    self.pos[hit, 1] = fl
                    if nat == 1678:
                        move |= hit
                    else:
                        kill |= hit
        self.grp[move] += 1
        kill |= self.grp >= max(1, len(e.groups))
        self._keep(~kill)


def _rows(rows, f, width=1):
    """lerp over the rows of a size / colour table, f in 0..1"""
    tab = np.array(rows, float).reshape(len(rows), -1)
    if len(tab) == 1:
        out = np.repeat(tab, len(f), 0)
    else:
        x = f * (len(tab) - 1)
        i = np.minimum(x.astype(int), len(tab) - 2)
        w = (x - i)[:, None]
        out = tab[i] * (1 - w) + tab[i + 1] * w
    return out[:, 0] if width == 1 else out


# ---------------------------------------------------------------------- a whole timeline
class Timeline:
    """effects started at frames, stepped one tick per frame; scrubbing back replays from the start"""

    def __init__(self, lib, starts, seed=7):
        """starts = [(frame, effect name, anchor function, floor)]"""
        self.lib = lib
        self.starts = sorted([s for s in starts if s[1] in lib.effects], key=lambda s: s[0])
        self.seed = seed
        self.reset()

    def reset(self):
        self.t = -1
        self.live = []
        self.rng = np.random.default_rng(self.seed)
        self.next = 0

    def at(self, frame):
        frame = int(min(frame, MAX_TICKS))
        if frame < self.t:
            self.reset()
        while self.t < frame:
            self.t += 1
            while self.next < len(self.starts) and self.starts[self.next][0] <= self.t:
                fr, name, anchor, floor = self.starts[self.next]
                self.live.append(Instance(self.lib.effects[name], self.rng, fr, anchor, floor))
                self.next += 1
            for inst in self.live:
                inst.step(self.t)
        return self.live
