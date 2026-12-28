#!/usr/bin/env python3
"""Scorpion, Sub-Zero, Kenshi and Bo' Rai Cho as they were in MK: Deadly Alliance: the moves that were
engine code there and that Deception's own scripts don't have.
usage: classic_moves.py <what> <fighter.ssf> <mkda fighter.ssf> <out.ssf>

what:
  spear              Scorpion's spear on his hip: Deception's model SPEAR and its two positions (hip, hand);
                     the throw itself is Deception's script (add_special.py, just before this step)
  flames             the fire on the skull of Scorpion's alternate costume (native 52 op 0xE3)
  fatality:<who>     his MKDA fatality (scorpion subzero kenshi boraicho raiden): native 52 ops 0xE4..0xE8;
                     anims in free main slots, organs from gameart.ssf, props from the MKDA file
  shaker             Sub-Zero's Ice Shaker (DA 0xEC140): native 52 op 0xE0 draws the ice (roster.inc.c)
Prints the function numbers for the recipe.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mka_convert    # noqa: E402
import mkd_model      # noqa: E402
import mkda_tex       # noqa: E402
import add_special    # noqa: E402
import cyrax_moves as cy      # noqa: E402

F, ins = cy.F, cy.ins
HOST = 52
enc = lambda b: mkda_tex.encode_mkd(mkda_tex.decode_mkda(b))

def flames(d, src):
    """the burning skull of Scorpion's alternate costume (its startup scripts only)"""
    import kano_moves
    mk, m = add_special.main_module(d)
    kano_moves.hook_startup(m, "scorpion_flames", ins(HOST, 0xE3), first=True, fields=(17, 18))
    return mkd_model.rebuild_ssf(d, {mk: m.build()})


# the next instruction's word `at` (2 = its first argument) becomes the address of data proc p
pr = lambda p, at: ins(0xFF000012, 2, p) + ins(0xFF000003, 0, 2) + ins(0xFF000001, 0, at)


def spear(d, src):
    import struct
    import kano_moves
    mk, m = add_special.main_module(d)
    dd = open(os.path.join(HERE, "..", "..", "orig", "mkd", "art", "scorpion.ssf"), "rb").read()
    dm = add_special.main_module(dd)[1]
    new = {}
    for n in ("spear_bones", "spear_hip_desc", "spear_hand_desc"):
        i = dm.proc_index(n)
        desc, nf, cnt = dm.proc_desc(i)
        w = dm.procs[i - 1][2]
        v = list(struct.unpack_from("<%dI" % (nf * cnt), dm.data, 4 * w))
        if n != "spear_bones":
            v[0] = add_special.add_string(m, bytes(dm.s4c[v[0] - 1:]).split(b"\0")[0])
            v[1] = new["spear_bones"]
        new[n] = m.add_proc(n, desc, struct.pack("<%dI" % len(v), *v), cnt)
    kano_moves.hook_startup(m, "scorpion_spear_start", pr(new["spear_hip_desc"], 2) + ins(789, 0x18), fields=(8, 17))
    i = m.func_index("scorpion_throw_spear")
    import mko_write
    n = m.add_func("scorpion_da_spear", pr(new["spear_hand_desc"], 3) + ins(HOST, 0xE2, 0) + list(mko_write.function_words(m, i)), 0)
    body = {x[1]: x[2] for x in add_special.sec_items(ces.top_chunks(dd)[0][1])}
    sh = ces.top_chunks(d)[2][1]
    k = sum(1 for x in add_special.sec_items(sh) if x[0] == 3)
    mod = bytearray(body["SPEAR"])
    struct.pack_into("<2I", mod, 0, k, k)
    sh = add_special.sec_append(sh, [(4, "SPEAR", bytes(mod)), (3, "SC_SPEAR_000", body["SC_SPEAR_000"])])
    print("special = x %d back forward window=27 id=0x1203 ; spear" % n)
    return mkd_model.rebuild_ssf(d, {2: sh, mk: m.build()})


