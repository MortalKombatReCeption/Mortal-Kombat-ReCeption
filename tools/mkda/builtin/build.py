#!/usr/bin/env python3
"""Rebuild mods/da_builtin/files/art/mkda_<x>.ssf: MKDA special-move scripts translated into the built-in MKDA
fighters' main modules (tools/mkda/builtin_specials.py). Function numbers printed here are the ones roster.ini's
`special =` lines use (3, 4, ... after start/reload). Python version of build.sh (same steps, same order), so the
importer runs on Windows too.

usage: build.py <mkda artxbox dir> <out mod dir>
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)                       # tools/mkda
A = os.path.join(HERE, "..", "..", "..", "orig", "mkd", "art")


def py(script, *args, show=None):
    r = subprocess.run([sys.executable, os.path.join(TOOLS, script)] + [str(a) for a in args],
                       capture_output=True, text=True)
    if r.returncode:
        sys.stdout.write(r.stdout + r.stderr)
        raise SystemExit("FAILED: %s %s" % (script, " ".join(map(str, args))))
    if show is not None:
        for line in r.stdout.splitlines():
            if show in line:
                print(line)
    return r.stdout


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    D, OUT = sys.argv[1], sys.argv[2]
    art = os.path.join(OUT, "files", "art")
    os.makedirs(art, exist_ok=True)
    o = lambda n: os.path.join(art, n)

    # b <mkd file> <mkda file> <first id of his sounds, see build_costumes.py> <functions...>
    def b(mkd, mkda, snd, *funcs):
        py("builtin_specials.py", "--snd=%s:%s" % (mkda, snd), os.path.join(A, "mkda_%s.ssf" % mkd),
           os.path.join(D, mkda + ".ssf"), o("mkda_%s.ssf" % mkd), *funcs, show=" = #")
    b("quanchi", "quanchi", "0x6200", "floor_kick")
    b("cage", "cage", "0x6400", "shadow_kick", "cage_splits_uppercut")
    b("sonya", "sonya", "0x6500", "sonya_liu_kang_kick")
    b("nitara", "vamp_f", "0x6600", "super_leg_slam", "batgirl_escape")
    b("kitana", "kitana", "0x6900", "pretty_kitana_kick")
    b("drahmin", "drahmin", "0x6a00", "drahmin_propeller", "drahmin_uppercut")
    # pause-menu move lists (Jax / Kung Lao only get a list: their specials are Midway's own functions)
    for f in ("jax", "kunglao", "shang", "frost"):
        shutil.copyfile(os.path.join(A, "mkda_%s.ssf" % f), o("mkda_%s.ssf" % f))
    for f in ("quanchi", "cage", "sonya", "nitara", "kitana", "drahmin", "jax", "kunglao", "shang", "frost"):
        p = o("mkda_%s.ssf" % f)
        py("movelist.py", p, os.path.join(HERE, "movelist_%s.txt" % f), p + ".tmp")
        os.replace(p + ".tmp", p)
    py("classic_moves.py", "fatality:raiden", os.path.join(A, "mkda_rayden.ssf"), os.path.join(D, "rayden.ssf"),
       o("mkda_rayden.ssf"))
    p = o("mkda_rayden.ssf")
    py("raiden_light.py", p, os.path.join(D, "rayden.ssf"), os.path.join(D, "alt_rayden.ssf"), p + ".tmp")
    os.replace(p + ".tmp", p)

    def step(tool, mkd, mkda, out=None):
        """<tool> <mkda_x.ssf> <DA file> <out>; in place unless out names a new file (then the input goes)"""
        src = o("mkda_%s.ssf" % mkd)
        dst = o(out) if out else src + ".tmp"
        py(tool, src, os.path.join(D, mkda + ".ssf"), dst)
        if out:
            os.remove(src)
        else:
            os.replace(dst, src)
    step("jax_moves.py", "jax", "jax")
    step("kunglao_moves.py", "kunglao", "kunglao")
    step("quanchi_moves.py", "quanchi", "quanchi")
    step("cage_moves.py", "cage", "cage")
    step("sonya_moves.py", "sonya", "sonya")
    step("nitara_moves.py", "nitara", "vamp_f")
    step("shang_moves.py", "shang", "shangtsung", "da_shang.ssf")
    step("frost_moves.py", "frost", "subzerette")
    step("kitana_moves.py", "kitana", "kitana")
    step("drahmin_moves.py", "drahmin", "drahmin", "da_drahmin.ssf")
    # second costumes, cloth, sounds; writes OUT/roster.ini
    r = subprocess.run([sys.executable, os.path.join(HERE, "build_costumes.py"), D, OUT], capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    if r.returncode:
        sys.stdout.write(r.stderr)
        raise SystemExit("FAILED: build_costumes.py")
    # victory poses (player data field 78): the first V_<style>_into / _loop pair of the DA file; Raiden keeps Midway's
    names = sorted(n for n in os.listdir(art) if n.endswith(".ssf") and n.startswith("mkda_")) + \
        sorted(n for n in os.listdir(art) if n.endswith(".ssf") and n.startswith("da_"))
    for n in names:
        s = n[:-4]
        s = s[5:] if s.startswith("mkda_") else s[3:] if s.startswith("da_") else s
        if s.endswith("_alt"):
            s = s[:-4]
        s = {"nitara": "vamp_f", "shang": "shangtsung", "frost": "subzerette"}.get(s, s)
        if not os.path.isfile(os.path.join(D, s + ".ssf")):
            continue
        p = o(n)
        r = subprocess.run([sys.executable, os.path.join(TOOLS, "victory.py"), p, os.path.join(D, s + ".ssf"),
                            "auto", "-", p + ".tmp"], capture_output=True, text=True)
        if r.returncode == 0:
            os.replace(p + ".tmp", p)


if __name__ == "__main__":
    main()
