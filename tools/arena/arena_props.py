#!/usr/bin/env python3
"""Props from Deception's own arenas for editor arenas (arena editor, tab "Props").

A prop is a piece of a stock arena: one part of its BACKGROUND model (a statue, torch, pillar, rail, gate...) or
one of its extra models (skulls, rocks, planks). It is copied into the project's arena as a part of its own
(id PART_BASE + n), placed by x / y / z, turn and size. Stock props keep their own prelighting.

    solid      fighters can't walk through it (arena .ini `trap_zone = block`, host code)
    breakable  solid until a fighter is knocked into it; then it disappears, pieces of a debris model fly out
               (Deception's own debris models, copied into the pack) and the hit fighter takes damage
               (`trap_zone = wall ... debris=MODEL,n,scale`); it is back at the next round

Catalogue: tools/arena/data/arena_props.json (made from the disc by `arena_props.py catalogue <game> [out]`).
               broken look: another prop (by default the stock one: Beetle Lair's pillar -> its rubble, Sky Temple's
               roof -> the broken roof, a floor board -> the hole) appears in its place when it breaks
               (built as part BROKEN_BASE + n, `show=` on the zone; hidden again each round)
project.json "props": [{name, prop ("<pack>:<model>:<part hex>" or "<pack>:<model>:@<atomic #>" for one piece of
the scenery), x, y, z, turn, scale, solid, breakable, debris, pieces, damage, broken ("" none or a catalogue key)}].
"""
import copy
import json
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("editor", "mkda", "ssf", "gc")]

PART_BASE = 0xE00
BROKEN_BASE = 0xE80         # the broken look of prop n (hidden until it breaks)
CATALOGUE = os.path.join(HERE, "data", "arena_props.json")

# debris: label -> (pack, model, scale)
DEBRIS = {
    "Stone chunks": ("beetlelair.ssf", "BRICK01", 0.35),
    "Small rocks": ("fallingcliff.ssf", "ROCK_S", 1.0),
    "Rocks": ("lostwarriors.ssf", "ROCK_A", 0.35),
    "Wood pieces": ("dragonmountain.ssf", "DM_WOOD_B", 1.0),
    "Splinters": ("dragonmountain.ssf", "DM_WOOD_A", 1.0),
    "Planks": ("slaughterhouse.ssf", "SH_BOARD02", 0.3),
    "Iron rail pieces": ("skytemple.ssf", "BROKEN_RAIL", 0.8),
    "Gem rock": ("reddragon.ssf", "GEMPEBBLE", 0.7),
    "Tiles": ("darkprison.ssf", "DP_TILEPEBBLES", 2.5),
    "Skulls": ("slaughterhouse.ssf", "SH_SKULL", 1.0),
    "Ribcages": ("lostwarriors.ssf", "LW_RIBCAGE2", 0.6),
    "Flesh": ("hellsfoundry.ssf", "HF_FLESHCHUNK01", 1.5),
    "Meat": ("slaughterhouse.ssf", "SH_MEATPIECE", 0.4),
}
# extra models of the stock packs that are not props (skies, held weapons, trails, shadows, decals, NPCs)
NOT_PROPS = ("SKY", "WEAPON", "THORAXE", "_TR", "_RF", "SHADOW", "REFL", "BODYSPLAT", "CRACK", "LADDER_CLONED",
             "GUARD", "MONK", "SLAVE_WITH", "ROPE")