def shaker(d, src):
    mk, m = add_special.main_module(d)
    end = ins(14, 0x193, 0, F(0.1)) + ins(138, F(0.75)) + ins(130, F(10.0)) + ins(197, 0x1205, 100)
    end += ins(HOST, 0xE1) + ins(136, 0x4206) + ins(137, 0) + ins(12, 10, 10, 10, 10, 1, 0) + [0]
    n_h = m.add_func("subzero_shaker_end", end, 0)
    w = ins(137, 0x103) + ins(136, 0x1200)
    w += ins(30, 0x191, F(17.0), F(0.1), F(1.0), F(1.0), 0x10000, 0x120008, 3) + ins(162, 0x2102)
    w += ins(HOST, 0xE0)
    for i in range(8):
        w += ins(14, 0x192, 0, F(0.1)) + ins(138, F(1.3))
        w += ins(239, F(15.0), 10, F(2.0), F(0.2), 0xA0, 0, 0) + ins(1165) + ins(45, n_h)
    w += end
    n = m.add_func("subzero_ice_shaker", w, 0)
    it = ces.nested_items(ces.top_chunks(src)[2][1])[1]
    sh = add_special.sec_append(ces.top_chunks(d)[2][1], [(2, "SZ_ICE", enc(it[0x13][2]))])
    print("special = y %d back down  ; Ice Shaker" % n)
    return mkd_model.rebuild_ssf(d, {2: sh, mk: m.build()})


# who: (op, anims in the native's order: (MKDA chunk 10 slot, hold its last pose), props: skinned / static)
FATALITY = {
    "scorpion": (0xE4, ((33, 1), (38, 0), (39, 0), (40, 0), (41, 1)), (), (("BLOODSKULL", 3),)),
    "subzero": (0xE5, ((33, 1), (38, 1), (39, 1)), (("SKULLY", 6),), ()),
    "kenshi": (0xE6, tuple((i, i in (38, 50)) for i in range(33, 51)), (), (("EYEBALL", 5),)),
    "boraicho": (0xE7, ((33, 0), (34, 0), (35, 1), (38, 1)), (), ()),
    "raiden": (0xE8, ((33, 1), (38, 1)), (), ()),
}


def fatality(d, src, sp, who):
    import kano_moves as ka
    import jax_moves as jx
    import reptile_headbite as hb
    import mavado_moves as mv
    import add_prop
    import mkda_rw
    import struct
    op, anims, skinned, static = FATALITY[who]
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = ces.top_chunks(d)[ak][1]
    have = ces.nested_items(sec)[1]
    sa = ces.nested_items(ces.top_chunks(src)[10][1])[1]
    free = [i for i in range(34, -1, -1) if len(have[i][2]) == 0]
    rep, ids = {}, []
    for slot, hold in anims:
        b = mka_convert.retarget(sa[slot][2])
        if hold:
            b = hb.hold_to(mv.unloop(b, hb.KEY_SIZE), 2000)
        t = free.pop(0)
        rep[t] = b
        ids.append(0x190 + t)
    a = lambda s: 0x1B3 + s
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(4), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(HOST, op, *ids) + [0]
    f = m.add_func("da_%s_fatality" % who, w, 0)
    if who == "raiden":                  # Midway's pack already has a fatality table: take over its first record
        i = m.proc_index("mkda_rayden_fat_data_tbl")
        struct.pack_into("<I", m.data, 4 * m.procs[i - 1][2] + 4, f)
        shc = 3
        for x in range(len(m.s4c) - 5):  # the move list: Shocking Touch is on X, as in MKDA
            if bytes(m.s4c[x:x + 6]) == b"/,/+Y\0":
                m.s4c[x + 4] = ord("X")
    else:
        cy.add_fatality(m, f, jx.SHARED_SEC, [])
        shc = 2
    out = mkd_model.rebuild_ssf(d, {mk: m.build(), ak: mkd_model.rebuild_section(sec, rep)})
    sh = ka.organs(out, os.path.join(os.path.dirname(os.path.abspath(sp)), "gameart.ssf"), shc)
    if skinned:
        sh = cy.add_props(mkd_model.rebuild_ssf(out, {2: sh}), src, skinned)
    it = ces.nested_items(ces.top_chunks(src)[2][1])[1]
    for name, item in static:
        g = mkda_rw.parse_clump(it[item][2])["geos"][0]
        k = sum(1 for x in add_special.sec_items(sh) if x[0] == 3)
        tn = g.mats[0]["tex"]
        tb = next(x[2] for x in it if mkda_tex.is_texture(x[2]) and ces.name_of(x[2]) == tn)
        mod = bytearray(mkd_model.build_static_item(add_prop.static_template(), g, log=lambda *x: None)[0])
        struct.pack_into("<2I", mod, 0, k, k)
        sh = add_special.sec_append(sh, [(4, name, bytes(mod)), (3, tn.upper(), enc(tb))])
    print("%s fatality: #%d, anims %s" % (who, f, " ".join("%x" % x for x in ids)))
    return mkd_model.rebuild_ssf(out, {shc: sh})


def main(what, fp, sp, outp):
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    if what.startswith("fatality:"):
        open(outp, "wb").write(fatality(d, src, sp, what[9:]))
        return
    open(outp, "wb").write({"shaker": shaker, "spear": spear, "flames": flames}[what](d, src))


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
