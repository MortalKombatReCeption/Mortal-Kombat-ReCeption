#!/usr/bin/env python3
"""Model tab helpers of the character editor: any fighter's body (+ animations) out to Blender, your own model
into an editor fighter, own animations (roster.ini `anim =`) and custom fatalities from glTF clips.

  model_tools.py export <game> <fighter name> <out.glb> [--anim all|<name>]...
  model_tools.py replace <game> <mod id> <model.glb|.obj> [main|alt|both]   (alt makes the costume if needed)
  model_tools.py rmalt <game> <mod id>        remove an alternate costume the editor made
  model_tools.py reset <game> <mod id>
  model_tools.py clips <file.glb|.gltf>
  model_tools.py prop <game> <mod id> <n> <model.glb|.obj> [axis z] [length m, 0 = keep]   own fatality prop EDPROP<n>

Replacing the model:
  * a .glb exported here (joints named bone_<id>, the game's own skeleton) is rebuilt into the pack as it is
    (gltf_io.build_ssf: the skeleton is kept, so the fighter's animations fit as before);
  * anything else (OBJ, a skinned glb with its own skeleton ...) is auto-rigged onto the fighter's skeleton
    (autorig.py; a skinned glb keeps its own weights where joint names can be matched).
  Only the body sections (top chunks 0 and 1) change; styles, moves and sounds stay. The first replacement keeps
  the original body in mods/<id>/editor_models/<pack>.before; reset puts those sections back.
"""
import json
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf")]
import fighters     # noqa: E402

BODY_CHUNKS = (0, 1)


def gltf_info(path):
    """{"clips": [names], "skins": [names], "game_rig": bool} of a glTF file"""
    from gltf_io import read_glb, source_fps
    doc, b = read_glb(path)
    nodes = doc.get("nodes", [])
    skins = doc.get("skins", [])
    joints = [nodes[j].get("name", "") for s in skins for j in s.get("joints", [])]
    game = sum(1 for n in joints if n.lower().split(":")[-1].startswith("bone_")) > 10
    return {"clips": [a.get("name") or "clip %d" % i for i, a in enumerate(doc.get("animations", []))],
            "skins": [s.get("name") or "skin %d" % i for i, s in enumerate(skins)],
            "game_rig": game, "fps": source_fps(doc, b)}


def export_glb(f, out, anims=None, log=print):
    """f = fighters.Fighter; anims None / "all" / [animation names] (glTF animations at 60 frames a second)"""
    import gltf_io
    import mkd_anim
    import mkd_geo
    data = open(f.path, "rb").read()
    body = mkd_geo.Body(data)
    sel = []
    if anims:
        for s_, i_, an in mkd_anim.anims_in(data):
            if anims == "all" or an.name in anims:
                nm = an.name.replace(".mka", "")
                if any(n == nm for n, _ in sel):
                    nm += "_%d_%d" % (s_, i_)
                sel.append((nm, an))
    gltf_io.export_body(body, out, os.path.basename(f.path), anims=sel, bones_table=mkd_anim.bones_table(data))
    log("wrote %s: %d vertices, %d bones, %d textures, %d animations"
        % (out, body.geo.nv, len(body.nodes), len(body.textures), len(sel)))
    return out


def packs(game, mod):
    """[(costume, path)] of an editor fighter's packs"""
    rp = os.path.join(fighters.mod_path(game, mod), "roster.ini")
    out = []
    for l in open(rp).read().split("\n"):
        k = l.split("=")[0].strip()
        if k in ("file", "alt_file"):
            out.append(("main" if k == "file" else "alt", os.path.join(fighters.mod_path(game, mod), "files", l.split("=", 1)[1].strip())))
    return out


def _editor_json(game, mod):
    p = os.path.join(fighters.mod_path(game, mod), "editor.json")
    return p, (json.load(open(p)) if os.path.exists(p) else {})


