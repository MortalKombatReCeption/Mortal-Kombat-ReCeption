#!/usr/bin/env python3
"""Deception's own arena weapons in editor arenas.

Five stock arenas have a weapon lying in them: Sky Temple's War Hammer, Beetle Lair's Thorax Axe, Kang's Tomb's
sword, Red Dragon's sword and Slaughterhouse's Cleaver. Each arena pack holds a whole weapon style for it (its
script module <x>.mko, its HUD label style_<x>.sec, its animations <x>_anims.sec), and its script does:

  startup:  n1173 load_bgnd_style(n, "<x>.mko")           (n = 0 or 1: two arena weapons at most)
            n822  bgnd_place_weapon_at_position(n, 0, weapon part, 0, 0, x, y, z, turn x, y, z, 0 x6,
                                                marker part, radius, height, collision x, y, z, 1)
  reload:   n1173 load_bgnd_style(n, "<x>.mko")

The weapon part is a model part of the arena; the marker part is the green square on the floor (texture
Good_Warning), shown while the weapon can be taken. A fighter standing at it (within 1.7 m) takes it with the
White button (keyboard / pad: see MODDING_REFERENCE.md): a bend-down animation, then his style is that weapon style
(style slot 3, with its HUD label); his style button gives it back (it is put back where it lay) and he is in his
first style again. All of that is the game's own code (CLAUDE.md B60).

An editor arena gets: the 3 sections copied from the stock pack (named by `section =` lines of its arena .ini),
the two parts copied from the stock model (new part ids 0xF80 + 2n / 0xF81 + 2n, moved to the spot), and those
script lines in its startup / a new reload function (module data word 27).

The same works for a FIGHTER's weapon style (Dec 24): load_bgnd_style reads the same *_data fields as a fighter's
style (field 1 / 2 = right / left hand weapon description, whose models are made by name from the arena's load
group; field 6 = the animation section), so a fighter's weapon style module, label and animations are copied as
they are, plus the models its weapon description names (sh_ section: WEAPON, *_TR trail, *_RF reflection) and
their textures. The weapon lying on the floor is a new part built from the fighter's weapon model; the marker is a
green frame round it. Pick-up kinds (project "pickups" "weapon"):
  arena:<stock arena pack>   Deception's arena weapon
  stock:<label>              a fighter's weapon style (arena_extras.STOCK_WEAPONS)
  file:<model in project>    your own model held in the weapon style of "style" (a STOCK_WEAPONS label; default
                             Li Mei's sword), scaled to "length", blade along "axis"
Names that clash with another weapon's (sections, models, texture names) get their last letter changed to a digit
(same length, so the strings inside the copied module can be patched in place).
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]

ARENA_WEAPONS = [("War Hammer (Sky Temple)", "skytemple.ssf"), ("Thorax Axe (Beetle Lair)", "beetlelair.ssf"),
                 ("Sword (Kang's Tomb)", "kangtomb.ssf"), ("Dragon Sword (Red Dragon)", "reddragon.ssf"),
                 ("Cleaver (Slaughterhouse)", "slaughterhouse.ssf")]
SECTION_TYPES = {".mko": 3}
PART_BASE = 0xF80


def label_of(pack):
    return next((l for l, p in ARENA_WEAPONS if p.lower() == pack.lower()), pack)


def f32(v):
    return struct.unpack("<f", struct.pack("<I", v))[0]


def u32f(x):
    return struct.unpack("<I", struct.pack("<f", float(x)))[0]


def info(art, pack):
    """what the stock arena does: {"module", "args" (n822's 24 words), "part", "marker", "sections": [(name,
    type, (kind, bytes))]}"""
    import arena_prefab as ap
    src = ap.Source(os.path.join(art, pack))
    words, mod, args = src.words, None, None
    a, b = src.ranges[src.startup]
    for p, c, ar in ap.instructions(words, a, b):
        if c == 1173 and mod is None:
            mod = src.string(ar[1])
        if c == 822 and args is None:
            args = list(ar)
    if not mod or not args:
        raise ValueError("%s has no arena weapon" % pack)
    names = ap.stock_section_names(src.path)
    stem = os.path.splitext(mod)[0]
    want = []
    for i, (n, t) in enumerate(names):
        low = n.lower()
        if low == mod.lower() or (t == 1 and low.startswith("style_")) or (t == 2 and low == stem + "_anims.sec"):
            want.append((n, t, src.tops[i]))
    if len(want) != 3:
        raise ValueError("%s: weapon sections not found (%s)" % (pack, want))
    return {"module": mod, "args": args, "part": args[2] & 0xFFF, "marker": args[17] & 0xFFF, "sections": want,
            "src": src}


DEFAULT_STYLE = "Sword (Li Mei)"
# n822's arguments for a weapon that isn't one of a stock arena's (Sky Temple's hammer's radius / height)
N822 = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, u32f(0.5), u32f(3.0), 0, 0, 0, 1]


def kind_of(pu):
    return pu.get("weapon", "").split(":", 1)[0]


def _stock_row(label):
    import arena_extras
    row = next((w for w in arena_extras.STOCK_WEAPONS if w[0] == label or w[1] == label), None)
    if not row:
        raise ValueError("no fighter weapon %s" % label)
    return row


def fighter_info(game, label):
    """a fighter's weapon style as an arena weapon: {"module", "sections", "models", "items", "texs"}"""
    import re
    sys.path.insert(0, os.path.join(HERE, "..", "editor"))
    import add_special
    import ces
    import fighter_mod as fm
    import mko_write
    import style_maker
    import xbe_tables
    import fighters
    row = _stock_row(label)
    orig = os.path.join(game, "orig", "mkd")
    xbe = xbe_tables.Xbe(fighters.find_ci(orig, "default.xbe"))
    f, path, secs = None, None, None
    for x in xbe.fighters():                     # Li Mei's / Liu Kang's packs are listed the other way round
        for ssf, ss in ((x["ssf"], x["sections"]), (x["alt_ssf"], x["alt_sections"])):
            if (ssf or "").lower() == row[1].lower() and f is None:
                f, path, secs = x, fighters.find_ci(orig, "art/" + ssf), list(ss)
    if not f:
        raise ValueError("no fighter pack %s" % row[1])
    d = open(path, "rb").read()
    tops = ces.top_chunks(d)
    _, m = fm.main_module(d, secs, f["mko"])
    idx = None
    for st in fm.styles_of(m):
        try:
            i = fm.style_files(d, secs, st)
        except Exception:
            continue
        if style_maker.module_is_weapon(tops[i[0]][1]):
            idx = i
            break
    if not idx:
        raise ValueError("%s has no weapon style" % f["name"])
    sections = [(secs[i][0], secs[i][1], tops[i]) for i in idx]
    strs = set(bytes(mko_write.Module(tops[idx[0]][1]).s4c).split(b"\0"))
    shi = next(i for i, (n, t) in enumerate(secs) if n.lower().startswith("sh_") or n.lower().endswith("_sh.sec"))
    items = add_special.sec_items(tops[shi][1])
    models = [it for it in items if it[0] == 4 and it[1].encode() in strs]
    base = {n[:-3] if n.endswith(("_TR", "_RF")) else n for t, n, b in models}
    models += [it for it in items if it[0] == 4 and it not in models and it[1] in {x + y for x in base for y in ("_TR", "_RF")}]
    ids = set(re.findall(rb"[A-Za-z_0-9]{4,}", b"".join(b for t, n, b in models)))
    texs = [it for it in items if it[0] == 2 and (it[2][1:1 + it[2][0]] in ids or it[1] == "WEAPREFL")]
    return {"kind": "stock", "module": sections[0][0], "sections": sections, "models": models, "items": items,
            "texs": texs, "label": row[0]}


