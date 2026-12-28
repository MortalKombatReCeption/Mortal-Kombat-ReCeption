#!/usr/bin/env python3
"""Give an imported fighter his own MK: Deadly Alliance blood.
usage: da_blood.py <fighter.ssf> <mkda.ssf> <out.ssf>

Both games keep the blood sprites in the fighter's own weapon/effect section and look them up for the
fighter who bleeds. MKDA's 11 textures (same sizes, same order) = Deception's BLOOD1..BLOOD11. Black for
Cyrax, yellow-green for Reptile, lava for Blaze; everybody else's is the same red, so nothing is changed.
With grey blood (Cyrax) the flying MEATCHUNK / SKINNMEAT bits are made grey too.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import add_special    # noqa: E402
import mkda_tex       # noqa: E402
import mkd_model      # noqa: E402

SIZES = [(16, 16)] * 4 + [(64, 64), (128, 128), (64, 32), (128, 128), (128, 128), (64, 64), (128, 128)]


def find(src):
    """the 11 decoded MKDA blood textures, or None"""
    for kind, c in ces.top_chunks(src):
        if c[:4] != b" CES":
            continue
        tx = []
        for t, x, b in ces.nested_items(c)[1]:
            try:
                tx.append(mkda_tex.decode_mkda(b) if mkda_tex.is_texture(b) else None)
            except Exception:
                tx.append(None)
        sz = [(t["w"], t["h"]) if t else None for t in tx]
        for i in range(len(sz) - 10):
            if sz[i:i + 11] == SIZES:
                return tx[i:i + 11]
    return None


def mean(t):
    px = [p for p in t["pixels"][:t["w"] * t["h"]] if t["palette"][4 * p + 3] > 128] or [0]
    return [sum(t["palette"][4 * p + c] for p in px) / len(px) for c in (2, 1, 0)]


def mips(pixels, w, h, pal):
    """all levels down to 1x1; every texel matched in RGBA (blood is told apart by its alpha)"""
    col = [tuple(pal[4 * i:4 * i + 4]) for i in range(256)]
    cache = {}

    def near(c):
        k = tuple(v >> 2 for v in c)
        if k not in cache:
            cache[k] = min(range(256), key=lambda i: sum((col[i][j] - c[j]) ** 2 * (4 if j == 3 else 1) for j in range(4)))
        return cache[k]
    out, cur = [bytes(pixels[:w * h])], [col[i] for i in pixels[:w * h]]
    while w > 1 or h > 1:
        nw, nh, nxt = max(1, w // 2), max(1, h // 2), []
        for y in range(nh):
            for x in range(nw):
                q = [cur[min(h - 1, 2 * y + j) * w + min(w - 1, 2 * x + i)] for j in (0, 1) for i in (0, 1)]
                nxt.append(tuple(sum(v[c] for v in q) // 4 for c in range(4)))
        out.append(bytes(near(c) for c in nxt))
        cur, w, h = nxt, nw, nh
    return out


def put(item, pal, pixels):
    """write palette + pixels (all levels) into an MKD texture item of the same size"""
    t = mkda_tex.decode_mkd(item)
    out = bytearray(item)
    out[t["pal_off"]:t["pal_off"] + 1024] = pal
    if pixels is not None:
        w, h, o = t["w"], t["h"], t["pix_off"]
        for lv in mips(pixels, w, h, pal)[:t["levels"]]:
            out[o:o + w * h] = mkda_tex.swizzle(lv, w, h)
            o, w, h = o + w * h, max(1, w // 2), max(1, h // 2)
    return bytes(out)


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    d, src = open(sys.argv[1], "rb").read(), open(sys.argv[2], "rb").read()
    tx = find(src)
    r, g, b = mean(tx[7]) if tx else (56, 0, 0)
    if r > 40 and g < 8 and b < 8:
        print("blood: the usual red, nothing to change")
    else:
        sh = ces.top_chunks(d)[2][1]
        items = add_special.sec_items(sh)
        rep = {}
        for i, (t, n, it) in enumerate(items):
            if t == 2 and n.startswith("BLOOD") and n[5:].isdigit():
                s = tx[int(n[5:]) - 1]
                m = mkda_tex.decode_mkd(it)
                assert (m["w"], m["h"]) == (s["w"], s["h"]), (n, m["w"], m["h"], s["w"], s["h"])
                rep[i] = put(it, bytes(s["palette"][:1024]), s["pixels"])
            elif t == 2 and n in ("MEATCHUNK", "SKINNMEAT") and max(r, g, b) - min(r, g, b) < 4:
                p = bytearray(mkda_tex.decode_mkd(it)["palette"][:1024])
                for k in range(0, 1024, 4):
                    p[k:k + 3] = bytes([(p[k] + 2 * p[k + 1] + p[k + 2]) // 5] * 3)
                rep[i] = put(it, bytes(p), None)
        d = mkd_model.rebuild_ssf(d, {2: mkd_model.rebuild_section(sh, rep)})
        print("blood: MKDA's own colour (%d, %d, %d), %d textures" % (r, g, b, len(rep)))
    open(sys.argv[3], "wb").write(d)


if __name__ == "__main__":
    main()
