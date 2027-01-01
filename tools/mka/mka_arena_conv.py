#!/usr/bin/env python3
"""An Armageddon (Xbox) arena's own script module -> a Deception arena module (Dec 28 2026).

mka_arena.py used to put a Katakombs module with Armageddon's floor, start spots and lights into the pack, so none
of the arena's own code ran (traps / props / effects were hand tables + host code). Here the whole module is
converted with mk7_conv (the fighter native map + tools/mka/mk7x_arena.json for the arena natives), and the
arena's effects module (`<x>_fx.mko`, named in `*_arena_particles`) goes into the pack as a third section.

Record layouts (checked on Katakombs / Beetle Lair against every Armageddon arena):
  *_data     words 0..42 are Deception's 43 fields (0 model .sec, 1 near, 2 far, 14..22 music / bank ids,
             25 startup func, 26 cleanup func, 27 reload func, 28 background flags, 29 collision item,
             39 particles proc, 42 levels proc); Armageddon adds 43..46 (left out).
  *_levels   27 words per floor in both games (0 floor y, 1 floor startup func, 2 fatality setup func,
             3..14 start spots, 18..20 light procs, 25 wall-hider func).
  lights     the same {1, 0, 3, rgba} / {3, flag, 1, rgba, turn} records.

convert(a, fx7, tmpl, names, log) -> (module bytes, fx module bytes or None, report dict)
  a      parsed Armageddon module (mk7.parse), fx7 = big-endian fx module bytes or None
  tmpl   Deception template module bytes (Katakombs' .mko: record layouts / type descriptors)
  names  {Armageddon string: our string} (model section, collision item, fx module names)
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import mk7          # noqa: E402
import mk7_conv     # noqa: E402
import mko_write    # noqa: E402

ARENA = {int(k, 16): v for k, v in json.load(open(os.path.join(HERE, "mk7x_arena.json"))).items() if k[:2] == "0x"}


# Armageddon natives done by host code (src/recomp/mkarena.inc.c, native 52 op 0x200..); these win over every map
HOST = {
    0x20000E3: 0x20F, 0x20000EC: 0x210, 0x20000EB: 0x211, 0x20000E6: 0x212, 0x20000E7: 0x213, 0x20000E4: 0x214,
    0x2000055: 0x215, 0x20000EA: 0x216, 0x20000ED: 0x217, 0x20000EE: 0x218, 0x20000E8: 0x219,     # wall hider
    0x20000DD: 0x21A, 0x20000E5: 0x21B, 0x20000E9: 0x212,
    0x2000153: 0x203, 0x2000157: 0x204, 0x2000156: 0x205, 0x2000154: 0x206, 0x2000155: 0x207,
    0x2000152: 0x208, 0x2000151: 0x208,                                                          # tracked sounds
    0x2000124: 0x201, 0x100011E: 0x202, 0x2000018: 0x221, 0x3000229: 0x223, 0x300021D: 0x224, 0x10000CF: 0x225, 0x1000113: 0x226, 0x300017E: 0x227, 0x2000127: 0x228, 0x10001D0: 0x229, 0x3000230: 0x232, 0x10000DC: 0x233, 0x10001D7: 0x234, 0x300022C: 0x235, 0x1000171: 0x236, 0x100019D: 0x237, 0x40001F5: 0x238, 0x10001D2: 0x23B, 0x2000125: 0x23D, 0x2000126: 0x23E, 0x200015A: 0x23F,                                                         # vec3 copy, abs
}
# Konquest story scenes (NPC entrances, dialogue, faders, stage reloads) and other things with no Versus use: nothing
NOOP = [0x10000E3, 0x10000E4, 0x10000E5, 0x10000E6, 0x10000E9, 0x10000EB, 0x10000EC, 0x10000EE, 0x10000F0, 0x10000F1,
        0x10000F2, 0x10000F3, 0x1000090, 0x1000203, 0x200001A, 0x2000179, 0x4000023, 0x4000024, 0x400002D, 0x4000037,
        0x400003B, 0x400009D, 0x4000190, 0x40001BC, 0x40001C3, 0x4000228, 0x4000284, 0x4000285, 0x40002E4, 0x40002E5,
        0x40002E6,
        0x2000032, 0x20000DB]       # arena pick-up weapons (load_bgnd_style / place weapon): only with a style (convert weapon=)
SND_ARGS = (0x203, 0x204, 0x205)
# Deception arena natives whose argument is a function # of the arena module (tools/arena/data/arena_natives.json,
# docs/ARENA_ENGINE.md); negative = host op
FUNC_ARGS = [(4, 0), (533, 1), (533, 2), (628, 1), (629, 1), (630, 1), (735, 4), (881, 0), (897, 0), (911, 2), (912, 0),
             (926, 1), (961, 3), (982, 2), (1135, 1), (-0x216, 0)]   # 1135 = xfer_player_proc_to_script(obj, func #)


def arena_natives():
    """Armageddon native -> Deception native for the arena map entries with a firm answer (fighter map wins)"""
    n = 0
    for k, v in ARENA.items():
        if isinstance(v["mkd"], int) and k not in mk7_conv.NAT:
            mk7_conv.NAT[k] = v["mkd"]
            n += 1
    for k, op in HOST.items():
        if op in [int(x, 16) for x in os.environ.get("MKA_SKIP_OPS", "").split(",") if x]:
            continue
        mk7_conv.NAT[k] = ("host", op)
    for k in NOOP:
        mk7_conv.NAT[k] = ("host", 0x200)
    for op in SND_ARGS:
        mk7_conv.KINDS[(-op, 1)] = "snd"
    for k in FUNC_ARGS:
        mk7_conv.KINDS[k] = "func"
    mk7_conv.NAT[0x3000121] = 683          # trap camera shot (Armageddon 0x60520 = Deception 0x54DE0, same 10 args)
    mk7_conv.NAT[0x300022C] = 1549          # pdata +0x14 = the opponent's object (same code as Deception 1549)
    mk7_conv.KINDS[(867, 0)] = "arow"       # int_to_float(0x165 + k): an arena reaction slot row
    mk7_conv.KINDS[(914, 1)] = "arowf"      # bgnd_current_rx_set_info(4, 357.0f): the same row as a float literal
    mk7_conv.KINDS[(-0x225, 1)] = "func"
    return n


def blank(tmpl):
    m = mko_write.Module(tmpl)
    m.funcs, m.code, m.procs = [], bytearray(), []
    m.data, m.names, m.s4c = bytearray(), bytearray(), bytearray(b"\0\0\0\0")
    return m


class Env:
    """what mk7_conv asks; arenas have no fighter animations / reaction rows of their own yet"""
    attr_desc = b""

    def __init__(self, t, log, A=None, base=0x2400):
        self.t, self.log, self.A, self.base = t, log, A, base   # t = template module (Deception), A = mka_fighter.Mka
        self.unknown = {}
        self.sounds = []
        self.snd, self.lines, self.banks = {}, [], set()
        self.main = None
        self.game_info = None
        self.record = None
        self.extra, self.extra_ix, self.free, self._dcommon, self.main = [], {}, [], None, None

    def anim(self, c, v):
        """3000 + k = the arena's own BGND_ANI_<k+1> (its anims section is shipped as is); 300 + k = Armageddon's shared
        anim k -> Deception's shared anim of the same name (100 + i), else a copy appended to the arena's anims
        section (3000 + base + j, self.extra)"""
        if 300 <= v < 600 and self.A is not None and c is self.main:
            t, n, b = self.A.common[v - 300]
            n = n.split("__", 1)[-1]
            if n in self.dcommon():
                return 100 + self.dcommon()[n]
            if n not in self.extra_ix:
                if not self.free:
                    self.log("  [anim] %s: shared %s missing in Deception, no free arena anim slot" % (c.where, n))
                    return 0x190
                k = self.free.pop(0)
                self.extra_ix[n] = k
                self.extra.append((k, b))
                self.log("  [anim] %s: shared %s copied into arena anim slot %d" % (c.where, n, k))
            return 3000 + self.extra_ix[n]
        if not 3000 <= v < 3100:
            self.log("  [anim] %s: id %d left as is" % (c.where, v))
        return v

    def dcommon(self):
        if self._dcommon is None:
            import gc_mko, add_special
            art = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "orig", "mkd", "art")
            S = gc_mko.ssf_sections(os.path.join(art, "misc_anims_list.ssf"))
            self._dcommon = {n.split("__", 1)[-1]: i for i, (t, n, b) in enumerate(add_special.sec_items(S[2][1]))
                             if b[:3] == b"MKA"}
        return self._dcommon

    def frames(self, c, v):
        return 20

    def kind_arow(self, c, v):
        """Armageddon arena reaction slot k = row 0x165 + k (up to 25 slots); Deception's 8 slots are rows 0xE6..0xED,
        slots 8+ are kind-5 rows 0xBE0 + k - 8 of the enlarged table (host op 0x225 fills them)"""
        if c is not self.main or not 0x165 <= v < 0x165 + 25:     # only the arena module's reaction handler
            return v
        k = v - 0x165
        return 0xE6 + k if k < 8 else 0xBE0 + k - 8

    def kind_arowf(self, c, v):
        """the arena reaction slot row as a float literal (Evil Tower's handler: set_info(4, 357.0f) = slot 0)"""
        f = struct.unpack("<f", struct.pack("<I", v & 0xFFFFFFFF))[0]
        if f != int(f):
            return v
        r = self.kind_arow(c, int(f))
        return v if r == int(f) else struct.unpack("<I", struct.pack("<f", float(r)))[0]

    def rx(self, c, v):
        self.log("  [rx] %s: row 0x%x left as is" % (c.where, v))
        return v

    def sound(self, c, v):
        if v in (0, 0xFFFFFFFF) or v >= 0xDEAD0000:
            return v
        self.sounds.append((c.where, v))
        if v in self.snd:
            return self.snd[v]
        if not self.A or (v >> 16) >= 0x158:
            return 0xFFFFFFFF
        bank, ev, gain, cat = self.A.sound(v)
        r = self.base + len(self.lines)        # the arena's own block of mod sound ids (roster.ini [sounds])
        self.lines.append("0x%X = mka_%s %d %.2f 5" % (r, bank, ev, gain or 1.0))
        self.banks.add(bank)
        self.snd[v] = r
        return r

    def proc(self, c, k, p, ty, rows):
        nm = p["name"]
        if nm == "g_game_info":     # Armageddon's game block (0x831A40); host op 0x220 copies Deception's fields in
            self.game_info = c.m.add_proc("ma_game_info", bytes([3, 0, 0, 1, 0, 0, 0, 0]), bytes(4 * 0x60), 0x60)
            return self.game_info
        if nm == self.record and len(ty) >= 43 and p["count"] == 1:
            i = self.t.proc_index(next(self.t.name(q[0]) for q in self.t.procs if self.t.name(q[0]).endswith("_data")))
            desc, nf, cnt = self.t.proc_desc(i)
            tw = struct.unpack_from("<%dI" % nf, self.t.data, 4 * self.t.procs[i - 1][2])
            row = [c.value(t, v, p["refs"]) for t, v in zip(ty[:43], rows[0][:43])]
            for w in range(14, 23):                     # music / bank ids: the arena .ini's music = line sets them
                row[w] = tw[w]
            row[23] = row[24] = 0                       # native ptrs
            return c.m.add_proc(nm, desc, struct.pack("<43I", *row), 1)
        return None

    def load(self, c, i, n, a):
        return None


# Deception natives of the arena's own hazards / death traps (danger zones, collision callbacks, reaction handler and
# slots, stage fatality start): left out while an arena keeps the hand-made traps of mka_arena.py (own_traps=False)
TRAP_NATIVES = {735, 736, 737, 738, 739, 740, 742, 744, 982, 912, 926, 1338}
# Armageddon's NIS cut-scene player (load, bind actor, bind prop, bind by name, both fighters + play, finished, reset,
# play, let go) -> the host player of src/recomp/mkanis.inc.c; only with the arena's own traps (else: nothing)
NIS_HOST = {0x10000E4: 0x22A, 0x10000E6: 0x22B, 0x10000E5: 0x231, 0x10000E7: 0x231, 0x10000E8: 0x230, 0x10000E9: 0x22E,
            0x10000EB: 0x22C, 0x10000EC: 0x22D, 0x10000F0: 0x22F}
NIS_STR = [(-0x22A, 0), (-0x22B, 1), (-0x231, 1)]


def convert(a, fx7, tmpl, names, log=print, A=None, sound_base=0x2400, own_traps=False, anim_free=(), weapon=False):
    arena_natives()
    mk7_conv.ZERO_LEFT_OUT = True
    saved = {}
    if weapon:        # the pack carries a Deception weapon style for it (mka_arena.WEAPONS): the game's own arena weapon
        for k, v in ((0x2000032, 1173), (0x20000DB, 822)):     # load_bgnd_style(n, module name) / place weapon (same 24 args)
            saved[k] = mk7_conv.NAT.get(k)
            mk7_conv.NAT[k] = v
        mk7_conv.KINDS[(1173, 1)] = "str"
    if not own_traps:
        for k, v in list(mk7_conv.NAT.items()):
            if isinstance(v, int) and v in TRAP_NATIVES:
                saved[k] = v
                mk7_conv.NAT[k] = "drop"
    else:
        for k, op in NIS_HOST.items():
            saved[k] = mk7_conv.NAT.get(k)
            mk7_conv.NAT[k] = ("host", op)
        for k in NIS_STR:
            mk7_conv.KINDS[k] = "str"
    try:
        return _convert(a, fx7, tmpl, names, log, A, sound_base, list(anim_free))
    finally:
        mk7_conv.NAT.update({k: v for k, v in saved.items() if v is not None})
        for k in [k for k, v in saved.items() if v is None]:
            mk7_conv.NAT.pop(k, None)
        mk7_conv.ZERO_LEFT_OUT = False


def _convert(a, fx7, tmpl, names, log, A, sound_base, anim_free):
    t = mko_write.Module(tmpl)
    env = Env(t, log, A, sound_base)
    env.free = list(anim_free)
    lines = []
    m = blank(tmpl)
    c = mk7_conv.Conv(a, m, env, lambda s: (lines.append(s), log(s)), rename=lambda s: names.get(s, s))
    env.main = c
    s58 = a["hdr"][5]                               # Armageddon's own header names its arena record, like ours
    if 1 <= s58 <= len(a["procs"]) and a["procs"][s58 - 1]["name"].endswith("_data"):
        data = a["procs"][s58 - 1]
    else:
        data = max((p for p in a["procs"] if p["name"].endswith("_data") and p["count"] == 1),
                   key=lambda p: a["desc"][p["desc"] - 1 + 4])
    env.record = data["name"]
    di = c.proc(a["procs"].index(data) + 1)        # pulls in levels, lights, particles, startup / reload / cleanup
    for i, f in enumerate(a["funcs"]):              # everything else (functions only named from code paths / XBE)
        c.func(i + 1)
    for i, p in enumerate(a["procs"]):
        if p["count"]:
            c.proc(i + 1)
    m.s58 = di                                      # the engine takes the arena record as proc # s58 (stock: *_data)
    out = m.build()
    fx = None
    if fx7:
        f7 = mk7.parse(fx7)
        fm = blank(tmpl)
        fc = mk7_conv.Conv(f7, fm, env, lambda s: (lines.append(s), log(s)), rename=lambda s: names.get(s, s))
        for i, p in enumerate(f7["procs"]):
            if p["count"]:
                fc.proc(i + 1)
        for i in range(len(f7["funcs"])):
            fc.func(i + 1)
        # stock effects modules: s58 = their bgnd_effect list (Katakombs 11 of 11)
        fm.s58 = next((i + 1 for i, q in enumerate(fm.procs) if fm.name(q[0]) == "bgnd_effect"), len(fm.procs))
        fx = fm.build()
    unk = {}
    for s in lines:
        if "unknown, left out" in s:
            k = s.split("native ")[1].split("(")[0]
            unk[k] = unk.get(k, 0) + 1
    return out, fx, {"unknown": unk, "sounds": env.sounds, "funcs": len(m.funcs), "procs": len(m.procs),
                     "sound_lines": env.lines, "banks": sorted(env.banks), "anim_extra": env.extra}