def file_info(game, project_dir, pu, log=print):
    """your own model in a fighter weapon style: the style's in-hand models (not the trail) become your model"""
    sys.path.insert(0, os.path.join(HERE, "..", "editor"))
    import ces
    import mkd_model
    import weapon_model
    I = fighter_info(game, pu.get("style") or DEFAULT_STYLE)
    path = os.path.join(project_dir, pu["weapon"].split(":", 1)[1])
    s3 = [b for t, n, b in I["items"] if t == 3]
    items = list(I["items"])
    models = []
    for t, n, b in I["models"]:
        if n.endswith("_TR"):
            models.append((t, n, b))
            continue
        tex = next((mt["tex"] for mt in mkd_model.Template(b).mats if mt["tex"]), None)
        a, z = struct.unpack_from("<II", b, 0)
        tb = next((x for x in s3[a:z + 1] if ces.name_of(x) == tex), None) if tex else None
        # the reflection model (*_RF, no texture of its own: the reflection map) gets the same shape, untextured
        nb, nt = weapon_model.make_items(game, path, b, tb, tex, float(pu.get("length", 0.9)),
                                         pu.get("axis", "+z").replace("+", ""), log)
        models.append((t, n, nb))
        if nt is not None and tb is not None:
            k = next(i for i, it in enumerate(items) if it[0] == 3 and it[2] is tb)
            items[k] = (3, items[k][1], nt)
    I.update(kind="file", models=models, items=items, label=os.path.basename(path))
    return I


