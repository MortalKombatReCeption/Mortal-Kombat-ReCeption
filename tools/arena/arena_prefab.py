#!/usr/bin/env python3
"""Death-trap prefabs: Deception's own arena traps taken out of a stock arena and put into an editor arena.

Most stock arenas build their traps from "danger zones" in their startup script (natives 735-744: a box or a
circle, a collision id of the type-7 range, a check function of the module). Native 919 makes the arena's stage
callback (FUN_0002D8F0) run that check function when a fighter is knocked into the zone; the check function
decides (death traps on, how high he flies) and starts the trap script (`*_do_*`), which moves the victim, runs
cameras, effects (by name, from the arena's particle module) and animations (shared ones, or ids 3000+ = the
arena's own anim section, module data word 38), and shows / hides / turns parts of the arena model by id.

A prefab = one trap: its zones, the script functions they reach (with their data procs and strings), the
startup lines that belong to it (zone setup, parts it animates, processes it starts), the model parts it uses,
the particle module and the anim section of its arena. Prefabs keep their place in the stock arena (scripts hold
positions as constants). All prefabs of one arena must come from the same stock arena (one particle module and
one anim section per arena pack).

usage:
  arena_prefab.py list <art dir> [pack.ssf]          traps of every stock arena (or one)
  arena_prefab.py show <art dir> <pack.ssf> <trap>    what a trap takes along
  arena_prefab.py apply <arena .ssf> <art dir> <pack.ssf> <trap>[,<trap>...] <out .ssf>
"""
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]
import ces          # noqa: E402
import mko_write    # noqa: E402

FF = 0xFF000000
JUMPS = (FF | 0x10, FF | 0x11)
# arguments that are function numbers of the module
FUNC_ARGS = {(4, 0), (629, 1), (735, 4), (881, 0), (912, 0), (926, 1), (961, 3), (897, 0), (FF | 0x13, 0)}   # 961 arg 3: debris piece script
# n925 _bgnd_collision_if_rx_override(row): the victim's next reaction becomes that hit-reaction row; the arena's
# reaction handler (n912) then turns the row into 230 + slot, and slot k (rows 0xE6..0xED, table 0x3F9BF8) runs
# the function n926 _load_script_as_reaction(k, func) loaded into it
# arguments that are strings (s4c offsets): effect names, camera scripts, models (corpus scan of every arena module)
STR_ARGS = {(645, 0), (646, 0), (785, 1), (810, 0), (847, 3), (865, 1), (873, 0), (893, 0), (904, 0),
            (927, 1), (928, 0), (929, 0), (930, 0), (957, 0), (984, 0), (985, 0), (986, 0), (1026, 0), (1038, 0),
            (1173, 1), (1214, 0), (1220, 4), (1272, 0), (1296, 1), (1473, 0), (1613, 0), (1615, 0), (1642, 0),
            (1643, 0), (1471, 0)}
# arguments that are data procs (vectors etc.; in the scan these always named a proc)
PROC_ARGS = {(31, 8), (284, 0), (285, 0), (287, 0), (288, 0), (289, 0), (697, 2), (722, 1), (722, 2), (745, 0),
             (807, 1), (975, 1), (976, 1), (1024, 0), (1275, 2), (1303, 2), (1304, 2), (1305, 2), (1307, 2),
             (1308, 2), (1329, 1), (1341, 1), (1342, 1), (1343, 1), (1344, 1), (1348, 0), (1351, 0), (1351, 3),
             (1353, 0), (1364, 0), (1365, 0), (1366, 0), (1366, 1), (1386, 2), (1397, 5), (1397, 6), (1428, 0),
             (1523, 1), (1524, 1), (1525, 1), (1526, 1), (1527, 1), (1528, 1), (1529, 1), (1531, 1), (1534, 1),
             (1558, 1), (1559, 1), (1560, 1), (1561, 1), (1565, 2), (1568, 2), (1575, 0), (1575, 1), (1575, 2),
             (1576, 0), (1576, 1), (1576, 2), (1577, 0), (1577, 1), (1577, 2), (1578, 0), (1578, 1), (1579, 0),
             (1580, 0), (1581, 0), (1581, 1), (1582, 0), (1582, 1), (1582, 2), (1583, 0), (1584, 0), (1587, 0),
             (1587, 1), (1588, 0), (1588, 1), (1588, 2), (1592, 0), (1592, 1), (1593, 0), (1594, 0), (1594, 1)}
# arguments that are part (sobj) ids of the arena model
SOBJ_ARGS = {(774, 0), (776, 0), (780, 0), (782, 0), (785, 0), (792, 0), (793, 0), (794, 0), (795, 0), (799, 0),
             (800, 0), (802, 0), (804, 0), (805, 0), (825, 0), (828, 0), (848, 0), (853, 0), (874, 0), (987, 0),
             (636, 0), (639, 0), (640, 0), (1536, 1), (831, 0), (832, 0), (833, 0)}
ROLE_SUFFIXES = ("_data", "_levels", "_particles", "_ambient_light1", "_char_light1", "_char_light2", "_bgnd_lights",
                 "_char_lights", "_bgnd_spec_light", "_bgnd_spec_lights")
ZONE_ARGS = {(735, 1), (736, 0), (744, 0)}      # danger zone slot (0..23)
GROUP_NATIVES = (955, 956, 957, 958, 960, 961)   # debris group slot natives (arg 0 = slot of n941)
# arena object slots (table 0x6226C0, 15 slots): n810(part, slot) makes a separate object of a model part in the
# startup (FUN_0002DF90); these natives take that slot as arg 0 (Slaughterhouse's floor planks: n931 crashed in
# 0x130526 on an empty slot)
OBJSLOT_NATIVES = (811, 931, 940, 975, 976, 990, 1174, 1175)
# natives that only work after a startup line set something up: {used native: startup natives to copy}
# (Slaughterhouse: n890 _bgnd_place_crack_when_plyr_hits_ground needs the crack object of n892, *0x469C78;
# without it the crack process 0x2EB40 crashed at 0x2EB63)
STARTUP_NEEDS = {890: (892,), 891: (892,)}
# natives that use a FIXED arena object slot (read in the code): n892 _bgnd_init_cracks (0x2EF10) makes the crack
# object from slot 0 (*0x6226C0, part 0xAA); Red Dragon crashed in 0x13D7E9 without slot 0's n810 block
OBJSLOT_FIXED = {890: {0}, 891: {0}, 892: {0}}
# arena script functions the ENGINE starts by number, so a prefab must keep them at that number:
# {stock pack: {function #: (function name, natives / reaction rows that lead there)}}
# Slaughterhouse: hit-reaction row 0xE5 (229, the grinder death, engine code 0x3DED0) starts #27
# slaughterhouse_fatality_cam via 0x543B0(*0x620F40, 0x1B, 0); without it the reaction crashed in the
# interpreter (0x12BE6E, NULL task ip)
PINNED = {"slaughterhouse.ssf": {27: "slaughterhouse_fatality_cam"}}
ZONE_SETUP = (737, 738, 739, 740, 742)          # set the last created zone's centre / width / depth / angle / radius
PLACEHOLDER = 0xBABABABA
# decoration a prefab leaves out (needs the stock arena's own models / animation setup): Netherbelly's hanging
# slaves n964 / n965 (crashed at load in 0x335F7 from 0x446A0 once the fence break brought its lower floor along)
DECOR_NATIVES = {964, 965, 1341, 1342, 1343, 1344}   # + camera hiders on parts found at run time (n1536 -> register)
# ... and their script functions (by name): NPC setup and cloth; calls to them become native 5
DECOR_FUNC_RE = r"_npc|npc_|slave"


def module_chunks(data):
    """(index of the arena script module, its Module, [other module chunk indices])"""
    tc = ces.top_chunks(data)
    main, others = None, []
    for i, (k, c) in enumerate(tc):
        try:
            m = mko_write.Module(c)
            names = [m.name(f[0]) for f in m.funcs]
        except Exception:      # noqa: BLE001
            continue
        if any(n.startswith("startup") for n in names) and main is None:
            main = (i, m)
        elif names:
            others.append(i)
    return main[0], main[1], others


