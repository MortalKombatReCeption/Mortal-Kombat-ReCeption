#!/usr/bin/env python3
"""Sonya's kiss, effects, missing combos and fatality from MK: Deadly Alliance, added to Deception's own Sonya.
usage: sonya_moves.py <mkda_sonya.ssf (with sonya_liu_kang_kick)> <mkda sonya.ssf> <out.ssf>

  * Kiss of Death: DA's script sonya_kiss with her own anim; the dust and the projectile were engine code
    (DA 0x887F0 / 0x13E920) = host native 52 op 0x60. The victim's reaction is still in Deception (row 0xD2).
  * Fly Kick: the puffs behind her foot (DA n135 0x15) = op 0x61.
  * Kenpo / Tae Kwon Do: style changes that pointed at other fighters' styles; Kali Sticks: B and its combos.
  * Fatality 1, the poison kiss (DA engine routine 0x62A00): op 0x62 (rs_sn_fatality, roster.inc.c).
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf"), os.path.join(HERE, "..", "gc")]
import ces            # noqa: E402
import mka_convert    # noqa: E402
import mkda_rw        # noqa: E402
import mkda_tex       # noqa: E402
import mkd_model      # noqa: E402
import mko_write      # noqa: E402
import add_prop       # noqa: E402
import add_special    # noqa: E402
import gc_tex         # noqa: E402
import reactions      # noqa: E402
import cyrax_moves as cy      # noqa: E402
import kunglao_moves as kl    # noqa: E402
import mavado_moves as mv     # noqa: E402
from jax_moves import SHARED_SEC               # noqa: E402
from quanchi_moves import after_hit, button    # noqa: E402
from cage_moves import after, patch, steps     # noqa: E402

F, ins = cy.F, cy.ins
HOST = 52
TAEKWONDO, KALI = 0x2E, 0x48           # style ids (<style>_data field 0)
SPRITES = (("SN_DUST", 5), ("SN_HEART", 6), ("SN_VOMIT", 18), ("SN_CHUNK", 20))


def puddle(tex, weapon):
    """a flat square for the floor (DA drew it as a decal), 0.9 m"""
    g = mkda_rw.parse_clump(weapon)["geos"][0]
    h = 0.45
    g.pos = [(-h, 0.0, -h), (h, 0.0, -h), (-h, 0.0, h), (h, 0.0, h)] * 2
    g.nrm = [(0.0, 1.0, 0.0)] * 8
    g.uv = [[(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)] * 2]
    g.mats = [{"tex": tex, "raw": None}]
    g.meshes = [(0, [0, 1, 2, 3]), (0, [4, 6, 5, 7])]
    return mkd_model.build_static_item(add_prop.static_template(), g, log=lambda *a: None)[0]


def props(sh, it, puff):
    items = add_special.sec_items(sh)
    n3 = sum(1 for t, n, b in items if t == 3)
    mod = bytearray(puddle("sn_puddle", it[2][2]))
    struct.pack_into("<2I", mod, 0, n3, n3)
    tx = mkda_tex.decode_mkda(it[19][2])
    tmpl = next(b for t, n, b in items if t == 3)
    new = [(4, "SN_PUDDLE", bytes(mod)), (3, "SN_PUDDLE_000", mkda_tex.encode_mkd(tx, gc_tex.xbox_header("sn_puddle", tx["w"], tx["h"], tmpl)))]
    new += [(2, n, mkda_tex.encode_mkd(mkda_tex.decode_mkda(b))) for n, b in [(n, it[i][2]) for n, i in SPRITES] + [("SN_PUFF", puff)]]
    return add_special.sec_append(sh, new)


def without_links(m, func, rx):
    """an attack without its follow-ups, with another hit reaction"""
    w, out = list(mko_write.function_words(m, kl.num(m, func))), []
    for i, n in steps(w):
        if w[i] in (25, 46, 2):
            continue
        out += w[i:i + n - 1] + [rx] if w[i] == 71 else w[i:i + n]
    return out + [0]


def main(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    S, T = ces.top_chunks(src), ces.top_chunks(d)
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = T[ak][1]
    items = ces.nested_items(sec)[1]
    sa = {mka_convert.name(b).lower()[:19].split(".")[0]: b for t, x, b in ces.nested_items(S[10][1])[1] if b[:3] == b"MKA"}
    free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0 and i < 35]
    rep = {}

    def anim(name):
        slot = free.pop(0)
        rep[slot] = mka_convert.retarget(sa[name])
        return 0x190 + slot

    assert mka_convert.name(items[1][2]).lower().startswith("ss_sonyakiss")
    assert mka_convert.name(items[20][2]).lower().startswith("ss_r_sonyakiss")         # the victim's anim 600
    w = ins(137, 0x10D) + ins(14, 0x191, 3, F(0.1)) + ins(138, F(0.8)) + ins(129, F(10.0)) + ins(162, 0x650A)
    w += ins(HOST, 0x60) + ins(197, 0x1207, 0xB4) + ins(129, F(14.0)) + ins(162, 0x650B) + ins(131, F(0.1), F(15.0))
    w += ins(130, F(10.0)) + ins(12, 10, 10, 10, 10, 0, 0) + [0]
    n_k = m.add_func("sonya_kiss", w, 0)
    after(m, "sonya_liu_kang_kick", (162, 0x6500), ins(HOST, 0x61))
    # the fatality
    ids = [anim(n) for n in ("ft_sonya_blowkiss", "ft_sonya_loop", "ft_sonya_stomp", "ft_r_sonya_choke", "ft_r_sonya_loop", "ft_r_sonya_stomp", "ft_r_sonya_twitch")]
    a = lambda s: 0x1B3 + s
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(4), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(HOST, 0x62, *ids) + [0]
    n_f = m.add_func("da_sonya_fatality", w, 0)
    cy.add_fatality(m, n_f, SHARED_SEC, [])
    ga = ces.nested_items(ces.top_chunks(open(os.path.join(os.path.dirname(os.path.abspath(sp)), "gameart.ssf"), "rb").read())[0][1])[1]
    sh = props(T[2][1], ces.nested_items(S[2][1])[1], ga[0x7B][2])
    # the styles
    ks, km = kl.find(T, "kenpo_1to1to4")
    ts, tm = kl.find(T, "taekwondo_4to3ato3a")
    cs, cm = kl.find(T, "kali_2to4to3away")
    patch(km, "kenpo_1to1", (51, 0x23), (51, TAEKWONDO))                                            # X,X,R(,B,R)
    patch(km, "kenpo_1to1", (49, 1), (49, kl.num(tm, "taekwondo_entry_4away")))
    patch(tm, "taekwondo_1to1", (51, 0x24), (51, KALI))                                             # X,X,R
    after_hit(tm, "taekwondo_1to1", ins(46, 6, 2) + ins(2, kl.num(tm, "taekwondo_1to1to2away")), (46, 4, 4))     # X,X,down+A
    into = ins(51, KALI) + ins(49, kl.num(cm, "kali_entry_3away"))
    after_hit(tm, "taekwondo_4awayto4", into, (130, F(4.0)))                                        # ..,B,R
    after_hit(tm, "taekwondo_4_away", into, (130, F(5.0)))                                          # back+B,R
    attr = lambda f: cm.funcs[kl.num(cm, f) - 1][2]
    cm.add_func("kali_da_4to2to4", without_links(cm, "kali_2to4", reactions.rx(0x2A)), attr("kali_2to4"))
    cm.add_func("kali_da_4to2", without_links(cm, "kali_2", reactions.rx(0x5B)), attr("kali_2"))
    cm.add_func("kali_da_4", without_links(cm, "kali_2to4", reactions.rx(0x2A)), attr("kali_2to4"))
    after_hit(cm, "kali_da_4", ins(25, 4) + ins(2, kl.num(cm, "kali_da_4to2")))                     # B,Y,...
    after_hit(cm, "kali_da_4to2", ins(46, 6, 4) + ins(2, kl.num(cm, "kali_2to4to3away")) + ins(25, 5) + ins(2, kl.num(cm, "kali_da_4to2to4")))
    button(cm, "kali", 4, 0, "kali_da_4")                                                           # WRIST SNAP STRIKE
    button(cm, "kali", 4, 4, "kali_3_up")                                                           # CIRCULAR POWER STRIKE
    button(cm, "kali", 4, 1, "kali_4_away")                                                         # Midway's kicks: up + B, forward + B
    out = mkd_model.rebuild_ssf(d, {2: sh, mk: m.build(), ak: mkd_model.rebuild_section(sec, rep), ks: km.build(), ts: tm.build(), cs: cm.build()})
    open(outp, "wb").write(out)
    print("special = x %d down back id=0x1207   ; sonya_kiss" % n_k)
    print("da_sonya_fatality = #%d, anims %s; wrote %s" % (n_f, " ".join("0x%x" % x for x in ids), outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
