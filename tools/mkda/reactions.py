#!/usr/bin/env python3
"""Hit reactions: MKDA reaction number -> Deception reaction number, and translation of MKDA
reaction scripts that Deception removed.

A hit (MKDA n138/n139/n140 arg 4, MKD n71 arg 2 / n239 arg 4) names a row of the reaction table
(MKDA 0x2453B0, MKD 0x3A30A0; 5 u32: kind, function, height class, class, flags). The two tables are
NOT the same: rows below 0x40 mostly agree, 0x46-0x77 were reordered, and 0x78.. moved up by 0x28.
Rows of removed reactions are placeholders in MKD (0x10F870, a process that does nothing forever:
the victim freezes), so an MKDA number must never be passed through unchecked.
Sources: function names (both games' misc_anims_list.ssf chunk 0) and Midway's own conversions
of the 11 legacy fighters (same function name -> same hit position); the two agree.

MKD kind 3 = function # in the ATTACKER's main module, so a removed reaction can come back as a script
in the imported fighter: translate() + roster.ini `reaction = <row> <function #> <height> <class> <flags>`
puts it into the row it would have had (MKDA row + 0x28).
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]

MAP = {0x1a: 0x1b, 0x46: 0x8d, 0x47: 0x8e, 0x4b: 0x8f, 0x4c: 0x90, 0x4d: 0x91, 0x4e: 0x92,
       0x58: 0x5c, 0x59: 0x44, 0x5a: 0x5d, 0x5b: 0x5e, 0x5c: 0x5f, 0x5d: 0x42, 0x5e: 0x42, 0x5f: 0x5b,
       0x60: 0x45, 0x61: 0x46, 0x62: 0x60, 0x63: 0x5a, 0x64: 0x65, 0x6b: 0x82, 0x6c: 0x83, 0x6d: 0x47,
       0x6e: 0x96, 0x6f: 0x97, 0x71: 0x99, 0x72: 0x84, 0x73: 0x9a, 0x74: 0x9b, 0x75: 0x85, 0x76: 0x48,
       0x77: 0x6b, 0xbf: 0x10, 0xc0: 0xdd, 0xc1: 0xde,
       # removed in MKD, nearest reaction that still exists
       0x57: 0x90,                       # r_impaled_knees -> r_feet2_fallknee
       0x9b: 0x10, 0xb2: 0x2c,           # r_impaled_gut / _face -> low stab / hold face
       0x9c: 0xb9,                       # r_shoved -> r_belly_bump (pushed back)
       0x9d: 0x98, 0x9e: 0x98, 0xa2: 0x98, 0xa3: 0x98, 0xa4: 0x98, 0xa5: 0x98, 0xa8: 0x98,
       0xac: 0x98, 0xae: 0x98,           # throws -> r_throw_generic1
       0xc2: 0x15, 0xc3: 0x44}           # Moloch
SAME = set(range(0x00, 0x0f)) | {0x14, 0x15, 0x16, 0x17, 0x18, 0x19, 0x1e, 0x1f} | set(range(0x20, 0x26)) | \
    {0x28, 0x29, 0x2a, 0x2b, 0x2c, 0x2d, 0x2e, 0x2f} | set(range(0x32, 0x38)) | set(range(0x50, 0x57)) | \
    {0x65, 0x66, 0x67, 0x68, 0x69, 0x6a}
SHIFT = (set(range(0x78, 0x99)) | {0x9f, 0xa0, 0xa1, 0xa6, 0xa7, 0xa9, 0xaa})
# removed rows that a fighter's own module can bring back (see translate): MKDA row -> function name
RESTORABLE = {0x8e: "r_kahn_foot_throw_A", 0x8f: "r_kahn_foot_throw_B", 0xa9: "r_klap_soft"}
DEFAULT = 0x01                           # r_gut2a


def rx(n, log=None, who=""):
    if n in SAME:
        return n
    if n in MAP:
        return MAP[n]
    if n in SHIFT:
        return n + 0x28
    if log:
        log("  %s: MKDA reaction 0x%x has no known counterpart, using 0x%x" % (who, n, DEFAULT))
    return DEFAULT


# reaction-script natives (learned from the reactions both games have; victim-side, so n8 is
# n13 _exit_react here, not the attacker's n12)
REN = {51: 154, 52: 155, 122: 229, 123: 230, 213: 293, 56: 159, 8: 13, 14: 130, 27: 143, 130: 233,
       127: 175, 20: 136, 22: 138, 94: 200, 109: 213, 13: 129, 15: 131, 24: 140, 53: 156, 5: 10, 102: 206, 125: 173, 77: 186, 107: 211}
ANIM = {9: 14, 37: 32}
# Deception starts each reaction with a hit flash by height (746 high, 747 medium, 748 low)
FLASH = {"r_klap_soft": 747, "r_kahn_foot_throw_A": 748, "r_kahn_foot_throw_B": 746, "r_machine_gun_close": 747, "r_machine_gun_far": 747}


def translate(mkda_misc, mkd_misc, names):
    """-> {name: code words incl. the final 0}. Shared reaction anims: MKDA id 0xC8 + slot of
    misc_anims_list chunk 2, MKD id 0x64 + slot of its chunk 2; matched by record name."""
    import ces
    import mka_convert
    import mkda_vm
    S = ces.top_chunks(open(mkda_misc, "rb").read())
    T = ces.top_chunks(open(mkd_misc, "rb").read())
    mm = mkda_vm.parse(S[0][1])
    sa = ces.nested_items(S[2][1])[1]
    ta = {}
    for i, (t, x, b) in enumerate(ces.nested_items(T[2][1])[1]):
        if b[:3] == b"MKA":
            ta.setdefault(mka_convert.name(b).lower(), i)

    def anim(x):
        return 0x64 + ta[mka_convert.name(sa[x - 0xC8][2]).lower()]

    def ins(nat, args):
        return [nat, len(args)] + list(args)

    out = {}
    for n in names:
        code, sync = ins(FLASH.get(n, 747), []), True
        for w, nat, fl, a in mkda_vm.instructions(mm["code"], dict(mm["funcs"])[n]):
            if nat is None:
                break
            if sync and nat in (13, 14, 8, 56) and any(code[i] == 14 for i in (st for st in _starts(code))):
                code += ins(1164, [])    # _reaction_sync_advance after the anim started, as Midway's
                sync = False
            if nat in ANIM:
                code += ins(ANIM[nat], [anim(a[0])] + a[1:])
            elif nat in REN:
                code += ins(REN[nat], a)
            else:
                raise SystemExit("%s: reaction native n%d %s has no rule" % (n, nat, a))
        out[n] = code + [0]
    return out


def _starts(code):
    i = 0
    while i < len(code):
        yield i
        i += 2 + code[i + 1]


def main():
    """reactions.py table : check MAP/SAME/SHIFT against both games' tables is done by the corpus, see CLAUDE.md B15"""
    for n in range(0xC4):
        print("0x%02x -> 0x%02x" % (n, rx(n)))


if __name__ == "__main__":
    main()
