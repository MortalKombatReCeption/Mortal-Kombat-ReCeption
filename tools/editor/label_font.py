#!/usr/bin/env python3
"""Style labels in Deception's own lettering: letters cut out of the game's style labels
(style_*.sec on the user's disc) and set as a new word. Lime = hand-to-hand, silver = weapon styles.

usage: label_font.py <orig/mkd/art> lime|silver "<TEXT>" <out.png>

Each label's bright letter faces are separate shapes; they are matched to the label's text from left
to right (LABELS below: labels whose shapes match their letters one to one), and every letter takes
the dark rim and shadow pixels nearest to it along.
"""
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf")]
import numpy as np      # noqa: E402

# texture name (after TGA_STYLE_) -> the text it shows, where that differs from the texture name
TEXT = {"SILATE": "SILAT", "KARATE": "SHINTO RYU", "MOIFAH": "MOI FAH", "CHOY_LAY_FUT": "CHOY LEE FUT",
        "KANG_SWORD": "QUADSPADE", "LIMEI_SWORD": "KUNLUN DAO", "KALISTICKS": "KALI STICKS",
        "JEET_KUN_DO": "JEET KUNE DO", "NANCHUAN": "NAN CHUAN", "GOJURYU": "GOJU RYU", "VALTUDO": "VAL TUDO",
        "MIT_ZU": "MI TZU", "REDDRAGONSWORD": "LUNGCHUAN DAO", "SJ_KATANA": "DAN TIEN DAO", "TANFA": "KOBU JUTSU",
        "DRAGON_KING": "DRAGON", "CHOUJAIO": "CHOU JAIO"}


def labels(art):
    """{texture name: RGBA array} of every style label on the disc"""
    import ces
    import style_maker
    out = {}
    for f in sorted(glob.glob(os.path.join(art, "*.ssf"))):
        d = open(f, "rb").read()
        if b"TGA_STYLE_" not in d:
            continue
        for t in ces.top_chunks(d):
            s = t[1]
            if len(s) < 20000 and s[0x2C:0x36] == b"TGA_STYLE_":
                n = s[0x36:0x60].split(b"\0")[0].decode()
                if n not in out:
                    out[n] = np.array(style_maker.label_preview(s)).astype(int)
    return out


def shapes(a, thr):
    """bright connected shapes, left to right: [mask]"""
    lum = a[..., :3].max(axis=2) * (a[..., 3] > 128)
    todo = lum > thr
    out = []
    H, W = todo.shape
    for x in range(W):
        for y in range(H):
            if todo[y, x]:
                m = np.zeros_like(todo)
                st = [(y, x)]
                todo[y, x] = False
                while st:
                    q, p = st.pop()
                    m[q, p] = True
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            v, u = q + dy, p + dx
                            if 0 <= v < H and 0 <= u < W and todo[v, u]:
                                todo[v, u] = False
                                st.append((v, u))
                if m.sum() >= 25:
                    out.append(m)
    return sorted(out, key=lambda m: np.nonzero(m)[1].mean())


def font(art, silver):
    """{letter: [(shape mask, RGBA pixels of the letter with rim)]} + pair distances + space width"""
    glyphs, pairs, gaps = {}, {}, []
    for n, a in labels(art).items():
        text = TEXT.get(n, n.replace("_", " "))
        fill = a[a[..., :3].max(axis=2) * (a[..., 3] > 128) > 120]
        if not len(fill) or (abs(fill[:, 1] - fill[:, 2]).mean() < 40) != silver:
            continue
        for thr in (70, 85, 100, 120, 140, 160):
            sh = shapes(a, thr)
            if len(sh) == len(text.replace(" ", "")):
                break
        else:
            continue
        H, W = a.shape[:2]
        yy, xx = np.mgrid[0:H, 0:W]
        dist = []
        for m in sh:
            py, px = np.nonzero(m)
            dist.append(np.sqrt(((yy[..., None] - py) ** 2 + (xx[..., None] - px) ** 2).min(axis=2)))
        dist = np.array(dist)
        own = dist.argmin(axis=0)
        prev, k, sp = None, 0, False
        for c in text:
            if c == " ":
                sp = True
                continue
            cx = np.nonzero(sh[k])[1]
            keep = (own == k) & (dist[k] < 7) & (a[..., 3] > 0)
            glyphs.setdefault(c, []).append((n, sh[k], np.where(keep[..., None], a, 0)))
            if prev is not None:
                step = cx.min() - np.nonzero(sh[k - 1])[1].min()
                (gaps.append((step, prev + c)) if sp else pairs.setdefault(prev + c, []).append(step))
            prev, k, sp = c, k + 1, False
    return {c: _agree(v) for c, v in glyphs.items()}, pairs, gaps


