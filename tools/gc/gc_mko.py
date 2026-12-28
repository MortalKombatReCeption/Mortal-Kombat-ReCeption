#!/usr/bin/env python3
"""MK: Deception GameCube -> Xbox script modules (.mko).

The GameCube build uses the same script VM and module layout as the Xbox build, big-endian:
  header 8 x u32, function table (12 B each), proc table (16 B each), names, s4c strings,
  typedescs (bytes), data (u32 words), code (u32 words).
Converting = byte-swap every 32-bit field (names / s4c / typedescs are bytes and stay as they are),
then renumber natives: the GameCube native table (`script_callable_function_table`, 1713 entries,
named in mk6gc_release.elf) has extra GameCube-only natives, so its numbers drift from the Xbox
table's (1700) by 0..14. gc_natives.json holds the GC -> Xbox map learned from every script module
both discs share (instruction-by-instruction alignment of same-named functions) and the GC names.
Native numbers appear in code (each instruction's first word, 1-based, 0xFF0000xx = core ops) and
in data fields whose typedesc type is 6.

usage: gc_mko.py verify <gc art dir> <xbox art dir>     convert every shared module and compare
       gc_mko.py convert <gc.ssf> <section> <out.mko>    one module
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]
import mko          # noqa: E402
import mko_write    # noqa: E402

_N = json.load(open(os.path.join(HERE, "gc_natives.json")))
GC_TO_XBOX = {int(k): v for k, v in _N["gc_to_xbox"].items()}
GC_NAMES = _N["gc_names"]


def gc_name(n):
    return GC_NAMES[n - 1] if 0 < n <= len(GC_NAMES) else "?"


def ssf_sections(path):
    """[(type, bytes)] of a .ssf of either byte order."""
    d = open(path, "rb").read()
    e = ">" if d[:4] == b"SEC " else "<"
    n = struct.unpack_from(e + "I", d, 0x10)[0]
    out = []
    for i in range(n):
        off, sz, z, t = struct.unpack_from(e + "4I", d, 0x20 + 16 * i)
        out.append((t, d[off:off + sz]))
    return out


def is_module(c, e):
    if len(c) < 0x20 or c[:4] in (b"SEC ", b" CES"):
        return False
    h = struct.unpack_from(e + "8I", c, 0)
    return h[0] < 5000 and h[6] < 5000 and sum(h[1:6]) + h[7] <= len(c)


def swap_module(c):
    """byte-swap the 32-bit regions of a big-endian module -> little-endian bytes."""
    nfunc, code, names, s4c, desc, s58, nproc, data = struct.unpack_from(">8I", c, 0)
    out = bytearray(c)

    def sw(a, b):
        for o in range(a, b, 4):
            out[o:o + 4] = c[o:o + 4][::-1]
    sw(0, 0x20)
    p = 0x20
    sw(p, p + 12 * nfunc)
    p += 12 * nfunc
    sw(p, p + 16 * nproc)
    p += 16 * nproc
    p += names + s4c + desc
    sw(p, p + data)
    p += data
    sw(p, p + code)
    return bytes(out)


def fix_movelists(m):
    """GameCube `*_movelist` records are 5 fields {category, name, 0, input, 0}; the Xbox ones are
    6 {category, name, 0, input, input buffer, 0}: the pause-menu builder FUN_00011220 strcpy's
    field 3 into the buffer field 4 points to (a NULL there crashed at 0x11322). Field 4 = the
    same string as field 3 (copying a string onto itself is harmless). The input strings are also
    translated from GameCube to Xbox button letters (B <-> X)."""
    for pi in range(1, len(m.procs) + 1):
        name, doff, widx, cnt = m.procs[pi - 1]
        if not doff or not m.name(name).endswith("_movelist"):
            continue
        nf = m.desc[doff + 3]
        types = bytes(m.desc[doff + 4:doff + 4 + nf])
        if nf != 5 or types[1] != 4 or types[3] != 4:
            continue
        old = struct.unpack_from("<%dI" % (5 * cnt), m.data, 4 * widx)
        for v in sorted({old[5 * r + 3] for r in range(cnt) if old[5 * r + 3]}):
            # input glyphs use the GameCube's button letters: GC B = button 1 = Xbox X and GC X =
            # button 4 = Xbox B (A and Y are the same); Baraka's list ":+B" (GC) = ":+X" (Xbox)
            e = m.s4c.index(b"\0", v - 1)
            m.s4c[v - 1:e] = bytes(m.s4c[v - 1:e]).translate(bytes.maketrans(b"BX", b"XB"))
        new = []
        for r in range(cnt):
            a = old[5 * r:5 * r + 5]
            new += [a[0], a[1], a[2], a[3], a[3], a[4]]
        nd = bytes(m.desc[doff:doff + 3]) + bytes([6, 0, 4, 0, 4, 4, 0])
        nd += b"\0" * ((-len(nd)) % 4)
        q = bytes(m.desc).find(nd)
        if q <= 0:
            m.desc += b"\0" * ((-len(m.desc)) % 4)
            q = len(m.desc)
            m.desc += nd
        m.data[4 * widx:4 * (widx + 5 * cnt)] = struct.pack("<%dI" % len(new), *new)
        delta = len(new) - 5 * cnt
        m.procs[pi - 1][1] = q
        for p in m.procs:
            if p is not m.procs[pi - 1] and p[1] and p[2] > widx:
                p[2] += delta


# GC natives whose argument is a global sound id: {gc native: arg index}
SOUND_ARGS = {162: 0,     # _snd_req(id)
              1145: 0,    # _pan_vol_pitch_snd_req(id, ...)
              1253: 0}    # _set_active_projectile_sound(id)
# player data (*_player_data, 81 fields): bank numbers; style *_data (110 fields): sound ids
PLAYER_BANK_FIELDS = (24, 25, 26, 27, 30, 31)
STYLE_SOUND_FIELDS = (13, 17, 26)


def convert_module(c, unmapped=None, fallback=None, sounds=None):
    """GC module bytes -> Xbox module bytes. Natives without an Xbox counterpart are counted in
    `unmapped` ({gc native: count}) and left as their GC number (the caller decides what to do).
    `sounds` (optional) has .map(gc sound id) -> Xbox/mod sound id and .bank(field, gc bank) ->
    Xbox bank number; without it sound ids stay GameCube numbers (wrong sounds on the Xbox)."""
    m = mko_write.Module(swap_module(c))
    if unmapped is None:
        unmapped = {}

    def mapn(n):
        if n in GC_TO_XBOX:
            return GC_TO_XBOX[n]
        unmapped[n] = unmapped.get(n, 0) + 1
        if callable(fallback):
            return fallback(n)
        return fallback if fallback is not None else n
    # code: walk every function's instructions
    code = bytearray(m.code)
    seen = set()
    for fi in range(1, len(m.funcs) + 1):
        off = m.funcs[fi - 1][1]
        w = off
        n = len(code) // 4
        while w < n:
            if w in seen:
                break
            seen.add(w)
            nat = struct.unpack_from("<I", code, 4 * w)[0]
            if nat == 0:
                break
            argc = struct.unpack_from("<I", code, 4 * w + 4)[0] & 0xFFFF
            if nat < 0xFF000000:
                struct.pack_into("<I", code, 4 * w, mapn(nat))
                k = SOUND_ARGS.get(nat)
                if sounds is not None and k is not None and k < argc:
                    o = 4 * (w + 2 + k)
                    struct.pack_into("<I", code, o, sounds.map(struct.unpack_from("<I", code, o)[0]))
            w += 2 + argc
    m.code = code
    # data: typedesc type 6 = native index
    data = bytearray(m.data)
    for pi in range(1, len(m.procs) + 1):
        if not m.procs[pi - 1][1]:
            continue
        desc, nf, cnt = m.proc_desc(pi)
        types = desc[4:4 + nf]
        widx = m.procs[pi - 1][2]
        for r in range(cnt):
            for j, t in enumerate(types):
                if t == 6:
                    o = 4 * (widx + r * nf + j)
                    v = struct.unpack_from("<I", data, o)[0]
                    if v:
                        struct.pack_into("<I", data, o, mapn(v))
    if sounds is not None:
        for pi in range(1, len(m.procs) + 1):
            if not m.procs[pi - 1][1]:
                continue
            nm = m.name(m.procs[pi - 1][0])
            desc, nf, cnt = m.proc_desc(pi)
            widx = m.procs[pi - 1][2]
            if nm.endswith("_player_data") and nf == 81:
                for j in PLAYER_BANK_FIELDS:
                    o = 4 * (widx + j)
                    struct.pack_into("<I", data, o, sounds.bank(j, struct.unpack_from("<I", data, o)[0]))
            elif nm.endswith("_data") and nf == 110:
                for j in STYLE_SOUND_FIELDS:
                    o = 4 * (widx + j)
                    v = struct.unpack_from("<I", data, o)[0]
                    if v:
                        struct.pack_into("<I", data, o, sounds.map(v))
    m.data = data
    fix_movelists(m)
    return m.build(), unmapped


def verify(gdir, xdir):
    tot = same_code = same_data = mods = 0
    worst = []
    for f in sorted(os.listdir(gdir)):
        if not f.endswith(".ssf") or not os.path.exists(os.path.join(xdir, f)):
            continue
        try:
            gs, xs = ssf_sections(os.path.join(gdir, f)), ssf_sections(os.path.join(xdir, f))
        except Exception:
            continue
        xm = {}
        for t, c in xs:
            if is_module(c, "<"):
                try:
                    p = mko.parse(c)
                    xm[tuple(n for n, o, _ in p["funcs"])] = p
                except Exception:
                    pass
        for t, c in gs:
            if not is_module(c, ">"):
                continue
            try:
                conv, un = convert_module(c)
                pg = mko.parse(conv)
            except Exception:
                continue
            px = xm.get(tuple(n for n, o, _ in pg["funcs"]))
            if not px or not pg["funcs"]:
                continue
            mods += 1
            tot += 1
            same_code += pg["code"] == px["code"]
            same_data += pg["data"] == px["data"]
            if pg["code"] != px["code"]:
                a = struct.unpack_from("<%dI" % (len(pg["code"]) // 4), pg["code"]) if len(pg["code"]) == len(px["code"]) else ()
                b = struct.unpack_from("<%dI" % (len(px["code"]) // 4), px["code"]) if a else ()
                nd = sum(1 for i in range(len(a)) if a[i] != b[i]) if a else -1
                worst.append((nd, f, pg["funcs"][0][0]))
    print("modules compared %d: code identical %d, data identical %d" % (mods, same_code, same_data))
    worst.sort(reverse=True)
    print("most differing (words, file, first function):", worst[:8])


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "verify":
        verify(a[1], a[2])
    elif a and a[0] == "convert":
        secs = ssf_sections(a[1])
        un = {}
        out, un = convert_module(secs[int(a[2])][1], un)
        open(a[3], "wb").write(out)
        print("wrote %s; unmapped natives: %s" % (a[3], {"n%d %s" % (k, gc_name(k)): v for k, v in un.items()}))
    else:
        print(__doc__)
