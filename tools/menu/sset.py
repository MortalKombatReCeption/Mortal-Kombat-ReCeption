#!/usr/bin/env python3
"""Reader for Deception's (and Armageddon's) menu screens: the SCREEN item of a scr_*.sec section ('SSET').

SSET: u32 magic, version, off actions table, size, nscreens, name offsets[]; then per screen an 'SXBX' block with offsets
relative to its own start: +0xC root node, +0x10 event table, +0x14 string table {n, offsets[]} (STRINGS/IMAGES names).
Node: tag ('OBJ ', 'GROP', 'POLY', 'TEXT', ...), 0, run-time, type, +0x10 event list, +0x14 transform (20 f32:
4 x ?, scale, position...), +0x18 children {n, offsets[]}, +0x1C control {class, data}.

usage: sset.py <SCREEN bytes file> <screen no> [text filter]
"""
import struct
import sys


class Screen:
    def __init__(self, b):
        self.b = b
        assert b[:4] == b"XBXS", b[:4]
        self.root, self.ev, self.st = struct.unpack_from("<3I", b, 0xC)
        n = self.u(self.st)
        self.strs = [self.cstr(self.u(self.st + 4 + 4 * i)) for i in range(n)]

    def u(self, o, n=None):
        return struct.unpack_from("<I", self.b, o)[0] if n is None else struct.unpack_from("<%dI" % n, self.b, o)

    def f(self, o, n):
        return struct.unpack_from("<%df" % n, self.b, o)

    def cstr(self, o):
        return self.b[o:self.b.index(b"\0", o)].decode("latin1") if o else ""

    def tag(self, o):
        return self.b[o:o + 4][::-1].decode("latin1")

    def children(self, o):
        c = self.u(o + 0x18)
        return list(self.u(c + 4, self.u(c))) if c and self.u(c) else []

    def props(self, p):
        """property list {n, offsets[]} -> [(offset, type, value, extra word)]; type 4 / 7 = string, 5 / 6 = offset"""
        return [(q,) + tuple(self.u(q, 3)) for q in self.u(p + 4, self.u(p))] if p and self.u(p) else []

    def events(self, o):
        """[(offset, event id, enabled, [(target, action, w, props)])]"""
        e = self.u(o + 0x10)
        out = []
        for k in self.u(e + 4, self.u(e)) if e and self.u(e) else []:
            i, n, en = self.u(k, 3)
            out.append((k, i, en, [self.u(k + 12 + 16 * j, 3) + (self.props(self.u(k + 24 + 16 * j)),) for j in range(n)]))
        return out

    def show_events(self, o):
        for k, i, en, acts in self.events(o):
            print("   ev %x (%d) at %x enabled %x" % (i, i, k, en))
            for t, a, w, pr in acts:
                v = ["%d:%s%s" % (ty, repr(self.strs[x]) if ty in (4, 7) and x < len(self.strs) else "%g" % struct.unpack("<f", struct.pack("<I", x))[0]
                                   if 0x3a000000 < x < 0x47000000 or x >> 28 in (11, 12) else "%x" % x, "" if e in (0, 0xFFFFFFFF) else "/%x" % e) for q, ty, x, e in pr]
                print("      -> target %x action %x (%d) w%x  %s" % (t, a, a, w, v))


def screens(d):
    assert d[:4] == b"TESS"
    n = struct.unpack_from("<I", d, 0x10)[0]
    t = struct.unpack_from("<I", d, 8)[0]
    nm = struct.unpack_from("<%dI" % n, d, 0x14)
    of = list(struct.unpack_from("<%dI" % n, d, t))
    out = []
    for i in range(n):
        name = d[nm[i]:d.index(b"\0", nm[i])].decode()
        e = min([x for x in of if x > of[i]] + [len(d)]) if of[i] else 0
        out.append((name, of[i], d[of[i]:e] if of[i] else None))
    return out


def show(s, o=None, d=0, flt=None):
    o = s.root if o is None else o
    t = s.tag(o)
    line = "%s%06x %s type %d" % ("  " * d, o, t, s.u(o + 12))
    if t == "TEXT":
        w = s.u(o, 12)
        g = lambda i: s.strs[i] if i < len(s.strs) else i
        line += " %r font %r %s" % (g(w[4]), g(w[5]), ["%x" % x for x in w[6:]])
    elif t == "POLY":
        i = s.u(o + 0x70)
        line += " %r xy %s col %x" % (s.strs[i] if i < len(s.strs) else i, ["%g" % x for x in s.f(o + 0x10, 12) if x], s.u(o + 0x40))
    elif t in ("OBJ ", "GROP"):
        x = s.u(o + 0x14)
        if x:
            line += " xf " + " ".join("%g" % v for v in s.f(x, 20))
        c = s.u(o + 0x1C)
        if c:
            line += " ctl %s" % ([("%x" % v) for v in s.u(c, 2)])
        if s.u(o + 0x10):
            line += " ev@%x n%d" % (s.u(o + 0x10), s.u(s.u(o + 0x10)))
    print(line[:300])
    if t in ("OBJ ", "GROP"):
        for k in s.children(o):
            show(s, k, d + 1, flt)


if __name__ == "__main__":
    d = open(sys.argv[1], "rb").read()
    S = screens(d)
    name, off, b = S[int(sys.argv[2])]
    print(name, hex(off), len(b))
    show(Screen(b))
