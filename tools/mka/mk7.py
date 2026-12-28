#!/usr/bin/env python3
"""MK: Armageddon (Wii, big-endian) script modules.

  header 8 x u32: nfunc, code_size, names_size, s4c_size, desc_size, s58, nproc, data_size
  nfunc x u32 0 (run-time pointers), then nfunc records
      {name+1, code word offset, code byte size, attributes proc #, nrefs, refs[nrefs]}
  nproc x u32 0, then nproc records {name+1, typedesc offset, data word index, count, nrefs, refs[]}
  names, s4c strings, typedescs, data, code
refs: 0x80000000 | proc number (1-based), or a byte offset into s4c.
"""
import struct
import sys


def is_module(c):
    if len(c) < 0x20 or c[:4] == b"SEC ":
        return False
    h = struct.unpack_from(">8I", c, 0)
    return h[0] < 5000 and h[6] < 5000 and sum(h[1:5]) + h[7] <= len(c)


def parse(c):
    h = struct.unpack_from(">8I", c, 0)
    nfunc, csz, nsz, ssz, dsz, s58, nproc, dtsz = h
    u = lambda p, n: struct.unpack_from(">%dI" % n, c, p)
    p = 0x20 + 4 * nfunc
    F, P = [], []
    for i in range(nfunc):
        r = u(p, 5)
        F.append(list(r[:4]) + [list(u(p + 20, r[4]))])
        p += 20 + 4 * r[4]
    p += 4 * nproc
    for i in range(nproc):
        r = u(p, 5)
        P.append(list(r[:4]) + [list(u(p + 20, r[4]))])
        p += 20 + 4 * r[4]
    m = {"hdr": h}
    m["names"] = c[p:p + nsz]; p += nsz
    m["s4c"] = c[p:p + ssz]; p += ssz
    m["desc"] = c[p:p + dsz]; p += dsz
    m["data"] = c[p:p + dtsz]; p += dtsz
    m["code"] = c[p:p + csz]; p += csz
    nm = lambda o: m["names"][o - 1:].split(b"\0")[0].decode("latin1") if o else ""
    m["funcs"] = [dict(name=nm(f[0]), off=f[1], size=f[2], attr=f[3], refs=f[4]) for f in F]
    m["procs"] = [dict(name=nm(f[0]), desc=f[1], idx=f[2], count=f[3], refs=f[4]) for f in P]
    return m


def ins(m, f):
    """[(word, native, argc word high half, [args])]"""
    c = m["code"]
    w = f["off"]
    e = min(w + f["size"] // 4, len(c) // 4)
    out = []
    while w < e:
        n = struct.unpack_from(">I", c, 4 * w)[0]
        if n == 0:
            break
        a = struct.unpack_from(">I", c, 4 * w + 4)[0]
        k = a & 0xFFFF
        out.append((w, n, a >> 16, list(struct.unpack_from(">%dI" % k, c, 4 * w + 8))))
        w += 2 + k
    return out


def refstr(m, r):
    if r & 0x80000000:
        return "&" + m["procs"][(r & 0x7FFFFFFF) - 1]["name"]
    return repr(m["s4c"][r:].split(b"\0")[0].decode("latin1"))


def fa(a):
    f = struct.unpack("<f", struct.pack("<I", a))[0]
    return "%.4gf" % f if 1e-4 < abs(f) < 1e6 else "%#x" % a if a > 9 else str(a)


if __name__ == "__main__":
    import os
    sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", x) for x in ("gc", "mkda", "ssf")]
    import gc_mko
    m = parse(gc_mko.ssf_sections(sys.argv[1])[int(sys.argv[2])][1])
    for i, f in enumerate(m["funcs"]):
        if len(sys.argv) > 3 and sys.argv[3] not in f["name"]:
            continue
        print("#%d %s size %#x attr %d refs %s" % (i + 1, f["name"], f["size"], f["attr"], [refstr(m, r) for r in f["refs"]]))
        for w, n, hi, a in ins(m, f):
            print("   %04x n%-4s %3x (%s)" % (w, "%d" % n if n < 0xFF000000 else "FF%02x" % (n & 255), hi, ", ".join(fa(x) for x in a)))
