#!/usr/bin/env python3
"""HUD face icon (LILHEAD) for imported fighters.

The fight HUD draws a small face strip under each health bar, beside the breaker bolts: texture
LILHEAD (128x32 P8, mipmapped, a type-2 item in the fighter pack's sh_ section), looked up by name
in the player's pack (FUN_0017DAA0: FUN_00087AD0(0x3000B / 0x4000B, .., "LILHEAD", ..)). Midway's
are side-on renders; Deadly Alliance, Armageddon and the GameCube bosses have no such art (the GC
packs carry Baraka's from the template), so the icon is cut from the fighter's select portrait
(HEAD_x in pselect.ssf section 0, picture in the top-left 62x46): an eye-band crop, scaled to 44x30
and cut as a parallelogram like Midway's.

  lilhead.py <pack.ssf> <pselect.ssf> <HEAD_NAME> <out.ssf> [--force]
      writes the icon into the pack (replaces an EMPTY LILHEAD, or any with --force; appends one to
      the sh_ section when there is none); a pack whose icon has art is copied unchanged.
  lilhead.py --mod <mod dir> <pselect.ssf> <dest mod dir> [--mka <MK: Armageddon Xbox art/pselart.ssf>]
      every pack of an imported fighter mod (da_*, gc_*, mka_*; da_builtin only where Midway left
      the icon empty); changed packs are written to <dest>/files/art (prints "changed <file>").
      Order for a Deadly Alliance character: Deception's own icon of that character (Scorpion,
      Sub-Zero, Kenshi, Bo' Rai Cho; Midway's on the built-ins Jax, Raiden, Quan Chi, Kung Lao,
      Cage, Shang Tsung), else Armageddon's portrait of that character (from --mka: every DA
      character has one; else HEAD_MKA_<name> in pselect.ssf when that fighter was imported),
      else its Deadly Alliance portrait. A hand-made icon tools/mkda/select_pics/<name>_minihead.png (128x32, e.g. blaze)
      beats all of them.
  lilhead.py --sheet <pselect.ssf> <out.png> [HEAD_NAME ...]     preview of the cut icons
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "gc"), os.path.join(HERE, "..", "ssf")]
import gc_sec, mkda_tex, mkd_model, add_special, gc_tex
from PIL import Image

W, H = 128, 32           # texture
IW, IH = 44, 30          # visible strip
SLANT = 7                # parallelogram: top edge starts SLANT px right of the bottom edge
X0, Y0 = 2, 1            # strip position in the texture
# eye-band box in the 62x46 portrait (x0, y0, x1, y1); default and per-portrait overrides
BOX = (11, 8, 52, 32)
BOX_MKA = (4, 8, 45, 32)    # Armageddon's heads fill about the top-left 50x48
BOXES = {
    "HEAD_DA_FROST": (8, 19, 49, 43), "MKA:CYRAX": (4, 14, 45, 38), "MKA:MOLOCH": (4, 4, 45, 28),
    "HEAD_DA_HSUHAO": (11, 22, 52, 46), "HEAD_DA_CYRAX": (11, 22, 52, 46), "HEAD_DA_SCORPION": (11, 14, 52, 38),
    "HEAD_DA_SHANGTSUNG": (11, 19, 52, 43), "HEAD_MKA_MOLOCH": (11, 5, 52, 29),
}

TEMPLATE_PACK = os.path.join(HERE, "..", "..", "orig", "mkd", "art", "baraka.ssf")


def tex_image(b):
    d = mkda_tex.decode_mkd(b)
    P = d["palette"]
    im = Image.new("RGBA", (d["w"], d["h"]))
    im.putdata([(P[4 * i + 2], P[4 * i + 1], P[4 * i], P[4 * i + 3]) for i in d["pixels"]])
    return im


def mka_heads(pselart):
    """{NAME: picture} from MK: Armageddon's (Xbox) art/pselart.ssf section 0 (HEAD_<NAME>, 64x64,
    picture in the top 64x48 like Deception's)"""
    sys.path[:0] = [os.path.join(HERE, "..", "mka")]
    import gc_mko, mkx
    out = {}
    for t, n, b in add_special.sec_items(gc_mko.ssf_sections(pselart)[0][1]):
        if n.startswith("HEAD_") and n != "HEAD_LOCKED":
            try:
                out[n[5:]] = mkx.image(b)
            except Exception:
                pass
    return out


def heads(pselect):
    top = gc_sec.items(open(pselect, "rb").read())
    return {n: b for t, n, b in gc_sec.items(top[0][2])}


