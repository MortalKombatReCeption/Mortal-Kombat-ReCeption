#!/usr/bin/env python3
"""Kano's engine-code moves from MK: Deadly Alliance, rebuilt for Deception.
usage: kano_moves.py laser|fatality <fighter.ssf> <mkda kano.ssf> <out.ssf>

laser: Eye Laser (DA 0xEA740, f,f+Y): script kano_eye_laser with his own SS_kanolaser anims, the victim
  script r_kano_laser (DA reaction 0x92 = 0x1185B0) and the glowing eye on his face (DA 0xFFE50: model
  chunk 2 item 5 on the head bone, started by every startup function). The beam and its hits run in host
  native 42 (rs_nat_da_kano, roster.inc.c). Recipe: `--mkda-tex 17:LASERBEAM` (add_prop.py) adds the beam sprite.
fatality: the organ rip (DA 0x5D550): section fat_anims_organs.sec (slots: 0 the game's own 2-player start
  anim, 1 FT_kano, 2-4 FT_R_kano_1..3), script kano_organ_fatality = fatality 1, and the organ models
  ORGAN1..3 (heart, two flesh chunks) from the disc's gameart.ssf, which must be next to kano.ssf.
  Recipe: `extra = fat_anims_organs.sec 2`.
Prints the function numbers for the recipe.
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
import mko_write      # noqa: E402
import add_prop       # noqa: E402
import add_special    # noqa: E402
import cyrax_moves as cy   # noqa: E402

F, ins = cy.F, cy.ins
KA = 42                                    # host native _da_kano(op)
FAT_SEC = "fat_anims_organs.sec"
RX_LASER = 0xC1                            # placeholder row of MKD's reaction table


def hook_startup(m, name, words, first=False, fields=(8, 9, 17, 18)):
    """`words` at the end (or start) of every startup function (player data 8 start, 9 reload, 17/18 the alternate's)"""
    pdi = next(i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_player_data"))
    done = {}
    for fld in fields:
        at = 4 * (m.procs[pdi][2] + fld)
        fn = struct.unpack_from("<I", m.data, at)[0]
        if not fn:
            continue
        if fn not in done:
            fw = list(mko_write.function_words(m, fn))
            while fw and fw[-1] == 0:
                fw.pop()
            done[fn] = m.add_func("%s%d" % (name, fn), (words + fw if first else fw + words) + [0], 0)
        struct.pack_into("<I", m.data, at, done[fn])
    print("  startup functions %s" % done)


def laser(fp, sp, outp):
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = ces.top_chunks(d)[ak][1]
    items = ces.nested_items(sec)[1]
    sa = {mka_convert.name(b).lower(): b for t, x, b in ces.nested_items(ces.top_chunks(src)[10][1])[1] if b[:3] == b"MKA"}
    free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0]
    rep = {}

    def anim(n):
        key = next(k for k in sa if k[:19] == (n.lower() + ".mka")[:19])
        slot = free.pop(0)
        rep[slot] = mka_convert.retarget(sa[key])
        print("  anim %s -> slot %d (0x%x)" % (key, slot, 0x190 + slot))
        return 0x190 + slot

    a_in, a_loop, a_out = [anim("SS_kanolaser_" + x) for x in ("in", "loop", "out")]
    b20 = items[20][2]
    if b20[:3] != b"MKA" or not mka_convert.name(b20).lower().startswith("gn_r_sonicblast_1"):
        rep[20] = mka_convert.retarget(sa[next(k for k in sa if k.startswith("gn_r_sonicblast_1"))])
        print("  slot 20 <- GN_R_sonicblast_1 (was %s)" % (mka_convert.name(b20) if b20 else "empty"))
    w = ins(137, 0x100) + ins(14, a_in, 3, F(0.1)) + ins(138, F(1.0)) + ins(156) + ins(137, 0x101)
    w += ins(14, a_loop, 0, F(0.5)) + ins(KA, 1) + ins(14, a_out, 3, F(0.1)) + ins(130, F(5.0))
    w += ins(136, 0x4206) + ins(137, 0) + ins(KA, 2) + ins(12, 10, 10, 10, 10, 1, 0) + [0]
    n_l = m.add_func("kano_eye_laser", w, 0)
    w = ins(746) + ins(14, 600, 0, F(0.1)) + ins(138, F(0.8)) + ins(KA, 3)      # 600 = the attacker's slot 20
    n_r = m.add_func("r_kano_laser", w + ins(13, 10, 10, 10, 10, 1, 0) + [0], 0)
    hook_startup(m, "kano_eye_start", ins(KA, 0))
    sh = cy.add_props(d, src, (("LASEREYE", 5),))
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, {2: sh, mk: m.build(), ak: mkd_model.rebuild_section(sec, rep)}))
    print("special = y %d forward forward   ; kano_eye_laser" % n_l)
    print("reaction = 0x%x %d 0 2 0x12 ; r_kano_laser" % (RX_LASER, n_r))


def organs(d, gp, chunk=2):
    sh = ces.top_chunks(d)[chunk][1]
    n3 = sum(1 for t, n, b in add_special.sec_items(sh) if t == 3)
    src = ces.nested_items(ces.top_chunks(open(gp, "rb").read())[0][1])[1]
    tmpl = add_prop.static_template()
    models, texs = [], []
    for name, item in (("ORGAN1", 10), ("ORGAN2", 11), ("ORGAN3", 12)):
        g = mkda_rw.parse_clump(src[item][2])["geos"][0]
        tn = g.mats[0]["tex"]
        if tn not in [x[0] for x in texs]:
            texs.append((tn, next(b for t, x, b in src if mkda_tex.is_texture(b) and ces.name_of(b) == tn)))
        k = n3 + [x[0] for x in texs].index(tn)
        mod = bytearray(mkd_model.build_static_item(tmpl, g, log=lambda *a: None)[0])
        struct.pack_into("<2I", mod, 0, k, k)
        models.append((4, name, bytes(mod)))
        print("  %s: %d verts, texture %s" % (name, g.nv, tn))
    return add_special.sec_append(sh, models + [(3, n.upper(), mkda_tex.encode_mkd(mkda_tex.decode_mkda(b))) for n, b in texs])


def fatality(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    mk, m = add_special.main_module(d)
    sa = {mka_convert.name(b).lower(): b for t, x, b in ces.nested_items(ces.top_chunks(src)[10][1])[1] if b[:3] == b"MKA"}
    anims = [hb.hold_to(mka_convert.retarget(sa["ft_kano.mka"]), 1000)]
    anims += [hb.hold_to(mka_convert.retarget(sa["ft_r_kano_%d.mka" % i]), n) for i, n in ((1, 700), (2, 700), (3, 1600))]
    a = lambda slot: 0x1B3 + slot
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(2), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(KA, 0x10, a(3), a(4)) + [0]
    f = m.add_func("kano_organ_fatality", w, 0)
    sec = cy.add_fatality(m, f, FAT_SEC, anims)
    gp = os.path.join(os.path.dirname(os.path.abspath(sp)), "gameart.ssf")
    d = mkd_model.append_sections(mkd_model.rebuild_ssf(d, {2: organs(d, gp), mk: m.build()}), [(3, sec)])
    open(outp, "wb").write(d)
    print("kano_organ_fatality = #%d, %s (%d bytes); wrote %s" % (f, FAT_SEC, len(sec), outp))


if __name__ == "__main__":
    if len(sys.argv) < 5 or sys.argv[1] not in ("laser", "fatality"):
        raise SystemExit(__doc__)
    (laser if sys.argv[1] == "laser" else fatality)(*sys.argv[2:5])
