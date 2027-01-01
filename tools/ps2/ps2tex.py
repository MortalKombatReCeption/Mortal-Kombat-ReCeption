#!/usr/bin/env python3
"""RenderWare PS2 native textures in MK: Deception PS2 .ssf items (type 2).

Item = 9-byte MK preamble, then RW chunks: Struct{'PS2\\0', filter}, String name, String mask,
Struct{ Struct(0x40 raster info: w, h, depth, rasterFormat, TEX0, TEX1, MIPTBP1/2, pixel size,
palette size, ...), Struct(pixels + 0x50 GIF header, then palette + 0x50 header) }.
Only 8-bit (PSMT8 + 256-colour CSM1 palette) is seen in the UI files.

  ps2tex.py png <ssf> <item name> <out.png> [--swz]
  ps2tex.py dump <ssf> <out dir> [filter substring]
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ps2names


def raster(b):
    """-> (w, h, depth, fmt, tex0, pixels bytes, palette bytes) or None"""
    def walk(o, end):
        while o + 12 <= end:
            t, s, v = struct.unpack_from('<III', b, o)
            if v != 0x1803ffff:
                return None
            if t == 1 and s == 0x40:
                w, h, dep, fmt = struct.unpack_from('<4I', b, o + 12)
                tex0 = struct.unpack_from('<Q', b, o + 28)[0]
                ps, pal = struct.unpack_from('<II', b, o + 12 + 48)
                d = o + 12 + 0x40 + 12            # data: u32 total, u32 pixel offset, u32 palette offset
                _tot, p0, q = struct.unpack_from('<III', b, d)
                base = (d + 12 + 0x7f) & ~0x7f    # offsets count from the first 0x80 boundary
                px, trx = gif_image(b, base + p0)
                pal, _ = gif_image(b, base + q)
                return w, h, dep, fmt, tex0, px, pal, trx
            if t == 1 and s > 0x40:
                r = walk(o + 12, o + 12 + s)
                if r:
                    return r
            o += 12 + s
        return None
    return walk(9, len(b))


def gif_image(b, o):
    """GS upload packet at o: A+D tag (BITBLTBUF, TRXPOS, TRXREG, TRXDIR), then an IMAGE tag.
    -> (image bytes, (transfer w, h, psm))"""
    trx = (0, 0, 0)
    while o + 16 <= len(b):
        lo, hi = struct.unpack_from('<QQ', b, o)
        nloop = lo & 0x7fff
        flg = (lo >> 58) & 3
        o += 16
        if flg == 0:                      # packed A+D
            for i in range(nloop):
                data, addr = struct.unpack_from('<QQ', b, o + 16 * i)
                if addr & 0xff == 0x52:
                    trx = (data & 0xfff, (data >> 32) & 0xfff, trx[2])
                elif addr & 0xff == 0x50:
                    trx = (trx[0], trx[1], (data >> 56) & 0x3f)
            o += 16 * nloop
        elif flg == 2:                    # image data
            return b[o:o + 16 * nloop], trx
        else:
            break
    return b'', trx


def palette(pal):
    """CSM1: entries 8-15 and 16-23 of every 32 are swapped; alpha 0x80 = opaque."""
    cols = [tuple(pal[i * 4:i * 4 + 4]) for i in range(256)]
    out = list(cols)
    for i in range(256):
        j = i
        if (i & 0x18) == 0x08:
            j = i + 8
        elif (i & 0x18) == 0x10:
            j = i - 8
        r, g, bb, a = cols[j]
        out[i] = (r, g, bb, min(255, a * 2))
    return out


# ---- GS memory emulation: data was uploaded as PSMCT32 (w/2 x h/2), read back as PSMT8
_BT = [[0, 1, 4, 5, 16, 17, 20, 21], [2, 3, 6, 7, 18, 19, 22, 23],
       [8, 9, 12, 13, 24, 25, 28, 29], [10, 11, 14, 15, 26, 27, 30, 31]]
_CW32 = [0, 1, 4, 5, 8, 9, 12, 13, 2, 3, 6, 7, 10, 11, 14, 15]
_CT8 = [[0, 4, 16, 20, 32, 36, 48, 52, 2, 6, 18, 22, 34, 38, 50, 54],
        [8, 12, 24, 28, 40, 44, 56, 60, 10, 14, 26, 30, 42, 46, 58, 62],
        [33, 37, 49, 53, 1, 5, 17, 21, 35, 39, 51, 55, 3, 7, 19, 23],
        [41, 45, 57, 61, 9, 13, 25, 29, 43, 47, 59, 63, 11, 15, 27, 31],
        [32, 36, 48, 52, 0, 4, 16, 20, 34, 38, 50, 54, 2, 6, 18, 22],
        [40, 44, 56, 60, 8, 12, 24, 28, 42, 46, 58, 62, 10, 14, 26, 30],
        [1, 5, 17, 21, 33, 37, 49, 53, 3, 7, 19, 23, 35, 39, 51, 55],
        [9, 13, 25, 29, 41, 45, 57, 61, 11, 15, 27, 31, 43, 47, 59, 63]]


def _addr32(x, y, bw):
    """byte address of a PSMCT32 pixel (bw = buffer width / 64)"""
    page = (y >> 5) * bw + (x >> 6)
    block = _BT[(y >> 3) & 3][(x >> 3) & 7]
    word = ((y >> 1) & 3) * 16 + _CW32[(y & 1) * 8 + (x & 7)]
    return (page * 2048 + block * 64 + word) * 4


def _addr8(x, y, bw):
    """byte address of a PSMT8 pixel (bw = buffer width / 64)"""
    page = (y >> 6) * (bw >> 1) + (x >> 7)
    block = _BT[(y >> 4) & 3][(x >> 4) & 7]
    return page * 8192 + block * 256 + ((y >> 2) & 3) * 64 + _CT8[y & 7][x & 15]


def unswizzle8(data, w, h):
    w32, h32 = max(w // 2, 1), max(h // 2, 1)
    bw32 = max((w32 + 63) // 64, 1)
    bw8 = max(bw32 * 2, 2)
    mem = bytearray(max(len(data), 8192) * 4 + 65536)
    for i in range(min(len(data) // 4, w32 * h32)):
        a = _addr32(i % w32, i // w32, bw32)
        mem[a:a + 4] = data[i * 4:i * 4 + 4]
    return bytes(mem[_addr8(x, y, bw8)] for y in range(h) for x in range(w))


def to_image(b, swz=False):
    from PIL import Image
    r = raster(b)
    if not r:
        return None
    w, h, dep, fmt, tex0, px, pal, trx = r
    if dep != 8:
        return None
    if trx[2] == 0 and (trx[0], trx[1]) != (w, h):   # uploaded as PSMCT32: GS-swizzled
        px = unswizzle8(px, w, h)
    px = px[:w * h]
    cols = palette(pal)
    im = Image.new('RGBA', (w, h))
    im.putdata([cols[c] for c in px])
    return im


def items(path):
    for k, sec in ps2names.sections(path):
        for typ, nm, off, sz in ps2names.named(sec):
            if typ == 2:
                yield k, nm, sec[off:off + sz]


if __name__ == '__main__':
    a = sys.argv[1:]
    if a and a[0] == 'png':
        for k, nm, b in items(a[1]):
            if nm == a[2]:
                to_image(b, '--swz' in a).save(a[3])
                break
    elif a and a[0] == 'dump':
        os.makedirs(a[2], exist_ok=True)
        flt = a[3] if len(a) > 3 else ''
        for k, nm, b in items(a[1]):
            if flt in nm:
                im = to_image(b, '--swz' in a)
                if im:
                    im.save(os.path.join(a[2], f'{k}_{nm}.png'))
    else:
        raise SystemExit(__doc__)
