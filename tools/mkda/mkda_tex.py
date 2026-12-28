#!/usr/bin/env python3
"""Convert MK: Deadly Alliance (MKDA) texture items into MK: Deception (MKD) texture items.

Both are Xbox 8-bit palettised (P8), swizzled textures inside CES sections.

Item layout (o = 1 + name_len):
  [0]        u8 name_len, name
  [o]        u32 w, u32 h, u32 1, u32 size
  [o+16]     ff ff, 2 bytes      MKDA 00 08 / MKD 03 18
  [o+20]     u32 5, u8           MKDA 01    / MKD 04
  [o+25]     u32 0x11, 64-byte name buffer
  [rb=o+93]  u32 flags           MKD sets 0x80 (has mipmaps)
  [rb+4]     8 bytes (00.. 01 80 00 08)
  [rb+12]    u8 levels, u16 4
  MKDA: palette (1024 bytes) at rb+15, u32 pixel count (= w*h) at rb+15+1024, then w*h level-0 pixels
  MKD : u32 pixel_bytes at rb+15, pad to 0x80, palette, pad to 0x100, all mip levels
        (each level min(1)x min(1), swizzled), pixel_bytes rounded up to 4.
        size = end_of_pixels + 0x5A. Padding is the text "PAD128"; pad to 0x80, then one
        more 0x80 pad block.
"""
import struct

PAD = b"PAD128"


