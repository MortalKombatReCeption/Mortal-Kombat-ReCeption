#!/usr/bin/env python3
"""Custom grab (throw, the Black button) for an editor fighter from a 2-person glTF clip (a wrestling move).

  custom_grab.py <game> <mod id> <anim.gltf|.glb> --paired <victim skin> [options]
     --skin <index|name>     the performer's skin in the file (default 0)
     --paired <index|name>   the victim's skin
     --clip <index|name>     glTF animation (default 0)
     --names auto|humanoid|japanese|words
     --distance <m>          how far in front the victim is placed (default: the distance in the clip)
     --getup back|stomach|side   how the victim lies at the end of the clip (picks the game's get-up, default back)
     --damage <0..1>         health the victim loses, split over the moments it hits the floor (default 0.15)
     --remove                put the fighter's own throw back

The fighter keeps its throw's grab attempt (reach, the miss / blocked exits, the camera). Every stock throw then
plays a 2-person animation with n27 / n29 and releases the victim through a reaction row (n202); those n27 / n29
are replaced by a jump (host op n52 0xF4 <func #>) to <x>_grab:
  n202 <row>        the victim runs r_<x>_grabbed (a new reaction row, roster.ini `reaction =`)
  n52 0xF3 0 dist   host op (roster.inc.c rs_grab_place): victim `dist` m in front, facing, same mirroring,
                    floor contact off for both (lifts stay up)
  n34 <own anim>    the performer's half, wait for its end, floor contact back, n75 back to the stance
r_<x>_grabbed:      n34 <600 + slot - 20> (the victim's half, from the ATTACKER's main anims), wait, floor contact
                    back, n293 landing, n10 <get-up>.
Both halves go into free slots of the fighter's main animation section (the victim's at slot 20 or later). Each run
changes the current files (both costumes) and is remembered in mods/<id>/custom_grab.json (slots, function
numbers, reaction row, the throw's patched words), so a rerun reuses them and --remove restores the throw.
"""
import argparse
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import custom_fatality as CF   # noqa: E402  (sets up the tool paths)
import add_special             # noqa: E402
import ces                     # noqa: E402
import mkd_model               # noqa: E402
import fighters                # noqa: E402
import fighter_mod             # noqa: E402
import reptile_headbite as RH  # noqa: E402

F = CF.F
GETUP = {"back": 8, "stomach": 0xB, "side": 7}
PLAY = (27, 28, 29)            # 2-person anim starts in the stock throws


def impacts(vskel, low=0.4, high=0.6):
    """frames where the victim's pelvis drops below `low` m after being above `high` (he hits the floor)"""
    k = next(j.index for j in vskel.J if j.name == "pelvis")
    out, up = [], True
    for f, p in enumerate(vskel.poses):
        y = p[k][1][1] - vskel.floor
        if up and y < low:
            out.append(f)
            up = False
        elif y > high:
            up = True
    return out


def _instrs(m, func):
    """[(word index, code, args)] of function #func"""
    i, out = m.funcs[func - 1][1], []
    while True:
        c = struct.unpack_from("<I", m.code, 4 * i)[0]
        if c == 0:
            return out
        n = struct.unpack_from("<I", m.code, 4 * i + 4)[0] & 0xFFFF
        out.append((i, c, list(struct.unpack_from("<%dI" % n, m.code, 4 * i + 8))))
        i += 2 + n


