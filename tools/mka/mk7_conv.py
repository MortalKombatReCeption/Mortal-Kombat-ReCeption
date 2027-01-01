#!/usr/bin/env python3
"""MK: Armageddon (Xbox) script functions -> MK: Deception script functions.

Both games run the same script machine; Armageddon's compiler output differs only in details:
  core ops 0xFF0000xx: 0x0A-0x0F have three operands (dst, a, b) instead of two, 0x12 also indexes and loads,
  0x14 copies from a data proc instead of inline words, 0x17 loads a string. Natives are numbered by package
  (mk7x_*.json, mk7x_manual.py).
Conv(a, m, env) converts functions and data procs of the parsed Armageddon module `a` (mk7.parse) into the
Deception module `m` (mko_write.Module) on demand: func(k) / proc(k) return the new 1-based numbers and pull in
everything they name. `env` answers what depends on the fighter: anim(id, frames=False), rx(row), sound(id).
Instructions are converted one by one and laid out again, so run-time patches (op 1) and jumps are recomputed."""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import add_special    # noqa: E402
import mk7            # noqa: E402
import mk7x_manual    # noqa: E402
import voice_map     # noqa: E402

# arena scripts: a left-out / dropped native still sets r0 = 0 (scripts store its result; a stale r0 was stored as
# an object pointer)
ZERO_LEFT_OUT = False
NAT = {int(k, 16): v for k, v in json.load(open(os.path.join(HERE, "mk7x_learned.json"))).items() if k[0] == "0"}
NAT.update({int(k, 16): v for k, v in json.load(open(os.path.join(HERE, "mk7x_natives.json"))).items()})
NAT.update(mk7x_manual.MAP)
NAMES = json.load(open(os.path.join(HERE, "mkd_native_names.json")))
KINDS = dict(add_special.ARG_KINDS)
KINDS.update({(2, 0): "func", (3, 0): "func", (162, 0): "snd", (163, 0): "snd", (991, 0): "snd", (1245, 1): "snd", (171, 0): "snd",
              (1145, 0): "snd", (1253, 0): "snd", (202, 0): "rx", (203, 0): "rx", (71, 2): "rx", (239, 4): "rx",
              (36, 0): "anim", (32, 0): "anim", (27, 0): "anim", (28, 0): "anim", (29, 0): "anim", (1231, 0): "rx", (1157, 2): "rx",
              (1156, 3): "rx", (1107, 2): "rx", (1108, 3): "rx", (109, 0): "anim", (110, 1): "anim", (1236, 0): "func", (1220, 2): "", (1600, 1): "str",
              (1601, 1): "str", (1230, 2): "str", (1297, 0): "str", (1600, 0): "", (1235, 0): "func",
              (176, 0): "voice", (694, 1): "voice", (1433, 0): "voice"})     # fighter voice numbers (voice_map.py)
KINDS.update(mk7x_manual.KINDS)
TMP, TMP2 = 0x4E, 0x4F          # registers neither game's scripts use
ZERO = 0xE                      # Armageddon's always-zero register
CORE = 0xFF000000
f2w = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]
w2f = lambda x: struct.unpack("<f", struct.pack("<I", x))[0]


def enc(nat, *args):
    return [nat, 0x00010000 | len(args)] + [f2w(a) if isinstance(a, float) else a & 0xFFFFFFFF for a in args]


