#!/usr/bin/env python3
"""Shang Tsung's MKDA moves for the built-in (Midway) Shang Tsung.
usage: shang_moves.py <mkda_shang.ssf> <mkda shangtsung.ssf> <out.ssf>

  * Straight Fire, 3D Fire far / close, Soul Steal: DA's scripts with his own anims; the fireballs and the stolen
    soul were engine code = host native 52 ops 0x90..0x94. r_shang_soul = the victim's script (roster.ini `reaction =`).
  * Crane: DA's second style replaces Midway's Mantis (style_translate.py).
  * Straight Sword: DA's third style, which Midway left out: three new sections at the end (roster.ini `extra =`).
  * Fatality: DA's engine routine 0x64230 = host native 52 op 0x95 (rs_sh_fatality, roster.inc.c).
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
from jax_moves import SHARED_SEC               # noqa: E402
from quanchi_moves import after_hit, button    # noqa: E402
from cage_moves import patch                   # noqa: E402

F, ins = cy.F, cy.ins
HOST = 52
CRANE, SWORD = 0x4F, 0x45              # style ids (<style>_data field 0): Crane keeps the Mantis' one
RX_SOUL = 0xC3
SPRITES = (("SH_GLOW", 20), ("SH_FIRE", 19), ("SH_SPARK", 22), ("SH_SOUL", 21), ("SH_BEAM", 23))
QUANCHI = os.path.join(HERE, "..", "..", "orig", "mkd", "art", "mkda_quanchi.ssf")


def style(sp, sc, ac, tp, tk, ta, tl, lc, name, old, tmp, names=None):
    """MKDA style (script chunk sc, anims ac, label lc) on the template style of file tp -> module, anims, label"""
    om = mko_write.Module(ces.top_chunks(open(tp, "rb").read())[tk][1])
    di = next(i + 1 for i, p in enumerate(om.procs) if om.name(p[0]) == old + "_data")
    ow = kl.proc_words(om, di)[1]
    s4c = lambda v: bytes(om.s4c[v - 1:]).split(b"\0")[0].decode()
    tga, sec, anims = names or (s4c(ow[3]), s4c(ow[5]), s4c(ow[6]))
    out, lab = os.path.join(tmp, name), os.path.join(tmp, name + ".sec")
    subprocess.run([sys.executable, os.path.join(HERE, "style_translate.py"), sp, str(sc), str(ac), tp, str(tk), str(ta), name, out,
                    "--label", tga, "--sec", sec, "--anims-sec", anims, "--label-width", str(style_label.width(sp, lc))],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, os.path.join(HERE, "style_label.py"), tp, str(tl), sp, str(lc), tga, lab] + (["0"] if names else []),
                   check=True, stdout=subprocess.DEVNULL)
    m = mko_write.Module(open(out + ".mko", "rb").read())
    for way, fn in enumerate([old + "_5", old + "_5", old + "_5_down", old + "_5", old + "_5"]):
        if not any(m.name(g[0]) == fn for g in m.funcs):
            m.add_func(fn, list(mko_write.function_words(om, kl.num(om, fn))), 0)
        button(m, name, 5, way, fn)
    return m, open(out + "_anims.sec", "rb").read(), open(lab, "rb").read(), ow[0]


def main(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    S, T = ces.top_chunks(src), ces.top_chunks(d)
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = T[ak][1]
    items = ces.nested_items(sec)[1]
    for slot, n in enumerate(("PT_shang", "GN_fireball", "SS_drahmin_4_in", "SS_drahmin_4_loop")):
        assert mka_convert.name(items[slot][2]).startswith(n), (slot, mka_convert.name(items[slot][2]))
    sa = {mka_convert.name(b).lower()[:19].split(".")[0]: b for t, x, b in ces.nested_items(S[10][1])[1] if b[:3] == b"MKA"}
    free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0 and i < 35]
    rep = {}

    def anim(name, hold):
        slot = free.pop(0)
        rep[slot] = hb.hold_to(mv.unloop(mka_convert.retarget(sa[name]), hb.KEY_SIZE), hold)
        return 0x190 + slot

    # specials
    w = ins(137, 0x100) + ins(14, 0x191, 3, F(0.1)) + ins(129, F(12.0)) + ins(137, 0x101) + ins(HOST, 0x92)
    w += ins(131, F(0.5), F(35.0)) + ins(130, F(15.0)) + ins(12, 15, 15, 15, 15, 1, 0) + [0]
    fn = [m.add_func("shang_forward_zap", w, 0)]
    for name, metres in (("shang_shoot_projectile_close", 3), ("shang_shoot_projectile_far", 5)):
        w = ins(137, 0x100) + ins(14, 0x190, 3, F(0.1)) + ins(HOST, 0x90) + ins(137, 0x102) + ins(138, F(1.5)) + ins(129, F(25.0))
        w += ins(162, 0x6720) + ins(HOST, 0x91, metres) + ins(130, F(20.0)) + ins(12, 20, 20, 20, 20, 1, 0) + [0]
        fn.append(m.add_func(name, w, 0))
    w = ins(137, 0x10D) + ins(136, 0x1220) + ins(140) + ins(14, 0x192, 3, F(0.1)) + ins(138, F(1.0)) + ins(162, 0x670D) + ins(156)
    w += ins(14, 0x193, 0, F(0.1)) + ins(HOST, 0x93) + ins(197, 0x1220, 60) + ins(12, 20, 20, 20, 20, 1, 1) + [0]
    fn.append(m.add_func("shang_steal_soul", w, 0))
    w = ins(747) + ins(154) + ins(HOST, 0x94) + ins(159, F(0.2), 3, F(0.6), 4) + ins(14, 0x65, 3, F(0.1)) + ins(1164)
    w += ins(130, F(15.0)) + ins(13, 15, 15, 15, 15, 1, 0) + [0]
    n_r = m.add_func("r_shang_soul", w, 0)
    # the fatality
    ids = [anim("ft_shangtsung", 1300), anim("ft_r_shangtsung", 1300)]
    a = lambda s: 0x1B3 + s
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(4), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(HOST, 0x95, *ids) + [0]
    n_f = m.add_func("da_shang_fatality", w, 0)
    cy.add_fatality(m, n_f, SHARED_SEC, [])
    # the styles
    ks, sm = kl.find(T, "snake_1to1to2")
    cs = kl.find(T, "mantis_1to1to1")[0]
    ca = len(T) - 1                    # mantis_anims.sec
    assert any(mka_convert.name(b) == "PM_stance.mka" for t, x, b in ces.nested_items(T[ca][1])[1] if b[:3] == b"MKA")
    cl = next(i for i, s in enumerate(T) if s[1][:4] == b" CES" and b"TGA_STYLE_MANTIS" in s[1][:0x60])
    with tempfile.TemporaryDirectory() as tmp:
        cm, canims, clab, sid = style(sp, 7, 12, fp, cs, ca, cl, 6, "crane", "mantis", tmp)
        assert sid == CRANE
        wm, wanims, wlab, sid = style(sp, 9, 13, QUANCHI, 10, 16, 11, 8, "ssword", "broadsword", tmp,
                                      ("TGA_STYLE_STRAIGHT", "style_ssword.sec", "ssword_anims.sec"))
        assert sid == SWORD
        for f, old in (("snake_1to1to2", 1), ("snake_2to2", 2)):                                # X,X,Y,R and Y,Y,R: into the Crane
            patch(sm, f, (51, 0x51), (51, CRANE))
            patch(sm, f, (49, old), (49, kl.num(cm, "crane_entry")))
        after_hit(cm, "crane_1to1to1", ins(51, SWORD) + ins(49, kl.num(wm, "ssword_entry_3away")))   # X,X,X,R: DA's entry 0
        si = next(i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_styles"))
        at = 4 * m.procs[si][2]
        assert struct.unpack_from("<I", m.data, at + 8)[0] == 0
        struct.pack_into("<I", m.data, at + 8, add_special.add_string(m, b"ssword.mko"))
        # the sword: Quan Chi's weapon items as the shell, DA's model in it
        qi = {n: (t, b) for t, n, b in add_special.sec_items(ces.top_chunks(open(QUANCHI, "rb").read())[2][1])}
        new = [(qi[n][0], n if t < 3 else n.replace("QC_", "ST_"), qi[n][1]) for n, t in
               (("WEAPON", 0), ("WEAPON_TR", 0), ("WEAPON_RF", 0), ("WEAPREFL", 0), ("QC_BROADSWORD_000", 3), ("QC_BROADSWORD_TRAIL_000", 3))]
        it = ces.nested_items(S[2][1])[1]
        new += [(2, n, mkda_tex.encode_mkd(mkda_tex.decode_mkda(it[i][2]))) for n, i in SPRITES]
        p0, p1 = os.path.join(tmp, "a.ssf"), os.path.join(tmp, "b.ssf")
        open(p0, "wb").write(mkd_model.rebuild_ssf(d, {2: add_special.sec_append(T[2][1], new)}))
        subprocess.run([sys.executable, os.path.join(HERE, "add_weapon.py"), p0, sp, "4", p1], check=True)
        d2 = open(p1, "rb").read()
    out = mkd_model.rebuild_ssf(d2, {mk: m.build(), ak: mkd_model.rebuild_section(sec, rep), ks: sm.build(), cs: cm.build(), ca: canims, cl: clab})
    out = mkd_model.append_sections(out, [(1, wm.build()), (2, wlab), (3, wanims)])
    open(outp, "wb").write(out)
    tot = sum(len(c) for k, c in ces.top_chunks(out) if c[:4] != b" CES")
    print("functions: straight #%d, close #%d, far #%d, soul #%d; reaction = 0x%x %d 0 0 0x12; fatality #%d, anims %s"
          % (*fn, RX_SOUL, n_r, n_f, " ".join("0x%x" % x for x in ids)))
    print("Crane in sections %d %d %d, extra = ssword.mko 3, style_ssword.sec 1, ssword_anims.sec 2; scripts 0x%x bytes; wrote %s" % (cs, cl, ca, tot, outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
