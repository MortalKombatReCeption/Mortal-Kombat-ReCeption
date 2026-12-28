#!/usr/bin/env python3
"""Johnny Cage's forceball, effects, missing combos and fatality from MK: Deadly Alliance, added to Deception's own Cage.
usage: cage_moves.py <mkda_cage.ssf (with shadow_kick, cage_splits_uppercut)> <mkda cage.ssf> <out.ssf>

  * Forceball: DA's script cage_zap with his own anim; the ball was engine code (DA 0x13A540..) = host native 52 op 0x50.
  * Shadow Kick / Splits Uppercut: the green trails (DA n135 0xF / 0x10) = ops 0x51 / 0x52.
  * Karate / Jeet Kune Do / Nunchaku: follow-ups and style changes that were cut or point at other fighters' styles.
  * Fatality 1, the face punch (DA engine routine 0x657A0): op 0x53 (rs_cg_fatality, roster.inc.c).
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mka_convert    # noqa: E402
import mkda_rw        # noqa: E402
import mkda_tex       # noqa: E402
import mkd_model      # noqa: E402
import mko_write      # noqa: E402
import add_prop       # noqa: E402
import add_special    # noqa: E402
import cyrax_moves as cy      # noqa: E402
import kunglao_moves as kl    # noqa: E402
import mavado_moves as mv     # noqa: E402
from jax_moves import SHARED_SEC       # noqa: E402
from quanchi_moves import after_hit    # noqa: E402

F, ins = cy.F, cy.ins
HOST = 52
JEET, NUNCHAKU = 0x35, 0x49            # style ids (<style>_data field 0)


def steps(w):
    i = 0
    while w[i]:
        yield i, 2 + (w[i + 1] & 0xFFFF)
        i += 2 + (w[i + 1] & 0xFFFF)


def after(m, func, want, words):
    """insert words behind the instruction `want` = (native, args...)"""
    w = list(mko_write.function_words(m, kl.num(m, func)))
    at = next(i + n for i, n in steps(w) if w[i] == want[0] and w[i + 2:i + 1 + len(want)] == list(want[1:]))
    kl.replace_func(m, func, w[:at] + words + w[at:])


def patch(m, func, old, new):
    w = list(mko_write.function_words(m, kl.num(m, func)))
    at = [i for i, n in steps(w) if w[i] == old[0] and w[i + 2:i + 1 + len(old)] == list(old[1:])]
    assert len(at) == 1, (func, old, at)
    w[at[0] + 2:at[0] + 1 + len(old)] = list(new[1:])
    kl.replace_func(m, func, w)


def props(sh, it):
    """the torn-off face: on the victim's head, then on his arm; the sprites"""
    n3 = sum(1 for t, n, b in add_special.sec_items(sh) if t == 3)
    tmpl = add_prop.static_template()
    models, texs = [], []
    for k, (name, i) in enumerate((("MEATMASK", 6), ("MEATGLOVE", 7))):
        g = mkda_rw.parse_clump(it[i][2])["geos"][0]
        tn = g.mats[0]["tex"]
        texs.append((3, tn.upper(), next(b for t, x, b in it if mkda_tex.is_texture(b) and ces.name_of(b) == tn)))
        mod = bytearray(mkd_model.build_static_item(tmpl, g, log=lambda *a: None)[0])
        struct.pack_into("<2I", mod, 0, n3 + k, n3 + k)
        models.append((4, name, bytes(mod)))
    texs += [(2, "CG_STAR", it[20][2]), (2, "CG_GLOW", it[21][2])]
    return add_special.sec_append(sh, models + [(t, n, mkda_tex.encode_mkd(mkda_tex.decode_mkda(b))) for t, n, b in texs])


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

    def anim(name, hold=0):
        b = mka_convert.retarget(sa[name])
        slot = free.pop(0)
        rep[slot] = hb.hold_to(mv.unloop(b, hb.KEY_SIZE), hold) if hold else b
        return 0x190 + slot

    assert mka_convert.name(items[2][2]).lower().startswith("pt_thunderwave")
    w = ins(137, 0x101) + ins(14, 0x192, 3, F(0.1)) + ins(129, F(10.0)) + ins(162, 0x6401) + ins(129, F(17.0)) + ins(162, 0x6420)
    w += ins(HOST, 0x50) + ins(129, F(23.0)) + ins(131, F(0.5), F(30.0)) + ins(197, 0x120A, 20) + ins(12, 20, 20, 20, 30, 1, 1) + [0]
    n_z = m.add_func("cage_zap", w, 0)
    after(m, "shadow_kick", (30, 0x191), ins(HOST, 0x51))
    after(m, "cage_splits_uppercut", (136, 0x302), ins(HOST, 0x52))
    # the fatality
    ids = [anim("ft_cage_punch"), anim("ft_cage_facepunch"), anim("ft_cage_pull"), anim("ft_r_cage_stomach", 1200), anim("r_bdizzyfall4", 600)]
    a = lambda s: 0x1B3 + s
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(4), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(HOST, 0x53, *ids) + [0]
    n_f = m.add_func("da_cage_fatality", w, 0)
    cy.add_fatality(m, n_f, SHARED_SEC, [])
    sh = props(T[2][1], ces.nested_items(S[2][1])[1])
    # the styles
    ks, km = kl.find(T, "karate_1to1to1away")
    js, jm = kl.find(T, "jeet_2to2to3to3")
    ns, nm = kl.find(T, "nunchaku_1to1to3to4")
    after_hit(km, "karate_1to1", ins(51, JEET) + ins(49, kl.num(jm, "jeet_entry_1_away")))          # X,X,R
    patch(jm, "jeet_entry_1_away", (71, 0x29), (71, 0x24))                                          # an anim the pack doesn't have
    after_hit(jm, "jeet_2", ins(25, 4) + ins(2, kl.num(jm, "jeet_2to2")), (46, 7, 4))               # Y,Y,...
    patch(jm, "jeet_2to2to3to3", (51, 0x26), (51, NUNCHAKU))                                        # Y,Y,A,A,R
    patch(jm, "jeet_2to2to3to3", (49, 8), (49, kl.num(nm, "nunchaku_entry_2_away")))
    f3 = kl.num(nm, "nunchaku_1to1to3")
    w = list(mko_write.function_words(nm, f3))
    cut = next(i for i, n in steps(w) if w[i] == 25)
    cut2 = cut + 3 + 3                                                                              # n25(5), n2(1to1to3to4)
    assert w[cut + 3] == 2
    f33 = nm.add_func("nunchaku_1to1to3to3", w[:cut] + w[cut2:], nm.funcs[f3 - 1][2])
    after_hit(nm, "nunchaku_1to1to3", ins(25, 6) + ins(2, f33), (25, 5))                            # X,X,A,A
    out = mkd_model.rebuild_ssf(d, {2: sh, mk: m.build(), ak: mkd_model.rebuild_section(sec, rep), ks: km.build(), js: jm.build(), ns: nm.build()})
    open(outp, "wb").write(out)
    print("special = x %d down back id=0x120a   ; cage_zap" % n_z)
    print("da_cage_fatality = #%d, anims %s; wrote %s" % (n_f, " ".join("0x%x" % x for x in ids), outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