def instructions(m, f):
    """like mk7.ins, but goes on after a return (a zero word) in the middle of a function"""
    c, w, out = m["code"], f["off"], []
    e = min(w + f["size"] // 4, len(c) // 4)
    while w < e:
        n = struct.unpack_from(">I", c, 4 * w)[0]
        if n == 0:
            out.append((w, 0, 0, []))
            w += 1
            continue
        a = struct.unpack_from(">I", c, 4 * w + 4)[0]
        k = a & 0xFFFF
        out.append((w, n, a >> 16, list(struct.unpack_from(">%dI" % k, c, 4 * w + 8))))
        w += 2 + k
    while len(out) > 1 and out[-1][1] == 0 and out[-2][1] == 0:
        out.pop()
    return out


class Conv:
    def __init__(self, a, m, env, log=print, rename=None):
        self.a, self.m, self.env, self.log = a, m, env, log
        self.F, self.P = {}, {}
        self.rename = rename or (lambda s: s)
        self.fidx = {f["name"]: i + 1 for i, f in enumerate(a["funcs"])}
        self.pidx = {p["name"]: i + 1 for i, p in enumerate(a["procs"])}
        self.override = {}       # function name -> callable(conv) returning code words (hand-written version)
        self.where = ""

    def warn(self, t):
        self.log("  [conv] %s: %s" % (self.where, t))

    # -------------------------------------------------- names
    def string(self, off):
        s = self.a["s4c"][off:].split(b"\0")[0]
        if s == b"hero_proj_trail":        # Taven and Daegon start the other name and never stopped it
            s = b"kobra_proj_trail"
        return add_special.add_string(self.m, self.rename(s.decode("latin1")).encode("latin1")) if s else 0

    def ref(self, r):
        return self.proc(r & 0x7FFFFFFF) if r & 0x80000000 else self.string(r)

    # -------------------------------------------------- data
    def rows(self, k):
        p = self.a["procs"][k - 1]
        d = p["desc"] - 1
        nf = self.a["desc"][d + 4]
        ty = list(self.a["desc"][d + 5:d + 5 + nf])
        if not p["count"]:                       # an import (data of another module): no rows here
            return p, ty, []
        w = struct.unpack_from(">%dI" % (nf * p["count"]), self.a["data"], 4 * p["idx"])
        return p, ty, [list(w[nf * i:nf * i + nf]) for i in range(p["count"])]

    def value(self, t, v, refs):
        if t == 4:
            return self.string(refs[v - 1]) if v else 0
        if t == 3:
            return self.func(v) if v and v != 0xFFFFFFFF else v
        if t == 0x85:
            return self.ref(refs[v & 0xFFFF]) if v & 0x80000000 else 0
        return v

    def proc(self, k):
        if k in self.P:
            return self.P[k]
        p, ty, rows = self.rows(k)
        hand = self.env.proc(self, k, p, ty, rows)
        if hand is not None:
            self.P[k] = hand
            return hand
        if "attributes" in p["name"]:
            n = self.attributes(p["name"], rows[0])
        else:
            out = [self.value(t, v, p["refs"]) for r in rows for t, v in zip(ty, r)]
            ty6 = [0 if t in (0x80, 0x88) else 0x85 if t == 0x85 else t for t in ty]
            desc = bytes([3, 0, 0, len(ty6)] + ty6)
            desc += bytes(-len(desc) % 4)
            n = self.m.add_proc(self.rename(p["name"]), desc, struct.pack("<%dI" % len(out), *out), len(rows))
        self.P[k] = n
        return n

    HEIGHT = {0: 0, 1: 1, 2: 4, 4: 6}            # attributes field 12

    def attr_row(self, r):
        return r[:12] + [self.HEIGHT.get(r[12], 0), 0x20000002, 0, 1]

    def attributes(self, name, r):
        d = self.env.attr_desc
        at = self.attr_row(r)
        return self.m.add_proc(name, d, struct.pack("<16I", *at), 1)

    # -------------------------------------------------- code
    def func(self, k):
        if isinstance(k, str):
            k = self.fidx[k]
        if k in self.F:
            return self.F[k]
        f = self.a["funcs"][k - 1]
        self.m.funcs.append([self.m.add_name(self.rename(f["name"])), 0, 0])
        n = self.F[k] = len(self.m.funcs)
        was, self.where, keep = self.where, f["name"], (getattr(self, "refs", None), getattr(self, "I", None))
        ov = self.override.get(f["name"])
        words = ov(self) if ov else self.code(f)
        if f["attr"]:
            self.m.funcs[n - 1][2] = self.proc(f["attr"])
        self.where, (self.refs, self.I) = was, keep
        self.m.funcs[n - 1][1] = len(self.m.code) // 4
        self.m.code += struct.pack("<%dI" % len(words), *words)
        return n

    def code(self, f):
        I = instructions(self.a, f)
        start = [w for w, n, h, a in I]
        endw = f["off"] + f["size"] // 4
        at = {w: i for i, w in enumerate(start)}
        at[endw] = len(I)
        self.refs = f["refs"]
        self.I = I
        out = []                                 # [old index, words, {old arg: new arg}, fixup]
        for i, (w, n, h, a) in enumerate(I):
            e = w + (2 + len(a) if n else 1)
            for it in self.one(i, n & 0xFF if n >= CORE else n, list(a), e):
                out.append([i] + it)
        pos, first, main = 0, {}, {}
        for q, (i, words, amap, fix) in enumerate(out):
            first.setdefault(i, pos)
            if amap is not None:
                main[i] = (pos, amap)
            pos += len(words)
        nxt = pos
        for i in range(len(I), -1, -1):          # dropped instructions: their label is the next one
            nxt = first.setdefault(i, nxt)
        drop = set()
        for q, (i, words, amap, fix) in enumerate(out):
            if fix and fix[0] == "patch":
                t = fix[1]
                j = max((x for x in range(len(I)) if start[x] <= t), default=None)
                k = t - start[j] - 2
                if j not in main or k not in main[j][1]:
                    drop.add(q)
                else:
                    out[q].append((j, main[j][1][k]))
            elif fix and fix[0] == "jump" and fix[1] not in at:
                self.warn("jump into an instruction")
        if drop:                                 # lay out again without the patches of dropped arguments
            for q in sorted(drop):
                out[q][1] = []
            pos, first, main = 0, {}, {}
            for q, it in enumerate(out):
                first.setdefault(it[0], pos)
                if it[2] is not None:
                    main[it[0]] = (pos, it[2])
                pos += len(it[1])
            nxt = pos
            for i in range(len(I), -1, -1):
                nxt = first.setdefault(i, nxt)
        pos, words = 0, []
        for q, it in enumerate(out):
            w = it[1]
            pos += len(w)
            if w and it[3]:
                if it[3][0] == "patch":
                    j, k = it[4]
                    w[3] = main[j][0] + 2 + k - pos
                elif it[3][0] == "jump":
                    w[2] = (first[at.get(it[3][1], len(I))] - pos) & 0xFFFFFFFF
            words += w
        return words + [0]

    def arg(self, nat, i, v):
        """native argument"""
        kind = KINDS.get((nat, i))
        if v == 0xDEADBEEF:
            return v
        if v >> 16 == 0x8000:
            k = v & 0xFFFF
            if k < len(self.refs):
                return self.ref(self.refs[k])
            self.warn("native %d argument %d: reference %d" % (nat, i, k))
            return 0
        if kind == "str":
            return self.string(self.refs[v - 1]) if 0 < v <= len(self.refs) else 0
        if kind == "func":
            return self.func(v) if 0 < v <= len(self.a["funcs"]) else v
        if kind == "anim":
            return self.env.anim(self, v)
        if kind == "rx":
            return self.env.rx(self, v)
        if kind == "snd":
            return self.env.sound(self, v)
        if kind == "voice":
            return voice_map.mka_to_mkd(v) if v < 78 else v
        if kind and hasattr(self.env, "kind_" + kind):        # converter-specific kinds (arena reaction rows)
            return getattr(self.env, "kind_" + kind)(self, v)
        return v

    def one(self, i, n, a, e):
        """one Armageddon instruction -> [[words, {old arg: new arg}, fixup]]"""
        C = lambda op, *x: [enc(CORE | op, *x), None, None]
        same = lambda op, x: [enc(CORE | op, *x), {k: k for k in range(len(x))}, None]
        if n == 0:
            return [[[0], None, None]]
        if n == 1:
            r = [[enc(CORE | 1, TMP if a[0] == ZERO else a[0], 0), {}, ("patch", e + a[1])]]
            return [C(2, TMP, 0)] + r if a[0] == ZERO else r
        if n in (3, 5) and a[1] == ZERO:
            # Deception has no always-zero register (Jarek's ball bounce never ended)
            return [C(2, a[0], 0)] if n == 3 else [C(2, TMP, 0), C(5, a[0], TMP)]
        if 0x0A <= n <= 0x0F and ZERO in (a[1], a[2]):
            b = [TMP if k in (1, 2) and x == ZERO else x for k, x in enumerate(a)]
            return [C(2, TMP, 0)] + self.one(i, n, b, e)
        if n in (0x10, 0x11):
            t = e + (a[0] - (1 << 32) if a[0] >> 31 else a[0])
            return [[enc(CORE | n, 0), {}, ("jump", t)]]
        if 0x0A <= n <= 0x0F:
            d, x, y, op = a
            r = []
            if d == y and d != x:
                r.append(C(3, TMP2, y))
                y = TMP2
            if d != x:
                r.append(C(3, d, x))
            return r + [C(n, d, y, op)]
        if n in (7, 8):
            if a[2] == ZERO:
                a[4] = 0
            return self.env.load(self, i, n, a) or [same(n, a)]
        if n == 0x12:
            return self.data(a)
        if n == 0x13:
            return [[enc(CORE | 0x13, self.func(a[0]), *a[1:]), {k: k for k in range(len(a))}, None]]
        if n == 0x14:
            r = self.refs[a[2] & 0xFFFF]
            p, ty, rows = self.rows(r & 0x7FFFFFFF)
            flat = [v for q in rows for v in q]
            if "attributes" in p["name"]:
                return [C(0x14, a[0], 16, *self.attr_row(rows[0]))]
            nw = a[1] // 4
            if any(t in (3, 4, 0x85) and v for q in rows for t, v in zip(ty, q)):
                self.warn("copy of %s holds references" % p["name"])
            return [C(0x14, a[0], nw, *flat[:nw])]
        if n == 0x17:
            k = a[1]
            return [C(2, a[0], self.string(self.refs[k - 1]) if 0 < k <= len(self.refs) else 0)]
        if n < 0x18:
            if n == 2 and a[1] >> 16 == 0x8000:
                self.warn("LI of a reference %x" % a[1])
            return [same(n, a)]
        sp = mk7x_manual.SPECIAL.get(n)
        if sp:
            return sp(self, i, a)
        v = NAT.get(n)
        if v is None:
            self.warn("native %x(%s) unknown, left out" % (n, ", ".join(mk7.fa(x) for x in a)))
            return [C(2, 0, 0)] if ZERO_LEFT_OUT else []
        if v == "drop":
            return [C(2, 0, 0)] if ZERO_LEFT_OUT else []
        if isinstance(v, tuple) and v[0] == "const":
            return [C(2, 0, v[1])]
        if isinstance(v, tuple) and v[0] == "host":
            return [[enc(52, v[1], *[self.arg(-v[1], k, x) for k, x in enumerate(a)]),
                     {k: k + 1 for k in range(len(a))}, None]]
        return [[enc(v, *[self.arg(v, k, x) for k, x in enumerate(a)]), {k: k for k in range(len(a))}, None]]

    def data(self, a):
        """op 0x12 (dst, ref, index register, offset, scale, load)"""
        C = lambda op, *x: [enc(CORE | op, *x), None, None]
        dst, r, ix, off, sc, load = a
        r = self.refs[r & 0xFFFF]
        if not r & 0x80000000:
            return [C(2, dst, self.string(r))]
        k = r & 0x7FFFFFFF
        if ix == ZERO:
            sc = 0
        if load:
            p, ty, rows = self.rows(k)
            t = ty[(off // 4) % len(ty)]
            if t == 4:
                if sc:
                    self.warn("indexed string in %s" % p["name"])
                v = [x for q in rows for x in q][off // 4]
                return [C(2, dst, self.string(p["refs"][v - 1]) if v else 0)]
        p6 = self.proc(k)
        gi = getattr(self.env, "game_info", None)       # arenas: Armageddon's g_game_info, refreshed by host op 0x220
        if gi and p6 == gi and getattr(self.env, "main", self) is self:      # its own module only (not the effects one)
            reg = TMP if (load or sc or off) else dst
            r = [C(0x12, reg, p6), [enc(52, 0x220, reg), None, None]]
            if load:
                return r + [C(7, dst, TMP, ix if sc else 0, off, sc, 4)]
            if sc or off:
                return r + [C(8, dst, TMP, ix if sc else 0, off, sc)]
            return r
        if load:
            return [C(0x12, TMP, p6), C(7, dst, TMP, ix if sc else 0, off, sc, 4)]
        if sc or off:
            return [C(0x12, TMP, p6), C(8, dst, TMP, ix if sc else 0, off, sc)]
        return [C(0x12, dst, p6)]
