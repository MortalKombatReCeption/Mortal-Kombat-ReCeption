#!/usr/bin/env python3
"""MK: Armageddon (Wii) art -> MK: Deception (Xbox) items: textures, models, animations.

Same containers as the GameCube Deception files (tools/gc) with these differences:
  * texture items start with an extra u32 0; every one is GX C8 with a 256 x u16 palette after the
    pixels. A GX descriptor `22|23 04, u16 w, u16 h, 08 01 09 <palette format>` is followed by 8 bytes,
    then filler up to a 32-byte boundary, then the pixels.
  * models: the geometry Struct's own size is wrong (gc_model walks the chunks one by one).
  * animations are `MKA\\x0b` = the GameCube's `MKA\\x03` layout.
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import gc_mka       # noqa: E402
import gc_tex       # noqa: E402
import gc_fighter   # noqa: E402
import mkd_model    # noqa: E402
from gc_sec import items as gc_items  # noqa: E402

DESC = re.compile(rb"[\x21-\x23]\x04(..)(..)\x08\x01\x09(.)", re.S)


def tex_name(item):
    return item[5:5 + item[4]].decode("latin1")


def decode_texture(item):
    """-> (internal name, w, h, rows of RGBA)"""
    L = item[4]
    w, h = struct.unpack_from(">2I", item, 5 + L)
    for m in DESC.finditer(item, 0, 0x200):
        if struct.unpack(">2H", m.group(1) + m.group(2)) == (w, h):
            break
    else:
        raise ValueError("no GX descriptor")
    off = m.start() + 18
    off += -off % 32
    size = ((w + 7) // 8) * ((h + 3) // 4) * 32
    px = gc_tex.decode_c8(item[off:off + size], item[off + size:off + size + 512], w, h, m.group(3)[0])
    return tex_name(item), w, h, px


def textures(its):
    """{item index: (internal name, w, h, rows)} with `<name>_alpha` partners merged in"""
    out = {}
    for i, (t, n, b) in enumerate(its):
        if t in (2, 3) and b:
            out[i] = decode_texture(b)
    by = {v[0]: v for v in out.values() if v[0]}
    for i, (n, w, h, px) in list(out.items()):
        a = by.get(n + "_alpha") if n else None
        if a and a[1:3] == (w, h):
            out[i] = (n, w, h, gc_tex.merge_alpha(px, a[3]))
    return out


def xbox_texture(tex, template, name=None):
    n, w, h, px = tex
    if w < 16 or h < 16:                        # Deception's items are 16 x 16 or bigger
        W, H = max(w, 16), max(h, 16)
        px = [[px[y * h // H][x * w // W] for x in range(W)] for y in range(H)]
        w, h = W, H
    return gc_tex.to_xbox_item(n if name is None else name, w, h, px, template)


def tinted(tex, f):
    n, w, h, px = tex
    return (n, w, h, [[f(*p) for p in row] for row in px]) if f else tex


def anim(b):
    assert b[:3] == b"MKA"
    return gc_mka.convert(b"MKA\x03" + b[4:])


def body_section(sec, donors, log=print, recolour=None):
    """Wii body section (FACEDAM, COSTUME, REFLECT, textures) -> Xbox section"""
    its = gc_items(sec)
    recolour = recolour or {}                   # {internal texture name: f(r, g, b, a) -> pixel}
    rep = {i: xbox_texture(tinted(v, recolour.get(v[0])), donors.tex_tmpl) for i, v in textures(its).items()}
    for i, (t, n, b) in enumerate(its):
        if t == 4:
            tmpl, stride = (donors.fallback_models["REFLECT"], 22) if n == "REFLECT" else (donors.body_tmpl, 86)
            rep[i], info = gc_fighter.convert_model(b, tmpl, None if n == "REFLECT" else donors.static_tmpl, stride)
            log("  model %s: %d verts, %d tris" % (n, info["nv"], len(info["tris"])))
        elif t == 1:
            rep[i] = b"".join(b[k:k + 4][::-1] for k in range(0, len(b) - 3, 4))
    return mkd_model.rebuild_section(gc_fighter.le_section(sec), rep)


def anim_section(sec, log=print):
    its = gc_items(sec)
    return mkd_model.rebuild_section(gc_fighter.le_section(sec), {i: anim(b) for i, (t, n, b) in enumerate(its) if b[:3] == b"MKA"})
