#!/usr/bin/env python3
"""Give a converted MK: Armageddon fighter a finisher Deception or the Deadly Alliance import already has.

usage: mka_fatality.py <fighter's mod folder> <orig/mkd/art> [<mods/da_reptile | mods/da_cyrax>]

Noob and Smoke get one half each of Deception's Noob-Smoke fatalities. Reptile and Cyrax get the one of the
Deadly Alliance fighter (mods/da_reptile, da_cyrax), and only if that mod is there; their roster line says `needs=`,
so the game leaves the fatality out while that mod is switched off. Running it twice changes nothing.

Dec 31: the rest of Armageddon's roster. A fighter Deception has too (DECEPTION: key -> Deception fighter id) gets
both of that fighter's fatalities from its pack on the disc: the functions of records 1 / 2 of its *_fat_data_tbl,
the inputs from Deception's own button tables (tools/editor/data/stock_specials.json). No `needs=`: the disc is
always there."""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", x) for x in ("mkda", "ssf")]
import add_style     # noqa: E402

FAT = {"mka_noob": ("chinesestar_fatality", "b", "back forward back forward", ""),
       "mka_smoke": ("invisible_fatality", "y", "up down down forward", ""),
       "mka_reptile": ("reptile_headbite_fatality", "y", "forward back forward down", "append_fat_sec = yes\ntextures = VOMIT, VOMITPUDDLE, REPSKULL, ACIDSKULL, TONGUE, RP_ACID, RP_SPLASH, RP_SMOKE\n"),
       "mka_cyrax": ("cyrax_claw_fatality", "y", "forward forward up window=40", "append_fat_sec = yes\ntextures = CLAW, TEL_ARM\n")}
DA = {"mka_reptile": "da_reptile", "mka_cyrax": "da_cyrax"}
DECEPTION = {"mka_scorpion": 0, "mka_baraka": 1, "mka_subzero": 3, "mka_mileena": 4, "mka_nightwolf": 5, "mka_ermac": 6,
             "mka_ashrah": 7, "mka_sindel": 8, "mka_limei": 9, "mka_boraicho": 10, "mka_hotaru": 11, "mka_kenshi": 12,
             "mka_havik": 14, "mka_tanya": 15, "mka_liukang": 16, "mka_kira": 18, "mka_kabal": 19, "mka_kobra": 20,
             "mka_jade": 21, "mka_dairou": 22, "mka_raiden": 23, "mka_darrius": 24, "mka_shujinko": 25}


ALLOW = set()      # blocked moves that work here after all (tested)
# counterparts that come from another import (only while that mod is installed: roster `needs=`): their pack, its
# section names (roster `pack =`), fatality functions (fat_data_tbl) and inputs (roster `fatality =`) are read from it
FROM_MOD = {"mka_goro": "gc_goro", "mka_shaokahn": "gc_shaokahn"}


