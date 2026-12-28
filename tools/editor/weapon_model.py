#!/usr/bin/env python3
"""Put your own weapon model (OBJ / glb) into a fighter pack as its WEAPON (the model a weapon style
holds in the hand, named by the style's *_weapon_desc).

    weapon_model.py <fighter.ssf> <model.obj|.glb> <out.ssf> [--length 0.86] [--axis -z] [--name WEAPON]
                    [--game <dir>]

The model's grip must be at its origin; --axis is the direction the blade points in the model (x, y, z,
-x, -y, -z), --length scales it to that many metres (0 = keep the size). In game the weapon's own bone
points along +z with the grip at 0 (Quan Chi's broadsword: 0 .. 1.12 m).

Geometry is written in Midway's one-bone stride-86 layout, using Quan Chi's disc broadsword
(art/mkda_quanchi.ssf, sh_ WEAPON) as the template. The picture goes INTO the pack's existing weapon
texture item under that item's internal name (the game does not bind a weapon texture added under a new
name), and the item keeps the pack's own header words (its range of type-3 texture items).
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf", "gc")]
import ces            # noqa: E402
import add_special    # noqa: E402
import mkd_geo        # noqa: E402
import mkd_model      # noqa: E402

AXES = {"x": (0, 1), "-x": (0, -1), "y": (1, 1), "-y": (1, -1), "z": (2, 1), "-z": (2, -1)}


def _template(game):
    p = os.path.join(game, "orig", "mkd", "art", "mkda_quanchi.ssf")
    d = open(p, "rb").read()
    items = add_special.sec_items(ces.top_chunks(d)[2][1])
    wi = [i for i, (t, n, b) in enumerate(items) if t == 4 and n == "WEAPON"][0]
    return mkd_geo.Body(d, 2, wi)


def _orient(model, axis, length, log):
    """turn so the blade points along +z (grip stays at 0), scale to `length` metres"""
    ai, sgn = AXES[axis]
    # rotation taking the model's axis to +z (a proper rotation, so the faces keep their winding)
    def rot(v):
        x, y, z = v
        if ai == 2:
            return (x, y, z) if sgn > 0 else (-x, y, -z)
        if ai == 0:
            return (-z, y, x) if sgn > 0 else (z, y, -x)
        return (x, -z, y) if sgn > 0 else (x, z, -y)
    pos = [rot(p) for p in model.pos]
    nrm = [rot(n) for n in model.nrm]
    zmax = max(p[2] for p in pos)
    zmin = min(p[2] for p in pos)
    s = length / (zmax - min(zmin, 0.0)) if length > 0 else 1.0
    pos = [(x * s, y * s, z * s) for x, y, z in pos]
    log("weapon: %d vertices, %d triangles, %.3f .. %.3f m along the blade (scale %.5f)"
        % (len(pos), len(model.tris), zmin * s, zmax * s, s))
    return pos, nrm


def make_items(game, model_path, old, tex_item, tex_name, length=0.86, axis="z", log=print):
    """(model item, texture item or None): the model as a one-bone stride-86 weapon in place of item `old`
    (its first two words, the texture range, kept), its picture written into `tex_item` under `tex_name`"""
    import autorig
    import gc_tex
    from PIL import Image
    model = autorig.load_model(model_path)
    pos, nrm = _orient(model, axis, length, log)
    body = _template(game)
    g = body.geo
    g.pos, g.nrm, g.uv = pos, nrm, [model.uv]
    if hasattr(g, "uv0"):
        g.uv0 = model.uv
    g.bidx = [(0, 0, 0, 0)] * len(pos)
    g.bw = [(1.0, 0.0, 0.0, 0.0)] * len(pos)
    g.mats = [dict(body.materials[0], tex=tex_name)]
    g.keep_materials = False
    g.meshes = [(0, [a, b, c]) for a, b, c, mat in model.tris]
    g.nv = len(pos)
    new, info = mkd_model.build_item(body.item, body.item, src={"geos": [g]}, src_fw=dict(body.bind_world()), log=log)
    new = old[:8] + new[8:]                       # the pack's own texture range words
    pics = list(model.textures.values())
    tex = None
    if pics and tex_item is not None:
        im = pics[0].convert("RGBA")
        w = 1 << max(3, min(8, round(math.log2(im.size[0]))))
        h = 1 << max(3, min(8, round(math.log2(im.size[1]))))
        im = im.resize((w, h), Image.LANCZOS)
        px = [[im.getpixel((x, y)) for x in range(w)] for y in range(h)]
        tex = gc_tex.to_xbox_item(tex_name, w, h, px, tex_item)
    return new, tex


def build(fighter_ssf, model_path, out_path, length=0.86, axis="z", name="WEAPON", game=None, log=print):
    game = game or os.path.normpath(os.path.join(HERE, "..", ".."))
    d = open(fighter_ssf, "rb").read()
    T = ces.top_chunks(d)
    sh = T[2][1]
    items = add_special.sec_items(sh)
    try:
        wi = [i for i, (t, n, b) in enumerate(items) if t == 4 and n == name][0]
    except IndexError:
        raise SystemExit("%s has no %s model in its sh_ section" % (fighter_ssf, name))
    old = items[wi][2]
    tex_name = [m["tex"] for m in mkd_model.Template(old).mats if m["tex"]][0]
    ti = [i for i, (t, n, b) in enumerate(items) if t == 3 and ces.name_of(b) == tex_name][0]
    new, tex = make_items(game, model_path, old, items[ti][2], tex_name, length, axis, log)
    rep = {wi: new}
    if tex is not None:
        rep[ti] = tex
        log("texture -> %s (internal name %s)" % (items[ti][1], tex_name))
    sec = mkd_model.rebuild_section(sh, rep)
    open(out_path, "wb").write(mkd_model.rebuild_ssf(d, {2: sec}))
    log("wrote %s" % out_path)


def main(a):
    opts = {"--length": "0.86", "--axis": "z", "--name": "WEAPON", "--game": None}
    pos = []
    i = 0
    while i < len(a):
        if a[i] in opts:
            opts[a[i]] = a[i + 1]
            i += 2
        else:
            pos.append(a[i])
            i += 1
    if len(pos) != 3:
        raise SystemExit(__doc__)
    build(pos[0], pos[1], pos[2], float(opts["--length"]), opts["--axis"], opts["--name"], opts["--game"])


if __name__ == "__main__":
    main(sys.argv[1:])
