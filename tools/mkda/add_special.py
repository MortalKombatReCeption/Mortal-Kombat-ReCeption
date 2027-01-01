#!/usr/bin/env python3
"""Transplant a special move from an MKD fighter's main script module into another fighter's pack.

usage: add_special.py <fighter.ssf> <donor.ssf> <spec.ini> <out.ssf>

spec.ini:
  [special]
  func = belly_vomit              ; donor function the button starts
  name = reptile_acid_spit        ; its new name (helpers keep theirs)
  also = start_boraicho_vomit     ; more donor functions to copy (child tasks, hit callbacks);
  also = boraicho_vomit_hit_ground ;  references between copied functions are renumbered
  drop = 162                      ; natives to remove (decimal or 0x; e.g. 162 = donor's sound)
  anim = 0x195 = SS_vomit.mka @ orig/mkd/art/boraicho.ssf
                                  ; donor anim id -> animation (MKDA or MKD file) put into the
                                  ;   first free slot of the main anim section (id 0x190 + slot)
  particles = boraicho_fx.mko     ; donor particle module: appended to the pack and named in a
                                  ;   free slot of the fighter's *_particles list
  textures = VOMIT, VOMITPUDDLE   ; named particle textures copied from the donor's sh_ section
                                  ;   (top chunk 2) into the fighter's
  tint = green                    ; recolour the copied textures' palettes (green: red -> green)
  setarg = 239 0 10 9 first       ; native n239 float arg 0 == 10 -> 9 in the main function
                                  ;   ("first": only the first match; Kira's roll on shorter anims)
  setint = 162 0 0x258 0x7700     ; native n162 integer arg 0 == 0x258 -> 0x7700 in the main function
  setstr = 1230 2 BOMB            ; n1230 string arg 2 -> "BOMB" in the main function (a prop model
                                  ;   added with add_prop.py)
  renative = 1239 17              ; n1239 -> native 17 in the main function, args kept (host natives)
  anim = auto                     ; copy every main anim (id 0x190..0x1B2) the copied functions use
                                  ;   from the donor's main anim section into free slots
  reaction = <row> <func#> <h> <class> <flags>
                                  ; a donor roster reaction row (the donor is a mod fighter)
  rx_rows = 0x900, 0x901          ; free reaction rows for reactions that run a function of the
                                  ;   donor's module (kind 3); each becomes a `reaction =` line
  remap_procs = yes               ; references inside copied data procs (strings, functions, procs)
                                  ;   are remapped, per-fighter tables (player data, bones...) are
                                  ;   the recipient's own
  xbe = <default.xbe>             ; game XBE (reaction table); default orig/mkd/default.xbe
  donor_pack = <name type, ...>   ; section names of a donor that is a mod's file
  append_fat_sec = yes            ; append the fatality's anim .sec even if the shared
                                  ;   fatalityanims.ssf has it (a later tool rewrites the copy)
  fatality = 1                    ; `func` is a fatality: it becomes entry 1 (or 2; 3 = hara-kiri) of the fighter's
                                  ;   *_fat_data_tbl (created and linked from player data field 33
                                  ;   if missing), with the donor entry's anim .sec (appended to the
                                  ;   pack) and parameters. roster.ini: fatality = <button> 1 <inputs>

Script references that are rewritten (MKD script VM, CLAUDE.md B9), see ARG_KINDS:
  proc #   core FF12/FF18 (2, proc#), n71 arg 1, n1230 arg 5, n1193 arg 0 -> proc copied, renumbered
  func #   core FF13 arg 0 (start child task), n1234 arg 0 (projectile hit callback)
  anim id  n71 arg 0, n14 arg 0, n30 arg 0 (main anims: 0x190 + slot)
  string   n1470 / n1613 / n1615 arg 0 (particle effect names, offsets into the string area)
Prints the new function # and the roster.ini lines.
"""
import os
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mka_convert  # noqa: E402
import mkd_model    # noqa: E402
import mko_write    # noqa: E402
import anim_swap    # noqa: E402
import add_style    # noqa: E402

# used only by `anim = auto` / reaction handling (existing builds keep their output)
AUTO_ANIM = {(14, 0), (30, 0), (34, 0), (35, 0), (71, 0), (36, 0), (32, 0), (27, 0), (28, 0),
             (29, 0), (37, 0), (109, 0), (110, 1)}
# host native 52 ops that run reaction rows chosen in the host code (Jax's machine gun 0x72: close / far).
# A transplant copies the victim scripts with rows of its own and passes them as op args 1.. (the host reads
# them when given); a function that has jumps can't grow, so it keeps the donor's rows (with a warning).
HOST_RX = {0x72: (0xD7, 0xC2)}
RX_ARGS = {(202, 0), (203, 0), (71, 2), (239, 4), (1231, 0), (1157, 2), (1156, 3), (1107, 2),
           (1108, 3), (1228, 0)}
RX_TABLE, RX_ROWS_XBOX = 0x3A30A0, 0x13A


def xbe_rx_rows(path):
    """{row: (kind, func, h, class, flags)} of the game's reaction table"""
    x = open(path, "rb").read()
    base = struct.unpack_from("<I", x, 0x104)[0]
    nsec, shdr = struct.unpack_from("<2I", x, 0x11C)
    for i in range(nsec):
        va, vsz, raw, rsz = struct.unpack_from("<4I", x, shdr - base + 56 * i + 4)
        if va <= RX_TABLE < va + rsz:
            o = raw + RX_TABLE - va
            return {r: struct.unpack_from("<5I", x, o + 20 * r) for r in range(RX_ROWS_XBOX)}
    return {}


