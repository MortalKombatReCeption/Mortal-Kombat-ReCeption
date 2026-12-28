#!/usr/bin/env python3
"""Nitara's blood spit, Kamas, missing combos and fatality from MK: Deadly Alliance, added to Deception's own Nitara.
usage: nitara_moves.py <mkda_nitara.ssf (with super_leg_slam, batgirl_escape)> <mkda vamp_f.ssf> <out.ssf>

  * Blood Spit: DA's script batgirl_spit_blood with her own anim; the ball of blood was engine code
    (DA 0x139410) = host native 52 op 0x80.
  * Kama: Midway gave her Baraka's knife style ("Dragon Teeth"); DA's two-Kama style replaces it (style_translate.py).
  * Leopard / Fu Jow Pai: the follow-ups Midway cut and style changes that pointed at other fighters' styles.
  * Fatality 1, the bite (DA engine routine 0x65190): op 0x81 (rs_nt_fatality, roster.inc.c).
"""
import os
import subprocess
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
import cyrax_moves as cy      # noqa: E402
import kunglao_moves as kl    # noqa: E402
import mavado_moves as mv     # noqa: E402
from jax_moves import SHARED_SEC               # noqa: E402
from quanchi_moves import after_hit, button    # noqa: E402
from cage_moves import patch                   # noqa: E402

F, ins = cy.F, cy.ins
HOST = 52
FUJOW, KAMA = 0x1C, 0x23               # style ids (<style>_data field 0); the Kamas keep the knives' one
SPRITES = (("NT_BALL", 5), ("NT_DROPS", 10))


def kama(fp, sp, tk, ak, lk, tmp):
    """DA's two-Kama style in the three sections of Midway's knives"""
    old = mko_write.Module(ces.top_chunks(open(fp, "rb").read())[tk][1])
    di = next(i + 1 for i, p in enumerate(old.procs) if old.name(p[0]) == "knives_data")
    ow = kl.proc_words(old, di)[1]
    s4c = lambda v: bytes(old.s4c[v - 1:]).split(b"\0")[0].decode()
    out, lab = os.path.join(tmp, "km"), os.path.join(tmp, "l.sec")
    subprocess.run([sys.executable, os.path.join(HERE, "style_translate.py"), sp, "9", "13", fp, str(tk), str(ak), "kama", out,
                    "--label", s4c(ow[3]), "--sec", s4c(ow[5]), "--anims-sec", s4c(ow[6]), "--label-width", str(style_label.width(sp, 8))],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, os.path.join(HERE, "style_label.py"), fp, str(lk), sp, "8", s4c(ow[3]), lab, "0"], check=True, stdout=subprocess.DEVNULL)
    m = mko_write.Module(open(out + ".mko", "rb").read())
    assert ow[0] == KAMA
    for way, name in enumerate(["knives_5", "knives_5", "knives_5_down", "knives_5", "knives_5"]):
        if not any(m.name(g[0]) == name for g in m.funcs):
            m.add_func(name, list(mko_write.function_words(old, kl.num(old, name))), 0)
        button(m, "kama", 5, way, name)
    return m, open(out + "_anims.sec", "rb").read(), open(lab, "rb").read()