def turn_matrix(turn):
    """3x3 for a pick-up's "turn" [x, y, z] degrees: about z (along the lying blade), then x, then y (the
    editor's yaw, same sign as a model's turn)"""
    import math
    import numpy as np
    tx, ty, tz = (math.radians(float(v)) for v in (list(turn or [0, 0, 0]) + [0, 0, 0])[:3])
    cx, sx, cy, sy, cz, sz = math.cos(tx), math.sin(tx), math.cos(ty), math.sin(ty), math.cos(tz), math.sin(tz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Ry @ Rx @ Rz


def _bake(parts, turn):
    """turn the parts, then put their lowest point at y 0 and their middle (seen from above) at x, z 0"""
    import numpy as np
    R = turn_matrix(turn)
    for p in parts:
        p["pos"] = np.asarray(p["pos"], float) @ R.T
        p["nrm"] = np.asarray(p["nrm"], float) @ R.T
    if parts:
        a = np.concatenate([p["pos"] for p in parts])
        lo, hi = a.min(0), a.max(0)
        off = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
        for p in parts:
            p["pos"] = p["pos"] - off
    return parts


def _stock_parts(game, pack, part):
    """world geometry of a stock arena's part (parts as arena_sky.stock_parts)"""
    import numpy as np
    import arena_model as am
    from PIL import Image
    A = am.Arena(os.path.join(game, "orig", "mkd", "art", pack))
    m = A.models["BACKGROUND"]
    W = am.world(m.frames)
    out = []
    for at in m.atoms:
        if at["part"] & 0xFFF != part:
            continue
        g = m.geos[at["geo"]]
        R, P = W[at["frame"]]
        pos = np.array(g.pos, float) @ np.array(R, float).reshape(3, 3) + np.asarray(P, float)
        nrm = np.array(g.nrm, float) @ np.array(R, float).reshape(3, 3) if g.nrm else np.tile([0.0, 1.0, 0.0], (len(pos), 1))
        uv = np.array(g.uv0, float) if g.uv0 else np.zeros((len(pos), 2))
        for mi, tris in am.triangles(g):
            if not tris or mi >= len(g.mats):
                continue
            tex = g.mats[mi]["tex"]
            img = None
            if tex in A.textures:
                w, h, px = am.texture_rgba(A.textures[tex])
                img = Image.frombytes("RGBA", (w, h), px)
            out.append({"name": "%s_%X_%s" % (os.path.splitext(pack)[0], part, tex), "pos": pos, "nrm": nrm, "uv": uv,
                        "tris": np.array(tris, np.int64), "tex": tex or "weapon",
                        "image": img if img is not None else Image.new("RGBA", (8, 8), (180, 180, 180, 255))})
    return out


def weapon_geometry(game, project_dir, pu):
    """(weapon parts: turned, lowest point at y 0, middle at x / z 0; marker parts flat at 0 or []).
    A fighter's / your weapon lies flat (turned a quarter about its blade) before its own turn; an arena weapon
    stands as in its arena (the game's own turn of it, Kang's Tomb's sword: 90 degrees, included). Only Deception's
    arena weapons have a marker (their green square); the others have none: the weapon itself shows where it is."""
    import numpy as np
    turn = list(pu.get("turn") or [0, 0, 0])
    if kind_of(pu) == "arena":
        pack = pu["weapon"].split(":", 1)[1]
        I = info(os.path.join(game, "orig", "mkd", "art"), pack)
        ps = _stock_parts(game, pack, I["part"])
        yaw = f32(I["args"][9])                      # the game's own turn of the part (radians, about y)
        if yaw:
            import math
            turn = [turn[0], turn[1] + math.degrees(yaw), turn[2]]
        mk = _bake(_stock_parts(game, pack, I["marker"]), [0, 0, 0])
        for p in mk:
            p["pos"] = p["pos"] + np.array([0.0, 0.02, 0.0])
            p["blend"] = True
        return _bake(ps, turn), mk
    import arena_extras
    ps = [p for p in arena_extras.weapon_parts(game, project_dir, pu) if not p["name"].endswith("_MK")]
    for p in ps:
        q = np.asarray(p["pos"], float)
        p["pos"] = np.stack([q[:, 1], -q[:, 0], q[:, 2]], 1)
        n = np.asarray(p["nrm"], float)
        p["nrm"] = np.stack([n[:, 1], -n[:, 0], n[:, 2]], 1)
    return _bake(ps, turn), []


def placed(game, pu, n, floor=0.0, project_dir=None, log=print):
    """where pick-up pu goes: {"info", "pos" (x, y, z: the weapon's lowest point), "spot" (x, floor, z: its
    marker), "ids" (weapon part, marker part; one part = both when there is no marker), "parts", "marker"}"""
    x, z = float(pu.get("x", 0)), float(pu.get("z", 0))
    y = floor + float(pu.get("y", 0))
    k = kind_of(pu)
    if k == "stock":
        I = fighter_info(game, pu["weapon"].split(":", 1)[1])
    elif k == "file":
        I = file_info(game, project_dir, pu, log)
    else:
        import add_special
        pack = pu["weapon"].split(":", 1)[1]
        I = info(os.path.join(game, "orig", "mkd", "art"), pack)
        stem = os.path.splitext(I["module"])[0].upper()
        I["items"] = add_special.sec_items(I["src"].tops[0][1])
        I["models"] = [it for it in I["items"] if it[0] == 4 and (it[1].upper().startswith("WEAPON") or
                                                                  it[1].upper().startswith(stem))]
        I["texs"] = []
        I["kind"] = "arena"
        I["label"] = label_of(pack)
    ps, mk = weapon_geometry(game, project_dir, pu)
    wid = PART_BASE + 2 * n
    return {"info": I, "pos": (x, y, z), "spot": (x, floor, z), "ids": (wid, wid + 1 if mk else wid),
            "parts": ps, "marker": mk, "pack": pu["weapon"].split(":", 1)[1] if k == "arena" else None}


def _node_matrix(nd):
    """a glTF node's local matrix, column-major 4x4 as stored (row 3 = translation)"""
    import numpy as np
    if "matrix" in nd:
        return np.array(nd["matrix"], float).reshape(4, 4)
    x, y, z, w = nd.get("rotation", [0, 0, 0, 1])
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)],
                  [2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)],
                  [2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4)
    m[:3, :3] = R * np.asarray(nd.get("scale", [1, 1, 1]), float)[:, None]
    m[3, :3] = nd.get("translation", [0, 0, 0])
    return m