# per-fighter data tables: a transplant with remap_procs = yes uses the recipient's own
FIGHTER_TABLES = ("_player_data", "_shadow_bone_list", "_obj_to_shadow_bone_map", "_bones", "_bone_list",
                  "_particles", "_styles", "_movelist", "_fat_data_tbl", "_cloth_data")


def donor_proc_funcs(dm, p, seen=None):
    """names of donor functions a data proc names (type-3 fields), following proc refs"""
    seen = set() if seen is None else seen
    if not p or p in seen or p > len(dm.procs):
        return []
    seen.add(p)
    name, doff, widx, cnt = dm.procs[p - 1]
    if doff == 0 or any(dm.name(name).endswith(x) for x in FIGHTER_TABLES):
        return []
    desc, nf, count = dm.proc_desc(p)
    types = desc[4:4 + nf]
    w_ = struct.unpack_from("<%dI" % (nf * cnt), dm.data, 4 * widx)
    out = []
    for k_ in range(nf * cnt):
        t_, v_ = types[k_ % nf], w_[k_]
        if t_ == 3 and 0 < v_ <= len(dm.funcs):
            out.append(dm.name(dm.funcs[v_ - 1][0]))
        elif t_ == 0x85 and v_:
            out += donor_proc_funcs(dm, v_, seen)
    return out


ARG_KINDS = {
    (0xFF000012, 1): "proc2", (0xFF000018, 1): "proc2",
    (0xFF000013, 0): "func",
    (1234, 0): "func",
    (43, 0): "func", (44, 0): "func",   # on miss / on blocked: run function # (Baraka's charge -> missed_charge)
    (45, 0): "func",                    # on hit (Kira's ball -> kira_ball_bounce)
    (1558, 1): "proc",                  # *_pos_vel (Kira's ball bounce / blocked)
    (34, 0): "anim", (35, 0): "anim",
    (71, 0): "anim", (71, 1): "proc",
    (14, 0): "anim", (30, 0): "anim",
    (1230, 5): "proc", (1193, 0): "proc",
    # projectiles (Ermac / Raiden family): n1230 arg 2 = model name in the sh_ section,
    # n807 / n1560 arg 1 = scale / angular velocity procs (n1251 arg 1 is the constant 0x18),
    # n1199 arg 0 = point light def, n1235 arg 0 = "projectile ended" callback function
    (1230, 2): "str", (807, 1): "proc", (1560, 1): "proc", (1199, 0): "proc",
    (1235, 0): "func",
    # projectile / effect vectors (corpus scan over every disc module, Dec 3: these args name
    # *_pos / *_vel / *_last_pos / *_ang / *_temp_v3 / *_trail_bones procs in every use)
    (1523, 1): "proc", (1524, 1): "proc", (1525, 1): "proc", (1526, 1): "proc", (1559, 1): "proc",
    (1565, 1): "proc", (1565, 2): "proc", (1578, 0): "proc", (1578, 1): "proc", (1583, 0): "proc",
    (1194, 0): "proc", (1241, 0): "proc", (1243, 0): "proc", (1236, 0): "proc",
    (777, 1): "func", (778, 2): "func",   # start function # on an event (skab scale_up_skull, Raiden react loop)
    (745, 0): "proc",                     # point light def (Baraka blade flash)
    (1472, 0): "str",                     # particle effect name at a bone (Sub-Zero fatality "handsmoke_lt")
    (1642, 0): "str",                     # effect looked up by name (Sub-Zero fatality "snow"; unmapped it crashed in 0x166C37)
    (1470, 0): "str", (1613, 0): "str", (1615, 0): "str",
    # fatality natives (checked against every module on the disc: these args name procs such as
    # *_fatality_zero_offset / *_direction / *_spine_bones in every fighter that uses them)
    (113, 3): "proc", (113, 4): "proc", (1420, 2): "proc", (1420, 3): "proc",
    (1445, 3): "proc", (1445, 4): "proc", (1458, 4): "proc", (1458, 5): "proc",
    # Jade's teleport, victory camera
    (553, 0): "proc", (1575, 0): "proc", (1575, 1): "proc", (1575, 2): "proc", (1577, 0): "proc", (1577, 1): "proc",
    (1577, 2): "proc", (1579, 0): "proc", (1111, 0): "proc", (720, 1): "proc", (720, 2): "proc", (721, 1): "proc",
    (721, 2): "proc", (727, 0): "proc",
    (1461, 3): "proc", (1461, 4): "proc", (1416, 2): "proc", (1426, 3): "proc", (1426, 4): "proc", (1426, 5): "proc",
    (1574, 0): "proc", (1574, 1): "proc",
    (1458, 0): "str",   # prop model name in the sh_ section (Scorpion's "SPINE")
}
JUMPS = (0xFF000010, 0xFF000011)


def main_module(d):
    """(chunk index, Module) of the fighter's main script module (first module with procs)."""
    for k, (t, c) in enumerate(ces.top_chunks(d)):
        if c[:4] == b" CES" or len(c) < 0x20:
            continue
        h = struct.unpack_from("<8I", c, 0)
        if h[0] > 5000 or h[6] > 5000 or sum(h[1:6]) + h[7] > len(c) or h[6] == 0:
            continue
        try:
            m = mko_write.Module(c)
        except Exception:
            continue
        if m.build() == bytes(c):
            return k, m
    raise SystemExit("no script module found")


def main_anims(d, mko_chunk):
    for k, (t, c) in enumerate(ces.top_chunks(d)):
        if k <= mko_chunk or c[:4] != b" CES":
            continue
        r = ces.nested_items(c)
        if r and any(b[:3] == b"MKA" for t2, x, b in r[1]):
            return k
    raise SystemExit("no anim section found")


