#!/usr/bin/env python3
"""Custom victory pose for an editor fighter from glTF clips (docs/VICTORY.md).

  victory_maker.py <game> <mod id> <anim.gltf|.glb> [options]
     --clip <index|name>      the pose's first clip (played once, its last frame held)       (default 0)
     --loop <index|name>      a second clip that loops after the first one (optional)
     --loop-file <glTF>       ... taken from another file (default: the same file)
     --skin <index|name>      the fighter's skin in the file (default 0)
     --names auto|humanoid|japanese|words
     --float yes|no|auto      the pose leaves the floor (n144 instead of n141; auto = pelvis above 1.25 m)
     --sound <frame>:voice|group|id:<n>   a sound at a frame of the first clip (repeatable)
     --shot <frame>:<yaw>,<dist>,<height>,<look yaw>,<look pitch>,<blend ticks>,<hold ticks>
                              a camera shot (n298) at a frame of the first clip (repeatable); none = the round-end
                              camera stays. Stock side shot: 1.57,4.3,1,-1.57,-0.05,25,350
     --builtin <fighter.ssf>  instead of a glTF: that fighter's own victory animations (copied, body + weapon tracks
                              only, so they fit any skeleton); a custom clip made later takes their place
     --remove                 put the fighter's old victory back (field 78 as it was, slots emptied)

The clips are retargeted like custom fatalities (custom_fatality.retarget_clip) into free slots of the fighter's main
animation section (slots < 35, ids 0x190 + slot). The function `<x>_victory_ed` is Midway's own legacy victory
(mkda_rayden_victory, tools/mkda/victory.py) rebuilt around them:
  prologue (locals, n730 mirror flag, n1543, n141 / n144), n14(<first>, 3 | flag, 0.1),
  [n129(frame) + n176 / n175 / n162 / n298 per event], then either n130(10) + n14(<loop>, 0 | flag) + n138(1)
  or n156 (hold the first clip's last frame), n136(0x4253), endless n787 / n1 loop.
Player data field 78 = that function in both costumes. Each run edits the current files and is remembered in
mods/<id>/custom_victory.json (slots, function #s, the old field 78), so a rerun reuses them and --remove restores
the old victory.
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
import victory as DAV          # noqa: E402  (tools/mkda/victory.py: Midway's legacy victory words)
from custom_grab import _put_func, _anim_sec, _lines, _get, _files   # noqa: E402

F = CF.F
FIELD = 78
SOUND_NAT = {"voice": 176, "group": 175, "id": 162}
SIDE_SHOT = (1.57, 4.3, 1.0, -1.57, -0.05, 25, 350)
JSON = "custom_victory.json"


def ins(nat, *args):
    return [nat, len(args)] + [a & 0xFFFFFFFF for a in args]


def _field(m):
    pi = next((i for i, q in enumerate(m.procs) if m.name(q[0]).endswith("_player_data")), None)
    if pi is None:
        raise SystemExit("the fighter's main module has no player data")
    return 4 * (m.procs[pi][2] + FIELD)


def parse_sound(s):
    fr, kind, v = s.split(":")
    if kind not in SOUND_NAT:
        raise SystemExit("sound %r: kind must be voice, group or id" % s)
    return int(float(fr)), kind, int(v, 0)


def parse_shot(s):
    fr, rest = s.split(":", 1)
    v = [float(x) for x in rest.split(",")]
    if len(v) != 7:
        raise SystemExit("shot %r: frame:yaw,dist,height,look yaw,look pitch,blend,hold" % s)
    return int(float(fr)), tuple(v)


def script(first_id, n_first, loop_id, floating, sounds=(), shots=()):
    """the victory function's words (incl. the end 0)"""
    w = DAV.donor_words()
    pro = list(w[0:30])                     # locals, n730, n1543, n141
    if floating:
        pro[20] = 144                       # n141 -> n144: no pull-down to the floor
    assert w[20] == 141 and w[56] == 14 and w[94] == 14 and w[102] == 136 and w[133] == 0
    first = list(w[35:61])
    first[58 - 35] = first_id
    loop = list(w[73:102])
    loop[96 - 73] = loop_id or 0
    tail = list(w[105:133])                 # the endless loop (its jumps are relative and inside it)
    ev = sorted([(f, 0, ins(SOUND_NAT[k], v)) for f, k, v in sounds] +
                [(f, 1, ins(298, F(s[0]), F(s[1]), F(s[2]), F(s[3]), F(s[4]), int(s[5]), int(s[6]), 0))
                 for f, s in shots], key=lambda e: (e[0], e[1]))
    mid = []
    for f, _, code in ev:
        f = max(0, min(int(f), n_first - 1))
        mid += ins(129, F(float(f))) + code
    if loop_id:
        mid += ins(130, F(10.0)) + loop
    else:
        mid += ins(156)
    return pro + first + mid + ins(136, 0x4253) + tail + [0]


