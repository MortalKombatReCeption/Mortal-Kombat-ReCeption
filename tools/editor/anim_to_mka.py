#!/usr/bin/env python3
"""A glTF animation -> one game animation file (MKA3) on a fighter's skeleton, for roster.ini `anim = <id> <file>`.

  anim_to_mka.py <anim.glb|.gltf> <fighter.ssf | -> <out.mka> [--clip <index|name>] [--skin <index|name>]
                 [--names auto|humanoid|japanese|words] [--install <game> <mod id> <anim id>] [--style 1|2|3]

Fighter "-" = the --install fighter's own pack. The clip is retargeted like a custom fatality (custom_fatality.GltfSkel + retarget.py: world-rotation transfer,
pelvis in floor space). --install copies the file to mods/<mod id>/anims/<file> and puts
`anim = <anim id> anims/<file>` into that mod's roster.ini [fighter] section (replacing an older line for the same
id). Anim ids: 0..99 = slots of the fighter's current style (0 = stance), 100..399 = shared animations (hit
reactions, getting up ...), 400.. = its main pack's own slots. --style N: an id below 100 is replaced only while
style N is the active one (roster.ini `anim = <id> <file> style=N`).
"""
import argparse
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import custom_fatality as CF   # noqa: E402  (sets up the tool paths)
import add_special             # noqa: E402
import fighters                # noqa: E402


def convert(src, fighter_ssf, out, clip="0", skin="0", names="auto", art=None, log=print):
    skel = CF.GltfSkel(src, clip, skin, names)
    art = art or os.path.join(os.path.dirname(os.path.abspath(fighter_ssf)), "..", "..", "orig", "mkd", "art")
    if not os.path.exists(os.path.join(art, "fatalityanims.ssf")):
        art = os.path.join(HERE, "..", "..", "orig", "mkd", "art")
    tmpl = CF.spinerip_template(art)
    tmpl_rec = [b for t, n, b in add_special.sec_items(tmpl) if b[:3] == b"MKA"][1]
    rec, nf = CF.retarget_clip(skel, fighter_ssf, tmpl_rec)
    open(out, "wb").write(rec)
    log("%s: %d frames (%.2f s clip)" % (out, nf, skel.duration))
    return out


ANIM_LINE = re.compile(r"\s*anim\s*=\s*(0x[0-9a-fA-F]+|\d+)\s+(\S+)(?:\s+style=([123]))?")


def anim_ids(ssf, sections, module):
    """{(section index, item index): (anim id, style slot 1-3 or None)} for the animations of a fighter pack that
    roster.ini `anim =` can replace: its main section (ids 400 + slot) and its three style sections (ids 0..77,
    only while that style is active)"""
    import fighter_mod
    out = {}
    d = ssf
    mm = fighter_mod.main_module(d, sections, module)[1]
    style_secs = {}
    for k, sty in enumerate(fighter_mod.styles_of(mm)):
        if not sty:
            continue
        try:
            style_secs[fighter_mod.style_files(d, sections, sty)[2]] = k + 1
        except Exception:
            pass
    main = next((i for i, (n, t) in enumerate(sections) if t == 2 and i not in style_secs
                 and not n.lower().startswith("fat_")), None)
    for si, ii, an in __import__("mkd_anim").anims_in(d):
        if si == main:
            out[(si, ii)] = (400 + ii, None)
        elif si in style_secs:
            out[(si, ii)] = (ii, style_secs[si])
    return out


def installed(game, mod):
    """[(anim id, file, style or None)] of the mod's roster.ini `anim =` lines"""
    rp = os.path.join(fighters.mod_path(game, mod), "roster.ini")
    out = []
    for l in open(rp).read().split("\n"):
        m = ANIM_LINE.match(l)
        if m:
            out.append((int(m.group(1), 0), m.group(2), int(m.group(3)) if m.group(3) else None))
    return out


def remove(game, mod, anim_id, style=None, log=print):
    mdir = fighters.mod_path(game, mod)
    rp = os.path.join(mdir, "roster.ini")
    keep, gone = [], None
    for l in open(rp).read().split("\n"):
        m = ANIM_LINE.match(l)
        if m and int(m.group(1), 0) == anim_id and (int(m.group(3)) if m.group(3) else None) == style:
            gone = m.group(2)
            continue
        keep.append(l)
    open(rp, "w").write("\n".join(keep).rstrip("\n") + "\n")
    if gone and not any(f == gone for i, f, st in installed(game, mod)):
        f = os.path.join(mdir, gone)
        if os.path.exists(f):
            os.remove(f)
    log("roster.ini: anim %d%s removed" % (anim_id, " (style %d)" % style if style else ""))


def install(game, mod, anim_id, path, log=print, style=None):
    mdir = fighters.mod_path(game, mod)
    adir = os.path.join(mdir, "anims")
    os.makedirs(adir, exist_ok=True)
    dst = os.path.join(adir, os.path.basename(path))
    if os.path.abspath(dst) != os.path.abspath(path):
        shutil.copyfile(path, dst)
    rp = os.path.join(mdir, "roster.ini")
    lines = open(rp).read().split("\n")
    new = "anim = %d anims/%s%s" % (anim_id, os.path.basename(path), " style=%d" % style if style else "")
    hit = [i for i, l in enumerate(lines) if ANIM_LINE.match(l) and int(ANIM_LINE.match(l).group(1), 0) == anim_id
           and (int(ANIM_LINE.match(l).group(3)) if ANIM_LINE.match(l).group(3) else None) == style]
    if hit:
        lines[hit[0]] = new
    else:
        at = next((i for i, l in enumerate(lines) if l.strip().lower().startswith("name")), None)
        if at is None:
            raise SystemExit("%s has no [fighter] name line" % rp)
        lines.insert(at + 1, new)
    open(rp, "w").write("\n".join(lines).rstrip("\n") + "\n")
    log("roster.ini: %s" % new)


def main(a):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("anim")
    ap.add_argument("fighter")
    ap.add_argument("out")
    ap.add_argument("--clip", default="0")
    ap.add_argument("--skin", default="0")
    ap.add_argument("--names", default="auto", choices=("auto", "humanoid", "japanese", "words", "mixamo", "hctp"))
    ap.add_argument("--install", nargs=3, metavar=("GAME", "MOD", "ID"))
    ap.add_argument("--style", type=int, choices=(1, 2, 3), help="only while that style is active (ids < 100)")
    o = ap.parse_args(a)
    art = os.path.join(o.install[0], "orig", "mkd", "art") if o.install else None
    if o.fighter == "-":                      # the --install fighter's own main pack
        if not o.install:
            raise SystemExit("fighter '-' needs --install")
        mdir = fighters.mod_path(o.install[0], o.install[1])
        f = next((l.split("=", 1)[1].strip() for l in open(os.path.join(mdir, "roster.ini"))
                  if l.split("=")[0].strip() == "file"), None)
        if not f:
            raise SystemExit("%s/roster.ini has no file = line" % mdir)
        o.fighter = os.path.join(mdir, "files", f + (".orig" if os.path.exists(os.path.join(mdir, "files", f + ".orig")) else ""))
    convert(o.anim, o.fighter, o.out, o.clip, o.skin, o.names, art)
    if o.install:
        install(o.install[0], o.install[1], int(o.install[2], 0), o.out, style=o.style)


if __name__ == "__main__":
    main(sys.argv[1:])
