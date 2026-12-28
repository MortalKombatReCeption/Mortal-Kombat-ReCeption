#!/usr/bin/env python3
"""Arena editor projects and the mod they build.

A project = <game>/arena_projects/<id>/:
  project.json   name, source, music, events, mod details
  scene.glb      the model (arena_gltf.py) and its markers: collision, trap zones, start points (arena_scene.py),
                 edited in the app or in Blender (tools/arena/blender)
  picture.png    the arena select picture (default: the game folder's test_arena.png)
  music.*        the arena's own music, if any

Sources: "stock" (an arena of the game: the copy keeps every section of its pack, named like the stock pack's, so
its script, animations and death traps still work), "mod" (an arena of an installed mod), "model" (OBJ / glTF: a new
arena on Katakombs' script module) and "new" (an empty floor).
Build = mods/arena_<id>/ with mod.ini, files/art/arena_<id>.ssf, arenas/<id>.ini, arenas/<id>.png, music.

  project.py list <game>                       arenas a project can start from
  project.py new <game> <id> <source> [name]   source = stock:<pack.ssf> | mod:<mod>/<arena ini> | <model.obj/.glb>
  project.py build <game> <id>
"""
import json
import math
import os

import numpy as np
import re
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "editor"), os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]
import arena_build     # noqa: E402
import arena_gltf      # noqa: E402
import arena_music     # noqa: E402

STAGE_TABLE, SELECT_LIST = 0x3E4B00, 0x3F9000
STOCK_MUSIC = list(arena_music.MUSIC_BANK)
TRAP_KINDS = ("edge", "hazard", "wall")
# the event list: when -> what (arguments in brackets)
EVENT_WHEN = {"round_start": "a round starts", "every": "every N seconds [seconds]",
              "in_zone": "a fighter stands in a zone [trap / zone name]", "low_health": "a fighter's health drops below [0-1]",
              "wall_hit": "a fighter is thrown into a wall"}
EVENT_DO = {"show_part": "show a part [part id]", "hide_part": "hide a part [part id]",
            "scroll_part": "scroll a part's texture [part id, u, v]", "sound": "play a sound [sound id]",
            "shake": "shake the camera [strength]", "damage": "hurt the fighter [amount 0-1]"}
# "call the arena's C script" was retired with mod code (Dec 25 2026); old projects' call events are left out


def slug(s):
    return re.sub(r"[^a-z0-9_]+", "_", s.lower()).strip("_")[:24] or "arena"


def projects_dir(game):
    return os.path.join(game, "arena_projects")


def mods_dir(game):
    return os.path.join(game, "mods")


def art_dir(game):
    return os.path.join(game, "orig", "mkd", "art")


# ------------------------------------------------------------------ what a project can start from
def stock_arenas(game):
    """[(title, pack .ssf, module .mko)] of the game's stage table, select-list names where it has them"""
    import xbe_tables
    xbe = os.path.join(game, "orig", "mkd", "default.xbe")
    if not os.path.exists(xbe):
        return []
    x = xbe_tables.Xbe(xbe)
    names = {}
    for i in range(22):
        sid, nm = x.u32(SELECT_LIST + 16 * i), x.u32(SELECT_LIST + 16 * i + 4)
        if nm:
            names[sid] = x.str(nm)
    out, seen = [], set()
    for sid in range(35):
        pk, mod = x.u32(STAGE_TABLE + 16 * sid), x.u32(STAGE_TABLE + 16 * sid + 4)
        if not pk or not mod:
            continue
        ssf, secs = x.pack(pk)
        if not ssf or ssf.lower() in seen or not os.path.exists(os.path.join(art_dir(game), ssf)):
            continue
        seen.add(ssf.lower())
        out.append((names.get(sid) or os.path.splitext(ssf)[0].upper(), ssf, x.str(mod)))
    return out


def parse_ini(path):
    keys, lines = {}, []
    for ln in open(path, encoding="latin1"):
        s = ln.split(";")[0].strip()
        if "=" in s and not s.startswith("["):
            k, v = [p.strip() for p in s.split("=", 1)]
            keys.setdefault(k, v)
            lines.append((k, v))
    return keys, lines


def mod_arenas(game):
    """[(title, mod id, ini path, keys)] of installed mods' arenas that bring their own pack (file =)"""
    out = []
    md = mods_dir(game)
    for mod in sorted(os.listdir(md)) if os.path.isdir(md) else ():
        inis = []
        if os.path.exists(os.path.join(md, mod, "arena.ini")):
            inis.append(os.path.join(md, mod, "arena.ini"))
        ad = os.path.join(md, mod, "arenas")
        if os.path.isdir(ad):
            inis += [os.path.join(ad, f) for f in sorted(os.listdir(ad)) if f.endswith(".ini") and not f.startswith("-")]
        for ini in inis:
            try:
                keys, _ = parse_ini(ini)
            except OSError:
                continue
            if keys.get("file") and not mod.startswith("arena_ed_"):
                out.append((keys.get("name", "?"), mod, ini, keys))
    return out


