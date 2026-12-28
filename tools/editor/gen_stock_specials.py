#!/usr/bin/env python3
"""Build data/stock_specials.json: the specials / fatalities of every fighter id the XBE knows,
from the four attack-button handlers (decompiled into data/attack_handlers.c: FUN_00147f20 X,
FUN_00148410 Y, FUN_001487a0 A, FUN_00148b40 B; each `case <id>: FUN_0008af10(&DAT_<table>)`).

usage: gen_stock_specials.py <default.xbe> [out.json]
Table entries (CLAUDE.md B9): u32 cond, u32 kind|window, u32 function, direction words 0x8000000x,
list end 0xffffffff. kind 0x3000000 = function # of the fighter's main module, 0x2000000 = style
module, 0x1000000 = native (0x147C10 / 0x147CB0 = fatality 1 / 2), 0x4000000 = global module.
"""
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# hara-kiri tables: FUN_0013EEF0 (run every tick while the loser is dizzy) switches on the fighter id
# per button and matches {0x3ffffffd, 0x1000032, 0x147D50 (= fatality-table record 3), directions}
HARAKIRI = {0: ("x", 0x3F6230), 4: ("x", 0x3F6290), 22: ("x", 0x3F644C), 23: ("x", 0x3F646C),
            3: ("y", 0x3F6270), 7: ("y", 0x3F62D0), 10: ("y", 0x3F6210), 11: ("y", 0x3F6330), 14: ("y", 0x3F6370),
            19: ("y", 0x3F63F0), 20: ("y", 0x3F6410), 21: ("y", 0x3F642C), 24: ("y", 0x3F648C),
            5: ("a", 0x3F61F0), 6: ("a", 0x3F62B0), 9: ("a", 0x3F6310), 15: ("a", 0x3F6390), 16: ("a", 0x3F63B0),
            18: ("a", 0x3F63D0), 25: ("a", 0x3F64A8),
            26: ("a", 0x3F64A8),     # young Shujinko: unused in the game, given the adult's input (Unlock NPCs does the same)
            1: ("b", 0x3F6250), 8: ("b", 0x3F62F0), 12: ("b", 0x3F6350), 27: ("b", 0x3F64C8)}
DIRS = {0x80000001: "forward", 0x80000002: "back", 0x80000003: "up", 0x80000004: "down"}


def xbe_reader(path):
    x = open(path, "rb").read()
    base = struct.unpack_from("<I", x, 0x104)[0]
    nsec, shdr = struct.unpack_from("<2I", x, 0x11C)
    secs = []
    for i in range(nsec):
        o = shdr - base + 56 * i
        va, vsz, raw, rsz = struct.unpack_from("<4I", x, o + 4)
        secs.append((va, vsz, raw, rsz))

    def u32(va):
        for sva, vsz, raw, rsz in secs:
            if sva <= va < sva + rsz:
                return struct.unpack_from("<I", x, raw + va - sva)[0]
        return 0
    return u32


def main():
    u32 = xbe_reader(sys.argv[1])
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "data", "stock_specials.json")
    btn, case, res = 0, None, {}
    for line in open(os.path.join(HERE, "data", "attack_handlers.c")):
        if line.startswith("// === FUN_"):
            btn += 1
            case = None
        m = re.match(r"\s*case (0x[0-9a-f]+|\d+):", line)
        if m:
            case = int(m.group(1), 0)
        if re.match(r"\s*default:", line):
            case = None
        m = re.search(r"FUN_0008af10\(&DAT_([0-9a-f]+)\)", line)
        if m and case is not None:
            p = int(m.group(1), 16)
            while u32(p) != 0xFFFFFFFF:
                cond, kind, fn = u32(p), u32(p + 4), u32(p + 8)
                p += 12
                dirs = []
                while u32(p) & 0x80000000 and u32(p) != 0xFFFFFFFF:
                    dirs.append(DIRS.get(u32(p), hex(u32(p))))
                    p += 4
                e = {"button": "xyab"[btn - 1], "cond": cond, "kind": kind >> 24, "window": kind & 0xFFFFFF,
                     "func": fn, "dirs": dirs}
                if fn in (0x147C10, 0x147CB0):
                    e["fatality"] = 1 if fn == 0x147C10 else 2
                elif cond == 0x3FFFFFFD:
                    e["harakiri"] = True
                lst = res.setdefault(str(case), [])
                if e not in lst:
                    lst.append(e)
    for fid, (b, p) in sorted(HARAKIRI.items()):
        cond, kind, fn = u32(p), u32(p + 4), u32(p + 8)
        assert cond == 0x3FFFFFFD and fn == 0x147D50, (fid, hex(p))
        p += 12
        dirs = []
        while u32(p) & 0x80000000 and u32(p) != 0xFFFFFFFF:
            dirs.append(DIRS.get(u32(p), hex(u32(p))))
            p += 4
        res.setdefault(str(fid), []).append({"button": b, "cond": cond, "kind": kind >> 24, "window": kind & 0xFFFFFF,
                                             "func": fn, "dirs": dirs, "harakiri": True})
    json.dump(res, open(out, "w"), indent=0)
    print("%d fighter ids, %d entries -> %s" % (len(res), sum(len(v) for v in res.values()), out))


if __name__ == "__main__":
    main()