def _pad(buf, align=0x80):
    n = (-len(buf)) % align
    buf += (PAD * (n // len(PAD) + 1))[:n]


def swz_index(x, y, w, h):
    """NV2A Morton swizzle (same as recomp_unswizzle_idx in src/pc/recomp_gl.c)."""
    sx = sy = shift = 0
    i = 0
    while (1 << i) < w or (1 << i) < h:
        if (1 << i) < w:
            if x & (1 << i):
                sx |= 1 << shift
            shift += 1
        if (1 << i) < h:
            if y & (1 << i):
                sy |= 1 << shift
            shift += 1
        i += 1
    return sx | sy


def unswizzle(data, w, h):
    out = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            out[y * w + x] = data[swz_index(x, y, w, h)]
    return out


def swizzle(lin, w, h):
    out = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            out[swz_index(x, y, w, h)] = lin[y * w + x]
    return out


def header_fields(item):
    o = 1 + item[0]
    w, h, one, size = struct.unpack_from("<4I", item, o)
    rb = o + 93
    return o, w, h, size, rb


def is_texture(item):
    if len(item) < 0x80:
        return False
    o, w, h, size, rb = header_fields(item)
    if not (0 < w <= 2048 and 0 < h <= 2048) or w & (w - 1) or h & (h - 1):
        return False
    return item[o + 16:o + 18] == b"\xff\xff" and struct.unpack_from("<I", item, o + 20)[0] == 5


def decode_mkda(item):
    """-> dict(w, h, palette(1024 bytes), pixels(linear w*h indices), hdr(bytes up to rb+15))"""
    o, w, h, size, rb = header_fields(item)
    levels = item[rb + 12]
    assert levels == 1, "MKDA textures are expected to have one level"
    pal = item[rb + 15:rb + 15 + 1024]
    # a u32 pixel byte count sits between the palette and the pixels (same field as MKD's
    # pixel_bytes); reading it as pixels shifted every texel by 4 and scrambled the image
    npix = struct.unpack_from("<I", item, rb + 15 + 1024)[0]
    assert npix == w * h, ("unexpected MKDA pixel count", npix, w, h)
    pix = item[rb + 19 + 1024:rb + 19 + 1024 + w * h]
    assert len(pix) == w * h
    return {"w": w, "h": h, "palette": bytes(pal), "pixels": unswizzle(pix, w, h), "hdr": bytes(item[:rb + 15])}


def data_offsets(p):
    """p = end of the header (rb + 19) -> (palette offset, pixel offset). The loader pads to 0x80 before
    the palette, skips the rest of those 0x7F bytes after it and pads again, so the pixels start at 0x500,
    but at 0x580 when the texture's name has 17 letters or more."""
    pad = (-p) % 0x80
    q = p + pad + 1024 + 0x7F - pad
    return p + pad, q + (-q) % 0x80


def decode_mkd(item):
    o, w, h, size, rb = header_fields(item)
    levels = item[rb + 12]
    pixbytes = struct.unpack_from("<I", item, rb + 15)[0]
    p, q = data_offsets(rb + 19)
    pal = item[p:p + 1024]
    pix = item[q:q + w * h]
    return {"w": w, "h": h, "levels": levels, "pixbytes": pixbytes, "palette": bytes(pal),
            "pixels": unswizzle(pix, w, h), "pal_off": p, "pix_off": q, "hdr": bytes(item[:rb + 15])}


def _nearest_index(pal_rgb, cache, r, g, b):
    key = (r >> 2, g >> 2, b >> 2)
    hit = cache.get(key)
    if hit is not None:
        return hit
    best, bi = 1 << 30, 0
    for i, (pr, pg, pb) in enumerate(pal_rgb):
        d = (pr - r) ** 2 + (pg - g) ** 2 + (pb - b) ** 2
        if d < best:
            best, bi = d, i
    cache[key] = bi
    return bi


def build_mips(pixels, w, h, palette):
    """Box-filter each level in colour space, then map back to the shared palette."""
    pal = [(palette[i * 4], palette[i * 4 + 1], palette[i * 4 + 2], palette[i * 4 + 3]) for i in range(256)]
    pal_rgb = [p[:3] for p in pal]
    cache = {}
    levels = [bytes(pixels)]
    cur = [pal[i] for i in pixels]
    cw, ch = w, h
    while cw > 1 or ch > 1:
        nw, nh = max(1, cw // 2), max(1, ch // 2)
        nxt, idx = [], bytearray(nw * nh)
        for y in range(nh):
            for x in range(nw):
                xs = [min(cw - 1, 2 * x), min(cw - 1, 2 * x + 1)]
                ys = [min(ch - 1, 2 * y), min(ch - 1, 2 * y + 1)]
                px = [cur[yy * cw + xx] for yy in ys for xx in xs]
                c = tuple(sum(p[k] for p in px) // 4 for k in range(4))
                nxt.append(c)
                idx[y * nw + x] = _nearest_index(pal_rgb, cache, c[0], c[1], c[2])
        levels.append(bytes(idx))
        cur = [pal[i] for i in idx]  # filter the quantised level, like the shipped files
        cw, ch = nw, nh
    return levels


def encode_mkd(tex, hdr_template=None):
    """tex: dict from decode_mkda/decode_mkd. hdr_template: header bytes (up to rb+15) to keep
    the name / name buffer from; defaults to tex['hdr']."""
    w, h = tex["w"], tex["h"]
    hdr = bytearray(hdr_template or tex["hdr"])
    o = 1 + hdr[0]
    rb = o + 93
    hdr[o + 18:o + 20] = b"\x03\x18"
    hdr[o + 24] = 0x04
    flags = struct.unpack_from("<I", hdr, rb)[0] | 0x80
    struct.pack_into("<I", hdr, rb, flags)
    levels = build_mips(tex["pixels"], w, h, tex["palette"])
    hdr[rb + 12] = len(levels)
    struct.pack_into("<2H", hdr, rb + 7, w, h)    # 2nd copy of the size (D3D texture is made from it)
    struct.pack_into("<H", hdr, rb + 13, 4)
    pixbytes = sum(len(l) for l in levels)
    pixbytes4 = (pixbytes + 3) & ~3

    out = bytearray(hdr)
    out += struct.pack("<I", pixbytes4)
    pal_off, pix_off = data_offsets(len(out))
    _pad(out)
    assert len(out) == pal_off
    out += tex["palette"]
    out += (PAD * 22)[:pix_off - len(out)]
    lw, lh = w, h
    for lvl in levels:
        out += swizzle(lvl, lw, lh)
        lw, lh = max(1, lw // 2), max(1, lh // 2)
    out += b"\x00" * (pixbytes4 - pixbytes)
    end = len(out) - (pix_off - 0x500)
    struct.pack_into("<I", out, o + 12, end + 0x5A)
    _pad(out)
    if pix_off == 0x500:
        out += (PAD * 22)[:0x80]   # shipped items end with one extra 128-byte pad block (none for long names)
    return bytes(out)


def convert_item(mkda_item):
    return encode_mkd(decode_mkda(mkda_item))