def code_words(m):
    return list(struct.unpack_from("<%dI" % (len(m.code) // 4), m.code))


def func_ranges(m):
    """{1-based function #: (first word, end word)}: up to the next function (code after an `end` = jump targets)"""
    n = len(m.code) // 4
    st = sorted((f[1], i + 1) for i, f in enumerate(m.funcs))
    return {fi: (w, st[k + 1][0] if k + 1 < len(st) else n) for k, (w, fi) in enumerate(st)}


def instructions(words, a, b):
    """[(word pos, native, [args])] of words[a:b]"""
    out, p = [], a
    while p < b:
        c = words[p]
        if c == 0:
            out.append((p, 0, []))
            p += 1
            continue
        ac = words[p + 1] & 0xFFFF
        out.append((p, c, list(words[p + 2:p + 2 + ac])))
        p += 2 + ac
    return out


def f32(v):
    return struct.unpack("<f", struct.pack("<I", v))[0]


def u32f(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


class Source:
    """a stock arena pack: its script module, startup statements, danger zones, model parts"""
    def __init__(self, path):
        self.path = path
        self.data = open(path, "rb").read()
        self.tops = ces.top_chunks(self.data)
        self.mi, self.m, self.other = module_chunks(self.data)
        self.words = code_words(self.m)
        self.ranges = func_ranges(self.m)
        self.fname = {i + 1: self.m.name(f[0]) for i, f in enumerate(self.m.funcs)}
        self.startup = next(i for i, n in self.fname.items() if n.startswith("startup"))
        a, b = self.ranges[self.startup]
        self.st_ins = instructions(self.words, a, b)
        self.statements = self._statements(self.st_ins)
        self.zones = self._zones()
        s = bytes(self.m.s4c)
        self.str_starts = {i + 1 for i in range(len(s)) if (i == 0 or s[i - 1] == 0) and s[i] != 0}
        self._parts = None

    # ---------------------------------------------------------------- data words of the module's procs
    def proc_index(self, suffix):
        """1-based proc whose name ends in suffix; for "_data" the arena's own data proc (the biggest: Slaughterhouse
        also has a 3-word sh_data before it)"""
        hits = [i + 1 for i, p in enumerate(self.m.procs) if self.m.name(p[0]).endswith(suffix)]
        if suffix == "_data" and len(hits) > 1:
            return max(hits, key=lambda i: self.m.proc_desc(i)[1])
        return hits[0] if hits else 0

    def proc_words(self, p):
        name, doff, widx, cnt = self.m.procs[p - 1]
        desc, nf, count = self.m.proc_desc(p)
        return list(struct.unpack_from("<%dI" % (nf * cnt), self.m.data, 4 * widx)), desc[4:4 + nf], nf

    def string(self, off):
        return bytes(self.m.s4c[off - 1:]).split(b"\0")[0].decode("latin1") if off else ""

    def data_strings(self):
        """(particle module name, anim section name, bank) from the *_particles / *_data procs"""
        w, t, nf = self.proc_words(self.proc_index("_particles"))
        fx = self.string(w[0]) if w and w[0] else ""
        d, t, nf = self.proc_words(self.proc_index("_data"))
        return fx, self.string(d[38]) if len(d) > 38 and t[38] == 4 else "", d[15]

    # ---------------------------------------------------------------- startup
    @staticmethod
    def _statements(ins):
        """runs of register ops (FF02-FF0F, FF01) ending in one native call / jump: [(first ins, last ins)]"""
        out, start = [], 0
        for k, (p, c, a) in enumerate(ins):
            if c == 0 or c < FF or c in JUMPS or (c & 0xFF) in (0x12, 0x13, 0x14, 0x16, 0x09, 0x08, 0x07):
                out.append((start, k))
                start = k + 1
        if start < len(ins):
            out.append((start, len(ins) - 1))
        # a run of register / memory ops only (FF07 / FF08 / FF09 / FF12 end a statement, but compute values: the
        # arena object pointer before n1536 is FF02 FF02 FF12 FF08 FF07 FF03 FF01 n1536) goes with the next call;
        # copying only the last piece left the register unset (Netherbelly: crash 0x13D849 in the part lookup)
        def regonly(a, b):
            return all(ins[k][1] >= FF and ins[k][1] not in JUMPS and (ins[k][1] & 0xFF) not in (0x13, 0x14, 0x16)
                       and ins[k][1] != 0 for k in range(a, b + 1))
        k = 0
        while k + 1 < len(out):
            if regonly(*out[k]):
                out[k:k + 2] = [(out[k][0], out[k + 1][1])]
            else:
                k += 1
        # FF01(reg, n) writes a register into word n after its own end, i.e. into the arguments of a LATER call:
        # a statement holding such an FF01 and the statement it patches are one unit (merge the run between)
        pos = [p for p, c, a in ins]
        merged = True
        while merged:
            merged = False
            for si, (a, b) in enumerate(out):
                for k in range(a, b + 1):
                    p, c, args = ins[k]
                    if c != FF | 0x01 or len(args) < 2:
                        continue
                    tgt = p + 2 + len(args) + args[1]
                    sj = next((j for j, (x, y) in enumerate(out) if pos[x] <= tgt <= pos[y] + 2 + len(ins[y][2])), si)
                    if sj > si:
                        out[si:sj + 1] = [(a, out[sj][1])]
                        merged = True
                        break
                if merged:
                    break
        return out

    def _zones(self):
        """[{slot, shape, vid, arg3, func, setup: [(native, args)], stmts: set of statement indices}]"""
        zones, cur = [], None
        for si, (a, b) in enumerate(self.statements):
            p, c, args = self.st_ins[b]
            if c == 735:
                cur = {"shape": args[0], "slot": args[1], "vid": args[2], "arg3": args[3], "func": args[4],
                       "setup": [], "stmts": {si}}
                zones.append(cur)
            elif cur is not None and c in ZONE_SETUP:
                cur["setup"].append((c, args))
                cur["stmts"].add(si)
            elif cur is not None and c == 736 and args and args[0] == cur["slot"]:
                cur["stmts"].add(si)
                cur = None
        return zones

    def zone_geometry(self, z):
        """(cx, cy, cz, width, depth, angle, radius) of a zone's setup lines.
        From the game's code (docs/ARENA_ENGINE.md): shape 0 = box (width +0x0C, depth +0x10, y angle +0x14),
        shape 1 = cylinder, shape 2 = inverted cylinder (collision volume flag 8: inside is safe, leaving the circle
        sets it off: a ring-out). A cylinder's radius is the same field as a box's width (native 742 only calls
        738 for shapes 1 / 2), so a 738 on a cylinder is its radius. n735's 4th argument is the volume's height."""
        g = {"c": (0.0, 0.0, 0.0), "w": 1.0, "d": 1.0, "a": 0.0}
        for c, a in z["setup"]:
            if c == 737:
                g["c"] = tuple(f32(x) for x in a[:3])
            elif c in (738, 742):
                g["w"] = f32(a[0])
            elif c == 739:
                g["d"] = f32(a[0])
            elif c == 740:
                g["a"] = f32(a[0])
        if z["shape"] in (1, 2):
            return g["c"] + (0.0, 0.0, 0.0, g["w"])
        return g["c"] + (g["w"], g["d"], g["a"], 0.0)

    @staticmethod
    def zone_kind(z):
        """'box', 'circle' or 'ring_out' (inverted circle)"""
        return {1: "circle", 2: "ring_out"}.get(z["shape"], "box")

    @staticmethod
    def zone_height(z):
        v = z["arg3"]
        return f32(v) if v > 0x1000 else float(v)

    # ---------------------------------------------------------------- functions
    def calls(self, fi):
        """function #s one function names (function args, procs' function fields)"""
        out = set()
        a, b = self.ranges[fi]
        for p, c, args in instructions(self.words, a, b):
            for ai, v in enumerate(args):
                if (c, ai) in FUNC_ARGS and 0 < v <= len(self.m.funcs):
                    out.add(v)
                elif (c, ai) in STR_ARGS and v in self.str_starts:       # camera scripts etc. by name
                    nm = self.string(v)
                    out |= {i for i, n in self.fname.items() if n == nm}
            for pi in self.procs_of(fi, c, args):
                out |= self.proc_funcs(pi)
        return out

    def procs_of(self, fi, c, args):
        out = []
        n = len(self.m.procs)
        if c == FF | 0x12 and len(args) > 1 and args[0] == 2 and 0 < args[1] <= n:
            out.append(args[1])
        for ai, v in enumerate(args):
            if (c, ai) in PROC_ARGS and 0 < v <= n:
                out.append(v)
        return out

    def own_role(self, p):
        """the arena's own tables (data, levels, particles, lights): mapped onto the target arena's, never copied"""
        n = self.m.name(self.m.procs[p - 1][0])
        for suf in ROLE_SUFFIXES:
            if n.endswith(suf):
                return suf
        return None

    def proc_funcs(self, p, seen=None):
        seen = set() if seen is None else seen
        if p in seen or not self.m.procs[p - 1][1] or self.own_role(p):
            return set()
        seen.add(p)
        w, t, nf = self.proc_words(p)
        out = set()
        for k, v in enumerate(w):
            if t[k % nf] == 3 and 0 < v <= len(self.m.funcs):
                out.add(v)
            elif t[k % nf] == 0x85 and 0 < v <= len(self.m.procs):
                out |= self.proc_funcs(v, seen)
        return out

    def full_closure(self, funcs):
        """closure that also follows n925 reaction rows to the slot functions they run"""
        out = self.closure(funcs)
        while True:
            more = set()
            rmap, sf = self.rx_map(), self.slot_funcs()
            for fi in out:
                a, b = self.ranges[fi]
                for p, c, args in instructions(self.words, a, b):
                    if c == 925 and args and rmap.get(args[0]) in sf:
                        more.add(sf[rmap[args[0]]])
            new = self.closure(out | more)
            if new == out:
                return out
            out = new

    def closure(self, funcs):
        out, todo = set(), list(funcs)
        while todo:
            f = todo.pop()
            if f in out or f not in self.ranges:
                continue
            out.add(f)
            todo += list(self.calls(f))
        return out

    def sobjs_of(self, funcs):
        out = set()
        for fi in funcs:
            a, b = self.ranges[fi]
            for p, c, args in instructions(self.words, a, b):
                for ai, v in enumerate(args):
                    if (c, ai) in SOBJ_ARGS and v < 0x1000:
                        out.add(v)
        return out

    # ---------------------------------------------------------------- model parts
    def parts(self):
        """{sobj id: (part word, min xyz, max xyz)} of the BACKGROUND model"""
        if self._parts is None:
            import arena_model as am
            import numpy as np
            a = am.Arena(self.path)
            M = a.models.get("BACKGROUND")
            W = am.world(M.frames)
            acc = {}
            for at in M.atoms:
                g = M.geos[at["geo"]]
                if not getattr(g, "pos", None):
                    continue
                R, P = W[at["frame"]]
                wp = np.asarray(g.pos) @ np.asarray(R).reshape(3, 3) + np.asarray(P)
                k = at["part"] & 0xFFF
                lo, hi = wp.min(0), wp.max(0)
                if k in acc:
                    lo, hi = np.minimum(lo, acc[k][1]), np.maximum(hi, acc[k][2])
                acc[k] = (at["part"], lo, hi)
            self._parts = {k: (v[0], tuple(float(x) for x in v[1]), tuple(float(x) for x in v[2])) for k, v in acc.items()}
        return self._parts

    def parts_near(self, zones, margin=5.0, biggest=16.0):
        out = set()
        for k, (word, lo, hi) in self.parts().items():
            if k == 0 or max(hi[0] - lo[0], hi[2] - lo[2]) > biggest:
                continue
            cx, cy, cz = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2
            for z in zones:
                x, y, zz, w, d, ang, r = self.zone_geometry(z)
                hw, hd = (r, r) if r else (w / 2, d / 2)
                dx, dz = cx - x, cz - zz
                if ang:
                    dx, dz = dx * math.cos(ang) - dz * math.sin(ang), dx * math.sin(ang) + dz * math.cos(ang)
                if abs(dx) <= hw + margin and abs(dz) <= hd + margin and y - 3 <= cy <= y + 15:
                    out.add(k)
        return out

    # ---------------------------------------------------------------- traps
    # ---------------------------------------------------------------- floors (the module's *_levels records)
    def levels(self):
        """[(words, types)] of the real level records (27 words: floor y, startup func, fatality setup func, start
        points, [18..20] light procs, [25] wall-hider func; the engine reads them in FUN_0002D210, n841 swap)"""
        li = self.proc_index("_levels")
        if not li:
            return []
        w, t, nf = self.proc_words(li)
        out = []
        for k in range(len(w) // nf):
            r = w[k * nf:(k + 1) * nf]
            if not any(r):
                break
            out.append((r, t))
        return out

    def level_of_y(self, y):
        for k, (r, t) in enumerate(self.levels()):
            if abs(f32(r[0]) - y) < 1.0:
                return k
        return 0

    def swaps(self, funcs):
        """levels n841 _bgnd_swap_level switches to in these functions"""
        out = set()
        for fi in funcs:
            a, b = self.ranges[fi]
            for p, c, args in instructions(self.words, a, b):
                if c == 841 and args and args[0] < 8:
                    out.add(args[0])
        return out

    def level_parts(self, k):
        """parts of floor k > 0: below the floor above it, not far below its own"""
        lv = self.levels()
        top, floor = f32(lv[k - 1][0][0]), f32(lv[k][0][0])
        return {i for i, (w, lo, hi) in self.parts().items()
                if i and hi[1] < top - 0.5 and lo[1] > floor - 10.0}

    def level_collision(self, k):
        import arena_model as am
        lv = self.levels()
        top, floor = f32(lv[k - 1][0][0]), f32(lv[k][0][0])
        out = []
        for vid, quads in am.read_collision(self._col_bytes()):
            ys = [pt[1] for q in quads for pt in q]
            if ys and max(ys) < top - 0.5 and min(ys) > floor - 10.0:
                out.append((vid, quads))
        return out

    def _col_bytes(self):
        import arena_model as am
        a = am.Arena(self.path)
        return am.write_collision(a.collision)

    def traps(self):
        groups = self._traps()
        # traps on a lower floor go with the trap that drops the fight there (Lower Mines: fence drop -> lava, rollers)
        for k in range(1, len(self.levels())):
            gates = [g for g in groups if k in self.swaps(g["funcs"])]
            gate = gates[0] if gates else None
            if not gate:
                continue
            # every trap that drops the fight to that floor is one prefab (Hell's Foundry has two fall-off edges;
            # on their own the second one missed the startup function its partner had taken)
            for g in gates[1:]:
                gate["zones"] += g["zones"]
                gate["funcs"] |= g["funcs"]
                gate["keys"] = sorted(set(gate["keys"]) | set(g["keys"]))
                groups.remove(g)
            low = [g for g in groups if g is not gate and
                   all(self.level_of_y(self.zone_geometry(z)[1]) == k for z in g["zones"])]
            for g in low:
                gate["zones"] += g["zones"]
                gate["funcs"] |= g["funcs"]
                gate["keys"] = sorted(set(gate["keys"]) | set(g["keys"]))
                groups.remove(g)
            gate["name"] = "Lower floor" if k == 1 else "Floor %d" % (k + 1)
            if low or len(gates) > 1:
                names = [trap_name([x for x in gate["keys"] if "trans" in x] or gate["keys"][:1])] + \
                        [g["name"] for g in low]
                seen = []
                for n in names:
                    if n.lower() not in seen:
                        seen.append(n.lower())
                gate["name"] += " (%s)" % ", ".join(seen)
            gate["level"] = k
            gate["id"] = "lower_floor" if k == 1 else "floor_%d" % (k + 1)
        for g in groups:
            g.setdefault("id", trap_id(g["id_name"]))
        return groups

    def _traps(self):
        """[{name, zones, funcs}]: zones grouped by the `*_do_*` / trap function their checks reach"""
        groups = []
        for z in self.zones:
            if not z["func"]:
                continue
            cl = self.full_closure({z["func"]})
            key = sorted(self.fname[f] for f in cl if "_do_" in self.fname[f] or "trap" in self.fname[f]
                         or "trans" in self.fname[f])
            key = [k for k in key if not k.startswith("check")] or [self.fname[z["func"]]]
            g = next((g for g in groups if set(g["keys"]) & set(key)), None)
            if g:
                g["zones"].append(z)
                g["keys"] = sorted(set(g["keys"]) | set(key))
                g["funcs"] |= cl
            else:
                groups.append({"keys": key, "zones": [z], "funcs": set(cl)})
        for g in groups:
            g["name"] = trap_name(g["keys"])
            g["id_name"] = trap_name(g["keys"], ids=True)      # ids stay as they were (projects store them)
        return groups

    def select(self, trap):
        """(functions, startup statement indices, part ids) a trap takes along"""
        funcs = set(trap["funcs"])
        slots = set()
        stmts = set()
        for z in trap["zones"]:
            stmts |= z["stmts"]
        parts = self.parts_near(trap["zones"]) | self.sobjs_of(funcs)
        for _ in range(20):       # until nothing more is added (Netherbelly needs more than 6 rounds)
            before = (len(funcs), len(stmts), len(parts))
            for si, (a, b) in enumerate(self.statements):
                p, c, args = self.st_ins[b]
                if c in (919, 918):
                    stmts.add(si)
                elif any((c, ai) in SOBJ_ARGS and v in parts for ai, v in enumerate(args)):
                    stmts.add(si)
                elif c == 4:
                    continue
                elif c == 912:
                    stmts.add(si)
                    funcs |= self.closure({args[0]})
                elif c == 629 and len(args) > 1 and args[1] in self.ranges:
                    cl = self.closure({args[1]})
                    if self.sobjs_of(cl) & parts or cl & funcs:
                        stmts.add(si)
                        funcs |= cl
            # functions that the startup lines we take start themselves (n4 call, FF13 ...): Lost Warriors'
            # level-2 setup calls hide_spikes
            loaders = self.rx_loaders()
            for si in stmts:
                a, b = self.statements[si]
                for p, c, args in self.st_ins[a:b + 1]:
                    for ai, v in enumerate(args):
                        if (c, ai) in FUNC_ARGS and v in self.ranges and v not in loaders and v != PLACEHOLDER:
                            funcs.add(v)
            funcs = self.closure(funcs)
            self._startup_deps(funcs, stmts, parts)
            rmap = self.rx_map()
            for fi in list(funcs):
                a, b = self.ranges[fi]
                for p, c, args in instructions(self.words, a, b):
                    if c == 925 and args and args[0] in rmap:
                        k = rmap[args[0]]
                        if k in self.slot_funcs():
                            slots.add(k)
                            funcs |= self.closure({self.slot_funcs()[k]})
                    elif c == 925 and args:
                        # the handler doesn't compare this row the simple way (Dragon King's arena, Red Dragon,
                        # Netherbelly, Lost Warriors read it into other registers / mix in launch checks): take
                        # every trap script it can start, else the trap came without its death-trap script
                        for k in self.handler_slots():
                            if k in self.slot_funcs():
                                slots.add(k)
                                funcs |= self.closure({self.slot_funcs()[k]})
            parts |= self.sobjs_of(funcs)
            if (len(funcs), len(stmts), len(parts)) == before:
                break
        trap["slots"] = slots
        trap["rows"] = {r for r, k in self.rx_map().items() if k in slots}
        lv = sorted(self.swaps(funcs) | {self.level_of_y(self.zone_geometry(z)[1]) for z in trap["zones"]} - {0})
        trap["levels"] = lv
        if lv:
            more = set()
            for k in lv:
                r, t = self.levels()[k]
                more |= {r[j] for j in range(len(t)) if t[j] == 3 and r[j]}
                parts |= self.level_parts(k)
            more = self.full_closure(more) - funcs
            if more:
                funcs |= more
                parts |= self.sobjs_of(more)
                # (a second pass would find startup lines of these too; they only use the floor's own parts)
                # floor 0's own functions are copied by apply() (startup, wall hider): their objects too
                r0, t0 = self.levels()[0]
                f0 = self.full_closure({r0[j] for j in range(len(t0)) if t0[j] == 3 and r0[j]})
                self._startup_deps(funcs | f0, stmts, parts)
        # the floor setup above and the if / else blocks can add startup lines that start functions of their own
        # (Netherbelly: nb_launch_smoke_embers_fx_at): take those too, until nothing changes
        loaders = self.rx_loaders()
        for _ in range(10):
            stmts = self._with_blocks(stmts)
            new = set()
            for si in stmts:
                a, b = self.statements[si]
                for p, c, args in self.st_ins[a:b + 1]:
                    for ai, v in enumerate(args):
                        if (c, ai) in FUNC_ARGS and v in self.ranges and v not in loaders and v not in funcs:
                            new.add(v)
            if not new:
                break
            new = self.full_closure(new) - funcs
            funcs |= new
            parts |= self.sobjs_of(new)
            self._startup_deps(funcs, stmts, parts)
        decor = self.decor_funcs()
        return funcs - decor, stmts, parts

    def decor_funcs(self):
        import re
        return {fi for fi, n in self.fname.items() if re.search(DECOR_FUNC_RE, n)}

    def _startup_deps(self, funcs, stmts, parts):
        """startup lines the functions (and the lines already taken) need, until nothing more is added"""
        while True:
            n = len(stmts)
            self._objslots(funcs, stmts, parts)
            self._needs(funcs, stmts)
            self._groups(funcs, stmts, parts)
            if len(stmts) == n:
                return

    def _needs(self, funcs, stmts):
        want = set()
        for fi in funcs:
            a, b = self.ranges[fi]
            for p, c, args in instructions(self.words, a, b):
                want |= set(STARTUP_NEEDS.get(c, ()))
        for si, (a, b) in enumerate(self.statements):
            if self.st_ins[b][1] in want:
                stmts.add(si)

    def _objslots(self, funcs, stmts, parts):
        """the startup blocks that make the arena objects (n810 part, slot) the functions use: the n810 statement
        and the statements after it up to the next n810 / n773 (they set up that object: n931 / n870 / n850,
        debris groups n940 + n955)"""
        used = set()
        for fi in funcs:
            a, b = self.ranges[fi]
            for p, c, args in instructions(self.words, a, b):
                if c in OBJSLOT_NATIVES and args and args[0] < 15:
                    used.add(args[0])
                used |= OBJSLOT_FIXED.get(c, set())
        for si in stmts:
            a, b = self.statements[si]
            for p, c, args in self.st_ins[a:b + 1]:
                used |= OBJSLOT_FIXED.get(c, set())
        for si in list(stmts):
            a, b = self.statements[si]
            used |= {args[0] for p, c, args in self.st_ins[a:b + 1] if c in OBJSLOT_NATIVES and args and args[0] < 15}
        if not used:
            return
        st = self.statements
        for si, (a, b) in enumerate(st):
            p, c, args = self.st_ins[b]
            if c == 810 and len(args) > 1 and args[1] in used:     # arg 0 = model name (type-4 item)
                stmts.add(si)
                for sj in range(si + 1, len(st)):
                    pj, cj, aj = self.st_ins[st[sj][1]]
                    if cj in (810, 773):
                        break
                    stmts.add(sj)

    def _groups(self, funcs, stmts, parts):
        """debris groups (startup: n1536 part lookup, n941 obj slot .., n955 slot) the functions use (n955-n961
        slot); without them n960 reads an empty slot table (crash 0x2F9FE)"""
        used = set()
        for fi in funcs:
            a, b = self.ranges[fi]
            used |= {args[0] for p, c, args in instructions(self.words, a, b)
                     if c in GROUP_NATIVES and args and args[0] < 0x14}
        for si, (a, b) in enumerate(self.statements):
            p, c, args = self.st_ins[b]
            if c == 940 and len(args) > 2 and args[2] in used:      # n940(obj slot, ?, group slot, ..): Hell's Foundry
                stmts.add(si)
                continue
            if c == 941 and len(args) > 1 and args[1] in used:
                stmts.add(si)
                if si > 0:
                    pa, ca, aa = self.st_ins[self.statements[si - 1][1]]
                    if ca == 1536:
                        stmts.add(si - 1)
                        parts.add(aa[1])
                if si + 1 < len(self.statements):
                    pn, cn, an = self.st_ins[self.statements[si + 1][1]]
                    if cn == 955 and an and an[0] == args[1]:
                        stmts.add(si + 1)

    def handler_slots(self):
        """reaction slots the arena's reaction handler can start (n914(4, 230 + slot))"""
        h = self.rx_handler()
        out = set()
        if h:
            a, b = self.ranges[h]
            for p, c, args in instructions(self.words, a, b):
                if c == 914 and len(args) == 2 and args[0] == 4:
                    v = f32(args[1])
                    if 230 <= v < 238:
                        out.add(int(v) - 230)
        return out

    def rx_loaders(self):
        """functions that only load reaction scripts (n926 lines: Lower Mines lm_load_reaction_scripts, Lost
        Warriors lw_load_reaction_scripts); a prefab writes its own n926 lines for its slots instead"""
        out = set()
        for fi, (a, b) in self.ranges.items():
            cs = [c for p, c, args in instructions(self.words, a, b)]
            if 926 in cs and all(c in (0, 926) or c >= FF for c in cs):
                out.add(fi)
        return out

    def slot_funcs(self):
        """{reaction slot: function #} from every n926 _load_script_as_reaction in the module"""
        out = {}
        for fi, (a, b) in self.ranges.items():
            for p, c, args in instructions(self.words, a, b):
                if c == 926 and len(args) > 1:
                    out[args[0]] = args[1]
        return out

    def rx_handler(self):
        for p, c, args in self.st_ins:
            if c == 912 and args:
                return args[0]
        return 0

    def rx_map(self):
        """{hit-reaction row: slot}: the reaction handler compares row (FF02 load 4, row) and sets 230+slot (n914 4)"""
        h = self.rx_handler()
        out = {}
        if not h:
            return out
        cur = None
        a, b = self.ranges[h]
        for p, c, args in instructions(self.words, a, b):
            if c == FF | 0x02 and len(args) == 2 and args[0] == 4 and args[1] < 0x400:
                cur = args[1]
            elif c == 914 and len(args) == 2 and args[0] == 4 and cur is not None:
                v = f32(args[1])
                if 230 <= v < 238:
                    out[cur] = int(v) - 230
        return out

    def _with_blocks(self, stmts):
        """take whole if/else blocks: a jump spanning a taken statement takes everything it spans and its condition"""
        ins = self.st_ins
        pos = [p for p, c, a in ins]
        st_of = {}
        for si, (a, b) in enumerate(self.statements):
            for k in range(a, b + 1):
                st_of[k] = si
        changed = True
        while changed:
            changed = False
            for k, (p, c, args) in enumerate(ins):
                if c not in JUMPS:
                    continue
                tgt = p + 2 + len(args) + struct.unpack("<i", struct.pack("<I", args[0]))[0]
                lo, hi = min(p, tgt), max(p, tgt)
                span = {st_of[j] for j, q in enumerate(pos) if lo <= q < hi and j in st_of}
                span.add(st_of[k])
                if span & stmts and not span <= stmts:
                    stmts |= span
                    changed = True
        return stmts


NICE = {
    "lm_do_lion_death_trap": "Lion's mouth",
    "lm_do_fall_death_trap": "Lava pit",
    "lm_do_pinecone_death_trap": "Spiked rollers",
    "lm_do_level_transition": "Fence drop",
    # names for the other stock traps, from what their scripts do (docs/ARENA_ENGINE.md)
    "dp_do_close_arena_death_trap": "Edges (fall to the depths)",
    "thepit_do_close_arena_death_trap": "Edges (fall off the bridge)",
    "thepit_do_far_arena_death_trap": "Edges (fall off the bridge)",
    "do_arena_death_trap": "Ring-out (fall into the abyss)",
    "check_for_arena_danger_zone": "Ring-out (fall into the abyss)",
    "do_almost_into_arena_death_trap": "Ring-out (fall into the abyss)",
    "ft_do_ring_out": "Ring-out (laser fence)",
    "kp_do_ring_out": "Ring-out (fire)",
    "nb_in_fence_break_danger_zone": "Fence break",
    "rd_inside_gem_danger_zone": "Gem in the middle",
    "hf_verify_rail_1": "Rail (+z side)",
    "hf_verify_rail_2": "Rail (-z side)",
    "check_for_level_fatality": "Lower floor and Buddha fatality",
    "hf_fall_off_danger_zone": "edge drop",
    "hf_smasher": "smashers",
    "sh_fall_through_zone": "floor breaks",
    "sh_grinder_danger_zone": "meat grinder",
    "dm_check_for_fence_break": "fence break",
    "dm_do_fence_break": "fence break",
}


# traps tested in an editor arena: (pack, trap id) -> note for the user
TESTED = {
    ("lower_mines.ssf", "lion_s_mouth"): "The stone lion at the end of the Lower Mines. Knock the opponent up and into "
                                         "the strip in front of its mouth: it bites. Needs death traps on.",
    ("lower_mines.ssf", "lower_floor"): "The Lower Mines' fence and the whole floor under it. Knock the opponent into "
                                        "the fence (a strip about 13 m in front of the middle, along +z): it breaks, "
                                        "both fall 13.5 m to the mine floor and the fight goes on there. Down there, "
                                        "one end has the lava pit, the other the spiked rollers. Place your start "
                                        "points so the fence is in reach. Needs death traps on.",
    ("hellsfoundry.ssf", "lower_floor"): "Hell's Foundry's foundry floor and the lava conveyor under it. Its floor is "
                                         "5 m up: let the editor move your arena there (Floor height). Knock the "
                                         "opponent off the edge zone and both drop to the conveyor; the fight goes "
                                         "on down there. The smashers on the conveyor were not checked yet.",
    ("slaughterhouse.ssf", "lower_floor"): "Slaughterhouse's wooden floor and the meat grinder under it. Launch the "
                                           "opponent anywhere within 7.5 m of the arena's middle: the planks "
                                           "break, both fall 15 m and the fight goes on next to the grinder. "
                                           "Down there, launch the opponent into the spiked rollers (about 10 m "
                                           "along +z from the middle). The next round starts upstairs again. "
                                           "Keep your start points near the middle. Needs death traps on.",
    ("fortress.ssf", "ring_out"): "The Fortress' laser fence as a ring-out: knock the opponent out of the circle "
                                  "(11.6 m round the arena's middle) and he is fried in sparks; the next round "
                                  "starts. Build your fighting area inside that circle. Needs death traps on.",
    ("kuatanpalace.ssf", "ring_out"): "Kuatan Palace's ring-out: knock the opponent out of the circle (8.3 m round "
                                      "the middle) and he burns. Build your fighting area inside that circle. Needs "
                                      "death traps on.",
    ("dka.ssf", "check_for_arena_danger_zone"): "The Dragon King's arena edge: knock the opponent out of the circle "
                                                 "(6 m round the middle) and he falls into the abyss, with its "
                                                 "camera. Also brings the arena's Kamidogu artifact pick-ups. Build "
                                                 "your fighting area inside that circle. Needs death traps on.",
    ("deadpool.ssf", "close_arena"): "Dead Pool's edges: four strips 10 m from the middle (two along x, two along "
                                     "z). Knock the opponent into one and he falls; the camera looks down after "
                                     "him (put something deep below the edges). Needs death traps on.",
    ("thepit.ssf", "close_arena"): "The Pit's bridge edges: four strips 10.75 m from the middle. Knock the opponent "
                                   "into one and he falls off; the camera looks down after him (put something deep "
                                   "below the edges). Needs death traps on.",
    ("netherbelly.ssf", "nb_in_fence_break_danger_zone"): "Netherbelly's ship fence (a strip 21.5 m along +z, 5 m "
                                                           "up): knock the opponent into it, the fence breaks and "
                                                           "both drop to the boat's lower deck, where the fight goes "
                                                           "on. Its floor is 4.75 m up: let the editor move your "
                                                           "arena there. The ship's slave NPCs are left out. Needs "
                                                           "death traps on.",
}
# untested traps with a known reason, shown instead of "not tested"
NOT_YET = {
    ("reddragon.ssf", "rd_inside_gem_danger_zone"): "Not working yet: the floor break picks the Red Dragon floor "
                                                    "piece the victim stands on, which an editor arena doesn't have "
                                                    "(it can crash the game).",
    ("dragonmountain.ssf", "floor_3"): "Loads, but its fence break did not go off in the test.",
    ("lostwarriors.ssf", "check_for_level_fatality"): "Loads; its zone is placed by the script at run time and did "
                                                      "not go off in the test.",
    ("hellsfoundry.ssf", "hf_verify_rail_1"): "Loads; only a rail hit effect, no death trap.",
    ("hellsfoundry.ssf", "hf_verify_rail_2"): "Loads; only a rail hit effect, no death trap.",
}


ID_NICE = ("lm_do_lion_death_trap", "lm_do_fall_death_trap", "lm_do_pinecone_death_trap", "lm_do_level_transition")


def trap_name(keys, ids=False):
    """the trap's shown name; ids=True = the name its id is made from (only the first four NICE names count there,
    so the ids projects already store don't change)"""
    for k in keys:
        if k in NICE and (not ids or k in ID_NICE):
            return NICE[k]
    for k in keys if not ids else ():    # the stock names come with a "check" / "danger zone" prefix / suffix too
        for n, v in NICE.items():
            if n in k:
                return v
    k = next((k for k in keys if "_do_" in k), keys[0])
    k = k.split("_do_", 1)[-1] if "_do_" in k else k
    return k.replace("_death_trap", "").replace("_", " ").strip().capitalize() or "Trap"


_SRC_CACHE = {}


def describe_zones(art, pack, tid):
    """one line per zone of a trap, in words: where it is, its shape and what sets it off"""
    path = os.path.join(art, pack)
    if path not in _SRC_CACHE:
        _SRC_CACHE[path] = Source(path)
    s = _SRC_CACHE[path]
    out = []
    for z in find_trap(s, tid)["zones"]:
        cx, cy, cz, w, d, a, r = s.zone_geometry(z)
        kind = s.zone_kind(z)
        at = "at x %.1f, z %.1f%s" % (cx, cz, "" if abs(cy) < 0.5 else ", %.1f m up" % cy)
        if z["slot"] == PLACEHOLDER:
            out.append("set up by its script at run time (place not fixed)")
        elif kind == "ring_out":
            out.append("ring-out: knocked out of the circle of radius %.1f m %s" % (r, at))
        elif kind == "circle":
            out.append("circle of radius %.1f m %s" % (r, at))
        else:
            out.append("box %.1f x %.1f m%s %s" % (w, d, (", turned %.0f deg" % math.degrees(a)) if a else "", at))
    return out


def trap_id(name):
    return "".join(ch if ch.isalnum() else "_" for ch in name.lower()).strip("_")


def find_trap(src, tid):
    for t in src.traps():
        if t["id"] == tid or t["name"] == tid:
            return t
    raise SystemExit("%s has no trap %s (has: %s)" % (os.path.basename(src.path), tid,
                     ", ".join(t["id"] for t in src.traps())))


# ------------------------------------------------------------------ transplant
class Transplant:
    """copies functions / procs / strings of a Source into another module (`dst`)"""
    def __init__(self, src, dst):
        self.s, self.m = src, dst
        self.func_map, self.proc_map, self.str_map = {}, {}, {}
        self.slots, self.keep_rows = set(), set()
        self.parts, self.zones, self.loose = set(), set(), set()

    def bad(self, c, args):
        """a call on a part or danger zone the arena doesn't get: made the empty native 5 (same length)"""
        if c in DECOR_NATIVES:
            return True
        for ai, v in enumerate(args):
            if v == PLACEHOLDER:
                continue
            if (c, ai) in SOBJ_ARGS and v < 0x1000 and v not in self.parts:
                return True
            if (c, ai) in ZONE_ARGS and c != 735 and v not in self.zones:
                return True
        return False

    def string(self, o):
        if o not in self.str_map:
            s = bytes(self.s.m.s4c[o - 1:]).split(b"\0")[0]
            have = bytes(self.m.s4c)
            k = have.find(b"\0" + s + b"\0")
            if have.startswith(s + b"\0"):
                self.str_map[o] = 1
            elif k >= 0:
                self.str_map[o] = k + 2
            else:
                off = len(self.m.s4c) + 1
                self.m.s4c += s + b"\0"
                self.str_map[o] = off
        return self.str_map[o]

    def proc(self, p):
        if p in self.proc_map:
            return self.proc_map[p]
        sm = self.s.m
        name, doff, widx, cnt = sm.procs[p - 1]
        nn = sm.name(name)
        role = self.s.own_role(p)
        if role:
            have = next((i + 1 for i, q in enumerate(self.m.procs) if self.m.name(q[0]).endswith(role)), 0)
            if not have and role.startswith("_bgnd_spec"):
                have = next((i + 1 for i, q in enumerate(self.m.procs) if self.m.name(q[0]).endswith("_bgnd_lights")), 0)
            if not have:
                raise ValueError("the arena has no %s table" % role)
            self.proc_map[p] = have
            return have
        if doff == 0:                    # import (g_game_info)
            have = next((i + 1 for i, q in enumerate(self.m.procs) if self.m.name(q[0]) == nn), 0)
            if not have:
                # an import: descriptor offset 0, no data (resolved by name at load, like the stock module's)
                self.m.data += struct.pack("<I", len(self.m.procs) + 1)
                self.m.procs.append([self.m.add_name(nn), 0, len(self.m.data) // 4, 0])
                have = len(self.m.procs)
            self.proc_map[p] = have
            return have
        desc, nf, count = sm.proc_desc(p)
        types = desc[4:4 + nf]
        w = list(struct.unpack_from("<%dI" % (nf * cnt), sm.data, 4 * widx))
        self.proc_map[p] = 0
        for k, v in enumerate(w):
            t = types[k % nf]
            if v in (0, PLACEHOLDER):
                continue
            if t == 4:
                w[k] = self.string(v)
            elif t == 0x85:
                w[k] = self.proc(v)
            elif t == 3:
                w[k] = self.func_map.get(v, 0)
        self.proc_map[p] = self.m.add_proc(nn, desc, struct.pack("<%dI" % len(w), *w), cnt)
        return self.proc_map[p]

    def remap(self, c, args, fname=""):
        args = list(args)
        sm = self.s.m
        h = self.s.rx_handler()
        if h and fname == self.s.fname[h] and c == FF | 0x02 and len(args) == 2 and args[0] == 4 \
                and args[1] in self.s.rx_map() and args[1] not in self.keep_rows:
            args[1] = 0x7FFF        # another trap's row: never matches
            return args
        if c == FF | 0x12 and len(args) > 1 and args[0] == 2 and 0 < args[1] <= len(sm.procs):
            args[1] = self.proc(args[1])
            return args
        for ai, v in enumerate(args):
            if v == PLACEHOLDER:
                continue
            if (c, ai) in FUNC_ARGS:
                if v in self.func_map:
                    args[ai] = self.func_map[v]
                elif c == 4 and v in self.s.rx_loaders():
                    return None                 # the stock reaction-script loader: replaced by our own n926 lines
                elif v in self.s.decor_funcs():
                    return None                 # decoration left out (NPCs)
                elif v and fname in self.loose:
                    return None                 # a function this arena doesn't get: the call is dropped
                elif v:
                    raise ValueError("%s starts function #%d (%s), which is not copied" % (fname, v, self.s.fname.get(v)))
            elif (c, ai) in STR_ARGS and v in self.s.str_starts:
                args[ai] = self.string(v)
            elif (c, ai) in PROC_ARGS and 0 < v <= len(sm.procs):
                args[ai] = self.proc(v)
        return args

    def copy_functions(self, funcs, pins=None):
        """pins = {stock function: number it must keep} (PINNED): copied last, after filler functions"""
        pins = {f: n for f, n in (pins or {}).items() if f in funcs}
        funcs = sorted(f for f in funcs if f not in pins)
        nxt = len(self.m.funcs) + 1
        for f in funcs:
            self.func_map[f] = nxt
            nxt += 1
        order = list(funcs)
        for f, want in sorted(pins.items(), key=lambda x: x[1]):
            if want < nxt:
                print("prefab: can't keep %s at #%d (already %d functions)" % (self.s.fname[f], want, nxt - 1))
                self.func_map[f] = nxt
            else:
                self.func_map[f] = want
            order.append(f)
            nxt = self.func_map[f] + 1
        for f in order:
            while len(self.m.funcs) + 1 < self.func_map[f]:      # fillers up to a pinned number
                self.m.add_func("pinned_pad_%d" % (len(self.m.funcs) + 1), [0], 0)
            a, b = self.s.ranges[f]
            out = []
            for p, c, args in instructions(self.s.words, a, b):
                if c == 0:
                    out.append(0)
                    continue
                meta = self.s.words[p + 1]
                a2 = self.remap(c, args, self.s.fname[f])
                if a2 is None or self.bad(c, args):
                    c, a2 = 5, list(args)
                out += [c, meta] + a2
            if not out or out[-1] != 0:
                out.append(0)
            n = self.m.add_func(self.s.fname[f], out, 0)
            assert n == self.func_map[f], (n, self.func_map[f])

    def statements(self, stmts):
        out = []
        for k in sorted(self.slots):          # the chosen traps' reaction scripts
            out += [926, 2, k, self.func_map[self.s.slot_funcs()[k]]]
        # register setup the stock startup does before its first call that builds the arena (n1392 retrieve
        # the arena object -> register 8 etc.): the copied lines read those registers
        pre = self.s.st_ins
        if not any(c == 773 for p, c, a in pre):
            # no n773 in the startup (Dragon Mountain makes its parts in a loop first): only the arena-object
            # lookups (n1392 + the FF05 that stores its result) are setup; copying every register op of the whole
            # startup left FF08 / FF09 memory copies without their FF12 base (crash 0x12A589, write to NULL)
            pre = [x for k, x in enumerate(pre) if x[1] == 1392 or (k and pre[k - 1][1] == 1392 and x[1] == FF | 0x05)]
        for p, c, args in pre:
            if c == 773:
                break
            # FF01(reg, n) is not setup: it patches word n after itself into a LATER native call's arguments
            # (Dragon Mountain's startup fills n74 / n785 / n776 that way before n773); those calls aren't copied
            # here, so a copied FF01 wrote into whatever line followed (crash: the interpreter ran into data)
            if c == 1392 or (c >= FF and (c & 0xFF) not in (0x01, 0x10, 0x11, 0x12, 0x13, 0x14, 0x16)):
                out += [c, self.s.words[p + 1]] + list(args)
        for si in sorted(stmts):
            a, b = self.s.statements[si]
            for k in range(a, b + 1):
                p, c, args = self.s.st_ins[k]
                if c == 0:
                    continue
                if self.bad(c, args):
                    out += [5, self.s.words[p + 1]] + list(args)
                    continue
                a2 = self.remap(c, args, "startup")
                if a2 is None:      # dropped call: native 5 (does nothing) keeps the length for FF01 patches
                    out += [5, self.s.words[p + 1]] + list(args)
                    continue
                out += [c, self.s.words[p + 1]] + a2
        return out


def startup_index(m):
    return next(i + 1 for i, f in enumerate(m.funcs) if m.name(f[0]).startswith("startup"))


def append_to_function(m, fi, words):
    """the function's code + words, moved to the end of the code (its own code ends in a 0 word)"""
    a = m.funcs[fi - 1][1]
    n = len(m.code) // 4
    old = []
    w = a
    while w < n:
        c = struct.unpack_from("<I", m.code, 4 * w)[0]
        if c == 0:
            break
        ac = struct.unpack_from("<I", m.code, 4 * w + 4)[0] & 0xFFFF
        old += list(struct.unpack_from("<%dI" % (2 + ac), m.code, 4 * w))
        w += 2 + ac
    m.funcs[fi - 1][1] = len(m.code) // 4
    m.code += struct.pack("<%dI" % (len(old) + len(words) + 1), *old, *words, 0)


def set_floor(arena_data, h, log=print):
    """the arena pack with its first floor (module `*_levels` record 0, word 0 = floor y) at height h"""
    tops = ces.top_chunks(arena_data)
    m = mko_write.Module(tops[1][1])
    li = next((i + 1 for i, q in enumerate(m.procs) if m.name(q[0]).endswith("_levels")), None)
    if li is None:
        return arena_data
    dw, dt, dnf = _proc_words(m, li)
    dw = list(dw)
    dw[0] = u32f(float(h))
    _set_words(m, li, dw)
    log("floor height %.2f m" % h)
    return _ssf(arena_data, [(k, m.build()) if i == 1 else (k, c) for i, (k, c) in enumerate(tops)])


def apply(arena_data, src_path, trap_ids, log=print, floor=None):
    """the arena pack (2 sections: model, module made from Katakombs) with these traps of one stock arena:
    -> (new pack bytes, [section names]) — the pack has the stock arena's 4 section names (its own particle
    module and anim section are copied), so its arena.ini needs `pack = <stock pack>`"""
    import mkd_model
    src = Source(src_path)
    tops = ces.top_chunks(arena_data)
    m = mko_write.Module(tops[1][1])
    tp = Transplant(src, m)
    funcs, stmts, parts, levels = set(), set(), set(), set()
    for tid in trap_ids:
        t = find_trap(src, tid)
        f, s, p = src.select(t)
        funcs |= f
        stmts |= s
        parts |= p
        tp.slots |= t["slots"]
        tp.keep_rows |= t["rows"]
        tp.zones |= {z["slot"] for z in t["zones"]}
        levels |= set(t["levels"])
        log("trap %s: %d zones, %d functions, %d startup lines, parts %s" % (
            t["name"], len(t["zones"]), len(f), len(s), " ".join("%X" % x for x in sorted(p))))
    tp.parts = set(parts)
    lv = src.levels()
    if levels:
        # the upper floor's round-start function (re-enables zones, puts the fence back), without what isn't here
        # and its wall hider (n830 makes the object at 0x620F88 the other floors' wall functions add to; without
        # it a floor swap crashes in 0x2CD0D)
        for f0 in (lv[0][0][1], lv[0][0][25]):
            if f0 and f0 not in funcs:
                tp.loose.add(src.fname[f0])
                funcs = funcs | {f0}
    pins = {}
    for num, name in PINNED.get(os.path.basename(src_path).lower(), {}).items():
        f = next((i for i, n in src.fname.items() if n == name), 0)
        if f:
            pins[f] = num
            funcs = funcs | src.full_closure({f})
    tp.copy_functions(funcs, pins)
    append_to_function(m, startup_index(m), tp.statements(stmts))
    if levels:
        li = next(i + 1 for i, q in enumerate(m.procs) if m.name(q[0]).endswith("_levels"))
        dw, dt, dnf = _proc_words(m, li)
        rec0 = list(dw[:dnf])
        if floor is not None:
            rec0[0] = u32f(float(floor))
        rec0[1] = tp.func_map.get(lv[0][0][1], 0)
        if not rec0[25]:
            rec0[25] = tp.func_map.get(lv[0][0][25], 0)
        words = rec0
        for k in range(1, max(levels) + 1):
            r, t = lv[k]
            r2 = list(r)
            for j, v in enumerate(r):
                if t[j] == 3:
                    r2[j] = tp.func_map.get(v, 0)
                elif t[j] == 0x85:
                    r2[j] = rec0[j]             # this arena's own lights
                elif t[j] == 4 and v:
                    r2[j] = tp.string(v)
            words += r2
        words += [0] * dnf
        m.set_proc_words(li, words, len(words) // dnf)
        log("floors: %s" % ", ".join("%.2f" % f32(words[k * dnf]) for k in range(len(words) // dnf - 1)))
    # particle module, anim section, sound bank of the stock arena
    fx, anims, bank = src.data_strings()
    dp = next(i + 1 for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_data"))
    w, t, nf = _proc_words(m, dp)
    if anims:
        w[38] = tp.string(next(o for o in src.str_starts if src.string(o) == anims))
    w[15] = bank
    _set_words(m, dp, w)
    pp = next(i + 1 for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_particles"))
    pw, pt, pnf = _proc_words(m, pp)
    if fx:
        pw[0] = tp.string(next(o for o in src.str_starts if src.string(o) == fx))
        _set_words(m, pp, pw)
    # the model section is renamed after the stock one (its name is module data word 0)
    names = stock_section_names(src_path)
    if names:
        w, t, nf = _proc_words(m, dp)
        w[0] = _add_str(m, names[0][0])
        _set_words(m, dp, w)
    # the particle module's sprites are type-2 items of the stock model section: copied into ours
    import add_special
    import da_arena
    ours = add_special.sec_items(tops[0][1])
    have = {n.upper() for t, n, b in ours}
    stock = add_special.sec_items(src.tops[0][1])
    sprites = [(t, n, b) for t, n, b in stock if t == 2 and n.upper() not in have]
    ours = _stock_models(ours, stock, have, log)
    k3 = next((i for i, (t, n, b) in enumerate(ours) if t == 3), len(ours))
    sec0 = bytearray(da_arena.section(ours[:k3] + sprites + ours[k3:]))
    # header word 3 = the section's file id; game code finds loaded sections by it (Slaughterhouse 0x3C140 asks
    # for file 0x13F, item 12): take the stock one
    sec0[12:16] = src.tops[0][1][12:16]
    sec0 = bytes(sec0)
    log("%d sprite textures of the stock arena copied" % len(sprites))
    secs = []
    for i, (k, c) in enumerate(src.tops):            # the stock pack's order: model, module, the rest as they are
        secs.append((tops[0][0], sec0) if i == 0 else (k, m.build()) if i == src.mi else (k, c))
    log("sections: %s" % ", ".join("%s (%d)" % (n[0], n[1]) for n in names))
    return _ssf(arena_data, secs), names, sorted(parts)


def _stock_models(ours, stock, have, log=print):
    """the stock model section's extra models (type 4 after BACKGROUND: Slaughterhouse's planks, skull, meat
    pieces...) go into ours at the SAME item index, because game code loads some of them by index (Slaughterhouse
    0x3C140: item 12 SH_MEATPIECE; a missing one crashed in 0x22C66 at fight start). Their textures (the first two
    words of a model item = first / last index among the section's type-3 items) are appended to our type-3 run
    and the words are rewritten."""
    extras = [(i, t, n, b) for i, (t, n, b) in enumerate(stock)
              if t == 4 and n.upper() != "BACKGROUND" and not n.upper().endswith("_COL") and n.upper() not in have]
    if not extras:
        return ours
    s3 = [b for t, n, b in stock if t == 3]
    o3 = [i for i, (t, n, b) in enumerate(ours) if t == 3]
    new3, where = [], {}
    fixed = []
    for i, t, n, b in extras:
        a, z = struct.unpack_from("<II", b, 0)
        if a <= z < len(s3):
            for k in range(a, z + 1):
                if k not in where:
                    where[k] = len(o3) + len(new3)
                    new3.append((3, "%s_TX%d" % (n[:20], k), s3[k]))
            b = struct.pack("<II", where[a], where[z]) + b[8:]
        fixed.append((i, (t, n, b)))
    head = [it for it in ours if it[0] != 3]
    tail = [it for it in ours if it[0] == 3]
    # keep collision + BACKGROUND first, then the extras at their stock index
    first = [it for it in head if it[0] == 6 or it[1].upper() == "BACKGROUND"]
    rest = [it for it in head if it not in first]
    out = list(first)
    for i, it in fixed:
        if len(out) != i:
            log("note: stock model %s was item %d, ours is %d" % (it[1], i, len(out)))
        out.append(it)
    log("%d stock models copied (%s), %d textures for them" % (len(fixed), ", ".join(it[1] for i, it in fixed),
                                                             len(new3)))
    return out + rest + tail + new3


def _add_str(m, s):
    b = s.encode("latin1")
    have = bytes(m.s4c)
    k = have.find(b"\0" + b + b"\0")
    if k >= 0:
        return k + 2
    off = len(m.s4c) + 1
    m.s4c += b + b"\0"
    return off


def _proc_words(m, p):
    name, doff, widx, cnt = m.procs[p - 1]
    nf = m.desc[doff + 3]
    return list(struct.unpack_from("<%dI" % (nf * cnt), m.data, 4 * widx)), m.desc[doff + 4:doff + 4 + nf], nf


def _set_words(m, p, w):
    name, doff, widx, cnt = m.procs[p - 1]
    struct.pack_into("<%dI" % len(w), m.data, 4 * widx, *w)


def _ssf(tmpl, parts):
    import da_arena
    return da_arena.ssf(tmpl, parts)


def stock_section_names(src_path):
    """[(name, type)] of a stock arena pack's sections, from the XBE stage table"""
    try:
        sys.path.insert(0, os.path.join(HERE, "..", "editor"))
        import xbe_tables
        import project
        game = os.path.abspath(os.path.join(os.path.dirname(src_path), "..", "..", ".."))
        x = xbe_tables.Xbe(os.path.join(game, "orig", "mkd", "default.xbe"))
        for sid in range(35):
            pk = x.u32(project.STAGE_TABLE + 16 * sid)
            if not pk:
                continue
            ssf, secs = x.pack(pk)
            if ssf and ssf.lower() == os.path.basename(src_path).lower():
                return secs
    except Exception as e:      # noqa: BLE001
        print("section names:", e)
    return []


def catalogue(art):
    """[(pack .ssf, trap id, name, (cx, cy, cz))] of every stock arena with danger-zone traps"""
    import project
    game = os.path.abspath(os.path.join(art, "..", "..", ".."))
    out = []
    for title, ssf, mko in project.stock_arenas(game):
        try:
            s = Source(os.path.join(art, ssf))
        except Exception:      # noqa: BLE001
            continue
        for t in s.traps():
            z = t["zones"][0]
            out.append((ssf, title, t["id"], t["name"], s.zone_geometry(z)[:3]))
    return out


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    cmd, art = sys.argv[1], sys.argv[2]
    if cmd == "list":
        packs = [sys.argv[3]] if len(sys.argv) > 3 else None
        if packs:
            s = Source(os.path.join(art, packs[0]))
            for t in s.traps():
                print("%-28s %s  zones %d" % (t["id"], t["name"], len(t["zones"])))
        else:
            for ssf, title, tid, name, c in catalogue(art):
                print("%-22s %-26s %-30s at %.1f %.1f %.1f" % (ssf, tid, name, *c))
    elif cmd == "show":
        s = Source(os.path.join(art, sys.argv[3]))
        t = find_trap(s, sys.argv[4])
        f, st, p = s.select(t)
        print("trap", t["name"])
        for z in t["zones"]:
            g = s.zone_geometry(z)
            size = ("radius %.2f" % g[6]) if g[6] else ("%.2f x %.2f turned %.2f" % (g[3], g[4], g[5]))
            print("  zone slot %d id 0x%X %s check %s at %.2f %.2f %.2f %s height %.2f" % (
                z["slot"], z["vid"], s.zone_kind(z), s.fname[z["func"]], g[0], g[1], g[2], size, s.zone_height(z)))
        print("  functions:", ", ".join(s.fname[x] for x in sorted(f)))
        print("  startup lines:", len(st))
        print("  parts:", " ".join("%X" % x for x in sorted(p)))
        print("  particles / anims / bank:", s.data_strings())
    elif cmd == "apply":
        arena, src, tids, out = sys.argv[2], os.path.join(sys.argv[3], sys.argv[4]), sys.argv[5].split(","), sys.argv[6]

        data, names, parts = apply(open(arena, "rb").read(), src, tids)
        open(out, "wb").write(data)
        print("wrote", out, "parts", parts)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()


# ------------------------------------------------------------------ the editor's scene
def export_parts(src_path, parts, out, tag, below=None, collision=()):
    """a .glb of the stock arena's BACKGROUND parts with these ids (extras: their part words + "prefab": tag);
    below: also the untagged meshes (id 0) lying entirely under this height; collision: volumes to add"""
    import copy
    import numpy as np
    import arena_gltf
    import arena_model as am
    a = am.Arena(src_path)
    M = copy.copy(a.models["BACKGROUND"])
    W = am.world(M.frames)

    def low(at):
        g = M.geos[at["geo"]]
        if below is None or not getattr(g, "pos", None):
            return False
        R, P = W[at["frame"]]
        wp = np.asarray(g.pos) @ np.asarray(R).reshape(3, 3) + np.asarray(P)
        return float(wp[:, 1].max()) < below
    M.atoms = [at for at in M.atoms if (at["part"] & 0xFFF) in parts or ((at["part"] & 0xFFF) == 0 and low(at))]
    a.models = {"BACKGROUND": M}
    a.collision = list(collision)
    ex = arena_gltf.Exporter(a)
    kids = ex.doc["scenes"][0]["nodes"]
    ex.model("BACKGROUND", M, kids)
    ex.collision(kids)
    for i in kids:
        n = ex.doc["nodes"][i]
        n["extras"]["mkd"]["prefab"] = tag
        n["extras"]["mkd"].pop("keep", None)          # another pack: always built anew
        if "collision" not in n["extras"]["mkd"]:
            n["name"] = "PREFAB_%s_%s" % (tag, n["name"].split("_part", 1)[-1])
    for k in ("textures", "images"):
        if not ex.doc[k]:
            del ex.doc[k]
    ex.doc["buffers"] = [{"byteLength": len(ex.buf.data)}]
    ex.doc["bufferViews"], ex.doc["accessors"] = ex.buf.views, ex.buf.accessors
    arena_gltf.write_glb(out, ex.doc, bytes(ex.buf.data))
    return len(kids)


def merge_glb(base, extra, out):
    """base + every scene node of extra (meshes, materials, textures, images, accessors, views appended)"""
    from gltf_io import read_glb, write_glb
    a, ab = read_glb(base)
    b, bb = read_glb(extra)
    binary = bytearray(ab)
    binary += b"\0" * ((-len(binary)) % 4)
    off = len(binary)
    binary += bb
    n = {k: len(a.get(k, [])) for k in ("bufferViews", "accessors", "images", "samplers", "textures", "materials",
                                        "meshes", "nodes")}
    for v in b.get("bufferViews", []):
        v = dict(v)
        v["buffer"] = 0
        v["byteOffset"] = v.get("byteOffset", 0) + off
        a.setdefault("bufferViews", []).append(v)
    for x in b.get("accessors", []):
        x = dict(x)
        if "bufferView" in x:
            x["bufferView"] += n["bufferViews"]
        a.setdefault("accessors", []).append(x)
    for x in b.get("images", []):
        x = dict(x)
        if "bufferView" in x:
            x["bufferView"] += n["bufferViews"]
        a.setdefault("images", []).append(x)
    for x in b.get("samplers", []):
        a.setdefault("samplers", []).append(dict(x))
    for x in b.get("textures", []):
        x = dict(x)
        x["source"] += n["images"]
        if "sampler" in x:
            x["sampler"] += n["samplers"]
        a.setdefault("textures", []).append(x)
    for x in b.get("materials", []):
        x = json_copy(x)
        p = x.get("pbrMetallicRoughness", {})
        if "baseColorTexture" in p:
            p["baseColorTexture"]["index"] += n["textures"]
        a.setdefault("materials", []).append(x)
    for x in b.get("meshes", []):
        x = json_copy(x)
        for pr in x["primitives"]:
            pr["attributes"] = {k: v + n["accessors"] for k, v in pr["attributes"].items()}
            if "indices" in pr:
                pr["indices"] += n["accessors"]
            if "material" in pr:
                pr["material"] += n["materials"]
        a.setdefault("meshes", []).append(x)
    root = a["scenes"][a.get("scene", 0)].setdefault("nodes", [])
    for i, x in enumerate(b.get("nodes", [])):
        x = json_copy(x)
        if "mesh" in x:
            x["mesh"] += n["meshes"]
        if "children" in x:
            x["children"] = [c + n["nodes"] for c in x["children"]]
        a.setdefault("nodes", []).append(x)
    for i in b["scenes"][b.get("scene", 0)].get("nodes", []):
        root.append(i + n["nodes"])
    a["buffers"] = [{"byteLength": len(binary)}]
    write_glb(out, a, bytes(binary))


def json_copy(x):
    import json
    return json.loads(json.dumps(x))


def col_boxes(collision):
    """[(id, lo, hi)] of collision volumes, to find them again in a saved scene (which drops their prefab tag)"""
    out = []
    for vid, quads in collision:
        pts = [p for q in quads for p in q]
        if pts:
            out.append((vid, [min(p[k] for p in pts) for k in range(3)], [max(p[k] for p in pts) for k in range(3)]))
    return out


def remove_from_scene(glb, tag, out, cols=()):
    """the scene without the nodes of one prefab (their meshes etc. stay in the file unused); cols: col_boxes of
    its collision volumes, removed too when the scene was saved since (the save writes them without the tag)"""
    from gltf_io import read_glb, write_glb
    a, ab = read_glb(glb)
    nodes = a.get("nodes", [])
    gone = set()

    def same_col(x, m):
        if "mesh" not in x or "collision" not in m or "matrix" in x or "translation" in x:
            return False
        try:
            acc = a["accessors"][a["meshes"][x["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
        except (KeyError, IndexError):
            return False
        for vid, lo, hi in cols:
            if int(m["collision"]) == vid and all(abs(acc["min"][k] - lo[k]) < 1e-3 and abs(acc["max"][k] - hi[k]) < 1e-3
                                                  for k in range(3)):
                return True
        return False
    for i, x in enumerate(nodes):
        m = x.get("extras", {}).get("mkd", {})
        if isinstance(m, dict) and (m.get("prefab") == tag or (cols and same_col(x, m))):
            gone.add(i)
    new_index, kept = {}, []
    for i, x in enumerate(nodes):
        if i not in gone:
            new_index[i] = len(kept)
            kept.append(x)
    for x in kept:
        if "children" in x:
            x["children"] = [new_index[c] for c in x["children"] if c in new_index]
    for sc in a.get("scenes", []):
        sc["nodes"] = [new_index[i] for i in sc.get("nodes", []) if i in new_index]
    a["nodes"] = kept
    write_glb(out, a, ab)
    return len(gone)
