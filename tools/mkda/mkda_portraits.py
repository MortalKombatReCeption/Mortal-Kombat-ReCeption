#!/usr/bin/env python3
"""Select-screen portraits for the imported MK: Deadly Alliance fighters.

usage: mkda_portraits.py <mkda pselart.ssf> <mkd art/pselect.ssf> <out mod dir>

MKDA pselart.ssf top chunk 0 items 3..44 are 21 portrait pairs (64x64 P8, lit + dark), in the
order of PAIRS below (identified by eye; '?' = less sure). MKD's select screen looks portraits up
by name in art/pselect.ssf sections 0 and 1 (HEAD_<x> / HEAD_<x>_LOCKED, 64x64 P8 type-2 items).
This converts every pair (mkda_tex: MKDA -> MKD texture item, internal name set) and appends them
to both sections as HEAD_DA_<x> / HEAD_DA_<x>_LOCKED (own prefix: Deception has its own HEAD_
textures for Scorpion, Kenshi...). Writes:
  <out>/files/art/pselect.ssf   (the game's pack offsets are refreshed from it at startup,
                                 recomp mod_refresh_packs)
  <out>/roster.ini              [portraits] / [bodies] for the built-in MKDA fighters, ids 30-40

Top chunks 0/1 also hold the big select art (BODIES: head piece + body piece), converted to
BODY_DA_<x> (section 0: 256x256 bust, section 1: 128x256 figure, like Deception's BODY_<x>).
  <out>/mod.ini
Top chunks 2-22 hold the same two pieces for the alternate costumes (ALT_BODIES, order = the reversed
psel_vs_alt_* names in the MKDA executable):
  <out>/files/art/body_da_<x>_alt.ssf   one section body_da_<x>_alt.sec with one 256x256 item BODY_ALT,
                                 like pselect.ssf's body_<x>_alt.sec; roster.ini [alt_bodies]
New fighters name theirs with `portrait = HEAD_DA_<x>` / `alt_body = body_da_<x>_alt` in their own
roster.ini.
"""
import os
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mkda_tex     # noqa: E402
import mkd_model    # noqa: E402
import add_special  # noqa: E402

# MKDA pselart chunk 0 item of the lit portrait (dark twin = item + 1) -> name
PAIRS = {3: "SCORPION", 5: "LIMEI", 7: "KENSHI", 9: "JAX", 11: "NITARA", 13: "QUANCHI",
         15: "SHANGTSUNG", 17: "SONYA", 19: "SUBZERO", 21: "CYRAX", 23: "CAGE", 25: "KANO",
         27: "KITANA", 29: "KUNGLAO", 31: "RAIDEN", 33: "FROST", 35: "DRAHMIN", 37: "MAVADO",
         39: "HSUHAO", 41: "BORAICHO", 43: "REPTILE"}
# Deception's built-in MKDA fighters (master table ids 30-40)
BUILTIN = {30: "JAX", 31: "RAIDEN", 32: "QUANCHI", 33: "KUNGLAO", 34: "CAGE", 35: "SONYA",
           36: "NITARA", 37: "SHANGTSUNG", 38: "FROST", 39: "KITANA", 40: "DRAHMIN"}
# Shang Tsung wears his MKDA ALTERNATE outfit in Deception, so the alternate costume (builtin/build_costumes.py) is
# MKDA's main one and his two big pictures swap places. (Kitana also wears MKDA's alt_kitana.ssf, but MKDA's
# select art already had her the other way round: main picture = the masked blue outfit. Kung Lao is the
# reverse: his main costume is the one drawn with the hat, MKDA's alternate picture.)
SWAPPED = ("SHANGTSUNG", "KUNGLAO")


# MKDA portraits fill only the bottom-left 52x52 of their 64x64 texture (black above / right);
# Deception's HEAD_ textures fill the top-left 62x46 and the select grid shows the whole texture.
SRC_BOX = (0, 12, 52, 51)        # picture area, cut to MKD's 4:3 (faces are near the top)
DST_SIZE = (62, 46)