# packs read only for a few of their models: {pack: [models]} (the Arcade tower's trees)
ONLY_MODELS = {"ladder.ssf": ["TREE10", "TREE11"]}
# the broken look a stock breakable gets by default (`show=` part): {catalogue key: key of what is left}
STOCK_BROKEN = {
    "beetlelair.ssf:BACKGROUND:64": "beetlelair.ssf:BACKGROUND:78",
    "beetlelair.ssf:BACKGROUND:67": "beetlelair.ssf:BACKGROUND:78",
    "beetlelair.ssf:BACKGROUND:68": "beetlelair.ssf:BACKGROUND:78",
    "skytemple.ssf:BACKGROUND:A0": "skytemple.ssf:BACKGROUND:A1",
    "slaughterhouse.ssf:SH_BOARD01:0": "slaughterhouse.ssf:SH_WOODHOLE:0",
    "netherbelly.ssf:BACKGROUND:3D": "netherbelly.ssf:NB_FENCEPEBBLES:0",
    "netherbelly.ssf:BACKGROUND:42": "netherbelly.ssf:NB_FENCEPEBBLES:0",
    "reddragon.ssf:BACKGROUND:F": "reddragon.ssf:GEMPEBBLE:0",
}
# (older catalogues listed only these extra models)
MODELS = {
    "beetlelair.ssf": ["BRICK02"], "dragonmountain.ssf": ["DM_SMALL_ROCK", "DM_BIG_ROCK"],
    "lostwarriors.ssf": ["ROCK_A", "ROCK_B", "LW_RIBCAGE2"], "slaughterhouse.ssf": ["SH_SKULL", "SH_RIBCAGE",
    "SH_SKEL_ARM", "SH_MEATPIECE", "SH_BOARD01"], "deadpool.ssf": ["SKULLY"], "hellsfoundry.ssf": ["HF_SEVERED_LARM",
    "HF_FLESHCHUNK01"], "reddragon.ssf": ["GEMPEBBLE"], "nexus_arena.ssf": ["PILAR1", "PILAR2", "PILAR3", "PILAR4"],
    "netherbelly.ssf": ["NB_FENCEPEBBLES"],
}
SKIP = ("pz_ladder.ssf", "yinyang.ssf")
# props that break in their own arena (by texture), with the debris they make there
BREAKS = [("bugglass", "Tiles"), ("bl_pilar", "Stone chunks"), ("st_ironrail", "Iron rail pieces"), ("rd_gem", "Gem rock"),
          ("sh_board", "Planks"), ("nb_fence", "Wood pieces"), ("nb_barrel", "Wood pieces"), ("lw_railing", "Wood pieces")]
GUESS = [("wood", "Wood pieces"), ("crate", "Wood pieces"), ("fence", "Wood pieces"), ("barrel", "Wood pieces"),
         ("plank", "Planks"), ("rock", "Rocks"), ("stone", "Stone chunks"), ("statue", "Stone chunks"), ("skull", "Skulls"),
         ("bone", "Skulls"), ("skel", "Skulls"), ("meat", "Meat"), ("flesh", "Flesh"), ("iron", "Iron rail pieces"),
         ("metal", "Iron rail pieces"), ("rail", "Iron rail pieces"), ("tile", "Tiles"), ("glass", "Tiles")]


def default_debris(textures):
    t = " ".join(textures).lower()
    for k, d in BREAKS + GUESS:
        if k in t:
            return d
    return "Stone chunks"


def stock_breakable(textures):
    t = " ".join(textures).lower()
    return any(k in t for k, d in BREAKS)


def _nice(tex):
    t = tex
    if len(t) > 3 and t[2] == "_" and t[:2].isalpha():
        t = t[3:]
    t = t.replace("_", " ")
    return t[:1].upper() + t[1:]


# ------------------------------------------------------------------------------------------------ part effects
# what a stock arena's scripts do to its parts (sobj id = part id), as the arena builder's part flags
FX_NATIVES = {774: "scroll", 776: "billboard", 780: "nozwrite", 782: "pulse", 785: "fire", 825: "spin", 987: "layer"}


def stock_part_fx(path):
    """{part id: {flag: value}} from every literal call of the effect natives in the arena's script module.
    fire: only the flames the game takes from gameart (types 0 / 1 = SINGLEFIRE); the others (Portal's bolts,
    Lower Mines' pine cones, the Krypt's fire) use pictures of their own arena and are left out"""
    import arena_prefab
    import mko
    BAB = 0xBABABABA
    fl = lambda v: round(struct.unpack("<f", struct.pack("<I", v))[0], 6)
    try:
        src = arena_prefab.Source(path)
    except Exception:          # noqa: BLE001
        return {}
    code = bytes(src.m.code)
    out = {}
    for fi in sorted(src.fname):
        cw = src.m.funcs[fi - 1][1]
        for w, nat, iid, args in mko.instructions(code, cw):
            if nat is None:
                break
            if nat not in FX_NATIVES or not args or args[0] >= 0x1000 or (BAB in args and nat != 785):
                continue
            a = [0 if v == BAB else v for v in args]
            d = out.setdefault(a[0], {})
            k = FX_NATIVES[nat]
            if nat == 774:
                d[k] = [fl(v) for v in a[1:5]]
            elif nat == 825:
                d[k] = [fl(v) for v in a[1:4]]
            elif nat == 782:
                d[k] = [a[1], fl(a[2]), a[3], fl(a[4])] if len(a) >= 5 else None
            elif nat == 785:
                if len(a) >= 5 and a[4] in (0, 1):
                    o = a[1] - 1
                    d[k] = [bytes(src.m.s4c[o:o + 40]).split(b"\0")[0].decode("latin1"), fl(a[2]), a[4]]
            elif nat == 987:
                d[k] = a[1]
            else:
                d[k] = True
            if d.get(k) is None:
                d.pop(k, None)
            if not d:
                out.pop(a[0])
    return out


