#!/usr/bin/env python3
"""Quan Chi's skull, Broadswords, missing combos and fatality from MK: Deadly Alliance, added to Deception's own Quan Chi.
usage: quanchi_moves.py <mkda_quanchi.ssf (with floor_kick)> <mkda quanchi.ssf> <out.ssf>

  * Skull Fireball: DA's script quanchi_zap with his own anims; the skull, its fire and the bite were engine code
    (DA 0x13B8A0..) = host native 52 op 0x40. r_quanchi_skull = the victim's script (roster.ini `reaction =`).
  * Broadswords: Midway gave him a single generic Broadsword; DA's two-sword style replaces it (style_translate.py).
  * Tang Soo Do / Escrima: the buttons and follow-ups Midway left out, Escrima's changes into the swords.
  * Fatality 1, the neck stretch (DA engine routine 0x67440): host native 52 op 0x41 (rs_qc_fatality, roster.inc.c).
"""
import os
import struct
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
from jax_moves import SHARED_SEC  # noqa: E402

F, ins = cy.F, cy.ins
HOST = 52
SWORDS = 0x45                          # style id (<style>_data field 0) of his third style
RX_SKULL = 0xD5
EFFECTS = (("QC_FLAME", 5), ("QC_SMOKE", 6), ("QC_BURST", 7))


def button(m, style, btn, way, func):
    """button table [1-4 (5 = extra)][0 neutral, 1 up, 2 down, 3 towards, 4 away] -> function"""
    di = next(i + 1 for i, p in enumerate(m.procs) if m.name(p[0]) == style + "_data")
    desc = kl.proc_words(m, di)[0]
    slots = [i for i, t in enumerate(desc[4:4 + desc[3]]) if t == 3]
    struct.pack_into("<I", m.data, 4 * (m.procs[di - 1][2] + slots[5 * (btn - 1) + way]), kl.num(m, func))


def after_hit(m, func, words, before=None):
    """insert follow-up checks behind the attack (n71), in front of the instruction `before` if it has one"""
    w, i, at = list(mko_write.function_words(m, kl.num(m, func))), 0, None
    while w[i]:
        n = 2 + (w[i + 1] & 0xFFFF)
        if w[i] == 71:
            at = i + n
        elif at is not None and before and w[i] == before[0] and w[i + 2:i + 2 + len(before) - 1] == list(before[1:]):
            at = i
            break
        i += n
    kl.replace_func(m, func, w[:at] + words + w[at:])


def swords(fp, sp, tk, ak, lk, tmp):
    """DA's two-sword style in Midway's three Broadsword sections"""
    old = mko_write.Module(ces.top_chunks(open(fp, "rb").read())[tk][1])
    di = next(i + 1 for i, p in enumerate(old.procs) if old.name(p[0]) == "broadsword_data")
    ow = kl.proc_words(old, di)[1]
    s4c = lambda v: bytes(old.s4c[v - 1:]).split(b"\0")[0].decode()
    out, lab = os.path.join(tmp, "db"), os.path.join(tmp, "l.sec")
    subprocess.run([sys.executable, os.path.join(HERE, "style_translate.py"), sp, "9", "13", fp, str(tk), str(ak), "doublebs", out,
                    "--label", s4c(ow[3]), "--sec", s4c(ow[5]), "--anims-sec", s4c(ow[6]), "--label-width", str(style_label.width(sp, 8))],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, os.path.join(HERE, "style_label.py"), fp, str(lk), sp, "8", s4c(ow[3]), lab, "0"], check=True, stdout=subprocess.DEVNULL)
    m = mko_write.Module(open(out + ".mko", "rb").read())
    assert kl.num(m, "doublebs_entry") == 1 and ow[0] == SWORDS
    for way, name in enumerate(["broadsword_5", "broadsword_5", "broadsword_5_down", "broadsword_5", "broadsword_5"]):
        if not any(m.name(g[0]) == name for g in m.funcs):
            m.add_func(name, list(mko_write.function_words(old, kl.num(old, name))), 0)
        button(m, "doublebs", 5, way, name)
    return m.build(), open(out + "_anims.sec", "rb").read(), open(lab, "rb").read()


