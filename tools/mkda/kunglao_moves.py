#!/usr/bin/env python3
"""Kung Lao's hat, missing moves and fatality from MK: Deadly Alliance, added to Deception's own Kung Lao.
usage: kunglao_moves.py <mkda_kunglao.ssf> <mkda kunglao.ssf> <out.ssf>      (misc_anims_list.ssf next to kunglao.ssf)

  * The hat: the model HAT is in Deception's file but nothing used it. The startup scripts call host native 52 op 0x30
    (on the head, or on the back in the alternate costume), the hat throw (#4) ops 0x31 / 0x32 (into the hand, throw).
  * Mantis: mantis_3to3 (A,A and X,X,A,A), the one attack Midway left out.
  * Broadsword: Midway's own redesign is replaced by DA's style (translated, style_translate.py), which brings its
    combos back; entry attacks #1 / #2 keep their numbers (Shaolin Fist's combos change into them by number).
  * Shaolin Fist: the combos that switch to the sword work (see shaolin()).
  * Fatality 1 (DA engine routine 0x5FA30): host native 52 op 0x33 (rs_kl_fatality, roster.inc.c).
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
import mkda_vm        # noqa: E402
import mkd_model      # noqa: E402
import mko_write      # noqa: E402
import add_special    # noqa: E402
import style_translate as st  # noqa: E402
import cyrax_moves as cy      # noqa: E402
import kano_moves as ka       # noqa: E402
import mavado_moves as mv     # noqa: E402
from jax_moves import SHARED_SEC  # noqa: E402

F, ins = cy.F, cy.ins
HOST = 52


def find(secs, func):
    """(section index, module) of the script module with that function"""
    for i, s in enumerate(secs):
        try:
            m = mko_write.Module(s[1])
            if any(m.name(f[0]) == func for f in m.funcs):
                return i, m
        except Exception:
            pass
    raise SystemExit("no module with " + func)


def num(m, name):
    return next(i + 1 for i, f in enumerate(m.funcs) if m.name(f[0]) == name)


def proc_words(m, i):
    desc, nf, cnt = m.proc_desc(i)
    return desc, struct.unpack_from("<%dI" % (nf * cnt), m.data, 4 * m.procs[i - 1][2])


def replace_func(m, name, words, attrs=None):
    f = m.add_func("da_" + name, words, 0)
    i = num(m, name) - 1
    m.funcs[i][1] = m.funcs[f - 1][1]


def mantis(m, da):
    """A,A: attack 3 can be followed by mantis_3to3"""
    mm = mkda_vm.parse(da)
    labels = {w: i + 1 for i, (n, w) in enumerate(mm["funcs"])}
    code, attrs, extra = st.translate(mm, labels, {}, lambda *a: None)["mantis_3to3"]
    assert attrs and not extra
    desc = proc_words(m, next(i + 1 for i, p in enumerate(m.procs) if m.name(p[0]) == "mantis_3_attributes"))[0]
    p = m.add_proc("mantis_3to3_attributes", desc, struct.pack("<16I", *attrs), 1)
    f = m.add_func("mantis_3to3", [p if x == "P" else x for x in code], p)
    w = list(mko_write.function_words(m, num(m, "mantis_3")))
    at = next(i for i in range(len(w)) if w[i] == 131 and w[i + 1] & 0xFFFF == 2)      # after the hit, before the recovery
    replace_func(m, "mantis_3", w[:at] + ins(25, 6) + ins(2, f) + w[at:])
    return f


def shaolin(m, style):
    """X,B,B,R and X,Y,B,R switch to the sword: n51 (change style if the next one is <id>) names another fighter's
    Broadsword (0x1F) on Deception's disc, so the switch never happened"""
    n = 0
    code = bytearray(m.code)
    for i in range(0, len(code) - 8, 4):
        a, b, c = struct.unpack_from("<3I", code, i)
        if a == 51 and b & 0xFFFF == 1 and c == 0x1F:
            struct.pack_into("<I", code, i + 8, style)
            n += 1
    assert n == 2, n
    m.code = code