def main(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    S, T = ces.top_chunks(src), ces.top_chunks(d)
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = T[ak][1]
    items = ces.nested_items(sec)[1]
    assert mka_convert.name(items[3][2]).startswith("PT_reptile_spit")
    sa = {mka_convert.name(b).lower()[:19].split(".")[0]: b for t, x, b in ces.nested_items(S[10][1])[1] if b[:3] == b"MKA"}
    free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0 and i < 35]
    rep = {}

    def anim(name, hold=0):
        b = mka_convert.retarget(sa[name])
        slot = free.pop(0)
        rep[slot] = hb.hold_to(mv.unloop(b, hb.KEY_SIZE), hold) if hold else b
        return 0x190 + slot

    w = ins(137, 0x101) + ins(14, 0x193, 3, F(0.1)) + ins(129, F(16.0)) + ins(162, 0x6622) + ins(HOST, 0x80) + ins(156)
    w += ins(131, F(0.33), F(30.0)) + ins(129, F(30.0)) + ins(12, 20, 20, 20, 20, 1, 0) + [0]
    n_s = m.add_func("batgirl_spit_blood", w, 0)
    w = list(mko_write.function_words(m, kl.num(m, "super_leg_slam")))
    kl.replace_func(m, "super_leg_slam", ins(162, 0x6620) + w)
    # the fatality
    ids = [anim("ft_vamp_jump"), anim("ft_vamp_combined"), anim("ft_vamp_jumpoff", 300), anim("ft_r_vamp_turn", 200),
           anim("r_chest3_skidonback", 900)]
    a = lambda s: 0x1B3 + s
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(4), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(HOST, 0x81, *ids) + [0]
    n_f = m.add_func("da_nitara_fatality", w, 0)
    cy.add_fatality(m, n_f, SHARED_SEC, [])
    # the styles
    ks, lm = kl.find(T, "leopard_1to1to1to2")
    fs, fm = kl.find(T, "fujowpai_1to1to1to3")
    ws = kl.find(T, "knives_1ato2a")[0]
    wa = next(i for i, s in enumerate(T) if i > ak and any(mka_convert.name(b).startswith("BK_stance") for t, x, b in (ces.nested_items(s[1]) or (0, []))[1] if b[:3] == b"MKA"))
    lk = next(i for i, s in enumerate(T) if s[1][:4] == b" CES" and b"TGA_STYLE_DRAGON" in s[1][:0x60])
    after_hit(lm, "leopard_1to1to1", ins(51, FUJOW) + ins(49, kl.num(fm, "fujowpai_entry_1")))                   # X,X,X,R,..
    after_hit(lm, "leopard_1to1to1to2", ins(46, 7, 1) + ins(2, kl.num(lm, "leopard_1_up")) + ins(25, 5) + ins(2, kl.num(lm, "leopard_1to1to2to4")))
    patch(lm, "leopard_1to1to2", (51, 0x4C), (51, FUJOW))                                                        # X,X,Y,R: its #1 is right
    with tempfile.TemporaryDirectory() as tmp:
        wm, wanims, wlab = kama(fp, sp, ws, wa, lk, tmp)
        for f, old in (("fujowpai_1to1to2", 1), ("fujowpai_1to1to1to3", 2)):
            patch(fm, f, (51, 0x28), (51, KAMA))
            patch(fm, f, (49, old), (49, kl.num(wm, "kama_entry_2")))
        # the weapon model, then everything else
        p0, p1 = os.path.join(tmp, "a.ssf"), os.path.join(tmp, "b.ssf")
        open(p0, "wb").write(d)
        subprocess.run([sys.executable, os.path.join(HERE, "add_weapon.py"), p0, sp, "2", p1], check=True)
        d2 = open(p1, "rb").read()
    it = ces.nested_items(S[2][1])[1]
    sh = add_special.sec_append(ces.top_chunks(d2)[2][1], [(2, n, mkda_tex.encode_mkd(mkda_tex.decode_mkda(it[i][2]))) for n, i in SPRITES])
    out = mkd_model.rebuild_ssf(d2, {2: sh, mk: m.build(), ak: mkd_model.rebuild_section(sec, rep), ks: lm.build(), fs: fm.build(),
                                     ws: wm.build(), wa: wanims, lk: wlab})
    open(outp, "wb").write(out)
    print("special = y %d forward back   ; batgirl_spit_blood" % n_s)
    print("da_nitara_fatality = #%d, anims %s; Kamas from DA (sections %d %d %d); wrote %s" % (n_f, " ".join("0x%x" % x for x in ids), ws, lk, wa, outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