def convert(b, template):
    """MKDA portrait item -> MKD HEAD_ item: the picture area scaled into MKD's layout, written into
    a copy of one of Deception's own HEAD_ items (1 level, palette at pal_off, swizzled 64x64 pixels
    at pix_off, 5504 bytes) so the format is exactly what the select screen expects."""
    from PIL import Image
    tx = mkda_tex.decode_mkda(b)
    pal = tx["palette"]
    src = Image.new("RGB", (tx["w"], tx["h"]))
    src.putdata([tuple(pal[4 * p:4 * p + 3][::-1]) for p in tx["pixels"][:tx["w"] * tx["h"]]])
    img = Image.new("RGB", (64, 64))
    img.paste(src.crop(SRC_BOX).resize(DST_SIZE, Image.LANCZOS), (0, 0))
    q = img.quantize(256)
    qp = (q.getpalette() + [0] * 768)[:768]
    t = mkda_tex.decode_mkd(template)
    out = bytearray(template)
    out[t["pal_off"]:t["pal_off"] + 1024] = b"".join(bytes([qp[3 * i + 2], qp[3 * i + 1], qp[3 * i], 255]) for i in range(256))
    out[t["pix_off"]:t["pix_off"] + 4096] = mkda_tex.swizzle(bytes(q.getdata()), 64, 64)
    return bytes(out)


# MKDA pselart big select art: a 256x128 head piece + the 256x256 body piece under it (chunk, item of
# the head piece; body = item + 1), identified by eye.
BODIES = {(0, 45): "SCORPION", (0, 47): "SUBZERO", (0, 49): "KENSHI", (1, 8): "BORAICHO", (0, 51): "DRAHMIN", (0, 53): "KITANA", (0, 55): "MAVADO", (0, 57): "QUANCHI", (0, 59): "KANO",
          (0, 61): "CAGE", (0, 63): "CYRAX", (0, 65): "HSUHAO", (1, 0): "FROST", (1, 2): "SHANGTSUNG",
          (1, 4): "RAIDEN", (1, 6): "KUNGLAO", (1, 10): "SONYA", (1, 12): "JAX", (1, 14): "REPTILE",
          (1, 16): "NITARA"}


# alternate-costume art: pselart top chunk 2 + index, items 0 (head piece) and 1 (body piece)
ALT_BODIES = ("KENSHI CAGE CYRAX JAX KANO KITANA KUNGLAO LIMEI BORAICHO QUANCHI RAIDEN REPTILE SCORPION "
              "SHANGTSUNG SONYA FROST SUBZERO NITARA DRAHMIN MAVADO HSUHAO").split()


# Fighters MKDA has no select art for: pictures supplied with the tools (tools/mkda/select_pics/),
# name -> (64x64 portrait, 256x256 bust). Written as HEAD_DA_<x> (+ _LOCKED) and BODY_DA_<x>.
PICS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "select_pics")
EXTRA_PICS = {"BLAZE": ("blaze_head.png", "blaze_body.png")}


