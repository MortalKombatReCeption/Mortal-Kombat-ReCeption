#!/usr/bin/env python3
"""Build the PS2 / GameCube button-icon themes from the user's own discs.

A theme is a folder of replacement pictures for the Xbox textures that show buttons, named like the
HD texture packs (mkd_WxH_<texmod hash>.png). mkd_pc swaps them in live (texmod theme, GAME OPTIONS >
CONTROLLER SLOTS > BUTTON ICONS / launcher Controls tab).

  button_theme.py --xbox <orig/mkd/art> [--ps2 <PS2 disc: .iso | extracted folder | MKDA.PAK>]
                  [--gc <GameCube art folder with gameart.ssf + screen_engine.ssf>] --out <game>/buttons

Fonts keep the Xbox metrics: each button glyph of the other console is painted into the Xbox font's own
cell of the character that means that button, so no game text changes.

The mapping follows what the pad does in THIS port (src/pc/xinput_sdl.c: SDL reads a DualShock by
position, a GameCube pad by label; Black = right shoulder, White = left shoulder):
  PS2:      A=cross B=circle X=square Y=triangle Black=R1 White=L1 LT=L2 RT=R2
  GameCube: A=A B=B X=X Y=Y Black=Z LT=L RT=R (White has no GameCube button: kept)
Button meanings of the Xbox characters (read from the fonts and checked against the move lists):
  MOVELIST_FONT       A B X Y, L Black (throw), R L trigger (style), l White, r R trigger (block)
  DANTON20            + A, = B, | X, } Y, ] Black, { L trigger, [ White, < R trigger
  XBOX_MINIONCOND_14  + A, = B, { X, } Y, < Black, > White, [ L trigger, ] R trigger
"""
import argparse, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'ps2'))
import sources, texhash, ps2pak

# font: (Xbox file, Xbox font, {style: (source file, source font, {xbox char: source char})})
FONTS = {
    'MOVELIST_FONT': ('gameart', {
        'ps2': ('gameart', 'MOVELIST_FONT', {'A': 'X', 'B': 'B', 'X': 'Y', 'Y': 'A',
                                             'L': 'r', 'l': 'l', 'R': 'L', 'r': 'R'}),
        'gamecube': ('gameart', 'MOVELIST_FONT', {'A': 'A', 'B': 'B', 'X': 'X', 'Y': 'Y',
                                                  'L': 'r', 'R': 'l', 'r': 'R'}),
    }),
    'DANTON20': ('gameart', {
        'ps2': ('gameart', 'DANTON20', {'+': '|', '=': '=', '|': '}', '}': '+',
                                        ']': '{', '[': '[', '{': ']', '<': '<'}),
        'gamecube': ('gameart', 'DANTON20', {'+': '+', '=': '=', '|': '|', '}': '}',
                                             ']': '{', '{': '[', '<': ']'}),
    }),
    'XBOX_MINIONCOND_14': ('screen_engine', {
        'ps2': ('screen_engine', 'MINIONCOND_14', {'+': '{', '=': '=', '{': '}', '}': '+',
                                                   '<': '<', '>': '[', '[': ']', ']': '>'}),
        'gamecube': ('screen_engine', 'GC_MINIONCOND_14', {'+': '{', '=': '}', '{': '=', '}': '+',
                                                           '<': '<', '[': '[', ']': '>'}),
    }),
}

# 32x32 menu icons: Xbox item -> source item; '|bar' = keep the Xbox icon's connector bar on the right
ICONS = {
    'ps2': {'XBOX_A_BTN': 'PS2_X_BTN', 'XBOX_B_BTN': 'PS2_CIRCLE_BTN', 'XBOX_X_BTN': 'PS2_SQUARE_BTN',
            'XBOX_Y_BTN': 'PS2_TRIANGLE_BTN', 'XBOX_BLACK_BTN': 'PS2_R1_BTN', 'XBOX_WHITE_BTN': 'PS2_L1_BTN',
            'XBOX_L_TRIGGER': 'PS2_BUTTONS_L2', 'XBOX_R_TRIGGER': 'PS2_BUTTONS_R2',
            'XBOX_START': 'START|bar', 'XBOX_B': 'PS2_CIRCLE_BTN|bar'},
    'gamecube': {'XBOX_A_BTN': 'GC_A_BTN', 'XBOX_B_BTN': 'GC_B_BTN', 'XBOX_X_BTN': 'GC_X_BTN',
                 'XBOX_Y_BTN': 'GC_Y_BTN', 'XBOX_BLACK_BTN': 'GC_Z_BTN', 'XBOX_L_TRIGGER': 'GC_L_BTN',
                 'XBOX_R_TRIGGER': 'GC_R_BTN', 'XBOX_B': 'GC_B_BTN|bar'},
}
SCALE = 2          # font pictures are written at twice the size (UVs are normalised, any size works)


def cell(m, W, H):
    return (int(m[4] * W + .5), int(m[6] * H + .5), int(m[5] * W + .5), int(m[7] * H + .5))