# ---- named items of a nested section: entries {type, offset, size, name offset} at 0x1C,
#      then the name strings (size at 0x14), items from align4(names end), packed back to back
def sec_items(sec):
    n = struct.unpack_from("<I", sec, 0x10)[0]
    nsz = struct.unpack_from("<I", sec, 0x14)[0]
    names = sec[0x1C + 16 * n:0x1C + 16 * n + nsz]
    out = []
    for i in range(n):
        typ, off, sz, no = struct.unpack_from("<4I", sec, 0x1C + 16 * i)
        out.append((typ, names[no:].split(b"\0")[0].decode("latin1"), sec[off:off + sz]))
    return out


def sec_append(sec, new):
    """Append named items [(type, name, bytes)] to a nested section. Existing items keep their
    bytes and their offsets modulo 0x80 (the header grows by a multiple of 0x80); new items go at
    the end of their type's group in the list (order 8, 4, 2, 3) and at the end of the data."""
    n = struct.unpack_from("<I", sec, 0x10)[0]
    nsz = struct.unpack_from("<I", sec, 0x14)[0]
    ents = [list(struct.unpack_from("<4I", sec, 0x1C + 16 * i)) for i in range(n)]
    names = bytearray(sec[0x1C + 16 * n:0x1C + 16 * n + nsz])
    f0 = min(e[1] for e in ents)
    end0 = max(e[1] + e[2] for e in ents)
    order = [1, 8, 4, 2, 3]       # entries are grouped by type in this order in every sh_ section
    newpos = []
    for typ, nm, b in new:
        rank = order.index(typ) if typ in order else len(order)
        at = len(ents)
        for i, e in enumerate(ents):
            if (order.index(e[0]) if e[0] in order else len(order)) > rank:
                at = i
                break
        ents.insert(at, [typ, 0, len(b), len(names)])
        newpos = [p + (p >= at) for p in newpos] + [at]
        names += nm.encode("latin1") + b"\0"
    hdr_end = 0x1C + 16 * len(ents) + len(names)
    delta = 0
    while f0 + delta < hdr_end:
        delta += 0x80
    out = bytearray(sec[:0x1C]) + bytearray(16 * len(ents)) + names
    out += mkd_model.padbytes(f0 + delta - len(out), len(out))
    out += sec[f0:end0]
    for i, e in enumerate(ents):
        if i not in newpos:
            e[1] += delta
    for i, (typ, nm, b) in enumerate(new):
        out += mkd_model.padbytes((-len(out)) % 0x80, len(out))
        ents[newpos[i]][1] = len(out)
        out += b
    out += mkd_model.padbytes((-len(out)) % 0x80, len(out))
    for i, e in enumerate(ents):
        struct.pack_into("<4I", out, 0x1C + 16 * i, *e)
    struct.pack_into("<I", out, 0x10, len(ents))
    struct.pack_into("<I", out, 0x14, len(names))
    struct.pack_into("<I", out, 0x18, len(out))
    return bytes(out)


def tint_green(item):
    """P8 MKD texture item -> same item with its palette turned from warm (red/brown) to green."""
    import mkda_tex
    p = mkda_tex.decode_mkd(item)["pal_off"]
    b = bytearray(item)
    for i in range(256):
        bl, g, r = b[p + 4 * i], b[p + 4 * i + 1], b[p + 4 * i + 2]
        b[p + 4 * i:p + 4 * i + 3] = bytes((int(bl * 0.5), min(255, int(r * 1.15)), int(g * 0.6)))
    return bytes(b)


def tint(item, mode):
    """P8 texture item -> palette hue-rotated: mode = degrees (e.g. "120") or red/green/blue/pink/
    purple/white (rotate so the palette's dominant hue lands there; white = desaturate)."""
    import colorsys
    import mkda_tex
    p = mkda_tex.decode_mkd(item)["pal_off"]
    b = bytearray(item)
    target = {"red": 0, "green": 120, "blue": 220, "pink": 320, "purple": 280, "yellow": 55}
    cols = [(b[p + 4 * i + 2] / 255, b[p + 4 * i + 1] / 255, b[p + 4 * i] / 255) for i in range(256)]
    if mode == "white":
        shift, sat = 0, 0.0
    else:
        # dominant hue = saturation-weighted mean (circular) of the palette
        import math
        sx = sy = 0
        for r, g, bl in cols:
            h, l_, s_ = colorsys.rgb_to_hls(r, g, bl)
            sx += s_ * math.cos(2 * math.pi * h)
            sy += s_ * math.sin(2 * math.pi * h)
        dom = (math.degrees(math.atan2(sy, sx)) + 360) % 360
        shift = ((float(mode) if mode not in target else target[mode]) - dom) / 360.0
        sat = 1.0
    for i, (r, g, bl) in enumerate(cols):
        h, l_, s_ = colorsys.rgb_to_hls(r, g, bl)
        r, g, bl = colorsys.hls_to_rgb((h + shift) % 1.0, l_, s_ * sat)
        b[p + 4 * i:p + 4 * i + 3] = bytes((int(bl * 255), int(g * 255), int(r * 255)))
    return bytes(b)


def shared_fat_secs():
    """lower-case section names of the shared fatality anim pack (XBE pack descriptor 0x390258)."""
    x = open(add_style.XBE, "rb").read()

    def rd(va, n):
        off = va - 0x380880 + 0x372000 if 0x380880 <= va < 0x3E3580 else va - 0x3E3580 + 0x3D5000
        return x[off:off + n]
    out, i = set(), 0
    while True:
        r = struct.unpack("<I", rd(0x390258 + 12 + 12 * i, 4))[0]
        if not r:
            return out
        out.add(rd(struct.unpack("<I", rd(r, 4))[0], 48).split(b"\0")[0].decode("latin1").lower())
        i += 1


