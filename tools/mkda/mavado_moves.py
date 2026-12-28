#!/usr/bin/env python3
"""Mavado's fatality from MK: Deadly Alliance (DA engine routine 0x60FE0), rebuilt for Deception.
usage: mavado_moves.py <fighter.ssf> <mkda mavado.ssf> <out.ssf>

He plants both grappling hooks in the floor, walks backwards until the cords are tight, folds the blades
out of his boots, shoots forward feet first into the victim's chest, walks on it and shakes off what sticks.
Adds: the boot blade BOOTBLADE (chunk 2 item 6, untextured in DA: it gets the hook's metal), the flesh
ORGAN1..3 (gameart.ssf, must be next to mavado.ssf), his own anims (free main slots), the section
fat_anims_slingshot.sec (1 the 2-fighter anim, 2 the victim's dizzy loop from misc_anims_list.ssf) and the
script mavado_fatality = fatality 1. The sequence runs in host native 22 op 0x10 (rs_mv_fatality, roster.inc.c).
Recipe: `fatality = x 1 back back up up window=50`, `extra = fat_anims_slingshot.sec 2`.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mka_convert    # noqa: E402
import mkd_model      # noqa: E402
import mkda_rw        # noqa: E402
import add_prop       # noqa: E402
import add_special    # noqa: E402
import cyrax_moves as cy   # noqa: E402
import kano_moves as ka    # noqa: E402

F, ins = cy.F, cy.ins
MV = 22                                    # host native _da_hook(op, ...)
FAT_SEC = "fat_anims_slingshot.sec"
METAL = "Pullhook"                         # the grappling hook's texture (already in sh_ with HOOK)
OWN = ("hooks", "loop_1", "walk", "loop_2", "liftleg_1", "1legloop", "liftleg_2", "loop_3")


def blade(sh, item):
    g = mkda_rw.parse_clump(item)["geos"][0]
    tex3 = [n for t, n, x in add_special.sec_items(sh) if t == 3]
    k = tex3.index(METAL.upper())
    for m in g.mats:
        m["tex"] = METAL
    lo = [min(p[i] for p in g.pos) for i in range(3)]
    hi = [max(p[i] for p in g.pos) for i in range(3)]
    g.uv = [[((p[2] - lo[2]) / (hi[2] - lo[2]), (p[1] - lo[1]) / (hi[1] - lo[1])) for p in g.pos]]
    mod = bytearray(mkd_model.build_static_item(add_prop.static_template(), g, log=lambda *a: None)[0])
    struct.pack_into("<2I", mod, 0, k, k)
    print("  BOOTBLADE: %d verts, texture %s (%d)" % (g.nv, METAL, k))
    return add_special.sec_append(sh, [(4, "BOOTBLADE", bytes(mod))])


def unloop(z, key_size):
    """MKA3 record without the closing key of every track, which repeats frame 0 (so that holding the last
    pose holds the real one)"""
    tr = mka_convert.tracks(z)
    n = struct.unpack_from("<I", z, 0x18)[0]
    off, table, body = 0x3C + 12 * len(tr), b"", b""
    for i, (t, b, o) in enumerate(tr[:-1]):
        d = z[o:tr[i + 1][2]]
        k = key_size[t]
        if len(d) > k and struct.unpack_from("<H", d, len(d) - k)[0] >= n:
            d = d[:-k]
        table += struct.pack("<3I", t, b, off + len(body))
        body += d
    return z[:0x3C] + table + struct.pack("<3I", 0, 0, off + len(body)) + body + z[tr[-1][2]:]


def main(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    near = os.path.dirname(os.path.abspath(sp))
    T = ces.top_chunks(src)
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = ces.top_chunks(d)[ak][1]

    def anims(chunk):
        return {mka_convert.name(b).lower(): b for t, x, b in ces.nested_items(chunk)[1] if b[:3] == b"MKA"}

    sa = anims(T[10][1])
    get = lambda n, s=sa: mka_convert.retarget(s[next(k for k in s if k[:19] == (n + ".mka")[:19])])
    free = [i for i, (t, x, b) in enumerate(ces.nested_items(sec)[1][:-1]) if len(b) == 0]
    rep, own = {}, []
    for n in OWN:
        slot = free.pop(0)
        rep[slot] = get("ft_mavado_" + n)
        own.append(0x190 + slot)
    print("  his anims: %s" % [hex(x) for x in own])
    misc = anims(ces.top_chunks(open(os.path.join(near, "misc_anims_list.ssf"), "rb").read())[2][1])
    a = lambda slot: 0x1B3 + slot
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, own[0], 0x23) + ins(35, a(2), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(MV, 0x10, *own[1:], a(1), a(2)) + [0]
    f = m.add_func("mavado_fatality", w, 0)
    both = hb.hold_to(unloop(get("ft_mavado_2person"), hb.KEY_SIZE), 1600)
    fsec = cy.add_fatality(m, f, FAT_SEC, [both, get("ft_dizzy_loop", misc)])
    sh = ka.organs(d, os.path.join(near, "gameart.ssf"))
    sh = blade(sh, ces.nested_items(T[2][1])[1][6][2])
    d = mkd_model.rebuild_ssf(d, {2: sh, mk: m.build(), ak: mkd_model.rebuild_section(sec, rep)})
    open(outp, "wb").write(mkd_model.append_sections(d, [(3, fsec)]))
    print("mavado_fatality = #%d, %s (%d bytes); wrote %s" % (f, FAT_SEC, len(fsec), outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
