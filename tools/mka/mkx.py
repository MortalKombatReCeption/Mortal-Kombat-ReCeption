#!/usr/bin/env python3
"""MK: Armageddon (Xbox) file formats -> MK: Deception (Xbox).

Models are in Deception's own format. Textures carry one extra u32 in front. Animations are version 0x0b of
the same record. Script modules: to_be() turns one into the Wii byte order that mk7.py reads; native numbers
are in mk7x_natives.json.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import add_special   # noqa: E402
import mkd_model     # noqa: E402
import mkda_tex      # noqa: E402


def to_be(c):
    h = struct.unpack_from("<8I", c, 0)
    nfunc, csz, nsz, ssz, dsz, s58, nproc, dtsz = h

    def sw(b):
        n = len(b) // 4
        return struct.pack(">%dI" % n, *struct.unpack("<%dI" % n, b[:4 * n])) + b[4 * n:]
    p = 0x20 + 4 * nfunc
    for i in range(nfunc):
        p += 20 + 4 * struct.unpack_from("<I", c, p + 16)[0]
    p += 4 * nproc
    for i in range(nproc):
        p += 20 + 4 * struct.unpack_from("<I", c, p + 16)[0]
    q = p + nsz + ssz + dsz
    return sw(c[:p]) + c[p:q] + sw(c[q:q + dtsz]) + sw(c[q + dtsz:q + dtsz + csz])


def texture(b):
    """Armageddon texture item -> Deception texture item"""
    c = b[4:]
    rb = mkda_tex.header_fields(c)[4]
    end = rb + 19
    p1, q1 = mkda_tex.data_offsets(end)
    p0, q0 = mkda_tex.data_offsets(end + 4)
    pad = lambda n: (b"PAD128" * (n // 6 + 1))[:n]
    out = c[:end] + pad(p1 - end) + b[p0:p0 + 1024]
    out += pad(q1 - len(out)) + b[q0:]
    return out


def anim(b):
    return b"MKA\x03" + b[4:] if b[:3] == b"MKA" else b


def section(sec):
    """art section (body, weapon / effects)"""
    rep = {i: texture(b) for i, (t, n, b) in enumerate(add_special.sec_items(sec)) if t in (2, 3)}
    out = mkd_model.rebuild_section(sec, rep)
    return out[:8] + bytes(4) + out[12:]          # 2 in Armageddon: Deception's loader then skips the name table


def envmap(sec):
    """Armageddon flags some body materials as environment-mapped (MK material extension 0x895303 word 0 bit 31,
    word 1 bit 0x10000000) without the texture chunk Deception's reader then expects: drawing them crashed
    (0x1EEA89). Cleared in place."""
    import re
    b = bytearray(sec)
    for m in re.finditer(rb"\x03\x53\x89\x00", sec):
        o = m.start()
        if len(b) < o + 20 or struct.unpack_from("<I", b, o + 8)[0] & 0xFFFF != 0xFFFF:
            continue
        w0, w1 = struct.unpack_from("<2I", b, o + 12)
        if w0 >> 31 and w0 & 0xFFFF == 5:
            struct.pack_into("<2I", b, o + 12, w0 & 0x7FFFFFFF, w1 & ~0x10000000)
    return bytes(b)


def image(b):
    """Armageddon texture item -> PIL image"""
    from PIL import Image
    t = mkda_tex.decode_mkd(texture(b))
    p = t["palette"]
    im = Image.new("RGBA", (t["w"], t["h"]))
    im.putdata([(p[4 * x + 2], p[4 * x + 1], p[4 * x], p[4 * x + 3]) for x in t["pixels"][:t["w"] * t["h"]]])
    return im