def _set_matrix(nd, m):
    for k in ("translation", "rotation", "scale"):
        nd.pop(k, None)
    nd["matrix"] = [float(v) for v in m.reshape(-1)]



def _write_parts_glb(out, nodes):
    """nodes = [(name, part id, [parts], translation)]: one glTF node per part id (several textures = several
    primitives), BACKGROUND parts"""
    import io
    import arena_extras
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": []}], "samplers": [{"wrapS": 10497, "wrapT": 10497}]}
    o = arena_extras._Out(doc, b"")
    for name, pid, parts, t in nodes:
        prims = []
        for p in parts:
            bio = io.BytesIO()
            p["image"].convert("RGBA").save(bio, "PNG")
            doc["images"].append({"bufferView": o.view(bio.getvalue()), "mimeType": "image/png", "name": p["tex"]})
            doc["textures"].append({"source": len(doc["images"]) - 1, "sampler": 0, "name": p["tex"]})
            doc["materials"].append({"name": p["tex"], "doubleSided": True,
                                     "alphaMode": "BLEND" if p.get("blend") else "OPAQUE",
                                     "pbrMetallicRoughness": {"baseColorTexture": {"index": len(doc["textures"]) - 1},
                                                              "metallicFactor": 0.0}})
            attr = {"POSITION": o.acc(p["pos"], 5126, "VEC3"), "NORMAL": o.acc(p["nrm"], 5126, "VEC3"),
                    "TEXCOORD_0": o.acc(p["uv"], 5126, "VEC2")}
            prims.append({"attributes": attr, "indices": o.acc(__import__("numpy").asarray(p["tris"]).reshape(-1),
                                                                5125, "SCALAR", 34963),
                          "mode": 4, "material": len(doc["materials"]) - 1})
        doc["meshes"].append({"name": name, "primitives": prims})
        doc["nodes"].append({"name": name, "mesh": len(doc["meshes"]) - 1, "translation": [float(v) for v in t],
                             "extras": {"mkd": {"part": "0x%X" % pid}}})
        doc["scenes"][0]["nodes"].append(len(doc["nodes"]) - 1)
    o.save(out)


