#!/usr/bin/env python3
"""costume_tex.py <fighter.ssf> <out.ssf> <colour set> <TEXTURE>=<picture.png>[@<alpha from.png>] ...

Puts pictures into the body textures of one colour set: 0 = main, 1 = second colours (what player 2 wears
in a mirror match). The picture is scaled to the texture's size. @<png>: take the alpha (cut-out edges)
from that picture instead, for pictures saved without it (paint programs often drop it)."""
import os
import sys
import math
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mkda"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gc"))
from PIL import Image
import ces
import mkd_geo
import mkd_model
import gc_tex


def main(a):
    if len(a) < 4:
        raise SystemExit(__doc__)
    d = open(a[0], "rb").read()
    ch = int(a[2])
    want = {}
    for spec in a[3:]:
        name, pic = spec.split("=", 1)
        alpha = None
        if "@" in pic:
            pic, alpha = pic.split("@", 1)
        want[name.lower()] = (name, pic, alpha)
    sec = ces.top_chunks(d)[ch][1]
    rep = {}
    for i, (t, x, b) in enumerate(ces.nested_items(sec)[1]):
        if t != 3 or not b:
            continue
        nm = b[1:1 + b[0]].split(b"\0")[0].decode("latin1")
        if nm.lower() not in want:
            continue
        _, pic, alpha = want.pop(nm.lower())
        w, h, _rgba = mkd_geo.texture_rgba(b)
        im = Image.open(pic).convert("RGBA").resize((w, h), Image.LANCZOS)
        if alpha:
            im.putalpha(Image.open(alpha).convert("RGBA").resize((w, h), Image.LANCZOS).getchannel("A"))
        px = [[im.getpixel((xx, yy)) for xx in range(w)] for yy in range(h)]
        rep[i] = gc_tex.to_xbox_item(nm, w, h, px, b)
        print("colour set %d: %s <- %s (%dx%d)" % (ch, nm, os.path.basename(pic), w, h))
    if want:
        raise SystemExit("no such texture in colour set %d: %s" % (ch, ", ".join(v[0] for v in want.values())))
    open(a[1], "wb").write(mkd_model.rebuild_ssf(d, {ch: mkd_model.rebuild_section(sec, rep)}))


if __name__ == "__main__":
    main(sys.argv[1:])
