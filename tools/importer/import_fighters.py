#!/usr/bin/env python3
"""Build the extra-fighter mods from the user's own discs (launcher: Mods tab -> Extra fighters).

usage: import_fighters.py --game <game dir> [--mkda <MKDA Xbox .iso | folder>]
                          [--gc <MKD GameCube .rvz/.wia/.iso/.gcm | extracted folder>]
                          [--mka <MK Armageddon Wii .rvz/.wia/.iso | extracted folder>]
                          [--mkax <MK Armageddon Xbox .iso | extracted folder>]
                          [--mods <dir>] [--keep] [--arenas]

<game dir> holds orig/mkd (the extracted Deception Xbox disc: templates and donor moves come from
it). Writes into <mods> (default <game>/mods), replacing only the folders it builds:
  from MK: Deadly Alliance (Xbox):  da_scorpion, da_subzero, da_blind (Kenshi),
      da_drunkenfighter (Bo' Rai Cho), da_reptile, da_cyrax, da_kano, da_khan (Hsu Hao), da_mavado,
      da_mokap, da_moloch, da_torch (Blaze)   new fighters, select page 2
      da_builtin   specials / projectiles / fatalities / move lists for Deception's 11 MKDA fighters
      da_select    select-screen portraits + announcer name calls
  from MK: Deception (GameCube):    gc_goro, gc_shaokahn (+ their portraits in da_select)
  from MK: Armageddon (Wii):        mka_khameleon (+ her portrait in da_select)
  from MK: Armageddon (Xbox):       mka_blaze, the boss, mka_chameleon (the male one), twenty more
                                    fighters (MKAX_FIGHTERS), its arenas in mka_arenas
                                    (+ portraits in da_select)
Every step runs the converter tools in tools/mkda and tools/gc (CLAUDE.md B9/B10) inside a work
folder that mirrors the repo layout (<work>/tools -> these tools, <work>/orig -> <game>/orig), so
the tools' repo-relative paths resolve. Progress for the launcher: lines "PROGRESS <0-100> <text>".
An older hand-built mods/reptile_test is switched off in load_order.txt when da_reptile is built.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path[:0] = [HERE, TOOLS]
import dirlink         # noqa: E402  (work-folder links: symlink on Linux, junction on Windows)

MKDA_NEW = ["reptile", "cyrax", "kano", "khan", "mavado", "mokap", "moloch", "torch",
            "scorpion", "subzero", "blind", "drunkenfighter"]    # blind = Kenshi, drunkenfighter = Bo' Rai Cho
# MKDA artxbox files the converters read: every fighter (new ones + Deception's built-in MKDA
# fighters: builtin_specials reads their MKDA scripts) + move lists + portraits
MKDA_FILES = {"blind", "cage", "cyrax", "drahmin", "drunkenfighter", "jax", "kano", "khan", "kitana",
              "kunglao", "limei", "mavado", "mokap", "moloch", "quanchi", "rayden", "reptile",
              "scorpion", "shangtsung", "sonya", "subzerette", "subzero", "torch", "vamp_f",
              "movelist_data", "pselart", "misc_anims_list", "gameart"}
MKDA_FILES |= {"alt_" + x for x in MKDA_FILES}         # alternate costumes
MKDA_ARENAS = ("acidbath", "canvastraining", "cruins", "dragonfly", "drum_arena", "fortress", "icepalace", "kuatanpalace",
               "losttomb", "portal", "sb_center", "shangentrance", "shang_palace", "lavashrine", "temple", "coffintomb",
               "studio", "ship", "molochlair")         # tools/mkda/da_arena.py ARENAS
GC_FIGHTERS = {"goro": ("gc_goro", 103, 24), "shaokahn": ("gc_shaokahn", 104, 25)}  # mod, announcer event, clip
ANNOUNCER_FILES = ("announcr_names.mbx", "announcr_names.msx", "announcr.mbx", "announcr.msx")
# fighters' own voice / move sounds (tools/mkda/mkda_sounds.py)
sys.path[:0] = [os.path.join(TOOLS, "mkda")]
import mkda_sounds     # noqa: E402
MKDA_BANKS = tuple(sorted({f for x in mkda_sounds.BANKS for f in mkda_sounds.bank_files(x)}))
import da_arena        # noqa: E402
# arenas' own music / ambience banks (tools/mkda/da_arena.py MUSIC)
ARENA_BANKS = tuple(sorted({b + e for m, o, a in da_arena.MUSIC.values() for b in (m, a) if b for e in (".mbx", ".msx")}))
MKDA_BANKS += ARENA_BANKS
GC_BANKS = ("fighter_goro", "c_goro", "fighter_sk", "c_shao_kahn", "announcr")


class ConsoleTee:
    """Windows: the launcher reads the importer's output through a pipe, but Windows still opens a console window
    for python.exe, which stayed blank. Every line also goes to that console (CONOUT$), progress lines as
    "[ 42%] text", so the window shows what is being imported."""
    def __init__(self, stream, con):
        self.stream, self.con, self.buf = stream, con, ""

    def write(self, t):
        self.stream.write(t)
        self.buf += t
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if line.startswith("PROGRESS "):
                p = line.split(" ", 2)
                line = "[%3s%%] %s" % (p[1], p[2] if len(p) > 2 else "")
            try:
                self.con.write(line + "\n")
                self.con.flush()
            except (OSError, ValueError):
                pass
        return len(t)

    def flush(self):
        self.stream.flush()

    def __getattr__(self, k):
        return getattr(self.stream, k)


def console_tee():
    if os.name != "nt" or sys.stdout is None or sys.stdout.isatty():
        return                                   # run by hand in a terminal: it already shows everything
    try:
        import ctypes
        if not ctypes.windll.kernel32.GetConsoleWindow():
            return
        ctypes.windll.kernel32.SetConsoleTitleW("Mortal Kombat: ReCeption - importing fighters")
        con = open("CONOUT$", "w", encoding="utf-8", errors="replace")
    except (OSError, AttributeError, ImportError):
        return
    con.write("Mortal Kombat: ReCeption - fighter importer\n"
              "The launcher's Import tab shows the same progress. Leave this window open:\n"
              "closing it stops the import. It closes by itself when the import is done.\n\n")
    con.flush()
    sys.stdout = ConsoleTee(sys.stdout, con)
    sys.stderr = ConsoleTee(sys.stderr, con)


def say(pct, text):
    print("PROGRESS %d %s" % (pct, text), flush=True)


class Run:
    def __init__(self, work, env):
        self.work, self.env = work, env

    def __call__(self, script, *args, quiet=True):
        args = [str(a) for a in args]
        cmd = [sys.executable, os.path.join(self.work, "tools", script)] + args
        r = subprocess.run(cmd, cwd=self.work, env=self.env, capture_output=True, text=True)
        if r.returncode:
            sys.stdout.write(r.stdout[-4000:] + r.stderr[-4000:])
            raise SystemExit("FAILED: %s" % script)
        if not quiet:
            sys.stdout.write(r.stdout)
        return r.stdout

    def sh(self, script, *args):
        env = dict(self.env, PYTHON=sys.executable)
        r = subprocess.run(["bash", os.path.join(self.work, "tools", script)] + [str(a) for a in args],
                           cwd=self.work, env=env, capture_output=True, text=True)
        if r.returncode:
            sys.stdout.write(r.stdout[-4000:] + r.stderr[-4000:])
            raise SystemExit("FAILED: %s" % script)
        return r.stdout


# ------------------------------------------------------------------ disc input
def mkda_input(src, work):
    """-> folder with artxbox/ and sndsxbox/ (MKDA)"""
    if os.path.isdir(src):
        for d in (src, os.path.join(src, "..")):
            if os.path.isfile(os.path.join(d, "artxbox", "movelist_data.ssf")):
                return os.path.abspath(d)
        if os.path.isfile(os.path.join(src, "movelist_data.ssf")):
            return os.path.abspath(os.path.join(src, ".."))
        raise SystemExit("no artxbox/movelist_data.ssf in %s: not MK: Deadly Alliance files?" % src)
    sys.path.insert(0, HERE)
    import xiso
    out = os.path.join(work, "mkda_disc")
    with xiso.XisoReader(src) as x:
        sel, snd_files, ann, top = [], [], {}, []
        print("MK: Deadly Alliance disc: %s (%d MB)" % (src, os.path.getsize(src) >> 20))
        for rel, is_dir, sec, size in x.walk():
            if "/" not in rel:
                top.append(rel + ("/" if is_dir else "") + (" [dir table sector %d, %d bytes]" % (sec, size) if is_dir else ""))
            low = rel.lower().replace("\\", "/")
            base = os.path.basename(low)
            stem = os.path.splitext(base)[0]
            if is_dir:
                continue
            if low.startswith("artxbox/") and low.endswith(".ssf") and (stem in MKDA_FILES or stem in MKDA_ARENAS):
                sel.append((rel, sec, size, low))
            elif low == "default.xbe":
                sel.append((rel, sec, size, low))
            elif base in ANNOUNCER_FILES + MKDA_BANKS:
                # announcer banks may sit in a language subfolder on other disc versions: take the
                # shallowest copy (an "english" folder wins a tie) and store it as sndsxbox/<name>
                rank = (low.count("/"), 0 if "english" in low or "/en" in low else 1)
                if base not in ann or rank < ann[base][0]:
                    ann[base] = (rank, rel, sec, size)
            if "snd" in low.split("/")[0]:
                snd_files.append(rel)
        for base, (rank, rel, sec, size) in sorted(ann.items()):
            sel.append((rel, sec, size, "sndsxbox/" + base))
        if not any(r.lower().endswith("movelist_data.ssf") for r, s, z, d in sel):
            raise SystemExit("%s: no artxbox/movelist_data.ssf: not an MK: Deadly Alliance disc?" % src)
        if any(f not in ann for f in ANNOUNCER_FILES):
            print("note: announcer files missing on this disc: %s (found: %s); sound files on the disc: %s"
                  % (", ".join(sorted(set(ANNOUNCER_FILES) - set(ann))), ", ".join(ann[b][1] for b in sorted(ann)) or "none",
                     ", ".join(snd_files[:60]) or "none"))
            print("disc top level: " + ", ".join(top[:80]))
        for k, (rel, sec, size, dstrel) in enumerate(sel):
            dst = os.path.join(out, dstrel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            x.f.seek(x.part_base + sec * xiso.SECTOR)
            with open(dst, "wb") as o:
                rem = size
                while rem > 0:
                    b = x.f.read(min(rem, 1 << 22))
                    if not b:
                        break
                    o.write(b)
                    rem -= len(b)
            say(2 + 8 * (k + 1) // len(sel), "Reading MK: Deadly Alliance disc: " + os.path.basename(rel))
    return out


def gc_input(src, work):
    """-> folder with art/, sndsgc/, mk6gc_release.elf (MKD GameCube)"""
    if os.path.isdir(src):
        for d in (src, os.path.join(src, "files"), os.path.join(src, "..")):
            if os.path.isfile(os.path.join(d, "art", "goro.ssf")) and os.path.isfile(os.path.join(d, "mk6gc_release.elf")):
                return os.path.abspath(d)
        raise SystemExit("no art/goro.ssf + mk6gc_release.elf in %s: not MK: Deception GameCube files?" % src)
    import gcdisc
    img = gcdisc.Image(src)
    files = img.files()
    if "art/goro.ssf" not in files or "mk6gc_release.elf" not in files:
        raise SystemExit("%s: no art/goro.ssf: not the MK: Deception GameCube disc?" % src)
    want = ["art/%s.ssf" % f for f in ("goro", "goro_alt", "shaokahn", "shaokahn_alt", "pselect")]
    want += [p for p in files if p.startswith("sndsgc/") and os.path.splitext(os.path.basename(p))[0] in GC_BANKS]
    want.append("mk6gc_release.elf")
    out = os.path.join(work, "gc_disc")
    img.extract(out, want, lambda k, t, p: say(50 + 8 * k // t, "Reading MK: Deception GameCube disc: " + os.path.basename(p)))
    return out


MKA_ART, MKA_SND = ("khameleon", "pselart"), ("c_khameleon", "announcr")


def mka_input(src, work):
    """-> folder with art/ and sndsgc/ (MK: Armageddon, Wii)"""
    if os.path.isdir(src):
        for d in (src, os.path.join(src, "files"), os.path.join(src, "DATA", "files"), os.path.join(src, "..")):
            if os.path.isfile(os.path.join(d, "art", "khameleon.ssf")) and os.path.isdir(os.path.join(d, "sndsgc")):
                return os.path.abspath(d)
        raise SystemExit("no art/khameleon.ssf + sndsgc in %s: not MK: Armageddon Wii files?" % src)
    import gcdisc
    img = gcdisc.Image(src)
    files = img.files()
    if "art/khameleon.ssf" not in files:
        raise SystemExit("%s: no art/khameleon.ssf: not the Wii version of MK: Armageddon? "
                         "(Khameleon is only on the Wii disc)" % src)
    want = ["art/%s.ssf" % f for f in MKA_ART]
    want += [p for p in files if p.startswith("sndsgc/") and os.path.splitext(os.path.basename(p))[0] in MKA_SND]
    out = os.path.join(work, "mka_disc")
    img.extract(out, want, lambda k, t, p: say(88 + 3 * k // t, "Reading MK: Armageddon Wii disc: " + os.path.basename(p)))
    return out


MKAX_FILES = ("art/bossblaze.ssf", "art/pselart.ssf", "sndsxbox/fighter_blaze.mbx", "sndsxbox/fighter_blaze.msx",
              "sndsxbox/c_blaze.mbx", "sndsxbox/c_blaze.msx", "sndsxbox/announcr.msx", "art/subway.ssf",
              "art/chameleon.ssf", "sndsxbox/fighter_cham.mbx", "sndsxbox/fighter_cham.msx",
              "sndsxbox/c_chameleon.mbx", "sndsxbox/c_chameleon.msx")

# the fighters of tools/mka/mka_fighter.py: key (file name) -> (voice bank, effect bank). A file that is not on the disc
# only costs that fighter; the alternate costumes (_alt) do not exist for all of them.
MKAX_FIGHTERS = {
    "reptile": ("fighter_rept", "c_reptile"), "rain": ("fighter_rain", "c_rain"), "noob": ("fighter_noob", "c_noob"),
    "smoke": ("fighter_smoke", "c_smoke"), "sektor": ("fighter_sekt", "c_sektor"), "stryker": ("fighter_stryk", "c_stryker"),
    "jarek": ("fighter_jarek", "c_jarek"), "reiko": ("fighter_reiko", "c_reiko"), "fujin": ("fighter_fujin", "c_fujin"),
    "kai": ("fighter_kai", "c_kai"), "taven": ("fighter_taven", "c_taven"), "shinnok": ("fighter_shin", "c_shinnok"),
    "daegon": ("fighter_daegon", "c_daegon"), "sareena": ("fighter_sarena", "c_sareena"),
    "sheeva": ("fighter_sheeva", "c_sheeva"), "motaro": ("fighter_motaro", "c_motaro"),
    "moloch": ("fighter_moloch", "c_moloch"), "meat": ("fighter_meat", "c_meat"),
    "kintaro": ("fighter_kintro", "c_kintaro"), "dragonking": ("fighter_dking", "c_dragon_king"),
    "mokap": ("fighter_mokap", "c_mokap"), "cyrax": ("fighter_cyrax", "c_cyrax"),
    # Dec 31: the rest of Armageddon's roster
    "ashrah": ("fighter_ashrah", "c_ashrah"), "baraka": ("fighter_baraka", "c_baraka"), "boraicho": ("fighter_brc",
    "c_boraicho"), "cage": ("fighter_cage", "c_johnnycage"), "darrius": ("fighter_darrius", "c_darrius"), "dairou":
    ("fighter_dairu", "c_dairu"), "ermac": ("fighter_ermac", "c_ermac"), "drahmin": ("fighter_drahm", "c_drahmin"),
    "frost": ("fighter_frost", "c_frost"), "goro": ("fighter_goro", "c_goro"), "havik": ("fighter_havik",
    "c_havik"), "hotaru": ("fighter_hotaru", "c_hutaro"), "hsuhao": ("fighter_hsu", "c_hsu_hao"), "jade":
    ("fighter_jade", "c_jade"), "jax": ("fighter_jax", "c_jax"), "kabal": ("fighter_kabal", "c_kabal"), "kano":
    ("fighter_kano", "c_kano"), "kenshi": ("fighter_kenshi", "c_kenshi"), "kira": ("fighter_kira", "c_kira"),
    "kitana": ("fighter_kit", "c_kitana"), "kobra": ("fighter_kobra", "c_kobra"), "kunglao": ("fighter_kl",
    "c_kunglao"), "limei": ("fighter_limei", "c_limai"), "liukang": ("fighter_lk", "c_liukang"), "mavado":
    ("fighter_mav", "c_mavado"), "mileena": ("fighter_mlna", "c_mileena"), "nightwolf": ("fighter_nwolf",
    "c_nightwolf"), "nitara": ("fighter_nit", "c_nitara"), "quanchi": ("fighter_qc", "c_quanchi"), "raiden":
    ("fighter_raiden", "c_raiden"), "scorpion": ("fighter_scorp", "c_scorpion"), "shaokahn": ("fighter_kahn",
    "c_shao_kahn"), "shangtsung": ("fighter_st", "c_shangtsung"), "shujinko": ("fighter_shuj", "c_shujinko"),
    "sindel": ("fighter_sindel", "c_sindel"), "sonya": ("fighter_sonya", "c_sonya"), "subzero": ("fighter_sz",
    "c_subzero"), "tanya": ("fighter_tanya", "c_tanya")}
MKAX_NAME = {"dragonking": "ONAGA"}         # name of the pictures, if it is not the file's
MKAX_MORE = ["default.xbe", "art/misc_anims_list.ssf", "art/cap.ssf", "sndsxbox/bg_subway_station.mbx", "sndsxbox/bg_subway_station.msx"] + ["sndsxbox/%s%s" % (b, e) for b in ("fightfx1", "fightfx2", "permanent", "style_weapons")
                                                          for e in (".mbx", ".msx")]
MKAX_MORE += ["art/%s%s.ssf" % (k, s) for k in MKAX_FIGHTERS for s in ("", "_alt")]
MKAX_MORE += ["sndsxbox/%s%s" % (b, e) for v in MKAX_FIGHTERS.values() for b in v for e in (".mbx", ".msx")]
MKAX_DA_VOICES = ["fighter_" + x for x in ("jax", "raiden", "qc", "kl", "cage", "sonya", "nit", "st", "frost", "kit", "drahm",
                                            "cyrax", "kano", "hsu", "mav", "mokap", "moloch", "rept", "blaze", "scorp", "sz",
                                            "kenshi", "brc")]      # = tools/mka/da_voices.py FIGHTERS
MKAX_MORE += sorted({"sndsxbox/%s%s" % (b, e) for b in MKAX_DA_VOICES for e in (".mbx", ".msx")} - set(MKAX_MORE))
# arenas (mka_arena.py all): every Versus / Konquest arena file + the jukebox bank holding their music
MKAX_ARENAS = ("prison_arena armory belltower goros_lair_arena battlearena wastelands reptiles_lair hell lumbermill "
               "pyramidtop meteorstorm firewell soulchamber evil_tower outworldspire kon_jungle4_fa kon_icepath_arena "
               "kon_icepalace_arena kon_firemountain_arena kon_innerspire_arena1 kon_throneroom_fa kon_maproom_fa "
               "kon_sk_throneroom_fa kon_sk_balcony_fa kon_scorpion_lair_fa kon_final_battle_fa kon_forest_fa kon_cave_fa "
               "kon_red_cave_fa").split()
MKAX_MORE += ["art/%s.ssf" % a for a in MKAX_ARENAS] + ["sndsxbox/shell_jukebox.mbx", "sndsxbox/shell_jukebox.msx"]
MKAX_MORE += ["sndsxbox/%s%s" % (b, e) for b in ("bg_wasteland", "bg_battle_arena", "bg_lumber_mill", "bg_outworld",   # trap sounds
              "bg_fire_well", "bg_bell_tower", "bg_armory", "fs_concrete") for e in (".mbx", ".msx")]


def mkax_input(src, work):
    """-> folder with art/ and sndsxbox/ (MK: Armageddon, Xbox)"""
    if os.path.isdir(src):
        for d in (src, os.path.join(src, "..")):
            if all(os.path.isfile(os.path.join(d, f)) for f in MKAX_FILES):
                return os.path.abspath(d)
        raise SystemExit("no art/bossblaze.ssf + sndsxbox in %s: not MK: Armageddon Xbox files?" % src)
    import xiso
    out = os.path.join(work, "mkax_disc")
    with xiso.XisoReader(src) as x:
        have = {rel.lower().replace("\\", "/"): (sec, size) for rel, is_dir, sec, size in x.walk() if not is_dir}
        for f in MKAX_FILES:
            if f not in have:
                raise SystemExit("%s: no %s: not the Xbox version of MK: Armageddon?" % (src, f))
        todo = list(MKAX_FILES) + [f for f in MKAX_MORE if f in have]
        for k, f in enumerate(todo):
            sec, size = have[f]
            dst = os.path.join(out, f)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            x.f.seek(x.part_base + sec * xiso.SECTOR)
            with open(dst, "wb") as o:
                o.write(x.f.read(size))
            say(91 + 2 * k // len(todo), "Reading MK: Armageddon Xbox disc: " + os.path.basename(f))
    return out


# ------------------------------------------------------------------ builds
WANT_ARENAS = False     # --arenas: the arena mods are a work in progress, off unless asked for


def build_arenas(run, mk, out, mods_built):
    """Deadly Alliance's arenas (tools/mkda/da_arena.py)"""
    say(48, "Building the arenas (MK: Deadly Alliance)")
    src = os.path.join(os.path.dirname(out), "mkda_arenas")     # default.xbe + the arena files, lower case names
    os.makedirs(src, exist_ok=True)
    for d in (mk, os.path.join(mk, "artxbox")):
        for f in os.listdir(d):
            stem, ext = os.path.splitext(f.lower())
            if f.lower() == "default.xbe" or (ext == ".ssf" and (stem in MKDA_ARENAS or stem == "gameart")):
                shutil.copy(os.path.join(d, f), os.path.join(src, f.lower()))
    if not os.path.isfile(os.path.join(src, "default.xbe")):
        print("note: no default.xbe in the MK: Deadly Alliance folder: its arenas were left out")
        return
    snd = os.path.join(mk, "sndsxbox")
    have = {f.lower(): f for f in os.listdir(snd)} if os.path.isdir(snd) else {}
    os.makedirs(os.path.join(src, "sndsxbox"), exist_ok=True)
    for f in ARENA_BANKS:                   # their own music and ambience; without them they keep borrowed music
        if f in have:
            shutil.copy(os.path.join(snd, have[f]), os.path.join(src, "sndsxbox", f))
    for x in MKDA_ARENAS:
        if not os.path.isfile(os.path.join(src, x + ".ssf")):
            print("note: no %s.ssf: that arena was left out" % x)
            continue
        try:
            run("mkda/da_arena.py", src, "orig/mkd/art", x, os.path.join(out, "da_arenas"), "",
                "tools/mkda/arena_pics/%s.png" % x)
        except SystemExit as e:                 # one arena must not stop the import
            print("note: the arena %s was left out (%s)" % (x, e))
            continue
        mods_built.append("da_arenas")