def export_parts(game, pl, out, tag):
    """.glb with the weapon part (frame at its spot: the game moves it there too) and the marker part, if any"""
    nodes = [("AWEAPON_%s_w" % tag, pl["ids"][0], pl["parts"], pl["pos"])]
    if not pl["marker"]:
        _write_parts_glb(out, nodes)
        return
    # an arena weapon's green square: the stock part as it is (its material: blending, prelit colours), moved
    import numpy as np
    import arena_prefab as ap
    from gltf_io import read_glb, write_glb
    I = pl["info"]
    wtmp, mtmp = out + ".w.glb", out + ".m.glb"
    _write_parts_glb(wtmp, nodes)
    pack = os.path.join(game, "orig", "mkd", "art", pl["pack"])
    ap.export_parts(pack, {I["marker"]}, mtmp, tag)
    a = np.concatenate([p["pos"] for p in _stock_parts(game, pl["pack"], I["marker"])])
    lo, hi = a.min(0), a.max(0)
    shift = np.array(pl["spot"]) + np.array([0.0, 0.02, 0.0]) - np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
    doc, binary = read_glb(mtmp)
    for nd in doc.get("nodes", []):
        e = nd.get("extras", {}).get("mkd", {})
        if "part" not in e:
            continue
        pv = int(e["part"], 0) if isinstance(e["part"], str) else int(e["part"])
        m = _node_matrix(nd)
        m[3, :3] += shift
        _set_matrix(nd, m)
        e["part"] = (pv & ~0xFFF) | pl["ids"][1]
        e.pop("geo", None)
    write_glb(mtmp, doc, binary)
    ap.merge_glb(wtmp, mtmp, out)
    for f in (wtmp, mtmp):
        os.remove(f)


def script_lines(m, pl, n, floor=0.0, module=None):
    """the startup words (n1173 + n822) and the reload words (n1173) for weapon n"""
    import arena_prefab as ap
    I = pl["info"]
    s = ap._add_str(m, module or I["module"])
    a = list(I.get("args") or N822)
    a[0] = n
    a[2] = pl["ids"][0]
    a[3] = 0
    a[4] = 0                                    # one part
    a[5], a[6], a[7] = (u32f(v) for v in pl["pos"])
    a[8] = a[9] = a[10] = 0                     # the turn is in the part's own geometry
    a[11:17] = [0] * 6
    a[17] = pl["ids"][1]                        # no marker: the weapon part itself (hidden while held anyway)
    a[20], a[21], a[22] = (u32f(v) for v in pl["pos"])
    a[23] = 1                                   # can be taken at once
    load = [1173, 2, n, s]
    return load + [822, len(a)] + a, load


def _digit_name(name, used, k):
    """same length, last letter of the stem a digit, not in used (lower case compare)"""
    stem, ext = os.path.splitext(name)
    for d in [str(k)] + [str(x) for x in range(2, 10)]:
        new = stem[:-1] + d + ext
        if new.lower() not in used:
            return new
    raise ValueError("no free name for %s" % name)


