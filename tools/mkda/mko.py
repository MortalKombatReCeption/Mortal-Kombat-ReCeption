#!/usr/bin/env python3
"""MK script modules: MK: Deception .mko (and, for comparison, MK: Deadly Alliance kind-7 chunks).

MKD module (loader FUN_0012b4b0, interpreter FUN_0012be10):
  header 8 x u32: nfunc, code_size, names_size, s4c, typedesc_size, s58, nproc, data_size
  nfunc x {u32 name+1, u32 code offset (u32 words), u32 ?}     script functions
  nproc x {u32 name+1, u32 typedesc offset, u32 data index, u32 count}   data objects
  names, s4c bytes, typedescs, data (data_size bytes), code (code_size bytes)
Code = instructions {u32 native index, u32 argc | id << 16, argc x u32 args}. The loader turns the
native index into a function pointer from the 1700-entry table at 0x003F9CEC; the interpreter
calls it with DAT_005FF46C pointing at the argc word (args at +4, +8, ...). A zero code word ends
a function. Jumps, waits and calls are natives that move the task's instruction pointer.

usage: mko.py dis <file.ssf> <top chunk>      disassemble an MKD module
"""
import struct
import sys


def parse(c):
    h = struct.unpack_from("<8I", c, 0)
    nfunc, code_size, names_size, s4c, desc_size, s58, nproc, data_size = h
    p = 0x20
    funcs = [struct.unpack_from("<3I", c, p + 12 * i) for i in range(nfunc)]
    p += 12 * nfunc
    procs = [struct.unpack_from("<4I", c, p + 16 * i) for i in range(nproc)]
    p += 16 * nproc
    names = c[p:p + names_size]
    p += names_size + s4c + desc_size
    data = c[p:p + data_size]
    p += data_size
    code = c[p:p + code_size]
    nm = lambda o: names[o - 1:].split(b"\0")[0].decode("latin1") if o else ""
    return {
        "hdr": h,
        "funcs": [(nm(a), b, x) for a, b, x in funcs],
        "procs": [(nm(a), b, x, y) for a, b, x, y in procs],
        "data": data,
        "code": code,
    }


def instructions(code, start_word):
    """yield (word offset, native, id, args) from start until a zero native word."""
    w = start_word
    n = len(code) // 4
    while w < n:
        nat = struct.unpack_from("<I", code, 4 * w)[0]
        if nat == 0:
            yield (w, None, None, [])
            return
        meta = struct.unpack_from("<I", code, 4 * w + 4)[0]
        argc, iid = meta & 0xFFFF, meta >> 16
        args = list(struct.unpack_from("<%dI" % argc, code, 4 * w + 8))
        yield (w, nat, iid, args)
        w += 2 + argc


def fmt_arg(a):
    f = struct.unpack("<f", struct.pack("<I", a))[0]
    if a and 1e-4 < abs(f) < 1e5 and a > 0x00800000:
        return "%gf" % f
    return hex(a) if a > 9 else str(a)


def dis(c, out=print):
    m = parse(c)
    for name, off, x in m["funcs"]:
        out("%s:   ; word %d, %d" % (name, off, x))
        for w, nat, iid, args in instructions(m["code"], off):
            if nat is None:
                out("    %5d  end" % w)
            else:
                out("    %5d  n%-5d #%-4d %s" % (w, nat, iid, ", ".join(fmt_arg(a) for a in args)))


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "dis":
        import os
        sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
        import ces
        c = ces.top_chunks(open(sys.argv[2], "rb").read())[int(sys.argv[3])][1]
        dis(c)
    else:
        print(__doc__)
