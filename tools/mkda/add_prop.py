#!/usr/bin/env python3
"""Add an unskinned MKDA prop model (e.g. Cyrax's bomb, MKDA cyrax.ssf chunk 2 item 5) to a
fighter's sh_ section (top chunk 2) under a new name, with its textures.
usage: add_prop.py <fighter.ssf> <mkda.ssf> <mkda chunk> <mkda item> <NAME> <out.ssf> [--with <donor.ssf>:<ITEM> ...]
--with copies a named sh_ item (chunk 2) of a Deception fighter as it is, e.g. scorpion.ssf:ROPE
(the type-2 texture the spear rope emitter looks up).
--mkda-tex <item>:<NAME> re-encodes another MKDA texture item of the same chunk as a type-2 item
NAME (Mavado's rope sprite: --mkda-tex 7:ROPE).
Item and NAME '-' = no model, only the --with / --mkda-tex items.
The model is written like Ermac's PROJECTILE (mkd_model.build_static_item, prelit stride 28: projectile
models are drawn unlit, a lit-only prop came out black; no skin),
its MKDA textures are re-encoded (mkda_tex) and appended as type-3 items named after their
internal names, and the model's first/last texture words point at them. A script then starts it
as a projectile model by name (n1230 arg 2).
"""
import os
import struct
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces          # noqa: E402
import mkd_model    # noqa: E402
import mkda_tex     # noqa: E402
import mkda_rw      # noqa: E402
import add_special  # noqa: E402

ORIG = os.path.join(HERE, "..", "..", "orig", "mkd", "art")


def static_template():
    d = open(os.path.join(ORIG, "ermac.ssf"), "rb").read()
    for k, c in ces.top_chunks(d):
        if c[:4] != b" CES":
            continue
        try:
            for t, n, b in add_special.sec_items(c):
                if n == "PROJECTILE":
                    return b
        except Exception:
            continue
    raise SystemExit("PROJECTILE template not found in ermac.ssf")


def main():
    fp, sp, chunk, item, name, outp = sys.argv[1:7]
    withs = []
    rest = sys.argv[7:]
    S0 = ces.top_chunks(open(sp, "rb").read())
    while rest:
        if rest[0] == "--mkda-tex" and len(rest) >= 2:
            ti, tn_ = rest[1].split(":", 1)
            tb = ces.nested_items(S0[int(chunk)][1])[1][int(ti)][2]
            withs.append((2, tn_, mkda_tex.encode_mkd(mkda_tex.decode_mkda(tb))))
            rest = rest[2:]
            continue
        if rest[0] != "--with" or len(rest) < 2:
            raise SystemExit(__doc__)
        dp, dn = rest[1].rsplit(":", 1)
        if not os.path.isabs(dp) and not os.path.exists(dp):
            dp = os.path.join(ORIG, dp)
        dd = ces.top_chunks(open(dp, "rb").read())[2][1]
        hit = [(t, n, b) for t, n, b in add_special.sec_items(dd) if n == dn]
        if not hit:
            raise SystemExit("%s has no sh_ item %s" % (dp, dn))
        withs.append(hit[0])
        rest = rest[2:]
    d = open(fp, "rb").read()
    T = ces.top_chunks(d)
    sh = T[2][1]
    items = add_special.sec_items(sh)
    if any(n == name for t, n, b in items):
        raise SystemExit("%s already has %s" % (fp, name))
    for t, n, b in withs:
        if any(x == n for tt, x, bb in items):
            raise SystemExit("%s already has %s" % (fp, n))
    if item == "-":                      # textures only (Hsu Hao's klap sprites)
        open(outp, "wb").write(mkd_model.rebuild_ssf(d, {2: add_special.sec_append(sh, withs)}))
        print("%s; wrote %s" % (", ".join("%s (type %d)" % (n, t) for t, n, b in withs), outp))
        return
    S = ces.top_chunks(open(sp, "rb").read())
    sitems = ces.nested_items(S[int(chunk)][1])[1]
    src = sitems[int(item)][2]
    geos = mkda_rw.parse_clump(src)["geos"]
    if len(geos) != 1:
        raise SystemExit("expected one geometry, found %d" % len(geos))
    g = geos[0]
    texs = []
    for m in g.mats:
        if m["tex"] and m["tex"] not in texs:
            texs.append(m["tex"])
    model, info = mkd_model.build_static_item(static_template(), g, log=lambda *a: None)
    model = bytearray(model)
    have = {ces.name_of(b) for t, n, b in items if t == 3}
    n3 = sum(1 for t, n, b in items if t == 3)
    new = []
    for tn in texs:
        if tn in have:
            raise SystemExit("texture %s already in the section" % tn)
        b = [b for t, x, b in sitems if mkda_tex.is_texture(b) and ces.name_of(b) == tn]
        if not b:
            raise SystemExit("MKDA texture %s not found in chunk %s" % (tn, chunk))
        new.append((3, tn.upper(), mkda_tex.encode_mkd(mkda_tex.decode_mkda(b[0]))))
    struct.pack_into("<2I", model, 0, n3, n3 + len(new) - 1)
    sec = add_special.sec_append(sh, [(4, name, bytes(model))] + new + withs)
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, {2: sec}))
    print("%s <- MKDA chunk %s item %s: %d verts, textures %s (type-3 items %d..%d)%s; wrote %s"
          % (name, chunk, item, info["nv"], texs, n3, n3 + len(new) - 1,
             "".join(" + %s (type %d)" % (n, t) for t, n, b in withs), outp))


if __name__ == "__main__":
    main()