def _put_func(m, name, code):
    """add function `name`, or replace its code (in place if it fits)"""
    fn = m.func_index(name)
    if not fn:
        return m.add_func(name, code)
    w0 = m.funcs[fn - 1][1]
    room = min([f[1] for f in m.funcs if f[1] > w0] + [len(m.code) // 4]) - w0
    if len(code) <= room:
        m.code[4 * w0:4 * (w0 + room)] = struct.pack("<%dI" % room, *(list(code) + [0] * (room - len(code))))
    else:
        m.funcs[fn - 1][1] = len(m.code) // 4
        m.code += struct.pack("<%dI" % len(code), *code)
    return fn


def _anim_sec(d, k):
    ak = add_special.main_anims(d, k)
    return ak, ces.nested_items(ces.top_chunks(d)[ak][1])[1]


def _lines(mdir):
    rpath = os.path.join(mdir, "roster.ini")
    return rpath, open(rpath).read().split("\n")


def _get(lines, k):
    return next((l.split("=", 1)[1].strip() for l in lines if l.split("=")[0].strip() == k), None)


def _files(lines):
    return [_get(lines, "file")] + ([_get(lines, "alt_file")] if _get(lines, "alt_file") else [])


DONOR_THROW = ("Liu Kang", "liukang_throw")     # a fighter without a throw gets this one's grab attempt first


def _throw_of(path):
    d = open(path, "rb").read()
    k, m = add_special.main_module(d)
    pi = next((i for i, q in enumerate(m.procs) if m.name(q[0]).endswith("_player_data")), None)
    t = struct.unpack_from("<I", m.data, 4 * (m.procs[pi][2] + fighter_mod.THROW_FIELD))[0] if pi is not None else 0
    return t if 0 < t <= len(m.funcs) else 0


def give_throw(game, mod):
    """the fighter has no throw (the Kreate blank bases): copy Liu Kang's (its grab attempt is what we keep)"""
    name, func = DONOR_THROW
    donor = next((f for f in fighters.scan(game) if f.mod is None and f.name.lower() == name.lower()), None)
    if donor is None:
        raise SystemExit("the fighter has no throw, and %s's to start from was not found" % name)
    print("  no throw yet: %s's %s first" % (name, func))
    fighter_mod.EditMod(game, mod).add_move(donor, func, kind="throw", log=print)


def apply(a, ent):
    mdir = fighters.mod_path(a.game, a.mod)
    art = os.path.join(a.game, "orig", "mkd", "art")
    rpath, lines = _lines(mdir)
    files = _files(lines)
    if not ent and not _throw_of(os.path.join(mdir, "files", files[0])):
        give_throw(a.game, a.mod)
        rpath, lines = _lines(mdir)
    x = (_get(lines, "name") or a.mod).split()[0].lower()
    x = "".join(c for c in x if c.isalnum())[:12] or "grab"
    main_ssf = os.path.join(mdir, "files", files[0])
    skel = CF.GltfSkel(a.anim, a.clip, a.skin, a.names)
    print("glTF clip: %.2f s, %d joints" % (skel.duration, len(skel.J)))
    vskel, place = CF.paired_skels(skel, a.anim, a.clip, a.paired, a.names, main_ssf, a.distance)
    tmpl_sec = CF.spinerip_template(art)
    tmpl_rec = [b for t, n, b in add_special.sec_items(tmpl_sec) if b[:3] == b"MKA"][1]
    perf, nf = CF.retarget_clip(skel, main_ssf, tmpl_rec)
    vrec, nv = CF.retarget_clip(vskel, main_ssf, tmpl_rec, opponent=True)
    vrec = RH.hold_to(vrec, nv + 30)
    hits = impacts(vskel)
    print("  performer %d frames, victim %d frames; the victim hits the floor at %s" % (nf, nv, hits or "-"))
    # reaction row (one for both costumes, kept across reruns)
    row = ent.get("row") or fighter_mod.free_reaction_rows(a.game, 1)[0]
    info = {"row": row, "frames": nf, "packs": ent.get("packs", {})}
    for f_ in files:
        p = os.path.join(mdir, "files", f_)
        d = open(p, "rb").read()
        k, m = add_special.main_module(d)
        pk = info["packs"].get(f_, {})
        throw = pk.get("throw")
        if not throw:
            pi = next((i for i, q in enumerate(m.procs) if m.name(q[0]).endswith("_player_data")), None)
            throw = struct.unpack_from("<I", m.data, 4 * (m.procs[pi][2] + fighter_mod.THROW_FIELD))[0] if pi is not None else 0
            if not (0 < throw <= len(m.funcs)):
                raise SystemExit("%s has no throw (player data field 79): give the fighter one first" % f_)
        ak, items = _anim_sec(d, k)
        slots = pk.get("slots")
        if not slots:
            free = [i for i, (t, n, b) in enumerate(items) if not b and t == items[0][0]]
            vs = next((i for i in free if 20 <= i < 35), None)
            ps = next((i for i in free if i < 35 and i != vs), None)
            if vs is None or ps is None:
                raise SystemExit("%s: no two free main animation slots (one of them 20..34)" % f_)
            slots = [ps, vs]
        ps, vs = slots
        pid, vid = 0x190 + ps, 600 + vs - 20
        ins = RH.ins
        dmg = []
        for h in hits:                  # damage at each fall (n200 = the victim takes it)
            dmg += ins(129, F(float(h))) + ins(200, F(a.damage / len(hits)))
        if not hits:
            dmg = ins(129, F(float(nv // 2))) + ins(200, F(a.damage))
        vfn = _put_func(m, "r_%s_grabbed" % x,
                        ins(143) + ins(34, vid, 3) + ins(136, 0x605) + dmg + ins(129, F(float(nv - 1)))
                        + ins(52, 0xF3, 1) + ins(293, 4, 9, 1, 0, 0, 0, 0) + ins(140) + ins(156)
                        + ins(10, GETUP[a.getup]) + [0])
        gfn = _put_func(m, "%s_grab" % x,
                        ins(202, row) + ins(52, 0xF3, 0, F(place), nf) + ins(34, pid, 3)
                        + ins(129, F(float(nf - 1))) + ins(52, 0xF3, 1) + ins(75, 0x14, 0, 0, 0, 1, 0) + [0])
        # the throw: its 2-person anim starts (before the release) jump to the grab
        patched = pk.get("patched")
        if not patched:
            patched = []
            for i, c, args in _instrs(m, throw):
                if c == 202:
                    break
                if c in PLAY:
                    patched.append([i, list(struct.unpack_from("<%dI" % (2 + len(args)), m.code, 4 * i))])
            if not patched:
                raise SystemExit("%s: the throw %s has no 2-person animation (n27 / n29) to replace"
                                 % (f_, m.name(m.funcs[throw - 1][0])))
        for i, words in patched:
            n = len(words) - 2
            if n < 2:
                raise SystemExit("%s: unexpected throw layout (an animation start with %d arguments)" % (f_, n))
            struct.pack_into("<%dI" % len(words), m.code, 4 * i, 52, n, *([0xF4, gfn] + [0] * (n - 2)))
        sec = mkd_model.rebuild_section(ces.top_chunks(d)[ak][1], {ps: perf, vs: vrec})
        open(p, "wb").write(mkd_model.rebuild_ssf(d, {k: m.build(), ak: sec}))
        info["packs"][f_] = {"throw": throw, "slots": slots, "patched": patched, "grab": gfn, "victim": vfn}
        print("  %s: throw #%d -> %s_grab #%d, victim r_%s_grabbed #%d (row 0x%x), anims slot %d / %d"
              % (f_, throw, x, gfn, x, vfn, row, ps, vs))
    # roster: the victim's reaction row (kind 3 = function of the attacker's main module)
    vfn = info["packs"][files[0]]["victim"]
    lines = [l for l in lines if not (l.split("=")[0].strip() == "reaction" and l.split("=", 1)[1].split()[:1] == [hex(row)])]
    rx = [i for i, l in enumerate(lines) if l.split("=")[0].strip() == "reaction"]
    j = rx[-1] if rx else next(i for i, l in enumerate(lines) if l.split("=")[0].strip() == "name")
    lines.insert(j + 1, "reaction = %s %d 0 0 0x52" % (hex(row), vfn))
    open(rpath, "w").write("\n".join(lines).rstrip("\n") + "\n")
    return info


def remove(a, ent):
    mdir = fighters.mod_path(a.game, a.mod)
    rpath, lines = _lines(mdir)
    for f_, pk in ent.get("packs", {}).items():
        p = os.path.join(mdir, "files", f_)
        if not os.path.exists(p):
            continue
        d = open(p, "rb").read()
        k, m = add_special.main_module(d)
        for i, words in pk["patched"]:
            struct.pack_into("<%dI" % len(words), m.code, 4 * i, *words)
        ak, items = _anim_sec(d, k)
        sec = mkd_model.rebuild_section(ces.top_chunks(d)[ak][1], {s: b"" for s in pk["slots"]})
        open(p, "wb").write(mkd_model.rebuild_ssf(d, {k: m.build(), ak: sec}))
        print("  %s: throw #%d back to its own animation" % (f_, pk["throw"]))
    row = ent.get("row")
    lines = [l for l in lines if not (row and l.split("=")[0].strip() == "reaction" and l.split("=", 1)[1].split()[:1] == [hex(row)])]
    open(rpath, "w").write("\n".join(lines).rstrip("\n") + "\n")


def run(a, log=print):
    old_print, CF.print = CF.__dict__.get("print", print), log
    g = globals()
    g["print"] = log
    try:
        mdir = fighters.mod_path(a.game, a.mod)
        jpath = os.path.join(mdir, "custom_grab.json")
        ent = json.load(open(jpath)) if os.path.exists(jpath) else {}
        if a.remove:
            if ent:
                remove(a, ent)
                os.remove(jpath)
        else:
            info = apply(a, ent)
            info["settings"] = {k: (os.path.abspath(v) if k == "anim" else v) for k, v in vars(a).items()
                                if k not in ("game", "mod", "remove")}
            json.dump(info, open(jpath, "w"), indent=1)
        log("done: %s" % mdir)
    finally:
        g["print"] = old_print
        CF.print = old_print


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("game")
    ap.add_argument("mod")
    ap.add_argument("anim", nargs="?")
    ap.add_argument("--skin", default="0")
    ap.add_argument("--paired")
    ap.add_argument("--clip", default="0")
    ap.add_argument("--names", default="auto", choices=("auto", "humanoid", "japanese", "words", "mixamo"))
    ap.add_argument("--distance", type=float)
    ap.add_argument("--getup", default="back", choices=sorted(GETUP))
    ap.add_argument("--damage", type=float, default=0.15)
    ap.add_argument("--remove", action="store_true")
    a = ap.parse_args()
    if not a.remove and (not a.anim or a.paired is None):
        ap.error("an animation file and --paired <victim skin> are needed")
    run(a)


if __name__ == "__main__":
    main()
