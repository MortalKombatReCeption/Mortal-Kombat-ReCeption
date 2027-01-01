#!/usr/bin/env python3
"""Scorpion's spear ("GET OVER HERE!") for any fighter.

  add_spear.py <fighter.ssf> <out.ssf> [--donor <shujinko_13.ssf>]
  add_spear.py --install <game> <mod id> [--button x] [--inputs back,forward]

How the game does it (Xbox code, CLAUDE.md "Spear"): the move is native 1138 (FUN_0014A800) followed by n12 back to
the stance. The spear is an object the fighter's startup script makes with n789(&<x>_spear_hip_desc) (FUN_00169C60:
the model named in the desc, here SPEAR, hung on the hip; fighter +0x40). The throw moves it to the hand
(<x>_spear_hand_desc), flies it as projectile type 9 with the ROPE texture as the chain, and on a hit pulls the
victim in. The engine chooses the descs and the animations by fighter id (Scorpion, Monster, both Shujinkos);
roster.ini `spear = <hand desc #> <hip desc #> <9 main slots>` gives any other fighter its own (modprops.inc.c).

This tool copies young Shujinko's spear (the disc's shujinko_13.ssf, which has everything in its own pack) into
another pack:
  * <x>_throw_spear = n1138 + n12 (add_special.py), SPEAR model + its texture + ROPE into the sh_ section,
  * the procs spear_bones / spear_hip_desc / spear_hand_desc (desc field 0 = model name, 1 = the bones proc),
  * n789(&hip desc) at the end of the startup functions (player data fields 8 and 17),
  * the 9 animations (throw, loop, tug; the victim's dizzy, airborne, start, into, loop, end) into free main slots
    (not 48..73, the face table),
and prints the roster.ini lines. --install does both costumes of an editor / mod fighter and writes the lines
(`special = <button> <func> <inputs> id=0x1203`: 0x1203 = the spear's "not again so soon" timer, as Scorpion's).
"""
import argparse
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]
import ces              # noqa: E402
import add_special      # noqa: E402
import mko_write        # noqa: E402
import mkd_model        # noqa: E402
import mka_convert      # noqa: E402
from kano_moves import hook_startup     # noqa: E402

DONOR_SLOTS = (11, 12, 13, 23, 24, 25, 26, 27, 28)     # young Shujinko's main slots (engine order, see the header)
DONOR_PROCS = ("shujinko_spear_bones", "shujinko_spear_hip_desc", "shujinko_spear_hand_desc")
DONOR_FUNC = "shujinko_throw_spear"
FACE = range(48, 74)


def _donor(art=None):
    for a in ([art] if art else []) + [os.path.join(HERE, "..", "..", "orig", "mkd", "art")]:
        p = os.path.join(a, "shujinko_13.ssf")
        if os.path.exists(p):
            return p
    raise SystemExit("shujinko_13.ssf (the disc's young Shujinko) not found")


def _words(m, idx):
    p = m.procs[idx - 1]
    desc, nf, cnt = m.proc_desc(idx)
    return desc, nf, list(struct.unpack_from("<%dI" % (nf * p[3]), m.data, 4 * p[2])), p[3]


def build(fp, outp, donor=None, log=print):
    """-> dict(func, hand, hip, slots) for the roster lines"""
    import tempfile
    from fighter_mod import _run_add_special
    donor = donor or _donor()
    d0 = open(fp, "rb").read()
    k0, m0 = add_special.main_module(d0)
    if m0.func_index("spear_throw"):
        raise SystemExit("%s already has the spear" % os.path.basename(fp))
    tmp = tempfile.NamedTemporaryFile(suffix=".ssf", delete=False).name
    try:
        spec = [("func", DONOR_FUNC), ("name", "spear_throw"), ("textures", "auto"), ("host_props", "SPEAR, ROPE")]
        _run_add_special(fp, donor, spec, tmp, log)
        d = open(tmp, "rb").read()
    finally:
        os.unlink(tmp)
    k, m = add_special.main_module(d)
    func = m.func_index("spear_throw")
    dd = open(donor, "rb").read()
    dk, dm = add_special.main_module(dd)
    # the three procs (strings and the proc reference renumbered)
    new = {}
    for nm in DONOR_PROCS:
        di = dm.proc_index(nm)
        desc, nf, w, cnt = _words(dm, di)
        types = desc[4:4 + nf]
        for j in range(nf):
            t = types[j]
            if t == 4 and w[j]:
                s = bytes(dm.s4c)[w[j] - 1:].split(b"\0")[0]
                w[j] = add_special.add_string(m, s)
            elif t == 0x85 and w[j]:
                w[j] = new[dm.name(dm.procs[w[j] - 1][0])]
        new[nm] = m.add_proc(nm.replace("shujinko_", ""), desc, struct.pack("<%dI" % len(w), *w), cnt)
    hip, hand = new[DONOR_PROCS[1]], new[DONOR_PROCS[2]]
    # n789(&hip desc) in the startup functions (FF12 loads the proc's address, FF01 puts it into n789's arg)
    call = [0xFF000012, 2, 2, hip, 0xFF000003, 2, 0, 2, 0xFF000001, 2, 0, 2, 789, 1, hip]
    hook_startup(m, "startup_spear", call, first=True, fields=(8, 17))
    # the 9 animations into free main slots
    dak = add_special.main_anims(dd, dk)
    ditems = ces.nested_items(ces.top_chunks(dd)[dak][1])[1]
    ak = add_special.main_anims(d, k)
    sec = ces.top_chunks(d)[ak][1]
    items = ces.nested_items(sec)[1]
    free = [i for i, (t, x, b) in enumerate(items) if not b and t == items[0][0] and i not in FACE and i >= 3]
    if len(free) < 9:
        raise SystemExit("%s: only %d free main animation slots, the spear needs 9" % (os.path.basename(fp), len(free)))
    slots, rep = [], {}
    for ds in DONOR_SLOTS:
        s = free.pop(0)
        rep[s] = mka_convert.retarget(ditems[ds][2])
        slots.append(s)
    out = mkd_model.rebuild_ssf(d, {k: m.build(), ak: mkd_model.rebuild_section(sec, rep)})
    open(outp, "wb").write(out)
    log("  spear_throw = function #%d, hand desc #%d, hip desc #%d, animations in main slots %s"
        % (func, hand, hip, " ".join(map(str, slots))))
    return {"func": func, "hand": hand, "hip": hip, "slots": slots}