# ------------------------------------------------------------------ projects
class Project:
    def __init__(self, game, pid):
        self.game, self.id = game, pid
        self.dir = os.path.join(projects_dir(game), pid)
        self.data = json.load(open(self.path("project.json"))) if os.path.exists(self.path("project.json")) else {}
        d = self.data
        d.setdefault("id", pid)
        d.setdefault("name", pid.replace("_", " ").upper())
        d.setdefault("source", {"kind": "new"})
        d.setdefault("music", {"kind": "stock", "name": "courtyard"})
        d.setdefault("events", [])
        d.setdefault("mod", {"version": "1.0", "author": "", "description": ""})

    def path(self, *p):
        return os.path.join(self.dir, *p)

    @property
    def scene(self):
        return self.path("scene.glb")

    @property
    def mod_id(self):
        return "arena_ed_" + self.id

    def save(self):
        os.makedirs(self.dir, exist_ok=True)
        json.dump(self.data, open(self.path("project.json"), "w"), indent=1)

    def picture(self):
        p = self.path("picture.png")
        if os.path.exists(p):
            return p
        for c in (os.path.join(self.game, "test_arena.png"), os.path.join(HERE, "test_arena.png")):
            if os.path.exists(c):
                return c
        return None

    def code_file(self):
        return self.path("code", self.id + ".c")

    def source_pack(self):
        """the .ssf the scene was made from (None for a new arena)"""
        s = self.data["source"]
        if s["kind"] == "stock":
            return os.path.join(art_dir(self.game), s["pack"])
        if s["kind"] == "mod":
            ini_dir = os.path.dirname(s["ini"])
            root = os.path.dirname(ini_dir) if os.path.basename(ini_dir) == "arenas" else ini_dir
            return os.path.join(root, "files", s["file"])
        return None


def floor_texture(path, n=128):
    """grey stone tiles for an empty arena's floor"""
    from PIL import Image, ImageDraw
    import random
    rnd = random.Random(7)
    im = Image.new("RGB", (n, n), (92, 90, 86))
    d = ImageDraw.Draw(im)
    for y in range(n):
        for x in range(n):
            v = rnd.randint(-9, 9)
            im.putpixel((x, y), (92 + v, 90 + v, 86 + v))
    h = n // 2
    for k in (0, h):
        d.line([(0, k), (n, k)], fill=(52, 50, 48), width=2)
        d.line([(k, 0), (k, n)], fill=(52, 50, 48), width=2)
    im.save(path)


def list_projects(game):
    d = projects_dir(game)
    return sorted(p for p in os.listdir(d) if os.path.exists(os.path.join(d, p, "project.json"))) if os.path.isdir(d) else []


def new_project(game, pid, source, name=None, log=print):
    """source: "stock:<pack.ssf>", "mod:<arena ini path>", a model file (.obj / .glb / .gltf), or "new" """
    pid = slug(pid)
    pr = Project(game, pid)
    if os.path.exists(pr.path("project.json")):
        raise ValueError("a project called %s exists already" % pid)
    os.makedirs(pr.dir, exist_ok=True)
    d = pr.data
    if source.startswith("stock:"):
        pack = source[6:]
        row = next((r for r in stock_arenas(game) if r[1].lower() == pack.lower()), None)
        if not row:
            raise ValueError("no stock arena %s" % pack)
        d["source"] = {"kind": "stock", "pack": row[1], "module": row[2]}
        d["name"] = name or "MY " + row[0]
        d["music"] = {"kind": "own"}
        arena_gltf.export(os.path.join(art_dir(game), row[1]), pr.scene)
    elif source.startswith("mod:"):
        ini = source[4:]
        keys, lines = parse_ini(ini)
        d["source"] = {"kind": "mod", "ini": ini, "file": keys["file"], "module": keys.get("module", ""),
                       "extra": [(k, v) for k, v in lines if k not in ("name", "file", "pack", "module", "image", "music")]}
        d["name"] = name or "MY " + keys.get("name", pid).upper()
        d["music"] = {"kind": "stock", "name": keys["music"]} if keys.get("music") else {"kind": "own"}
        arena_gltf.export(pr.source_pack(), pr.scene)
        img = os.path.join(os.path.dirname(ini), keys.get("image", ""))
        if keys.get("image") and os.path.isfile(img):
            shutil.copyfile(img, pr.path("picture.png"))
    elif source == "new":
        d["source"] = {"kind": "new"}
        d["name"] = name or pid.replace("_", " ").upper()
        tmp = pr.path("floor.obj")
        floor_texture(pr.path("floor_tiles.png"))
        open(pr.path("floor.mtl"), "w").write("newmtl floor_tiles\nmap_Kd floor_tiles.png\n")
        open(tmp, "w").write("mtllib floor.mtl\nv -12 0 12\nv 12 0 12\nv 12 0 -12\nv -12 0 -12\n"
                             "vt 0 0\nvt 6 0\nvt 6 6\nvt 0 6\nvn 0 1 0\nusemtl floor_tiles\nf 1/1/1 2/2/1 3/3/1 4/4/1\n")
        arena_gltf.obj_to_glb(tmp, pr.scene)
        for f in ("floor.obj", "floor.mtl", "floor_tiles.png"):
            os.remove(pr.path(f))
    else:
        ext = os.path.splitext(source)[1].lower()
        d["source"] = {"kind": "model", "file": os.path.basename(source)}
        d["name"] = name or pid.replace("_", " ").upper()
        if ext == ".obj":
            arena_gltf.obj_to_glb(source, pr.scene)
        elif ext == ".glb":
            shutil.copyfile(source, pr.scene)
        else:
            raise ValueError("models: .obj or .glb")
    pr.save()
    log("project %s made (%s)" % (pid, d["source"]["kind"]))
    return pr