def _body_chunks(d):
    import ces
    tc = ces.top_chunks(d)
    return {i: tc[i][1] for i in BODY_CHUNKS if i < len(tc)}


def add_alt_costume(game, mod, log=print):
    """give an editor fighter without an alternate costume one: a copy of the main pack (art/<stem>_alt.ssf,
    `alt_file` + `alt_pack` in roster.ini). Later edits in the other tabs go into both packs."""
    from fighter_mod import Roster
    mdir = fighters.mod_path(game, mod)
    r = Roster(os.path.join(mdir, "roster.ini"))
    if r.get("alt_file"):
        return False
    main = fighters.find_ci(os.path.join(mdir, "files"), r.get("file"))
    stem = os.path.splitext(os.path.basename(main))[0]
    rel = os.path.dirname(r.get("file")).replace("\\", "/")
    alt_rel = (rel + "/" if rel else "") + stem + "_alt.ssf"
    shutil.copyfile(main, os.path.join(os.path.dirname(main), stem + "_alt.ssf"))
    lines = []
    for k, v in r.lines:
        lines.append((k, v))
        if k == "file":
            lines.append(("alt_file", alt_rel))
        if k == "pack":
            lines.append(("alt_pack", v))
    r.lines = lines
    r.save()
    jp, info = _editor_json(game, mod)
    info["alt_made"] = True
    json.dump(info, open(jp, "w"), indent=1)
    log("made an alternate costume: %s (a copy of the main costume)" % alt_rel)
    return True


def remove_alt_costume(game, mod, log=print):
    """undo add_alt_costume (only a costume the editor made)"""
    from fighter_mod import Roster
    mdir = fighters.mod_path(game, mod)
    jp, info = _editor_json(game, mod)
    if not info.get("alt_made"):
        raise SystemExit("this fighter's alternate costume was not made by the editor")
    r = Roster(os.path.join(mdir, "roster.ini"))
    p = fighters.find_ci(os.path.join(mdir, "files"), r.get("alt_file")) if r.get("alt_file") else None
    if p and os.path.exists(p):
        bdir = os.path.join(mdir, "editor_models")
        os.makedirs(bdir, exist_ok=True)
        shutil.move(p, os.path.join(bdir, os.path.basename(p) + ".removed"))
        keep = os.path.join(bdir, os.path.basename(p) + ".before")
        if os.path.exists(keep):
            os.remove(keep)
    r.remove("alt_file")
    r.remove("alt_pack")
    r.save()
    info.pop("alt_made", None)
    m = info.setdefault("models", {})
    if "model" in info and not m:            # older editor.json: take the costumes from the last replace
        m.update({c: info["model"].get("file") for c in info["model"].get("costumes", [])})
    m.pop("alt", None)
    if not m:
        info.pop("model", None)
    json.dump(info, open(jp, "w"), indent=1)
    log("alternate costume removed (the alternate costume button picks the main body again)")
    return True


def in_game_folder(game, path):
    """a file path saved on another machine (a game folder shared between two systems has a different path on
    each): the same file under this game folder, found by the longest tail of the path that exists there"""
    if not path or os.path.exists(path):
        return path
    parts = [x for x in path.replace("\\", "/").split("/") if x]
    for i in range(len(parts)):
        q = os.path.join(game, *parts[i:])
        if os.path.exists(q):
            return q
    return path


