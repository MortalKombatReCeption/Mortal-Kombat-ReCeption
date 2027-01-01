"""MK: Armageddon (Xbox) script natives -> MK: Deception's, worked out from the two executables (same code, same
order inside each group). Adds to mk7x_learned.json / mk7x_natives.json, which come from scripts both games share.
Values: number = Deception native, "drop" = leave the call out, ("const", v) = R0 becomes v,
("host", op) = host native 52, op (mka.inc.c), called as (op, args...)."""
H = lambda op: ("host", op)
C = lambda v: ("const", v)
MAP = {
    0x300024d: "drop", 0x6000001: "drop",     # Kreate-a-Fighter: "may the player's own combo go on from here"
    0x3000085: 193, 0x30000a6: 217, 0x30000af: "drop", 0x30000b0: "drop", 0x3000151: "drop", 0x3000028: "drop", 0x3000256: "drop",
    0x3000026: 51, 0x3000025: 49,               # style change inside a combo
    # pkg 1: items, objects, vectors
    0x1000021: 98, 0x100002b: 98, 0x1000023: 97, 0x1000027: 97, 0x1000033: 97, 0x100004a: 97,
    0x1000024: 99, 0x1000028: 99, 0x100004c: 99, 0x1000022: 100, 0x1000026: 100, 0x1000032: 100, 0x1000035: 100,
    0x100004b: 100, 0x100003c: 106, 0x1000045: "drop", 0x1000048: "drop", 0x1000056: C(1),  # blood option on (only Meat: gates his blood pools / trails)
    0x100005b: 163,
    0x100005d: 991, 0x1000062: 171, 0x1000064: "drop", 0x1000065: 179, 0x100008a: "drop", 0x100008b: C(0),
    0x100008c: "drop", 0x100008d: C(0), 0x1000096: "drop", 0x10000aa: "drop", 0x10000ab: 114, 0x10000b5: "drop",
    0x10000b6: 708, 0x10000b7: "drop", 0x10000be: C(0), 0x10000bf: 1315, 0x10000c2: "drop", 0x10000c4: 807,
    0x10000c5: 808, 0x10000c6: H(0x100), 0x10000da: "drop", 0x10000db: 1558, 0x10000dc: 1559, 0x10000dd: 1560,
    0x1000108: "drop", 0x100010e: "drop", 0x100010f: 1137, 0x1000122: 1299, 0x1000124: 1300, 0x1000150: C(0),
    0x1000153: "drop", 0x100015a: H(0x101), 0x100015b: 1377, 0x100015c: 1378, 0x100015d: "drop", 0x1000163: "drop",
    0x100016f: C(0), 0x1000170: C(0), 0x1000179: 1426, 0x1000188: 1436, 0x100018c: "drop", 
    0x10001ae: 1504, 0x10001b4: 1524, 0x10001b5: 1525, 0x10001b6: 1526, 0x10001bc: 1532, 0x10001c1: "drop",
    0x10001c7: 1571, 0x10001cb: 1575, 0x10001cc: 1576, 0x10001ce: 1578, 0x10001cf: 1579, 0x10001d4: 1580,
    0x10001d8: 1583, 0x10001da: 1584, 0x10001dd: 1587, 0x10001e0: 1590, 0x10001e3: 1592, 0x10001e6: 1593,
    0x10001e9: 1596, 0x10001ee: C(0),  0x10001f7: C(0), 0x10001fb: "drop", 0x1000005: "drop",
    # pkg 2
    0x2000098: "drop", 0x2000099: "drop", 0x200017d: "drop", 0x2000134: "drop",
    # pkg 3: fighters
    0x300000a: 18, 0x300000d: 21, 0x300000e: 22, 0x300002e: 239, 0x3000034: 78, 0x3000042: "drop", 0x3000043: H(0x13B),
    0x3000045: "drop", 0x3000049: 127, 0x3000055: "drop", 0x3000064: 149, 0x300007d: 185, 0x300007e: 186,
    0x300008a: 196, 0x300008d: 199, 0x3000090: "drop", 0x3000091: "drop", 0x300009c: "drop", 0x30000aa: 220,
    0x30000ab: 221, 0x30000d0: "drop", 0x30000de: "drop", 0x30000df: "drop", 0x30000e3: "drop", 0x30000e5: "drop",
    0x30000e6: 7, 0x30000e7: 61, 0x30000e8: 303, 0x30000ee: 308, 0x30000fc: "drop", 0x3000115: "drop",
    0x3000116: 670, 0x3000120: H(0x102), 0x3000123: "drop", 0x300012f: 718, 0x3000130: 719,
    0x3000131: 722, 0x3000132: 721, 0x3000137: 727, 0x300013a: 731, 0x300013b: 732, 0x300014a: "drop",
    0x300014c: 787, 0x3000153: 42, 0x3000154: "drop", 0x3000163: 1117, 0x3000164: 1118, 0x3000165: H(0x133), 0x3000166: H(0x132), 0x3000176: 1144,
    0x300017f: 1150, 0x3000185: 1156, 0x3000191: 1191, 0x3000193: H(0x103), 0x3000194: 1193, 0x3000195: 1194,
    0x300019b: 1199, 0x30001a0: "drop", 0x30001a1: "drop", 0x30001aa: "drop", 0x30001be: 1228, 0x30001c9: 1232,
    0x30001ce: 1236, 0x30001d3: 1238, 0x30001db: 1246, 0x30001dc: "drop", 0x30001dd: "drop", 0x30001e7: "drop",
    0x30001ef: 1408, 0x30001f0: 1409, 0x30001f1: 1410, 0x30001f2: 1411, 0x30001f5: "drop", 0x30001f6: "drop",
    0x30001f8: 1438, 0x30001ff: 1445, 0x3000226: 1544, 0x3000228: 1545, 0x3000229: 1546, 0x3000233: 1562,
    0x3000237: H(0x13F), 0x300006f: H(0x142), 0x300023c: 1696, 0x300023e: "drop", 0x3000241: "drop", 0x300024c: "drop", 0x3000250: C(0),
    0x3000257: C(0x41200000), 0x3000070: C(0x41200000),
    # pkg 0x80: particles
    0x80000008: 1600, 0x80000009: 1601, 0x8000000c: 1604, 0x80000019: 1619, 0x80000022: 1627, 0x8000002b: "drop",
    0x80000030: 1640, 0x80000032: 1644, 0x80000033: 1645, 0x80000034: 1646, 0x80000035: 1647, 0x80000038: "drop",
    0x80000039: "drop", 0x8000003a: "drop", 0x8000003e: "drop", 0x80000041: 1654, 0x80000042: "drop",
    0x8000004f: 1665, 0x8000005f: "drop", 0x80000062: 1681, 0x80000066: 1685, 0x8000006e: "drop", 0x8000006f: "drop",
    # found by reading Armageddon's code (mka.inc.c has the ones Deception lacks)
    0x10001a5: 1471,  0x1000120: 1297, 0x2000011: H(0x104), 0x3000141: H(0x106), 0x3000140: H(0x106),
    0x3000056: H(0x124), 0x3000057: C(0), 0x300010d: C(0), 0x200011b: C(0), 0x1000136: "drop", 0x10001ca: 1574,
    0x100019d: "drop", 0x80000063: 1682, 0x300022c: C(0), 0x300022d: C(0), 0x300022e: 1552, 0x300022f: 1554,
    0x3000230: C(0), 0x300015e: H(0x10A), 0x300015c: H(0x10B), 0x300015d: H(0x10C), 0x300001c: 32,
    0x3000074: "drop", 0x3000073: H(0x10D), 0x10000fe: C(0), 0x3000216: H(0x128), 0x40001f3: "drop", 0x300011c: "drop",
    0x300016d: "drop", 0x300016e: "drop", 0x1000142: C(0), 0x30001c2: H(0x111), 0x30001c3: C(0), 0x30001c4: H(0x112),
    0x30001c5: H(0x113), 0x30001c6: H(0x114), 0x3000179: H(0x119), 0x3000182: H(0x13A), 0x1000044: "drop",
    0x10000c9: H(0x105), 0x3000103: "drop", 0x1000133: 1313, 0x100015d: H(0x140), 0x100015e: H(0x141), 0x30001d0: "drop",
    0x30001d1: H(0x121), 0x30001e1: H(0x123), 0x3000217: "drop", 0x3000218: "drop",
    0x3000219: "drop", 0x1000187: C(0), 0x1000188: C(0), 0x1000030: H(0x108), 0x1000031: H(0x109), 0x100017a: H(0x110),
    0x30001cf: "drop", 0x30000cd: "drop", 0x30000ce: "drop", 0x1000171: "drop",
    0x3000253: "drop", 0x1000207: C(0), 0x1000206: "drop", 0x3000046: H(0x127), 0x3000047: H(0x126),
    0x2000023: H(0x11C), 0x10001d1: H(0x11D), 0x1000135: C(0x3F800000), 0x300017c: H(0x11A), 0x300017d: H(0x11B),
    0x1000121: 1541, 0x30001f7: C(0), 0x30000e2: "drop", 0x300021b: H(0x10E), 0x300021c: H(0x10F),
    0x10001c4: 1568, 0x10001c6: 1570, 0x1000196: "drop",
    0x1000023: H(0x107), 0x1000027: H(0x107), 0x1000033: H(0x107), 0x100004a: H(0x107),
}
MAP.update({0x30000d2: H(0x12E), 0x10000bb: H(0x12F), 0x10001ed: C(0), 0x300007f: "drop", 0x1000152: "drop",
            0x1000208: "drop", 0x1000209: "drop", 0x100020a: "drop", 0x30000cd: H(0x136), 0x30000ce: H(0x137), 0x3000176: H(0x139), 0x3000168: 1119, 0x3000169: 1120})