# ------------------------------------------------------------------ death-trap prefabs
def prefab_list(game):
    """[(pack, arena title, trap id, trap name)] of the stock arenas' traps"""
    import arena_prefab
    return [(ssf, title, tid, name) for ssf, title, tid, name, c in arena_prefab.catalogue(art_dir(game))]


def add_prefab(pr, pack, tid, log=print):
    """put a stock arena's trap into the project: its parts into the scene (tagged), its name into project.json"""
    import arena_prefab
    if pr.data["source"]["kind"] not in ("new", "model"):
        raise ValueError("death traps can be added to new arenas and imported models only "
                         "(an arena copied from another one keeps that arena's own script)")
    pf = pr.data.setdefault("prefabs", {})
    if pf.get("traps") and pf.get("source", "").lower() != pack.lower():
        raise ValueError("this arena already has traps of %s: all its traps must come from one arena" % pf["source"])
    if tid in pf.get("traps", []):
        raise ValueError("this trap is in the arena already")
    src = arena_prefab.Source(os.path.join(art_dir(pr.game), pack))
    t = arena_prefab.find_trap(src, tid)
    funcs, stmts, parts = src.select(t)
    have = set()
    for p in pf.get("parts", []):
        have.add(int(p, 16))
    new = sorted(set(parts) - have)
    below, cols = None, []
    lv = src.levels()
    for k in t.get("levels", []):
        # a lower floor: its meshes that carry no part id and its collision come along
        below = arena_prefab.f32(lv[0][0][0]) - 0.5
        cols += src.level_collision(k)
    if new or cols:
        tmp = pr.path("prefab.tmp.glb")
        arena_prefab.export_parts(src.path, set(new), tmp, tid, below=below, collision=cols)
        arena_prefab.merge_glb(pr.scene, tmp, pr.scene)
        os.remove(tmp)
    if cols:
        pf.setdefault("cols", {})[tid] = arena_prefab.col_boxes(cols)
    pf["source"] = pack
    pf.setdefault("traps", []).append(tid)
    pf["parts"] = sorted({"%X" % x for x in have | set(parts)})
    pf.setdefault("names", {})[tid] = t["name"]
    pr.save()
    log("trap %s added: %d parts" % (t["name"], len(new)))
    return t


def prefab_floor(pr):
    """floor height of the project's traps' arena (Hell's Foundry 5, Netherbelly 4.75; most 0), or None"""
    import arena_prefab
    pf = pr.data.get("prefabs") or {}
    if not pf.get("traps"):
        return None
    src = arena_prefab.Source(os.path.join(art_dir(pr.game), pf["source"]))
    lv = src.levels()
    return round(arena_prefab.f32(lv[0][0][0]), 3) if lv else 0.0


def floor_height(pr):
    return float(pr.data.get("floor_height", 0.0))


def set_floor_height(pr, h, log=print):
    """raise / lower everything of the project's own so its floor is at height h (see move_arena)"""
    return move_arena(pr, 0.0, float(h) - floor_height(pr), 0.0, 0, log=log)


