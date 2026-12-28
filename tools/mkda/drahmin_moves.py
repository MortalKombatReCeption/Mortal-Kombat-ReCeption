#!/usr/bin/env python3
"""Drahmin's MKDA moves for the built-in (Midway) Drahmin.
usage: drahmin_moves.py <mkda_drahmin.ssf (with drahmin_propeller / drahmin_uppercut)> <mkda drahmin.ssf> <out.ssf>   (gameart.ssf next to it)

  * Ball-o-Flies: DA's script; the swarm (0x137580) was engine code = host native 52 op 0xC0 (rs_dr_flies).
    r_drahmin_flies = the victim's script (roster.ini `reaction =`).
  * Ground Smash: DA's script with the quake Deception still has (engine routine 0, as in Midway's Jax).
  * Netherrealm and Oni: DA's first two styles, which Midway left out: six new sections (roster.ini `extra =`).
  * Fatality: DA's engine routine 0x63F50 = host native 52 op 0xC1 (rs_dr_fatality, roster.inc.c).
"""
import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mka_convert    # noqa: E402
import mkda_tex       # noqa: E402
import mkd_model      # noqa: E402
import mko_write      # noqa: E402
import add_special    # noqa: E402
import style_label    # noqa: E402
import subprocess     # noqa: E402
import cyrax_moves as cy      # noqa: E402
import kunglao_moves as kl    # noqa: E402
import mavado_moves as mv     # noqa: E402
from jax_moves import SHARED_SEC       # noqa: E402
from quanchi_moves import button       # noqa: E402

F, ins = cy.F, cy.ins
HOST = 52
RX_FLIES = 0xC5
BARAKA = os.path.join(HERE, "..", "..", "orig", "mkd", "art", "baraka.ssf")      # hunggar.mko: template of the two styles
STYLES = (("netherealm", 5, 11, 4), ("oni", 7, 12, 6))               # name, script, anims, label


def style(sp, name, sc, ac, lc, tmp):
    out, lab = os.path.join(tmp, name), os.path.join(tmp, "style_%s.sec" % name)
    tga = ("TGA_STYLE_" + name.upper())[:18]
    subprocess.run([sys.executable, os.path.join(HERE, "style_translate.py"), sp, str(sc), str(ac), BARAKA, "9", "17", name, out,
                    "--label", tga, "--sec", "style_%s.sec" % name, "--anims-sec", name + "_anims.sec", "--label-width", str(style_label.width(sp, lc))],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, os.path.join(HERE, "style_label.py"), BARAKA, "10", sp, str(lc), tga, lab], check=True, stdout=subprocess.DEVNULL)
    m = mko_write.Module(open(out + ".mko", "rb").read())
    fn = name + "_5"                                                             # as Midway's iron_club_5
    m.add_func(fn, ins(10, 6) + [0], 0)
    for way in range(5):
        button(m, name, 5, way, fn)
    return m.build(), open(lab, "rb").read(), open(out + "_anims.sec", "rb").read()


