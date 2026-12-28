#!/usr/bin/env python3
"""The lightning that runs over Raiden's body in MK: Deadly Alliance.
usage: raiden_light.py <mkda_rayden.ssf> <mkda rayden.ssf> <mkda alt_rayden.ssf> <out.ssf>

DA (0xDC700) puts a second mesh around him, made of seven strips (six on the second costume), and plays a
16-picture lightning sequence on each at random moments. Here the mesh becomes the sh_ models BODYLIGHT and
BODYLIGHT_A, one texture RD_LIGHTENING00 holds the 16 pictures (4 x 4), and v = 8 * strip + 0..1 tells the strips apart.
His startup scripts start it with native 52 op 0xE9 (src/recomp/classic.inc.c cl_light); the pictures are
picked in recomp_host.c kham_vertex (kind 5).
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces          # noqa: E402
import mkd_model    # noqa: E402
import mkda_rw      # noqa: E402
import mkda_tex     # noqa: E402
import add_special  # noqa: E402
import cyrax_moves as cy   # noqa: E402
import kano_moves as ka    # noqa: E402

NAME, HOST, OP = "rd_lightening00", 52, 0xE9          # as long as DA's own name, bodylightning00
FIRST, N = 35, 16                          # DA weapon section: item 34 is the empty picture, 35..50 the lightning


def atlas(items):
    """-> (palette, pixels) of a 256 x 256 P8 texture with the 16 pictures"""
    from PIL import Image
    sheet = Image.new("RGBA", (256, 256))
    for k in range(N):
        t = mkda_tex.decode_mkda(bytes(items[FIRST + k][2]))
        assert (t["w"], t["h"]) == (64, 64), (k, t["w"], t["h"])
        p = t["palette"]
        px = b"".join(bytes((p[4 * i + 2], p[4 * i + 1], p[4 * i], p[4 * i + 3])) for i in t["pixels"])
        sheet.paste(Image.frombytes("RGBA", (64, 64), px), (64 * (k & 3), 64 * (k >> 2)))
    q = sheet.quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    pal = q.getpalette("RGBA")
    pal += [0] * (1024 - len(pal))
    return b"".join(bytes((pal[i + 2], pal[i + 1], pal[i], pal[i + 3])) for i in range(0, 1024, 4)), q.tobytes()


def shell(item):
    """the clump with one texture name and the strip number in v"""
    src = mkda_rw.parse_clump(item)
    g, = src["geos"]
    tag = lambda m: struct.unpack_from("<I", m["raw"], m["raw"].find(struct.pack("<I", 0x895303)) + 16)[0] & 0xFF
    strip_of = {}
    for mi, s in g.meshes:
        for v in s:
            t = tag(g.mats[mi]) - 1
            assert strip_of.setdefault(v, t) == t, "a vertex in two strips"
    uv = []
    for v, (a, b) in enumerate(g.uv[0]):
        a, b = min(max(a - int(a), 0.0), 1.0), min(max(b, 0.0), 1.0)
        uv.append((0.01 + 0.98 * a, 8.0 * strip_of.get(v, 0) + 0.01 + 0.98 * b))
    g.uv[0] = uv
    for m in g.mats:
        m["tex"] = NAME
    return src, len(set(strip_of.values()))


def main(fp, sp, ap, outp):
    d = open(fp, "rb").read()
    body = lambda p: ces.top_chunks(open(p, "rb").read())[0][1]
    frames = ces.nested_items(ces.top_chunks(open(sp, "rb").read())[2][1])[1]
    shc = next(i for i, (k, c) in enumerate(ces.top_chunks(d)) if c[:4] == b" CES" and k == 2
               and any(n == "WEAPON" for t, n, b in add_special.sec_items(c)))
    sh = ces.top_chunks(d)[shc][1]
    items = add_special.sec_items(sh)
    tmpl = [b for t, n, b in items if n == "WEAPON"][0]
    n3 = sum(1 for t, n, b in items if t == 3)
    new = []
    for name, p in (("BODYLIGHT", sp), ("BODYLIGHT_A", ap)):
        it = bytes(ces.nested_items(body(p))[1][3][2])
        src, n = shell(it)
        model, info = mkd_model.build_item(tmpl, it, src_skeleton=True, src=src, log=lambda *a: None)
        model = bytearray(mkd_model.copy_translucent(model, it)[0])
        struct.pack_into("<2I", model, 0, n3, n3)
        new.append((4, name, bytes(model)))
        print("  %s: %d vertices, %d strips" % (name, info["nv"], n))
    pal, px = atlas(frames)
    own = next(bytes(b) for t, x, b in ces.nested_items(body(sp))[1] if mkda_tex.is_texture(bytes(b)) and ces.name_of(bytes(b)) == "bodylightning00")
    tex = mkda_tex.decode_mkda(own.replace(b"bodylightning00", NAME.encode()))
    tex.update(w=256, h=256, palette=pal, pixels=px)
    new.append((3, NAME.upper(), mkda_tex.encode_mkd(tex)))
    mk, m = add_special.main_module(d)
    ka.hook_startup(m, "raiden_light", cy.ins(HOST, OP), first=True)
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, {mk: m.build(), shc: add_special.sec_append(sh, new)}))


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