def cut(head_item, name=""):
    pic = (head_item if hasattr(head_item, "size") else tex_image(head_item)).convert("RGB")
    pw, ph = pic.size
    sx, sy = pw / 64.0, ph / 64.0                       # portraits are 64x64 (bigger ones scale)
    b = BOXES.get(name, BOX_MKA if name.startswith("MKA:") else BOX)
    crop = pic.crop((int(b[0] * sx), int(b[1] * sy), int(b[2] * sx), int(b[3] * sy)))
    crop = crop.resize((IW + SLANT, IH), Image.LANCZOS)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    px = out.load()
    cp = crop.load()
    for y in range(IH):
        left = SLANT * (IH - 1 - y) / (IH - 1)          # bottom row starts at 0, top row at SLANT
        for x in range(IW + SLANT):
            cov = min(1.0, max(0.0, x + 1 - left)) * min(1.0, max(0.0, left + IW - x))
            if cov > 0:
                r, g, bb = cp[x, y]
                px[X0 + x, Y0 + y] = (r, g, bb, int(255 * cov))
    return out


def template_item():
    top = gc_sec.items(open(TEMPLATE_PACK, "rb").read())
    for t, n, c in top[:5]:
        try:
            for it in gc_sec.items(c):
                if it[1] == "LILHEAD":
                    return it[2]
        except Exception:
            pass
    raise SystemExit("no LILHEAD in " + TEMPLATE_PACK)


def encode(img):
    rows = [[img.getpixel((x, y)) for x in range(W)] for y in range(H)]
    return gc_tex.to_xbox_item("", W, H, rows, template_item())


def visible(b):
    d = mkda_tex.decode_mkd(b)
    P = d["palette"]
    return sum(1 for p in d["pixels"] if P[4 * p + 3] > 16)


def nested(c):
    try:
        return gc_sec.items(c)
    except Exception:
        return None


def patch(pack, item, force=False):
    d = open(pack, "rb").read()
    top = gc_sec.items(d)
    for i, (t, n, c) in enumerate(top[:6]):
        its = nested(c)
        if not its:
            continue
        for j, (tt, nm, b) in enumerate(its):
            if nm == "LILHEAD":
                if visible(b) and not force:
                    return None, "has its own icon"
                return mkd_model.rebuild_ssf(d, {i: mkd_model.rebuild_section(c, {j: item})}), \
                    "replaced in section %d" % i
    for i, (t, n, c) in enumerate(top[:6]):
        its = nested(c)
        if its and any(nm == "BLOOD1" for tt, nm, b in its):
            return mkd_model.rebuild_ssf(d, {i: add_special.sec_append(c, [(2, "LILHEAD", item)])}), \
                "appended to section %d" % i
    raise SystemExit("%s: no sh_ section (BLOOD1) found" % pack)


ART = os.path.join(HERE, "..", "..", "orig", "mkd", "art")
# Imported Deadly Alliance fighters: the character's name in HEAD_MKA_<name> (an installed Armageddon
# version's picture wins over Deadly Alliance's own portrait)
DA_NAME = {"da_reptile": "REPTILE", "da_cyrax": "CYRAX", "da_mokap": "MOKAP", "da_moloch": "MOLOCH",
           "da_torch": "BLAZE", "da_kano": "KANO", "da_khan": "HSUHAO", "da_mavado": "MAVADO",
           "da_scorpion": "SCORPION", "da_subzero": "SUBZERO", "da_blind": "KENSHI",
           "da_drunkenfighter": "BORAICHO"}
# ... except characters Deception has its own (Midway) icon for: that one, same costume
DECEPTION = {"da_scorpion": "scorpion", "da_subzero": "subzero", "da_blind": "kenshi",
             "da_drunkenfighter": "boraicho"}
# Deception's built-in MKDA fighters (da_builtin rebuilds their packs; mkda_<x> / da_<x>[_alt].ssf);
# Midway gave Jax, Raiden, Quan Chi, Kung Lao, Cage and Shang Tsung an icon, those stay
BUILTIN = {"jax": "JAX", "rayden": "RAIDEN", "quanchi": "QUANCHI", "kunglao": "KUNGLAO", "cage": "CAGE",
           "sonya": "SONYA", "nitara": "NITARA", "shang": "SHANGTSUNG", "frost": "FROST", "kitana": "KITANA",
           "drahmin": "DRAHMIN"}


def pack_icon(pack):
    """the LILHEAD item of a pack, or None"""
    for t, n, c in gc_sec.items(open(pack, "rb").read())[:6]:
        for tt, nm, b in nested(c) or []:
            if nm == "LILHEAD":
                return b
    return None


def roster_packs(mod):
    """[(pack path, portrait)] of the mod's [fighter] sections (a later portrait line wins)"""
    out, cur = [], None
    ini = os.path.join(mod, "roster.ini")
    if not os.path.isfile(ini):
        return out
    secs = []
    for line in open(ini, errors="replace"):
        line = line.split(";")[0].strip()
        if line.startswith("["):
            cur = {"_": line.lower()}
            secs.append(cur)
        elif "=" in line and cur is not None:
            k, v = [x.strip() for x in line.split("=", 1)]
            cur[k.lower()] = v
    for c in secs:
        if c["_"] != "[fighter]":
            continue
        for k in ("file", "alt_file"):
            if c.get(k):
                out.append((os.path.join(mod, "files", c[k]), c.get("portrait")))
    return out


