#!/usr/bin/env python3
"""Second costumes, cloth physics and sounds for Deception's 11 built-in MKDA fighters.

usage: build_costumes.py <mkda artxbox dir> <mod dir>     (after build_proj.py, before roster.ini is complete)

Midway gave only Jax an alternate costume; START on the others picked the same clothes. Their MKDA alternate
goes into a copy of the finished main file: body, second colours and skeleton (build_fighter.py), MKDA's cloth
settings (add_cloth.py), bruised faces (face_damage.py) -> files/art/da_<x>_alt.ssf. Deception's Shang Tsung and
Kitana already wear their MKDA alternate, so their second costume is MKDA's main one.
The main costumes' cloth was stiff (Midway left it out, except for Raiden and Shang Tsung): they get MKDA's too.
Frost's main body is also rebuilt, because Midway dropped some of her cloth bones. The other main bodies get limb
numbers, without which a dismembering fatality on them crashed.
Writes <mod>/roster.ini = builtin/roster.ini + alt_file / styles / voice_base lines and the [sounds] section.
"""
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
TOOLS = os.path.join(HERE, "..")
sys.path[:0] = [TOOLS]
sys.path[:0] = [os.path.join(TOOLS, "..", "ssf")]
import add_special    # noqa: E402
import ces            # noqa: E402
import mkd_model      # noqa: E402
import mkda_sounds    # noqa: E402

# id: (file stem, MKDA fighter whose sounds he has, cloth of the main costume or None, second costume, style names)
FIGHTERS = {
    30: ("jax", "jax", None, "alt_jax", "MUAY THAI, JUDO, TONFA"),
    31: ("rayden", "rayden", None, "alt_rayden", "NAN CHUAN, JUJUTSU, STAFF"),
    32: ("quanchi", "quanchi", "quanchi", "alt_quanchi", "TANG SOO DO, ESCRIMA, BROADSWORDS"),
    33: ("kunglao", "kunglao", "kunglao", "alt_kunglao", "MANTIS, SHAOLIN FIST, BROADSWORD"),
    34: ("cage", "cage", "cage", "alt_cage", "SHINTO RYU, JEET KUNE DO, NUNCHAKU"),
    35: ("sonya", "sonya", "sonya", "alt_sonya", "KENPO, TAE KWON DO, KALI STICKS"),
    36: ("nitara", "vamp_f", "vamp_f", "alt_vamp_f", "LEOPARD, FU JOW PAI, KAMA"),
    37: ("shang", "shangtsung", None, "shangtsung", "SNAKE, CRANE, STRAIGHT SWORD"),
    38: ("frost", "subzerette", "subzerette", "alt_subzerette", "TONG BEI, YUAN YANG, DAGGERS"),
    39: ("kitana", "kitana", "alt_kitana", "kitana", "EAGLE CLAW, BA GUA, STEEL FAN"),
    40: ("drahmin", "drahmin", "drahmin", "alt_drahmin", "NETHERREALM, ONI, IRON CLUB"),
}
SOUND_BASE = 0x6000          # 0x100 ids per fighter


