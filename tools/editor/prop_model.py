#!/usr/bin/env python3
"""Put a model (OBJ / glb) into a fighter pack as an unskinned prop: a projectile model (started by name,
n1230 arg 2), a prop hung on a bone (custom fatalities: EDPROP<n>, src/recomp/fatprops.inc.c), hand_prop.

    prop_model.py <fighter.ssf> <model.obj|.glb> <NAME> <out.ssf> [--axis z] [--length 1.0]
                [--center] [--tex <picture.png>] [--texname <name>] [--arrow-uv]

--axis      direction in the model that becomes the prop's +z (x, y, z, -x, -y, -z)
--length    scale so the model is that many metres along that axis (0 = keep)
--center    move the middle of the model to 0 (else the model's own origin stays)
--tex       picture to use instead of the model's own
--arrow-uv  new UVs: u = along the axis (0 at the tip = +z end), v = across (for a generated picture)

Written like Ermac's PROJECTILE (mkd_model.build_static_item: prelit stride 28, no skin; a lit prop draws
black as a projectile). The picture becomes a new type-3 texture item (internal name = --texname, default
the NAME in lower case) and the model's first/last texture words point at it. Replaces a model of the
same name."""
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf", "gc")]
import ces            # noqa: E402
import add_special    # noqa: E402
import add_prop       # noqa: E402
import mkd_model      # noqa: E402

AXES = {"x": (0, 1), "-x": (0, -1), "y": (1, 1), "-y": (1, -1), "z": (2, 1), "-z": (2, -1)}


class Geo:
    pass


def _rot(axis):
    ai, sgn = AXES[axis]

    def rot(v):
        x, y, z = v
        if ai == 2:
            return (x, y, z) if sgn > 0 else (-x, y, -z)
        if ai == 0:
            return (-z, y, x) if sgn > 0 else (z, y, -x)
        return (x, -z, y) if sgn > 0 else (x, z, -y)
    return rot


def sec_replace(sec, repl):
    """nested section with item i's bytes replaced by repl[i] (same entries and names; every item keeps its offset
    modulo 0x80, as sec_append does)"""
    n = struct.unpack_from("<I", sec, 0x10)[0]
    ents = [list(struct.unpack_from("<4I", sec, 0x1C + 16 * i)) for i in range(n)]
    order = sorted(range(n), key=lambda i: ents[i][1])
    out = bytearray(sec[:ents[order[0]][1]])
    for i in order:
        b = repl.get(i, sec[ents[i][1]:ents[i][1] + ents[i][2]])
        out += mkd_model.padbytes((ents[i][1] - len(out)) % 0x80, len(out))
        ents[i][1], ents[i][2] = len(out), len(b)
        out += b
    out += mkd_model.padbytes((-len(out)) % 0x80, len(out))
    for i, e in enumerate(ents):
        struct.pack_into("<4I", out, 0x1C + 16 * i, *e)
    struct.pack_into("<I", out, 0x18, len(out))
    return bytes(out)


def sec_drop(sec, drop):
    """nested section without the entries in `drop`; models (type 4) keep their texture ranges (first / last
    index among the type-3 items) pointing at the same pictures. Every item starts on 0x80."""
    items = add_special.sec_items(sec)
    n3 = [i for i, (t, n, b) in enumerate(items) if t == 3]
    gone3 = sorted(n3.index(i) for i in drop if i in n3)
    keep = []
    for i, (t, n, b) in enumerate(items):
        if i in drop:
            continue
        if t == 4 and len(b) >= 8:
            f, l = struct.unpack_from("<2I", b, 0)
            if f <= l < 0x10000:
                f -= sum(1 for g in gone3 if g < f)
                l -= sum(1 for g in gone3 if g <= l)
                b = struct.pack("<2I", f, l) + b[8:]
        keep.append((t, n, b))
    names = bytearray()
    ents = []
    for t, n, b in keep:
        ents.append([t, 0, len(b), len(names)])
        names += n.encode("latin1") + b"\0"
    out = bytearray(sec[:0x1C]) + bytearray(16 * len(ents)) + names
    for e, (t, n, b) in zip(ents, keep):
        out += mkd_model.padbytes((-len(out)) % 0x80, len(out))
        e[1] = len(out)
        out += b
    out += mkd_model.padbytes((-len(out)) % 0x80, len(out))
    for i, e in enumerate(ents):
        struct.pack_into("<4I", out, 0x1C + 16 * i, *e)
    struct.pack_into("<3I", out, 0x10, len(ents), len(names), len(out))
    return bytes(out)


