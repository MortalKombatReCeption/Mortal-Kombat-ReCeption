#!/usr/bin/env python3
"""MK: Deadly Alliance script modules (kind-7 top chunks of artxbox/*.ssf).

Layout (checked on Kitana / Reptile, sizes add up to the chunk length):
  u32 nfunc, u32 code_size, u32 names_size, u32 extra (0, or 8 = a "hello" string block after the names)
  nfunc x {u32 name offset, u32 code word offset}
  names (names_size bytes), code (code_size bytes). No separate data section.
Code: instructions {u32 (native u16 | argc u8 << 16 | flag u8 << 24), argc x u32 args}.
A word with native 0 ends a function (seen as 0x02000000).
Compare with tools/mkda/mko.py (MKD): same idea, but MKD has a separate {argc, id} word,
1-based natives into the table at 0x003F9CF0, 0xFF0000xx "core" ops (table 0x003EEC60), and
attack definitions restructured (see CLAUDE.md B9).
"""
import struct


def parse(c):
    nfunc, code_size, names_size, extra = struct.unpack_from("<4I", c, 0)
    fn = [struct.unpack_from("<2I", c, 16 + 8 * i) for i in range(nfunc)]
    p = 16 + 8 * nfunc
    names = c[p:p + names_size]
    # header word 3 = size of a second string block after the names (Shang Tsung, Drahmin, Cyrax,
    # Mavado: 8 = "hello\0" + 0xCD fill); the code follows it
    cs = p + names_size + extra
    code = c[cs:cs + code_size]
    nm = lambda o: names[o:].split(b"\0")[0].decode("latin1")
    return {"funcs": [(nm(a), b) for a, b in fn], "code": code}


def instructions(code, w):
    n = len(code) // 4
    while w < n:
        word = struct.unpack_from("<I", code, 4 * w)[0]
        nat, argc, fl = word & 0xFFFF, (word >> 16) & 0xFF, word >> 24
        if nat == 0:
            yield (w, None, fl, [])
            return
        args = list(struct.unpack_from("<%dI" % argc, code, 4 * w + 4))
        yield (w, nat, fl, args)
        w += 1 + argc