def run(tool, *args):
    r = subprocess.run([sys.executable, os.path.join(TOOLS, tool)] + [str(a) for a in args], cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        sys.exit("%s failed:\n%s%s" % (tool, r.stdout[-3000:], r.stderr[-3000:]))
    return r.stdout.strip()


def alt_bloodpath(path):
    """the game looks up ALT_BLOODPATH (where blood runs on the body) for an alternate costume without checking;
    Raiden is the only fighter whose file lacks it, so his alternate crashed at fight load"""
    d = open(path, "rb").read()
    for i, (k, c) in enumerate(ces.top_chunks(d)):
        it = {n: (t, b) for t, n, b in add_special.sec_items(c)} if c[:4] == b" CES" and k in (1, 2) else {}
        if "BLOODPATH" in it and "ALT_BLOODPATH" not in it:
            t, b = it["BLOODPATH"]
            open(path, "wb").write(mkd_model.rebuild_ssf(d, {i: add_special.sec_append(c, [(t, "ALT_BLOODPATH", b)])}))


def limbs(path):
    """limb numbers for a body that came from Deception's disc: Midway left them out of all 11 fighters, so a
    fatality that cuts something off them crashed the game (empty limb object, 0x134D6E)"""
    d = open(path, "rb").read()
    rep = {}
    for i in (0, 1):
        c = ces.top_chunks(d)[i][1]
        rep[i] = mkd_model.rebuild_section(c, {k: mkd_model.number_limbs(b) for k, (t, n, b) in enumerate(add_special.sec_items(c))
                                               if n == "COSTUME"})
    open(path, "wb").write(mkd_model.rebuild_ssf(d, rep))


def main():
    da, mod = [os.path.abspath(x) for x in sys.argv[1:3]]
    art, disc = os.path.join(mod, "files", "art"), os.path.join(ROOT, "orig", "mkd", "art")
    tmp = os.path.join(mod, "_costume")
    os.makedirs(tmp, exist_ok=True)
    T = lambda n: os.path.join(tmp, n)
    open(T("texmap.txt"), "w").close()
    add, sounds = {}, []

    def body(src, costume, out):
        o = run("build_fighter.py", src, os.path.join(da, costume + ".ssf"), out, T("texmap.txt"), "--own-skeleton", "--body-parts")
        for ln in o.splitlines():
            if "WARN" in ln or "new item" in ln:
                print("   ", ln.strip())

    for fid, (stem, snd, cloth, alt, styles) in FIGHTERS.items():
        line = add[fid] = ["styles = " + styles]
        own = [p for p in (os.path.join(art, "da_%s.ssf" % stem), os.path.join(art, "mkda_%s.ssf" % stem)) if os.path.exists(p)]
        main_p = own[0] if own else os.path.join(disc, "mkda_%s.ssf" % stem)
        if stem == "jax":
            # his own alternate is on Deception's disc: only the move list and the cloth are missing
            dst = os.path.join(art, "mkda_jax_alt.ssf")
            run("movelist.py", os.path.join(disc, "mkda_jax_alt.ssf"), os.path.join(HERE, "movelist_jax.txt"), T("a.ssf"))
            run("jax_moves.py", T("a.ssf"), os.path.join(da, "jax.ssf"), T("b.ssf"))
            print("%-8s alt:  %s" % (stem, run("add_cloth.py", T("b.ssf"), dst, alt)))
            limbs(dst)
        else:
            body(main_p, alt, T("a.ssf"))
            c = run("add_cloth.py", T("a.ssf"), T("b.ssf"), alt)
            f = "no face damage"
            if stem != "rayden":         # no bruised faces in his Deception file
                f = run("face_damage.py", T("b.ssf"), os.path.join(da, alt + ".ssf"), "-", os.path.join(da, alt + ".ssf"), T("c.ssf"))
                os.replace(T("c.ssf"), T("b.ssf"))
            alt_bloodpath(T("b.ssf"))
            shutil.copy(T("b.ssf"), os.path.join(art, "da_%s_alt.ssf" % stem))
            print("%-8s alt:  %s; %s" % (stem, c, f))
            line.append("alt_file = art/da_%s_alt.ssf" % stem)
        if cloth:
            src = main_p
            if stem == "frost":
                body(main_p, cloth, T("m.ssf"))
                src = T("m.ssf")
            print("%-8s main: %s" % (stem, run("add_cloth.py", src, T("n.ssf"), cloth)))
            shutil.copy(T("n.ssf"), main_p)
        if not own:                      # Raiden: the disc file, only with limb numbers
            main_p = shutil.copy(main_p, os.path.join(art, "mkda_%s.ssf" % stem))
        if stem != "frost":              # rebuilt above with them
            limbs(main_p)
        r = mkda_sounds.convert(os.path.join(da, "..", "sndsxbox"), snd, SOUND_BASE + 0x100 * (fid - 30), mod)
        if r:
            line += r[0]
            sounds += r[1][1:]
        else:
            print("WARNING: no %s / %s sound banks on the disc: stand-in voice" % tuple(mkda_sounds.bank_files(snd)[::2]))
    shutil.rmtree(tmp)
    out = []
    for ln in open(os.path.join(HERE, "roster.ini")):
        out.append(ln.rstrip("\n"))
        m = re.match(r"replace\s*=\s*(\d+)", ln)
        if m:
            out += add.pop(int(m.group(1)))
    if add:
        sys.exit("builtin/roster.ini has no [fighter] for %s" % sorted(add))
    open(os.path.join(mod, "roster.ini"), "w").write("\n".join(out + ["[sounds]"] + sounds) + "\n")


if __name__ == "__main__":
    main()
