#!/usr/bin/env python3
"""Sidekick fighters: two characters in one fighter, like Deception's Noob-Smoke (docs/TAG_FIGHTERS.md).

The game keeps both characters in ONE body model on one skeleton: materials of the second character carry
MK material id bit 0x400, and the game shows one half on the fighter and the other half on its "sidekick"
object (made at fight load when player data word 0 has bit 1). The style button swaps them: each style
belongs to one character (roster `partner_styles` = the second one's style numbers, default 2), and
changing onto the other character's style trades the bodies (recomp rs_next_style -> FUN_0016AF50). The second character has its own special moves,
fatalities (records 4-6 of the fatality table) and hara-kiri: roster `partner_special` / `partner_fatality`
/ `partner_harakiri` lines, `sidekick = 2`, handled by the recomp (roster.inc.c rs_partner_active).

  sidekick.py make <game> <mod id> <first model> <second model> [second character's styles, e.g. 2 or 23]
  sidekick.py remove <game> <mod id>
  sidekick.py rig <first model> <second model> <template.ssf> <out.glb|out.ssf>

Both models (OBJ / glTF) are auto-rigged onto the fighter's skeleton (autorig.py); the second one is then
moved onto the first one's joints (linear blend skinning from its own fit to the first's), because both
share one skeleton and one set of animations.
"""
import json
import math
import os
import shutil
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf", "gc")]
import fighters        # noqa: E402
import fighter_mod     # noqa: E402

# script words (code, argc | line << 16, args...): n1539 = current object, FF01(0, 2) = patch the next
# instruction's first argument with it, n1699(obj, 1) = show the first character's half (Noob-Smoke's
# startup_noobsmoke / reload start the same way)
SHOW_FIRST = [1539, 0, 0xFF000001, 2, 0, 2, 1699, 2, 0xBABABABA, 1]
# the swap move: n1543 = current fighter, FF01, n716(fighter) = swap, the other one 3 m from the opponent
SWAP = [1543, 0, 0xFF000001, 2, 0, 2, 716, 1, 0xBABABABA, 0]
EMPTY = [0]


class SidekickError(Exception):
    pass


# ----------------------------------------------------------------------------- model
def _local(p, R, P):
    d = (p[0] - P[0], p[1] - P[1], p[2] - P[2])
    return tuple(sum(d[k] * R[3 * j + k] for k in range(3)) for j in range(3))


def _world(q, R, P):
    return tuple(q[0] * R[j] + q[1] * R[3 + j] + q[2] * R[6 + j] + P[j] for j in range(3))


def _onto(model, weights, fit_from, fit_to):
    """move a rigged model from its own fitted skeleton onto another fitted skeleton (same nodes)"""
    pos, nrm = [], []
    zero = (0.0, 0.0, 0.0)
    for i, p in enumerate(model.pos):
        acc, an = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
        tot = 0.0
        for j, w in weights[i]:
            if w <= 0 or j not in fit_from or j not in fit_to:
                continue
            Rf, Pf = fit_from[j]
            Rt, Pt = fit_to[j]
            q = _world(_local(p, Rf, Pf), Rt, Pt)
            n = _world(_local(model.nrm[i], Rf, zero), Rt, zero)
            for k in range(3):
                acc[k] += w * q[k]
                an[k] += w * n[k]
            tot += w
        if tot <= 0:
            pos.append(tuple(p))
            nrm.append(tuple(model.nrm[i]))
            continue
        pos.append(tuple(a / tot for a in acc))
        ln = math.sqrt(sum(a * a for a in an)) or 1.0
        nrm.append(tuple(a / ln for a in an))
    model.pos, model.nrm = pos, nrm


