#!/usr/bin/env python3
"""Kitana's Fan Lift, fan throw, style-change combos and fatality from MK: Deadly Alliance, added to Deception's own Kitana.
usage: kitana_moves.py <mkda_kitana.ssf (with pretty_kitana_kick)> <mkda kitana.ssf> <out.ssf>   (gameart.ssf next to kitana.ssf)

  * Fan Lift: DA's script kitana_fan_lift with her own anims; the wind rings (0x8A240) and the hit (0x52960) were
    engine code = host native 52 op 0xB0. r_kitana_lift = the victim's script (DA 0x11A6C0; roster.ini `reaction =`).
  * Fan throw: DA's Steel Fan attack steelfan_throw (engine routine 0x13EDF0) = host native 52 op 0xB2. Nothing in
    Deception starts it any more, so it is a special move here.
  * Ba Gua into Steel Fan: Midway's style changes asked for another fighter's style id.
  * Fatality (Kiss of Death): DA's engine routine 0x676E0 = host native 52 op 0xB1 (rs_kt_fatality, roster.inc.c).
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
import add_prop       # noqa: E402
import add_special    # noqa: E402
import cyrax_moves as cy      # noqa: E402
import kano_moves as ka       # noqa: E402
import kunglao_moves as kl    # noqa: E402
import mavado_moves as mv     # noqa: E402
from jax_moves import SHARED_SEC       # noqa: E402
from quanchi_moves import after_hit    # noqa: E402
from sonya_moves import patch          # noqa: E402

F, ins = cy.F, cy.ins
HOST = 52
STEELFAN = 0x21                        # style id (steelfan_data field 0)
FLOAT = 600                            # GN_float_loop: the attacker's main slot 20, as seen from the victim


def props(sh, it, ga):
    """the wind ring, the flying fan, two sheets of flesh"""
    n3 = sum(1 for t, n, b in add_special.sec_items(sh) if t == 3)
    tex = {ces.name_of(b): b for t, x, b in it if mkda_tex.is_texture(b)}
    tmpl, models, names = add_prop.static_template(), [], []
    for name, i in (("KT_RING", 3), ("KT_FAN", 1)):
        g = mkda_rw.parse_clump(it[i][2])["geos"][0]
        tn = g.mats[0]["tex"]
        if tn not in names:
            names.append(tn)
        mod = bytearray(mkd_model.build_static_item(tmpl, g, log=lambda *a: None)[0])
        k = n3 + names.index(tn)
        struct.pack_into("<2I", mod, 0, k, k)
        mod, glow = mkd_model.copy_translucent(bytes(mod), it[i][2])     # see-through: drawn after the solid things
        print(name, 'see-through' if glow else 'solid')
        models.append((4, name, mod))
    enc = lambda b: mkda_tex.encode_mkd(mkda_tex.decode_mkda(b))
    return add_special.sec_append(sh, models + [(3, ("KT_" + n).upper(), enc(tex[n])) for n in names] +
                                  [(2, "KT_GORE1", enc(ga[0x6F][2])), (2, "KT_GORE2", enc(ga[0x70][2]))])


def main(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    gp = os.path.join(os.path.dirname(os.path.abspath(sp)), "gameart.ssf")
    S, T = ces.top_chunks(src), ces.top_chunks(d)
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = T[ak][1]
    items = ces.nested_items(sec)[1]
    for slot, n in ((0, "FN_attack_22_in"), (1, "FN_attack_22_loop"), (2, "FN_attack_22_out"), (3, "FN_attack_23")):
        assert mka_convert.name(items[slot][2]).startswith(n), (slot, mka_convert.name(items[slot][2]))
    sa = {mka_convert.name(b).lower()[:19].split(".")[0]: b for t, x, b in ces.nested_items(S[10][1])[1] if b[:3] == b"MKA"}
    free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0 and i < 35]
    rep = {}

    def anim(name, hold=0):
        slot = free.pop(0)
        z = mka_convert.retarget(sa[name])
        rep[slot] = hb.hold_to(mv.unloop(z, hb.KEY_SIZE), hold) if hold else z
        return 0x190 + slot

    # Fan Lift (kitana_fan_lift)
    w = ins(137, 0x10D) + ins(14, 0x190, 3, F(0.1)) + ins(156) + ins(14, 0x191, 0, F(0.1)) + ins(HOST, 0xB0, 0x192)
    w += ins(136, 0x4206) + ins(137, 0) + ins(14, 0x192, 3, F(0.1)) + ins(130, F(8.0)) + ins(12, 20, 20, 20, 20, 1, 0) + [0]
    n_l = m.add_func("kitana_fan_lift", w, 0)
    w = ins(747) + ins(154) + ins(136, 0x4206) + ins(HOST, 0xB3, 0) + ins(14, FLOAT, 0, F(0.1)) + ins(1164) + ins(159, F(0.1), 8, F(0.85), 8) + ins(HOST, 0xB3, 30)
    w += ins(159, F(-0.03), 100, F(0.95), 10) + ins(HOST, 0xB3, 120) + ins(130, F(10.0)) + ins(13, 15, 15, 15, 15, 1, 0) + [0]
    n_r = m.add_func("r_kitana_lift", w, 0)
    # fan throw (steelfan_throw)
    w = ins(137, 0x10D) + ins(14, 0x193, 3, F(0.1)) + ins(129, F(18.0)) + ins(162, 0x6901) + ins(HOST, 0xB2) + ins(130, F(20.0))
    w += ins(12, 20, 20, 20, 20, 1, 0) + [0]
    n_t = m.add_func("kitana_fan_throw", w, 0)
    # the fatality
    ids = [anim("ft_kitana"), anim("ft_kitana_loop"), anim("ft_r_kitana", 1400)]
    a = lambda s: 0x1B3 + s
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(4), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(HOST, 0xB1, *ids) + [0]
    n_f = m.add_func("da_kitana_fatality", w, 0)
    cy.add_fatality(m, n_f, SHARED_SEC, [])
    # Ba Gua: X,A,R  Y,Y,R  X,A,forward+A,R into Steel Fan
    bs, bm = kl.find(T, "bagua_1to3to3towards")
    fm = kl.find(T, "fan_1to1")[1]
    e = kl.num(fm, "steelfan_entry_2away")
    for f, old in (("bagua_1to3", 2), ("bagua_2to2", 1)):
        patch(bm, f, (51, 0x25), (51, STEELFAN))
        if old != e:
            patch(bm, f, (49, old), (49, e))
    after_hit(bm, "bagua_1to3to3towards", ins(51, STEELFAN) + ins(49, e))
    ga = ces.nested_items(ces.top_chunks(open(gp, "rb").read())[0][1])[1]
    d1 = mkd_model.rebuild_ssf(d, {2: ka.organs(d, gp)})                # ORGAN1..3
    sh = props(ces.top_chunks(d1)[2][1], ces.nested_items(S[2][1])[1], ga)
    out = mkd_model.rebuild_ssf(d, {2: sh, mk: m.build(), ak: mkd_model.rebuild_section(sec, rep), bs: bm.build()})
    open(outp, "wb").write(out)
    tot = sum(len(c) for k, c in ces.top_chunks(out) if c[:4] != b" CES")
    print("functions: fan lift #%d, victim #%d (reaction = 0xC4 %d 0 1 0x12), fan throw #%d, fatality #%d, anims %s" %
          (n_l, n_r, n_r, n_t, n_f, " ".join("0x%x" % x for x in ids)))
    print("scripts 0x%x bytes; wrote %s" % (tot, outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
