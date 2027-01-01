#!/usr/bin/env python3
"""Custom special move for an editor fighter from a glTF clip, with its own name in the pause-menu move list.

  custom_special.py <game> <mod id> <anim.gltf|.glb> --name "BEAR HUG" --button y --input forward,forward [options]
     --skin <index|name>     the performer's skin in the file (default 0)
     --paired <index|name>   the opponent's skin: a 2-person clip = a grab special (see below)
     --clip <index|name>     glTF animation (default 0)
     --names auto|humanoid|japanese|words
     --window <frames>       input window (default 25)
     --distance <m>          2-person: how far in front the opponent is placed (default: the clip's distance)
     --getup back|stomach|side   2-person: how the opponent lies at the end (default back)
     --damage <0..1>         2-person: health the opponent loses, split over his falls (default 0.15)
     --gore "<frame>:<effect>;..."   effects at clip frames, custom_fatality.py's rows (sounds, voices, blood,
                             limbs; own props only work in fatalities); the editor's effects table
     --remove                take the move off again (its slots / functions are freed or left unused)

One-person clip: function <x>_<move> plays the clip (n34 on a free main animation slot), waits for its end and goes
back to the stance (n75).

Two-person clip (a wrestling move): the fighter's throw (player data field 79, the Black button) is copied as
<x>_<move>: its grab attempt (reach, miss / blocked exits, camera) stays, and its 2-person animation starts (n27 /
n29, or the jump a custom grab put there) become a jump (host op n52 0xF4) to <x>_<move>_grab, which works like
custom_grab.py's: the opponent runs r_<x>_<move> through a reaction row of its own, both play their halves. The
fighter's own throw is not changed. A fighter without a throw gets Liu Kang's first (custom_grab.give_throw).

The move gets a roster `special =` line and a move-list line (category 3, the name). Each move is remembered in
mods/<id>/custom_specials.json under its key (the name in lower case letters / digits): function numbers,
slots, reaction row, so a rerun replaces the move in place and --remove takes it off.
"""
import argparse
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import custom_fatality as CF   # noqa: E402  (sets up the tool paths)
import custom_grab as CG       # noqa: E402
import add_special             # noqa: E402
import ces                     # noqa: E402
import mkd_model               # noqa: E402
import fighters                # noqa: E402
import fighter_mod             # noqa: E402
import reptile_headbite as RH  # noqa: E402

F = CF.F
JUMP = 0xF4                    # host op n52 0xF4 <func #> = go to that function


def move_key(name):
    return "".join(c for c in (name or "").lower() if c.isalnum())[:16] or "special"


def _player_field(m, field):
    pi = next((i for i, q in enumerate(m.procs) if m.name(q[0]).endswith("_player_data")), None)
    return struct.unpack_from("<I", m.data, 4 * (m.procs[pi][2] + field))[0] if pi is not None else 0


def _func_words(m, fn):
    """code words of function #fn (up to and with its closing 0)"""
    i0 = m.funcs[fn - 1][1]
    ins = CG._instrs(m, fn)
    end = (ins[-1][0] + 2 + len(ins[-1][2])) if ins else i0
    return list(struct.unpack_from("<%dI" % (end - i0 + 1), m.code, 4 * i0))


def _grab_attempt(m, throw, gfn, f_):
    """the throw's code with every 2-person animation start (before the release n202) or custom-grab jump turned
    into a jump to gfn; the throw's jumps are relative, so the copy works anywhere"""
    words = _func_words(m, throw)
    i0, hits = m.funcs[throw - 1][1], 0
    for i, c, args in CG._instrs(m, throw):
        if c == 202:
            break
        j = i - i0
        if c in CG.PLAY or (c == 52 and args[:1] == [JUMP]):
            n = len(args)
            if n < 2:
                raise SystemExit("%s: unexpected throw layout (an animation start with %d arguments)" % (f_, n))
            words[j:j + 2 + n] = [52, n, JUMP, gfn] + [0] * (n - 2)
            hits += 1
    if not hits:
        raise SystemExit("%s: the throw %s has no 2-person animation start to replace" % (f_, m.name(m.funcs[throw - 1][0])))
    return words


def _free_slots(items, used, want_victim):
    free = [i for i, (t, n, b) in enumerate(items) if not b and t == items[0][0] and i < 35 and i not in used]
    vs = next((i for i in free if i >= 20), None) if want_victim else None
    ps = next((i for i in free if i != vs), None)
    if ps is None or (want_victim and vs is None):
        raise SystemExit("no free main animation slots left (%s)" % ("one below 35 and one 20..34" if want_victim else "below 35"))
    return [ps, vs] if want_victim else [ps]


