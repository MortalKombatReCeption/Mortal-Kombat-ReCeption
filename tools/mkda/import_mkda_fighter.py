#!/usr/bin/env python3
"""Import a fighter from the user's own MK: Deadly Alliance files as a new Deception fighter mod.

usage: import_mkda_fighter.py <mkda artxbox dir> <recipe.ini> <out mod dir> [--keep work dir]

Generic steps (each one an existing tool, see CLAUDE.md B9):
  1. body + textures + own skeleton + limb numbers: build_fighter.py on Drahmin's MKD file
     (orig/mkd/art/mkda_drahmin.ssf is the structural template, as for Reptile)
  2. MKDA's own cloth physics for this costume: add_cloth.py
  3. the three fighting styles, translated from the MKDA style modules (style_translate.py +
     style_label.py): styles 1 and 2 are appended (add_style.py), style 3 is written over
     Drahmin's unused Iron Club sections (6 iron_club.mko, 7 style_iron_club.sec,
     10 iron_club_anims.sec) to stay under the 22-section pack limit; a weapon style (MKDA top
     chunk 2 exists) uses Quan Chi's broadsword.mko as template and gets the MKDA weapon model
     (add_weapon.py)
  4. pause-menu move list from MKDA movelist_data.ssf (mkda_movelist.py + movelist.py)
  5. recipe steps: specials / fatalities / anim replacements (add_special.py, anim_replace.py,
     a python plug-in) - per fighter, because MKDA ran specials and fatalities in engine code
  6. his own MKDA blood colour (da_blood.py)
  7. the alternate costume: the same pack again with the body of alt_<x>.ssf (MKDA has none for Mokap,
     Moloch and Blaze) -> da_<x>_alt.ssf, roster.ini alt_file
  8. <out>/files/art/da_<x>.ssf, roster.ini, mod.ini

MKDA fighter file layout (all 24): top chunks 0/1 body (2 colour sets), 2 weapon (absent for
moloch / torch: everything after it is one lower), 3 fighter script, 4/5 6/7 8/9 style label art +
style script, 10 special/fatality anims, 11-13 the styles' anims, 14 idles.

recipe.ini:
  [fighter]
  name = KANO                 ; select screen / HUD name
  source = kano               ; <mkda dir>/<source>.ssf
  movelist = kano_movelist    ; module in movelist_data.ssf
  movelist_add = 3 NAME = {,:+X  ; repeatable: extra move list line (category 0-2 style, 3 special)
  file = da_kano.ssf          ; pack name in the mod (art/<file>; default da_<source>.ssf)
  texmap = 0:tongue = face    ; optional, repeatable: build_fighter texture folds
  alt_texmap / alt_blood = red   ; the same for the alternate costume
  victory = V_badaz_into V_badaz_loop ; victory pose (default: the first V_<x>_into / _loop pair)
  alt_body = body_da_kano_alt ; select screen art of the alternate costume (mkda_portraits.py)
  style1 = <name>             ; optional overrides of the style names (default: the MKDA module's
  style2 = <name>             ;  function prefix, e.g. crab_1 -> crab)
  style3 = <name>
  native1 = baraka.ssf hunggar.mko style_hung_gar.sec hunggar_anims.sec   ; use a Deception style
  special = b 3 forward down  ; roster.ini lines, copied as they are
  fatality = y 1 forward back forward down
  [steps]
  step = special <donor.ssf> <spec.ini>          ; add_special.py
  step = mkda [--n135=<x>=<func>,...] <func> [<func> ...]  ; the fighter's own MKDA special scripts
                                                 ;   (builtin_specials.py; --n135 maps MKDA engine spawns)
  step = anims <map.txt>                         ; anim_replace.py
  step = python <script.py> [args]               ; script <in.ssf> <out.ssf> [args], or the
                                                 ;   order given with $IN / $OUT; $MKDA = MKDA art dir
  sounds = 0x7600             ; [fighter] key: the fighter's own MKDA voice + move sounds as mod sound ids
                              ; from here (0x100 ids; see mkda_sounds.py; 0x7200/0x7400 = Goro/Shao Kahn)
  extra = <name> <type>                          ; pack records the steps appended (roster extra)
"""
import configparser
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces          # noqa: E402
import mkda_vm      # noqa: E402
import mkd_model    # noqa: E402
import add_special  # noqa: E402
import style_label  # noqa: E402
import add_cloth    # noqa: E402

TEMPLATE = os.path.join(ROOT, "orig/mkd/art/mkda_drahmin.ssf")
MARTIAL = (os.path.join(ROOT, "orig/mkd/art/baraka.ssf"), 9, 17, 10)       # hunggar.mko, anims, label
WEAPON = (os.path.join(ROOT, "orig/mkd/art/mkda_quanchi.ssf"), 10, 16, 11)  # broadsword.mko
INPLACE = {"mko": 6, "sec": 7, "anims": 10}       # Drahmin's Iron Club sections


