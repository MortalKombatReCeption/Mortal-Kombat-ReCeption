#!/usr/bin/env python3
"""Pause-menu move lists from MK: Deadly Alliance's movelist_data.ssf, as movelist.py specs.

movelist_data.ssf: top chunk 0 = art, chunks 1.. = one small data module per fighter named
"<x>_movelist" (jax, scorpion, kitana, kunglao, subzero, reptile, raiden, khan, mavado, quanchi,
shangtsung, fatman, blind, cage, frost, limei, drahmin, sonya, f_vamp, kano, cyrax, torch, mokap).
Each record is 4 words {0x10300D0, category, name offset, input offset}; offsets index the module's
string area (base found from the first record). Category 0-2 = fighting style slot, 3 = specials
(MKD uses the same categories and input glyphs, see movelist.py).

usage: mkda_movelist.py <movelist_data.ssf> <x_movelist | list> [out_spec.txt]
Throw / reversal / shove / impale lines (input L) are left out like Deception's style pages;
specials' "a,b,B" becomes "a,b+B" (MKD glyph for "with the button").
"""
import os
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces  # noqa: E402

MARK = 0x10300D0


def modules(path):
    d = open(path, "rb").read()
    out = {}
    for t, c in ces.top_chunks(d)[1:]:
        name = c[0x18:].split(b"\0")[0].decode("latin1")
        out[name] = c
    return out


def entries(c):
    recs = [i for i in range(0, len(c) - 15, 4) if struct.unpack_from("<I", c, i)[0] == MARK]
    if not recs:
        return []
    cat, n, inp = struct.unpack_from("<3I", c, recs[0] + 4)
    # string area: the first record's name is the first move name after "<x>_movelist\0" + padding
    p = 0x18 + len(c[0x18:].split(b"\0")[0]) + 1
    while c[p] == 0xCD:
        p += 1
    base = p - n
    s = lambda o: c[base + o:].split(b"\0")[0].decode("latin1").strip("\xcd")
    out = []
    for i in recs:
        cat, n, inp = struct.unpack_from("<3I", c, i + 4)
        out.append((cat, s(n), s(inp)))
    return out


def spec(c):
    lines = []
    for cat, name, inp in entries(c):
        if inp in ("L", "/+L", ":+L", "R") or name in ("THROW", "REVERSAL", "SHOVE", "IMPALE"):
            continue
        if cat == 3 and "," in inp and "+" not in inp.split(",")[-1]:
            head, last = inp.rsplit(",", 1)
            inp = head + "+" + last
        lines.append("move %d %s = %s" % (cat, " ".join(name.split()).replace(":", "").replace("(", "").upper(), inp))
    return lines


def main():
    path, which = sys.argv[1:3]
    mods = modules(path)
    if which == "list":
        print(" ".join(sorted(mods)))
        return
    lines = spec(mods[which])
    txt = "# %s from MK: Deadly Alliance's movelist_data.ssf (mkda_movelist.py)\n" % which + "\n".join(lines) + "\n"
    if len(sys.argv) > 3:
        open(sys.argv[3], "w").write(txt)
    else:
        sys.stdout.write(txt)


if __name__ == "__main__":
    main()