def fx_words(fx):
    """short words for the editor: fire, scrolls, spins, glows"""
    w = []
    for k, t in (("fire", "fire"), ("scroll", "scrolls"), ("spin", "spins"), ("pulse", "glows")):
        if fx and fx.get(k):
            w.append(t)
    return w


# ------------------------------------------------------------------------------------------------ catalogue
def make_catalogue(game, out=CATALOGUE, log=print):
    import numpy as np
    import arena_model as am
    import project
    rows = []
    for title, ssf, mko in project.stock_arenas(game):
        if ssf in SKIP:
            continue
        try:
            A = am.Arena(os.path.join(game, "orig", "mkd", "art", ssf))
        except Exception as e:      # noqa: BLE001
            log("%s: %s" % (ssf, e))
            continue
        seen = set()
        pfx = stock_part_fx(os.path.join(game, "orig", "mkd", "art", ssf))
        names = ONLY_MODELS.get(ssf) or ["BACKGROUND"] + sorted(n for n in A.models if n != "BACKGROUND" and
                                                                   not any(k in n.upper() for k in NOT_PROPS))
        for mname in names:
            M = A.models.get(mname)
            if M is None or isinstance(M, Exception):
                continue
            if any(getattr(g, "stride", 0) in (86, 78, 74, 22) for g in M.geos):     # skinned: a body, not a prop
                continue
            W = am.world(M.frames)
            parts, atoms = {}, {}
            for ai, at in enumerate(M.atoms):
                pid = (at["part"] & 0xFFF) if mname == "BACKGROUND" else -1
                g = M.geos[at["geo"]]
                if not getattr(g, "pos", None):
                    continue
                R, P = W[at["frame"]]
                wp = np.asarray(g.pos) @ np.asarray(R).reshape(3, 3) + np.asarray(P)
                tx = {m["tex"] for m in g.mats if m.get("tex")}
                for d in (parts.setdefault(pid, {"lo": wp.min(0), "hi": wp.max(0), "nv": 0, "tex": set(), "atoms": []}),):
                    d["lo"], d["hi"] = np.minimum(d["lo"], wp.min(0)), np.maximum(d["hi"], wp.max(0))
                    d["nv"] += len(wp)
                    d["tex"] |= tx
                    d["atoms"].append(ai)
                atoms[ai] = {"lo": wp.min(0), "hi": wp.max(0), "nv": len(wp), "tex": tx}
            cands = []
            for pid, d in sorted(parts.items()):
                ext = d["hi"] - d["lo"]
                if mname != "BACKGROUND":
                    cands.append(("%X" % max(pid, 0), pid, d))
                elif pid != 0 and 0.2 <= max(ext) <= 12.0 and (d["nv"] >= 12 or fx_words(pfx.get(pid))):
                    cands.append(("%X" % pid, pid, d))
                elif len(d["atoms"]) > 1 or pid == 0:
                    # the scenery's loose pieces (part 0) and groups too big as a whole: one prop per atomic
                    for ai in d["atoms"]:
                        a = atoms[ai]
                        e = a["hi"] - a["lo"]
                        if 0.15 <= max(e) <= 9.0 and a["nv"] >= 12:
                            cands.append(("@%d" % ai, pid, a))
            for sel, pid, d in cands:
                ext = d["hi"] - d["lo"]
                tex = sorted(d["tex"])
                fx = pfx.get(pid, {}) if mname == "BACKGROUND" else {}
                dk = (tuple(tex), tuple(round(float(x), 1) for x in sorted(ext)), d["nv"], json.dumps(fx, sort_keys=True))
                if dk in seen:                      # 16 torches, 36 rails: one of each
                    continue
                seen.add(dk)
                label = _nice(mname) if mname != "BACKGROUND" else (_nice(tex[0]) if tex else "part %s" % sel)
                at = ("Konquest " + title[3:6]) if title.startswith("KQ_") else title.title().replace("'S", "'s")
                key = "%s:%s:%s" % (ssf, mname, sel)
                rows.append({"key": key, "arena": at, "pack": ssf,
                             "model": mname, "part": pid, "label": label, "size": [round(float(x), 2) for x in ext],
                             "verts": d["nv"], "textures": tex, "breaks": stock_breakable(tex) or key in STOCK_BROKEN,
                             "debris": default_debris(tex), "broken": STOCK_BROKEN.get(key, ""),
                             "fx": fx, "anim": fx_words(fx)})
        log("%s: %d props" % (title, sum(1 for r in rows if r["pack"] == ssf)))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(rows, open(out, "w"), indent=0)
    return rows