def _agree(v):
    """the samples of a letter that look like most of the others (a label whose shapes were matched to the
    wrong letters drops out), best first"""
    def norm(m):
        x = np.nonzero(m)[1].min()
        return np.pad(m[:, x:x + 64], ((0, 0), (0, max(0, 64 - (m.shape[1] - x)))))
    n = [norm(g[1]) for g in v]
    sim = np.array([[(a & b).sum() / (a | b).sum() for b in n] for a in n])
    best = int((sim > 0.6).sum(axis=1).argmax())
    return [v[i] for i in np.argsort(-sim[best]) if sim[best][i] > 0.6]


def _gap(ma, mb, step):
    """smallest row-wise distance between two shapes when b's left edge is `step` right of a's"""
    xa, xb = np.nonzero(ma)[1].min(), np.nonzero(mb)[1].min()
    g = []
    for y in range(ma.shape[0]):
        ra = [np.nonzero(ma[v])[0].max() for v in range(max(0, y - 1), min(ma.shape[0], y + 2)) if ma[v].any()]
        rb = np.nonzero(mb[y])[0]
        if ra and len(rb):
            g.append(rb.min() - xb + step - (max(ra) - xa))
    return min(g) if g else step


def _recolour(g, like):
    """a letter of the other colour set in this set's colours (row by row, keeping its shading)"""
    n, m, px = g
    out = px.astype(float).copy()
    ref = like[2].astype(float)
    ys = np.nonzero(like[1].any(axis=1))[0]
    for y in np.nonzero(m.any(axis=1))[0]:
        q = min(max(y, ys.min()), ys.max())
        want, have = ref[q][like[1][q]][:, :3].mean(axis=0), px[y][m[y]][:, :3].max(axis=1).mean()
        k = px[y][m[y]][:, :3].max(axis=1) / max(have, 1)
        out[y, m[y], :3] = np.clip(want[None] * k[:, None], 0, 255)
    return n, m, out.astype(int)


_fonts = {}


def cached_font(art, silver):
    """font(), with the best few samples of each letter kept in the user's cache folder (cutting them out of
    the disc's labels takes seconds); letters one colour lacks are recoloured from the other"""
    import pickle
    key = (os.path.abspath(art), silver)
    if key in _fonts:
        return _fonts[key]
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    path = os.path.join(base, "d3komp_editor", "label_font_1.pickle")
    try:
        both = pickle.load(open(path, "rb"))
    except Exception:
        both = [{c: v[:6] for c, v in font(art, k)[0].items()} for k in (False, True)]
        for a, b in (both, both[::-1]):
            like = a["A"][0]
            for c in b:
                if c not in a:
                    a[c] = [_recolour(b[c][0], like)]
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            pickle.dump(both, open(path + ".tmp", "wb"))
            os.replace(path + ".tmp", path)
        except OSError:
            pass
    for k in (False, True):
        _fonts[(key[0], k)] = both[k]
    return _fonts[key]


def draw(art, text, silver=False, size=(256, 32), space=9):
    from PIL import Image
    glyphs = cached_font(art, silver)
    if any(c not in glyphs for c in text if c != " "):       # letters the colour lacks
        raise ValueError("no letter %s in this colour" % "".join(c for c in text if c != " " and c not in glyphs))
    W, H = size
    lay, x, prev, sp = [], 5, None, False
    for i, c in enumerate(text):
        if c == " ":
            sp = True
            continue
        # prefer the letter from a label where it stands next to the same neighbour
        nb = [g for g in glyphs[c] if (text[max(0, i - 1):i + 1]) in TEXT.get(g[0], g[0].replace("_", " "))]
        g = (nb or glyphs[c])[0]
        if prev is not None:
            step = 1
            while _gap(prev[1], g[1], step) < (space + 3 if sp else 3):
                step += 1
            x += step
        lay.append((x, g))
        prev, sp = g, False
    out = np.zeros((H, 4 * W, 4), float)
    for faces in (False, True):                                 # rims and shadows first, faces on top
        for x0, (n, m, px) in lay:
            shift = x0 - np.nonzero(m)[1].min()
            for y, u in zip(*np.nonzero((px[..., 3] > 0) & (m if faces else ~m))):
                v = u + shift
                if 0 <= v < 4 * W:
                    al = px[y, u, 3] / 255.0
                    b = out[y, v, 3]
                    na = al + b * (1 - al)
                    out[y, v, :3] = (px[y, u, :3] * al + out[y, v, :3] * b * (1 - al)) / na
                    out[y, v, 3] = na
    out[..., 3] *= 255
    im = Image.fromarray(out.round().clip(0, 255).astype("uint8"), "RGBA")
    w = np.nonzero(out[..., 3].max(axis=0) > 10)[0].max() + 1
    if w > W:
        im = im.crop((0, 0, w, H)).resize((W, H), Image.LANCZOS)
    return im.crop((0, 0, W, H))


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    draw(sys.argv[1], sys.argv[3].upper(), sys.argv[2] == "silver").save(sys.argv[4])
