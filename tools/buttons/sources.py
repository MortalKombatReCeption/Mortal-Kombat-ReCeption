#!/usr/bin/env python3
"""Read textures and font metrics by item name from the Xbox, PS2 and GameCube .ssf files of MK: Deception.
xbox(path, name) / ps2(path, name) / gc(path, name) -> PIL RGBA image; *_met(path, name) -> {char: 9 floats}."""
import os, struct, sys
T = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [os.path.join(T, 'ps2'), os.path.join(T, 'gc'), os.path.join(T, 'mkda')]
import ps2names, ps2tex, gc_sec, gc_mko, gc_tex, mkda_tex

_cache = {}


def _index(path):
    if path in _cache:
        return _cache[path]
    out = {}
    d = open(path, 'rb').read()
    if d[:4] == b'SEC ':
        for t, c in gc_mko.ssf_sections(path):
            try:
                its = gc_sec.items(c)
            except Exception:
                continue
            for ty, nm, b in its:
                out.setdefault(nm, b)
    else:
        for k, sec in ps2names.sections(path):
            for ty, nm, off, sz in ps2names.named(sec):
                out.setdefault(nm, sec[off:off + sz])
    _cache[path] = out
    return out


def item(path, name):
    return _index(path).get(name)


def xbox(path, name):
    from PIL import Image
    d = mkda_tex.decode_mkd(item(path, name))
    pal = d['palette']
    cols = [(pal[i * 4 + 2], pal[i * 4 + 1], pal[i * 4], pal[i * 4 + 3]) for i in range(256)]
    im = Image.new('RGBA', (d['w'], d['h']))
    im.putdata([cols[c] for c in d['pixels']])
    return im


def ps2(path, name):
    return ps2tex.to_image(item(path, name))


def gc(path, name):
    from PIL import Image
    n, w, h, rows = gc_tex.decode_item(item(path, name))
    im = Image.new('RGBA', (w, h))
    im.putdata([tuple(p) for row in rows for p in row])
    return im


def met(path, name):
    m = item(path, name)
    e = '>' if open(path, 'rb').read(4) == b'SEC ' else '<'
    out = {}
    for c in range(33, 33 + (len(m) - 0x58) // 36):
        v = struct.unpack_from(e + '9f', m, 0x58 + (c - 33) * 36)
        if any(v):
            out[chr(c)] = v
    return out


def image(kind, path, name):
    return {'xbox': xbox, 'ps2': ps2, 'gc': gc}[kind](path, name)