_CAT = None


def catalogue():
    global _CAT
    if _CAT is None:
        _CAT = json.load(open(CATALOGUE)) if os.path.exists(CATALOGUE) else []
    return _CAT


def entry(key):
    return next((r for r in catalogue() if r["key"] == key), None)


# ------------------------------------------------------------------------------------------------ geometry
_GEO = {}


def _picker(mname, sel):
    """which atomics of the model a prop is: "<part hex>" (BACKGROUND part / whole extra model) or "@<atomic #>" """
    if sel.startswith("@"):
        k = int(sel[1:])
        return lambda ai, at: ai == k
    part = int(sel, 16)
    if mname != "BACKGROUND":
        return lambda ai, at: True
    return lambda ai, at: (at["part"] & 0xFFF) == part


def stock_geometry(game, key):
    """(parts [{pos, nrm, col, uv, tris, image, tex, blend}] in the stock arena's space, lo, hi)"""
    if key in _GEO:
        return _GEO[key]
    import numpy as np
    import arena_model as am
    from PIL import Image
    pack, mname, sel = key.split(":")
    want = _picker(mname, sel)
    A = am.Arena(os.path.join(game, "orig", "mkd", "art", pack))
    M = A.models[mname]
    W = am.world(M.frames)
    out = []
    for ai, at in enumerate(M.atoms):
        if not want(ai, at):
            continue
        g = M.geos[at["geo"]]
        if not getattr(g, "pos", None):
            continue
        R, P = W[at["frame"]]
        Rm = np.array(R, float).reshape(3, 3)
        pos = np.array(g.pos, float) @ Rm + np.asarray(P, float)
        nrm = np.array(g.nrm, float) @ Rm if g.nrm else np.tile([0.0, 1.0, 0.0], (len(pos), 1))
        col = np.array(g.col, float) / 255.0 if getattr(g, "col", None) else np.ones((len(pos), 4))
        uv = np.array(g.uv0, float) if getattr(g, "uv0", None) else np.zeros((len(pos), 2))
        for mi, tris in am.triangles(g):
            if not tris or mi >= len(g.mats):
                continue
            tex = g.mats[mi]["tex"]
            img = None
            if tex in A.textures:
                try:
                    w, h, px = am.texture_rgba(A.textures[tex])
                    img = Image.frombytes("RGBA", (w, h), px)
                except Exception:      # noqa: BLE001
                    img = None
            blend = img is not None and bool((np.array(img)[:, :, 3] < 128).mean() > 0.05)
            c = col.copy()
            c[:, 3] = 1.0
            out.append({"pos": pos, "nrm": nrm, "col": c, "uv": uv, "tris": np.array(tris, np.int64), "tex": tex or "prop",
                        "image": img if img is not None else Image.new("RGBA", (8, 8), (180, 180, 180, 255)),
                        "blend": blend})
    if not out:
        raise ValueError("prop %s has no geometry" % key)
    a = np.concatenate([p["pos"] for p in out])
    _GEO[key] = (out, a.min(0), a.max(0))
    return _GEO[key]


def placement(pr_floor, p, lo, hi):
    """4x4 (column vectors) from the stock arena's space to the arena: the prop's bottom middle -> (x, floor+y, z),
    turned by `turn` degrees about y (as the editor's models), scaled"""
    import numpy as np
    s = float(p.get("scale", 1.0) or 1.0)
    t = math.radians(float(p.get("turn", 0.0)))
    c, sn = math.cos(t), math.sin(t)
    anchor = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
    X = np.eye(4)
    X[:3, :3] = np.array([[c, 0, sn], [0, 1, 0], [-sn, 0, c]]) * s
    X[:3, 3] = np.array([float(p.get("x", 0)), pr_floor + float(p.get("y", 0)), float(p.get("z", 0))]) - X[:3, :3] @ anchor
    return X


