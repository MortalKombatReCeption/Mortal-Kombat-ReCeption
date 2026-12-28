#!/usr/bin/env python3
"""Give a converted MK: Armageddon fighter a finisher Deception or the Deadly Alliance import already has.

usage: mka_fatality.py <fighter's mod folder> <orig/mkd/art> [<mods/da_reptile | mods/da_cyrax>]

Noob and Smoke get one half each of Deception's Noob-Smoke fatalities. Reptile and Cyrax get the one of the
Deadly Alliance fighter (mods/da_reptile, da_cyrax), and only if that mod is there; their roster line says `needs=`,
so the game leaves the fatality out while that mod is switched off. Running it twice changes nothing."""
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


def names_da(mod):
    """section names of the Deadly Alliance fighter's pack: Drahmin's plus the roster's extra ones"""
    t = open(os.path.join(mod, "roster.ini")).read()
    ex = re.search(r"^extra\s*=\s*(.+)$", t, re.M).group(1)
    return ", ".join(["%s %d" % x for x in add_style.pack_names("mkda_drahmin.ssf")] + [x.strip() for x in ex.split(",")])


def main():
    mod, art = sys.argv[1:3]
    key = os.path.basename(os.path.normpath(mod))
    func, btn, inp, more = FAT[key]
    ro = os.path.join(mod, "roster.ini")
    t = open(ro).read()
    if re.search(r"^fatality\s*=", t, re.M):
        return print("%s has its fatality already" % key)
    donor = os.path.join(art, "noobsmoke.ssf")
    if key in DA:
        da = sys.argv[3] if len(sys.argv) > 3 else ""
        donor = os.path.join(da, "files/art/%s.ssf" % DA[key])
        if not os.path.isfile(donor):
            return print("no mod %s: Armageddon's fighter stays without a fatality" % DA[key])
        more += "donor_pack = %s\n" % names_da(da)
    with tempfile.TemporaryDirectory() as tmp:
        spec = os.path.join(tmp, "fatality.ini")
        open(spec, "w").write("[special]\nfunc = %s\nname = %s\nfatality = 1\nalso = auto\nparticles = auto\n%s%s" % (func, func, "" if "textures" in more else "textures = auto\n", more))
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
    t = t[:k] + "\nfatality = %s 1 %s%s" % (btn, inp, " needs=" + DA[key] if key in DA else "") + t[k:]
    open(ro, "w").write(t)
    print("%s: fatality %s + %s" % (key, inp, btn.upper()))


if __name__ == "__main__":
    main()