def replace_model(game, mod, model, costumes=("main", "alt"), log=print, character=1):
    """character = 1 / 2 on a two-character (sidekick) fighter: which of the two the new model is; the other one
    keeps its own model and both are built into one body again (sidekick.rebuild_body)"""
    import mkd_model
    mdir = fighters.mod_path(game, mod)
    jp0, info0 = _editor_json(game, mod)
    sk = info0.get("sidekick")
    if sk and sk.get("first") and sk.get("second"):
        import sidekick
        sk["first"], sk["second"] = in_game_folder(game, sk["first"]), in_game_folder(game, sk["second"])
        first, second = (model, sk["second"]) if character == 1 else (sk["first"], model)
        for q in (first, second):
            if not os.path.exists(q):
                raise SystemExit("the other character's model is gone: %s (pick it again with Second character... "
                                 "in the Model tab)" % q)
        done = sidekick.rebuild_body(game, mod, first, second, costumes, log=log)
        sk["first" if character == 1 else "second"] = os.path.abspath(model)
        info0["sidekick"] = sk
        if character == 1:
            for c in done:
                info0.setdefault("models", {})[c] = os.path.abspath(model)
        json.dump(info0, open(jp0, "w"), indent=1)
        log("%s character: %s" % ("first" if character == 1 else "second", os.path.basename(model)))
        return done
    if "alt" in costumes:
        add_alt_costume(game, mod, log=log)
    bdir = os.path.join(mdir, "editor_models")
    os.makedirs(bdir, exist_ok=True)
    own = model.lower().endswith((".glb", ".gltf")) and gltf_info(model)["game_rig"]
    done = []
    for cos, p in packs(game, mod):
        if cos not in costumes:
            continue
        keep = os.path.join(bdir, os.path.basename(p) + ".before")
        if not os.path.exists(keep):
            shutil.copyfile(p, keep)
        tmp = p + ".model.ssf"
        if own:
            import gltf_io
            gltf_io.build_ssf(p, model, tmp, log=log)
        else:
            import autorig
            autorig.build(model, p, tmp, log=log)
        # only the body sections are taken from the result: everything else stays as the pack has it now
        new = _body_chunks(open(tmp, "rb").read())
        d = open(p, "rb").read()
        open(p, "wb").write(mkd_model.rebuild_ssf(d, new))
        os.remove(tmp)
        done.append(cos)
        log("%s costume: body from %s (%s)" % (cos, os.path.basename(model), "its own game skeleton" if own else "auto-rigged"))
    jp, info = _editor_json(game, mod)
    info["model"] = {"file": os.path.abspath(model), "costumes": done, "own_rig": bool(own)}
    for c in done:
        info.setdefault("models", {})[c] = os.path.abspath(model)
    json.dump(info, open(jp, "w"), indent=1)
    return done


def reset_model(game, mod, log=print, costumes=("main", "alt")):
    import mkd_model
    mdir = fighters.mod_path(game, mod)
    n = 0
    for cos, p in packs(game, mod):
        if cos not in costumes:
            continue
        keep = os.path.join(mdir, "editor_models", os.path.basename(p) + ".before")
        if os.path.exists(keep):
            old = _body_chunks(open(keep, "rb").read())
            out = mkd_model.rebuild_ssf(open(p, "rb").read(), old)
            open(p, "wb").write(out)
            n += 1
            log("%s costume: original body back" % cos)
    jp, info = _editor_json(game, mod)
    m = info.setdefault("models", {})
    if "model" in info and not m:
        m.update({c: info["model"].get("file") for c in info["model"].get("costumes", [])})
    for c in costumes:
        m.pop(c, None)
    if not m:
        info.pop("model", None)
        info.pop("models", None)
    json.dump(info, open(jp, "w"), indent=1)
    if not n:
        log("this fighter's body was never replaced here")
    return n


def model_info(game, mod):
    return _editor_json(game, mod)[1].get("model")


def costume_info(game, mod):
    """-> {"main"/"alt": model file} of replaced bodies, alt_made, has_alt"""
    info = _editor_json(game, mod)[1]
    m = dict(info.get("models") or {})
    if "models" not in info and info.get("model"):       # editor.json from before per-costume models
        for c in info["model"].get("costumes", []):
            m[c] = info["model"].get("file")
    return {"models": m, "alt_made": bool(info.get("alt_made")), "has_alt": any(c == "alt" for c, _ in packs(game, mod))}