def main(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    S, T = ces.top_chunks(src), ces.top_chunks(d)
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = T[ak][1]
    items = ces.nested_items(sec)[1]
    has = {mka_convert.name(b).lower()[:15]: 0x190 + i for i, (t, x, b) in enumerate(items) if b[:3] == b"MKA"}
    sa = {mka_convert.name(b).lower()[:19]: b for t, x, b in ces.nested_items(S[10][1])[1] if b[:3] == b"MKA"}
    free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0 and i < 35]
    rep = {}

    def anim(name, hold=0):
        b = mka_convert.retarget(sa[(name + ".mka")[:19]])
        slot = free.pop(0)
        rep[slot] = hb.hold_to(mv.unloop(b, hb.KEY_SIZE), hold) if hold else b
        return 0x190 + slot

    # Skull Fireball (DA quanchi_zap) and the victim's reaction (anim 600 = the attacker's slot 20)
    assert has["gn_r_sonicblast"] == 0x1A4
    skull = anim("skull_green")
    w = ins(137, 0x101) + ins(14, has["gn_skull_projec"], 3, F(0.1)) + ins(138, F(2.0)) + ins(156) + ins(HOST, 0x40, skull)
    w += ins(34, has["gn_skull_loop.m"], 0) + ins(156) + ins(34, has["gn_skull_loop.m"], 0) + ins(156)
    w += ins(197, 0x1208, 100) + ins(12, 20, 20, 20, 20, 1, 1) + [0]
    n_s = m.add_func("quanchi_zap", w, 0)
    w = ins(746) + ins(162, 0x6201) + ins(14, 600, 3, F(0.1)) + ins(138, F(0.75)) + ins(130, F(10.0)) + ins(13, 20, 20, 20, 20, 1, 0) + [0]
    n_r = m.add_func("r_quanchi_skull", w, 0)
    # the fatality
    ids = [anim("ft_quan_chi", 1500), anim("ft_quan_chi_react", 1500), anim("r_fbackhit1", 600)]
    a = lambda s: 0x1B3 + s
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(4), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(HOST, 0x41, *ids) + [0]
    n_f = m.add_func("da_quanchi_fatality", w, 0)
    cy.add_fatality(m, n_f, SHARED_SEC, [])
    # skull model and fire
    sh = cy.add_props(d, src, (("SKULL", 1),))
    it = ces.nested_items(S[2][1])[1]
    sh = add_special.sec_append(sh, [(2, n, mkda_tex.encode_mkd(mkda_tex.decode_mkda(it[i][2]))) for n, i in EFFECTS])
    # the styles
    ts, tm = kl.find(T, "tang_soo_do_2_towards")
    button(tm, "tang_soo_do", 4, 4, "tang_soo_do_2_towards")                     # ONE KNUCKLE FIST PUNCH
    es, em = kl.find(T, "escrima_4to4")
    button(em, "escrima", 1, 1, "escrima_1_away")                                # Midway's own attack moves to up + X
    button(em, "escrima", 1, 4, "escrima_2_up")                                  # LIGHTNING STRIKE
    button(em, "escrima", 4, 3, "escrima_2_towards")                             # STRAIGHT FIST
    after_hit(em, "escrima_2", ins(25, 5) + ins(2, kl.num(em, "escrima_4")))                         # Y,B(,B,R)
    after_hit(em, "escrima_3to1", ins(46, 7, 4) + ins(2, kl.num(em, "escrima_3to1to2up")), (25, 7))  # A,X,back+X
    for f in ("escrima_4to4", "escrima_entry4to4"):
        after_hit(em, f, ins(51, SWORDS) + ins(49, 1))                           # ..,R: into the swords
    bs = kl.find(T, "broadsword_1to1to3towards")[0]
    bsa = next(i for i, s in enumerate(T) if i > ak and any(mka_convert.name(b).startswith("BS_stance") for t, x, b in ces.nested_items(s[1])[1] if b[:3] == b"MKA"))
    lk = next(i for i, s in enumerate(T) if s[1][:4] == b" CES" and b"TGA_STYLE_BROADSWORD" in s[1][:0x60])
    with tempfile.TemporaryDirectory() as tmp:
        bmod, banims, blab = swords(fp, sp, bs, bsa, lk, tmp)
    out = mkd_model.rebuild_ssf(d, {2: sh, mk: m.build(), ak: mkd_model.rebuild_section(sec, rep), ts: tm.build(), es: em.build(),
                                    bs: bmod, bsa: banims, lk: blab})
    open(outp, "wb").write(out)
    print("special = x %d down back id=0x1208   ; quanchi_zap (skull anim 0x%x)" % (n_s, skull))
    print("reaction = 0x%x %d 0 2 0x12   ; r_quanchi_skull" % (RX_SKULL, n_r))
    print("da_quanchi_fatality = #%d, anims %s; Broadswords from DA (sections %d %d %d); wrote %s" % (n_f, " ".join("0x%x" % x for x in ids), bs, lk, bsa, outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
