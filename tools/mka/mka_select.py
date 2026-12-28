#!/usr/bin/env python3
"""Select-screen art for the Armageddon fighters.

usage: mka_select.py --pictures <wii art/pselart.ssf> <out dir>       head.png + body.png of Khameleon
       mka_select.py --pictures-x <xbox art/pselart.ssf> <out dir>    the same of Blaze, the boss
       mka_select.py --pictures-cham <xbox art/pselart.ssf> <out dir> the same of Chameleon (the male one)
       mka_select.py --npc <in pselect.ssf> <out pselect.ssf>         Monster, Ghost, young Shujinko (tools/mkda/select_pics/)
       mka_select.py <KHAMELEON|BLAZE|CHAMELEON> <dir with head.png, body.png> <in pselect.ssf> <out pselect.ssf>

pselart.ssf: section 0 = HEAD_<x> (64x64); big pictures (256x256, first item): Wii section 41 = Khameleon,
Xbox section 6 = Blaze, 21 = Chameleon.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("gc", "mkda", "ssf")]
import ces          # noqa: E402
import gc_mko       # noqa: E402
import gc_select    # noqa: E402
import mka_body     # noqa: E402
import mkd_model    # noqa: E402
import add_special  # noqa: E402

BODY_SECTION = 41


def pictures(src, out):
    W = gc_mko.ssf_sections(src)
    head = next(b for t, n, b in mka_body.gc_items(W[0][1]) if n == "HEAD_KHAMELEON")
    body = mka_body.gc_items(W[BODY_SECTION][1])[0][2]
    os.makedirs(out, exist_ok=True)
    for n, b in (("head", head), ("body", body)):
        gc_select.to_image(mka_body.decode_texture(b)[3]).save(os.path.join(out, n + ".png"))


def pictures_x(src, out, name="BLAZE", sec=6):
    import mkx
    X = gc_mko.ssf_sections(src)
    head = next(b for t, n, b in add_special.sec_items(X[0][1]) if n == "HEAD_" + name)
    body = add_special.sec_items(X[sec][1])[0][2]
    os.makedirs(out, exist_ok=True)
    for n, b in (("head", head), ("body", body)):
        mkx.image(b).save(os.path.join(out, n + ".png"))


def add_pictures(in_p, out_p, art):
    """art = [(item name after HEAD_ / BODY_, 64x64 head in Deception's layout, 256x256 body)]"""
    from PIL import Image
    d = open(in_p, "rb").read()
    T = ces.top_chunks(d)
    rep = {}
    for si in (0, 1):
        xi = {n: b for t, n, b in add_special.sec_items(T[si][1])}
        new = []
        for name, head, body in art:
            if "HEAD_" + name in xi:
                continue
            fig = Image.new("RGBA", (128, 256))     # section 1: the small figure next to the grid
            small = body.resize((168, 168), Image.LANCZOS).crop((20, 0, 148, 168))
            fig.paste(small, (0, 88), small)
            new += [(2, "HEAD_" + name, gc_select.write_into(xi["HEAD_BARAKA"], head)),
                    (2, "HEAD_%s_LOCKED" % name, gc_select.write_into(xi["HEAD_BARAKA"], gc_select.locked(head))),
                    (2, "BODY_" + name, gc_select.write_into(xi["BODY_BARAKA"], body if si == 0 else fig))]
        if new:
            rep[si] = add_special.sec_append(T[si][1], new)
    open(out_p, "wb").write(mkd_model.rebuild_ssf(d, rep) if rep else d)


NPCS = {28: "MONSTER", 17: "GHOST", 26: "YSHUJINKO"}   # 26 = young Shujinko (rendered from his model)                 # fighter id -> select_pics/<name>_head.png, _body.png


def npc(in_p, out_p):
    from PIL import Image
    d = os.path.join(HERE, "..", "mkda", "select_pics")
    art = []
    for n in NPCS.values():
        head, body = (Image.open(os.path.join(d, "%s_%s.png" % (n.lower(), x))).convert("RGBA") for x in ("head", "body"))
        box = head.convert("RGB").point(lambda v: 255 if v > 8 else 0).getbbox()
        pic = head.crop((0, 0, 64, min(box[3], 46))).resize((64, 46), Image.LANCZOS)
        head = Image.new("RGBA", (64, 64))          # the square shows a little more than 46 rows: repeat the last
        head.paste(pic, (0, 0))
        head.paste(pic.crop((0, 45, 64, 46)).resize((64, 18)), (0, 46))
        art.append(("NPC_" + n, head, body.resize((256, 256), Image.LANCZOS)))
    add_pictures(in_p, out_p, art)


def main():
    if sys.argv[1] == "--npc":
        return npc(*sys.argv[2:4])
    if sys.argv[1] == "--pictures-cham":
        return pictures_x(*sys.argv[2:4], name="CHAMELEON", sec=21)
    if sys.argv[1] == "--pictures-x":
        return pictures_x(*sys.argv[2:4])
    if sys.argv[1] == "--pictures":
        return pictures(*sys.argv[2:4])
    from PIL import Image
    name, src, in_p, out_p = sys.argv[1:5]
    head, body = (Image.open(os.path.join(src, n + ".png")).convert("RGBA") for n in ("head", "body"))
    pic = Image.new("RGBA", (64, 64))               # the picture fills 51x49 there, 62x46 in Deception
    pic.paste(head.crop((0, 3, 51, 41) if name == "BLAZE" else (0, 8, 51, 46)).resize((62, 46), Image.LANCZOS), (0, 0))
    head = pic
    add_pictures(in_p, out_p, [("MKA_" + name, head, body)])


if __name__ == "__main__":
    main()