def rig_pair(first, second, template, log=print):
    """-> (template Body, Geo with both characters, rest pose {HAnim id: (R, P)}, textures). The second
    character's materials are marked partner (MK material id | 0x400 when built)."""
    import autorig
    import mkd_geo
    import mkda_rw
    body = mkd_geo.Body(open(template, "rb").read())
    used = {m["tex"] for m in body.materials if m["tex"] and m["tex"] in body.textures and not autorig._is_stump(m["tex"])}
    rigged = []
    for path in (first, second):
        log("rigging %s" % os.path.basename(path))
        m = autorig.load_model(path)
        f = autorig.fit(m, body, False, log)
        if m.skin:
            f = autorig.skin_lengths(m, body, f, log)
        w = autorig.transfer_weights(m, body, f, log=log)
        if m.skin:
            w = autorig.skin_weights(m, body, f, w, log)
        rigged.append((m, f, w))
    (A, fA, wA), (B, fB, wB) = rigged
    _onto(B, wB, fB, fA)
    log("second character moved onto the first one's skeleton (both share one skeleton and its animations)")
    # one model with both: the second one's materials get a "sk:" prefix
    C = autorig.Model()
    n = len(A.pos)
    C.pos, C.nrm, C.uv = list(A.pos) + list(B.pos), list(A.nrm) + list(B.nrm), list(A.uv) + list(B.uv)
    C.tris = list(A.tris) + [(a + n, b + n, c + n, "sk:" + mat) for a, b, c, mat in B.tris]
    C.textures = dict(A.textures)
    C.textures.update({"sk:" + k: v for k, v in B.textures.items()})
    C.src_v = list(range(len(C.pos)))         # atlas_extra copies shared vertices: their weights follow
    wall = list(wA) + list(wB)
    autorig.atlas_extra(C, len(used), log)
    weights = [wall[C.src_v[i]] for i in range(len(C.pos))]
    mat_tex, images = autorig.texture_slots(body, C, None, log)
    fallback = next(m["tex"] for m in body.materials if m["tex"] and not autorig._is_stump(m["tex"]))
    g = mkda_rw.Geo()
    g.pos, g.nrm, g.uv = C.pos, C.nrm, [C.uv]
    g.bidx = [tuple(b for b, w in ws) + (0,) * (4 - len(ws)) for ws in weights]
    g.bw = [tuple(w for b, w in ws) + (0.0,) * (4 - len(ws)) for ws in weights]
    mats, mi_of = [], {}
    for a, b, c, mat in C.tris:
        if mat not in mi_of:
            mi_of[mat] = len(mats)
            mats.append({"tex": mat_tex.get(mat) or fallback, "color": b"\xff\xff\xff\xff", "partner": mat.startswith("sk:")})
    g.mats = mats
    g.meshes = [(mi_of[mat], [a, b, c]) for a, b, c, mat in C.tris]
    g.nv = len(g.pos)
    bind = {body.nodes[i][0] & 0xFFFF: fA[i] for i in fA}
    log("pair: %d + %d vertices, %d materials (%d of the second character)"
        % (n, len(B.pos), len(mats), sum(1 for m in mats if m["partner"])))
    return body, g, bind, images


def build_pair(first, second, template, out, log=print):
    """out .glb = the rigged pair for Blender (second character's materials are named sidekick_...);
    out .ssf = the template fighter file with both characters as its body"""
    import gltf_io
    body, g, bind, images = rig_pair(first, second, template, log)
    glb = out if out.lower().endswith(".glb") else os.path.join(tempfile.mkdtemp(), "pair.glb")
    gltf_io.export_body(body, glb, os.path.basename(template), geo=g, bind=bind, images=images)
    if not out.lower().endswith(".glb"):
        gltf_io.build_ssf(template, glb, out, log=log)
    return glb