def victory_records(path):
    """(first record, loop record or None, uses n144) of a fighter's own victory (player data field 78): the anims
    of its first two n14 calls with own ids (0x190+), from its main animation section; None if it has none"""
    import mka_convert
    d = open(path, "rb").read()
    k, m = add_special.main_module(d)
    fn = struct.unpack_from("<I", m.data, _field(m))[0]
    if not (0 < fn <= len(m.funcs)):
        return None
    ids, floating, i, n = [], False, m.funcs[fn - 1][1], len(m.code) // 4
    while i < n - 1:
        c = struct.unpack_from("<I", m.code, 4 * i)[0]
        if c == 0:
            break
        argc = struct.unpack_from("<I", m.code, 4 * i + 4)[0] & 0xFFFF
        if c == 14 and argc:
            a0 = struct.unpack_from("<I", m.code, 4 * i + 8)[0]
            if 0x190 <= a0 < 0x190 + 64 and a0 not in ids:
                ids.append(a0)
        floating |= c == 144
        i += 2 + argc
    if not ids:
        return None
    items = _anim_sec(d, k)[1]
    recs = []
    for a0 in ids[:2]:
        b = items[a0 - 0x190][2] if a0 - 0x190 < len(items) else b""
        if b[:4] != b"MKA\x03":
            break
        recs.append(mka_convert.retarget(b))
    if not recs:
        return None
    return recs[0], (recs[1] if len(recs) > 1 else None), floating


def builtin_sources(game, log=None):
    """[(label, fighter path)] of every fighter (disc or installed mod) with a victory pose of its own"""
    out, seen = [], set()
    for f in fighters.scan(game):
        p = f.path
        if not p or p in seen or not os.path.exists(p):
            continue
        seen.add(p)
        try:
            ok = victory_records(p) is not None
        except BaseException:
            ok = False
        if ok:
            out.append(("%s (%s)" % (f.name, f.source), p))
    return out


def apply(a, ent, log):
    mdir = fighters.mod_path(a.game, a.mod)
    art = os.path.join(a.game, "orig", "mkd", "art")
    rpath, lines = _lines(mdir)
    files = _files(lines)
    x = (_get(lines, "name") or a.mod).split()[0].lower()
    x = "".join(c for c in x if c.isalnum())[:12] or "fighter"
    main_ssf = os.path.join(mdir, "files", files[0])
    DAV.DONOR = os.path.join(art, "mkda_rayden.ssf")     # Midway's legacy victory (the AppImage has no repo orig/)
    tmpl_sec = CF.spinerip_template(art)
    tmpl_rec = [b for t, n, b in add_special.sec_items(tmpl_sec) if b[:3] == b"MKA"][1]
    if a.builtin:
        r = victory_records(a.builtin)
        if r is None:
            raise SystemExit("%s has no victory pose of its own" % a.builtin)
        first, loop, donor_float = r
        n1 = struct.unpack_from("<I", first, 0x18)[0]
        n2 = struct.unpack_from("<I", loop, 0x18)[0] if loop else 0
        log("built-in victory of %s: %d frames%s" % (os.path.basename(a.builtin), n1,
                                                     ", then a %d-frame loop" % n2 if loop else ""))
        if a.float == "auto":
            a.float = "yes" if donor_float else "no"
    else:
        skel = CF.GltfSkel(a.anim, a.clip, a.skin, a.names)
        log("first clip: %.2f s, %d joints" % (skel.duration, len(skel.J)))
        first, n1 = CF.retarget_clip(skel, main_ssf, tmpl_rec)
        loop, n2 = (None, 0)
    if not a.builtin and a.loop not in (None, ""):
        lsk = CF.GltfSkel(a.loop_file or a.anim, a.loop, a.skin, a.names)
        loop, n2 = CF.retarget_clip(lsk, main_ssf, tmpl_rec)
    floating = a.float == "yes"
    if a.float == "auto":
        import mkd_anim
        an = mkd_anim.Anim(first)
        hi = max((k[2] for k in an.root), default=0) / 1000.0
        floating = hi > 1.25
        log("  pelvis up to %.2f m: %s" % (hi, "leaves the floor (n144)" if floating else "on the floor (n141)"))
    sounds = [parse_sound(s) for s in (a.sound or [])]
    shots = [parse_shot(s) for s in (a.shot or [])]
    info = {"packs": ent.get("packs", {}), "frames": [n1, n2]}
    for f_ in files:
        p = os.path.join(mdir, "files", f_)
        d = open(p, "rb").read()
        k, m = add_special.main_module(d)
        at = _field(m)
        pk = info["packs"].get(f_, {})
        old = pk.get("old", struct.unpack_from("<I", m.data, at)[0])
        ak, items = _anim_sec(d, k)
        need = 2 if loop is not None else 1
        slots = list(pk.get("slots") or [])
        free = [i for i, (t, n, b) in enumerate(items) if not b and t == items[0][0] and i < 35 and i not in slots]
        while len(slots) < need:
            if not free:
                raise SystemExit("%s: no free main animation slot (< 35) for the victory" % f_)
            slots.append(free.pop(0))
        rep = {slots[0]: first}
        if loop is not None:
            rep[slots[1]] = loop
        for s in slots[need:]:              # a rerun without the loop clip: give its slot back
            rep[s] = b""
        slots = slots[:need]
        ids = [0x190 + s for s in slots]
        code = script(ids[0], n1, ids[1] if loop is not None else 0, floating, sounds, shots)
        fn = _put_func(m, "%s_victory_ed" % x, code)
        struct.pack_into("<I", m.data, at, fn)
        sec = mkd_model.rebuild_section(ces.top_chunks(d)[ak][1], rep)
        open(p, "wb").write(mkd_model.rebuild_ssf(d, {k: m.build(), ak: sec}))
        info["packs"][f_] = {"old": old, "slots": slots, "func": fn}
        log("  %s: %s_victory_ed = function #%d (field 78 was %d), anims in main slots %s (ids %s)"
            % (f_, x, fn, old, slots, ", ".join("0x%x" % i for i in ids)))
    return info


