#!/usr/bin/env python3
"""MK: Armageddon's Kreate-a-Fighter library (art/cap.ssf of the user's Xbox disc): sections by name, body
parts, script modules. Read-only here; cap_body.py joins parts into a body.

usage: cap_lib.py <MK: Armageddon Xbox folder> list [section]
       cap_lib.py <folder> funcs <module.mko>
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import add_special   # noqa: E402
import mk7           # noqa: E402
import mkx           # noqa: E402


class Xbe:
    def __init__(self, path):
        self.d = d = open(path, "rb").read()
        base = struct.unpack_from("<I", d, 0x104)[0]
        n, sh = struct.unpack_from("<2I", d, 0x11C)
        self.s = [struct.unpack_from("<9I", d, sh - base + 0x38 * i) for i in range(n)]

    def raw(self, va):
        for s in self.s:
            if s[1] <= va < s[1] + s[4]:
                return s[3] + va - s[1]
        return None

    def cstr(self, va):
        r = self.raw(va)
        return self.d[r:self.d.index(b"\0", r)].decode("latin1") if r else None


class Cap:
    """sections of cap.ssf by the names Armageddon's program gives them"""
    def __init__(self, root):
        self.path = os.path.join(root, "art", "cap.ssf")
        with open(self.path, "rb") as f:
            n = struct.unpack_from("<I", f.read(0x20), 0x10)[0]
            t = f.read(16 * n)
        self.ents = [struct.unpack_from("<4I", t, 16 * i) for i in range(n)]
        x = Xbe(os.path.join(root, "default.xbe"))
        r = x.d.find(struct.pack("<2I", *self.ents[0][:2])) - 4
        self.names = {}
        self.types = {}
        for i, e in enumerate(self.ents):
            rec, off, size = struct.unpack_from("<3I", x.d, r + 12 * i)
            if (off, size) != e[:2]:
                raise ValueError("cap.ssf does not fit this default.xbe (section %d)" % i)
            np, _, ty = struct.unpack_from("<3I", x.d, x.raw(rec))
            self.names[x.cstr(np)] = i
            self.types[x.cstr(np)] = ty

    def sec(self, name):
        o, s = self.ents[self.names[name]][:2]
        with open(self.path, "rb") as f:
            f.seek(o)
            return f.read(s)

    def items(self, name):
        """[(type, item name, bytes)] of an art or animation section"""
        return add_special.sec_items(self.sec(name))

    def module(self, name):
        return mk7.parse(mkx.to_be(self.sec(name)))


def main(a):
    c = Cap(a[0])
    if a[1] == "list" and len(a) < 3:
        for n, i in c.names.items():
            print("%3d %-28s type %d %8d" % (i, n, c.types[n], c.ents[i][1]))
    elif a[1] == "list":
        for k, (t, n, b) in enumerate(c.items(a[2])):
            print("%3d %d %-32s %d" % (k, t, n, len(b)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
