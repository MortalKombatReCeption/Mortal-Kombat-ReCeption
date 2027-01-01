#!/usr/bin/env python3
"""Catalogue of the fighters a game folder has, as the game will load them: the 41 built-in fighters
(Deception's own 0-29, Midway's Deadly Alliance carry-overs 30-40), with any mod that overrides
their files or adds moves (roster `replace =`), and every new fighter an installed mod adds.

Each Fighter records which mods it depends on (`requires`), so a copy made by the editor can name
them in its mod.ini (docs/EDITOR.md, Safeguard).
"""
import os

import xbe_tables

# MKDA-style (stride-86) bodies: the previewer can show them. Deception's own 0-29 use another layout.
LEGACY_IDS = set(range(30, 41))


class Fighter:
    def __init__(self, **kw):
        self.id = None              # built-in id (0-40), None for a mod's new fighter
        self.name = ""
        self.base = None            # built-in id whose moves / pack layout it uses
        self.main = None            # path of the main costume .ssf
        self.alt = None             # path of the alternate costume .ssf (None = none)
        self.sections = []          # [(name, type)] of the main pack
        self.alt_sections = None
        self.module = ""            # main .mko name
        self.roster = []            # [(key, value)] roster.ini lines: specials, fatalities, voice ...
        self.mod = None             # mod that adds it (None = built-in)
        self.requires = []          # mods it needs (in load order)
        self.legacy = False         # stride-86 body (MKDA-style): the previewer can show it
        self.__dict__.update(kw)

    @property
    def source(self):
        return self.mod or (", ".join(self.requires) if self.requires else "disc")

    @property
    def path(self):
        return self.main

    def __repr__(self):
        return "<%s id=%s base=%s %s>" % (self.name, self.id, self.base, self.main)


def find_ci(folder, rel):
    """case-insensitive path below folder (mods are often made on Windows)"""
    cur = folder
    for part in rel.replace("\\", "/").split("/"):
        if not part:
            continue
        if not os.path.isdir(cur):
            return None
        hit = [e for e in os.listdir(cur) if e.lower() == part.lower()]
        if not hit:
            return None
        cur = os.path.join(cur, hit[0])
    return cur


def read_ini(path):
    """{key: value} of a simple ini (first value wins)"""
    out = {}
    for line in open(path, encoding="latin1"):
        line = line.split(";")[0].strip()
        if "=" in line and not line.startswith(("[", "#")):
            k, v = line.split("=", 1)
            out.setdefault(k.strip().lower(), v.strip())
    return out


KFIGHTERS = "KFighters"     # fighters made in the game's Kreate-A-Fighter: one folder per fighter, a normal mod each


# group folders the fighter importer puts its mods into (src/pc/mods.h MODS_GROUP_*): a folder in mods/
# without mod.ini is a group, its mods sit one level down (mods/Armageddon/mka_noob)
MOD_GROUPS = ("Deadly Alliance", "Armageddon")


def _groups(game):
    d = os.path.join(game, "mods")
    try:
        names = os.listdir(d)
    except OSError:
        return []
    return [n for n in names if n.lower() != "movies" and os.path.isdir(os.path.join(d, n))
            and not os.path.isfile(os.path.join(d, n, "mod.ini"))]


def mod_path(game, mod):
    """folder of a mod: mods/<id>, mods/<group>/<id>, or KFighters/<id> for Kreate-A-Fighter fighters"""
    p = os.path.join(game, "mods", mod)
    if os.path.isdir(p):
        return p
    for g in _groups(game):
        q = os.path.join(game, "mods", g, mod)
        if os.path.isfile(os.path.join(q, "mod.ini")):
            return q
    k = os.path.join(game, KFIGHTERS, mod)
    return k if os.path.isdir(k) else p


def mod_ids(game):
    """every mod id with a mod.ini in mods/ (and its group folders) and KFighters/"""
    out = set()
    roots = [os.path.join(game, "mods")] + [os.path.join(game, "mods", g) for g in _groups(game)] + [os.path.join(game, KFIGHTERS)]
    for d in roots:
        if os.path.isdir(d):
            out.update(e for e in os.listdir(d) if os.path.isfile(os.path.join(d, e, "mod.ini")))
    return sorted(out)