def run(*args):
    args = [str(a) for a in args]
    print("$ " + " ".join(os.path.basename(a) if a.startswith("/tmp") else a for a in args))
    r = subprocess.run([sys.executable] + args, cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        sys.stderr.write(r.stdout[-3000:] + r.stderr[-3000:])
        raise SystemExit("step failed: %s" % " ".join(args[:2]))
    return r.stdout


def layout(src):
    """MKDA chunk numbers: (has_weapon, [(label, script, anims) x 3])"""
    T = ces.top_chunks(open(src, "rb").read())
    w = 1 if len(T) >= 15 else 0
    styles = [(3 + w + 2 * i, 4 + w + 2 * i, 10 + w + i) for i in range(3)]
    # a weapon style only when chunk 2 holds a weapon model (Mokap's chunk 2 is textures only)
    weapon = bool(w) and mkd_model.body_item(ces.nested_items(T[2][1])[1]) is not None
    return weapon, styles, T


def style_name(chunk):
    names = [n for n, wd in mkda_vm.parse(chunk)["funcs"]]
    pre = {}
    for n in names:
        p = n.split("_")[0]
        pre[p] = pre.get(p, 0) + 1
    return max(pre, key=pre.get)


def main():
    a = sys.argv[1:]
    keep = "--keep" in a
    if keep:
        a.remove("--keep")
    mkda_dir, recipe_p, out_dir = a[:3]
    cp = configparser.ConfigParser(strict=False, inline_comment_prefixes=(";",))
    cp.optionxform = str
    # repeatable keys (special/fatality/texmap/step/extra) -> collect manually
    multi = {}
    sec = None
    for ln in open(recipe_p):
        s = ln.split(";")[0].strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("["):
            sec = s.strip("[]").strip()
            continue
        k, v = [x.strip() for x in s.split("=", 1)]
        multi.setdefault((sec, k), []).append(v)
    get = lambda k, d=None: multi.get(("fighter", k), [d])[0]
    name, source = get("name"), get("source")
    mkda_abs = os.path.abspath(mkda_dir)
    # not "mkda_<x>.ssf": the XBE has leftover packs of that name (mkda_kano, mkda_mokap)
    pack = get("file", "da_%s.ssf" % source)
    src = os.path.join(mkda_dir, source + ".ssf")
    has_weapon, styles, T = layout(src)
    print("%s: %s, weapon style %s, styles %s" % (name, src, has_weapon, styles))

    def build(body_src, alt):
        """the fighter's whole pack with the body of <body_src> -> (file, extra sections)"""
        work = os.path.join(out_dir, "_work" + ("_alt" if alt else ""))
        os.makedirs(work, exist_ok=True)
        W = lambda n: os.path.join(work, n)
        # 1. body
        texmap = W("texmap.txt")
        open(texmap, "w").write("\n".join(multi.get(("fighter", "alt_texmap" if alt else "texmap"), [])) + "\n")
        out = run(os.path.join(HERE, "build_fighter.py"), TEMPLATE, body_src, W("s1.ssf"), texmap, "--own-skeleton", "--body-parts")
        print("\n".join(l for l in out.splitlines() if "WARN" in l or "new item" in l))
        cur = W("s1.ssf")

        # 2. cloth: what MKDA's own startup routine of this costume sets up (an empty function if nothing)
        if add_cloth.setup(source) or add_cloth.setup("alt_" + source):
            print("  " + run(os.path.join(HERE, "add_cloth.py"), cur, W("s2.ssf"), os.path.splitext(os.path.basename(body_src))[0]).strip())
            cur = W("s2.ssf")

        # 3. styles
        extra = []
        inplace = {}
        for i, (lab, scr, anims) in enumerate(styles):
            slot = i + 1
            native = get("native%d" % slot)
            if native:
                donor, smko, ssec, sanims = native.split()
                run(os.path.join(HERE, "add_style.py"), cur, os.path.join(ROOT, "orig/mkd/art", donor), slot, smko, ssec, sanims, W("st%d.ssf" % slot))
                cur = W("st%d.ssf" % slot)
                extra += ["%s 3" % smko, "%s 1" % ssec, "%s 2" % sanims]
                continue
            sname = get("style%d" % slot) or style_name(T[scr][1])
            weapon = has_weapon and slot == 3
            tp, tch, tach, tlab = WEAPON if weapon else MARTIAL
            label = ("TGA_STYLE_" + sname.upper())[:18]   # must fit the template label's name table
            last = slot == 3
            sec_name = "style_iron_club.sec" if last else "style_%s.sec" % sname
            anims_name = "iron_club_anims.sec" if last else "%s_anims.sec" % sname
            pre = W(sname)
            run(os.path.join(HERE, "style_translate.py"), src, scr, anims, tp, tch, tach, sname, pre,
                "--label", label, "--label-width", style_label.width(src, lab), "--sec", sec_name, "--anims-sec", anims_name)
            run(os.path.join(HERE, "style_label.py"), tp, tlab, src, lab, label, pre + "_label.sec", 0 if weapon else 40)
            if weapon:
                run(os.path.join(HERE, "add_weapon.py"), cur, src, get("weapon", "auto"), W("w.ssf"))
                cur = W("w.ssf")
            if last:
                inplace = {INPLACE["mko"]: pre + ".mko", INPLACE["sec"]: pre + "_label.sec", INPLACE["anims"]: pre + "_anims.sec"}
            else:
                run(os.path.join(HERE, "add_style.py"), cur, "-", slot, pre + ".mko", pre + "_label.sec", pre + "_anims.sec", W("st%d.ssf" % slot))
                cur = W("st%d.ssf" % slot)
                extra += ["%s.mko 3" % sname, "%s 1" % sec_name, "%s 2" % anims_name]
        if inplace:
            d = open(cur, "rb").read()
            d = mkd_model.rebuild_ssf(d, {k: open(v, "rb").read() for k, v in inplace.items()})
            open(W("st3.ssf"), "wb").write(d)
            cur = W("st3.ssf")
            print("style 3 written over Drahmin's Iron Club sections (slot keeps iron_club.mko)")

        # 5. recipe steps
        mkda_abs = os.path.abspath(mkda_dir)

        def subst_file(rel, n):
            """spec / map file with $MKDA replaced by the user's MKDA art folder (copy in the work dir)"""
            txt = open(os.path.join(ROOT, rel)).read()
            if "$MKDA" not in txt:
                return os.path.join(ROOT, rel)
            out = W("step%d_%s" % (n, os.path.basename(rel)))
            open(out, "w").write(txt.replace("$MKDA", mkda_abs))
            return out
        for n, step in enumerate(multi.get(("steps", "step"), [])):
            # split first, then substitute: the MKDA folder path may contain spaces
            kind, *args = [t.replace("$MKDA", mkda_abs) for t in step.split()]
            nxt = W("x%d.ssf" % n)
            if kind == "special":
                out = run(os.path.join(HERE, "add_special.py"), cur, os.path.join(ROOT, args[0]), subst_file(args[1], n), nxt)
                print("\n".join("  " + l for l in out.splitlines() if "#" in l or "extra" in l or "special =" in l or "fatality" in l))
            elif kind == "mkda":
                # the fighter's own MKDA special scripts, translated like the built-in fighters' (builtin_specials.py)
                opts = [a for a in args if a.startswith("--")]        # e.g. --n135=6=<func>,7=<func>
                if get("sounds", ""):
                    opts.append("--snd=%s:%s" % (source, get("sounds")))
                out = run(os.path.join(HERE, "builtin_specials.py"), *opts, cur, os.path.join(mkda_abs, source + ".ssf"), nxt,
                          *[a for a in args if not a.startswith("--")])
                print("\n".join("  " + l for l in out.splitlines() if " = #" in l or "anim 0x" in l or "dropped" in l))
            elif kind == "anims":
                run(os.path.join(HERE, "anim_replace.py"), cur, subst_file(args[0], n), nxt)
            elif kind == "python":
                if "$IN" in args or "$OUT" in args:      # explicit argument order
                    out = run(os.path.join(ROOT, args[0]), *[cur if x == "$IN" else nxt if x == "$OUT" else x for x in args[1:]])
                else:
                    out = run(os.path.join(ROOT, args[0]), cur, nxt, *args[1:])
                print("\n".join("  " + l for l in out.splitlines()[-6:]))
            else:
                raise SystemExit("unknown step " + kind)
            cur = nxt
        extra += multi.get(("steps", "extra"), [])

        # 4. move list (last: steps may add functions but not move list entries)
        ml_name = get("movelist", source + "_movelist")
        import mkda_movelist
        have = mkda_movelist.modules(os.path.join(mkda_dir, "movelist_data.ssf"))
        if ml_name in have:
            ml = W("movelist.txt")
            run(os.path.join(HERE, "mkda_movelist.py"), os.path.join(mkda_dir, "movelist_data.ssf"), ml_name, ml)
            adds = multi.get(("fighter", "movelist_add"), [])
            if adds:                                   # moves MKDA's list leaves out (e.g. Mavado's hook escape)
                open(ml, "a").write("".join("move %s\n" % v for v in adds))
            run(os.path.join(HERE, "movelist.py"), cur, ml, W("final.ssf"))
            cur = W("final.ssf")
        else:
            print("no %s in movelist_data.ssf (boss / hidden fighter): template move list kept" % ml_name)

        nsec = struct.unpack_from("<I", open(cur, "rb").read(), 0x10)[0]
        if nsec > 22:
            raise SystemExit("%d sections: the game registers at most 22 per fighter pack" % nsec)
        # his own MKDA blood (Cyrax's alt skin, a man, keeps the red: recipe `alt_blood = red`)
        if not (alt and get("alt_blood") == "red"):
            print("  " + run(os.path.join(HERE, "da_blood.py"), cur, src, W("blood.ssf")).strip())
            cur = W("blood.ssf")
        alt_p = os.path.join(mkda_dir, "alt_%s.ssf" % source)
        print("  " + run(os.path.join(HERE, "face_damage.py"), cur, body_src, os.path.join(mkda_dir, source + ".ssf"),
                         alt_p if os.path.isfile(alt_p) else "-", W("face.ssf")).strip())
        cur = W("face.ssf")
        # his MKDA victory pose (player data field 78; recipe `victory = <into> <loop>`, default the
        # first V_<style>_into / _loop pair of <x>.ssf)
        vic = (get("victory", "") or "auto -").split()
        print("  " + run(os.path.join(HERE, "victory.py"), cur, os.path.join(mkda_dir, source + ".ssf"),
                         vic[0], vic[1], W("victory.ssf")).strip().replace("\n", "\n  "))
        cur = W("victory.ssf")
        return cur, extra

    cur, extra = build(src, False)
    nsec = struct.unpack_from("<I", open(cur, "rb").read(), 0x10)[0]
    alt_src = os.path.join(mkda_dir, "alt_%s.ssf" % source)
    alt_cur = None
    if os.path.isfile(alt_src):
        alt_cur, alt_extra = build(alt_src, True)
        # roster.ini's function numbers / section names serve both costumes
        f1, f2 = [add_special.main_module(open(x, "rb").read())[1] for x in (cur, alt_cur)]
        n1, n2 = [[m.name(f[0]) for f in m.funcs] for m in (f1, f2)]
        if n1 != n2 or extra != alt_extra:
            raise SystemExit("the two costumes' packs differ: %s / %s; %s / %s" % (n1, n2, extra, alt_extra))

    # 6. mod folder
    os.makedirs(os.path.join(out_dir, "files", "art"), exist_ok=True)
    shutil.copy(cur, os.path.join(out_dir, "files", "art", pack))
    lines = ["; generated by tools/mkda/import_mkda_fighter.py from %s" % os.path.basename(recipe_p),
             "[fighter]", "name = %s" % name, "base = 40", "file = art/%s" % pack]
    if alt_cur:
        alt_pack = os.path.splitext(pack)[0] + "_alt.ssf"
        shutil.copy(alt_cur, os.path.join(out_dir, "files", "art", alt_pack))
        lines.append("alt_file = art/%s" % alt_pack)
    if extra:
        lines.append("extra = " + ", ".join(extra))
    for k in ("special", "fatality", "reaction", "portrait", "body", "alt_body", "styles", "voice"):
        for v in multi.get(("fighter", k), []):
            lines.append("%s = %s" % (k, v))
            if k == "voice":
                lines.append("win = %s" % v)      # "<name> wins": da_select/audio/da_wins/<same n>
    if get("sounds", ""):
        import mkda_sounds
        snd = mkda_sounds.convert(os.path.join(mkda_abs, "..", "sndsxbox"), source, int(get("sounds", ""), 0), out_dir)
        if snd:
            lines += snd[0] + snd[1]
        else:
            print("WARNING: no %s / %s sound banks in the disc's sndsxbox folder: %s keeps stand-in "
                  "voices and silent special moves" % (*mkda_sounds.bank_files(source)[::2], name))
    open(os.path.join(out_dir, "roster.ini"), "w").write("\n".join(lines) + "\n")
    open(os.path.join(out_dir, "mod.ini"), "w").write(
        "[mod]\nname = %s (MK: Deadly Alliance)\nauthor = tools/mkda/import_mkda_fighter.py\nversion = 0.1\n"
        "description = %s from your own MK: Deadly Alliance disc as a new fighter (select page 2).\n" % (name.title(), name.title()))
    print("%s: %d sections -> %s" % (name, nsec, out_dir))
    if not keep:
        for x in ("_work", "_work_alt"):
            shutil.rmtree(os.path.join(out_dir, x), ignore_errors=True)


if __name__ == "__main__":
    main()
