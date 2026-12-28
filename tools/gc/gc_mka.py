#!/usr/bin/env python3
"""MK: Deception GameCube -> Xbox animation records (MKA3).

Same MKA\\x03 format on both consoles, different byte order:
  * header words 0x18..0x3B and the track table at 0x3C (ntracks x {type, bone, offset} +
    terminator) are u32 -> byte-swapped;
  * track data: type 1 keys = u16 x4; type 5 = 4-byte records {u16, u8, u8}; type 6 = 4-byte
    records stored as u32; type 3 = 20-byte keys {u16, u16,
    4 x u32 float}; type 7 = 20-byte keys of u16 with a u32 at +8 ...
  * ... except type-4 (rotation) keys: 8 bytes = u16 frame + a 48-bit packed rotation. Xbox stores
    the 48 bits little-endian as four 12-bit fields a|b<<12|c<<24|d<<36; the GameCube stores them
    big-endian as a<<36 | rotr4(b)<<24 | c<<12 | d (rotr4 = rotate the 12-bit field right by 4).
Rules learned and checked against every record both discs share (`gc_mka.py verify`).

usage: gc_mka.py verify <gc art dir> <xbox art dir> [fighter ...]
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
KEY = {1: 8, 4: 8, 5: 4, 6: 4, 7: 20, 3: 4, 10: 8}


def _rot48(g):
    v = int.from_bytes(g, "big")
    a, b, c, d = (v >> 36) & 0xFFF, (v >> 24) & 0xFFF, (v >> 12) & 0xFFF, v & 0xFFF
    b = ((b << 4) | (b >> 8)) & 0xFFF          # undo rotr4
    x = a | (b << 12) | (c << 24) | (d << 36)
    return x.to_bytes(6, "little")


def convert(z):
    """GC MKA3 record -> Xbox MKA3 record."""
    assert z[:4] == b"MKA\x03"
    o = bytearray(z)
    for a in range(0x18, 0x3C, 4):
        o[a:a + 4] = z[a:a + 4][::-1]
    n = struct.unpack_from(">I", z, 0x1C)[0]
    tr = []
    for i in range(n + 1):
        for k in range(3):
            a = 0x3C + 12 * i + 4 * k
            o[a:a + 4] = z[a:a + 4][::-1]
        tr.append(struct.unpack_from(">3I", z, 0x3C + 12 * i))
    data0 = 0x3C + 12 * (n + 1)
    # data between the table and the first track (if any): u16 values
    first = min([t[2] for t in tr[:-1]] + [tr[-1][2]]) if n else tr[-1][2]
    for a in range(data0, first - 1, 2):
        o[a:a + 2] = z[a:a + 2][::-1]
    def sw(a, k):
        o[a:a + k] = z[a:a + k][::-1]

    def fields(start, end, layout, rec):
        """swap [start, end) as repeated records of `layout` (list of field widths; 1 = byte)"""
        a = start
        while a + rec <= end:
            q = a
            for wdt in layout:
                if wdt > 1:
                    sw(q, wdt)
                q += wdt
            a += rec
        for b in range(a, end - 1, 2):      # trailing partial record: u16s
            sw(b, 2)
    for i in range(n):
        typ, bone, off = tr[i]
        end = tr[i + 1][2]
        if typ == 4:
            for a in range(off, end - 7, 8):
                sw(a, 2)
                o[a + 2:a + 8] = _rot48(z[a + 2:a + 8])
            tail = off + ((end - off) // 8) * 8
            for a in range(tail, end - 1, 2):
                sw(a, 2)
        elif typ == 5:                       # 4-byte records {u16 frame, u8, u8}
            fields(off, end, [2, 1, 1], 4)
        elif typ == 6:                       # 4-byte records stored as one u32 each
            fields(off, end, [4], 4)
        elif typ == 3:                       # 20-byte keys {u16, u16, 4 x u32}
            fields(off, end, [2, 2, 4, 4, 4, 4], 20)
        elif typ == 7:                       # 20-byte keys, u32 at +8
            fields(off, end, [2, 2, 2, 2, 4, 2, 2, 2, 2], 20)
        else:
            for a in range(off, end - 1, 2):
                sw(a, 2)
    return bytes(o)


ONLY = ()


def verify(gdir, xdir):
    import collections
    sys.path[:0] = [os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]
    import gc_mko
    from gc_sec import items
    ok = bad = 0
    why = collections.Counter()
    example = {}
    for f in sorted(os.listdir(gdir)):
        if not f.endswith(".ssf") or not os.path.exists(os.path.join(xdir, f)):
            continue
        if ONLY and f[:-4] not in ONLY:
            continue
        try:
            gs, xs = gc_mko.ssf_sections(os.path.join(gdir, f)), gc_mko.ssf_sections(os.path.join(xdir, f))
        except Exception:
            continue
        xa = {}
        for t, c in xs:
            if c[:4] == b" CES":
                for tt, n, b in items(c):
                    if b[:4] == b"MKA\x03":
                        xa[b[4:0x18]] = b
        for t, c in gs:
            if c[:4] != b"SEC ":
                continue
            for tt, n, b in items(c):
                if b[:4] != b"MKA\x03" or b[4:0x18] not in xa:
                    continue
                x = xa[b[4:0x18]]
                if len(x) != len(b):
                    continue
                y = convert(b)
                if y == x:
                    ok += 1
                    continue
                bad += 1
                i = next(k for k in range(len(x)) if x[k] != y[k])
                n = struct.unpack_from("<I", x, 0x1C)[0]
                tr = [struct.unpack_from("<3I", x, 0x3C + 12 * j) for j in range(n + 1)]
                typ = [t for t, bn, off in tr[:-1] if off <= i]
                k = typ[-1] if typ and i >= 0x3C + 12 * (n + 1) else "hdr/pre"
                why[k] += 1
                example.setdefault(k, (f, n, i))
    print("identical %d, different %d" % (ok, bad), why.most_common(), example)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "verify":
        ONLY = tuple(a[3:])          # optional fighter names to limit the (slow) comparison
        verify(a[1], a[2])
    else:
        print(__doc__)
