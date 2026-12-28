#!/usr/bin/env python3
"""Fighter tables in Deception's default.xbe (read only).

Master character table 0x3F89E0: 41 x {name ptr, pack descriptor, alt-costume pack, main .mko name}.
Pack descriptor: u32 first record, 0, 0, then 12-byte entries {record ptr, file offset, size} up
to a zero record; record = {name ptr, pack ptr, type} (type 1 .sec, 2 anims .sec, 3 .mko, 4 .ssf).
The first record names the pack's .ssf file.
"""
import os
import struct
import sys

MASTER = 0x3F89E0
N_FIGHTERS = 41


class Xbe:
    def __init__(self, path):
        self.x = open(path, "rb").read()
        x = self.x
        base = struct.unpack_from("<I", x, 0x104)[0]
        nsec, shdr = struct.unpack_from("<2I", x, 0x11C)
        self.secs = []
        for i in range(nsec):
            va, vsz, raw, rsz = struct.unpack_from("<4I", x, shdr - base + 56 * i + 4)
            self.secs.append((va, raw, rsz))

    def off(self, va):
        for sva, raw, rsz in self.secs:
            if sva <= va < sva + rsz:
                return raw + va - sva
        return None

    def u32(self, va):
        o = self.off(va)
        return struct.unpack_from("<I", self.x, o)[0] if o is not None else 0

    def str(self, va):
        o = self.off(va)
        return self.x[o:o + 64].split(b"\0")[0].decode("latin1") if o is not None else ""

    def pack(self, pack):
        """(ssf file name, [(section name, type)]) of a pack descriptor"""
        if not pack:
            return None, []
        first = self.u32(pack)
        ssf = self.str(self.u32(first))
        out = []
        for k in range(64):
            rec = self.u32(pack + 12 + 12 * k)
            if not rec:
                break
            out.append((self.str(self.u32(rec)), self.u32(rec + 8)))
        return ssf, out

    def fighters(self):
        """[{id, name, ssf, sections, alt_ssf, alt_sections, mko}] of the 41 built-in fighters"""
        res = []
        for i in range(N_FIGHTERS):
            nm, p, alt, mko = (self.u32(MASTER + 16 * i + 4 * k) for k in range(4))
            ssf, secs = self.pack(p)
            assf, asecs = self.pack(alt)
            res.append({"id": i, "name": self.str(nm), "ssf": ssf, "sections": secs,
                        "alt_ssf": assf if alt != p else None, "alt_sections": asecs if alt != p else None,
                        "mko": self.str(mko)})
        return res


if __name__ == "__main__":
    for f in Xbe(sys.argv[1]).fighters():
        print(f["id"], f["name"], f["ssf"], f["alt_ssf"], f["mko"], len(f["sections"]), len(f["alt_sections"] or []))