def texture_template(items):
    """a type-3 (texture) item to copy the header layout from: the fighter's own sh_ section's, else Scorpion's
    on the disc (Ghost and other NPCs have no picture in their sh_ section)"""
    t = next((b for t, n, b in items if t == 3), None)
    if t is not None:
        return t
    for a in (os.environ.get("MKD_ART"), os.path.join(HERE, "..", "..", "orig", "mkd", "art")):
        f = a and fighters_find(a, "scorpion.ssf")
        if f:
            sh = ces.top_chunks(open(f, "rb").read())[2][1]
            t = next((b for t, n, b in add_special.sec_items(sh) if t == 3), None)
            if t is not None:
                return t
    raise SystemExit("no texture item to copy from (needs the game's art/scorpion.ssf)")


def fighters_find(folder, name):
    p = os.path.join(folder, name)
    if os.path.exists(p):
        return p
    try:
        return next((os.path.join(folder, f) for f in os.listdir(folder) if f.lower() == name), None)
    except OSError:
        return None


def _texture_item(texname, pic, ttmpl):
    import gc_tex
    from PIL import Image
    im = pic.convert("RGBA")
    W = 1 << max(3, min(8, round(math.log2(max(1, im.size[0])))))
    H = 1 << max(3, min(8, round(math.log2(max(1, im.size[1])))))
    im = im.resize((W, H), Image.LANCZOS)
    px = [[im.getpixel((x, y)) for x in range(W)] for y in range(H)]
    return gc_tex.to_xbox_item(texname, W, H, px, ttmpl), (W, H)


def build_skinned(fighter_ssf, model_path, name, out_path, texname=None, log=print):
    """a glTF with an armature -> skinned sh_ model `name` (prop_rig.py: joints 1..N, identity binds) with one
    picture per material (internal names <texname>, <texname>_1, ...). An older `name` model and its pictures
    are dropped first. Returns the Rig."""
    import prop_rig
    d = open(fighter_ssf, "rb").read()
    T = ces.top_chunks(d)
    sh = T[2][1]
    items = add_special.sec_items(sh)
    rig = prop_rig.Rig(model_path)
    texname = (texname or name.lower())[:12]
    tnames = [texname if k == 0 else "%s_%d" % (texname, k) for k in range(len(rig.mats))]
    art = os.path.join(os.path.dirname(os.path.abspath(fighter_ssf)))
    tmpl = None
    for a in (os.environ.get("MKD_ART"), os.path.join(HERE, "..", "..", "orig", "mkd", "art")):
        if a and os.path.exists(os.path.join(a, prop_rig.TEMPLATE[0])):
            tmpl = prop_rig.template_item(a)
            break
    if tmpl is None:
        raise SystemExit("needs the game's art/%s (template for skinned props)" % prop_rig.TEMPLATE[0])
    old = [i for i, (t, n, b) in enumerate(items) if (t == 4 and n == name) or
           (t == 3 and (ces.name_of(b) or "").lower() in [x.lower() for x in tnames + [texname]])]
    sec = sec_drop(sh, set(old)) if old else sh
    if old:
        log("dropped the old %s (%d items)" % (name, len(old)))
    items = add_special.sec_items(sec)
    item = bytearray(rig.build_item(tmpl, tnames, log=log))
    n3 = sum(1 for t, n, b in items if t == 3)
    struct.pack_into("<2I", item, 0, n3, n3 + len(tnames) - 1)
    ttmpl = texture_template(items)
    new = [(4, name, bytes(item))]
    for tn, pic in zip(tnames, rig.mats):
        ti, wh = _texture_item(tn, pic, ttmpl)
        new.append((3, tn.upper(), ti))
    sec = add_special.sec_append(sec, new)
    open(out_path, "wb").write(mkd_model.rebuild_ssf(d, {2: sec}))
    log("%s: skinned prop with %d joints, clips: %s; wrote %s" % (name, len(rig.nodes), ", ".join(rig.clips) or "none", out_path))
    return rig


