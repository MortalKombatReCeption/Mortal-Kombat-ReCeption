#!/usr/bin/env python3
"""Select-screen art for the GameCube-only fighters (Goro, Shao Kahn).

usage: gc_select.py <gc art/pselect.ssf> <in pselect.ssf> <out pselect.ssf>
       gc_select.py --alt <gc art/pselect.ssf> <xbox pselect.ssf> GORO|SHAOKAHN <out .ssf>
       gc_select.py --merge <other mod's pselect.ssf> <in> <out>
       gc_select.py --copy-from <older pselect.ssf with HEAD_GC_ items> <in> <out>

The GameCube pselect.ssf has the same layout as the Xbox one: sections 0 and 1 both hold
HEAD_<x> (64x64 portrait, picture in the top-left 62x46) and BODY_<x> (big body art for the
preview; section 0 256x256, section 1 128x256), here C8 with an RGB565 or RGB5A3 palette. The
bosses have no HEAD_<x>_LOCKED (they are never locked on the GameCube), so a darkened copy is made.
Each picture is written into a copy of one of Deception's own items of the same size (HEAD_BARAKA /
BODY_BARAKA of that section: 1 level, BGRA palette, swizzled pixels), so the format is exactly what
the select screen expects, and appended as HEAD_GC_<x>, HEAD_GC_<x>_LOCKED, BODY_GC_<x>.

<in> may already carry other mods' portraits (the deployed mods/da_select pselect.ssf): the items
are appended to it. A fighter's roster.ini names them with `portrait = HEAD_GC_<x>` and
`body = BODY_GC_<x>`; the game's pack offsets are refreshed from the file at startup
(recomp mod_refresh_packs). --alt writes the alternate costume's preview art (GameCube sections 27
body_shaokahn_alt.sec / 28 body_goro_alt.sec) as a one-section file for roster.ini `alt_body =`. A name missing from the loaded pselect.ssf just shows no picture.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]
import ces          # noqa: E402
import gc_mko       # noqa: E402
import gc_sec       # noqa: E402
import gc_tex       # noqa: E402
import mkda_tex     # noqa: E402
import mkd_model    # noqa: E402
import add_special  # noqa: E402

FIGHTERS = {"GORO": "GORO", "SHAO_KAHN": "SHAOKAHN"}   # GameCube name -> our name


def to_image(px):
    from PIL import Image
    im = Image.new("RGBA", (len(px[0]), len(px)))
    im.putdata([p for row in px for p in row])
    return im


def write_into(template, im):
    """RGBA picture -> copy of an Xbox single-level P8 item of the same size"""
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


def locked(im):
    from PIL import ImageEnhance
    g = im.convert("LA").convert("RGBA")
    return ImageEnhance.Brightness(g).enhance(0.3)


def copy_from(old_p, in_p, out_p, only="_GC_"):
    """carry HEAD_GC_* / BODY_GC_* items over from an older (installed) Xbox pselect.ssf
    (--merge: every picture the file doesn't have, e.g. from a custom fighter's own pselect.ssf)"""
    o = ces.top_chunks(open(old_p, "rb").read())
    d = open(in_p, "rb").read()
    T = ces.top_chunks(d)
    rep, n = {}, 0
    for si in (0, 1):
        have = {nm for t, nm, b in add_special.sec_items(T[si][1])}
        new = [(t, nm, b) for t, nm, b in add_special.sec_items(o[si][1])
               if only in nm and nm not in have]
        if new:
            rep[si] = add_special.sec_append(T[si][1], new)
            n += len(new)
    open(out_p, "wb").write(mkd_model.rebuild_ssf(d, rep) if rep else d)
    print("%s: %d portrait item(s) carried over from %s" % (out_p, n, old_p))


ALT_SECTION = {"SHAOKAHN": 27, "GORO": 28}


def alt_art(gc_p, psel_p, who, out_p):
    import mkda_portraits
    it = gc_sec.items(gc_mko.ssf_sections(gc_p)[ALT_SECTION[who]][1])
    im = to_image(gc_tex.decode_item(it[0][2])[3])
    d = open(psel_p, "rb").read()
    open(out_p, "wb").write(mkda_portraits.alt_ssf(d, ces.top_chunks(d)[3][1], im))
    print("%s: alternate select art of %s" % (out_p, who))


def main():
    if sys.argv[1] == "--alt":
        return alt_art(*sys.argv[2:6])
    if sys.argv[1] == "--merge":
        return copy_from(*sys.argv[2:5], only="")
    if sys.argv[1] == "--copy-from":
        return copy_from(*sys.argv[2:5])
    gc_p, in_p, out_p = sys.argv[1:4]
    g = gc_mko.ssf_sections(gc_p)
    d = open(in_p, "rb").read()
    T = ces.top_chunks(d)
    rep = {}
    for si in (0, 1):
        gi = {n: b for t, n, b in gc_sec.items(g[si][1])}
        xi = {n: b for t, n, b in add_special.sec_items(T[si][1])}
        new = []
        for gname, ours in FIGHTERS.items():
            if "HEAD_GC_" + ours in xi:
                continue                                 # already there (re-run)
            head = to_image(gc_tex.decode_item(gi["HEAD_" + gname])[3])
            body = to_image(gc_tex.decode_item(gi["BODY_" + gname])[3])
            new.append((2, "HEAD_GC_" + ours, write_into(xi["HEAD_BARAKA"], head)))
            new.append((2, "HEAD_GC_%s_LOCKED" % ours, write_into(xi["HEAD_BARAKA"], locked(head))))
            new.append((2, "BODY_GC_" + ours, write_into(xi["BODY_BARAKA"], body)))
        if new:
            rep[si] = add_special.sec_append(T[si][1], new)
    os.makedirs(os.path.dirname(os.path.abspath(out_p)), exist_ok=True)
    open(out_p, "wb").write(mkd_model.rebuild_ssf(d, rep) if rep else d)
    print("%s: %s" % (out_p, "added HEAD_GC_/BODY_GC_ for " + ", ".join(FIGHTERS.values()) if rep
                      else "already had the GameCube portraits"))


if __name__ == "__main__":
    main()