def build_font(xb_path, xb_font, src_kind, src_path, src_font, cmap):
    from PIL import Image
    base = sources.xbox(xb_path, xb_font)
    xm = sources.met(xb_path, xb_font + '_MET')
    sim = sources.image(src_kind, src_path, src_font)
    sm = sources.met(src_path, src_font + '_MET')
    W, H = base.size
    out = base.resize((W * SCALE, H * SCALE), Image.LANCZOS)
    for xc, sc in cmap.items():
        if xc not in xm or sc not in sm:
            print(f'  {xb_font}: no glyph {xc!r} -> {sc!r}, kept')
            continue
        x0, y0, x1, y1 = [v * SCALE for v in cell(xm[xc], W, H)]
        sw, sh = sim.size
        g = sim.crop(cell(sm[sc], sw, sh))
        if x1 <= x0 or y1 <= y0 or g.size[0] < 1 or g.size[1] < 1:
            continue
        # fit into the Xbox cell keeping the source's shape, centred
        k = min((x1 - x0) / g.size[0], (y1 - y0) / g.size[1])
        gw, gh = max(1, round(g.size[0] * k)), max(1, round(g.size[1] * k))
        g = g.resize((gw, gh), Image.LANCZOS)
        out.paste((0, 0, 0, 0), (x0, y0, x1, y1))
        out.paste(g, (x0 + (x1 - x0 - gw) // 2, y0 + (y1 - y0 - gh) // 2))
    return out


def build_icon(xb_path, xb_name, src_kind, src_path, src_name):
    from PIL import Image
    bar = src_name.endswith('|bar')
    src = sources.image(src_kind, src_path, src_name.split('|')[0])
    if not bar:
        return src
    # keep the Xbox icon's bar (right of the button), put the source button in the round part
    base = sources.xbox(xb_path, xb_name)
    W, H = base.size
    split = W * 3 // 4
    out = base.copy()
    out.paste((0, 0, 0, 0), (0, 0, split, H))
    g = src.resize((split, split * src.size[1] // src.size[0]), Image.LANCZOS)
    out.alpha_composite(g, (0, (H - g.size[1]) // 2))
    return out


# ---- PS2 disc access: ISO 9660 (the retail DVD), an extracted folder, or MKDA.PAK itself
def _iso_find(f, name):
    """file (offset, size) of a root-directory entry of an ISO 9660 image"""
    f.seek(16 * 2048)
    pvd = f.read(2048)
    if pvd[1:6] != b'CD001':
        return None
    root = pvd[156:156 + 34]
    lba, size = struct.unpack_from('<I', root, 2)[0], struct.unpack_from('<I', root, 10)[0]
    f.seek(lba * 2048)
    d = f.read(size)
    o = 0
    while o < len(d):
        n = d[o]
        if n == 0:
            o = (o // 2048 + 1) * 2048
            continue
        nm = d[o + 33:o + 33 + d[o + 32]].decode('latin1').split(';')[0]
        if nm.upper() == name.upper():
            return struct.unpack_from('<I', d, o + 2)[0] * 2048, struct.unpack_from('<I', d, o + 10)[0]
        o += n
    return None


def ps2_files(src, work, names):
    """extract the named PAK members into work/, return {name: path}"""
    os.makedirs(work, exist_ok=True)
    pak, base = None, 0
    if os.path.isdir(src):
        for root, dirs, files in os.walk(src):
            for fn in files:
                if fn.upper() == 'MKDA.PAK':
                    pak = os.path.join(root, fn)
            if pak:
                break
    elif src.upper().endswith('.PAK'):
        pak = src
    else:
        with open(src, 'rb') as f:
            hit = _iso_find(f, 'MKDA.PAK')
        if not hit:
            raise SystemExit('no MKDA.PAK on ' + src + ' (is it the PS2 disc of MK: Deception?)')
        pak, base = src, hit[0]
    if not pak:
        raise SystemExit('no MKDA.PAK in ' + src)
    out = {}
    with open(pak, 'rb') as f:
        for nm, off, size in ps2pak.entries(pak, base):
            b = os.path.basename(nm.replace('\\', '/'))
            if b in names:
                f.seek(base + off)
                p = os.path.join(work, b)
                with open(p, 'wb') as o:
                    o.write(f.read(size))
                out[b] = p
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--xbox', required=True, help='orig/mkd/art')
    ap.add_argument('--ps2')
    ap.add_argument('--gc', help='GameCube art folder')
    ap.add_argument('--out', required=True, help='<game>/buttons')
    ap.add_argument('--work', help='scratch folder for PS2 files (default <out>/_work)')
    a = ap.parse_args()
    xb = {k: os.path.join(a.xbox, k + '.ssf') for k in ('gameart', 'screen_engine')}
    styles = []
    if a.ps2:
        work = a.work or os.path.join(a.out, '_work')
        got = ps2_files(a.ps2, work, {'gameart.ssf', 'screen_engine.ssf'})
        styles.append(('ps2', 'ps2', {k: got[k + '.ssf'] for k in xb}))
    if a.gc:
        styles.append(('gamecube', 'gc', {k: os.path.join(a.gc, k + '.ssf') for k in xb}))
    if not styles:
        raise SystemExit('give --ps2 and/or --gc')
    for style, kind, src in styles:
        d = os.path.join(a.out, style)
        os.makedirs(d, exist_ok=True)
        for fn in os.listdir(d):
            if fn.startswith('mkd_') and fn.endswith('.png'):
                os.remove(os.path.join(d, fn))
        n = 0
        for xfont, (xfile, per) in FONTS.items():
            sfile, sfont, cmap = per[style]
            im = build_font(xb[xfile], xfont, kind, src[sfile], sfont, cmap)
            im.save(os.path.join(d, texhash.item_name(sources.item(xb[xfile], xfont)) + '.png'))
            n += 1
        for xname, sname in ICONS[style].items():
            im = build_icon(xb['screen_engine'], xname, kind, src['screen_engine'], sname)
            im.save(os.path.join(d, texhash.item_name(sources.item(xb['screen_engine'], xname)) + '.png'))
            n += 1
        with open(os.path.join(d, 'theme.txt'), 'w') as f:
            f.write(f'{style} button icons, {n} pictures, built by tools/buttons/button_theme.py\n')
        print(f'{style}: {n} pictures -> {d}')
    if a.ps2 and not a.work:
        import shutil
        shutil.rmtree(os.path.join(a.out, '_work'), ignore_errors=True)


if __name__ == '__main__':
    main()
