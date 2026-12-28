#!/usr/bin/env python3
"""Kreate-A-Fighter: make the fighter the in-game builder (src/recomp/kreate.inc.c) describes.

  kreate_make.py <recipe file> <game folder>

mkd_pc runs this when KREATE THIS FIGHTER is chosen (src/pc/kreate_pc.c). The recipe lies in the library's folder
(<mod>/files/kreate/new_fighter.txt); the library's src/ holds the Armageddon files it is made from. Result: a normal
fighter mod KFighters/kreated_<name>[_n] (roster.ini, files/art/<x>.ssf) in the game folder, beside save/, so it can be
shared by copying that one folder; the game, launcher and editor read KFighters/ like mods/.
The tools find the game files as tools/<x>/../../orig; where that doesn't exist (inside the AppImage) this script runs
again from a copy of the tools in <game>/cache/kreate_tools, beside a link to <game>/orig (as the importer does).
The answer goes into <recipe>.done: "ok <mod folder>" or one line saying what went wrong.

Recipe lines (key=value): name, body male|female, skin RRGGBB, part=<item> <RRGGBB> <RRGGBB> (repeated), stance,
attack=<function> (20, X Y A B x neutral up down towards away), special=<fighter>|<name>|<function>|<window>|<button>|
<directions> (up to 4), fatality=<same>, harakiri=<same>, voice=<fighter>, weapon=<fighter whose weapon style becomes style 2>."""
import json
import os
import re
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
KF = "KFighters"
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf", "editor")]


def rgb(h):
    v = int(h, 16)
    return (v >> 16 & 255, v >> 8 & 255, v & 255)


def read_recipe(path):
    r = {"parts": [], "funcs": [], "specials": [], "fatality": None, "harakiri": None, "voice": None}
    for line in open(path, encoding="latin1"):
        line = line.strip()
        if not line or line[0] == ";" or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k == "part":
            n, a, b = v.split()
            r["parts"].append((n, rgb(a), rgb(b)))
        elif k == "attack":
            r["funcs"].append(v)
        elif k in ("special", "fatality", "harakiri"):
            w = v.split("|")
            e = dict(who=w[0], label=w[1], func=w[2], window=int(w[3] or 25), button=w[4].lower(), dirs=w[5].split())
            if k == "special":
                r["specials"].append(e)
            else:
                r[k] = e
        elif k == "skin":
            r["skin"] = rgb(v)
        else:
            r[k] = v
    if len(r["funcs"]) != 20 or not r["parts"] or r.get("body") not in ("male", "female"):
        raise ValueError("the recipe is incomplete")
    return r


def mod_id(game, name):
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:16] or "fighter"
    n, mid = 1, "kreated_" + slug
    while any(os.path.exists(os.path.join(game, x, mid)) for x in ("mods", KF)):
        n += 1
        mid = "kreated_%s_%d" % (slug, n)
    return mid


def make(recipe, game, log=print):
    import cap_fighter
    import fighters
    r = read_recipe(recipe)
    lib = os.path.dirname(os.path.abspath(recipe))
    mka = os.path.join(lib, "src")
    art = fighters.find_ci(os.path.join(game, "orig", "mkd"), "art")
    mid = mod_id(game, r["name"])
    mdir = os.path.join(game, KF, mid)
    key = "k" + re.sub(r"[^a-z0-9]", "", mid[8:])[:7] + "%02d" % (sum(map(ord, mid)) % 100)
    log("making %s/%s (%s, %s)" % (KF, mid, r["name"], r["body"]))
    os.makedirs(mdir)
    try:
        cap_fighter.build(mka, art, mdir, r["body"], r["name"], log=log,
                          recipe=dict(key=key, parts=r["parts"], skin=r.get("skin", (222, 170, 132)),
                                      stance=r.get("stance"), funcs=r["funcs"]))
        open(os.path.join(mdir, "mod.ini"), "w").write("""[mod]
name = %s
author = Kreate-A-Fighter
version = 1.0
description = %s, made in the game's Kreate-A-Fighter from MK: Armageddon's parts.
""" % (r["name"].title(), r["name"].upper()))
        json.dump({"kreated": {k: v for k, v in r.items()}}, open(os.path.join(mdir, "editor.json"), "w"), indent=1)
        extras(game, mid, r, log)
    except Exception:
        import shutil
        shutil.rmtree(mdir, ignore_errors=True)
        raise
    return mdir


def extras(game, mid, r, log):
    """special moves, fatality, hara-kiri and voice of Deception's own fighters"""
    import fighters
    import fighter_mod
    stock = {f.name.upper(): f for f in fighters.scan(game) if f.id is not None and f.id < 30 and not f.mod}
    moves = [("special", e) for e in r["specials"]] + [(k, r[k]) for k in ("fatality", "harakiri") if r.get(k)]
    for kind, e in moves:
        f = stock.get(e["who"].upper())
        if not f:
            log("%s: no fighter %s, left out" % (e["label"], e["who"]))
            continue
        try:
            fighter_mod.EditMod(game, mid).add_move(f, e["func"], kind, e["button"], e["dirs"], e["window"], 1,
                                                    name=e["label"], log=log)
            log("%s %s from %s" % (kind, e["label"], f.name))
        except Exception as x:
            log("%s %s left out: %s" % (kind, e["label"], x))
    w = (r.get("weapon") or "").split("|")[0].strip()
    if w:
        f = stock.get(w.upper())
        try:
            if not f:
                raise ValueError("no fighter %s" % w)
            weapon(game, mid, f, log)
            em = fighter_mod.EditMod(game, mid)          # the style's name on the select screen
            names = [x.strip() for x in (em.roster.get("styles") or "").split(",")] + ["", "", ""]
            names[1] = re.sub(r"\s*\(.*\)", "", (r.get("weapon") or "").split("|")[-1]).strip().upper() or names[1]
            em.roster.set("styles", ", ".join(names[:3]))
            em.roster.save()
        except Exception as x:
            log("weapon left out: %s" % x)
    v = stock.get((r.get("voice") or "").upper())
    if v:
        try:
            import audio
            audio.EditAudio(game, mid).take_voices(v, log, save=True)
        except Exception as x:
            log("voice left out: %s" % x)