KINDS = {(37, 0): "anim", (1228, 0): "rx", (1297, 0): "str", (-0x116, 0): "str", (-0x10A, 4): "rx", (-0x10B, 4): "rx", (-0x10C, 4): "rx", (14, 0): "anim"}


def _seq(*parts):
    """[(native, args...)] -> instructions without patchable arguments"""
    import mk7_conv
    return [[mk7_conv.enc(*p), None, None] for p in parts]


def _throw(wait):
    """play a two-fighter animation (item id, speed); 0x300001a also waits for its end"""
    def f(c, i, a):
        import mk7_conv
        out = [[mk7_conv.enc(27, c.env.anim(c, a[0]), a[1]), {0: 0, 1: 1}, None]]
        if wait:
            out += _seq((129, float(max(1, c.env.frames(c, a[0]) - 1))))
        return out
    return f


def _cloth(c, i, a):
    r = c.refs[a[0] & 0xFFFF] & 0x7FFFFFFF
    import mk7_conv
    return [[mk7_conv.enc(303, c.proc(r), c.a["procs"][r - 1]["count"]), {0: 0, 1: 1}, None]]




def _keep_arg(k):
    """the call only returns its argument k"""
    def f(c, i, a):
        import mk7_conv
        return [[[mk7_conv.CORE | 2, 0x00010002, 0, a[k]], {}, None]]
    return f


