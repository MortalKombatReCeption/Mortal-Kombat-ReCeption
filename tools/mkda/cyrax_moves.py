#!/usr/bin/env python3
"""Cyrax's engine-code moves from MK: Deadly Alliance, rebuilt for Deception.
usage: cyrax_moves.py moves|fatality <fighter.ssf> <mkda cyrax.ssf> <out.ssf>

moves:
  * bone table: DA gives his two chest doors (hierarchy ids 0x33 / 0x34) the anim bone slots 58 / 59
    (DA XBE 0x253EF8); the template's table (Drahmin) had other ids there, so the doors never moved
  * props CUTTER (saw, MKDA chunk 2 item 7) and CLAW (item 6): jointed models in the sh_ section;
    the host loads them by name and builds their bones (rs_chest_prop, roster.inc.c)
  * scripts: cyrax_spin_kicks (DA 0xEFB40..), cyrax_slice_dice (DA 0xEFC40) and the two victim
    reactions r_cyrax_spin (DA row 0xB1) / r_cyrax_sliced (DA row 0xB3, engine 0x119CC0)
    The saw itself runs in host native 40 (rs_nat_da_cyrax).
fatality: the claw fatality (DA 0x5A900): section fat_anims_claw.sec (slots: 0 the game's own 2-player
  start anim, 1 FT_cyrax, 2 FT_R_cyrax, 3 FT_cyrax_arm), script cyrax_claw_fatality = fatality 1. The
  claw, the slams and the swallowing run in host native 40, op 0x10 (rs_cy_fatality).
  Recipe: `extra = fat_anims_claw.sec 2`.
Prints the function numbers for the recipe's `special =` / `reaction =` lines.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mka_convert    # noqa: E402
import mkd_model      # noqa: E402
import mkda_rw        # noqa: E402
import mkda_tex       # noqa: E402
import add_special    # noqa: E402
import reactions      # noqa: E402

F = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]
MISC = os.path.join(HERE, "..", "..", "orig", "mkd", "art", "misc_anims_list.ssf")
DOORS = (58, 59)
KEEP = lambda b: b < 26 or b in DOORS or b >= 0x10000
CY = 40                                    # host native _da_cyrax(op)
RX_SPIN, RX_SLICED = 0xD3, 0xD4            # placeholder rows of MKD's reaction table
SND = lambda da: 0x7600 + da - 0xD9        # roster.ini [sounds] (mkda_sounds.py)


def ins(nat, *args):
    return [nat, len(args)] + list(args)


def add_props(d, src, props=(("CUTTER", 7), ("CLAW", 6))):
    T = ces.top_chunks(d)
    sh = T[2][1]
    items = add_special.sec_items(sh)
    tmpl = [b for t, n, b in items if n == "WEAPON"][0]
    sitems = ces.nested_items(ces.top_chunks(src)[2][1])[1]
    n3 = sum(1 for t, n, b in items if t == 3)
    new, tnew = [], []
    for name, item in props:
        s = sitems[item][2]
        texs = [m["tex"] for g in mkda_rw.parse_clump(s)["geos"] for m in g.mats]
        model, info = mkd_model.build_item(tmpl, s, src_skeleton=True, log=lambda *a: None)
        model, glow = mkd_model.copy_translucent(model, s)
        model = bytearray(model)
        struct.pack_into("<2I", model, 0, n3 + len(tnew), n3 + len(tnew) + len(texs) - 1)
        for tn in texs:
            b = [b for t, x, b in sitems if mkda_tex.is_texture(b) and ces.name_of(b) == tn][0]
            tnew.append((3, tn.upper(), mkda_tex.encode_mkd(mkda_tex.decode_mkda(b))))
        new.append((4, name, bytes(model)))
        print("  %s: %d verts, textures %s%s" % (name, info["nv"], texs, ", see-through" if glow else ""))
    return add_special.sec_append(sh, new + tnew)


def set_bones(m):
    i = next(k for k, p in enumerate(m.procs) if m.name(p[0]).endswith("_bones"))
    name, doff, widx, count = m.procs[i]
    nf = m.desc[doff + 3]
    w = list(struct.unpack_from("<%dI" % (nf * count), m.data, 4 * widx))
    print("  bone table: %d words (%d fields); slots 48.. = %s" % (len(w), nf, [hex(x) for x in w[48:]]))
    assert nf == 1 and len(w) >= 60 and w[-1] == 0
    new = w[:48] + [0xFFFFFFFF] * 10 + [0x33, 0x34, 0]
    m.set_proc_words(i + 1, new, len(new))


def spin_kicks(a):
    into, loop, out = a
    w = ins(137, 0x100) + ins(14, into, 3, F(0.1)) + ins(138, F(1.1)) + ins(129, F(5.0)) + ins(137, 0x112)
    w += ins(169, 4) + ins(159, F(-0.08), 0x28, F(0.8), 8) + ins(156)
    for hit in range(3):
        w += ins(175, 8) + ins(34, loop, 3)
        if hit == 2:
            w += ins(138, F(0.7))
        w += ins(1167) + ins(239, F(2.0), 9, F(1.0), F(0.1), 8 if hit == 2 else RX_SPIN, F(0.07), 0)
        if hit < 2:
            w += ins(159, F(-0.08), 0x28, F(0.8), 8) + ins(129, F(20.0))
        else:
            w += ins(CY, 2)
    w += ins(136, 0x4206) + ins(137, 0) + ins(129, F(20.0)) + ins(14, out, 3, F(0.1)) + ins(129, F(10.0))
    return w + ins(12, 10, 10, 10, 10, 1, 0) + [0]


def slice_dice(pt):
    pin, ploop, pout = pt
    w = ins(136, 0x120F) + ins(137, 0x10D) + ins(14, pin, 3, F(0.1)) + ins(CY, 0x2D) + ins(162, SND(0xD9))
    w += ins(130, F(10.0)) + ins(14, ploop, 0, F(0.1))
    w += ins(CY, 1)
    w += ins(136, 0x4206) + ins(14, pout, 3, F(0.1)) + ins(162, SND(0xDE)) + ins(156) + ins(CY, 0x2E)
    return w + ins(197, 0x120F, 0x5A) + ins(12, 10, 10, 10, 10, 1, 0) + [0]


def sliced(bend):
    w = ins(746) + ins(CY, 3) + ins(160, 6, F(0.02)) + ins(169, 4)
    w += ins(14, 600, 3, F(0.1)) + ins(138, F(0.75)) + ins(1164)          # 600 = the attacker's slot 20
    w += ins(CY, 4)
    w += ins(159, F(0.2), 3, F(0.8), 8) + ins(14, bend, 3, F(0.5)) + ins(138, F(0.5)) + ins(129, F(20.0))
    return w + ins(13, 10, 10, 10, 10, 1, 0) + [0]


def moves(fp, sp, outp):
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = ces.top_chunks(d)[ak][1]
    items = ces.nested_items(sec)[1]
    S = ces.top_chunks(src)
    sa = {}
    for k in (10,):
        for i, (t, x, b) in enumerate(ces.nested_items(S[k][1])[1]):
            if b[:3] == b"MKA":
                sa[mka_convert.name(b).lower()] = b
    have = {mka_convert.name(b).lower(): i for i, (t, x, b) in enumerate(items) if b[:3] == b"MKA"}
    free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0]
    rep = {}

    def anim(n):
        key = next(k for k in sa if k[:19] == (n.lower() + ".mka")[:19])
        slot = have.get(key)
        if slot is None:
            slot = free.pop(0)
        rep[slot] = mka_convert.retarget(sa[key], keep=KEEP)
        print("  anim %s -> slot %d (0x%x), %d frames" % (key, slot, 0x190 + slot, struct.unpack_from("<I", rep[slot], 0x18)[0]))
        return 0x190 + slot

    pt = [anim("PT_cyrax_" + x) for x in ("in", "loop", "out")]
    ss = [anim("SS_cyrax_2_" + x) for x in ("into", "loop", "out")]
    b20 = items[20][2]
    print("  slot 20 (victim anim 600): %s" % (mka_convert.name(b20) if b20[:3] == b"MKA" else "EMPTY"))
    bend = next(0x64 + i for i, (t, x, b) in enumerate(ces.nested_items(ces.top_chunks(open(MISC, "rb").read())[2][1])[1])
                if b[:3] == b"MKA" and mka_convert.name(b).lower().startswith("r_face3_hyperbend"))
    set_bones(m)
    n_spin = m.add_func("cyrax_spin_kicks", spin_kicks(ss), 0)
    n_slice = m.add_func("cyrax_slice_dice", slice_dice(pt), 0)
    misc = os.path.join(os.path.dirname(os.path.abspath(sp)), "misc_anims_list.ssf")
    n_rspin = m.add_func("r_cyrax_spin", reactions.translate(misc, MISC, ["r_cyrax_spin"])["r_cyrax_spin"], 0)
    n_rsl = m.add_func("r_cyrax_sliced", sliced(bend), 0)
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, {2: add_props(d, src), mk: m.build(), ak: mkd_model.rebuild_section(sec, rep)}))
    print("special = a %d down back   ; cyrax_spin_kicks" % n_spin)
    print("special = b %d back forward ; cyrax_slice_dice" % n_slice)
    print("reaction = 0x%x %d 3 1 1 ; r_cyrax_spin" % (RX_SPIN, n_rspin))
    print("reaction = 0x%x %d 5 0 0x12 ; r_cyrax_sliced" % (RX_SLICED, n_rsl))


FAT_SEC = "fat_anims_claw.sec"
FATPACK = os.path.join(HERE, "..", "..", "orig", "mkd", "art", "fatalityanims.ssf")
SCORPION = os.path.join(HERE, "..", "..", "orig", "mkd", "art", "scorpion.ssf")


def add_fatality(m, func, sec_name, anims):
    """a fatality anim section (slot 0 = the game's own 2-player start anim, then `anims`) and fatality
    record 1 of module m -> section bytes"""
    # template section: Scorpion's spine rip
    tmpl = None
    for kind, c in ces.top_chunks(open(FATPACK, "rb").read()):
        r = ces.nested_items(c) if c[:4] == b" CES" else None
        if r and any(b[:3] == b"MKA" and mka_convert.name(b).startswith("FT_spinerip") for tt, x, b in r[1]):
            tmpl = c
            break
    n = struct.unpack_from("<I", tmpl, 0x10)[0]
    assert len(anims) <= 5
    rep = {i: b"" for i in range(1, n - 1)}
    rep.update({i + 1: b for i, b in enumerate(anims)})
    sec = mkd_model.rebuild_section(tmpl, rep)
    # *_fat_data_tbl (player data field 33), record layout from Scorpion's
    dm = add_special.main_module(open(SCORPION, "rb").read())[1]
    dp = next(i for i, p in enumerate(dm.procs) if dm.name(p[0]).endswith("_fat_data_tbl")) + 1
    ddesc, dnf, dcnt = dm.proc_desc(dp)
    rec = [add_special.add_string(m, sec_name.encode()), func, 0, F(2.0), F(4.0), 0x20]
    pdi = next(i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_player_data"))
    assert dnf == 6 and struct.unpack_from("<I", m.data, 4 * (m.procs[pdi][2] + 33))[0] == 0
    t = m.add_proc(m.name(m.procs[pdi][0])[:-len("_player_data")] + "_fat_data_tbl", ddesc,
                   struct.pack("<6I", *rec) + bytes(4 * dnf * (dcnt - 1)), dcnt)
    struct.pack_into("<I", m.data, 4 * (m.procs[pdi][2] + 33), t)
    return sec


def glow(fp, sp, outp):
    """his blade glows (DA drew it self-lit with a halo): the weapon texture, which add_weapon.py writes under the
    template's name wp_broadsword28 (Quan Chi's sword uses that name too), is renamed in place to da_cyrax_saber1
    (same length); the recomp draws a texture of that name as a glowing core with a halo (limbcut.inc.c, g_kham 8)."""
    d = open(fp, "rb").read()
    T = ces.top_chunks(d)
    old, new = b"wp_broadsword28", b"da_cyrax_saber1"
    k = next(k for k, (t, c) in enumerate(T) if c[:4] == b" CES" and any(n == "WEAPON" for t2, n, b in add_special.sec_items(c)))
    sec = T[k][1]
    if old not in sec:
        raise SystemExit("no %s in the weapon section" % old.decode())
    print("  glow: %d x %s -> %s in section %d" % (sec.count(old), old.decode(), new.decode(), k))
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, {k: sec.replace(old, new)}))


def fatality(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    mk, m = add_special.main_module(d)
    sa = {mka_convert.name(b).lower(): b for t, x, b in ces.nested_items(ces.top_chunks(src)[10][1])[1] if b[:3] == b"MKA"}
    anims = [hb.hold_to(mka_convert.retarget(sa["ft_cyrax.mka"], keep=KEEP), 1100),
             hb.hold_to(mka_convert.retarget(sa["ft_r_cyrax.mka"]), 1400),
             hb.hold_to(mka_convert.convert(sa["ft_cyrax_arm.mka"]), 1100)]
    a = lambda slot: 0x1B3 + slot
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(2), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(CY, 0x10, a(3)) + [0]
    f = m.add_func("cyrax_claw_fatality", w, 0)
    sec = add_fatality(m, f, FAT_SEC, anims)
    d = mkd_model.append_sections(mkd_model.rebuild_ssf(d, {mk: m.build()}), [(3, sec)])
    open(outp, "wb").write(d)
    print("cyrax_claw_fatality = #%d, %s (%d bytes); wrote %s" % (f, FAT_SEC, len(sec), outp))


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "glow":
        glow(*sys.argv[2:5])
        sys.exit(0)
    if len(sys.argv) < 5 or sys.argv[1] not in ("moves", "fatality"):
        raise SystemExit(__doc__)
    (moves if sys.argv[1] == "moves" else fatality)(*sys.argv[2:5])