def weapon(game, mid, f, log):
    """the weapon style of Deception's fighter f becomes style 2: its three sections (editor's style swap)
    plus the models its weapon description names and their textures, copied into the fighter's sh_ section"""
    import struct
    import add_special
    import ces
    import fighter_mod as fm
    import mkd_model
    import mko_write
    import style_maker
    d = open(f.main, "rb").read()
    mk, m = fm.main_module(d, f.sections, f.module)
    tops = ces.top_chunks(d)
    slot = idx = None
    for k, st in enumerate(fm.styles_of(m), 1):
        try:
            i = fm.style_files(d, f.sections, st)
        except Exception:
            continue
        if style_maker.module_is_weapon(tops[i[0]][1]):
            slot, idx = k, i
            break
    if not slot:
        raise ValueError("%s has no weapon style" % f.name)
    strs = set(bytes(mko_write.Module(tops[idx[0]][1]).s4c).split(b"\0"))
    shi = next(i for i, (n, t) in enumerate(f.sections) if n.lower().startswith("sh_") or n.lower().endswith("_sh.sec"))
    dsh = add_special.sec_items(tops[shi][1])
    models = [it for it in dsh if it[0] == 4 and it[1].encode() in strs]
    base = {n[:-3] if n.endswith(("_TR", "_RF")) else n for t, n, b in models}
    models += [it for it in dsh if it[0] == 4 and it not in models and it[1] in {x + y for x in base for y in ("_TR", "_RF")}]
    ids = set(re.findall(rb"[A-Za-z_0-9]{4,}", b"".join(b for t, n, b in models)))
    texs = [it for it in dsh if it[0] in (2, 3) and it[2][1:1 + it[2][0]] in ids]
    em = fm.EditMod(game, mid)
    for path, secs in ((em.main, em.sections), (em.alt, em.alt_sections)):
        if not path:
            continue
        t = open(path, "rb").read()
        k = next(i for i, (n, ty) in enumerate(secs) if n.lower().startswith("sh_") or n.lower().endswith("_sh.sec"))
        cur = ces.top_chunks(t)[k][1]
        refl = next((b for ty, n, b in dsh if n == "WEAPREFL"), None)
        if refl is not None:                    # the weapon's reflection map: the owner's (Armageddon's is purple)
            cur = mkd_model.rebuild_section(cur, {i: refl for i, (ty, n, b) in enumerate(add_special.sec_items(cur))
                                                  if n == "WEAPREFL"})
        have = {n for ty, n, b in add_special.sec_items(cur)}
        texs = texs + [it for it in dsh if it[0] == 2 and it[1] not in have and it[1] != "LILHEAD"
                       and it not in texs]      # effect pictures he lacks (sparks)
        add = [it for it in texs + models if it[1] not in have]
        new = add_special.sec_append(cur, add)
        dtex = [n for ty, n, b in dsh if ty == 3]          # a model's first / last words = its textures' range
        ntex = [n for ty, n, b in add_special.sec_items(new) if ty == 3]
        fixed = []
        for ty, n, b in add:
            if ty == 4:
                f0, l0 = struct.unpack_from("<2I", b, 0)
                if f0 < len(dtex) and dtex[f0] in ntex:
                    b = struct.pack("<2I", ntex.index(dtex[f0]), l0 + ntex.index(dtex[f0]) - f0) + b[8:]
            fixed.append((ty, n, b))
        open(path, "wb").write(mkd_model.rebuild_ssf(t, {k: add_special.sec_append(cur, fixed)}))
    log("weapon %s: %s" % (f.name, ", ".join(n for ty, n, b in models + texs)))
    fm.EditMod(game, mid).replace_style(2, f, slot, log=log)


def main(a):
    if len(a) < 2:
        print(__doc__)
        return 1
    recipe, game = a[0], os.path.abspath(a[1])
    if not os.path.isdir(os.path.join(HERE, "..", "..", "orig")) and not os.environ.get("MKD_KREATE_WORK"):
        try:
            import shutil
            import subprocess
            sys.path.insert(0, os.path.join(HERE, ".."))
            import dirlink
            work = os.path.join(game, "cache", "kreate_tools")
            dirlink.clear_work(work)
            os.makedirs(work)
            shutil.copytree(os.path.join(HERE, ".."), os.path.join(work, "tools"), symlinks=False,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "headless", "appimage"))
            dirlink.link_dir(os.path.join(game, "orig"), os.path.join(work, "orig"))
            env = dict(os.environ, MKD_KREATE_WORK="1", PYTHONDONTWRITEBYTECODE="1")
            return subprocess.call([sys.executable, "-u", os.path.join(work, "tools", "mka", "kreate_make.py"), recipe, game], env=env)
        except Exception as e:
            traceback.print_exc()
            answer = ("COULD NOT MAKE THE FIGHTER: %s" % e).upper()[:90]
            open(recipe + ".done", "w").write(answer + "\n")
            return 0
    try:
        mdir = make(recipe, game)
        answer = "ok " + os.path.abspath(mdir)
    except Exception as e:
        traceback.print_exc()
        answer = ("COULD NOT MAKE THE FIGHTER: %s" % e).upper()[:90]
    open(recipe + ".done", "w").write(answer + "\n")
    print("[kreate] " + answer)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