def move_arena(pr, dx, dy, dz, turn=0, log=print):
    """move (and turn, in steps of 90 degrees about the middle x 0 z 0) everything of the project's own: models,
    collision volumes, trap zones, start points. The parts and collision of death-trap prefabs stay where their
    stock arena has them (their script, zones and camera only work there): this is how a trap is fitted into an
    arena. dy also goes into floor_height (the build writes it into the module's first floor record)."""
    import arena_scene
    turn = int(round(turn / 90.0)) * 90 % 360
    if abs(dx) < 1e-9 and abs(dy) < 1e-9 and abs(dz) < 1e-9 and not turn:
        return 0.0
    a = math.radians(turn)
    c, sn = round(math.cos(a)), round(math.sin(a))

    def P(x, y, z):          # same turn as arena_scene.Edit: x' = c x + s z, z' = -s x + c z
        return (c * x + sn * z + dx, y + dy, -sn * x + c * z + dz)
    sd = arena_scene.SceneData(pr.scene)
    pf = pr.data.get("prefabs") or {}
    boxes = [b for v in (pf.get("cols") or {}).values() for b in v]

    def is_prefab_col(v):
        q = np.array([p for qq in v.quads for p in qq], float)
        lo, hi = q.min(0), q.max(0)
        return any(int(vid) == v.id and np.allclose(lo, b_lo, atol=1e-3) and np.allclose(hi, b_hi, atol=1e-3)
                   for vid, b_lo, b_hi in boxes)
    n = 0
    for key in sd.groups:
        if sd.prefab_of(key):
            continue
        ed = sd.edit(key)
        p = sd.pivot(key)
        w = np.array(P(*(p + np.array(ed.t))))
        ed.t = [float(w[0] - p[0]), float(w[1] - p[1]), float(w[2] - p[2])]
        ed.turn = (ed.turn + turn) % 360
        n += 1
    for v in sd.volumes:
        if not is_prefab_col(v):
            v.quads = [[P(*pt) for pt in q] for q in v.quads]
    for t in sd.traps:
        a0, b0 = P(t.x0, t.y0, t.z0), P(t.x1, t.y1, t.z1)
        t.x0, t.y0, t.z0 = a0
        t.x1, t.y1, t.z1 = b0
    sd.spawns = {k: P(*p) for k, p in sd.spawns.items()}
    if n:
        arena_scene.save_models(pr.scene, sd)
    arena_scene.save_markers(pr.scene, sd.volumes, sd.traps, sd.spawns)
    pr.data["floor_height"] = round(floor_height(pr) + dy, 4)
    pr.save()
    log("arena moved %.2f %.2f %.2f, turned %d (%d models)" % (dx, dy, dz, turn, n))
    return dy


