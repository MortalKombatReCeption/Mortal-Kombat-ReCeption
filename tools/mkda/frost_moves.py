#!/usr/bin/env python3
"""Frost's MKDA moves for the built-in (Midway) Frost.
usage: frost_moves.py <mkda_frost.ssf> <mkda subzerette.ssf> <out.ssf>

  * Ground Ice: DA's script; the ice itself was engine code (0x138060) = host native 52 op 0xA0 (rs_fr_ice).
  * Slide: DA's engine routine 0xEBF90 as a script, with her own anim (Midway kept it).
  * Tong Bei: DA's first style replaces Midway's Fu Jow Pai; Daggers: DA's third replaces Midway's Sai
    (style_translate.py), with her ice daggers as the weapon. The style changes into and out of Yuan Yang.
  * Fatality: DA's engine routine 0x5C420 = host native 52 op 0xA1 (rs_fr_fatality, roster.inc.c).
Her weapon section in the DA file is chunk 1, between the two colour sets.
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
import mkda_rw        # noqa: E402
import mkda_tex       # noqa: E402
import mkd_model      # noqa: E402
import mko_write      # noqa: E402
import add_prop       # noqa: E402
import add_special    # noqa: E402
import style_label    # noqa: E402
import cyrax_moves as cy      # noqa: E402
import khan_moves as kh       # noqa: E402
import kunglao_moves as kl    # noqa: E402
import mavado_moves as mv     # noqa: E402
from jax_moves import SHARED_SEC       # noqa: E402
from quanchi_moves import after_hit    # noqa: E402

F, ins = cy.F, cy.ins
HOST = 52
YUANYANG, DAGGERS = 0x1B, 0xF          # style ids (<style>_data field 0)
SPRITES = (("FR_GLOW", 18), ("FR_CRYSTAL", 19), ("FR_MIST", 20), ("FR_SHARDS", 21))


def style(fp, sp, sc, ac, lc, tk, ta, tl, name, old, tmp):
    """MKDA style (script chunk sc, anims ac, label lc) over sections tk / ta / tl -> module, anims, label"""
    om = mko_write.Module(ces.top_chunks(open(fp, "rb").read())[tk][1])
    ow = kl.proc_words(om, next(i + 1 for i, p in enumerate(om.procs) if om.name(p[0]) == old + "_data"))[1]
    s4c = lambda v: bytes(om.s4c[v - 1:]).split(b"\0")[0].decode()
    tga, sec, anims = s4c(ow[3]), s4c(ow[5]), s4c(ow[6])
    out, lab = os.path.join(tmp, name), os.path.join(tmp, name + ".sec")
    subprocess.run([sys.executable, os.path.join(HERE, "style_translate.py"), sp, str(sc), str(ac), fp, str(tk), str(ta), name, out,
                    "--label", tga, "--sec", sec, "--anims-sec", anims, "--label-width", str(style_label.width(sp, lc))],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, os.path.join(HERE, "style_label.py"), fp, str(9 if old == "sai" else tl), sp, str(lc), tga, lab] + (["0"] if old == "sai" else []),
                   check=True, stdout=subprocess.DEVNULL)          # the Sai's own label is too narrow: Yuan Yang's as the shell
    return mko_write.Module(open(out + ".mko", "rb").read()), open(out + "_anims.sec", "rb").read(), open(lab, "rb").read(), ow[0]


def props(sh, it):
    """the running ice, the nine pieces of the fatality's block, the sprites"""
    n3 = sum(1 for t, n, b in add_special.sec_items(sh) if t == 3)
    names = ["Freezehill", "frostman", "frostman_cap"]
    tex = {ces.name_of(b): b for t, x, b in it if mkda_tex.is_texture(b)}
    tmpl, models = add_prop.static_template(), []
    for name, g in [("FR_SPIKE", mkda_rw.parse_clump(it[5][2])["geos"][0])] + \
                   [("FR_ICE%d" % i, g) for i, g in enumerate(mkda_rw.parse_clump(it[4][2])["geos"])]:
        mod = bytearray(mkd_model.build_static_item(tmpl, g, log=lambda *a: None)[0])
        k = n3 + names.index(g.mats[0]["tex"])
        struct.pack_into("<2I", mod, 0, k, k)
        models.append((4, name, bytes(mod)))
    enc = lambda b: mkda_tex.encode_mkd(mkda_tex.decode_mkda(b))
    return add_special.sec_append(sh, models + [(3, n.upper(), enc(tex[n])) for n in names] + [(2, n, enc(it[i][2])) for n, i in SPRITES])