def apply(game, pack_path, pickups, floor=0.0, existing=(), log=print, project_dir=None, slots=(0, 1)):
    """adds the weapon sections, models and script lines to the built arena pack (in place) -> arena .ini lines;
    existing = section names the pack already has (a prefab arena copies all of its stock arena's sections: an
    arena weapon of that same arena uses them)"""
    import ces
    import add_special
    import arena_prefab as ap
    import da_arena
    data = open(pack_path, "rb").read()
    tops = ces.top_chunks(data)
    mi, m, _ = ap.module_chunks(data)
    reuse = {x.lower() for x in existing}
    used = set(reuse) | {x.lower() for x in _pack_names(data)}
    ours = add_special.sec_items(tops[0][1])
    names = {n.upper() for t, n, b in ours}
    tnames = {ces.name_of(b) for t, n, b in ours if t in (2, 3)}
    n3 = sum(1 for t, n, b in ours if t == 3)
    start, reload_words, lines, extra = [], [], [], []
    new4, new3, new2 = [], [], []
    if len(pickups) > len(slots):
        log("pick-up weapons: only %d free weapon slot(s) in this arena, %d weapon(s) left out" % (
            len(slots), len(pickups) - len(slots)))
    for n, pu in zip(slots, pickups):
        pl = placed(game, pu, n, floor, project_dir, log)
        I = pl["info"]
        rename = {}                                  # old bytes -> new bytes, applied to the copied module / models
        secs = []
        for name, t, (k, c) in I["sections"]:
            if name.lower() in reuse and I["kind"] == "arena":
                continue                             # the prefab's own copy of this arena's sections
            new = name
            if name.lower() in used:
                new = _digit_name(name, used, n + 2)
                rename[name.encode()] = new.encode()
            used.add(new.lower())
            secs.append((new, t, k, c))
        module = rename.get(I["module"].encode(), I["module"].encode()).decode()
        # models: names clashing with ours / an earlier weapon's get a digit (a *_TR / *_RF partner follows its
        # base name); textures likewise by internal name
        bases = {}
        for t, nm, b in I["models"]:
            base = nm[:-3] if nm.endswith(("_TR", "_RF")) else nm
            if base not in bases:
                nb = base
                if any((base + sfx).upper() in names for sfx in ("", "_TR", "_RF")):
                    for d in [str(n + 2)] + [str(x) for x in range(2, 10)]:
                        nb = base[:-1] + d
                        if not any((nb + sfx).upper() in names for sfx in ("", "_TR", "_RF")):
                            break
                bases[base] = nb
        for base, nb in bases.items():
            for sfx in ("", "_TR", "_RF"):
                if nb != base:
                    rename[b"\0" + (base + sfx).encode() + b"\0"] = b"\0" + (nb + sfx).encode() + b"\0"
        s3 = [b for t, nm, b in I["items"] if t == 3]
        trename = {}
        where = {}
        added4 = []
        for t, nm, b in I["models"]:
            base = nm[:-3] if nm.endswith(("_TR", "_RF")) else nm
            newn = bases[base] + nm[len(base):]
            names.add(newn.upper())
            a, z = struct.unpack_from("<II", b, 0)
            if a <= z < len(s3):
                for kx in range(a, z + 1):
                    if kx not in where:
                        tb = s3[kx]
                        tn = ces.name_of(tb)
                        if tn in tnames:
                            nn = None
                            for d in [str(n + 2)] + [str(x) for x in range(2, 10)]:
                                if tn[:-1] + d not in tnames:
                                    nn = tn[:-1] + d
                                    break
                            if nn:
                                trename[tn.encode()] = nn.encode()
                                tb = tb.replace(tn.encode(), nn.encode(), 1)
                                tn = nn
                        tnames.add(tn)
                        where[kx] = n3 + len(new3)
                        new3.append((3, "%s_TX%d" % (newn[:18], kx), tb))
                b = struct.pack("<II", where[a], where[z]) + b[8:]
            added4.append((4, newn, b))
        for t, nm, b in I.get("texs", []):
            if nm.upper() in names:
                continue
            names.add(nm.upper())
            new2.append((2, nm, b))
        for t, nm, b in added4:
            for o, w in trename.items():
                b = b.replace(o, w)
            new4.append((t, nm, b))
        done = []
        for name, t, k, c in secs:
            for o, w in rename.items():
                if t == 3:
                    c = c.replace(o, w)
            done.append([name, t, k, c])
        if I["kind"] == "file":                     # your own weapon: its own name on the HUD
            label = (pu.get("label") or os.path.splitext(os.path.basename(pu["weapon"].split(":", 1)[1]))[0]).upper()
            try:
                _relabel(game, done, label)
            except Exception as e:      # noqa: BLE001
                log("weapon %s: label not changed (%s)" % (label, e))
        for name, t, k, c in done:
            extra.append((k, c))
            lines.append("section = %s %d" % (name, t))
        w, r = script_lines(m, pl, n, floor, module)
        start += w
        reload_words += r
        log("arena weapon %d: %s at %.2f %.2f %.2f (parts %X / %X), style %s, models %s" % (
            n, I.get("label") or "?", *pl["pos"], *pl["ids"], module,
            ", ".join(nm for t, nm, b in added4)))
    if not start:
        return []
    ap.append_to_function(m, ap.startup_index(m), start)
    dp = next(i + 1 for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_data"))
    w, t, nf = ap._proc_words(m, dp)
    if w[27]:
        ap.append_to_function(m, w[27], reload_words)
    else:
        w[27] = m.add_func("reload_arena_weapons", reload_words + [0], 0)
        ap._set_words(m, dp, w)
    last4 = max((i for i, (t, n, b) in enumerate(ours) if t == 4), default=len(ours) - 1)
    items = ours[:last4 + 1] + new4 + ours[last4 + 1:] + new2 + new3
    if new2:                                     # sh_ sections group by type: models, sprites (2), textures (3)
        items = [it for it in items if it[0] != 3] + [it for it in items if it[0] == 3]
    model = bytearray(da_arena.section(items))
    model[12:16] = tops[0][1][12:16]
    secs = [(k, m.build()) if i == mi else (tops[0][0], bytes(model)) if i == 0 else (k, c)
            for i, (k, c) in enumerate(tops)]
    secs += extra
    open(pack_path, "wb").write(ap._ssf(data, secs))
    return lines


def _relabel(game, secs, name):
    """the HUD label of a copied weapon style (module + label section in secs) -> `name`, in Deception's own
    lettering (tools/editor/rename_style.py)"""
    import re
    sys.path.insert(0, os.path.join(HERE, "..", "editor"))
    import fighter_mod
    import label_font
    import mko_write
    import style_maker
    mod = next(x for x in secs if x[1] == 3)
    lab = next(x for x in secs if x[1] == 1)
    m = mko_write.Module(mod[3])
    pi = next(k for k, p in enumerate(m.procs) if m.name(p[0]).endswith("_data")) + 1
    nf = m.proc_desc(pi)[1]
    data = list(struct.unpack_from("<%dI" % nf, m.data, 4 * m.procs[pi - 1][2]))
    tga = ("TGA_STYLE_" + re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_"))[:23]
    art = os.path.join(game, "orig", "mkd", "art")
    lab[3], data[4] = style_maker.label_section(lab[3], tga, label_font.draw(art, name.upper(), True))
    data[3] = fighter_mod.add_string(m, tga)
    m.set_proc_words(pi, data, 1)
    mod[3] = m.build()


def _pack_names(data):
    """names in the pack's own section-name table, if it has one we can read (else none)"""
    return []


def parts_glb(game, pickups, out_dir, floor=0.0, slots=(0, 1)):
    """[(.glb path)] with the parts of every arena weapon (merged into the scene before the model is built)"""
    out = []
    for n, pu in zip(slots, pickups):
        pl = placed(game, pu, n, floor, out_dir)
        p = os.path.join(out_dir, "_arena_weapon_%d.glb" % n)
        export_parts(game, pl, p, "AW%d" % n)
        out.append(p)
    return out


def preview_parts(game, pu, n, floor=0.0, project_dir=None):
    """the weapon (and an arena weapon's marker) where they will be, for the editor's 3D view"""
    import numpy as np
    ps, mk = weapon_geometry(game, project_dir, pu)
    x, z, y = float(pu.get("x", 0)), float(pu.get("z", 0)), floor + float(pu.get("y", 0))
    out = []
    for p, at in [(p, (x, y, z)) for p in ps] + [(p, (x, floor, z)) for p in mk]:
        out.append(dict(p, pos=np.asarray(p["pos"], float) + np.array(at), col=np.ones((len(p["pos"]), 4)),
                        name="aweapon_%d_%s" % (n, p["name"]), blend=bool(p.get("blend"))))
    return out