def preview_parts(game, p, n, floor=0.0):
    """the prop where it will be, for the editor's 3D view"""
    import numpy as np
    parts, lo, hi = stock_geometry(game, p["prop"])
    X = placement(floor, p, lo, hi)
    out = []
    for q in parts:
        d = dict(q, pos=q["pos"] @ X[:3, :3].T + X[:3, 3], nrm=q["nrm"] @ X[:3, :3].T, name="prop_%d_%s" % (n, q["tex"]))
        d.pop("blend", None)            # (the 3D view keeps "blend" parts on the floor: arena weapons' squares)
        out.append(d)
    return out


def box(p, floor=0.0, game=None):
    """(x0, z0, x1, z1, y0, y1, turn radians for trap_zone) of a placed prop"""
    e = entry(p["prop"])
    if e:
        sx, sy, sz = e["size"]
    else:
        parts, lo, hi = stock_geometry(game, p["prop"])
        sx, sy, sz = (hi - lo)
    s = float(p.get("scale", 1.0) or 1.0)
    x, z, y0 = float(p.get("x", 0)), float(p.get("z", 0)), floor + float(p.get("y", 0))
    hw, hd = max(0.15, sx * s / 2), max(0.15, sz * s / 2)
    return (x - hw, z - hd, x + hw, z + hd, y0, y0 + max(0.3, sy * s), -math.radians(float(p.get("turn", 0.0))))


# ------------------------------------------------------------------------------------------------ build
def export_glb(game, props, out, floor=0.0, log=print):
    """the stock parts / models of every prop as parts of their own (PART_BASE + n), placed, in one .glb"""
    import numpy as np
    import arena_gltf
    import arena_model as am
    from gltf_io import read_glb, write_glb
    import arena_prefab as ap
    if not props:
        return None
    tmp = []
    jobs = []
    for n, p in enumerate(props):
        jobs.append((p["prop"], p, PART_BASE + n, p.get("name", "PROP_%d" % n), "PROP%d" % n))
        if p.get("breakable") and p.get("broken"):
            jobs.append((p["broken"], p, BROKEN_BASE + n,
                         p.get("name", "PROP_%d" % n) + "_BROKEN", "PROP%dB" % n))
    for n, (key, p, pid, pname, nname) in enumerate(jobs):
        pack, mname, sel = key.split(":")
        want = _picker(mname, sel)
        A = am.Arena(os.path.join(game, "orig", "mkd", "art", pack))
        M = copy.copy(A.models[mname])
        M.atoms = [at for ai, at in enumerate(M.atoms) if want(ai, at)]
        A.models = {mname: M}
        A.collision = []
        ex = arena_gltf.Exporter(A)
        kids = ex.doc["scenes"][0]["nodes"]
        ex.model(mname, M, kids)
        _, lo, hi = stock_geometry(game, key)
        X = placement(floor, p, lo, hi)
        for i in kids:
            nd = ex.doc["nodes"][i]
            e = nd["extras"]["mkd"]
            e.pop("keep", None)
            e.pop("geo", None)
            e["model"] = "BACKGROUND"
            e["part"] = "0x%X" % pid
            e["prop"] = pname
            e.pop("matfx", None)
            for k in ("scroll", "billboard", "nozwrite", "pulse", "fire", "spin", "layer"):
                e.pop(k, None)
            ce = entry(key) or {}
            for k, v in (ce.get("fx") or {}).items():   # drawing flags always, the moving ones if wanted
                if p.get("animated", True) or k in ("billboard", "nozwrite", "layer"):
                    e[k] = v
            nd["name"] = "%s_%s" % (nname, nd["name"].split("_part", 1)[0])
            m = np.array(nd["matrix"], float).reshape(4, 4)      # row-vector form (column-major storage)
            nd["matrix"] = [float(v) for v in (m @ X.T).reshape(-1)]
        for k in ("textures", "images"):
            if not ex.doc[k]:
                del ex.doc[k]
        ex.doc["buffers"] = [{"byteLength": len(ex.buf.data)}]
        ex.doc["bufferViews"], ex.doc["accessors"] = ex.buf.views, ex.buf.accessors
        t = "%s.%d.glb" % (out, n)
        arena_gltf.write_glb(t, ex.doc, bytes(ex.buf.data))
        tmp.append(t)
    cur = tmp[0]
    for t in tmp[1:]:
        ap.merge_glb(cur, t, cur)
    os.replace(cur, out)
    for t in tmp[1:]:
        os.remove(t)
    log("props: %d placed" % len(props))
    return out