def read_spec(path):
    spec = {"also": [], "drop": [], "anim": [], "textures": []}
    for ln in open(path):
        ln = ln.split(";", 1)[0].split("#", 1)[0].strip()
        if "=" not in ln or ln.startswith("["):
            continue
        k, v = [x.strip() for x in ln.split("=", 1)]
        if k == "also":
            spec["also"].append(v)
        elif k == "retime":           # retime = 12:17  -> n129 (wait for anim frame) 12 becomes 17
            a_, b_ = v.split(":")
            spec.setdefault("retime", {})[float(a_)] = float(b_)
        elif k == "setint":           # setint = 162 0 0x258 0x7700  -> n162 integer arg 0 == 0x258 becomes 0x7700
            f_ = v.split(";")[0].split()
            spec.setdefault("setint", []).append([int(x, 0) for x in f_[:4]])
        elif k == "setarg":           # setarg = 239 0 10 9 [first]  -> n239 float arg 0 == 10 becomes 9
            f_ = v.split()                #   in the main function (first occurrence only with "first")
            spec.setdefault("setarg", []).append([int(f_[0], 0), int(f_[1]), float(f_[2]), float(f_[3]),
                                                  len(f_) > 4 and f_[4] == "first"])
        elif k == "setstr":           # setstr = 1230 2 BOMB -> n1230 string arg 2 becomes "BOMB" (main function)
            f_ = v.split()
            spec.setdefault("setstr", []).append((int(f_[0], 0), int(f_[1]), f_[2]))
        elif k == "renative":         # renative = 1239 17 -> n1239 becomes native 17 in the main function
            f_ = v.split()            #   (args kept; used for host natives such as 17 = DA bomb)
            spec.setdefault("renative", {})[int(f_[0], 0)] = int(f_[1], 0)
        elif k == "particles":
            spec.setdefault("particles", []).extend(x.strip() for x in v.split(",") if x.strip())
        elif k == "drop":
            spec["drop"] += [int(x, 0) for x in v.replace(",", " ").split()]
        elif k == "textures":
            spec["textures"] += [x.strip() for x in v.split(",") if x.strip()]
        elif k == "host_props":       # host_props = WEAPON2, ...: sh_ items the host code loads by name (with textures = auto)
            spec.setdefault("host_props", []).extend(x.strip() for x in v.split(",") if x.strip())
        elif k == "anim" and v.strip() == "auto":
            spec["anim_auto"] = True
        elif k == "reaction":
            spec.setdefault("reaction", []).append([int(x, 0) for x in v.split()[:5]])
        elif k == "rx_rows":
            spec["rx_rows"] = [int(x, 0) for x in v.replace(",", " ").split()]
        elif k == "anim":
            old, rest = [x.strip() for x in v.split("=", 1)]
            nm, src = [x.strip() for x in rest.split("@", 1)]
            spec["anim"].append((int(old, 0), nm, src))
        else:
            spec[k] = v
    return spec


def add_string(m, s):
    area = bytes(m.s4c)
    i = area.find(b"\0" + s + b"\0")
    if i >= 0:
        return i + 2                  # 1-based offset of the existing copy
    if area.startswith(s + b"\0"):
        return 1
    off = len(m.s4c) + 1
    m.s4c += s + b"\0"
    while len(m.s4c) % 4:
        m.s4c += b"\0"
    return off