def mod_requires(game, mod):
    p = os.path.join(mod_path(game, mod), "mod.ini")
    return read_ini(p).get("requires", "").replace(",", " ").split() if os.path.exists(p) else []


def enabled_mods(game):
    """[(mod id, active)] in load order; active = switched on and every `requires =` mod active
    (same rule as src/pc/mods.c mods_check_requires)"""
    mods = os.path.join(game, "mods")
    have = mod_ids(game)
    if not have:
        return []
    order, seen = [], set()
    lo = os.path.join(mods, "load_order.txt")
    if os.path.exists(lo):
        for line in open(lo, encoding="latin1"):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            off = line.startswith("-")
            mid = line.lstrip("-+").strip()
            hit = [m for m in have if m.lower() == mid.lower()]
            if hit and hit[0] not in seen:
                order.append([hit[0], not off])
                seen.add(hit[0])
    order += [[m, True] for m in have if m not in seen]
    req = {m: mod_requires(game, m) for m, _ in order}
    changed = True
    while changed:
        changed = False
        on = {m.lower() for m, a in order if a}
        for e in order:
            if e[1] and any(r.lower() not in on for r in req[e[0]]):
                e[1] = False
                changed = True
    return [tuple(e) for e in order]


def roster_sections(path):
    """[[(key, value)]] of the [fighter] sections of a roster.ini, comments stripped, in file order"""
    out, cur = [], None
    for line in open(path, encoding="latin1"):
        s = line.split(";")[0].strip()
        if s.startswith("["):
            cur = [] if s.lower() == "[fighter]" else None
            if cur is not None:
                out.append(cur)
        elif cur is not None and "=" in s and not s.startswith("#"):
            k, v = s.split("=", 1)
            cur.append((k.strip().lower(), v.strip()))
    return out


ID_SECTIONS = {"portraits": "portrait", "bodies": "body", "alt_bodies": "alt_body", "voices": "voice",
               "wins": "win", "styles": "styles"}


def roster_by_id(path):
    """{roster key: {fighter id: value}} of the id-keyed sections ([portraits] 34 = HEAD_DA_CAGE ...)"""
    out, cur = {}, None
    for line in open(path, encoding="latin1"):
        s = line.split(";")[0].strip()
        if s.startswith("["):
            cur = ID_SECTIONS.get(s.strip("[]").lower())
        elif cur and "=" in s:
            k, v = s.split("=", 1)
            if k.strip().isdigit():
                out.setdefault(cur, {})[int(k)] = v.strip()
    return out


def parse_pack(v):
    """'a.sec 1, b.mko 3' -> [(name, type)]"""
    out = []
    for part in v.split(","):
        w = part.split()
        if len(w) >= 2:
            out.append((w[0], int(w[1], 0)))
    return out


def pack_str(secs):
    return ", ".join("%s %d" % (n, t) for n, t in secs)


# keys that describe the fighter's files; everything else (moves, art, voices) is "roster" data
FILE_KEYS = ("name", "file", "alt_file", "replace", "base", "pack", "alt_pack", "module", "extra")