def own_spear(fp):
    """a pack that has the spear already (a Kopy of Scorpion / Shujinko): (hand #, hip #, 9 slots) or None"""
    k, m = add_special.main_module(open(fp, "rb").read())
    names = [m.name(p[0]) for p in m.procs]
    hand = next((i + 1 for i, n in enumerate(names) if n.endswith("spear_hand_desc")), 0)
    hip = next((i + 1 for i, n in enumerate(names) if n.endswith("spear_hip_desc")), 0)
    if not (hand and hip):
        return None
    shuj = any(n.startswith("shujinko_") for n in names)
    return hand, hip, list(DONOR_SLOTS if shuj else (0, 1, 2, 20, 24, 25, 26, 27, 28))


def install(game, mod, button="x", inputs="back,forward", log=print, window=None, mdir=None, art=None):
    """-> dict(func, ...) of the added spear move, or None when the fighter had its own already"""
    import fighters
    mdir = mdir or fighters.mod_path(game, mod)     # mdir: a mod folder outside the game (importer build)
    rp = os.path.join(mdir, "roster.ini")
    lines = open(rp).read().split("\n")
    get = lambda key: next((l.split("=", 1)[1].strip() for l in lines if l.split("=")[0].strip() == key), None)
    if any(l.split("=")[0].strip() == "spear" for l in lines):
        raise SystemExit("%s already has the spear" % mod)
    art = art or os.path.join(game, "orig", "mkd", "art")
    at = next(i for i, l in enumerate(lines) if l.split("=")[0].strip() == "name")
    own = own_spear(os.path.join(mdir, "files", get("file")))
    if own:                 # the engine only places it by fighter id: a copy needs the line, nothing else
        lines.insert(at + 1, "spear = %d %d %s" % (own[0], own[1], " ".join(map(str, own[2]))))
        open(rp, "w").write("\n".join(lines).rstrip("\n") + "\n")
        log("roster.ini: %s (the fighter's own spear)" % lines[at + 1])
        return None
    res = None
    for f in [get("file"), get("alt_file")]:
        if not f:
            continue
        p = os.path.join(mdir, "files", f)
        r = build(p, p, _donor(art), log)
        if res and (r["func"], r["hand"], r["hip"], r["slots"]) != (res["func"], res["hand"], res["hip"], res["slots"]):
            raise SystemExit("the two costumes' packs differ (function / proc / slot numbers): %s vs %s" % (r, res))
        res = res or r
    dirs = " ".join(x.strip() for x in inputs.split(","))
    new = ["spear = %d %d %s" % (res["hand"], res["hip"], " ".join(map(str, res["slots"]))),
           "special = %s %d %s%s id=0x1203" % (button, res["func"], dirs, " window=%d" % window if window else "")]
    lines[at + 1:at + 1] = new
    open(rp, "w").write("\n".join(lines).rstrip("\n") + "\n")
    for l in new:
        log("roster.ini: %s" % l)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("args", nargs="*")
    ap.add_argument("--donor")
    ap.add_argument("--install", action="store_true")
    ap.add_argument("--button", default="x")
    ap.add_argument("--inputs", default="back,forward")
    a = ap.parse_args()
    if a.install:
        install(a.args[0], a.args[1], a.button, a.inputs)
    else:
        r = build(a.args[0], a.args[1], a.donor)
        print("roster.ini: spear = %d %d %s" % (r["hand"], r["hip"], " ".join(map(str, r["slots"]))))
        print("roster.ini: special = x %d back forward id=0x1203" % r["func"])


if __name__ == "__main__":
    main()