def broadsword(d, sp, tk, ak, tmp):
    """DA's style as a new module + anim pack; button 5 and B,d+B's second half from Midway's module"""
    out = os.path.join(tmp, "bs")
    subprocess.run([sys.executable, os.path.join(HERE, "style_translate.py"), sp, "9", "13", d, str(tk), str(ak), "broadsword", out],
                   check=True, stdout=subprocess.DEVNULL)
    old = mko_write.Module(ces.top_chunks(open(d, "rb").read())[tk][1])
    m = mko_write.Module(open(out + ".mko", "rb").read())
    for n in ("broadsword_entry_3away",):
        assert num(m, n) == num(old, n) == 1
    assert num(old, "broadsword_1") == num(m, "broadsword_attack1") == 2
    # Midway translated broadsword_4to4down but left it unconnected; its anim is in DA's pack
    w = list(mko_write.function_words(old, num(old, "broadsword_4to4down")))
    ren = {}
    for k, p in enumerate(old.procs):
        if old.name(p[0]).startswith("broadsword_4to4down_"):
            desc, words = proc_words(old, k + 1)
            ren[k + 1] = m.add_proc(old.name(p[0]), desc, struct.pack("<%dI" % len(words), *words), 1)
    i = 0
    while i < len(w) and w[i]:
        n = w[i + 1] & 0xFFFF
        if w[i] == 0xFF000012:
            w[i + 3] = ren[w[i + 3]]
        elif w[i] == 71:
            w[i + 3] = ren[w[i + 3]]
        i += 2 + n
    replace_func(m, "broadsword_4to4down", w)
    di = next(i + 1 for i, p in enumerate(m.procs) if m.name(p[0]) == "broadsword_data")
    desc, words = proc_words(m, di)
    slots = [i for i, t in enumerate(desc[4:4 + desc[3]]) if t == 3]
    for k, name in enumerate(["broadsword_5", "broadsword_5", "broadsword_5_down", "broadsword_5", "broadsword_5"]):
        f = next((i + 1 for i, g in enumerate(m.funcs) if m.name(g[0]) == name), 0) or \
            m.add_func(name, list(mko_write.function_words(old, num(old, name))), 0)
        struct.pack_into("<I", m.data, 4 * (m.procs[di - 1][2] + slots[20 + k]), f)
    return m.build(), open(out + "_anims.sec", "rb").read()


def main(fp, sp, outp):
    import reptile_headbite as hb
    d = open(fp, "rb").read()
    S = ces.top_chunks(open(sp, "rb").read())
    T = ces.top_chunks(d)
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = T[ak][1]
    byname = lambda s: {mka_convert.name(b).lower(): b for t, x, b in ces.nested_items(s)[1] if b[:3] == b"MKA"}
    sa = byname(S[10][1])
    misc = byname(ces.top_chunks(open(os.path.join(os.path.dirname(os.path.abspath(sp)), "misc_anims_list.ssf"), "rb").read())[2][1])
    free = [i for i, (t, x, b) in enumerate(ces.nested_items(sec)[1][:-1]) if len(b) == 0 and i < 35]
    rep = {}

    def anim(src, name, hold):
        b = mka_convert.retarget(next(b for k, b in src.items() if k[:19] == (name + ".mka")[:19]))
        slot = free.pop(0)
        rep[slot] = hb.hold_to(mv.unloop(b, hb.KEY_SIZE), hold) if hold else b
        return 0x190 + slot

    # the hat
    ka.hook_startup(m, "da_kunglao_hat", ins(HOST, 0x30), True)      # his scripts end with a jump to the cloth function
    throw = ins(137, 0x101) + ins(197, 0x1209, 0x64) + ins(14, 0x194, 3, F(0.1)) + ins(HOST, 0x31)
    throw += ins(129, F(18.0)) + ins(HOST, 0x32) + ins(130, F(10.0)) + ins(12, 0xA, 0xA, 0xA, 0xA, 1, 1) + [0]
    replace_func(m, "mkda_kunglao_throw_hat", throw)
    # the fatality
    ids = [anim(sa, "ft_kunglao", 1500), anim(misc, "ft_dizzy_loop", 0), anim(sa, "ft_r_kunglao_1", 1200), anim(sa, "ft_r_kunglao_2", 1200)]
    a = lambda s: 0x1B3 + s
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, a(1), 0x23) + ins(35, a(4), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(HOST, 0x33, *ids) + [0]
    f = m.add_func("da_kunglao_fatality", w, 0)
    cy.add_fatality(m, f, SHARED_SEC, [])
    # the styles
    mt, mm = find(T, "mantis_3")
    g = mantis(mm, S[5][1])
    bs, _ = find(T, "broadsword_4to4down")
    bsa = next(i for i, s in enumerate(T) if i > ak and any(mka_convert.name(b).startswith("BS_stance") for t, x, b in ces.nested_items(s[1])[1] if b[:3] == b"MKA"))
    bm = find(T, "broadsword_4to4down")[1]
    sf, sm = find(T, "shaolin_fist_1")
    shaolin(sm, proc_words(bm, next(i + 1 for i, p in enumerate(bm.procs) if bm.name(p[0]) == "broadsword_data"))[1][0])
    with tempfile.TemporaryDirectory() as tmp:
        bmod, banims = broadsword(fp, sp, bs, bsa, tmp)
    out = mkd_model.rebuild_ssf(d, {mk: m.build(), ak: mkd_model.rebuild_section(sec, rep), mt: mm.build(), sf: sm.build(), bs: bmod, bsa: banims})
    open(outp, "wb").write(out)
    print("da_kunglao_fatality = #%d, anims %s; mantis_3to3 = #%d; Broadsword from DA (sections %d, %d); wrote %s"
          % (f, " ".join("0x%x" % x for x in ids), g, bs, bsa, outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