def head_from_image(im, template):
    """64x64 RGBA picture -> HEAD_ item in Deception's layout (picture in the top-left 62x46).
    A picture already in that layout (black below / right of it, like HEAD_ art cut from the game)
    is taken by its non-black area; any other picture is cut to 4:3. The rest of the 64x64 repeats
    the picture's edge pixels: the grid square shows a little more than 62x46, and black there
    showed up as a bar under the portrait."""
    from PIL import Image
    im = im.convert("RGBA")
    w, h = im.size
    bg = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    bg.alpha_composite(im)
    box = bg.convert("RGB").point(lambda v: 255 if v > 8 else 0).getbbox() or (0, 0, w, h)
    bw, bh = box[2] - box[0], box[3] - box[1]
    if abs(bw / bh - DST_SIZE[0] / DST_SIZE[1]) > 0.15:          # not cut yet: 4:3, faces sit high
        ch = bw * 3 // 4
        top = box[1] + max(0, (bh - ch) // 3)
        box = (box[0], top, box[2], top + ch)
    pic = bg.crop(box).resize(DST_SIZE, Image.LANCZOS)
    img = Image.new("RGBA", (64, 64))
    img.paste(pic, (0, 0))
    img.paste(pic.crop((DST_SIZE[0] - 1, 0, DST_SIZE[0], DST_SIZE[1])).resize((64 - DST_SIZE[0], DST_SIZE[1])), (DST_SIZE[0], 0))
    img.paste(img.crop((0, DST_SIZE[1] - 1, 64, DST_SIZE[1])).resize((64, 64 - DST_SIZE[1])), (0, DST_SIZE[1]))
    return body_item(template, img)


def locked_image(im):
    from PIL import ImageEnhance
    return ImageEnhance.Brightness(im.convert("LA").convert("RGBA")).enhance(0.3)


def extra_pics():
    """[(name, portrait image, bust image)] for EXTRA_PICS whose files exist"""
    from PIL import Image
    out = []
    for nm, (hp, bp) in EXTRA_PICS.items():
        hp, bp = os.path.join(PICS_DIR, hp), os.path.join(PICS_DIR, bp)
        if os.path.exists(hp) and os.path.exists(bp):
            out.append((nm, Image.open(hp).convert("RGBA"), Image.open(bp).convert("RGBA").resize((256, 256), Image.LANCZOS)))
    return out


def alt_ssf(psel, sec, im):
    """pselect.ssf bytes + its alt section + 256x256 RGBA picture -> one-section .ssf with that BODY_ALT"""
    import struct
    n, size = struct.unpack_from("<I", psel, 0x10)[0], len(sec)
    item = [b for t, nm, b in add_special.sec_items(sec) if nm == "BODY_ALT"][0]
    at = sec.index(item)
    sec = sec[:at] + body_item(item, im) + sec[at + len(item):]
    assert len(sec) == size and n > 3
    out = bytearray(psel[:0x20]) + struct.pack("<4I", 0x800, size, 0, 1)
    struct.pack_into("<I", out, 0x10, 1)
    out += b"\0" * (0x800 - len(out)) + sec
    out += b"\0" * (-len(out) % 0x800)
    struct.pack_into("<I", out, 0x18, len(out))
    return bytes(out)


def mkda_image(b):
    from PIL import Image
    t = mkda_tex.decode_mkda(b)
    pal, px = t["palette"], t["pixels"][:t["w"] * t["h"]]
    return Image.frombytes("RGBA", (t["w"], t["h"]),
                           bytes(c for p in px for c in (pal[4 * p + 2], pal[4 * p + 1], pal[4 * p], pal[4 * p + 3])))


def body_images(head, body):
    """MKDA 256x384 figure -> (256x256 bust for pselect section 0, 128x256 figure for section 1),
    framed like Deception's own BODY_ art (bust: head ~35 px from the top, cut at the waist;
    figure: whole picture, feet at the bottom)."""
    from PIL import Image
    fig = Image.new("RGBA", (256, 384))
    fig.paste(head, (0, 0))
    fig.paste(body, (0, 128))
    bust = Image.new("RGBA", (256, 256))
    b = fig.crop((0, 0, 256, 256)).resize((232, 232), Image.LANCZOS)
    bust.paste(b, (12, 24), b)
    full = Image.new("RGBA", (128, 256))
    f = fig.resize((128, 192), Image.LANCZOS)
    full.paste(f, (0, 64), f)
    return bust, full


def body_item(template, im):
    """RGBA picture -> copy of Deception's BODY_ item of the same size (1 level, BGRA palette)"""
    t = mkda_tex.decode_mkd(template)
    w, h = t["w"], t["h"]
    assert im.size == (w, h), (im.size, w, h)
    q = im.quantize(colors=256, method=2)       # FASTOCTREE keeps alpha
    pal = ((q.getpalette(rawmode="RGBA") or []) + [0] * 1024)[:1024]
    out = bytearray(template)
    out[t["pal_off"]:t["pal_off"] + 1024] = b"".join(
        bytes((pal[4 * i + 2], pal[4 * i + 1], pal[4 * i], pal[4 * i + 3])) for i in range(256))
    out[t["pix_off"]:t["pix_off"] + w * h] = mkda_tex.swizzle(bytes(q.getdata()), w, h)
    return bytes(out)


def main():
    src_p, psel_p, out = sys.argv[1:4]
    src_chunks = ces.top_chunks(open(src_p, "rb").read())
    items = ces.nested_items(src_chunks[0][1])[1]
    chunk_items = {0: items, 1: ces.nested_items(src_chunks[1][1])[1]}
    d = open(psel_p, "rb").read()
    T = ces.top_chunks(d)
    tmpl = [b for t, n, b in add_special.sec_items(T[0][1]) if n == "HEAD_BARAKA"][0]
    new = []
    for i, nm in PAIRS.items():
        new.append((2, "HEAD_DA_" + nm, convert(items[i][2], tmpl)))
        new.append((2, "HEAD_DA_%s_LOCKED" % nm, convert(items[i + 1][2], tmpl)))
    extra = extra_pics()
    for nm, head, _ in extra:
        new.append((2, "HEAD_DA_" + nm, head_from_image(head, tmpl)))
        new.append((2, "HEAD_DA_%s_LOCKED" % nm, head_from_image(locked_image(head), tmpl)))
    rep = {}
    alt_at = {nm: ces.nested_items(src_chunks[2 + i][1])[1] for i, nm in enumerate(ALT_BODIES)}
    main_at = {}
    for (c, i), nm in BODIES.items():
        main_at[nm] = chunk_items[c][i:i + 2]
        if nm in SWAPPED:
            main_at[nm], alt_at[nm] = alt_at[nm], main_at[nm]
    for k in (0, 1):
        tb = [b for t, n, b in add_special.sec_items(T[k][1]) if n == "BODY_BARAKA"][0]
        bodies = []
        for (c, i), nm in BODIES.items():
            it = main_at[nm]
            bust, full = body_images(mkda_image(it[0][2]), mkda_image(it[1][2]))
            bodies.append((2, "BODY_DA_" + nm, body_item(tb, bust if k == 0 else full)))
        for nm, _, bust in extra:
            from PIL import Image
            full = Image.new("RGBA", (128, 256))
            f = bust.resize((128, 128), Image.LANCZOS)
            full.paste(f, (0, 128), f)
            bodies.append((2, "BODY_DA_" + nm, body_item(tb, bust if k == 0 else full)))
        rep[k] = add_special.sec_append(T[k][1], new + bodies)
    os.makedirs(os.path.join(out, "files", "art"), exist_ok=True)
    open(os.path.join(out, "files", "art", "pselect.ssf"), "wb").write(mkd_model.rebuild_ssf(d, rep))
    for i, nm in enumerate(ALT_BODIES):
        if nm not in BODIES.values():
            continue                    # Deception has the fighter with his own art
        it = alt_at[nm]
        bust = body_images(mkda_image(it[0][2]), mkda_image(it[1][2]))[0]
        open(os.path.join(out, "files", "art", "body_da_%s_alt.ssf" % nm.lower()), "wb").write(alt_ssf(d, T[3][1], bust))
    lines = ["; select-screen portraits from MK: Deadly Alliance (tools/mkda/mkda_portraits.py)",
             "; for Deception's built-in MKDA fighters; imported fighters name theirs in their own roster.ini",
             "[portraits]"] + ["%d = HEAD_DA_%s" % (i, n) for i, n in sorted(BUILTIN.items())] + \
            ["", "; big preview art next to the grid", "[bodies]"] + \
            ["%d = BODY_DA_%s" % (i, n) for i, n in sorted(BUILTIN.items()) if n in BODIES.values()] + \
            ["", "; the same for the alternate costumes", "[alt_bodies]"] + \
            ["%d = body_da_%s_alt" % (i, n.lower()) for i, n in sorted(BUILTIN.items()) if n in BODIES.values()]
    open(os.path.join(out, "roster.ini"), "w").write("\n".join(lines) + "\n")
    open(os.path.join(out, "mod.ini"), "w").write(
        "[mod]\nname = MK: Deadly Alliance select portraits\nauthor = tools/mkda/mkda_portraits.py\nversion = 0.1\n"
        "description = Deadly Alliance portraits (from your own disc) for the fighters on select page 2.\n")
    print("%d portraits (+ locked twins) added to pselect.ssf sections 0 and 1 -> %s" % (len(PAIRS), out))


if __name__ == "__main__":
    main()