def do_mod(mod, pselect, dest, pselart=None):
    hs = heads(pselect)
    mka = mka_heads(pselart) if pselart and os.path.isfile(pselart) else {}
    for k, v in mka.items():
        hs["MKA:" + k] = v
    m = os.path.basename(os.path.normpath(mod))
    jobs = []                                           # (pack, head name or Deception pack, force)
    if m == "da_builtin":
        art = os.path.join(mod, "files", "art")
        for f in sorted(os.listdir(art)) if os.path.isdir(art) else []:
            x = f[:-4].replace("_alt", "")
            x = x[5:] if x.startswith("mkda_") else x[3:] if x.startswith("da_") else None
            if not f.endswith(".ssf") or x not in BUILTIN:
                continue
            disc = os.path.join(ART, "mkda_%s.ssf" % x)
            midway = os.path.isfile(disc) and visible(pack_icon(disc) or b"")
            head = next((h for h in ("MKA:" + BUILTIN[x], "HEAD_MKA_" + BUILTIN[x]) if h in hs), "HEAD_DA_" + BUILTIN[x])
            jobs.append((os.path.join(art, f), head, not midway))
    elif m.startswith(("da_", "gc_", "mka_")):
        for pack, head in roster_packs(mod):
            if m in DECEPTION:
                alt = "_alt" if pack.endswith("_alt.ssf") else ""
                head = os.path.join(ART, DECEPTION[m] + alt + ".ssf")
            elif m in DA_NAME:
                head = next((h for h in ("MKA:" + DA_NAME[m], "HEAD_MKA_" + DA_NAME[m]) if h in hs), head)
            jobs.append((pack, head, True))
    for pack, head, force in jobs:
        f = os.path.basename(pack)
        own = os.path.join(HERE, "select_pics", "%s_minihead.png" % DA_NAME.get(m, "-").lower())
        if m in DA_NAME and os.path.isfile(own):            # a finished 128x32 icon made by hand (select_pics/<x>_minihead.png)
            item, src = encode(Image.open(own).convert("RGBA").resize((W, H))), os.path.basename(own)
        elif head and head.endswith(".ssf") and os.path.isfile(head):
            item, src = pack_icon(head), "Deception's " + os.path.basename(head)
        elif head and head in hs and os.path.isfile(pack):
            item, src = encode(cut(hs[head], head)), head
        else:
            print("%s: no portrait (%s), no icon" % (f, head))
            continue
        newd, what = patch(pack, item, force)
        if newd is None or newd == open(pack, "rb").read():
            print("%s: %s" % (f, what if newd is None else "icon up to date"))
            continue
        o = os.path.join(dest, "files", os.path.relpath(pack, os.path.join(mod, "files")))
        os.makedirs(os.path.dirname(o), exist_ok=True)
        open(o, "wb").write(newd)
        print("changed %s (%s, %s)" % (os.path.relpath(o, dest), src, what))


def main(a):
    if a and a[0] == "--mod":
        mka = a[a.index("--mka") + 1] if "--mka" in a else None
        a = [x for i, x in enumerate(a) if x != "--mka" and (i == 0 or a[i - 1] != "--mka")]
        do_mod(a[1], a[2], a[3], mka)
        return
    if a and a[0] == "--sheet":
        hs = heads(a[1])
        if "--mka" in a:
            i = a.index("--mka")
            hs.update({"MKA:" + k: v for k, v in mka_heads(a[i + 1]).items()})
            a = a[:i] + a[i + 2:]
        names = a[3:] or sorted(n for n in hs if n.startswith("HEAD_") and not n.endswith("_LOCKED"))
        sheet = Image.new("RGBA", (6 * 200, ((len(names) + 5) // 6) * 80), (70, 70, 70, 255))
        from PIL import ImageDraw
        dr = ImageDraw.Draw(sheet)
        for k, nm in enumerate(names):
            ic = cut(hs[nm], nm).crop((0, 0, 64, 32)).resize((128, 64), Image.NEAREST)
            X, Y = 200 * (k % 6), 80 * (k // 6)
            sheet.alpha_composite(ic, (X, Y))
            dr.text((X, Y + 66), nm.replace("HEAD_", ""), fill=(255, 255, 0, 255))
        sheet.save(a[2])
        return
    force = "--force" in a
    a = [x for x in a if x != "--force"]
    pack, pselect, name, out = a
    hs = heads(pselect)
    if name not in hs:
        raise SystemExit("%s not in %s" % (name, pselect))
    newd, what = patch(pack, encode(cut(hs[name], name)), force)
    if newd is None:
        if os.path.abspath(pack) != os.path.abspath(out):
            open(out, "wb").write(open(pack, "rb").read())
        print("%s: %s, unchanged" % (os.path.basename(pack), what))
        return
    open(out, "wb").write(newd)
    print("%s: LILHEAD from %s %s" % (os.path.basename(pack), name, what))


if __name__ == "__main__":
    main(sys.argv[1:])