# blood effect bits: Armageddon 0x560C28 (14 names) -> Deception 0x3F8858 (11); Deception has an extra
# "bltrin" at bit 2, and no bdgpzz / bdsp_4x4 / bdsp_4x4lg (bits 10-12; 12 is the neck spurt Meat's head roll asks for)
BLOOD_BITS = {0: 0, 1: 1, 2: 3, 3: 4, 4: 5, 5: 6, 6: 7, 7: 8, 8: 9, 9: 10}


def blood_flags(v):
    return sum(1 << BLOOD_BITS[b] for b in range(32) if v >> b & 1 and b in BLOOD_BITS)


def _blood(nat):
    """start_blood_particles_scripts (0x1000191 -> 1454) and its version with an owner object (0x100018f -> 1452)"""
    def f(c, i, a):
        import mk7_conv
        b = list(a)
        if b[0] != 0xdeadbeef:
            b[0] = blood_flags(b[0])
        return [[mk7_conv.enc(nat, *b), {k: k for k in range(len(a))}, None]]
    return f


def _prop_anim(c, i, a):
    """Shinnok's hand plays an animation; its handle is patched in at run time"""
    import mk7_conv
    return [[mk7_conv.enc(52, 0x135, a[0], c.env.anim(c, a[1]), *a[2:]), {0: 1}, None]]


