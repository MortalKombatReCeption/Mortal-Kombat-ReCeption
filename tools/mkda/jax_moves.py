#!/usr/bin/env python3
"""Jax's special moves, missing combos and fatality from MK: Deadly Alliance, added to Deception's own Jax.
usage: jax_moves.py <mkd mkda_jax[_alt].ssf> <mkda jax.ssf> <out.ssf>   (misc_anims_list.ssf + gameart.ssf next to jax.ssf)

  * Machine Gun (DA engine routine 0xEB5D0): new script jax_machine_gun with the anims Midway left in his file; the gun
    (WEAPON2, unused in Deception), its fire and its hits = host native 52 ops 0x70-0x73, the victim = DA's two scripts.
  * Ground Pound: the glow around his fist and the shock wave (DA n133) = ops 0x74 / 0x75; sounds for both old specials.
  * Muay Thai / Judo: the style changes Midway cut or aimed at another fighter's style; Tonfa: two attacks without a button.
  * Fatality 1, the head stomp (DA 0x5D130): the whole fight is one 2-fighter anim (FT_jax), it goes into a free slot of
    his main anims, so the pack keeps its sections. The record names Scorpion's spine rip section from the shared
    fatalityanims.ssf for the start poses. Runs in native 52 op 0x20 (rs_jx_fatality, roster.inc.c).
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mka_convert    # noqa: E402
import mkd_model      # noqa: E402
import add_special    # noqa: E402
import cyrax_moves as cy      # noqa: E402
import kano_moves as ka       # noqa: E402
import mavado_moves as mv     # noqa: E402

F, ins = cy.F, cy.ins
FAT = 52                                   # host native; op 0x20 = Jax
SHARED_SEC = "fat_anims_spinerip.sec"
JUDO, TONFA = 0x6, 0x4                     # style ids (<style>_data field 0)
SND = 0x6000                               # his DA sounds (mkda_sounds.py): + event of c_jax


def specials(m, sp):
    import mko_write
    import reactions
    from kunglao_moves import num, replace_func
    disc = os.path.join(HERE, "..", "..", "orig", "mkd", "art", "misc_anims_list.ssf")
    rx = reactions.translate(os.path.join(os.path.dirname(os.path.abspath(sp)), "misc_anims_list.ssf"), disc,
                             ("r_machine_gun_close", "r_machine_gun_far"))
    w = ins(137, 0x100) + ins(162, SND + 0x18) + ins(14, 0x190, 3, F(0.1)) + ins(138, F(2.0)) + ins(129, F(13.0)) + ins(137, 0x101)
    w += ins(129, F(16.0)) + ins(FAT, 0x71) + ins(14, 0x191, 0, F(0.1)) + ins(FAT, 0x72) + ins(137, 0)
    w += ins(14, 0x192, 3, F(0.1)) + ins(162, SND + 2) + ins(129, F(22.0)) + ins(FAT, 0x73) + ins(12, 15, 15, 15, 15, 1, 0) + [0]
    g = m.add_func("jax_machine_gun", w, 0)
    r = [m.add_func(n, rx[n], 0) for n in rx]
    # Ground Pound: DA's order and anim speed, effects, sound
    f = list(mko_write.function_words(m, num(m, "mkda_jax_ground_pound")))
    out, i = [], 0
    while f[i]:
        n = 2 + (f[i + 1] & 0xFFFF)
        x = f[i:i + n]
        if x[0] == 30:
            x[5] = F(0.7)
        if x[0] == 136 and x[2] == 0x3202:
            out += ins(FAT, 0x74)
        if x[0] == 211:
            x = ins(162, SND + 3) + x + ins(FAT, 0x75)
        out += x
        i += n
    replace_func(m, "mkda_jax_ground_pound", out + [0])
    # Piston Punch: a sound for each swing, at DA's places
    f = list(mko_write.function_words(m, num(m, "mkda_jax_piston_punch")))
    out, i, swing = [], 0, 0
    while f[i]:
        n = 2 + (f[i + 1] & 0xFFFF)
        x = f[i:i + n]
        if x[0] == 129 and x[2] == F(19.0):
            out += ins(162, SND + 2)
            swing += 1
        out += x
        if (x[0] == 138 and not swing) or (x[0] == 239 and x[2] == F(29.0)) or (x[0] == 129 and x[2] == F(20.0)):
            out += ins(162, SND)
            swing += 1
        i += n
    assert swing == 4, swing
    replace_func(m, "mkda_jax_piston_punch", out + [0])
    ka.hook_startup(m, "jax_gun_start", ins(FAT, 0x70), first=True)
    print("special = b %d back forward   ; jax_machine_gun" % g)
    print("reaction = 0xD7 %d 3 0 0x12 ; r_machine_gun_close\nreaction = 0xC2 %d 3 0 0x12 ; r_machine_gun_far" % tuple(r))


def styles(T):
    from kunglao_moves import find, num
    from quanchi_moves import after_hit, button
    from cage_moves import patch
    ms, mm = find(T, "muaythai_2to2")
    js, jm = find(T, "judo_4to4")
    cs, cm = find(T, "j_tonfa_4to4")
    after_hit(mm, "muaythai_2to2", ins(51, JUDO) + ins(49, num(jm, "judo_entry_4")), (46, 6, 1))    # Y,Y,R,...
    patch(jm, "judo_4to4", (51, 0x1E), (51, TONFA))                                                # B,B,R,...
    patch(jm, "judo_4to4", (49, 1), (49, num(cm, "j_tonfa_entry_4neutral")))
    button(cm, "j_tonfa", 1, 3, "j_tonfa_1_up")                                                    # DOUBLE STRIKE
    button(cm, "j_tonfa", 3, 3, "j_tonfa_3_away")                                                  # DASHING STRIKE
    return {ms: mm.build(), js: jm.build(), cs: cm.build()}


def main(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = ces.top_chunks(d)[ak][1]
    sa = {mka_convert.name(b).lower(): b for t, x, b in ces.nested_items(ces.top_chunks(src)[10][1])[1] if b[:3] == b"MKA"}
    slot = next(i for i, (t, x, b) in enumerate(ces.nested_items(sec)[1][:-1]) if len(b) == 0)
    assert slot < 35                       # 0x1B3.. = the fatality section's anims
    specials(m, sp)
    both = hb.hold_to(mv.unloop(mka_convert.retarget(sa["ft_jax.mka"]), hb.KEY_SIZE), 1700)
    a = lambda s: 0x1B3 + s
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(4), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(FAT, 0x20, 0x190 + slot) + [0]
    f = m.add_func("da_jax_fatality", w, 0)
    cy.add_fatality(m, f, SHARED_SEC, [])
    sh = ka.organs(d, os.path.join(os.path.dirname(os.path.abspath(sp)), "gameart.ssf"))
    rep = styles(ces.top_chunks(d))
    rep.update({2: sh, mk: m.build(), ak: mkd_model.rebuild_section(sec, {slot: both})})
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, rep))
    print("da_jax_fatality = #%d, FT_jax = anim 0x%x (%d bytes); wrote %s" % (f, 0x190 + slot, len(both), outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
