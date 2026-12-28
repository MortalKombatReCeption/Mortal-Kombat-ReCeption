#!/usr/bin/env python3
"""Projectile specials for the built-in MKDA fighters: chain add_special.py transplants (specs in
proj/*.ini, donors = Deception's own fighters) onto each fighter's file and write art/da_<x>.ssf.

usage: build_proj.py <mod dir>
  Input per fighter: <mod>/files/art/mkda_<x>.ssf if build.sh made one (translated MKDA specials +
  move list), else the disc file. Output: <mod>/files/art/da_<x>.ssf (the mkda_<x>.ssf override is
  removed: roster.ini takes the fighter over with `replace = <id>` + `file = art/da_<x>.ssf` +
  `extra = <appended particle modules>`, because appended sections change the pack's section count).
Prints the function number of every transplanted special and each fighter's `extra =` line.
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
FIGHTERS = {   # fighter file stem: [spec, ...] in order (function numbers follow this order)
    "drahmin": ["drahmin_flies", "drahmin_smash", "drahmin_fatality"],
}


def main():
    mod = sys.argv[1]
    art = os.path.join(mod, "files", "art")
    os.makedirs(art, exist_ok=True)
    built = {}
    for f, specs in FIGHTERS.items():
        src = os.path.join(art, "mkda_%s.ssf" % f)
        cur = src if os.path.exists(src) else os.path.join(ROOT, "orig", "mkd", "art", "mkda_%s.ssf" % f)
        extra = []
        out = os.path.join(art, "da_%s.ssf" % f)
        for i, sp in enumerate(specs):
            spec = os.path.join(HERE, "proj", sp + ".ini")
            donor = None
            for ln in open(spec):
                m = re.match(r"\s*func\s*=\s*(\S+)", ln)
                if m:
                    func = m.group(1)
                m = re.match(r"\s*donor\s*=\s*(\S+)", ln)
                if m:
                    donor = m.group(1)
            donor = donor or {"ermac": "ermac", "skab": "skab", "kira": "kira", "belly": "boraicho", "tanya": "tanya",
                     "subzero": "subzero", "jade": "jade", "baraka": "baraka", "mkda": "mkda_jax"}[func.split("_")[0]]
            tmp = out + ".%d" % i
            r = subprocess.run([sys.executable, os.path.join(HERE, "..", "add_special.py"), cur,
                                os.path.join(ROOT, "orig", "mkd", "art", donor + ".ssf"), spec, tmp],
                               capture_output=True, text=True)
            if r.returncode:
                sys.exit("%s %s failed:\n%s%s" % (f, sp, r.stdout, r.stderr))
            fn = re.search(r"special = <button> (\d+)", r.stdout).group(1)
            x = re.search(r"add `(.*)` to the end", r.stdout)
            if x:
                extra.append(x.group(1))
            print("%-8s %-15s function #%s  %s" % (f, sp, fn, " ".join(l.strip() for l in r.stdout.splitlines() if "auto" in l)))
            if cur.endswith(".ssf.%d" % (i - 1)):
                os.remove(cur)
            cur = tmp
        os.replace(cur, out)
        if os.path.exists(src):
            os.remove(src)
        print("%-8s -> %s   extra = %s" % (f, os.path.basename(out), ", ".join(extra)))
        built[f] = ", ".join(extra)
    # roster.ini's `extra =` must name exactly the appended sections, or the roster code rejects the
    # pack ("has N sections, base fighter has M + K extra") and the fighter silently stays stock
    # (Shang Tsung lost his specials that way when the fatality added ermac_fx.mko)
    roster, cur, bad = os.path.join(HERE, "roster.ini"), None, 0
    for ln in open(roster):
        ln = ln.split(";", 1)[0].strip()
        m = re.match(r"file\s*=\s*art/da_(\w+)\.ssf", ln)
        if m:
            cur = m.group(1)
        m = re.match(r"extra\s*=\s*(.*)", ln)
        if m and cur in built:
            want = [x.strip() for x in built.pop(cur).split(",") if x.strip()]
            have = [x.strip() for x in m.group(1).split(",") if x.strip()]
            if want != have:
                print("ROSTER MISMATCH %s: roster.ini extra = %s, built file needs %s" % (cur, ", ".join(have), ", ".join(want)))
                bad += 1
    for f, x in built.items():
        print("ROSTER MISMATCH %s: no file/extra entry (needs extra = %s)" % (f, x))
        bad += 1
    if bad:
        sys.exit("fix builtin/roster.ini")


if __name__ == "__main__":
    main()
