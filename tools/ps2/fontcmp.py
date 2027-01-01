#!/usr/bin/env python3
"""Compare a font's glyphs between the Xbox and the PS2 gameart.ssf, character by character.
  fontcmp.py <xbox gameart.ssf> <ps2 gameart.ssf> <FONT> <out.png> [only differing]
Metrics item <FONT>_MET: 9 floats per character from 0x58, character 33 first:
  w, h, x offset, y offset, u0, u1, v0, v1, advance."""
import os, struct, sys
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'mkda')]
import ps2names, ps2tex, mkda_tex


def item(path, name):
    for k, sec in ps2names.sections(path):
        for typ, nm, off, sz in ps2names.named(sec):
            if nm == name:
                return sec[off:off + sz]


def xbox_image(b):
    from PIL import Image
    d = mkda_tex.decode_mkd(b)
    pal = d['palette']
    cols = [(pal[i * 4 + 2], pal[i * 4 + 1], pal[i * 4], pal[i * 4 + 3]) for i in range(256)]
    im = Image.new('RGBA', (d['w'], d['h']))
    im.putdata([cols[c] for c in d['pixels']])
    return im


def metrics(m):
    out = {}
    for c in range(33, 33 + (len(m) - 0x58) // 36):
        v = struct.unpack_from('<9f', m, 0x58 + (c - 33) * 36)
        if any(v):
            out[c] = v
    return out


def crop(im, v):
    W, H = im.size
    return im.crop((int(v[4] * W + .5), int(v[6] * H + .5), max(int(v[5] * W + .5), int(v[4] * W + .5) + 1),
                    max(int(v[7] * H + .5), int(v[6] * H + .5) + 1)))


if __name__ == '__main__':
    from PIL import Image, ImageDraw
    xb, ps, font, out = sys.argv[1:5]
    xi, pi = xbox_image(item(xb, font)), ps2tex.to_image(item(ps, font))
    xm, pm = metrics(item(xb, font + '_MET')), metrics(item(ps, font + '_MET'))
    chars = sorted(set(xm) | set(pm))
    cell = 48
    cols = 8
    rows = (len(chars) + cols - 1) // cols
    c = Image.new('RGBA', (cols * cell * 2 + cols * 4, rows * (cell + 12)), (60, 0, 60, 255))
    d = ImageDraw.Draw(c)
    for i, ch in enumerate(chars):
        x0 = (i % cols) * (cell * 2 + 4)
        y0 = (i // cols) * (cell + 12)
        d.text((x0, y0), repr(chr(ch)) if ch < 127 else hex(ch), fill=(255, 255, 0))
        for j, (im, m) in enumerate(((xi, xm), (pi, pm))):
            if ch in m:
                g = crop(im, m[ch])
                g.thumbnail((cell - 2, cell - 2))
                c.paste(g, (x0 + j * cell, y0 + 12), g)
    c.save(out)


def differing(xb, ps, font, xsrc=None):
    """characters whose glyph picture differs clearly between the two versions"""
    import numpy as np
    xi, pi = xbox_image(item(xb, font)), ps2tex.to_image(item(ps, font))
    xm, pm = metrics(item(xb, font + '_MET')), metrics(item(ps, font + '_MET'))
    out = []
    for ch in sorted(set(xm) & set(pm)):
        a = np.asarray(crop(xi, xm[ch]).convert('RGBA').resize((12, 12))).astype(float)
        b = np.asarray(crop(pi, pm[ch]).convert('RGBA').resize((12, 12))).astype(float)
        sat = lambda q: (q[..., :3].max(-1) - q[..., :3].min(-1)).mean()
        if np.abs(a - b).mean() > 40 or abs(sat(a) - sat(b)) > 12:
            out.append(chr(ch))
    return out
