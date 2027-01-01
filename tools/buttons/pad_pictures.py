#!/usr/bin/env python3
"""Controller pictures for the button-icon themes: the Xbox pad on the CONTROLLER screen (XB_CONTROLLER_1, 256x128,
also in the PLAYER 2 "Press START" panel) becomes the PS2 pad (PS2 disc's CONTROLLER_2) or the GameCube pad
(CONTROLLER_GC), scaled and moved so the face buttons sit where the Xbox pad's are (the screen's highlight boxes are
placed for the Xbox picture).  pad_pictures.py <Xbox art dir> <PS2 screen_engine.ssf> <GameCube art dir> [themes dir]
Then run embed_themes.py."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'ps2')]
import sources as s, texhash
from PIL import Image

XBOX_FACE = (165, 42)                     # middle of X / Y / B / A on XB_CONTROLLER_1 (texels)
PADS = {'ps2': ('CONTROLLER_2', (181, 56), 0.85), 'gamecube': ('CONTROLLER_GC', (172, 60), 0.85)}


def main():
    xart, ps2se, gcart = sys.argv[1:4]
    out = sys.argv[4] if len(sys.argv) > 4 else os.path.join(HERE, 'themes')
    xse = os.path.join(xart, 'screen_engine.ssf')
    name = texhash.item_name(s.item(xse, 'XB_CONTROLLER_1'))
    src = {'ps2': ('ps2', ps2se), 'gamecube': ('gc', os.path.join(gcart, 'screen_engine.ssf'))}
    for style, (tex, face, sc) in PADS.items():
        kind, path = src[style]
        im = s.image(kind, path, tex).convert('RGBA')
        im = im.resize((round(im.width * sc), round(im.height * sc)), Image.LANCZOS)
        c = Image.new('RGBA', (256, 128), (0, 0, 0, 0))
        c.alpha_composite(im, (round(XBOX_FACE[0] - face[0] * sc), round(XBOX_FACE[1] - face[1] * sc)))
        os.makedirs(os.path.join(out, style), exist_ok=True)
        c.save(os.path.join(out, style, name + '.png'))
        print(style, name)


if __name__ == '__main__':
    main()