def build_mkda(run, mk, out, mods_built):
    art = os.path.join(mk, "artxbox")
    for i, f in enumerate(MKDA_NEW):
        say(12 + 32 * i // len(MKDA_NEW), "Building %s (MK: Deadly Alliance)" % f.title())
        d = os.path.join(out, "da_" + f)
        run("mkda/import_mkda_fighter.py", art, os.path.join("tools/mkda/fighters", f + ".ini"), d, quiet=False)
        mods_built.append("da_" + f)
    say(44, "Building specials and fatalities for Deception's Deadly Alliance fighters")
    d = os.path.join(out, "da_builtin")
    run("mkda/builtin/build.py", art, d, quiet=False)
    shutil.copy(os.path.join(TOOLS, "mkda/builtin/mod.ini"), os.path.join(d, "mod.ini"))
    mods_built.append("da_builtin")
    say(47, "Select-screen portraits and announcer (MK: Deadly Alliance)")
    d = os.path.join(out, "da_select")
    run("mkda/mkda_portraits.py", os.path.join(art, "pselart.ssf"), "orig/mkd/art/pselect.ssf", d)
    os.makedirs(os.path.join(d, "import"), exist_ok=True)       # base for finish_select (MKDA portraits only)
    shutil.copy(os.path.join(d, "files/art/pselect.ssf"), os.path.join(d, "import", "pselect_mkda.ssf"))
    snd = os.path.join(mk, "sndsxbox")
    have = {f.lower(): f for f in os.listdir(snd)} if os.path.isdir(snd) else {}
    if all(f in have for f in ANNOUNCER_FILES):
        if any(have[f] != f for f in ANNOUNCER_FILES):          # extracted folder with other case
            snd = os.path.join(os.path.dirname(out), "mkda_snd")
            os.makedirs(snd, exist_ok=True)
            for f in ANNOUNCER_FILES:
                shutil.copy(os.path.join(mk, "sndsxbox", have[f]), os.path.join(snd, f))
        run("mkda/mkda_voices.py", snd, d)
    else:
        print("WARNING: no MK: Deadly Alliance announcer files (sndsxbox/announcr*.msx/.mbx) found: "
              "the select screen won't call out the imported fighters' names; everything else is imported")
    shutil.rmtree(os.path.join(d, "listen"), ignore_errors=True)       # (old builds)
    mods_built.append("da_select")


def build_gc(run, gc, out, mods_built):
    art, snd = os.path.join(gc, "art"), os.path.join(gc, "sndsgc")
    k = 0
    for f, (mod, ev, clip) in GC_FIGHTERS.items():
        d = os.path.join(out, mod)
        os.makedirs(os.path.join(d, "files/art"), exist_ok=True)
        for var in (f, f + "_alt"):
            say(60 + 8 * k, "Building %s (MK: Deception GameCube)" % var.replace("_", " ").title())
            k += 1
            run("gc/gc_fighter.py", art, "orig/mkd/art", var, os.path.join(d, "files/art/da_%s.ssf" % var), snd, d)
            p = os.path.join(d, "files/art/da_%s_sounds.ini" % var)
            if os.path.exists(p):
                os.remove(p)
        run("gc/gc_select.py", "--alt", os.path.join(art, "pselect.ssf"), "orig/mkd/art/pselect.ssf", f.upper(),
            os.path.join(d, "files/art/body_gc_%s_alt.ssf" % f))
        os.makedirs(os.path.join(d, "audio/da_names"), exist_ok=True)
        run("gc/gc_audio.py", "event", snd, "announcr", ev, os.path.join(d, "audio/da_names/%d_%s.wav" % (clip, f)))
        # "<name> wins" = the GameCube player data's field 27 (goro 136, shaokahn 137 = name call + 33)
        os.makedirs(os.path.join(d, "audio/da_wins"), exist_ok=True)
        run("gc/gc_audio.py", "event", snd, "announcr", str(int(ev) + 33), os.path.join(d, "audio/da_wins/%d_%s.wav" % (clip, f)))
        for n in ("roster.ini", "mod.ini"):
            shutil.copy(os.path.join(TOOLS, "gc", f, n), os.path.join(d, n))
        mods_built.append(mod)
    imp = os.path.join(out, "gc_goro", "import")
    os.makedirs(imp, exist_ok=True)
    shutil.copy(os.path.join(art, "pselect.ssf"), os.path.join(imp, "pselect_gc.ssf"))


def build_mka(run, src, out, mods_built):
    say(91, "Building Khameleon (MK: Armageddon)")
    d = os.path.join(out, "mka_khameleon")
    run("mka/khameleon.py", os.path.join(src, "art"), "orig/mkd/art", d, os.path.join(src, "sndsgc"), quiet=False)
    run("mka/mka_select.py", "--pictures", os.path.join(src, "art", "pselart.ssf"), os.path.join(d, "import"))
    mods_built.append("mka_khameleon")


def mka_victory(run, d):
    """Armageddon victory pose: mka_fighter.py / chameleon.py / bossblaze.py put the fighter's own
    victory items 58/59 into main slots 33/34; victory.py adds the script that plays them."""
    art = os.path.join(d, "files", "art")
    for f in sorted(os.listdir(art)):
        if f.endswith(".ssf") and not f.startswith(("body_", "pselect")):
            p = os.path.join(art, f)
            try:
                run("mkda/victory.py", p, "-", "0x1b1", "0x1b2", p + ".tmp")
                os.replace(p + ".tmp", p)
            except (Exception, SystemExit) as e:
                print("WARNING: no victory pose for %s: %s" % (f, e))


def build_mkax(run, src, out, mods_built):
    say(93, "Building Blaze, the boss (MK: Armageddon)")
    d = os.path.join(out, "mka_blaze")
    run("mka/bossblaze.py", src, "orig/mkd/art", d, quiet=False)
    mka_victory(run, d)
    run("mka/mka_select.py", "--pictures-x", os.path.join(src, "art", "pselart.ssf"), os.path.join(d, "import"))
    mods_built.append("mka_blaze")
    say(93, "Building Chameleon (MK: Armageddon)")
    d = os.path.join(out, "mka_chameleon")
    run("mka/chameleon.py", src, "orig/mkd/art", d, quiet=False)
    mka_victory(run, d)
    run("mka/mka_select.py", "--pictures-cham", os.path.join(src, "art", "pselart.ssf"), os.path.join(d, "import"))
    mods_built.append("mka_chameleon")
    keys = [k for k in MKAX_FIGHTERS if os.path.isfile(os.path.join(src, "art", k + ".ssf"))]
    if not os.path.isfile(os.path.join(src, "default.xbe")) or not os.path.isfile(os.path.join(src, "art/misc_anims_list.ssf")):
        print("note: no default.xbe / art/misc_anims_list.ssf in %s: only Blaze, Chameleon and the Subway were built" % src)
        keys = []
    for k in keys:
        say(93, "Building %s (MK: Armageddon)" % MKAX_NAME.get(k, k).title())
        d = os.path.join(out, "mka_" + k)
        try:
            run("mka/mka_fighter.py", src, "orig/mkd/art", d, k, quiet=False)
            if k not in SHARED_FAT:                # Noob / Smoke and the Deception counterparts' fatalities (no-op for the rest)
                try:
                    run("mka/mka_fatality.py", d, "orig/mkd/art", quiet=False)
                except (Exception, SystemExit) as e:
                    print("WARNING: %s (Armageddon) stays without a fatality: %s" % (k.title(), e))
            mka_victory(run, d)
        except (Exception, SystemExit) as e:
            print("WARNING: %s could not be built: %s" % (k, e))
            shutil.rmtree(d, ignore_errors=True)
            continue
        mods_built.append("mka_" + k)
    say(94, "Armageddon voices for the Deadly Alliance fighters")
    d = os.path.join(out, "mka_da_voices")
    try:                # fall screams etc. that MKDA never recorded (a mod of [sounds] lines only)
        run("mka/da_voices.py", os.path.join(src, "sndsxbox"), d, quiet=False)
        mods_built.append("mka_da_voices")
    except (Exception, SystemExit) as e:
        print("WARNING: no Armageddon voices for the Deadly Alliance fighters: %s" % e)
        shutil.rmtree(d, ignore_errors=True)
    build_kreate(run, src, out, mods_built)
    if not WANT_ARENAS:
        print("arenas not imported (the launcher's \"Arenas (w.i.p.)\" box / --arenas is off)")
        return
    say(94, "Building the arenas of MK: Armageddon")
    shutil.rmtree(os.path.join(out, "mka_arenas"), ignore_errors=True)
    run("mka/mka_arena.py", src, "orig/mkd/art", "all", os.path.join(out, "mka_arenas"), quiet=False)
    mods_built.append("mka_arenas")


def build_kreate(run, src, out, mods_built):
    """the Kreate-a-Fighter library: neutral fighters for the editor; opens the main menu's KREATE-A-FIGHTER row"""
    if not all(os.path.isfile(os.path.join(src, f)) for f in ("default.xbe", "art/cap.ssf", "art/misc_anims_list.ssf")):
        print("note: no art/cap.ssf (or default.xbe) in %s: no Kreate-a-Fighter library" % src)
        return
    say(94, "Building the Kreate-a-Fighter library (MK: Armageddon)")
    d = os.path.join(out, "mka_kreate")
    try:
        run("mka/cap_fighter.py", src, "orig/mkd/art", d, "library", quiet=False)
        mods_built.append("mka_kreate")
    except (Exception, SystemExit) as e:
        print("WARNING: no Kreate-a-Fighter library: %s" % e)
        shutil.rmtree(d, ignore_errors=True)


# Armageddon fighters that borrow the fatalities of another import's version (only if that one is installed)
SHARED_FAT = {"reptile": "da_reptile", "cyrax": "da_cyrax", "goro": "gc_goro", "shaokahn": "gc_shaokahn"}


def finish_shared(run, out, mods, built, key):
    """Armageddon's Reptile / Cyrax borrow Deadly Alliance's fatality, Goro / Shao Kahn the GameCube ones (either import)"""
    da, mka = SHARED_FAT[key], "mka_" + key
    src = next((d for m, d in ((built, out), (None, mods)) if (m is None or da in m) and
                os.path.isfile(os.path.join(d, da, "roster.ini"))), None)
    d = os.path.join(out, mka)
    if not src or (mka not in built and not os.path.isfile(os.path.join(mods, mka, "roster.ini"))):
        return
    if mka not in built:
        shutil.copytree(os.path.join(mods, mka), d)
    try:
        run("mka/mka_fatality.py", d, "orig/mkd/art", os.path.join(src, da), quiet=False)
    except (Exception, SystemExit) as e:
        print("WARNING: %s (Armageddon) stays without a fatality: %s" % (key.title(), e))
        return
    if mka not in built:
        built.append(mka)


def finish_select(run, out, mods, built):
    """da_select's pselect.ssf holds the portraits of ALL discs; rebuild it from what will be installed,
    so importing one disc again keeps the other disc's portraits (they used to vanish)."""
    gc_src = None
    for d in ([os.path.join(out, "gc_goro")] if "gc_goro" in built else []) + [os.path.join(mods, "gc_goro")]:
        if os.path.isfile(os.path.join(d, "import", "pselect_gc.ssf")):
            gc_src = os.path.join(d, "import", "pselect_gc.ssf")
            break
    mka_src = []                # [(name, folder with head.png + body.png)]
    for m in ["mka_khameleon", "mka_blaze", "mka_chameleon"] + ["mka_" + k for k in MKAX_FIGHTERS]:
        for d in ([os.path.join(out, m)] if m in built else []) + [os.path.join(mods, m)]:
            if os.path.isfile(os.path.join(d, "import", "head.png")):
                mka_src.append((MKAX_NAME.get(m[4:], m[4:]).upper(), os.path.join(d, "import")))
                break
    sel = os.path.join(out, "da_select")
    if "da_select" not in built:
        if gc_src is None and not mka_src:
            return
        if os.path.isdir(os.path.join(mods, "da_select")):
            shutil.copytree(os.path.join(mods, "da_select"), sel)
        else:
            os.makedirs(os.path.join(sel, "files/art"))
            open(os.path.join(sel, "mod.ini"), "w").write(
                "[mod]\nname = Select-screen art for imported fighters\nauthor = tools/importer\nversion = 1.0\n"
                "description = Portraits for the fighters imported from your other MK discs (select page 2).\n")
            open(os.path.join(sel, "roster.ini"), "w").write("; portraits only (named in the fighters' own roster.ini)\n")
        built.append("da_select")
    say(95, "Select-screen portraits")
    psel = os.path.join(sel, "files/art/pselect.ssf")
    base = os.path.join(sel, "import", "pselect_mkda.ssf")
    if not os.path.isfile(base):
        base = psel if os.path.isfile(psel) else os.path.join(run.work, "orig/mkd/art/pselect.ssf")
    if os.path.abspath(base) != os.path.abspath(psel):
        shutil.copy(base, psel)
    old = os.path.join(mods, "da_select", "files/art/pselect.ssf")
    if gc_src:
        run("gc/gc_select.py", gc_src, psel, psel)
    elif os.path.isfile(old) and b"HEAD_GC_" in open(old, "rb").read():
        run("gc/gc_select.py", "--copy-from", old, psel, psel)     # GameCube import from an older version
    for name, d in mka_src:
        run("mka/mka_select.py", name, d, psel, psel)
    run("mka/mka_select.py", "--npc", psel, psel)      # Deception's own Monster and Ghost (Unlock NPCs)
    ini = os.path.join(sel, "roster.ini")
    if "HEAD_NPC_" not in open(ini).read():
        open(ini, "a").write("\n; Deception's hidden Monster and Ghost\n[portraits]\n28 = HEAD_NPC_MONSTER\n17 = HEAD_NPC_GHOST\n"
                             "\n[bodies]\n28 = BODY_NPC_MONSTER\n17 = BODY_NPC_GHOST\n")
    if "HEAD_NPC_YSHUJINKO" not in open(ini).read():
        open(ini, "a").write("\n; young Shujinko (Konquest's 13-year-old, id 26)\n[portraits]\n26 = HEAD_NPC_YSHUJINKO\n"
                             "\n[bodies]\n26 = BODY_NPC_YSHUJINKO\n")
    # another mod's own copy of this file (a custom fighter's) would hide all these pictures: take its
    # pictures in; select_last() then makes this copy win
    for m in sorted(os.listdir(mods)) if os.path.isdir(mods) else []:
        o = os.path.join(mods, m, "files/art/pselect.ssf")
        if m != "da_select" and os.path.isfile(o):
            try:
                run("gc/gc_select.py", "--merge", o, psel, psel)
            except (Exception, SystemExit) as e:
                print("WARNING: could not take over the select-screen pictures of mod %s: %s" % (m, e))
    if os.path.isfile(old):         # and whatever the installed file has that this one lacks (a base kept
        try:                        # from an older import has no picture of MKDA's Blaze)
            run("gc/gc_select.py", "--merge", old, psel, psel)
        except (Exception, SystemExit) as e:
            print("WARNING: could not keep the installed select-screen pictures: %s" % e)


def finish_icons(run, out, mods, built, mka_art=None):
    """HUD face icons (LILHEAD) cut from the select portraits, for every imported fighter mod, being
    built or already installed. Deadly Alliance characters take Armageddon's portrait once the
    Armageddon (Xbox) disc has been imported (its pselart.ssf is kept in da_select/import), so an
    Armageddon import updates the installed DA packs too."""
    psel = next((p for p in (os.path.join(out, "da_select/files/art/pselect.ssf"),
                             os.path.join(mods, "da_select/files/art/pselect.ssf")) if os.path.isfile(p)), None)
    if not psel:
        return
    keep = os.path.join(out, "da_select", "import", "pselart_mka.ssf")
    if mka_art and os.path.isfile(mka_art) and "da_select" in built:
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        shutil.copy(mka_art, keep)
    mka_art = next((p for p in (keep, os.path.join(mods, "da_select", "import", "pselart_mka.ssf"), mka_art)
                    if p and os.path.isfile(p)), None)
    say(96, "HUD face icons")
    names = set(built) | set(os.listdir(mods) if os.path.isdir(mods) else [])
    for m in sorted(n for n in names if n.startswith(("da_", "gc_", "mka_")) and n not in ("da_select", "da_arenas", "mka_arenas", "mka_da_voices", "mka_kreate")):
        src = os.path.join(out, m) if m in built else os.path.join(mods, m)
        if not os.path.isfile(os.path.join(src, "roster.ini")):
            continue
        dest = src if m in built else os.path.join(run.work, "icons", m)
        try:
            r = run("mkda/lilhead.py", "--mod", src, psel, dest, *(["--mka", mka_art] if mka_art else []))
        except (Exception, SystemExit) as e:
            print("WARNING: no HUD icons for %s: %s" % (m, e))
            continue
        if m not in built and "changed " in r:
            shutil.copytree(src, os.path.join(out, m))
            for line in r.splitlines():
                if line.startswith("changed "):
                    rel = line.split()[1]
                    shutil.copy(os.path.join(dest, rel), os.path.join(out, m, rel))
            built.append(m)


# the imported mods are kept in one folder per source game (mods/<group>/<id>; the game, launcher and editor
# look one level into a folder without mod.ini). While importing, everything is flat (the tools use mods/<id>).
GROUPS = (("da_", "Deadly Alliance"), ("mka_", "Armageddon"))


def ungroup_mods(mods):
    for _, g in GROUPS:
        gd = os.path.join(mods, g)
        if not os.path.isdir(gd) or os.path.isfile(os.path.join(gd, "mod.ini")):
            continue
        for m in os.listdir(gd):
            if os.path.isfile(os.path.join(gd, m, "mod.ini")) and not os.path.exists(os.path.join(mods, m)):
                os.rename(os.path.join(gd, m), os.path.join(mods, m))


def group_mods(mods):
    if not os.path.isdir(mods):
        return
    moved = 0
    for m in sorted(os.listdir(mods)):
        g = next((g for pre, g in GROUPS if m.startswith(pre)), None)
        if not g or not os.path.isfile(os.path.join(mods, m, "mod.ini")):
            continue
        gd = os.path.join(mods, g)
        os.makedirs(gd, exist_ok=True)
        if os.path.exists(os.path.join(gd, m)):
            shutil.rmtree(os.path.join(gd, m))
        os.rename(os.path.join(mods, m), os.path.join(gd, m))
        moved += 1
    if moved:
        print("mods sorted into mods/%s (%d mods)" % (" and mods/".join(g for _, g in GROUPS), moved))


def select_last(mods):
    """da_select after every other mod in load_order.txt (the last one wins)"""
    lo = os.path.join(mods, "load_order.txt")
    lines = [l.rstrip("\r\n") for l in open(lo)] if os.path.exists(lo) else []
    if "-da_select" in [l.strip() for l in lines]:
        return                          # switched off by the user
    named = {l.strip().lstrip("-+").strip() for l in lines}
    new = [m for m in sorted(os.listdir(mods)) if os.path.isfile(os.path.join(mods, m, "mod.ini")) and m not in named]
    lines = [l for l in lines if l.strip() != "da_select"] + [m for m in new if m != "da_select"] + ["da_select"]
    open(lo, "w").write("\n".join(l for l in lines if l.strip()) + "\n")


def reapply_styles(game, mods):
    """the editor's own fighting styles go back into the freshly imported fighters"""
    say(99, "Building your fighting styles again")
    try:
        sys.path.insert(0, os.path.join(TOOLS, "editor"))
        import style_maker
        for m in mods:
            style_maker.reapply(game, m, print)
    except Exception as e:                      # never let this fail an import; the recipes stay in the mod
        print("your fighting styles were not built again (%s); open the fighter's Styles tab and build them" % e)


def main():
    console_tee()
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", required=True)
    ap.add_argument("--mkda")
    ap.add_argument("--gc")
    ap.add_argument("--mka")
    ap.add_argument("--mkax")
    ap.add_argument("--mods")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--arenas", action="store_true", help="also build the arena mods (da_arenas, mka_arenas; work in progress)")
    a = ap.parse_args()
    global WANT_ARENAS
    WANT_ARENAS = a.arenas
    if not a.mkda and not a.gc and not a.mka and not a.mkax:
        raise SystemExit("nothing to import: give --mkda, --gc, --mka and/or --mkax")
    game = os.path.abspath(a.game)
    if not os.path.isfile(os.path.join(game, "orig/mkd/default.xbe")):
        raise SystemExit("extract the MK: Deception Xbox disc first (no %s/orig/mkd/default.xbe)" % game)
    mods = os.path.abspath(a.mods or os.path.join(game, "mods"))
    work = os.path.join(game, "_import_work")
    dirlink.clear_work(work)
    os.makedirs(work)
    # a real copy, not a symlink: the tools find the game files as tools/<x>/../../orig, and the
    # kernel resolves ".." from the symlink's target (inside the AppImage there is no orig)
    shutil.copytree(TOOLS, os.path.join(work, "tools"), symlinks=False,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    dirlink.link_dir(os.path.join(game, "orig"), os.path.join(work, "orig"))
    out = os.path.join(work, "out")
    t0 = time.time()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    built = []
    ungroup_mods(mods)
    try:
        say(1, "Starting")
        if a.mkda:
            mk = mkda_input(os.path.abspath(a.mkda), work)
            build_mkda(Run(work, env), mk, out, built)
            if a.arenas:
                build_arenas(Run(work, env), mk, out, built)
            else:
                print("arenas not imported (the launcher's \"Arenas (w.i.p.)\" box / --arenas is off)")
        if a.gc:
            gc = gc_input(os.path.abspath(a.gc), work)
            env["MKD_GC_ELF"] = os.path.join(gc, "mk6gc_release.elf")
            build_gc(Run(work, env), gc, out, built)
        if a.mka:
            build_mka(Run(work, env), mka_input(os.path.abspath(a.mka), work), out, built)
        mka_art = None
        if a.mkax:
            mkx_root = mkax_input(os.path.abspath(a.mkax), work)
            build_mkax(Run(work, env), mkx_root, out, built)
            mka_art = os.path.join(mkx_root, "art", "pselart.ssf")
        for k in SHARED_FAT:
            finish_shared(Run(work, env), out, mods, built, k)
        finish_select(Run(work, env), out, mods, built)
        finish_icons(Run(work, env), out, mods, built, mka_art)
        say(98, "Installing mods")
        os.makedirs(mods, exist_ok=True)
        restyle = []
        for m in sorted(set(built)):
            dst = os.path.join(mods, m)
            shutil.rmtree(os.path.join(out, m, "_work"), ignore_errors=True)
            off = []                    # arenas the user switched off stay off
            if m == "da_arenas":
                have = os.path.join(dst, "arenas")
                off = [f for f in os.listdir(have) if f.startswith("-")] if os.path.isdir(have) else []
                for x in MKDA_ARENAS:   # an earlier version made one mod per arena
                    shutil.rmtree(os.path.join(mods, "da_arena_" + x), ignore_errors=True)
            mine = os.path.join(work, "editor_styles_" + m)    # fighting styles made in the character editor
            if os.path.isdir(os.path.join(dst, "editor_styles")):
                shutil.copytree(os.path.join(dst, "editor_styles"), mine)
            if os.path.exists(dst):
                shutil.rmtree(dst)
            shutil.copytree(os.path.join(out, m), dst)
            if os.path.isdir(mine):
                shutil.copytree(mine, os.path.join(dst, "editor_styles"))
                restyle.append(m)
            for f in off:
                if os.path.isfile(os.path.join(dst, "arenas", f[1:])):
                    os.rename(os.path.join(dst, "arenas", f[1:]), os.path.join(dst, "arenas", f))
        if "da_reptile" in built and os.path.isdir(os.path.join(mods, "reptile_test")):
            lo = os.path.join(mods, "load_order.txt")
            lines = open(lo).read().split("\n") if os.path.exists(lo) else []
            if "-reptile_test" not in lines:
                lines = [l for l in lines if l.strip() != "reptile_test"] + ["-reptile_test"]
                open(lo, "w").write("\n".join(l for l in lines if l) + "\n")
                print("switched off the older reptile_test mod (da_reptile replaces it)")
        if os.path.isdir(os.path.join(mods, "da_select")):
            select_last(mods)
        if restyle and os.path.samefile(mods, os.path.join(game, "mods")):
            reapply_styles(game, restyle)
    finally:
        group_mods(mods)
        if not a.keep:
            dirlink.clear_work(work)
    say(100, "Done: %s (%d s)" % (", ".join(sorted(set(built))), time.time() - t0))


if __name__ == "__main__":
    main()