def build(fighter_ssf, model_path, name, out_path, axis="z", length=1.0, center=False, tex=None,
          texname=None, arrow_uv=False, log=print):
    import autorig
    import prop_rig
    if model_path.lower().endswith((".glb", ".gltf")) and prop_rig.is_rigged(model_path):
        return build_skinned(fighter_ssf, model_path, name, out_path, texname=texname, log=log)
    import gc_tex
    from PIL import Image
    d = open(fighter_ssf, "rb").read()
    T = ces.top_chunks(d)
    sh = T[2][1]
    items = add_special.sec_items(sh)
    model = autorig.load_model(model_path)
    rot = _rot(axis)
    pos = [rot(p) for p in model.pos]
    nrm = [rot(n) for n in model.nrm]
    lo = [min(p[k] for p in pos) for k in range(3)]
    hi = [max(p[k] for p in pos) for k in range(3)]
    c = [(lo[k] + hi[k]) / 2 for k in range(3)] if center else [0.0, 0.0, 0.0]
    s = length / (hi[2] - lo[2]) if length > 0 else 1.0
    pos = [tuple((p[k] - c[k]) * s for k in range(3)) for p in pos]
    uv = list(model.uv)
    if arrow_uv:
        zl, zh = (lo[2] - c[2]) * s, (hi[2] - c[2]) * s
        w = max(max(abs(p[0]), abs(p[1])) for p in pos) or 1.0
        uv = [((zh - p[2]) / (zh - zl), 0.5 + (p[0] if abs(p[0]) > abs(p[1]) else p[1]) / (2 * w)) for p in pos]
    texname = (texname or name.lower())[:15]
    g = Geo()
    g.pos, g.nrm, g.uv = pos, nrm, [uv]
    g.mats = [{"tex": texname}]
    g.meshes = [(0, [a, b, cc]) for a, b, cc, mat in model.tris]
    item, info = mkd_model.build_static_item(add_prop.static_template(), g, log=log)
    item = bytearray(item)

    pic = Image.open(tex) if tex else (list(model.textures.values()) or [None])[0]
    if pic is None:                    # no picture: plain light grey
        log("%s has no picture: plain grey" % model_path)
        pic = Image.new("RGBA", (8, 8), (180, 180, 180, 255))
    im = pic.convert("RGBA")
    W = 1 << max(3, min(8, round(math.log2(im.size[0]))))
    H = 1 << max(3, min(8, round(math.log2(im.size[1]))))
    im = im.resize((W, H), Image.LANCZOS)
    px = [[im.getpixel((x, y)) for x in range(W)] for y in range(H)]
    ttmpl = texture_template(items)
    titem = gc_tex.to_xbox_item(texname, W, H, px, ttmpl)

    # an older copy of this prop (and its picture) is replaced in place: entry order stays, so every model's
    # texture range (index among the type-3 items) stays right
    mi = [i for i, (t, n, b) in enumerate(items) if t == 4 and n == name]
    ti = [i for i, (t, n, b) in enumerate(items) if t == 3 and ces.name_of(b) == texname]
    if mi and ti:
        k3 = sum(1 for t, n, b in items[:ti[0]] if t == 3)
        struct.pack_into("<2I", item, 0, k3, k3)
        sec = sec_replace(sh, {mi[0]: bytes(item), ti[0]: titem})
        log("replaced the old %s" % name)
    else:
        if mi or ti:
            raise SystemExit("%s has a %s model or picture '%s' but not both" % (fighter_ssf, name, texname))
        n3 = sum(1 for t, n, b in items if t == 3)
        struct.pack_into("<2I", item, 0, n3, n3)
        sec = add_special.sec_append(sh, [(4, name, bytes(item)), (3, texname.upper(), titem)])
    open(out_path, "wb").write(mkd_model.rebuild_ssf(d, {2: sec}))
    log("%s: %d verts, %.2f m along +z (scale %.5f), picture %dx%d '%s'; wrote %s"
        % (name, info["nv"], (hi[2] - lo[2]) * s, s, W, H, texname, out_path))


def main(a):
    opts = {"--axis": "z", "--length": "1.0", "--tex": None, "--texname": None}
    flags = {"--center": False, "--arrow-uv": False}
    pos = []
    i = 0
    while i < len(a):
        if a[i] in opts:
            opts[a[i]] = a[i + 1]
            i += 2
        elif a[i] in flags:
            flags[a[i]] = True
            i += 1
        else:
            pos.append(a[i])
            i += 1
    if len(pos) != 4:
        raise SystemExit(__doc__)
    build(pos[0], pos[1], pos[2], pos[3], opts["--axis"], float(opts["--length"]), flags["--center"],
          opts["--tex"], opts["--texname"], flags["--arrow-uv"])


if __name__ == "__main__":
    main(sys.argv[1:])