# ------------------------------------------------------------------ own animations
def own_anims(game, mod):
    """[(anim id, file path, style or None, Anim or None)]"""
    import anim_to_mka
    import mkd_anim
    out = []
    for aid, rel, st in anim_to_mka.installed(game, mod):
        p = os.path.join(fighters.mod_path(game, mod), rel)
        try:
            an = mkd_anim.Anim(open(p, "rb").read())
        except Exception:
            an = None
        out.append((aid, p, st, an))
    return out


def _place_from_code(d, op, func=None):
    """the victim distance of a custom grab / fatality, read back from its script (native 52 op 0xF3 0 <f32> /
    0xF2 <f32>); 1.0 when not found"""
    import add_special
    try:
        k, m = add_special.main_module(d)
    except BaseException:
        return 1.0
    w = struct.unpack("<%dI" % (len(m.code) // 4), bytes(m.code[:len(m.code) // 4 * 4]))
    lo, hi = 0, len(w) - 4
    fi = next((i for i, q in enumerate(m.funcs) if func and m.name(q[0]) == func), None)
    if fi is not None:              # only that function's code (up to its end word 0)
        lo = m.funcs[fi][1]
        hi = lo
        while hi < len(w) - 4 and w[hi] != 0:
            hi += 2 + (w[hi + 1] & 0xFFFF)
    for i in range(lo, hi):
        if w[i] == 52 and w[i + 2] == op:
            v = w[i + 4] if op == 0xF3 else w[i + 3]
            f = struct.unpack("<f", struct.pack("<I", v))[0]
            if 0.2 < f < 5.0:
                return f
    return 1.0


def built_anims(game, f, kind, key=None):
    """the animations of an installed custom grab / fatality, read from the fighter's pack, for the preview:
    (fighter's Anim, (opponent's Anim, metres in front) or None), or None"""
    import add_special
    import ces
    import mkd_anim
    d = open(f.path, "rb").read()
    tops = ces.top_chunks(d)

    def item(si, ii):
        n = ces.nested_items(tops[si][1]) if 0 <= si < len(tops) and tops[si][1][:4] == b" CES" else None
        if n and ii < len(n[1]) and n[1][ii][2][:4] == b"MKA\x03":
            return mkd_anim.Anim(n[1][ii][2], "%s %d" % (kind, ii))
        return None
    if kind == "grab":
        g = grab_info(game, f.mod) or {}
        pk = next(iter(g.get("packs", {}).values()), None)
        if not pk or not pk.get("slots"):
            return None
        k, m = add_special.main_module(d)
        ak = add_special.main_anims(d, k)
        a, v = item(ak, pk["slots"][0]), item(ak, pk["slots"][1])
        return (a, (v, _place_from_code(d, 0xF3, pk.get("name"))) if v else None) if a else None
    if kind == "special":           # key = the move's name (custom_specials.json)
        e = next((x for k_, x in specials_info(game, f.mod).items() if (x.get("name") or k_) == key or k_ == key), {})
        pk = next(iter(e.get("packs", {}).values()), None)
        if not pk or not pk.get("slots"):
            return None
        k, m = add_special.main_module(d)
        ak = add_special.main_anims(d, k)
        a = item(ak, pk["slots"][0])
        v = item(ak, pk["slots"][1]) if len(pk["slots"]) > 1 else None
        gname = m.name(m.funcs[pk["grab"] - 1][0]) if pk.get("grab") and pk["grab"] <= len(m.funcs) else None
        return (a, (v, _place_from_code(d, 0xF3, gname)) if v else None) if a else None
    e = fatalities(game, f.mod).get(str(key)) or {}
    names = [n.lower() for n, t in (f.sections or [])]
    named = names.index(e["sec"].lower()) if e.get("sec") and e["sec"].lower() in names else None
    if named is None and not e.get("frames"):   # records from before "sec" was kept: a fat_anims_ section of ours
        used = [str(x.get("sec", "")).lower() for kk, x in fatalities(game, f.mod).items() if str(kk) != str(key)]
        named = next((i for i, n in enumerate(names) if n.startswith("fat_anims_") and n not in used
                      and n != "fat_anims_spinerip.sec" and item(i, 1)), None)
    for si in ([named] if named is not None else []) + list(range(len(tops))):
        a = item(si, 1)             # by name, else the section whose slot 1 has the fatality's length
        if a and (si == named or a.frames == e.get("frames")):
            v = item(si, 2) if e.get("paired") else None
            n = ces.nested_items(tops[si][1])          # prop / limb clips the effect rows play (slots 3..11)
            a.fat_records = {k: n[1][k][2] for k in range(3, min(12, len(n[1]))) if n[1][k][2][:4] == b"MKA\x03"}
            fn = (e.get("name") or "") + "_fatality" if e.get("name") else None
            return a, ((v, _place_from_code(d, 0xF2, fn)) if v else None)
    return None


def add_anim(game, mod, f, anim_id, style, src, clip="0", skin="0", log=print):
    """retarget a glTF clip onto the fighter (its main pack's skeleton) and install it as roster `anim =`"""
    import anim_to_mka
    adir = os.path.join(fighters.mod_path(game, mod), "anims")
    os.makedirs(adir, exist_ok=True)
    nm = "".join(c if c.isalnum() else "_" for c in str(clip))[:24] or "clip"
    out = os.path.join(adir, "%d%s_%s.mka" % (anim_id, "s%d" % style if style else "", nm))
    art = os.path.join(game, "orig", "mkd", "art")
    anim_to_mka.convert(src, f.path, out, str(clip), str(skin), "auto", art, log=log)
    anim_to_mka.install(game, mod, anim_id, out, log=log, style=style)
    return out


def remove_anim(game, mod, anim_id, style=None, log=print):
    import anim_to_mka
    anim_to_mka.remove(game, mod, anim_id, style, log=log)


# ------------------------------------------------------------------ custom fatalities
def fatalities(game, mod):
    p = os.path.join(fighters.mod_path(game, mod), "custom_fatalities.json")
    return json.load(open(p)) if os.path.exists(p) else {}


def set_fatality(game, mod, slot, src, clip="0", skin="0", paired=None, button=None, inputs=None,
                 music=None, name=None, gore=None, camera_anim=None, log=print):
    """gore = None, or custom_fatality's --gore text, e.g. "floor:head" (the head pops off as the opponent hits the
    floor, two-person clips only) or "120:head" (at clip frame 120)"""
    import argparse
    import custom_fatality as CF
    gore = scene_prop_rows(game, mod, src, gore, log=log)
    a = argparse.Namespace(game=game, mod=mod, anim=src, name=name, slot=int(slot), button=button, input=inputs,
                           victim="scorpion.ssf:HK_neckbreak_1@55", victim_end=30, music=music, clip=str(clip),
                           camera=None, skin=str(skin), names="auto", paired=paired, distance=None, remove=False,
                           gore=gore, camera_anim=camera_anim)
    CF.run(a, log=log)


def remove_fatality(game, mod, slot, log=print):
    import argparse
    import custom_fatality as CF
    CF.run(argparse.Namespace(game=game, mod=mod, anim=None, slot=int(slot), remove=True), log=log)


def fat_props(game, mod):
    """{n: {file, axis, length}} = own fatality props EDPROP<n> (custom fatality effects prop:<n>...)"""
    return {int(k): v for k, v in _editor_json(game, mod)[1].get("fat_props", {}).items()}


def scene_prop_rows(game, mod, src, gore, log=print):
    """Props inside the fatality's own Blender scene: a glTF that holds the two fighters (skins) and also animated
    objects without a skeleton (the user's arcade cabinet that drops onto the opponent) gets those objects as an own
    prop with joints (add_fat_prop, the same file) and one effect row per clip that moves them, at frame 0 and
    without me / them, so they play exactly where and when they do in the scene. A prop already built from this
    file is reused; rows the user already has for it are kept as they are."""
    import prop_rig
    import fatality_fx
    if not str(src).lower().endswith((".glb", ".gltf")):
        return gore
    try:
        d, _ = prop_rig.read_glb(src)
    except Exception:
        return gore
    objs = prop_rig.scene_props(d)
    if not objs:
        return gore
    nodes = d["nodes"]
    par = {c: i for i, nd in enumerate(nodes) for c in nd.get("children", [])}
    chain = set()
    for o in objs:
        q = o
        while q is not None:
            chain.add(q)
            q = par.get(q)
    clips = [an.get("name", "clip%d" % k) for k, an in enumerate(d.get("animations") or [])
             if any(c["target"].get("node") in chain for c in an.get("channels", []))]
    if not clips:
        return gore
    jp, j = _editor_json(game, mod)
    props = j.get("fat_props", {})
    key = os.path.abspath(src)
    n = next((int(k) for k, e in props.items() if e.get("scene_of") == key), None)
    if n is None:      # the same scene from its kept copy (editor_models/fatality<n>/) or another computer's path
        n = next((int(k) for k, e in props.items() if e.get("scene_of") and
                  os.path.basename(e["scene_of"].replace("\\", "/")) == os.path.basename(key)), None)
    if n is None:
        free = [k for k in range(fatality_fx.PROP_MAX) if str(k) not in props]
        if not free:
            log("the scene's props were left out: all %d own props are in use" % fatality_fx.PROP_MAX)
            return gore
        n = free[0]
    rows = [r for r in (gore or "").split(";") if r.strip()]
    if not any(r.split(":", 2)[1:2] == ["propanim"] and r.split(":", 2)[2].split(",")[0].strip() == str(n)
               for r in rows if r.count(":") >= 2):
        rows += ["0:propanim:%d,%s" % (n, c) for c in clips]
    names = ", ".join(nodes[o].get("name", "?") for o in objs)
    log("props from the scene: %s -> own prop %d, clips %s" % (names, n, ", ".join(clips)))
    add_fat_prop(game, mod, n, src, log=log)
    jp, j = _editor_json(game, mod)
    j["fat_props"][str(n)]["scene_of"] = key
    json.dump(j, open(jp, "w"), indent=1)
    return ";".join(rows)


def add_fat_prop(game, mod, n, model, axis="z", length=0.0, log=print):
    """own model -> sh_ model EDPROP<n> in every costume pack of the fighter (prop_model.build; replaces an older
    EDPROP<n>). The model's origin is where it sits on the bone; length 0 = keep its size. A glTF with an armature
    becomes a prop with joints (prop_rig.py) whose clips the fatality can play (effect propanim); it keeps the
    size and place it has in the file (axis / length are not used)."""
    import prop_model
    import fatality_fx
    n = int(n)
    if not 0 <= n < fatality_fx.PROP_MAX:
        raise SystemExit("prop number 0..%d" % (fatality_fx.PROP_MAX - 1))
    mdir = fighters.mod_path(game, mod)
    keep = os.path.join(mdir, "editor_models", "fatprop%d%s" % (n, os.path.splitext(model)[1].lower()))
    os.makedirs(os.path.dirname(keep), exist_ok=True)
    if os.path.abspath(model) != os.path.abspath(keep):
        shutil.copyfile(model, keep)
    import prop_rig
    rigged = keep.lower().endswith((".glb", ".gltf")) and prop_rig.is_rigged(keep)
    for ext in (".glb", ".gltf", ".obj"):          # an older copy with another extension would be found first
        o = os.path.join(mdir, "editor_models", "fatprop%d%s" % (n, ext))
        if o != keep and os.path.exists(o):
            os.remove(o)
    if rigged:
        os.environ.setdefault("MKD_ART", os.path.join(game, "orig", "mkd", "art"))
    rig = None
    for costume, path in packs(game, mod):
        rig = prop_model.build(path, keep, "EDPROP%d" % n, path, axis=axis, length=float(length),
                               texname="edprop%d" % n, log=log)
    jp, j = _editor_json(game, mod)
    ent = {"file": os.path.basename(model), "axis": axis, "length": float(length)}
    if rigged and rig is not None:      # a prop with joints: its own size and place (the clips need the scene's)
        ent.update({"joints": len(rig.nodes), "clips": list(rig.clips)})
    j.setdefault("fat_props", {})[str(n)] = ent
    json.dump(j, open(jp, "w"), indent=1)
    return keep


def preview_clip(game, f, src, clip="0", skin="0", paired=None, log=print):
    """retarget a glTF clip onto Fighter f for the preview (nothing is written): (Anim, partner) where partner =
    (opponent's Anim, metres in front) for a 2-person clip, else None"""
    import add_special
    import custom_fatality as CF
    import mkd_anim
    art = os.path.join(game, "orig", "mkd", "art")
    skel = CF.GltfSkel(src, clip, skin, "auto")
    vskel, place = (CF.paired_skels(skel, src, clip, paired, "auto", f.path) if paired else (None, None))
    tmpl_rec = [b for t, n, b in add_special.sec_items(CF.spinerip_template(art)) if b[:3] == b"MKA"][1]
    old, CF.print = getattr(CF, "print", print), log
    try:
        rec, nf = CF.retarget_clip(skel, f.path, tmpl_rec)
        partner = None
        if vskel is not None:
            vrec, nv = CF.retarget_clip(vskel, f.path, tmpl_rec)
            partner = (mkd_anim.Anim(vrec, "opponent"), place)
    finally:
        CF.print = old
    an = mkd_anim.Anim(rec, str(clip))
    # for the effect preview: the scene mapping (own props with joints) and the opponent's frame (limb clips)
    an.cf_skel, an.cf_vskel, an.cf_src, an.cf_names, an.cf_tmpl = skel, vskel, src, "auto", tmpl_rec
    an.cf_skin = paired if paired else skin
    return an, partner


def grab_info(game, mod):
    """the custom grab's settings (custom_grab.json), or None"""
    p = os.path.join(fighters.mod_path(game, mod), "custom_grab.json")
    return json.load(open(p)) if os.path.exists(p) else None


def set_grab(game, mod, src, clip="0", skin="0", paired=None, damage=0.15, getup="back", log=print):
    import argparse
    import custom_grab
    custom_grab.run(argparse.Namespace(game=game, mod=mod, anim=src, clip=str(clip), skin=str(skin), paired=paired,
                                       names="auto", distance=None, getup=getup, damage=float(damage), remove=False),
                    log=log)


def remove_grab(game, mod, log=print):
    import argparse
    import custom_grab
    custom_grab.run(argparse.Namespace(game=game, mod=mod, anim=None, remove=True), log=log)




def set_throw_name(game, mod, name):
    """the throw's line in the pause-menu move list (first special-move line, input L)"""
    import fighter_mod
    fighter_mod.EditMod(game, mod).set_throw_name(name)


def throw_name(game, mod):
    import fighter_mod
    try:
        return fighter_mod.EditMod(game, mod).throw_name()
    except Exception:
        return None


# ------------------------------------------------------------------ custom special moves (custom_special.py)
def specials_info(game, mod):
    """{key: entry} of the fighter's custom special moves (custom_specials.json)"""
    import custom_special
    return custom_special.specials(game, mod)


def set_special(game, mod, src, name, button, inputs, clip="0", skin="0", paired=None, window=25, damage=0.15,
                getup="back", gore=None, log=print):
    import custom_special
    custom_special.run(custom_special.args_for(game, mod, src, name, button, inputs, clip, skin, paired, window,
                                               None, getup, damage, gore=gore), log=log)


def remove_special(game, mod, name, log=print):
    import custom_special
    custom_special.run(custom_special.args_for(game, mod, None, name, "x", "", remove=True), log=log)

# ------------------------------------------------------------------ custom victory pose (victory_maker.py)
VICTORY_SHOTS = {"close": "1.57,1.7,1,-1.57,-0.05,28,500", "side": "1.57,4.3,1,-1.57,-0.05,25,350"}


def victory_info(game, mod):
    import victory_maker
    return victory_maker.info(game, mod)


def set_victory(game, mod, src, clip="0", skin="0", loop=None, floating="auto", sounds=(), shots=(), log=print):
    """sounds: ["<frame>:voice|group|id:<n>"], shots: ["<frame>:<7 numbers>"] (VICTORY_SHOTS)"""
    import victory_maker as VM
    args = [game, mod, src, "--clip=%s" % clip, "--skin=%s" % skin, "--float=%s" % floating]
    if loop not in (None, ""):
        args.append("--loop=%s" % loop)
    args += ["--sound=%s" % x for x in sounds] + ["--shot=%s" % x for x in shots]
    VM.run(VM.parser().parse_args(args), log=log)


def set_victory_builtin(game, mod, donor_ssf, floating="auto", sounds=(), shots=(), log=print):
    """another fighter's own victory animations (victory_maker --builtin) as this fighter's victory pose"""
    import victory_maker as VM
    args = [game, mod, "--builtin=%s" % donor_ssf, "--float=%s" % floating]
    args += ["--sound=%s" % x for x in sounds] + ["--shot=%s" % x for x in shots]
    VM.run(VM.parser().parse_args(args), log=log)


def remove_victory(game, mod, log=print):
    import victory_maker as VM
    VM.run(VM.parser().parse_args([game, mod, "--remove"]), log=log)


def victory_anims(game, f):
    """(first clip's Anim, None) of an installed custom victory, for the preview, or None"""
    import add_special
    import ces
    import mkd_anim
    e = victory_info(game, f.mod) or {}
    pk = e.get("packs", {}).get(os.path.relpath(f.path, os.path.join(fighters.mod_path(game, f.mod), "files"))) \
        or next(iter(e.get("packs", {}).values()), None)
    if not pk or not pk.get("slots"):
        return None
    d = open(f.path, "rb").read()
    k, m = add_special.main_module(d)
    ak = add_special.main_anims(d, k)
    b = ces.nested_items(ces.top_chunks(d)[ak][1])[1][pk["slots"][0]][2]
    return (mkd_anim.Anim(b, "victory"), None) if b[:4] == b"MKA\x03" else None

def main(a):
    if len(a) >= 4 and a[0] == "export":
        want = [a[i + 1] for i in range(len(a) - 1) if a[i] == "--anim"]
        f = next((x for x in fighters.scan(a[1]) if x.name.lower() == a[2].lower()), None)
        if not f:
            raise SystemExit("no fighter %r" % a[2])
        export_glb(f, a[3], "all" if "all" in want else want or None)
    elif len(a) >= 4 and a[0] == "replace":
        c = a[4] if len(a) > 4 else "both"
        replace_model(a[1], a[2], a[3], [x for x, _ in packs(a[1], a[2])] if c == "both" else (c,))
    elif len(a) >= 3 and a[0] == "rmalt":
        remove_alt_costume(a[1], a[2])
    elif len(a) >= 3 and a[0] == "reset":
        reset_model(a[1], a[2])
    elif len(a) >= 5 and a[0] == "prop":
        add_fat_prop(a[1], a[2], a[3], a[4], a[5] if len(a) > 5 else "z", float(a[6]) if len(a) > 6 else 0.0)
    elif len(a) >= 2 and a[0] == "clips":
        print(json.dumps(gltf_info(a[1]), indent=1))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
