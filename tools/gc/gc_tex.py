#!/usr/bin/env python3
"""MK: Deception GameCube textures -> RGBA (for re-encoding into Xbox texture items).

Work in progress: format identification. GameCube texture items keep the Xbox item layout
(length-prefixed name, width, height, levels, size, `ff ff 03 18` ...), but the pixels are a
GameCube GX format, and each colour texture has an `<name>_alpha` partner item.
CMPR (GX format 0xE): 8x8 tiles, each 4 DXT1-like 4x4 sub-blocks (2x2), sub-block = BE u16
colour0, colour1 (RGB565), 4 bytes of 2-bit indices, MSB first.

usage: gc_tex.py png <gc.ssf> <section> <item> <out.png> [pixel offset]
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]


def rgb565(c):
    r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
    return (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)


def dxt1_block(blk):
    c0, c1 = struct.unpack_from(">HH", blk, 0)
    p0, p1 = rgb565(c0), rgb565(c1)
    if c0 > c1:
        pal = [p0 + (255,), p1 + (255,),
               tuple((2 * a + b) // 3 for a, b in zip(p0, p1)) + (255,),
               tuple((a + 2 * b) // 3 for a, b in zip(p0, p1)) + (255,)]
    else:
        pal = [p0 + (255,), p1 + (255,), tuple((a + b) // 2 for a, b in zip(p0, p1)) + (255,), (0, 0, 0, 0)]
    out = []
    for y in range(4):
        row = blk[4 + y]
        out.append([pal[(row >> (6 - 2 * x)) & 3] for x in range(4)])
    return out


def decode_cmpr(data, w, h):
    px = [[(0, 0, 0, 0)] * w for _ in range(h)]
    o = 0
    for ty in range(0, h, 8):
        for tx in range(0, w, 8):
            for sy in (0, 4):
                for sx in (0, 4):
                    blk = data[o:o + 8]
                    o += 8
                    if len(blk) < 8:
                        return px
                    b = dxt1_block(blk)
                    for y in range(4):
                        for x in range(4):
                            yy, xx = ty + sy + y, tx + sx + x
                            if yy < h and xx < w:
                                px[yy][xx] = b[y][x]
    return px


def rgb5a3(c):
    if c & 0x8000:
        r, g, b = (c >> 10) & 31, (c >> 5) & 31, c & 31
        return (r << 3 | r >> 2, g << 3 | g >> 2, b << 3 | b >> 2, 255)
    a, r, g, b = (c >> 12) & 7, (c >> 8) & 15, (c >> 4) & 15, c & 15
    return (r * 17, g * 17, b * 17, a * 255 // 7)


def rgb565_a(c):
    return rgb565(c) + (255,)


def ia8(c):
    i = c & 0xFF
    return (i, i, i, c >> 8)


TLUT = {0: ia8, 1: rgb565_a, 2: rgb5a3}


def decode_c8(pix, pal, w, h, tlut=2):
    """GX C8: 8x4 tiles of 8-bit palette indices; pal = 256 BE u16 entries in GX TLUT format
    `tlut` (0 IA8, 1 RGB565, 2 RGB5A3; the descriptor byte after the format byte)"""
    conv = TLUT[tlut]
    cols = [conv(struct.unpack_from(">H", pal, 2 * i)[0]) for i in range(len(pal) // 2)]
    px = [[(0, 0, 0, 0)] * w for _ in range(h)]
    o = 0
    for ty in range(0, h, 4):
        for tx in range(0, w, 8):
            for y in range(4):
                for x in range(8):
                    if o < len(pix) and ty + y < h and tx + x < w:
                        px[ty + y][tx + x] = cols[pix[o]] if pix[o] < len(cols) else (0, 0, 0, 0)
                    o += 1
    return px


def gc_header(item):
    """(internal name, w, h, pixel offset, gx size field) of a GameCube texture item."""
    L = item[0]
    name = item[1:1 + L].decode("latin1")
    w, h = struct.unpack_from(">II", item, 1 + L)
    return name, w, h


def gx_layout(item):
    """(gx format, data offset): a GX descriptor ends 10 bytes before the 'PAD32' filler
    (format byte at PAD32-10: 0x0E CMPR, 0x09 C8 with an RGB5A3 palette after the pixels);
    the texel data starts at the next 32-byte boundary after that filler starts."""
    p = item.find(b"PAD32")
    assert p > 0, "no GX descriptor"
    return item[p - 10], p + (-p) % 32


def gx_tlut(item):
    """GX palette format of a C8 item (byte after the format byte: 0 IA8, 1 RGB565, 2 RGB5A3)"""
    return item[item.find(b"PAD32") - 9]


def decode_item(item):
    """GameCube texture item -> (name, w, h, rows of RGBA). CMPR (4 bpp) or C8 (8 bpp + 256 x
    RGB5A3 palette after the pixels)."""
    name, w, h = gc_header(item)
    fmt, off = gx_layout(item)
    if fmt == 0x09:
        return name, w, h, decode_c8(item[off:off + w * h], item[off + w * h:off + w * h + 512], w, h,
                                     gx_tlut(item))
    if fmt == 0x0E:
        return name, w, h, decode_cmpr(item[off:], w, h)
    raise NotImplementedError("GX texture format 0x%x" % fmt)


def merge_alpha(color_px, alpha_px):
    """the _alpha partner keeps the mask in its green channel"""
    return [[c[:3] + (a[1],) for c, a in zip(cr, ar)] for cr, ar in zip(color_px, alpha_px)]


def xbox_header(name, w, h, template):
    """Xbox (MKD) texture item header up to rb+15 for `name`, from an Xbox template item."""
    to = 1 + template[0]
    body = bytearray(template[to:to + 93 + 15])
    struct.pack_into("<II", body, 0, w, h)
    nb = name.encode("latin1")[:63]
    body[29:29 + 64] = nb + b"\0" * (64 - len(nb))
    return bytes([len(nb)]) + nb + bytes(body)


def to_xbox_item(name, w, h, px, template):
    """RGBA rows -> Xbox P8 texture item (palette quantised, full mip chain)."""
    import mkda_tex
    from PIL import Image
    im = Image.new("RGBA", (w, h))
    # Pillow's octree turns alpha-0 pixels black, but GameCube alpha is often a gloss mask over
    # real colour (Goro's FACE_DAMAGE textures: black patches on his neck once hit). Quantise with
    # alpha held >= 8, then give those palette entries alpha 0 again.
    im.putdata([p[:3] + (max(p[3], 8),) for row in px for p in row])
    q = im.quantize(colors=256, method=Image.Quantize.FASTOCTREE)
    pal = q.getpalette(rawmode="RGBA") or []
    pal = (pal + [0] * 1024)[:1024]
    for i in range(256):
        if pal[4 * i + 3] <= 8:
            pal[4 * i + 3] = 0
    bgra = bytearray(1024)
    for i in range(256):
        r, g, b, a = pal[4 * i:4 * i + 4]
        bgra[4 * i:4 * i + 4] = bytes((b, g, r, a))
    tex = {"w": w, "h": h, "palette": bytes(bgra), "pixels": bytes(q.getdata()),
           "hdr": xbox_header(name, w, h, template)}
    return mkda_tex.encode_mkd(tex)


def save_png(px, path):
    from PIL import Image
    h, w = len(px), len(px[0])
    im = Image.new("RGBA", (w, h))
    im.putdata([p for row in px for p in row])
    im.save(path)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "png":
        sys.path[:0] = [os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]
        import gc_mko
        from gc_sec import items
        c = gc_mko.ssf_sections(a[1])[int(a[2])][1]
        it = {n: b for t, n, b in items(c)}[a[3]]
        L = it[0]
        w, h = struct.unpack_from(">II", it, 1 + L)
        off = int(a[5], 0) if len(a) > 5 else len(it) - (w * h // 2)
        save_png(decode_cmpr(it[off:], w, h), a[4])
        print("%s %dx%d pixels at 0x%x -> %s" % (a[3], w, h, off, a[4]))
    else:
        print(__doc__)