def prefab_moved(pr):
    """[group key] of death-trap models that are no longer where their stock arena has them (moved, turned,
    resized or hidden in the editor): the trap's script, zones and camera only work at its own place"""
    import arena_prefab
    import arena_scene
    pf = pr.data.get("prefabs") or {}
    if not pf.get("traps"):
        return []
    sd = arena_scene.SceneData(pr.scene)
    src = arena_prefab.Source(os.path.join(art_dir(pr.game), pf["source"]))
    parts = set()
    for tid in pf["traps"]:
        parts |= set(src.select(arena_prefab.find_trap(src, tid))[2])
    tmp = pr.path("prefab_check.tmp.glb")
    try:
        arena_prefab.export_parts(src.path, parts, tmp, "check")
        ref = arena_scene.SceneData(tmp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    bad = []
    for k in sd.groups:
        if not sd.prefab_of(k):
            continue
        if sd.removed(k):
            bad.append(k)
            continue
        if k in ref.groups:
            a = np.concatenate([p[1] for p in sd.parts if p[6] in set(sd.groups[k])])
            b = np.concatenate([p[1] for p in ref.parts if p[6] in set(ref.groups[k])])
            if a.shape != b.shape or not np.allclose(np.sort(a, 0), np.sort(b, 0), atol=0.02):
                bad.append(k)
    return bad


def prefab_offset(pr):
    """(dx, dy, dz) the project's death-trap models were moved by (median over the moved models), or None"""
    import arena_prefab
    import arena_scene
    pf = pr.data.get("prefabs") or {}
    if not pf.get("traps"):
        return None
    sd = arena_scene.SceneData(pr.scene)
    src = arena_prefab.Source(os.path.join(art_dir(pr.game), pf["source"]))
    parts = set()
    for tid in pf["traps"]:
        parts |= set(src.select(arena_prefab.find_trap(src, tid))[2])
    tmp = pr.path("prefab_check.tmp.glb")
    try:
        arena_prefab.export_parts(src.path, parts, tmp, "check")
        ref = arena_scene.SceneData(tmp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    d = []
    for k in sd.groups:
        if sd.prefab_of(k) and k in ref.groups and not sd.removed(k):
            a = np.concatenate([p[1] for p in sd.parts if p[6] in set(sd.groups[k])]).astype(float)
            b = np.concatenate([p[1] for p in ref.parts if p[6] in set(ref.groups[k])]).astype(float)
            if a.shape == b.shape and np.all(np.abs(a) < 1e6):
                d.append(a.mean(0) - b.mean(0))
    if not d:
        return None
    return tuple(float(x) for x in np.median(np.array(d), 0))


def fix_prefabs(pr, keep_place=True, log=print):
    """put the death traps' models back where their script needs them; keep_place: then move the project's own
    arena by the opposite amount, so the trap stays at the spot of the map where it was put"""
    off = prefab_offset(pr) if keep_place else None
    reset_prefabs(pr, log=log)
    if off and max(abs(off[0]), abs(off[2])) > 0.01:
        move_arena(pr, -off[0], -off[1] if abs(off[1]) > 0.05 else 0.0, -off[2], log=log)
    return off


def reset_prefabs(pr, log=print):
    """put every death trap back as its stock arena has it (takes them out and adds them again)"""
    pf = pr.data.get("prefabs") or {}
    traps, pack = list(pf.get("traps", [])), pf.get("source")
    for t in traps:
        remove_prefab(pr, t)
    for t in traps:
        add_prefab(pr, pack, t, log=log)
    return len(traps)


def remove_prefab(pr, tid):
    """take a trap out again; the parts it shares with the project's other traps stay"""
    import arena_prefab
    pf = pr.data.get("prefabs") or {}
    if tid not in pf.get("traps", []):
        return 0
    keep = [t for t in pf["traps"] if t != tid]
    n = 0
    for t in pf["traps"]:
        n += arena_prefab.remove_from_scene(pr.scene, t, pr.scene, (pf.get("cols") or {}).get(t, ()))
    pack = pf["source"]
    pr.data.pop("prefabs", None)
    for t in keep:
        add_prefab(pr, pack, t, log=lambda *a: None)
    pr.save()
    return n


def prefab_zones(pr):
    """[(trap name, slot, cx, cy, cz, width, depth, angle, radius, kind)] of the project's traps (for the views);
    kind 'box', 'circle' or 'ring_out' (the trap fires when a fighter is knocked OUT of the circle)"""
    import arena_prefab
    pf = pr.data.get("prefabs") or {}
    if not pf.get("traps"):
        return []
    src = arena_prefab.Source(os.path.join(art_dir(pr.game), pf["source"]))
    out = []
    for tid in pf["traps"]:
        t = arena_prefab.find_trap(src, tid)
        for z in t["zones"]:
            out.append((t["name"], z["slot"]) + src.zone_geometry(z) + (src.zone_kind(z),))
    return out


# ------------------------------------------------------------------ build
def rename_sec_in_module(mko, old_sec, new_sec):
    """the module's *_data names its model section: point it at the new name"""
    import mko_write
    m = mko_write.Module(mko)
    o = m.s4c.find(old_sec.encode() + b"\0")
    if o < 0:
        return mko
    while len(m.s4c) % 16:
        m.s4c += b"\0"
    no = len(m.s4c) + 1
    m.s4c += new_sec.encode() + b"\0"
    while len(m.s4c) % 16:
        m.s4c += b"\0"
    for p in m.procs:
        if m.name(p[0]).lower().endswith("_data"):
            at = p[2] * 4
            if struct.unpack_from("<I", m.data, at)[0] == o + 1:
                struct.pack_into("<I", m.data, at, no)
    return m.build()


def check(pr):
    """[(level, text)]: problems before a build"""
    out = []
    if len(pr.data.get("props") or ()) > 40:
        out.append(("warning", "more than 40 props: only 48 trap zones fit, solid / breakable ones use one each"))
    aw = list(pr.data.get("pickups") or ())
    if len(aw) > 2:
        out.append(("warning", "only the first two pick-up weapons are used (the game has room for two)"))
    if not os.path.exists(pr.scene):
        out.append(("error", "no model: scene.glb is missing"))
    if pr.data["source"]["kind"] == "stock" and not os.path.exists(pr.source_pack() or ""):
        out.append(("error", "the stock arena file %s is not in orig/mkd/art" % pr.data["source"]["pack"]))
    if pr.data["source"]["kind"] == "mod" and not os.path.exists(pr.source_pack() or ""):
        out.append(("error", "the mod arena file is gone: %s" % pr.source_pack()))
    mu = pr.data["music"]
    if mu.get("kind") == "file" and not os.path.exists(pr.path(mu.get("file", ""))):
        out.append(("error", "music file %s is missing" % mu.get("file")))
    if not pr.picture():
        out.append(("warning", "no picture (test_arena.png not found either): the select screen shows Beetle Lair's"))
    if os.path.exists(pr.scene):
        import arena_scene
        try:
            sd = arena_scene.SceneData(pr.scene)
        except Exception as e:
            sd = None
            out.append(("error", "scene.glb can't be read: %s" % e))
        if sd:
            for t in sd.traps:
                if t.kind not in TRAP_KINDS:
                    out.append(("error", "trap %s: unknown kind %s" % (t.name, t.kind)))
            if not any(v.id == arena_scene.WALL for v in sd.volumes):
                out.append(("warning", "no ring wall: fighters can walk out of the arena (a new arena gets a round wall"
                            " of radius 9)"))
            if len(sd.spawns) == 1:
                out.append(("warning", "only one start point: both are needed, the game's own are used"))
            try:
                moved = prefab_moved(pr)
            except Exception:
                moved = []
            if moved:
                out.append(("warning", "%d model(s) of a death trap were moved or hidden: the trap only works at its own "
                            "place (Death traps tab: Put the trap back)" % len(moved)))
    for e in pr.data["events"]:
        if e.get("do") == "call":
            out.append(("warning", "an event calls a C script: mod code is not run any more, that event is left out"))
        elif e.get("when") not in EVENT_WHEN or e.get("do") not in EVENT_DO:
            out.append(("error", "event %s -> %s is not known" % (e.get("when"), e.get("do"))))
    if not pr.data["name"].strip():
        out.append(("error", "the arena has no name"))
    return out


def ini_lines(pr):
    """trap and event lines of arenas/<id>.ini (read by the recomp's arena runtime)"""
    import arena_scene
    sd = arena_scene.SceneData(pr.scene)
    out = []
    for k, t in enumerate(sd.traps):
        x0, z0, x1, z1, y0, y1 = t.box()
        out.append("trap_zone = %s %.3f %.3f %.3f %.3f %.3f %.3f %.3f zone%d%s" % (
            t.kind, x0, z0, x1, z1, y0, y1, t.damage, k, " %X" % t.part if t.kind == "wall" and t.part else ""))
    if len(sd.spawns) == 2:
        out.append("spawn = %.3f %.3f %.3f %.3f" % (sd.spawns[1][0], sd.spawns[1][2], sd.spawns[2][0], sd.spawns[2][2]))
    for e in pr.data["events"]:
        if e.get("do") == "call":
            continue
        args = " ".join(str(a) for a in e.get("args", []))
        out.append("event = %s %s | %s %s" % (e["when"], " ".join(str(a) for a in e.get("when_args", [])), e["do"], args))
    return out


def _weapon_slots(pr, src):
    """the arena weapon slots (0, 1) the source arena's own script doesn't load a weapon into (Beetle Lair's
    Thorax Axe takes slot 0 in a copy of Beetle Lair)"""
    used = set()
    try:
        if src["kind"] in ("stock", "mod"):
            import arena_prefab
            s = arena_prefab.Source(pr.source_pack())
            for f in s.ranges:
                a, b = s.ranges[f]
                for p, c, args in arena_prefab.instructions(s.words, a, b):
                    if c == 1173 and args:
                        used.add(args[0])
    except Exception:
        pass
    return [n for n in (0, 1) if n not in used]


def arena_pickups(d):
    """(host pick-ups, weapons built on the game's own arena-weapon system (at most 2)) of "pickups". Since
    Dec 24 every kind (arena:, stock:, file:) uses the game's system (arena_weapons.py); the host pick-ups
    (arenamove.inc.c `pickup =`) are no longer written"""
    pus = d.get("pickups") or []
    return [], list(pus)[:2]


def build(pr, log=print):
    """-> the mod folder"""
    probs = [t for lv, t in check(pr) if lv == "error"]
    if probs:
        raise ValueError("; ".join(probs))
    d = pr.data
    mod = os.path.join(mods_dir(pr.game), pr.mod_id)
    stem = "arena_" + pr.id
    os.makedirs(os.path.join(mod, "files", "art"), exist_ok=True)
    os.makedirs(os.path.join(mod, "arenas"), exist_ok=True)
    out = os.path.join(mod, "files", "art", stem + ".ssf")
    src = d["source"]
    lines = ["[arena]", "name    = %s" % d["name"].upper()[:31], "file    = art/%s.ssf" % stem]
    scene = pr.scene
    import arena_sky
    import arena_extras
    tmps = []

    def step(name):
        nonlocal scene
        t = pr.path("scene_%s.tmp.glb" % name)
        tmps.append(t)
        return t
    st = {}
    try:
        # lighting first (only the project's own parts), then the sky and the weapons are added to a copy
        L = arena_extras.lighting_of(d)
        if L.get("on"):
            t = step("light")
            arena_extras.bake(scene, t, L, log=log)
            scene = t
        sky = arena_sky.parts(pr.game, d.get("sky"), pr.dir)
        if sky:
            t = step("sky")
            arena_sky.with_sky(scene, t, sky)
            scene = t
            log("sky: %d part(s)" % len(sky))
        wparts = []
        host_pu, arena_pu = arena_pickups(d)
        for pu in host_pu:
            wparts += arena_extras.weapon_parts(pr.game, pr.dir, pu)
        if arena_pu:
            # weapons on the game's arena-weapon system (arena_weapons.py): the weapon and its floor marker parts
            import arena_weapons
            import arena_prefab
            for g in arena_weapons.parts_glb(pr.game, arena_pu, pr.dir, floor_height(pr), _weapon_slots(pr, src)):
                tmps.append(g)
                t = step("aw%d" % len(tmps))
                arena_prefab.merge_glb(scene, g, t)
                scene = t
        props = d.get("props") or []
        if props:
            import arena_props
            import arena_prefab
            g = pr.path("scene_props.tmp.glb")
            tmps.append(g)
            arena_props.export_glb(pr.game, props, g, floor_height(pr), log=log)
            t = step("props")
            arena_prefab.merge_glb(scene, g, t)
            scene = t
        if wparts:
            t = step("pickups")
            arena_extras.append_parts(scene, t, wparts)
            scene = t
            log("pick-up weapons: %d" % len(d.get("pickups") or ()))
        cl = arena_extras.light_words(L) if L.get("on") and L.get("fighters", True) else None
        _build_pack(pr, d, src, scene, out, stem, mod, lines, log, char_lights=cl, stats=st)
        lines += arena_extras.motion_lines(scene, st.get("pids", {}), log=log)
        if props:
            arena_props.add_debris(pr.game, out, props, log=log)
            pr._prop_zones = arena_props.zone_lines(props, floor_height(pr), pr.game)   # after the project's own zones
        lines += arena_extras.pickup_lines(host_pu)
        if arena_pu:
            import arena_weapons
            import arena_prefab
            pf = d.get("prefabs") or {}
            existing = []
            if src["kind"] == "stock":
                existing = [n for n, t in arena_prefab.stock_section_names(pr.source_pack())]
            elif pf.get("traps"):
                existing = [n for n, t in arena_prefab.stock_section_names(os.path.join(art_dir(pr.game), pf["source"]))]
            lines += arena_weapons.apply(pr.game, out, arena_pu, floor_height(pr), existing, log=log, project_dir=pr.dir,
                                         slots=_weapon_slots(pr, src))
        if any(p.get("name") == "sky_clouds" for p in sky):
            lines.append("no_depth_write = sky_clouds")        # see-through cloud layer: never hides the sky
    finally:
        for t in tmps:
            if os.path.exists(t):
                os.remove(t)
    return _finish(pr, d, mod, lines, log)


def _build_pack(pr, d, src, scene, out, stem, mod, lines, log, char_lights=None, stats=None):
    stats = {} if stats is None else stats
    if src["kind"] == "stock":
        stats.update(arena_build.build(scene, out, pr.source_pack(), art_dir(pr.game), log=log))
        lines += ["pack    = %s" % src["pack"], "module  = %s" % src["module"]]
    elif src["kind"] == "mod":
        tmp = out + ".tmp"
        stats.update(arena_build.build(scene, tmp, pr.source_pack(), art_dir(pr.game), log=log))
        # its sections are named after the file: <x>.sec / <x>.mko -> arena_<id>.sec / .mko
        import ces
        import mkd_model
        data = open(tmp, "rb").read()
        old = os.path.splitext(os.path.basename(src["file"]))[0]
        secs = ces.top_chunks(data)
        mko = rename_sec_in_module(secs[1][1], old + ".sec", stem + ".sec")
        open(out, "wb").write(mkd_model.rebuild_ssf(data, {1: mko}))
        os.remove(tmp)
        lines += ["module  = %s.mko" % stem]
        src_dir = os.path.dirname(src["ini"])
        for k, v in src.get("extra", []):
            lines.append("%-7s = %s" % (k, v))
            for tok in v.split():                       # files next to the source .ini (animations, morphs)
                if os.path.isfile(os.path.join(src_dir, tok)):
                    shutil.copyfile(os.path.join(src_dir, tok), os.path.join(mod, "arenas", tok))
        sd = os.path.join(os.path.dirname(src_dir) if os.path.basename(src_dir) == "arenas" else src_dir, "files", "sndsxbox")
        for k, v in src.get("extra", []):              # the arena's own banks
            if k == "bank" and os.path.isdir(sd):
                b = v.split()[-1]
                for e in (".mbx", ".msx"):
                    if os.path.exists(os.path.join(sd, b + e)):
                        os.makedirs(os.path.join(mod, "files", "sndsxbox"), exist_ok=True)
                        shutil.copyfile(os.path.join(sd, b + e), os.path.join(mod, "files", "sndsxbox", b + e))
    else:
        stats.update(arena_build.build(scene, out, None, art_dir(pr.game), log=log, char_lights=char_lights))
        pf = d.get("prefabs") or {}
        if pf.get("traps"):
            # death traps of a stock arena: its scripts go into ours, the pack takes its section names
            import arena_prefab
            src_path = os.path.join(art_dir(pr.game), pf["source"])
            fh = d.get("floor_height")
            data, names, parts = arena_prefab.apply(open(out, "rb").read(), src_path, pf["traps"], log=log,
                                                    floor=fh)
            if fh:
                data = arena_prefab.set_floor(data, fh, log=log)
            open(out, "wb").write(data)
            row = next((r for r in stock_arenas(pr.game) if r[1].lower() == pf["source"].lower()), None)
            lines += ["pack    = %s" % pf["source"], "module  = %s" % (row[2] if row else names[1][0])]
        else:
            if d.get("floor_height"):
                import arena_prefab
                open(out, "wb").write(arena_prefab.set_floor(open(out, "rb").read(), d["floor_height"], log=log))
            lines += ["module  = %s.mko" % stem]


def _finish(pr, d, mod, lines, log):
    # picture: 512 x 256 (the select screen's size; powers of two)
    pic = pr.picture()
    if pic:
        from PIL import Image
        Image.open(pic).convert("RGBA").resize((512, 256)).save(os.path.join(mod, "arenas", pr.id + ".png"))
        lines.append("image   = %s.png" % pr.id)
    mu = d["music"]
    if mu.get("kind") == "file":
        base = mu.get("borrow", "courtyard")
        bank = "arena_%s_music" % pr.id
        arena_music.make(mod, bank, pr.path(mu["file"]))
        lines += ["music   = %s" % base, "bank    = %d %s" % (arena_music.MUSIC_BANK[base], bank)]
    elif mu.get("kind") == "stock" and mu.get("name"):
        lines.append("music   = %s" % mu["name"])
    lines += ini_lines(pr)
    lines += getattr(pr, "_prop_zones", None) or []
    pr._prop_zones = None
    open(os.path.join(mod, "arenas", pr.id + ".ini"), "w").write("\n".join(lines) + "\n")
    code_dst = os.path.join(mod, "code")
    if os.path.isdir(code_dst):
        shutil.rmtree(code_dst)
    m = d["mod"]
    open(os.path.join(mod, "mod.ini"), "w").write(
        "[mod]\nname = Arena: %s\nversion = %s\nauthor = %s\ndescription = %s\n" % (
            d["name"], m.get("version", "1.0"), m.get("author", ""),
            m.get("description", "") or "An arena made with the MKD Arena Editor."))
    log("built %s" % mod)
    return mod


def export_zip(pr, out):
    mod = os.path.join(mods_dir(pr.game), pr.mod_id)
    if not os.path.isdir(mod):
        raise ValueError("build the arena first")
    base = out[:-4] if out.endswith(".zip") else out
    shutil.make_archive(base, "zip", mods_dir(pr.game), pr.mod_id)
    return base + ".zip"


def set_enabled(game, mod_id, on):
    """mods/load_order.txt: '-id' = off"""
    p = os.path.join(mods_dir(game), "load_order.txt")
    lines = open(p).read().splitlines() if os.path.exists(p) else []
    lines = [ln for ln in lines if ln.strip().lstrip("-") != mod_id]
    if not on:
        lines.append("-" + mod_id)
    open(p, "w").write("\n".join(lines) + ("\n" if lines else ""))


def is_enabled(game, mod_id):
    p = os.path.join(mods_dir(game), "load_order.txt")
    return not (os.path.exists(p) and any(ln.strip() == "-" + mod_id for ln in open(p)))


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "list":
        for t, ssf, mko in stock_arenas(a[1]):
            print("stock:%-24s %s (%s)" % (ssf, t, mko))
        for t, mod, ini, k in mod_arenas(a[1]):
            print("mod:%s  %s [%s]" % (ini, t, mod))
        print("projects:", list_projects(a[1]))
    elif a[0] == "new":
        new_project(a[1], a[2], a[3], a[4] if len(a) > 4 else None)
    elif a[0] == "build":
        build(Project(a[1], a[2]))
    else:
        sys.exit(__doc__)