def mod_jobs(key, src):
    """[(slot, func, button, inputs, more, donor ssf)] from the installed counterpart mod `src`"""
    import struct
    import add_special
    t = open(os.path.join(src, "roster.ini")).read()
    donor = os.path.join(src, "files", re.search(r"^file\s*=\s*(\S+)", t, re.M).group(1))
    pack = re.search(r"^pack\s*=\s*(.+)$", t, re.M).group(1).split(";")[0].strip()
    k, m = add_special.main_module(open(donor, "rb").read())
    dp = next(i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_fat_data_tbl")) + 1
    d, nf, cnt = m.proc_desc(dp)
    w = struct.unpack_from("<%dI" % (nf * cnt), m.data, 4 * m.procs[dp - 1][2])
    jobs = []
    for q in re.finditer(r"^fatality\s*=\s*([xyab])\s+([12])\s+([^;\n]+?)\s*(?:needs=\S+)?\s*(?:;.*)?$", t, re.M):
        slot = int(q.group(2))
        if slot > cnt or not w[(slot - 1) * nf + 1]:
            continue
        func = m.name(m.funcs[w[(slot - 1) * nf + 1] - 1][0])
        jobs.append((slot, func, q.group(1), q.group(3).strip(), "append_fat_sec = yes\ndonor_pack = %s\n" % pack, donor))
    return jobs


def deception_jobs(key, art):
    """[(slot, func, button, inputs, more, donor ssf)] for the Deception counterpart's fatalities 1 and 2"""
    import json
    import struct
    sys.path[:0] = [os.path.join(HERE, "..", "editor")]
    import xbe_tables
    import mko_write
    import add_special
    fid = DECEPTION[key]
    ssf = xbe_tables.Xbe(os.path.join(art, "..", "default.xbe")).fighters()[fid]["ssf"]
    donor = os.path.join(art, ssf)
    k, m = add_special.main_module(open(donor, "rb").read())
    dp = next(i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_fat_data_tbl")) + 1
    d, nf, cnt = m.proc_desc(dp)
    w = struct.unpack_from("<%dI" % (nf * cnt), m.data, 4 * m.procs[dp - 1][2])
    st = json.load(open(os.path.join(HERE, "..", "editor", "data", "stock_specials.json"))).get(str(fid), [])
    chk = json.load(open(os.path.join(HERE, "..", "editor", "data", "transplant_check.json")))
    jobs = []
    for slot in (1, 2):
        if slot > cnt or not w[(slot - 1) * nf + 1]:
            continue
        func = m.name(m.funcs[w[(slot - 1) * nf + 1] - 1][0])
        if any(k.endswith("/" + func) and v.get("status") == "blocked" and func not in ALLOW for k, v in chk.items()):
            print("%s: fatality %d (%s) left out: it crashes on other fighters (transplant_check.json)" % (key, slot, func))
            continue
        e = next((x for x in st if x.get("fatality") == slot), None)
        if not e:
            continue
        inp = " ".join(e["dirs"]) + (" window=%d" % e["window"] if e.get("window") else "")
        jobs.append((slot, func, e["button"], inp, "", donor))
    return jobs


def names_da(mod):
    """section names of the Deadly Alliance fighter's pack: Drahmin's plus the roster's extra ones"""
    t = open(os.path.join(mod, "roster.ini")).read()
    ex = re.search(r"^extra\s*=\s*(.+)$", t, re.M).group(1)
    return ", ".join(["%s %d" % x for x in add_style.pack_names("mkda_drahmin.ssf")] + [x.strip() for x in ex.split(",")])


def main():
    mod, art = sys.argv[1:3]
    key = os.path.basename(os.path.normpath(mod))
    ro = os.path.join(mod, "roster.ini")
    t = open(ro).read()
    if re.search(r"^fatality\s*=", t, re.M):
        return print("%s has its fatality already" % key)
    if key in DECEPTION:
        jobs = deception_jobs(key, art)
        if not jobs:
            return print("%s: the Deception fighter has no fatality" % key)
        for slot, func, btn, inp, more, donor in jobs:
            run_job(mod, key, slot, func, btn, inp, more, donor, None)
        return
    if key in FROM_MOD:
        src = sys.argv[3] if len(sys.argv) > 3 else ""
        if not os.path.isfile(os.path.join(src, "roster.ini")):
            return print("no mod %s: Armageddon's fighter stays without a fatality" % FROM_MOD[key])
        for slot, func, btn, inp, more, donor in mod_jobs(key, src):
            run_job(mod, key, slot, func, btn, inp, more, donor, FROM_MOD[key])
        return
    if key not in FAT:
        return print("%s: no shared fatality" % key)
    func, btn, inp, more = FAT[key]
    donor = os.path.join(art, "noobsmoke.ssf")
    if key in DA:
        da = sys.argv[3] if len(sys.argv) > 3 else ""
        donor = os.path.join(da, "files/art/%s.ssf" % DA[key])
        if not os.path.isfile(donor):
            return print("no mod %s: Armageddon's fighter stays without a fatality" % DA[key])
        more += "donor_pack = %s\n" % names_da(da)
    run_job(mod, key, 1, func, btn, inp, more, donor, DA.get(key))


def run_job(mod, key, slot, func, btn, inp, more, donor, needs):
    """add_special.py fatality <slot> into both costumes' packs + the roster line"""
    ro = os.path.join(mod, "roster.ini")
    t = open(ro).read()
    with tempfile.TemporaryDirectory() as tmp:
        spec = os.path.join(tmp, "fatality.ini")
        open(spec, "w").write("[special]\nfunc = %s\nname = %s\nfatality = %d\nalso = auto\nparticles = auto\n%s%s" % (func, func, slot, "" if "textures" in more else "textures = auto\n", more))
        extra, new = [], {}
        for s in ("", "_alt"):
            p = os.path.join(mod, "files/art", key + s + ".ssf")
            if not os.path.isfile(p):
                continue
            out = os.path.join(tmp, key + s + ".ssf")
            r = subprocess.run([sys.executable, os.path.join(HERE, "..", "mkda", "add_special.py"), p, donor, spec, out],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
            if not s or r.returncode:
                print(r.stdout)
            if r.returncode:
                raise SystemExit("add_special failed")
            extra = re.findall(r"add `(.+?)` to the end", r.stdout)
            new[p] = open(out, "rb").read()
    for p, d in new.items():
        open(p, "wb").write(d)
    for x in extra:
        t = re.sub(r"^((?:alt_)?pack = .+)$", lambda m: m.group(1) + ", " + x, t, flags=re.M)
    k = t.rindex("\nspecial = ")
    k = t.index("\n", k + 1)
    t = t[:k] + "\nfatality = %s %d %s%s" % (btn, slot, inp, " needs=" + needs if needs else "") + t[k:]
    open(ro, "w").write(t)
    print("%s: fatality %d = %s, %s + %s" % (key, slot, func, inp, btn.upper()))


if __name__ == "__main__":
    main()