def main(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    S, T = ces.top_chunks(src), ces.top_chunks(d)
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = T[ak][1]
    items = ces.nested_items(sec)[1]
    for slot, n in ((0, "F_slide"), (1, "PT_frost_into"), (2, "PT_frost_loop"), (3, "PT_frost_out"), (20, "GN_R_sub_freeze")):
        assert mka_convert.name(items[slot][2]).startswith(n), (slot, mka_convert.name(items[slot][2]))
    sa = {mka_convert.name(b).lower()[:19].split(".")[0]: b for t, x, b in ces.nested_items(S[10][1])[1] if b[:3] == b"MKA"}
    free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0 and i < 35]
    rep = {}

    def anim(name, hold=0, f=lambda z: z):
        slot = free.pop(0)
        z = f(mka_convert.retarget(sa[name]))
        rep[slot] = hb.hold_to(mv.unloop(z, hb.KEY_SIZE), hold) if hold else z
        return 0x190 + slot

    # Ground Ice (shezero_ground_zap)
    w = ins(137, 0x10D) + ins(140) + ins(162, 0x6801) + ins(14, 0x191, 3, F(0.1)) + ins(138, F(0.8)) + ins(156) + ins(HOST, 0xA0)
    w += ins(14, 0x192, 3, F(0.1)) + ins(138, F(0.8)) + ins(156) + ins(14, 0x193, 3, F(0.1)) + ins(129, F(6.0))
    w += ins(12, 20, 20, 20, 20, 1, 0) + [0]
    n_i = m.add_func("frost_ground_ice", w, 0)
    # Slide (DA 0xEBF90)
    n_m = m.add_func("frost_slide_end", ins(129, F(28.0)) + ins(197, 0x1212, 40) + ins(12, 20, 20, 20, 20, 1, 0) + [0], 0)
    n_h = m.add_func("frost_slide_hit", ins(130, F(4.0)) + ins(197, 0x1212, 40) + ins(12, 20, 20, 20, 20, 1, 0) + [0], 0)
    w = ins(136, 0x1212) + ins(162, 0x6800) + ins(30, 0x190, 10, F(0.1), F(0.8), F(1.0), 0x10000, 0x80008, 3)
    w += ins(239, F(16.0), 8, F(1.0), F(0.2), 0xB0, F(0.08), 4) + ins(1165) + ins(45, n_h) + ins(43, n_m) + ins(1167)
    w += ins(129, F(28.0)) + ins(197, 0x1212, 40) + ins(12, 20, 20, 20, 20, 1, 0) + [0]
    n_s = m.add_func("frost_slide", w, 0)
    # the fatality
    ids = [anim("ft_frost_into"), anim("ft_frost_loop"), anim("ft_frost_out"), anim("ft_frost_kick", 400), anim("ft_r_frost_into", 1200),
           anim("ft_r_frost_torso", 0, kh.halve)]
    a = lambda s: 0x1B3 + s
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(4), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(HOST, 0xA1, *ids) + [0]
    n_f = m.add_func("da_frost_fatality", w, 0)
    cy.add_fatality(m, n_f, SHARED_SEC, [])
    # the styles
    fs, ys, ws = kl.find(T, "fujowpai_1to1")[0], kl.find(T, "yuanyang_1to1")[0], kl.find(T, "sai_1to1")[0]
    ym = kl.find(T, "yuanyang_1to1")[1]
    fl = fs + 1
    wl = ws + 1
    assert (fs, fl, ys, ws, wl) == (6, 7, 8, 10, 11) and len(T) == 17 and b"TGA_STYLE" in T[fl][1][:0x60] and b"TGA_STYLE" in T[wl][1][:0x60]
    with tempfile.TemporaryDirectory() as tmp:
        tm, tanims, tlab, sid = style(fp, sp, 5, 11, 4, fs, 14, fl, "tongbei", "fujowpai", tmp)
        dm, danims, dlab, did = style(fp, sp, 9, 13, 8, ws, 16, wl, "double_dgr", "sai", tmp)
        assert did == DAGGERS
        after_hit(tm, "tong_1to1to2to2", ins(51, YUANYANG) + ins(49, kl.num(ym, "yuanyang_entry_4")))   # X,X,Y,Y,R
        after_hit(ym, "yuanyang_1to1", ins(51, DAGGERS) + ins(49, kl.num(dm, "double_entry_1")))        # X,X,R
        p0, p1 = os.path.join(tmp, "a.ssf"), os.path.join(tmp, "b.ssf")
        open(p0, "wb").write(d)
        subprocess.run([sys.executable, os.path.join(HERE, "add_weapon.py"), p0, sp, "2", p1, "SAI", "1"], check=True)
        d2 = open(p1, "rb").read()
    it = ces.nested_items(S[1][1])[1]
    sh = ces.top_chunks(d2)[2][1]
    # the weapon's reflection: the daggers' own untextured mesh
    k = next(i for i, (t, n, b) in enumerate(add_special.sec_items(sh)) if n == "SAI_RF")
    rf = mkd_model.build_item(add_special.sec_items(sh)[k][2], it[3][2], {}, log=lambda *a: None, stride=22)[0]
    k2 = next(i for i, (t, n, b) in enumerate(add_special.sec_items(sh)) if n == "FZ_SAI_TRAIL_000")
    trail = add_special.tint(add_special.sec_items(sh)[k2][2], "blue")          # the Sai's was pink
    sh = props(mkd_model.rebuild_section(sh, {k: rf, k2: trail}), it)
    out = mkd_model.rebuild_ssf(d2, {2: sh, mk: m.build(), ak: mkd_model.rebuild_section(sec, rep), ys: ym.build(),
                                     fs: tm.build(), fl: tlab, 14: tanims, ws: dm.build(), wl: dlab, 16: danims})
    open(outp, "wb").write(out)
    tot = sum(len(c) for k, c in ces.top_chunks(out) if c[:4] != b" CES")
    print("functions: ground ice #%d, slide #%d, fatality #%d, anims %s" % (n_i, n_s, n_f, " ".join("0x%x" % x for x in ids)))
    print("Tong Bei (id 0x%x) and Daggers from DA; scripts 0x%x bytes; wrote %s" % (sid, tot, outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