# ----------------------------------------------------------------------------- module
def _player_data(m):
    return next(i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_player_data"))


def _fat_desc():
    """type descriptor of a fatality table (Noob-Smoke's): string, func, func, f32, f32, int"""
    return bytes([0, 0, 0, 6, 4, 3, 3, 2, 2, 0, 0, 0])


def module_setup(m, log=print):
    """startups show the first half, sidekick_swap_pfx (looked up by name by the
    game's exit code), the swap function and a 6-record fatality table. Returns the swap function #."""
    import kano_moves
    pdi = _player_data(m)
    pdw = m.procs[pdi][2]
    w0 = struct.unpack_from("<I", m.data, 4 * pdw)[0]
    # No engine sidekick (word 0 bit 1 stays clear, Dec 31): the engine's Noob-Smoke swap used a second body that
    # ran in from off-screen and slid the new character back. The recomp (rs_sk_tick, roster `sidekick =`) shows
    # the character owning the current style on the one body. Packs made before have the bit cleared here.
    if w0 & 2:
        struct.pack_into("<I", m.data, 4 * pdw, w0 & ~2)
        log("player data: engine sidekick off (the recomp swaps the characters on one body)")
    if not m.func_index("sidekick_swap_pfx"):
        kano_moves.hook_startup(m, "sidekick_start", SHOW_FIRST, first=True)
        log("start / reload functions show the first character")
    if not m.func_index("sidekick_swap_pfx"):
        m.add_func("sidekick_swap_pfx", EMPTY)
    fn = m.func_index("sidekick_swap") or m.add_func("sidekick_swap", SWAP)
    # fatality table: records 4-6 = the second character's (recomp points player data +0x84 at them)
    pdw = m.procs[pdi][2]
    fp = struct.unpack_from("<I", m.data, 4 * (pdw + 33))[0]
    if not fp:
        stem = m.name(m.procs[pdi][0])[:-len("_player_data")]
        fp = m.add_proc(stem + "_fat_data_tbl", _fat_desc(), bytes(4 * 6 * 6), 6)
        pdw = m.procs[_player_data(m)][2]
        struct.pack_into("<I", m.data, 4 * (pdw + 33), fp)
        log("fatality table made (6 records, empty)")
    else:
        desc, nf, cnt = m.proc_desc(fp)
        if cnt < 6:
            w = list(struct.unpack_from("<%dI" % (nf * cnt), m.data, 4 * m.procs[fp - 1][2]))
            w += [0] * (nf * (3 - cnt)) if cnt < 3 else []
            w = w[:nf * 3] + w[:nf * 3]           # the second character starts with the first one's
            m.set_proc_words(fp, w, 6)
            log("fatality table: records 4-6 for the second character (copies of 1-3)")
    return fn


def module_undo(m, log=print):
    pdi = _player_data(m)
    pdw = m.procs[pdi][2]
    w0 = struct.unpack_from("<I", m.data, 4 * pdw)[0]
    if w0 & 2:
        struct.pack_into("<I", m.data, 4 * pdw, w0 & ~2)
        log("player data: no sidekick")


def _edit_packs(e, fn_edit, log):
    import mkd_model
    res = None
    for path, secs in ((e.main, e.sections), (e.alt, e.alt_sections)):
        if not path:
            continue
        d = open(path, "rb").read()
        mk, m = fighter_mod.main_module(d, secs, e.module)
        r = fn_edit(m, log)
        res = r if res is None else res
        open(path, "wb").write(mkd_model.rebuild_ssf(d, {mk: m.build()}))
    return res


# ----------------------------------------------------------------------------- fighter
def rebuild_body(game, mod, first, second, costumes=("main", "alt"), log=print):
    """only the pair body of an editor fighter: both models onto the pack's ORIGINAL body (editor_models/<pack>.before,
    saved before the first import). The current pack already holds a pair body (every material twice); rigging
    onto that scrambled the picture slots and half the skin (user report Jan 1 2027: textures broken after
    Replace model on a two-character fighter)."""
    import model_tools
    import mkd_model
    mdir = fighters.mod_path(game, mod)
    bdir = os.path.join(mdir, "editor_models")
    os.makedirs(bdir, exist_ok=True)
    done = []
    for cos, p in model_tools.packs(game, mod):
        if cos not in costumes:
            continue
        keep = os.path.join(bdir, os.path.basename(p) + ".before")
        if not os.path.exists(keep):
            shutil.copyfile(p, keep)
        tmp = p + ".pair.ssf"
        build_pair(first, second, keep, tmp, log)
        new = model_tools._body_chunks(open(tmp, "rb").read())
        d = open(p, "rb").read()
        open(p, "wb").write(mkd_model.rebuild_ssf(d, new))
        os.remove(tmp)
        done.append(cos)
        log("%s costume: both characters built in" % cos)
    return done


def make(game, mod, first, second, styles=None, log=print):
    """give an editor fighter two characters: both models as its body (both costumes); styles = the style
    numbers (1-3) of the second character (default: the ones set before, else 2). Running it again with
    other models rebuilds the body."""
    import model_tools
    import mkd_model
    e = fighter_mod.EditMod(game, mod)
    if not os.path.exists(first) or not os.path.exists(second):
        raise SidekickError("both models are needed (first and second character)")
    rebuild_body(game, mod, first, second, log=log)
    e = fighter_mod.EditMod(game, mod)
    fn = _edit_packs(e, module_setup, log)
    # roster: sidekick = 2 (6-record fatality table), partner_styles; the old swap-move lines go
    e = fighter_mod.EditMod(game, mod)
    if styles is None:
        styles = next((v for k, v in e.roster.lines if k == "partner_styles"), "2")
    styles = "".join(c for c in str(styles) if c in "123") or "2"
    lines = [(k, v) for k, v in e.roster.lines if k not in ("sidekick", "partner_styles")
             and not (k in ("special", "partner_special") and fighter_mod.parse_special(v)["func"] == fn)]
    lines += [("sidekick", "2"), ("partner_styles", " ".join(styles))]
    e.roster.lines = lines
    e.roster.save()
    e._edit_movelist(lambda ml: [x for x in ml if x[1] != "SWAP"])
    jp = os.path.join(e.dir, "editor.json")
    info = json.load(open(jp)) if os.path.exists(jp) else {}
    info["sidekick"] = {"first": os.path.abspath(first), "second": os.path.abspath(second), "swap_func": fn, "styles": styles}
    info.setdefault("models", {})["main"] = os.path.abspath(first)
    json.dump(info, open(jp, "w"), indent=1)
    log("sidekick fighter: style%s %s = the second character (the style button swaps); give it its own moves in the "
        "Moves tab" % ("s" if len(styles) > 1 else "", ", ".join(styles)))
    return fn


def remove(game, mod, log=print):
    """back to one character: the first model alone as the body, no sidekick lines"""
    import model_tools
    e = fighter_mod.EditMod(game, mod)
    info = e.info.get("sidekick")
    if not info and not e.is_sidekick():
        raise SidekickError("this fighter has no second character")
    _edit_packs(e, module_undo, log)
    e = fighter_mod.EditMod(game, mod)
    fn = (info or {}).get("swap_func")
    e.roster.lines = [(k, v) for k, v in e.roster.lines
                      if k not in ("sidekick", "partner_styles") + fighter_mod.PARTNER_KINDS
                      and not (k == "special" and fn and fighter_mod.parse_special(v)["func"] == fn)]
    e.roster.save()
    e._edit_movelist(lambda ml: [x for x in ml if x[1] != "SWAP"])
    first = (info or {}).get("first")
    if first and os.path.exists(first):
        model_tools.replace_model(game, mod, first, costumes=[c for c, p in model_tools.packs(game, mod)], log=log)
    else:
        model_tools.reset_model(game, mod, log=log)
    jp = os.path.join(e.dir, "editor.json")
    if os.path.exists(jp):
        j = json.load(open(jp))
        j.pop("sidekick", None)
        json.dump(j, open(jp, "w"), indent=1)
    log("one character again")


def info(game, mod):
    e = fighter_mod.EditMod(game, mod)
    return e.info.get("sidekick") if e.is_sidekick() else None


def main(a):
    if len(a) >= 5 and a[0] == "make":
        make(a[1], a[2], a[3], a[4], a[5] if len(a) > 5 else None)
    elif len(a) == 3 and a[0] == "remove":
        remove(a[1], a[2])
    elif len(a) == 5 and a[0] == "rig":
        build_pair(a[1], a[2], a[3], a[4])
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
