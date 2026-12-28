#!/usr/bin/env python3
"""GameCube <-> Xbox global sound ids.

Both builds index one big sound table (GC `mk_sound_table` 0x80350618, 7180 x 28 bytes, BE
{u32 bank, u32 event, ..., f32 gain @0x10, u8 category @0x14}; Xbox 0x003FDFF0, 7224 x 28 LE, same
fields) whose bank numbers point into a bank table (GC `sbank_data` 0x8034CF94, 136 x 36; Xbox
0x003FC490, 163 x 36; +12 = name). The numbering differs (Xbox has more banks/sounds), so a GC
sound id is mapped to the Xbox id with the same bank NAME and event. Sounds of GameCube-only banks
(c_goro, fighter_goro, c_shao_kahn, ...) have no Xbox id.
"""
import os
import struct

GC_ELF = os.environ.get("MKD_GC_ELF", "mk6gc_release.elf")    # the GameCube disc's executable (set by the importer)
XBE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "orig", "mkd", "default.xbe")


class _Img:
    def __init__(self, path, be):
        self.d = open(path, "rb").read()
        self.e = ">" if be else "<"
        self.secs = []
        if be:   # ELF program sections
            d = self.d
            shoff = struct.unpack_from(">I", d, 0x20)[0]
            ent, num = struct.unpack_from(">HH", d, 0x2E)
            for i in range(num):
                s = struct.unpack_from(">10I", d, shoff + i * ent)
                if s[1] == 1:
                    self.secs.append((s[3], s[5], s[4]))
        else:    # XBE sections
            d = self.d
            base = struct.unpack_from("<I", d, 0x104)[0]
            ns = struct.unpack_from("<I", d, 0x11C)[0]
            sh = struct.unpack_from("<I", d, 0x120)[0] - base
            for i in range(ns):
                fl, va, vs, ro, rs, _ = struct.unpack_from("<6I", d, sh + 56 * i)
                self.secs.append((va, rs, ro))

    def off(self, va):
        for v, n, o in self.secs:
            if v <= va < v + n:
                return o + va - v
        raise KeyError(hex(va))

    def u32(self, va):
        return struct.unpack_from(self.e + "I", self.d, self.off(va))[0]

    def raw(self, va, n):
        o = self.off(va)
        return self.d[o:o + n]

    def str(self, va):
        o = self.off(va)
        return self.d[o:o + 64].split(b"\0")[0].decode("latin1")


def _table(img, tbl, n, banks, nb):
    names = [img.str(img.u32(banks + 36 * b + 12)) for b in range(nb)]
    out = []
    for i in range(n):
        r = img.raw(tbl + 28 * i, 28)
        bank, ev = struct.unpack_from(img.e + "II", r, 0)
        gain = struct.unpack_from(img.e + "f", r, 16)[0]
        cat = r[20] if img.e == "<" else r[20]
        out.append((names[bank] if bank < nb else None, ev, gain, cat))
    return out, names


_cache = {}


def tables():
    """(gc sounds, xbox sounds): lists of (bank name, event, gain, category) by sound id"""
    if not _cache:
        g = _Img(GC_ELF, True)
        x = _Img(XBE, False)
        _cache["gc"] = _table(g, 0x80350618, 7180, 0x8034CF94, 136)[0]
        _cache["xb"] = _table(x, 0x003FDFF0, 0x1C38, 0x003FC490, 163)[0]
    return _cache["gc"], _cache["xb"]


def gc_to_xbox():
    """{gc id: xbox id} for every GC sound whose (bank, event) exists on the Xbox"""
    gc, xb = tables()
    idx = {}
    for i, (b, e, g, c) in enumerate(xb):
        if b is not None:
            idx.setdefault((b, e), i)
    return {i: idx[(b, e)] for i, (b, e, g, c) in enumerate(gc) if (b, e) in idx}


if __name__ == "__main__":
    import sys
    m = gc_to_xbox()
    gc, xb = tables()
    for a in sys.argv[1:]:
        i = int(a, 0)
        print(i, gc[i], "->", m.get(i), xb[m[i]] if i in m else "")