def main():
    fighter, donor, spec_path, out = sys.argv[1:5]
    spec = read_spec(spec_path)
    d = open(fighter, "rb").read()
    dd = open(donor, "rb").read()

    def donor_names():
        if spec.get("donor_pack"):        # donor_pack = <name type, ...>: a donor that is not one of the game's files
            return [(x.split()[0], int(x.split()[1])) for x in spec["donor_pack"].split(",")]
        return add_style.pack_names(os.path.basename(donor))
    mk, m = main_module(d)
    dk, dm = main_module(dd)
    ak = main_anims(d, mk)
    tops = ces.top_chunks(d)
    print("fighter module: chunk %d (%d functions, %d procs); main anims: chunk %d" % (mk, len(m.funcs), len(m.procs), ak))
    repl = {}

    # animations into free slots
    sec = tops[ak][1]
    items = ces.nested_items(sec)[1]
    free = [i for i, (t, x, b) in enumerate(items) if len(b) == 0 and t == items[0][0]]
    # fatalities 1/2 use ids 0x1B3+ for their own fatality section; a hara-kiri (record 3) loads no
    # section and plays anims of the fighter's MAIN section past slot 34 (Scorpion HK_neckbreak_1 =
    # slot 35, id 0x1B3): copy those like main anims, preferably into slots 35+
    harakiri = str(spec.get("fatality")) in ("3", "6")   # 6 = the second character's (sidekick fighters)
    top = 0x1B3 if spec.get("fatality") and not harakiri else 0x10000
    if harakiri:
        free = [i for i in free if i >= 35] + [i for i in free if i < 35]
    anim_map, rep = {}, {}
    own = {}
    for i, (t, x, b) in enumerate(items):
        if b[:3] == b"MKA":
            own.setdefault(mka_convert.name(b).lower()[:19], i)
    for old, nm, src in spec["anim"]:
        if src == "self":
            if nm.lower()[:19] not in own:
                raise SystemExit("fighter has no animation %s" % nm)
            anim_map[old] = 0x190 + own[nm.lower()[:19]]
            print("  anim 0x%x -> fighter's own %s (id 0x%x)" % (old, nm, anim_map[old]))
            continue
        z = anim_swap.anim_items(open(src, "rb").read()).get(nm[:19])
        if z is None:
            raise SystemExit("animation %s not in %s" % (nm, src))
        slot = free.pop(0)
        rep[slot] = mka_convert.retarget(z, nm)
        anim_map[old] = 0x190 + slot
        print("  anim 0x%x -> slot %d (id 0x%x) = %s" % (old, slot, 0x190 + slot, nm))
    proc_map, str_map = {}, {}
    prefix_old, prefix_new = spec["func"], spec.get("name")

    remap = spec.get("remap_procs") == "yes"

    def proc(p):
        if p not in proc_map:
            name, doff, widx, cnt = dm.procs[p - 1]
            nn = dm.name(name)
            own_tbl = remap and next((x for x in FIGHTER_TABLES if nn.endswith(x)), None)
            if own_tbl and any(m.name(q[0]).endswith(own_tbl) for q in m.procs):
                # a per-fighter table (player data, bones...): the recipient's own
                proc_map[p] = next(i + 1 for i, q in enumerate(m.procs) if m.name(q[0]).endswith(own_tbl))
                print("  proc %d %s -> own %s (%d)" % (p, nn, m.name(m.procs[proc_map[p] - 1][0]), proc_map[p]))
                return proc_map[p]
            if doff == 0:          # import (e.g. g_game_info): link to the fighter's own import
                proc_map[p] = m.proc_index(nn) or m.add_proc(nn, b"", b"", 0)
            elif m.proc_index(nn) and m.procs[m.proc_index(nn) - 1][1]:
                proc_map[p] = m.proc_index(nn)          # same proc from an earlier transplant
            else:
                desc, nf, count = dm.proc_desc(p)
                types = desc[4:4 + nf]
                data = bytes(dm.data[4 * widx:4 * (widx + nf * cnt)])
                if set(types) & {3, 4, 0x85} and remap:
                    proc_map[p] = 0                    # (a reference back to itself stays 0)
                    w_ = list(struct.unpack("<%dI" % (nf * cnt), data))
                    for k_ in range(nf * cnt):
                        t_, v_ = types[k_ % nf], w_[k_]
                        if v_ == 0 or v_ == 0xBABABABA:
                            continue
                        if t_ == 4:
                            w_[k_] = string(v_)
                        elif t_ == 0x85:
                            w_[k_] = proc(v_)
                        elif t_ == 3:
                            if v_ in func_map:
                                w_[k_] = func_map[v_]
                            else:
                                print("  WARNING: proc %s names donor function #%d, not copied" % (nn, v_))
                    data = struct.pack("<%dI" % (nf * cnt), *w_)
                elif set(types) & {3, 4, 0x85}:
                    print("  WARNING: proc %s holds function/string/proc references; copied unchanged" % nn)
                proc_map[p] = m.add_proc(nn, desc, data, cnt)
            print("  proc %d %s -> %d" % (p, nn, proc_map[p]))
        return proc_map[p]

    def string(o):
        if o not in str_map:
            s = bytes(dm.s4c[o - 1:]).split(b"\0")[0]
            str_map[o] = add_string(m, s)
            print("  string %r -> %d" % (s.decode("latin1"), str_map[o]))
        return str_map[o]

    auto = "auto" in spec["also"]
    names = [spec["func"]] + [x for x in spec["also"] if x != "auto"]
    if spec.get("fatality"):              # a fatality's second script runs on the victim (Smoke)
        dp = next(i for i, p in enumerate(dm.procs) if dm.name(p[0]).endswith("_fat_data_tbl")) + 1
        ddesc, dnf, dcnt = dm.proc_desc(dp)
        dw = struct.unpack_from("<%dI" % (dnf * dcnt), dm.data, 4 * dm.procs[dp - 1][2])
        second = next(dw[e * dnf + 2] for e in range(dcnt) if dw[e * dnf + 1] == dm.func_index(spec["func"]))
        if second and dm.name(dm.funcs[second - 1][0]) not in names:
            names.append(dm.name(dm.funcs[second - 1][0]))
    # reactions that run a function of the attacker's own module (kind 3 rows, or the donor mod's
    # roster rows) would run the RECIPIENT's function of that number: copy the function along and
    # give it a row of its own
    rx_donor = {}
    if spec.get("rx_rows") is not None:
        xp = spec.get("xbe") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..",
                                             "orig", "mkd", "default.xbe")
        for r, row in xbe_rx_rows(xp).items():
            if row[0] == 3:
                rx_donor[r] = row
        for r, fn_, h, c, fl in spec.get("reaction", []):
            rx_donor[r] = (3, fn_, h, c, fl)
    rx_used = {}
    if auto:
        todo = list(names)
        while todo:
            fi = dm.func_index(todo.pop(0))
            words = mko_write.function_words(dm, fi)
            w = 0
            while w < len(words) and words[w]:
                nat, argc = words[w], words[w + 1] & 0xFFFF
                for ai in range(argc):
                    k0 = ARG_KINDS.get((nat, ai))
                    if spec.get("remap_procs") == "yes" and (k0 == "proc" or (k0 == "proc2" and words[w + 2] == 2)):
                        for fn_ in donor_proc_funcs(dm, words[w + 2 + ai]):
                            if fn_ not in names:
                                names.append(fn_)
                                todo.append(fn_)
                    rf = None
                    if nat == 52 and ai == 0 and words[w + 2] in HOST_RX:
                        rows = HOST_RX[words[w + 2]] if argc == 1 else words[w + 3:w + 2 + argc]
                        for r in rows:
                            if r in rx_donor:
                                rx_used[r] = rx_donor[r]
                                fn_ = dm.name(dm.funcs[rx_donor[r][1] - 1][0])
                                if fn_ not in names:
                                    names.append(fn_)
                                    todo.append(fn_)
                    if (nat, ai) in RX_ARGS and words[w + 2 + ai] in rx_donor:
                        rx_used[words[w + 2 + ai]] = rx_donor[words[w + 2 + ai]]
                        rf = rx_donor[words[w + 2 + ai]][1]
                    if ARG_KINDS.get((nat, ai)) == "func" or rf:
                        fn_ = dm.name(dm.funcs[(rf or words[w + 2 + ai]) - 1][0])
                        if fn_ not in names:
                            names.append(fn_)
                            todo.append(fn_)
                w += 2 + argc
        print("  functions:", ", ".join(names))
    old_idx = [dm.func_index(n) for n in names]
    for n, i in zip(names, old_idx):
        if not i:
            raise SystemExit("donor has no function " + n)
    if spec.get("anim_auto"):
        dak = main_anims(dd, dk)
        ditems = ces.nested_items(ces.top_chunks(dd)[dak][1])[1]
        for fi in old_idx:
            words = mko_write.function_words(dm, fi)
            w = 0
            while w < len(words) and words[w]:
                nat, argc = words[w], words[w + 1] & 0xFFFF
                for ai in range(argc):
                    a = words[w + 2 + ai]
                    if (nat, ai) in AUTO_ANIM and 0x190 <= a < top and a not in anim_map:
                        z = ditems[a - 0x190][2] if a - 0x190 < len(ditems) else b""
                        if z[:3] != b"MKA":
                            print("  WARNING: donor main anim 0x%x is empty" % a)
                            continue
                        nm = mka_convert.name(z)
                        if nm.lower()[:19] in own and items[own[nm.lower()[:19]]][2] == z:
                            anim_map[a] = 0x190 + own[nm.lower()[:19]]
                            print("  anim 0x%x -> fighter's own %s (id 0x%x)" % (a, nm, anim_map[a]))
                            continue
                        if not free:
                            raise SystemExit("no free main anim slot for %s" % nm)
                        slot = free.pop(0)
                        rep[slot] = z
                        own[nm.lower()[:19]] = slot
                        anim_map[a] = 0x190 + slot
                        print("  anim 0x%x -> slot %d (id 0x%x) = %s" % (a, slot, 0x190 + slot, nm))
                w += 2 + argc
    if rep:
        repl[ak] = mkd_model.rebuild_section(sec, rep)
    rx_map = {}
    free_rows = list(spec.get("rx_rows") or [])
    for r in sorted(rx_used):
        if not free_rows:
            raise SystemExit("no free reaction row for donor row 0x%x" % r)
        rx_map[r] = free_rows.pop(0)

    # helpers an earlier transplant from the same donor already added (same name and length, e.g.
    # Tanya's tanya_kill_projectile_pfx for both of Shang Tsung's fireballs) are reused, not copied
    # again: fighters seem to have a script module budget (Shang crashed at fight load just past it)
    reuse = {}
    for j, (fname, fi) in enumerate(zip(names, old_idx)):
        if j == 0:
            continue
        ti = m.func_index(fname)
        if ti and len(mko_write.function_words(m, ti)) == len(mko_write.function_words(dm, fi)):
            reuse[fi] = ti
    func_map, nxt = {}, len(m.funcs) + 1
    for o in old_idx:
        if o in reuse:
            func_map[o] = reuse[o]
        else:
            func_map[o] = nxt
            nxt += 1

    for j, (fname, fi) in enumerate(zip(names, old_idx)):
        if fi in reuse:
            print("  function %s: already in the module as #%d, reused" % (fname, reuse[fi]))
            continue
        words = mko_write.function_words(dm, fi)
        has_jumps = False
        w = 0
        while words[w]:
            has_jumps |= words[w] in JUMPS
            w += 2 + (words[w + 1] & 0xFFFF)
        outw, w = [], 0
        while w < len(words):
            nat = words[w]
            if nat == 0:
                outw.append(0)
                break
            meta = words[w + 1]
            args = list(words[w + 2:w + 2 + (meta & 0xFFFF)])
            w += 2 + len(args)
            if j == 0 and nat == 129 and spec.get("retime"):
                t_ = struct.unpack("<f", struct.pack("<I", args[0]))[0]
                if t_ in spec["retime"]:
                    args[0] = struct.unpack("<I", struct.pack("<f", spec["retime"][t_]))[0]
            for sn, si, old, new in spec.get("setint", []):
                if sn == nat and si < len(args) and args[si] == old:
                    args[si] = new
            if j == 0:
                for sa in spec.get("setarg", []):
                    if sa[0] == nat and sa[1] < len(args) and sa[4] is not None and \
                            args[sa[1]] == struct.unpack("<I", struct.pack("<f", sa[2]))[0]:
                        args[sa[1]] = struct.unpack("<I", struct.pack("<f", sa[3]))[0]
                        if sa[4]:
                            sa[4] = None          # "first": done
            if nat in spec["drop"]:
                if has_jumps:
                    print("  WARNING: %s has jumps, n%d kept" % (fname, nat))
                else:
                    continue
            for ai in range(len(args)):
                kind = ARG_KINDS.get((nat, ai))
                if args[ai] == 0xBABABABA or (kind in ("str", "proc") and args[ai] == 0):
                    continue      # placeholder patched at run time by the FF01 before it
                if kind == "proc2" and (args[0] == 2 or (args[0] == 0 and 1 <= args[ai] <= len(dm.procs)
                                                         and "attrib" in dm.name(dm.procs[args[ai] - 1][0]))):
                    args[ai] = proc(args[ai])     # FF12(0, p) also names an attack's attributes proc
                elif kind == "proc":
                    args[ai] = proc(args[ai])
                elif kind == "func":
                    if args[ai] not in func_map:
                        raise SystemExit("%s starts donor function #%d (%s): add it with also =" %
                                         (fname, args[ai], dm.name(dm.funcs[args[ai] - 1][0])))
                    args[ai] = func_map[args[ai]]
                elif kind == "anim" and 0x190 <= args[ai] < top:
                    if args[ai] not in anim_map:
                        print("  WARNING: %s uses main anim 0x%x without an `anim =` line" % (fname, args[ai]))
                    else:
                        args[ai] = anim_map[args[ai]]
                elif kind == "str":
                    args[ai] = string(args[ai])
                if (nat, ai) in RX_ARGS and args[ai] in rx_map:
                    args[ai] = rx_map[args[ai]]
            if nat == 52 and args and args[0] in HOST_RX:
                rows = list(HOST_RX[args[0]]) if len(args) == 1 else args[1:]
                new_rows = [rx_map.get(r, r) for r in rows]
                if len(args) > 1:
                    args[1:] = new_rows
                elif new_rows != rows:
                    if has_jumps:
                        print("  WARNING: %s has jumps: host op 0x%x keeps the donor's reaction rows" % (fname, args[0]))
                    else:
                        args += new_rows
                        meta = (meta & ~0xFFFF) | len(args)
            if j == 0:
                for sn, si, sv in spec.get("setstr", []):
                    if sn == nat and si < len(args):
                        args[si] = add_string(m, sv.encode("latin1"))
                nat = spec.get("renative", {}).get(nat, nat)
            outw += [nat, meta] + args
        attack = dm.funcs[fi - 1][2]
        nname = prefix_new if j == 0 and prefix_new else fname
        n = m.add_func(nname, outw, proc(attack) if attack else 0)
        assert n == func_map[fi]
        print("  function %s -> #%d %s (%d words)" % (fname, n, nname, len(outw)))

    extra = []
    if spec.get("fatality"):
        slot = int(spec["fatality"])
        dp = next(i for i, p in enumerate(dm.procs) if dm.name(p[0]).endswith("_fat_data_tbl")) + 1
        ddesc, dnf, dcnt = dm.proc_desc(dp)
        dw = struct.unpack_from("<%dI" % (dnf * dcnt), dm.data, 4 * dm.procs[dp - 1][2])
        ent = next(e for e in range(dcnt) if dw[e * dnf + 1] == old_idx[0])
        rec = list(dw[ent * dnf:(ent + 1) * dnf])
        # record 3 = hara-kiri (FUN_00077400): the stock ones load no anim section (string 0)
        secname = bytes(dm.s4c[rec[0] - 1:]).split(b"\0")[0].decode("latin1") if rec[0] else ""
        rec[0] = add_string(m, secname.encode()) if secname else 0
        rec[1] = func_map[old_idx[0]]
        rec[2] = func_map[rec[2]] if rec[2] else 0
        pdi = next(i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_player_data"))
        pdw = m.procs[pdi][2]
        cur = struct.unpack_from("<I", m.data, 4 * (pdw + 33))[0]
        if cur == 0:
            fname0 = m.name(m.procs[pdi][0])[:-len("_player_data")]
            fp = m.add_proc(fname0 + "_fat_data_tbl", ddesc, bytes(4 * dnf * dcnt), dcnt)
            pdw = m.procs[pdi][2]
            struct.pack_into("<I", m.data, 4 * (pdw + 33), fp)
            print("  new proc %d %s_fat_data_tbl (player data field 33)" % (fp, fname0))
        else:
            fp = cur
        struct.pack_into("<%dI" % dnf, m.data, 4 * (m.procs[fp - 1][2] + (slot - 1) * dnf), *rec)
        print("  fatality %d = function #%d, anims %s" % (slot, rec[1], secname))
        # the game looks fatality anim sections up by name in the shared fatalityanims.ssf first
        # (FUN_000778F0), so a stock section needs no copy in the fighter's pack (22-section limit)
        if not secname:
            print("  fatality %d loads no anim section" % slot)
        elif secname.lower() in shared_fat_secs() and spec.get("append_fat_sec", "no") != "yes":
            print("  fatality anims %s: shared pack (fatalityanims.ssf), not appended" % secname)
        else:
            dnames = donor_names()
            sidx = next(i for i, (n_, t_) in enumerate(dnames) if n_.lower() == secname.lower())
            extra.append((sidx, dnames[sidx]))

    # particle module: name it in a free slot of the *_particles list, append the donor's file
    append = []
    if spec.get("particles") == ["auto"]:
        # donor fx modules that define effect names the copied functions use (fight_fx / blood_fx
        # are in every fighter's list already)
        dnames = donor_names()
        dtops = ces.top_chunks(dd)
        used = {bytes(dm.s4c[o - 1:]).split(b"\0")[0] for o in str_map}
        spec["particles"] = [n_ for i, (n_, t_) in enumerate(dnames)
                             if n_.endswith("fx.mko") and n_ not in ("fight_fx.mko", "blood_fx.mko")
                             and any(u + b"\0" in dtops[i][1] for u in used if len(u) > 3)]
        print("  auto particles:", ", ".join(spec["particles"]) or "-")
    for pname in spec.get("particles", []):
        pi = next(i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_particles"))
        name, doff, widx, cnt = m.procs[pi]
        words = list(struct.unpack_from("<%dI" % cnt, m.data, 4 * widx))
        if any(bytes(m.s4c[x - 1:]).split(b"\0")[0].lower() == pname.lower().encode() for x in words if x):
            print("  particles: %s already listed" % pname)
            continue
        # the list is zero-terminated: fill the first 0 and keep one 0 after it
        k = words.index(0) if 0 in words else len(words)
        if k + 1 >= len(words):
            m.grow_proc(pi + 1, k + 2 - len(words))
            name, doff, widx, cnt = m.procs[pi]
        struct.pack_into("<I", m.data, 4 * (widx + k), add_string(m, pname.encode()))
        print("  particles slot %d = %s (list now %d long)" % (k + 1, pname, m.procs[pi][3]))
        dnames = donor_names()
        sidx = next(i for i, (n_, t_) in enumerate(dnames) if n_.lower() == pname.lower())
        extra.append((sidx, dnames[sidx]))
    for sidx, (n_, t_) in extra:
        append.append((ces.top_chunks(dd)[sidx][0], ces.top_chunks(dd)[sidx][1]))
    extra_line = ", ".join("%s %d" % (n_, t_) for sidx, (n_, t_) in extra)

    # the donor's sh_ section (models + particle textures): chunk 2 for most fighters, but not all
    # (Kira's pack has other files first), so find it by name in the XBE pack table
    try:
        DSH = next(i for i, (n_, t_) in enumerate(donor_names())
                   if n_.lower().startswith("sh_"))
    except (StopIteration, SystemExit, Exception):
        DSH = 2
    if spec["textures"] == ["auto"]:
        # donor sh_ items the fighter lacks: models named in the copied strings, then textures named
        # in those strings, in the appended particle modules or inside the copied models
        dsh = sec_items(ces.top_chunks(dd)[DSH][1])
        have = {nm for t, nm, b in sec_items(tops[2][1])}
        dtops = ces.top_chunks(dd)
        blobs = [bytes(m.s4c)] + [dtops[sidx][1] for sidx, nt in extra]
        want = [nm for t, nm, b in dsh if t == 4 and nm not in have and nm.encode() + b"\0" in blobs[0]]
        want += [nm for t, nm, b in dsh if nm in spec.get("host_props", []) and nm not in have and nm not in want]
        import re
        models = b"".join(b for t, nm, b in dsh if nm in want)
        # a model names its textures by the texture's INTERNAL name (stored in the texture item's
        # header as a length-prefixed string, e.g. "ermac_projectile" in EMC_ERMAC_PROJECTILE_000)
        tex_ids = {w for w in re.findall(rb"[A-Za-z_0-9]{4,}", models) if not w.startswith(b"PAD128")}
        for t, nm, b in dsh:
            if nm in have or nm in want or t == 8 or len(nm) < 3 or "." in nm:
                continue
            key = nm.encode()
            if any(key in x for x in blobs) or (t in (2, 3) and b[1:1 + b[0]] in tex_ids):
                want.append(nm)
        spec["textures"] = want
        print("  auto textures/models:", ", ".join(want) or "-")
    if spec["textures"]:
        dsh = sec_items(ces.top_chunks(dd)[DSH][1])
        fsh = sec_items(tops[2][1])
        have = {nm for t, nm, b in fsh}
        add = []
        for nm in spec["textures"]:
            it = next((x for x in dsh if x[1] == nm), None)
            if it is None:
                raise SystemExit("donor sh_ section has no %s" % nm)
            if nm not in have:
                if spec.get("tint") == "green" and it[0] in (2, 3):
                    try:
                        it = (it[0], it[1], tint_green(it[2]))
                    except Exception:
                        print("  (%s: not a P8 texture, not tinted)" % it[1])
                add.append(it)
        if spec.get("tint") and spec["tint"] != "green":
            def tint_safe(t, n_, b):
                try:
                    return tint(b, spec["tint"]) if t in (2, 3) else b
                except Exception:
                    print("  (%s: not a P8 texture, not tinted)" % n_)
                    return b
            add = [(t, n_, tint_safe(t, n_, b)) for t, n_, b in add]
        newsec = sec_append(tops[2][1], add)
        # a model item starts with u32 first, u32 last = the range of its textures among the section's
        # type-3 items (Sub-Zero: ICEBALL 0..2 = ball, tail, glow; ICEBLOCK 3..3; WEAPON_RF 8..7 = none).
        # Copied models keep the donor's range, which points at the wrong textures in the fighter's
        # list (Frost's iceball glow drew as a white sheet), so shift both words to the same textures.
        dtex = [nm for t, nm, b in dsh if t == 3]
        ntex = [nm for t, nm, b in sec_items(newsec) if t == 3]
        fix = {}
        for t, nm, b in add:
            if t == 4:
                di = struct.unpack_from("<I", b, 0)[0]
                if di < len(dtex) and dtex[di] in ntex:
                    fix[nm] = ntex.index(dtex[di])
                    print("  model %s: textures from %s, first index %d -> %d" % (nm, dtex[di], di, fix[nm]))
                else:
                    print("  WARNING: model %s texture index %d not resolved" % (nm, di))
        if fix:
            def shifted(b, first):
                f0, l0 = struct.unpack_from("<2I", b, 0)
                return struct.pack("<2I", first, l0 + first - f0) + b[8:]
            add = [(t, nm, shifted(b, fix[nm])) if nm in fix else (t, nm, b) for t, nm, b in add]
            newsec = sec_append(tops[2][1], add)
        repl[2] = newsec
        print("  textures added to chunk 2:", ", ".join(x[1] for x in add))

    repl[mk] = m.build()
    newd = mkd_model.rebuild_ssf(d, repl)
    if append:
        newd = mkd_model.append_sections(newd, append)
    open(out, "wb").write(newd)
    print("wrote %s" % out)
    print("roster.ini: special = <button> %d <inputs>" % func_map[old_idx[0]])
    for r, nr in sorted(rx_map.items()):
        k_, fn_, h, c, fl = rx_used[r]
        print("roster.ini: reaction = 0x%x %d %d %d 0x%x" % (nr, func_map[fn_], h, c, fl))
    if extra_line:
        print("roster.ini: add `%s` to the end of `extra =`" % extra_line)


if __name__ == "__main__":
    main()