def apply(a, ent):
    mdir = fighters.mod_path(a.game, a.mod)
    art = os.path.join(a.game, "orig", "mkd", "art")
    rpath, lines = CG._lines(mdir)
    files = CG._files(lines)
    paired = a.paired not in (None, "", "none")
    main_ssf = os.path.join(mdir, "files", files[0])
    if paired and not ent:
        d0 = open(main_ssf, "rb").read()
        k0, m0 = add_special.main_module(d0)
        t = _player_field(m0, fighter_mod.THROW_FIELD)
        if not (0 < t <= len(m0.funcs)):
            CG.give_throw(a.game, a.mod)
            rpath, lines = CG._lines(mdir)
    x = (CG._get(lines, "name") or a.mod).split()[0].lower()
    x = "".join(c for c in x if c.isalnum())[:10] or "ed"
    key = move_key(a.name)
    fname = "%s_%s" % (x, key)
    skel = CF.GltfSkel(a.anim, a.clip, a.skin, a.names)
    print("glTF clip: %.2f s, %d joints" % (skel.duration, len(skel.J)))
    tmpl_sec = CF.spinerip_template(art)
    tmpl_rec = [b for t, n, b in add_special.sec_items(tmpl_sec) if b[:3] == b"MKA"][1]
    if paired:
        vskel, place = CF.paired_skels(skel, a.anim, a.clip, a.paired, a.names, main_ssf, a.distance)
        perf, nf = CF.retarget_clip(skel, main_ssf, tmpl_rec)
        vrec, nv = CF.retarget_clip(vskel, main_ssf, tmpl_rec, opponent=True)
        vrec = RH.hold_to(vrec, nv + 30)
        hits = CG.impacts(vskel)
        print("  performer %d frames, opponent %d frames; the opponent hits the floor at %s" % (nf, nv, hits or "-"))
    else:
        perf, nf = CF.retarget_clip(skel, main_ssf, tmpl_rec)
        print("  %d frames" % nf)
    fx = _effects(a, vskel if paired else None, nf)
    row = (ent.get("row") or fighter_mod.free_reaction_rows(a.game, 1)[0]) if paired else None
    info = {"name": a.name.upper()[:30], "row": row, "frames": nf, "paired": paired, "packs": ent.get("packs", {})}
    others = _others(mdir, key)
    for f_ in files:
        p = os.path.join(mdir, "files", f_)
        d = open(p, "rb").read()
        k, m = add_special.main_module(d)
        pk = info["packs"].get(f_, {})
        ak, items = CG._anim_sec(d, k)
        slots = pk.get("slots")
        if not slots or len(slots) != (2 if paired else 1):
            slots = _free_slots(items, others.get(f_, set()), paired)
        ins = RH.ins
        sec_rep = {slots[0]: perf}
        pid = 0x190 + slots[0]
        if paired:
            vs = slots[1]
            vid = 600 + vs - 20
            sec_rep[vs] = vrec
            dmg = []
            for h in hits:
                dmg += ins(129, F(float(h))) + ins(200, F(a.damage / len(hits)))
            if not hits:
                dmg = ins(129, F(float(nv // 2))) + ins(200, F(a.damage))
            vfn = CG._put_func(m, "r_%s" % fname,
                               ins(143) + ins(34, vid, 3) + ins(136, 0x605) + dmg + ins(129, F(float(nv - 1)))
                               + ins(52, 0xF3, 1) + ins(293, 4, 9, 1, 0, 0, 0, 0) + ins(140) + ins(156)
                               + ins(10, CG.GETUP[a.getup]) + [0])
            gfn = CG._put_func(m, "%s_grab" % fname,
                               ins(202, row) + ins(52, 0xF3, 0, F(place), nf) + ins(34, pid, 3) + fx
                               + ins(129, F(float(nf - 1))) + ins(52, 0xF3, 1) + ins(75, 0x14, 0, 0, 0, 1, 0) + [0])
            throw = pk.get("throw") or _player_field(m, fighter_mod.THROW_FIELD)
            if not (0 < throw <= len(m.funcs)):
                raise SystemExit("%s has no throw (player data field 79)" % f_)
            sfn = CG._put_func(m, fname, _grab_attempt(m, throw, gfn, f_))
            pk = {"func": sfn, "grab": gfn, "victim": vfn, "throw": throw, "slots": slots}
            print("  %s: %s #%d (grab attempt of throw #%d) -> %s_grab #%d, opponent r_%s #%d (row 0x%x), anims slot %d / %d"
                  % (f_, fname, sfn, throw, fname, gfn, fname, vfn, row, slots[0], vs))
        else:
            sfn = CG._put_func(m, fname, ins(34, pid, 3) + fx + ins(129, F(float(nf - 1))) + ins(75, 0x14, 0, 0, 0, 1, 0) + [0])
            pk = {"func": sfn, "slots": slots}
            print("  %s: %s #%d, anim slot %d" % (f_, fname, sfn, slots[0]))
        sec = mkd_model.rebuild_section(ces.top_chunks(d)[ak][1], sec_rep)
        open(p, "wb").write(mkd_model.rebuild_ssf(d, {k: m.build(), ak: sec}))
        info["packs"][f_] = pk
    funcs = {pk["func"] for pk in info["packs"].values()}
    if len(funcs) != 1:
        raise SystemExit("the costumes gave the move different function numbers (%s): rebuild both from the same files" % funcs)
    info["func"] = funcs.pop()
    # roster: the opponent's reaction row
    if paired:
        vfn = info["packs"][files[0]]["victim"]
        lines = [l for l in lines if not (l.split("=")[0].strip() == "reaction" and l.split("=", 1)[1].split()[:1] == [hex(row)])]
        rx = [i for i, l in enumerate(lines) if l.split("=")[0].strip() == "reaction"]
        j = rx[-1] if rx else next(i for i, l in enumerate(lines) if l.split("=")[0].strip() == "name")
        lines.insert(j + 1, "reaction = %s %d 0 0 0x52" % (hex(row), vfn))
        open(rpath, "w").write("\n".join(lines).rstrip("\n") + "\n")
    # the button + the move-list line (fighter_mod keeps the move list in step)
    em = fighter_mod.EditMod(a.game, a.mod)
    ents = [e for e in em.moves()["specials"] if not (e["kind"] == "special" and e["func"] == info["func"])]
    ents.append({"kind": "special", "button": a.button.lower(), "func": info["func"],
                 "dirs": [d.strip().lower() for d in a.input.split(",") if d.strip()], "window": a.window,
                 "id": None, "extra": []})
    em.set_specials(ents, {info["func"]: info["name"]})
    print("  special = %s %d %s, move list: %s" % (a.button, info["func"], a.input, info["name"]))
    return info


def _effects(a, vskel, nf):
    """effect rows (custom_fatality.gore_events' text, the editor's effects table) -> script words: host op
    n52 0xF5 at clip frames (n129 waits for the fighter's animation to get there). Own props need a fatality's
    data and are left out."""
    spec = getattr(a, "gore", None)
    if not spec:
        return []
    import gltf_io
    src_fps = None
    if a.anim.lower().endswith((".glb", ".gltf")):
        try:
            src_fps = gltf_io.source_fps(*gltf_io.read_glb(a.anim), clip=a.clip)
        except Exception:
            src_fps = None
    floor = CF.floor_frame(vskel, nf) if vskel is not None else None
    ev = CF.gore_events(spec, floor, {}, fps=src_fps)
    out, last = [], 0
    for fr, text, w in sorted(ev, key=lambda e: e[0]):
        if 13 <= w[0] <= 26:
            print("  effect at frame %d left out: %s (own props only work in fatalities)" % (fr, text))
            continue
        fr = max(0, min(int(fr), nf - 2))
        print("  effect at frame %d: %s" % (fr, text))
        if fr > last:
            out += RH.ins(129, F(float(fr)))
            last = fr
        out += RH.ins(52, 0xF5, *w)
    return out


def _others(mdir, key):
    """{pack: slots} used by the fighter's other custom specials"""
    p = os.path.join(mdir, "custom_specials.json")
    out = {}
    if os.path.exists(p):
        for k, e in json.load(open(p)).items():
            if k != key:
                for f_, pk in e.get("packs", {}).items():
                    out.setdefault(f_, set()).update(pk.get("slots") or [])
    return out


def remove(a, ent):
    """button, move-list line, reaction row and animations go; the functions stay in the module, unused"""
    mdir = fighters.mod_path(a.game, a.mod)
    for f_, pk in ent.get("packs", {}).items():
        p = os.path.join(mdir, "files", f_)
        if not os.path.exists(p):
            continue
        d = open(p, "rb").read()
        k, m = add_special.main_module(d)
        ak, items = CG._anim_sec(d, k)
        sec = mkd_model.rebuild_section(ces.top_chunks(d)[ak][1], {s: b"" for s in pk["slots"]})
        open(p, "wb").write(mkd_model.rebuild_ssf(d, {ak: sec}))
    rpath, lines = CG._lines(mdir)
    row = ent.get("row")
    lines = [l for l in lines if not (row and l.split("=")[0].strip() == "reaction" and l.split("=", 1)[1].split()[:1] == [hex(row)])]
    open(rpath, "w").write("\n".join(lines).rstrip("\n") + "\n")
    em = fighter_mod.EditMod(a.game, a.mod)
    fn = ent.get("func")
    em.set_specials([e for e in em.moves()["specials"] if not (e["kind"] == "special" and e["func"] == fn)])
    em = fighter_mod.EditMod(a.game, a.mod)
    em.drop_movelist_line(ent.get("name"))
    print("  %s taken off" % ent.get("name"))


def specials(game, mod):
    p = os.path.join(fighters.mod_path(game, mod), "custom_specials.json")
    return json.load(open(p)) if os.path.exists(p) else {}


def run(a, log=print):
    old_print, CF.print = CF.__dict__.get("print", print), log
    g = globals()
    g["print"] = log
    try:
        mdir = fighters.mod_path(a.game, a.mod)
        jpath = os.path.join(mdir, "custom_specials.json")
        done = json.load(open(jpath)) if os.path.exists(jpath) else {}
        key = move_key(a.name)
        ent = done.get(key, {})
        if a.remove:
            if ent:
                remove(a, ent)
                done.pop(key)
        else:
            prev = ent.get("settings", {})
            src = CF.find_source(a.game, a.mod, a.anim, ent.get("anim_kept"))
            if not src:
                raise SystemExit("the animation file is gone: %s" % a.anim)
            given, a.anim = a.anim, src
            info = apply(a, ent)
            info["settings"] = {k: v for k, v in vars(a).items() if k not in ("game", "mod", "remove")}
            info["anim_kept"] = _keep(mdir, key, src)
            if prev.get("anim") and not (given and os.path.exists(given)):
                info["settings"]["anim"] = prev["anim"]
            else:
                info["settings"]["anim"] = os.path.abspath(given if given and os.path.exists(given) else src)
            done[key] = info
        json.dump(done, open(jpath, "w"), indent=1)
        log("done: %s" % mdir)
    finally:
        g["print"] = old_print
        CF.print = old_print


def _keep(mdir, key, src):
    """the clip's file kept in mods/<id>/editor_models/special_<key>/ (custom_fatality.keep_source's layout)"""
    import shutil
    rel = os.path.join(CF.KEEP_DIR, "special_%s" % key, os.path.basename(src))
    dst = os.path.join(mdir, rel)
    if os.path.abspath(src) != os.path.abspath(dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
    return rel


def args_for(game, mod, anim, name, button, inputs, clip="0", skin="0", paired=None, window=25, distance=None,
             getup="back", damage=0.15, names="auto", remove=False, gore=None):
    return argparse.Namespace(game=game, mod=mod, anim=anim, name=name, button=button, input=inputs, clip=str(clip),
                              skin=str(skin), paired=paired, window=window, distance=distance, getup=getup,
                              damage=damage, names=names, remove=remove, gore=gore)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("game")
    ap.add_argument("mod")
    ap.add_argument("anim", nargs="?")
    ap.add_argument("--name", required=True)
    ap.add_argument("--button", default="x")
    ap.add_argument("--input", default="forward,forward")
    ap.add_argument("--clip", default="0")
    ap.add_argument("--skin", default="0")
    ap.add_argument("--paired")
    ap.add_argument("--window", type=int, default=25)
    ap.add_argument("--distance", type=float, default=None)
    ap.add_argument("--getup", default="back", choices=sorted(CG.GETUP))
    ap.add_argument("--damage", type=float, default=0.15)
    ap.add_argument("--names", default="auto")
    ap.add_argument("--gore", help='effects "<frame|floor>:<effect>;..." as custom_fatality.py (no own props)')
    ap.add_argument("--remove", action="store_true")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