def zone_lines(props, floor=0.0, game=None):
    out = []
    for n, p in enumerate(props):
        if not (p.get("solid") or p.get("breakable")):
            continue
        x0, z0, x1, z1, y0, y1, turn = box(p, floor, game)
        opts = []
        if abs(turn) > 1e-4:
            opts.append("turn=%.4f" % turn)
        if p.get("breakable"):
            d = DEBRIS.get(p.get("debris") or "Stone chunks") or DEBRIS["Stone chunks"]
            k = int(p.get("pieces", 8))
            if k > 0:
                opts.append("debris=%s,%d,%.3f" % (d[1], k, d[2] * max(0.5, float(p.get("scale", 1.0) or 1.0))))
            if p.get("broken"):
                opts.append("show=%X" % (BROKEN_BASE + n))
        out.append("trap_zone = %s %.3f %.3f %.3f %.3f %.3f %.3f %.3f %s %X%s" % (
            "wall" if p.get("breakable") else "block", x0, z0, x1, z1, y0, y1,
            float(p.get("damage", 0.08)) if p.get("breakable") else 0.0, (p.get("name") or "PROP%d" % n).replace(" ", "_"),
            PART_BASE + n, "".join(" " + o for o in opts)))
    return out


def debris_models(props):
    out = []
    for p in props:
        if p.get("breakable") and int(p.get("pieces", 8)) > 0:
            d = DEBRIS.get(p.get("debris") or "Stone chunks") or DEBRIS["Stone chunks"]
            if (d[0], d[1]) not in out:
                out.append((d[0], d[1]))
    return out


def add_debris(game, pack_path, props, log=print):
    """the debris models the props need -> the built arena pack's model section (after its last model; their
    textures appended and the models' texture range words re-pointed); a name the pack has already is kept"""
    import ces
    import add_special
    import da_arena
    import arena_prefab as ap
    want = debris_models(props)
    if not want:
        return
    data = open(pack_path, "rb").read()
    tops = ces.top_chunks(data)
    ours = add_special.sec_items(tops[0][1])
    have = {n.upper() for t, n, b in ours}
    n3 = sum(1 for t, n, b in ours if t == 3)
    new4, new3 = [], []
    for pack, name in want:
        if name.upper() in have:
            continue
        src = add_special.sec_items(ces.top_chunks(open(os.path.join(game, "orig", "mkd", "art", pack), "rb").read())[0][1])
        it = next(((t, n, b) for t, n, b in src if t == 4 and n.upper() == name.upper()), None)
        if it is None:
            log("debris %s: not in %s" % (name, pack))
            continue
        s3 = [b for t, n, b in src if t == 3]
        t, n, b = it
        a, z = struct.unpack_from("<II", b, 0)
        if a <= z < len(s3):
            first = n3 + len(new3)
            for k in range(a, z + 1):
                new3.append((3, "%s_TX%d" % (name[:18], k), s3[k]))
            b = struct.pack("<II", first, first + z - a) + b[8:]
        new4.append((4, name, b))
        have.add(name.upper())
    if not new4:
        return
    last4 = max((i for i, (t, n, b) in enumerate(ours) if t == 4), default=len(ours) - 1)
    items = ours[:last4 + 1] + new4 + ours[last4 + 1:] + new3
    model = bytearray(da_arena.section(items))
    model[12:16] = tops[0][1][12:16]
    secs = [(tops[0][0], bytes(model))] + [(k, c) for k, c in tops[1:]]
    open(pack_path, "wb").write(ap._ssf(data, secs))
    log("debris models: %s" % ", ".join(n for t, n, b in new4))


def main(a):
    if len(a) >= 2 and a[0] == "catalogue":
        rows = make_catalogue(a[1], a[2] if len(a) > 2 else CATALOGUE)
        print("%d props" % len(rows))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
