#!/usr/bin/env python3
"""Dump XBE header info: title, sections, XDK library versions, kernel imports."""
import struct, sys, json

XOR_EP_RETAIL, XOR_EP_DEBUG = 0xA8FC57AB, 0x94859D4B
XOR_KT_RETAIL, XOR_KT_DEBUG = 0x5B6D40B6, 0xEFB1F152

def u32(b, o): return struct.unpack_from("<I", b, o)[0]

def parse(path):
    d = open(path, "rb").read()
    assert d[:4] == b"XBEH", "not an XBE"
    base = u32(d, 0x104)
    va = lambda a: a - base  # header-relative VA -> file offset (header region only)
    ep_enc, kt_enc = u32(d, 0x128), u32(d, 0x158)
    ep, kt, kind = ep_enc ^ XOR_EP_RETAIL, kt_enc ^ XOR_KT_RETAIL, "retail"
    if not (0x10000 <= ep < 0x1000000):
        ep, kt, kind = ep_enc ^ XOR_EP_DEBUG, kt_enc ^ XOR_KT_DEBUG, "debug"
    cert = va(u32(d, 0x118))
    title = d[cert + 0xC: cert + 0xC + 80].decode("utf-16le").rstrip("\0")
    title_id = u32(d, cert + 8)
    secs = []
    n, sh = u32(d, 0x11C), va(u32(d, 0x120))
    for i in range(n):
        o = sh + i * 0x38
        flags, vaddr, vsize, raw, rsize, nameaddr = struct.unpack_from("<6I", d, o)
        no = va(nameaddr); name = d[no:d.index(b"\0", no)].decode()
        secs.append(dict(name=name, vaddr=vaddr, vsize=vsize, raw=raw, rsize=rsize,
                         flags=flags, exec=bool(flags & 4), writable=bool(flags & 1)))
    libs = []
    nl, lo = u32(d, 0x160), va(u32(d, 0x164))
    for i in range(nl):
        o = lo + i * 16
        nm = d[o:o + 8].rstrip(b"\0").decode()
        maj, mnr, bld, fl = struct.unpack_from("<4H", d, o + 8)
        libs.append(f"{nm} {maj}.{mnr}.{bld}")
    # kernel thunk lives in a section; map VA -> file
    def v2f(a):
        for s in secs:
            if s["vaddr"] <= a < s["vaddr"] + s["rsize"]:
                return s["raw"] + a - s["vaddr"]
    imports, o = [], v2f(kt)
    while o is not None and u32(d, o):
        imports.append(u32(d, o) & 0x7FFFFFFF); o += 4
    return dict(file=path, kind=kind, title=title, title_id=f"{title_id:08X}",
                base=hex(base), entry=hex(ep), kernel_thunk=hex(kt),
                sections=secs, libraries=libs, kernel_import_ordinals=imports)

if __name__ == "__main__":
    for p in sys.argv[1:]:
        r = parse(p)
        print(f"== {r['title']} [{r['title_id']}] {r['kind']} base={r['base']} entry={r['entry']}")
        for s in r["sections"]:
            print(f"  {s['name']:<10} va={s['vaddr']:08X} vsz={s['vsize']:08X} raw={s['raw']:08X} "
                  f"rsz={s['rsize']:08X} {'X' if s['exec'] else '-'}{'W' if s['writable'] else '-'}")
        print("  libs:", ", ".join(r["libraries"]))
        print(f"  kernel imports: {len(r['kernel_import_ordinals'])}")