def remove(a, ent, log):
    mdir = fighters.mod_path(a.game, a.mod)
    for f_, pk in ent.get("packs", {}).items():
        p = os.path.join(mdir, "files", f_)
        if not os.path.exists(p):
            continue
        d = open(p, "rb").read()
        k, m = add_special.main_module(d)
        struct.pack_into("<I", m.data, _field(m), pk.get("old", 0))
        ak, items = _anim_sec(d, k)
        sec = mkd_model.rebuild_section(ces.top_chunks(d)[ak][1], {s: b"" for s in pk.get("slots", [])})
        open(p, "wb").write(mkd_model.rebuild_ssf(d, {k: m.build(), ak: sec}))
        log("  %s: field 78 back to %d, slots %s emptied" % (f_, pk.get("old", 0), pk.get("slots")))


def info(game, mod):
    """the remembered settings of a fighter's custom victory, or None"""
    p = os.path.join(fighters.mod_path(game, mod), JSON)
    return json.load(open(p)) if os.path.exists(p) else None


def run(a, log=print):
    old_print = CF.__dict__.get("print", print)
    CF.print = log
    try:
        mdir = fighters.mod_path(a.game, a.mod)
        jpath = os.path.join(mdir, JSON)
        ent = json.load(open(jpath)) if os.path.exists(jpath) else {}
        if a.remove:
            if ent:
                remove(a, ent, log)
                os.remove(jpath)
            else:
                log("no custom victory to remove")
        else:
            # the clip files are kept in mods/<id>/editor_models/victory/ (as custom fatalities / specials), so the
            # victory can be made again without the user's original file (Jan 1 2027: a rerun failed, file gone)
            kept = ent.get("kept", {})
            given = {k: getattr(a, k, None) for k in ("anim", "loop_file")}
            for k in given:
                if given[k]:
                    src = CF.find_source(a.game, a.mod, given[k], kept.get(k))
                    if not src:
                        raise SystemExit("the animation file is gone: %s" % given[k])
                    setattr(a, k, src)
            out = apply(a, ent, log)
            out["settings"] = {k: (os.path.abspath(v) if k in ("anim", "loop_file", "builtin") and v else v)
                               for k, v in vars(a).items() if k not in ("game", "mod", "remove")}
            out["kept"] = {}
            import shutil
            for k in given:
                v = getattr(a, k, None)
                if v:
                    rel = os.path.join(CF.KEEP_DIR, "victory", os.path.basename(v))
                    dst = os.path.join(mdir, rel)
                    if os.path.abspath(v) != os.path.abspath(dst):
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        shutil.copyfile(v, dst)
                    out["kept"][k] = rel
                    if given[k] and os.path.exists(given[k]):
                        out["settings"][k] = os.path.abspath(given[k])     # remember the user's own file
                    elif ent.get("settings", {}).get(k):
                        out["settings"][k] = ent["settings"][k]
            json.dump(out, open(jpath, "w"), indent=1)
        log("done: %s" % mdir)
    finally:
        CF.print = old_print


def parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game")
    ap.add_argument("mod")
    ap.add_argument("anim", nargs="?")
    ap.add_argument("--clip", default="0")
    ap.add_argument("--loop")
    ap.add_argument("--loop-file", dest="loop_file")
    ap.add_argument("--skin", default="0")
    ap.add_argument("--names", default="auto", choices=("auto", "humanoid", "japanese", "words", "mixamo"))
    ap.add_argument("--float", default="auto", choices=("yes", "no", "auto"))
    ap.add_argument("--sound", action="append")
    ap.add_argument("--shot", action="append")
    ap.add_argument("--builtin")
    ap.add_argument("--remove", action="store_true")
    return ap


def main():
    a = parser().parse_args()
    if not a.remove and not a.anim and not a.builtin:
        raise SystemExit("give the glTF file (or --builtin / --remove)")
    run(a)


if __name__ == "__main__":
    main()