def main(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    S, T = ces.top_chunks(src), ces.top_chunks(d)
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = T[ak][1]
    items = ces.nested_items(sec)[1]
    for slot, n in ((11, "SS_drahmin_3"), (13, "F_jax_groundpunch"), (23, "SS_R_drahmin_3")):
        assert mka_convert.name(items[slot][2]).startswith(n), (slot, mka_convert.name(items[slot][2]))
    sa = {mka_convert.name(b).lower()[:19].split(".")[0]: b for t, x, b in ces.nested_items(S[10][1])[1] if b[:3] == b"MKA"}
    free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0 and i < 35]
    rep = {}

    def anim(name, hold):
        slot = free.pop(0)
        rep[slot] = hb.hold_to(mv.unloop(mka_convert.retarget(sa[name]), hb.KEY_SIZE), hold)
        return 0x190 + slot

    # Ball-o-Flies (drahmin_shoot_flies)
    w = ins(136, 0x1200) + ins(137, 0x101) + ins(14, 0x19B, 3, F(0.1)) + ins(138, F(1.2)) + ins(129, F(26.0))
    w += ins(162, 0x6A01) + ins(HOST, 0xC0) + ins(129, F(54.0)) + ins(197, 0x1218, 80) + ins(12, 15, 15, 15, 15, 1, 0) + [0]
    n_fl = m.add_func("drahmin_shoot_flies", w, 0)
    # the victim is not stunned for long: it waves the flies away
    w = ins(747) + ins(154) + ins(162, 0x6A04) + ins(14, 0x25B, 3, F(0.33)) + ins(130, F(20.0)) + ins(13, 20, 20, 20, 20, 1, 0) + [0]
    n_r = m.add_func("r_drahmin_flies", w, 0)
    # Ground Smash (drahmin_ground_pound)
    w = ins(137, 0x10F) + ins(30, 0x19D, 33, F(0.1), F(1.0), F(1.0), 0x10001, 0x140008, 3) + ins(129, F(33.0)) + ins(173, 4, F(0.03), 0, 7) + ins(211, 0)
    w += ins(138, F(3.0)) + ins(129, F(70.0)) + ins(138, F(1.0)) + ins(197, 0x1221, 180) + ins(12, 20, 5, 10, 10, 1, 0) + [0]
    n_g = m.add_func("drahmin_ground_pound", w, 0)
    # the fatality
    ids = [anim("ft_drahmin", 1300), anim("ft_r_drahmin", 900), anim("r_faceslam_onfront", 900)]
    a = lambda s: 0x1B3 + s
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(4), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(HOST, 0xC1, *ids) + [0]
    n_f = m.add_func("da_drahmin_fatality", w, 0)
    cy.add_fatality(m, n_f, SHARED_SEC, [])
    # the styles: slots 1 and 2 of the three (all Iron Club so far)
    si = next(i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_styles"))
    at = 4 * m.procs[si][2]
    new = []
    with tempfile.TemporaryDirectory() as tmp:
        for k, st in enumerate(STYLES):
            struct.pack_into("<I", m.data, at + 4 * k, add_special.add_string(m, st[0].encode() + b".mko"))
            mko, lab, anims = style(sp, *st, tmp)
            new += [(1, mko), (2, lab), (3, anims)]
    # sprites: the swarm, single flies, flesh
    enc = lambda b: mkda_tex.encode_mkd(mkda_tex.decode_mkda(b))
    it = ces.nested_items(S[2][1])[1]
    gp = os.path.join(os.path.dirname(os.path.abspath(sp)), "gameart.ssf")
    ga = ces.nested_items(ces.top_chunks(open(gp, "rb").read())[0][1])[1]
    sh = add_special.sec_append(T[2][1], [(2, "DR_SWARM", enc(it[14][2])), (2, "DR_FLY", enc(it[15][2])),
                                          (2, "DR_GORE1", enc(ga[0x6F][2])), (2, "DR_GORE2", enc(ga[0x70][2]))])
    out = mkd_model.rebuild_ssf(d, {2: sh, mk: m.build(), ak: mkd_model.rebuild_section(sec, rep)})
    out = mkd_model.append_sections(out, new)
    open(outp, "wb").write(out)
    tot = sum(len(c) for k, c in ces.top_chunks(out) if c[:4] != b" CES")
    print("functions: flies #%d (reaction = 0x%x %d 0 0 0x01), ground smash #%d, fatality #%d, anims %s" %
          (n_fl, RX_FLIES, n_r, n_g, n_f, " ".join("0x%x" % x for x in ids)))
    print("extra = " + ", ".join("%s.mko 3, style_%s.sec 1, %s_anims.sec 2" % (s[0], s[0], s[0]) for s in STYLES))
    print("scripts 0x%x bytes; wrote %s" % (tot, outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
