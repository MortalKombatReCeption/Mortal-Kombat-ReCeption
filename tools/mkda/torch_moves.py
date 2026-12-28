#!/usr/bin/env python3
"""The fireball and charge punch Mokap and Blaze share in MK: Deadly Alliance, rebuilt for Deception.
usage: torch_moves.py <fighter.ssf> <mkda mokap.ssf | torch.ssf> <out.ssf> <sound base>

DA starts torch_zap / torch_propell from the shared script module misc_anims_list (input tables, kind
0x4000000). Deception's copy of that module still has Midway's translation of both without the engine
parts; the scripts here are those plus host native 50 (rs_nat_da_fire, roster.inc.c): op 0 throws the
fireball, op 1 tests the charge,
op 2 (Blaze, at the start of a round) sets him on fire. Textures FB_FLAME / FB_GLOW = weapon chunk items 13 / 14 (add_prop.py
--mkda-tex). Sounds: the DA bank's event 0 = the throw.
Prints the function numbers for the recipe.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mka_convert    # noqa: E402
import mkd_model      # noqa: E402
import add_special    # noqa: E402
import cyrax_moves as cy   # noqa: E402
import kano_moves as ka    # noqa: E402

F, ins = cy.F, cy.ins
FIRE = 50                                  # host native _da_fire(op)


def main(fp, sp, outp, base):
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = ces.top_chunks(d)[ak][1]
    items = ces.nested_items(sec)[1]
    sa = {}
    for kd, c in ces.top_chunks(src):
        if c[:4] == b" CES":
            for t, x, b in ces.nested_items(c)[1]:
                if b[:3] == b"MKA":
                    sa.setdefault(mka_convert.name(b).lower(), b)
    have = {mka_convert.name(b).lower(): i for i, (t, x, b) in enumerate(items) if b[:3] == b"MKA"}
    free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0]
    rep = {}

    def anim(n):
        slot = have[n] if n in have else free.pop(0)
        rep[slot] = mka_convert.retarget(sa[n])
        print("  anim %s -> slot %d (0x%x)" % (n, slot, 0x190 + slot))
        return 0x190 + slot

    zap, charge = anim("pt_shockwave.mka"), anim("pt_groundzap_1.mka")
    w = ins(300, 0) + ins(137, 0x101) + ins(14, zap, 3, F(0.1)) + ins(138, F(1.0)) + ins(162, int(base, 0))
    w += ins(129, F(16.0)) + ins(FIRE, 0) + ins(130, F(10.0)) + ins(197, 0x1215, 0x3C)
    n_z = m.add_func("torch_zap", w + ins(12, 15, 15, 15, 15, 1, 0) + [0], 0)
    w = ins(300, 0) + ins(137, 0x100) + ins(169, 0xB) + ins(14, charge, 3, F(0.1)) + ins(138, F(0.75))
    w += ins(137, 0x513) + ins(129, F(5.0)) + ins(162, 0xDB3) + ins(159, F(-0.2), 7, F(0.9), 10) + ins(129, F(8.0))
    w += ins(FIRE, 1) + ins(129, F(25.0)) + ins(130, F(10.0)) + ins(197, 0x1216, 0x3C)
    n_c = m.add_func("torch_propell", w + ins(12, 10, 10, 10, 25, 1, 0) + [0], 0)
    if os.path.basename(sp) == "torch.ssf":            # Blaze only: his flames (sprite BL_FLAME)
        ka.hook_startup(m, "blaze_flames", ins(FIRE, 2), first=True)
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, {mk: m.build(), ak: mkd_model.rebuild_section(sec, rep)}))
    print("special = x %d back forward window=30   ; torch_zap" % n_z)
    print("special = a %d down forward             ; torch_propell" % n_c)


if __name__ == "__main__":
    if len(sys.argv) < 5:
        raise SystemExit(__doc__)
    main(*sys.argv[1:5])