def _lights(c, i, a):
    import mk7_conv
    return [[mk7_conv.enc(52, 0x134, *a), {0: 1}, None]]


def _let_go(c, i, a):
    import mk7_conv
    return [[mk7_conv.enc(52, 0x138, *a), {0: 1}, None]] if c.env.f["key"] == "shinnok" else []


def _item_model(c, i, a):
    """model named by an item record (grenade)"""
    import mk7_conv
    r = c.refs[a[0] & 0xFFFF] & 0x7FFFFFFF
    p, ty, rows = c.rows(r)
    return [[mk7_conv.enc(52, 0x116, c.string(p["refs"][rows[0][0] - 1]), 0x600E, 0), None, None]]


def _hand(c, i, a):
    import mk7_conv
    return [[mk7_conv.enc(52, 0x116, c.string(c.refs[a[2] - 1]), 0x600E, 0), None, None]]


def _helper(c, name, *words):
    """a script of our own in the fighter's module; returns its number"""
    if name not in c.F:
        c.m.funcs.append([c.m.add_name(name), len(c.m.code) // 4, 0])
        c.F[name] = len(c.m.funcs)
        import struct
        c.m.code += struct.pack("<%dI" % (len(words) + 1), *words, 0)
    return c.F[name]


def _hole(c, i, a):
    import mk7_conv
    return [[mk7_conv.enc(52, 0x11E, *a), {k: k + 1 for k in range(len(a))}, None]]


def _drop_on(c, i, a):
    """projectile that comes down on the target point; Noob's is a black hole that gets a watcher"""
    import mk7_conv
    out = [[mk7_conv.enc(52, 0x122, *[c.arg(-0x122, 0, a[0])]), {0: 1}, None]]
    if "black_hole" in c.where:
        f = _helper(c, "noob_hole_p", *mk7_conv.enc(52, 0x11F, c.env.rx(c, 0x1CF)))
        out += _seq((52, 0x131, f))
    return out


def _ended(c, i, a):
    """script run when the projectile hits a wall: Deception only has the one for its end"""
    import mk7_conv
    if any(mk7_conv.NAT.get(n) == 1235 for w, n, h, x in c.I):
        return []
    return [[mk7_conv.enc(1235, c.func(a[0])), {}, None]]


def _spear(c, i, a):
    """engine code behind one call for every fighter with a spear; Stryker's stun gun is mk_tazer (mka.inc.c)"""
    import mk7_conv
    if c.env.f["key"] != "stryker":
        return _seq((1138,))
    k = next(i + 1 for i, g in enumerate(c.a["funcs"]) if g["name"] == "r_tazer")
    row = next(v for v, q in enumerate(c.env.A.rx) if q[0] == 4 and q[1] == k)
    an = [c.env.own_id("own", q, False) for q in (1, 2, 3)]
    return _seq((52, 0x125, c.env.rx(c, row), *an, c.env.sound(c, 0x49057F), 0))


def _gun(c, i, a):
    """Stryker's gun object (MKA 0x10001EF): obj_first_sobj / hide_sobj don't work on it here,
    so the host gets told whether hide_the_gun (0) or show_the_gun (1) asks and does it itself"""
    import mk7_conv
    return [[mk7_conv.enc(52, 0x13C, 1 if c.where == "show_the_gun" else 0 if c.where == "hide_the_gun" else 2), {0: 1}, None]]


def _then(nat, op):
    """the native as usual, then host op `op`, which reads its result (task +0x2C)"""
    def f(c, i, a):
        import mk7_conv
        return [[mk7_conv.enc(nat, *[c.arg(nat, k, x) for k, x in enumerate(a)]), {k: k for k in range(len(a))}, None]] + _seq((52, op))
    return f


def _uv_scroll(c, i, a):
    """Armageddon 0x200010D (material id, du, dv, du2, dv2, slot): MatFX UV scroll of the materials with that MK id
    (Deception 774 takes a part instead): host op 0x23C (mkarena.inc.c ma_uv_tick). Armory's conveyor / roller belts"""
    import mk7_conv
    return [[mk7_conv.enc(52, 0x23C, *[c.arg(774, k, x) for k, x in enumerate(a[:5])]), {k: k + 1 for k in range(5)}, None]]


def _facing(c, i, a):
    """Armageddon gives a random direction here; Onaga's breath then only burns by luck, so it gets his facing"""
    import mk7_conv
    return [[mk7_conv.enc(52, 0x129, c.arg(-0x129, 0, a[0]), 0 if c.where.endswith("_scan") else 1), {0: 1}, None]]


def _branch(c, i, a):
    """Jarek's lasso: the engine started the hit script from the hook's own process"""
    import mk7_conv
    br = [[mk7_conv.enc(3, c.func(a[0])), {}, None]]
    if c.where != "jarek_whipslam":
        return br
    fn = lambda q: next(i + 1 for i, g in enumerate(c.a["funcs"]) if g["name"] == q)
    row = next(v for v, q in enumerate(c.env.A.rx) if q[0] == 4 and q[1] == fn("r_jarek_whipslam_hit"))
    return _seq((52, 0x12B, c.env.rx(c, row)), (mk7_conv.CORE | 0x10, 3), (3, c.func(fn("jarek_whipslam_hit_script")))) + br


def _bomb(c, i, a):
    """Cyrax's bomb flies on a process of its own"""
    import mk7_conv
    snd = [c.env.sound(c, v) for v in (0x5702CF, 0x5702D0, 0x5702D1, 0x5702D2)]
    f = _helper(c, "cyrax_bomb_%x_p" % a[0], *mk7_conv.enc(52, 0x12C, a[0], a[1], c.env.rx(c, 0x8E), *snd))
    return [[mk7_conv.enc(52, 0x131, f), None, None]]
def _saw(c, i, a):
    """the saw in his chest; the opponent's reaction was engine code too (0x2118B0)"""
    import mk7_conv
    e, env, f = mk7_conv.enc, c.env, float
    bend = 100 + next(v for k, v in env.D.common.items() if "FACE3_HYPERBEND" in k.upper())
    w = []
    for q in ((746,), (40, 3), (160, 6, f(0.02)), (169, 4), (14, env.own_id("own", 35, True), 3, f(0.1)), (138, f(0.75)), (1164,),
              (52, 0x130, env.sound(c, 0x5702D5)), (159, f(0.2), 3, f(0.8), 8), (14, bend, 3, f(0.5)), (138, f(0.5)), (129, f(20.0)),
              (13, 10, 10, 10, 10, 1, 0)):
        w += e(*q)
    fk = _helper(c, "r_cyrax_sliced_p", *w)
    row = env.new_row(fk, 5, 0, 0x12, "r_cyrax_sliced")
    return _seq((52, 0x12D, row, env.sound(c, 0x5702D4), env.sound(c, 0x5702D7)))
SPECIAL = {0x2000096: _then(925, 0x23A), 0x200010d: _uv_scroll, 0x10001ef: _gun, 0x1000179: _then(1426, 0x13D), 0x30001c7: _then(1230, 0x13E), 0x1000191: _blood(1454), 0x100018f: _blood(1452), 0x300012b: _facing, 0x1000003: _branch, 0x300016f: _spear, 0x30001e0: _drop_on, 0x30001cc: _ended, 0x1000106: _keep_arg(1), 0x3000002: _prop_anim, 0x10001c1: _lights, 0x30000d0: _let_go, 0x300014e: _item_model, 0x30000cc: _hand, 0x3000252: _hole,
           0x1000151: _bomb, 0x1000156: _saw, 0x3000005: lambda c, i, a: _seq((129, a[1])), 0x3000017: _throw(False), 0x300001a: _throw(True), 0x30000e9: _cloth}