def scan(game, include_disabled=False):
    """[Fighter] of a game folder (needs orig/mkd/default.xbe and orig/mkd/art)"""
    orig = os.path.join(game, "orig", "mkd")
    xbe = xbe_tables.Xbe(find_ci(orig, "default.xbe"))
    stock = xbe.fighters()
    mods = [m for m, on in enabled_mods(game) if on or include_disabled]

    def resolve(rel):
        """the file the game opens for D:\\<rel>: last mod with files/<rel>, else the disc -> (path, mod)"""
        for m in reversed(mods):
            p = find_ci(os.path.join(mod_path(game, m), "files"), rel)
            if p:
                return p, m
        return find_ci(orig, rel), None

    out, by_id = [], {}
    for f in stock:
        if not f["ssf"]:
            continue
        main, mm = resolve("art/" + f["ssf"])
        alt, am = resolve("art/" + f["alt_ssf"]) if f["alt_ssf"] else (None, None)
        if not main:
            continue
        fi = Fighter(id=f["id"], name=f["name"].title(), base=f["id"], main=main, alt=alt,
                     sections=list(f["sections"]), alt_sections=f["alt_sections"], module=f["mko"],
                     legacy=f["id"] in LEGACY_IDS, requires=[m for m in dict.fromkeys((mm, am)) if m])
        if f["id"] == 31:
            fi.name = "Raiden (MKDA)"
        if f["id"] == 26:                          # Shujinko's Konquest entry: the 13-year-old
            fi.name = "Young Shujinko"
        out.append(fi)
        by_id[f["id"]] = fi

    for m in mods:
        ri = os.path.join(mod_path(game, m), "roster.ini")
        if not os.path.exists(ri):
            continue
        files = os.path.join(mod_path(game, m), "files")
        for key, ids in roster_by_id(ri).items():
            for fid, v in ids.items():
                if fid in by_id:
                    fi = by_id[fid]
                    fi.roster = [(k, x) for k, x in fi.roster if k != key] + [(key, v)]
                    if m not in fi.requires:
                        fi.requires.append(m)
        for sec in roster_sections(ri):
            d = dict(sec)
            keep = [(k, v) for k, v in sec if k not in FILE_KEYS]
            if "replace" in d and int(d["replace"], 0) in by_id:
                fi = by_id[int(d["replace"], 0)]
                if d.get("file"):
                    fi.main = find_ci(files, d["file"]) or fi.main
                    fi.sections = list(stock[fi.id]["sections"]) + parse_pack(d.get("extra", ""))
                if d.get("alt_file"):
                    fi.alt = find_ci(files, d["alt_file"]) or fi.alt
                    fi.alt_sections = list(fi.sections)
                fi.roster += keep
                if m not in fi.requires:
                    fi.requires.append(m)
                continue
            if not d.get("file") or "base" not in d:
                continue
            base = int(d["base"], 0)
            main = find_ci(files, d["file"])
            if not main or base not in by_id:
                continue
            secs = parse_pack(d["pack"]) if d.get("pack") else list(stock[base]["sections"]) + parse_pack(d.get("extra", ""))
            asecs = parse_pack(d["alt_pack"]) if d.get("alt_pack") else list(secs)
            out.append(Fighter(name=d.get("name", os.path.basename(main)).title(), base=base, main=main,
                               alt=find_ci(files, d["alt_file"]) if d.get("alt_file") else None,
                               sections=secs, alt_sections=asecs, module=d.get("module", stock[base]["mko"]),
                               roster=keep, mod=m, requires=[m] + mod_requires(game, m), legacy=True))
    return out


def disc_fighter(game, fid):
    """the game disc's own version of built-in fighter `fid` (no mod overrides)"""
    orig = os.path.join(game, "orig", "mkd")
    xbe = xbe_tables.Xbe(find_ci(orig, "default.xbe"))
    for f in xbe.fighters():
        if f["id"] == fid and f["ssf"]:
            main = find_ci(orig, "art/" + f["ssf"])
            alt = find_ci(orig, "art/" + f["alt_ssf"]) if f["alt_ssf"] else None
            return Fighter(id=fid, name=f["name"].title(), base=fid, main=main, alt=alt,
                           sections=list(f["sections"]), alt_sections=f["alt_sections"], module=f["mko"],
                           legacy=fid in LEGACY_IDS)
    raise KeyError(fid)


def neutral_fighter(game, body):
    """the neutral base made from Armageddon's Kreate-a-Fighter parts (mod mka_kreate), or None"""
    d = os.path.join(mod_path(game, "mka_kreate"), "files", "kreate")
    main, ini = os.path.join(d, "blank_%s.ssf" % body), os.path.join(d, "blank_%s.ini" % body)
    if not (os.path.isfile(main) and os.path.isfile(ini)):
        return None
    kv = dict([x.strip() for x in l.split("=", 1)] for l in open(ini) if "=" in l and l[0] not in ";[")
    secs = [(a, int(b)) for a, b in (x.split() for x in kv["pack"].split(","))]
    return Fighter(id=None, name="Neutral", base=int(kv["base"]), main=main, sections=secs, module=kv["module"],
                   roster=[("styles", kv["styles"])], legacy=True)


if __name__ == "__main__":
    import sys
    for f in scan(sys.argv[1]):
        print(str(f.id).rjust(4), f.name.ljust(18), str(f.base).rjust(3), os.path.basename(f.main).ljust(24),
              os.path.basename(f.alt or "-").ljust(24), len(f.sections), f.requires, len(f.roster))
