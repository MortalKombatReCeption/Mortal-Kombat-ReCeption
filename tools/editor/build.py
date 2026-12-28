#!/usr/bin/env python3
"""Build tab core: check an editor fighter against the game's limits, its mod details (mod.ini), turning
it on in the game (mods/load_order.txt), a shareable package (.zip) and installing one, starting the game.

Every edit in the editor already writes into mods/<id>, so "building" = checking that what is there will
load, then packaging it.

Package = a zip with one folder <mod id>/ (mod.ini, roster.ini, editor.json, files/, audio/, pictures/).
HEAD / BODY pictures live in the SHARED select-screen file (da_select's or ed_select's pselect.ssf), not in
the mod, so the package carries the original PNGs (pictures/) and install writes them again. Installing
also moves sound numbers that another installed mod already uses (name / win call numbers, the voice
block). Reaction rows (moves transplanted with a reaction of their own) are only reported.

usage: build.py check <game> <mod id>
       build.py export <game> <mod id> <out.zip>
       build.py install <game> <package.zip> [--replace]
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("mkda", "ssf", "mka", "gc"):
    sys.path.insert(0, os.path.join(HERE, "..", sub))
sys.path.insert(0, HERE)

import fighters      # noqa: E402

MAX_NEW = 64              # recomp RS_MAX_NEW: new fighter ids 42..105
MODULE_BUDGET = 188404 + 1  # the biggest stock fighter (Ashrah); DA Shang Tsung once crashed at ~0x1C000, cause unproven
PICTURE_KINDS = ("head", "body", "mini", "alt")


class BuildError(Exception):
    pass


# ----------------------------------------------------------------------------- mod.ini
def read_mod_ini(game, mod_id):
    p = os.path.join(fighters.mod_path(game, mod_id), "mod.ini")
    return fighters.read_ini(p) if os.path.exists(p) else {}


def write_mod_details(game, mod_id, name=None, version=None, author=None, description=None):
    p = os.path.join(fighters.mod_path(game, mod_id), "mod.ini")
    lines = [ln.rstrip("\r\n") for ln in open(p, encoding="latin1")] if os.path.exists(p) else ["[mod]"]
    new = {"name": name, "version": version, "author": author, "description": description}
    done = set()
    for i, ln in enumerate(lines):
        k = ln.split("=", 1)[0].strip().lower() if "=" in ln else None
        if k in new and new[k] is not None:
            lines[i] = "%s = %s" % (k, " ".join(new[k].split()))
            done.add(k)
    for k, v in new.items():
        if v is not None and k not in done:
            lines.append("%s = %s" % (k, " ".join(v.split())))
    open(p, "w", encoding="latin1").write("\n".join(lines) + "\n")


def set_fighter_name(game, mod_id, name):
    import fighter_mod
    name = name.strip().upper()
    if not name or len(name) > 20 or not re.match(r"^[A-Z0-9 .'\-]+$", name):
        raise BuildError("fighter name: 1-20 letters, digits, spaces and . ' -")
    m = fighter_mod.EditMod(game, mod_id)
    m.roster.set("name", name)
    m.roster.save()


# ----------------------------------------------------------------------------- load order
def load_order_lines(game):
    lo = os.path.join(game, "mods", "load_order.txt")
    return [ln.rstrip("\r\n") for ln in open(lo, encoding="latin1")] if os.path.exists(lo) else []


def is_on(game, mod_id):
    for m, on in fighters.enabled_mods(game):
        if m == mod_id:
            return on
    return False


def is_switched_on(game, mod_id):
    """switched on in load_order.txt (it may still be off because a required mod is off)"""
    for ln in load_order_lines(game):
        s = ln.strip()
        if s.lstrip("+-").strip().lower() == mod_id.lower():
            return not s.startswith("-")
    return True        # unlisted mods are on


def set_enabled(game, mod_id, on):
    lines = load_order_lines(game)
    out, hit = [], False
    for ln in lines:
        s = ln.strip()
        if s.lstrip("+-").strip().lower() == mod_id.lower():
            out.append(mod_id if on else "-" + mod_id)
            hit = True
        else:
            out.append(ln)
    if not hit:
        # before the shared select-screen mods, which must stay last (pictures.keep_last)
        at = len(out)
        while at > 0 and out[at - 1].strip().lstrip("+-").lower() in ("da_select", "ed_select"):
            at -= 1
        out.insert(at, mod_id if on else "-" + mod_id)
    os.makedirs(os.path.join(game, "mods"), exist_ok=True)
    open(os.path.join(game, "mods", "load_order.txt"), "w", encoding="latin1").write("\n".join(out) + "\n")


# ----------------------------------------------------------------------------- checks
def _roster_ini(game, m):
    return os.path.join(fighters.mod_path(game, m), "roster.ini")


def check(game, mod_id):
    """[(level, text)] level = "ok" | "warn" | "error" | "info"; an "error" means the game won't load it right"""
    import ces
    import audio
    import fighter_mod
    out = []
    ok = lambda t: out.append(("ok", t))          # noqa: E731
    warn = lambda t: out.append(("warn", t))      # noqa: E731
    err = lambda t: out.append(("error", t))      # noqa: E731
    info = lambda t: out.append(("info", t))      # noqa: E731
    try:
        m = fighter_mod.EditMod(game, mod_id)
    except Exception as e:
        return [("error", "mods/%s: %s" % (mod_id, e))]
    r = m.roster
    name = r.get("name", "")
    # files and sections
    for label, path, secs in (("main costume", m.main, m.sections), ("alternate costume", m.alt, m.alt_sections)):
        if label.startswith("alt") and not r.get("alt_file"):
            continue
        if not path or not os.path.exists(path):
            err("%s: file %s is missing" % (label, r.get("file" if label.startswith("main") else "alt_file")))
            continue
        d = open(path, "rb").read()
        try:
            n = len(ces.top_chunks(d))
        except Exception as e:
            err("%s: %s can't be read (%s)" % (label, os.path.basename(path), e))
            continue
        if n != len(secs):
            err("%s: the file has %d sections but roster.ini lists %d (the game would use the base fighter)"
                % (label, n, len(secs)))
        elif n > fighter_mod.LIMIT_SECTIONS:
            err("%s: %d sections, the game registers at most %d" % (label, n, fighter_mod.LIMIT_SECTIONS))
        else:
            ok("%s: %d sections (limit %d)" % (label, n, fighter_mod.LIMIT_SECTIONS))
        mb = fighter_mod.module_bytes(d, secs)
        if mb >= MODULE_BUDGET:
            warn("%s: script modules total %d KB, more than any stock fighter (%d KB): test a fight"
                 % (label, mb // 1024, MODULE_BUDGET // 1024))
    # moves
    try:
        mv = fighter_mod.read_moves(m.main, m.sections, m.module, r.lines)
        nf = len(mv["functions"])
        bad = [e for e in mv["specials"] if e["kind"] != "fatality" and not 0 < e["func"] <= nf]
        for e in bad:
            err("special on %s: script function #%d does not exist (the module has %d)" % (e.get("button", "?"), e["func"], nf))
        sp = [e for e in mv["specials"] if e["kind"] != "fatality"]
        fat = [e for e in mv["specials"] if e["kind"] == "fatality"]
        (ok if sp else info)("%d special move(s), %d fatalit%s" % (len(sp), len(fat), "y" if len(fat) == 1 else "ies"))
        if not fat:
            info("no fatality: FINISH HIM is skipped and the match just ends")
        ok("styles: " + ", ".join(s["name"] for s in mv["styles"] if s["module"]))
    except Exception as e:
        err("moves can't be read (%s)" % e)
    # moves of other games' mods
    reqs = m.requires()
    active = {x for x, on in fighters.enabled_mods(game) if on}
    have = set(fighters.mod_ids(game))
    for q in reqs:
        if q not in have:
            err("needs the mod %s, which is not installed (its moves would crash)" % q)
        elif q not in active:
            warn("needs the mod %s, which is switched off: this fighter stays off too" % q)
    if reqs and all(q in active for q in reqs):
        ok("needs %s: installed and on" % ", ".join(reqs))
    # roster space
    new = 0
    for x in fighters.enabled_mods(game):
        if x[1] and x[0] != mod_id and os.path.exists(_roster_ini(game, x[0])):
            new += sum(1 for s in fighters.roster_sections(_roster_ini(game, x[0]))
                       if not any(k == "replace" for k, _ in s) and any(k == "name" for k, _ in s))
    if new + 1 > MAX_NEW:
        err("%d new fighters are on already: the game has room for %d (turn some mods off)" % (new, MAX_NEW))
    else:
        ok("room on the select screen: %d of %d new fighters used" % (new + 1, MAX_NEW))
    # clashes with other mods
    rows = {int(v.split()[0], 0): " ".join(v.split()) for k, v in r.lines if k == "reaction" and v.split()}
    sids = set(r.sounds)
    names = {}
    for key, bank in (("voice", "da_names"), ("win", "da_wins")):
        v = audio.num(r.get(key))
        if v is not None and audio.find_mod_sound(os.path.join(m.dir, "audio"), bank, v):
            names[(bank, v)] = key          # only a file of our own can clash (a copy reuses the original's call)
    for x, on in fighters.enabled_mods(game):
        if not on or x == mod_id:
            continue
        p = _roster_ini(game, x)
        if os.path.exists(p):
            orows = {}
            for ln in open(p, encoding="latin1"):
                k, _, v = ln.split(";")[0].partition("=")
                if k.strip().lower() == "reaction" and v.split():
                    orows[int(v.split()[0], 0)] = " ".join(v.split())
            for row in sorted(set(rows) & set(orows)):
                if rows[row] != orows[row]:   # the same line (a copy and its original) is harmless
                    err("reaction row 0x%x is also used by %s: one of the two moves will react wrongly" % (row, x))
            clash = sids & {s for s, _ in audio.read_sounds(p)}
            if clash:
                warn("%d sound id(s) also used by %s (0x%x..): the later mod in the load order wins"
                     % (len(clash), x, min(clash)))
        for (bank, n), key in names.items():
            if audio.find_mod_sound(os.path.join(fighters.mod_path(game, x), "audio"), bank, n):
                warn("announcer %s call number %d is also a file of %s" % ("name" if key == "voice" else "win", n, x))
    # pictures
    import pictures
    P = pictures.Pictures(game, mod_id)
    for k in PICTURE_KINDS:
        if P.source(k):
            ok("%s picture: your own" % k.upper())
    if not P.source("head"):
        info("HEAD picture: the copied fighter's (Pictures tab to change)")
    if not P.source("body"):
        info("BODY picture: the copied fighter's")
    if r.get("portrait") and r.get("portrait").upper().startswith("HEAD_ED_"):
        nm = r.get("portrait")
        found = False
        for p in pictures.ensure_shared(game, log=lambda *a: None) if os.path.isdir(os.path.join(game, "mods")) else []:
            try:
                found = found or pictures.find_item(open(p, "rb").read(), nm) is not None
            except Exception:
                pass
        if not found:
            warn("%s is missing from the select-screen file (Build: Write pictures again)" % nm)
    # sounds
    if audio.num(r.get("voice")) is None:
        info("no announcer name call (Audio tab)")
    # turned on
    if not is_switched_on(game, mod_id):
        warn("the mod is switched off: the fighter is not in the game")
    elif mod_id not in active:
        warn("the mod is switched on but stays off (a mod it needs is off)")
    else:
        ok("on in the game as %s (extra select pages: R3 / Tab)" % (name or mod_id))
    return out


def rewrite_pictures(game, mod_id, log=print):
    import pictures
    P = pictures.Pictures(game, mod_id)
    P.write_select(log)
    if P.source("mini"):
        P.write_mini(log)
    if P.source("alt"):
        P.write_alt(log)


# ----------------------------------------------------------------------------- package
def export(game, mod_id, out, log=print):
    src = fighters.mod_path(game, mod_id)
    if not os.path.isfile(os.path.join(src, "mod.ini")):
        raise BuildError("mods/%s is not a mod" % mod_id)
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for dp, dn, fn in os.walk(src):
            dn[:] = sorted(d for d in dn if d != "__pycache__")
            for f in sorted(fn):
                p = os.path.join(dp, f)
                z.write(p, os.path.join(mod_id, os.path.relpath(p, src)).replace(os.sep, "/"))
                n += 1
        z.writestr("%s/PACKAGE.txt" % mod_id,
                   "Mortal Kombat: ReCeption port fighter mod, made with the D3KOMP Editor.\n"
                   "Install: D3KOMP Editor -> Build tab -> Install a package... (it also puts the select-screen\n"
                   "pictures in place). By hand: unzip into the game's mods folder (pictures then don't show).\n"
                   "Needs: %s\n" % (", ".join(fighters.mod_requires(game, mod_id)) or "nothing else"))
    log("%s: %d files, %d KB" % (out, n, os.path.getsize(out) // 1024))
    return out


def package_info(zpath):
    """(mod id, mod.ini dict) of a package"""
    with zipfile.ZipFile(zpath) as z:
        tops = {n.split("/")[0] for n in z.namelist() if "/" in n}
        ids = [t for t in tops if "%s/mod.ini" % t in z.namelist()]
        if len(ids) != 1:
            raise BuildError("not a fighter package: it must hold one folder with a mod.ini")
        mid = ids[0]
        if not re.match(r"^[A-Za-z0-9_\-]{1,40}$", mid):
            raise BuildError("bad mod folder name %r" % mid)
        txt = z.read("%s/mod.ini" % mid).decode("latin1")
        ini = {}
        for ln in txt.splitlines():
            if "=" in ln and not ln.strip().startswith((";", "#", "[")):
                k, v = ln.split("=", 1)
                ini[k.strip().lower()] = v.strip()
        return mid, ini


def install(game, zpath, replace=False, log=print):
    mid, ini = package_info(zpath)
    mods = os.path.join(game, "mods")
    dst = os.path.join(mods, mid)
    root = os.path.realpath(dst)
    with zipfile.ZipFile(zpath) as z:                      # every path checked before anything is written
        for n in z.namelist():
            out = os.path.realpath(os.path.join(mods, n))
            if not n.startswith(mid + "/") or not (out == root or out.startswith(root + os.sep)):
                raise BuildError("unsafe path in the package: %s" % n)
    if os.path.exists(dst):
        if not replace:
            raise BuildError("mods/%s already exists" % mid)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        keep = os.path.join(game, "backups", "mods", "%s_%s" % (mid, ts))
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        shutil.move(dst, keep)
        log("the installed mods/%s was moved to %s" % (mid, os.path.relpath(keep, game)))
    with zipfile.ZipFile(zpath) as z:
        root = os.path.realpath(dst)
        for info in z.infolist():
            n = info.filename
            if not n.startswith(mid + "/") or n.endswith("/") or n == mid + "/PACKAGE.txt":
                continue
            out = os.path.realpath(os.path.join(mods, n))
            if not out.startswith(root + os.sep):           # no ../ or absolute paths
                raise BuildError("unsafe path in the package: %s" % n)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with z.open(info) as s, open(out, "wb") as d:
                shutil.copyfileobj(s, d)
    set_enabled(game, mid, True)
    log("installed mods/%s (%s)" % (mid, ini.get("name", mid)))
    fix_sound_clashes(game, mid, log)
    if os.path.exists(os.path.join(dst, "editor.json")):
        try:
            rewrite_pictures(game, mid, log)
        except Exception as e:
            log("pictures not written (%s)" % e)
    missing = [q for q in fighters.mod_requires(game, mid) if not os.path.isdir(os.path.join(mods, q))]
    if missing:
        log("NOTE: it needs %s, which you don't have: it stays off until they are installed" % ", ".join(missing))
    return mid


def fix_sound_clashes(game, mid, log=print):
    """give the installed mod free name / win numbers and a free voice block if another mod uses its"""
    import audio
    import fighter_mod
    try:
        m = fighter_mod.EditMod(game, mid)
    except Exception:
        return
    A = audio.EditAudio(game, mid)
    others = [x for x in fighters.mod_ids(game) if x != mid]
    changed = False
    for key, bank in (("voice", "da_names"), ("win", "da_wins")):
        n = audio.num(m.roster.get(key))
        mine = audio.find_mod_sound(os.path.join(m.dir, "audio"), bank, n) if n is not None else None
        if not mine:
            continue
        if not any(audio.find_mod_sound(os.path.join(fighters.mod_path(game, x), "audio"), bank, n) for x in others):
            continue
        taken = set()
        for x in others:
            d = os.path.join(fighters.mod_path(game, x), "audio", bank)
            if os.path.isdir(d):
                taken |= {int(f.split("_")[0].split(".")[0]) for f in os.listdir(d) if f.split("_")[0].split(".")[0].isdigit()}
        new = next(k for k in range(64, 255) if k not in taken)
        ext = os.path.splitext(mine)[1]
        os.rename(mine, os.path.join(os.path.dirname(mine), "%d_%s%s" % (new, A.stem, ext)))
        m.roster.set(key, str(new))
        a = A.info.setdefault("audio", {})
        if a.get("name" if key == "voice" else "win") is not None:
            a["name" if key == "voice" else "win"] = new
        log("announcer %s call moved from number %d to %d (another mod uses %d)" % (bank[3:], n, new, n))
        changed = True
    vb = audio.num(m.roster.get("voice_base"))
    if vb is not None and m.roster.sounds:
        used = set()
        for x in others:
            p = _roster_ini(game, x)
            if os.path.exists(p):
                used |= {s for s, _ in audio.read_sounds(p)}
        if used & set(m.roster.sounds):
            blocks = [b for b in list(range(0x2000, 0x7000, 0x80)) + list(range(0x7200, 0x8000, 0x80))
                      if not any(i in used for i in range(b, b + 0x80))]
            if not blocks:
                log("WARNING: no free sound ids left for its voices")
            else:
                nb = blocks[0]
                m.roster.sounds = {nb + (s - vb): v for s, v in m.roster.sounds.items()}
                m.roster.set("voice_base", "0x%x" % nb)
                A.info.setdefault("audio", {})["block"] = nb
                log("voice lines moved to sound ids 0x%x.. (another mod uses 0x%x..)" % (nb, vb))
                changed = True
    if changed:
        m.roster.save()
        A._save_info()


# ----------------------------------------------------------------------------- start the game
APPIMAGE_VARS = ("PYTHONHOME", "PYTHONPATH", "PYTHONNOUSERSITE", "PYTHONDONTWRITEBYTECODE", "QT_PLUGIN_PATH",
                 "QT_QPA_PLATFORM_PLUGIN_PATH", "APPIMAGE", "APPDIR", "ARGV0", "OWD", "MKD_DATA_DIR",
                 "LD_LIBRARY_PATH", "GTK_USE_PORTAL")


def game_command(game):
    """(argv, env) that starts the game in folder `game`, or (None, why)"""
    env = {k: v for k, v in os.environ.items() if k not in APPIMAGE_VARS}
    if sys.platform == "win32":
        # Windows package: the game is in <game>\runtime (started by the starters with these folders set)
        for d in (os.path.join(game, "runtime"), game):
            p = os.path.join(d, "mkd_pc.exe")
            if os.path.exists(p):
                env.update(MKD_DATA_DIR=game, MKD_BIN_DIR=d)
                return [p, "--recomp"], env
        return None, "no runtime\\mkd_pc.exe in the game folder"
    run = os.path.join(game, "run.sh")
    if os.path.exists(run):
        return ["/bin/sh", run], env
    for f in sorted(os.listdir(game)):
        if f.lower().startswith(("mkdeception", "mortalkombatdeception")) and f.endswith(".AppImage"):
            env["MKD_DATA_DIR"] = game
            return [os.path.join(game, f), "--game"], env
    p = os.path.join(game, "mkd_pc")
    if os.path.exists(p):
        return [p], env
    return None, "no run.sh, game AppImage or mkd_pc in the game folder"


def start_game(game):
    cmd, env = game_command(game)
    if not cmd:
        raise BuildError(env)
    return subprocess.Popen(cmd, cwd=game, env=env, stdin=subprocess.DEVNULL,
                            start_new_session=(sys.platform != "win32"))


def main(a):
    if len(a) == 3 and a[0] == "check":
        for lv, t in check(a[1], a[2]):
            print("%-5s %s" % (lv, t))
    elif len(a) == 4 and a[0] == "export":
        export(a[1], a[2], a[3])
    elif len(a) in (3, 4) and a[0] == "install":
        install(a[1], a[2], replace="--replace" in a)
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
