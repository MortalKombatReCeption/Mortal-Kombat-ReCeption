#!/usr/bin/env python3
"""Hsu Hao's fatality from MK: Deadly Alliance (DA engine routine 0x5F260), rebuilt for Deception.
usage: khan_moves.py <fighter.ssf> <mkda khan.ssf> <out.ssf>

His chest implant fires a laser that burns through the victim's waist; the upper half falls off, crawls
away and dies, the lower half stays on its feet.
Adds: the implant CHESTRING (DA 0x100390, model chunk 2 item 5 on the chest bone, started by every startup
function), the burned flesh GORECAP (item 7), the sprites KHANBEAM / KHANSEAR (items 8 / 9) and KHANSMOKE
(gameart.ssf chunk 0 item 123, must be next to khan.ssf), his own anims FT_khan_in/loop/out in free main
slots, the section fat_anims_laser.sec (victim: in, loop, fall, crawl, die) and the script
khan_laser_fatality = fatality 1. The whole sequence runs in host native 52 (rs_nat_da_khan, roster.inc.c).
Recipe: `fatality = y 1 forward back down down window=50`, `extra = fat_anims_laser.sec 2`.

halve(): Deception's severed upper body is an object of its own whose root is bone 3 (spine), not the
pelvis, and its anims carry the position on bone 3. The pelvis motion of DA's whole-body anims is folded
into bone 3: rotation = pelvis * spine, position = pelvis + pelvis rotation * spine offset (checked on
Midway's Kenshi fatality, whole body / upper / lower: 0.03 degrees).
"""
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mka_convert    # noqa: E402
import mkd_model      # noqa: E402
import mkda_rw        # noqa: E402
import mkda_tex       # noqa: E402
import add_prop       # noqa: E402
import add_special    # noqa: E402
import cyrax_moves as cy   # noqa: E402
import kano_moves as ka    # noqa: E402

F, ins = cy.F, cy.ins
KH = 52                                    # host native _da_khan(op, ...)
FAT_SEC = "fat_anims_laser.sec"
UPPER = (3, 6, 9) + tuple(range(12, 26))   # the bones of the severed upper body
SPINE = (0.0, 90.0, -5.0)                  # spine joint from the pelvis joint, mm (typical fighter)


def qmul(a, b):
    x, y, z, w = a
    X, Y, Z, W = b
    return (w * X + x * W + y * Z - z * Y, w * Y - x * Z + y * W + z * X,
            w * Z + x * Y - y * X + z * W, w * W - x * X - y * Y - z * Z)


def unit(q):
    n = math.sqrt(sum(v * v for v in q))
    return tuple(v / n for v in q)


def rot_keys(d):
    out = []
    for o in range(0, len(d), 8):
        v = int.from_bytes(d[o + 2:o + 8], "little")
        c = [(v >> (12 * i)) & 0xFFF for i in range(4)]
        out.append((struct.unpack_from("<H", d, o)[0], unit([x - 4096 if x >= 2048 else x for x in c])))
    return out


def pack_rot(f, q):
    v = sum((int(round(x * 2047)) & 0xFFF) << (12 * i) for i, x in enumerate(q))
    return struct.pack("<H", f) + v.to_bytes(6, "little")


def rot_at(keys, f):
    i = max(k for k in range(len(keys)) if keys[k][0] <= f or k == 0)
    if i + 1 >= len(keys) or keys[i][0] >= f:
        return keys[i][1]
    (fa, a), (fb, b) = keys[i], keys[i + 1]
    if sum(x * y for x, y in zip(a, b)) < 0:
        b = [-x for x in b]
    u = (f - fa) / (fb - fa)
    return unit([x * (1 - u) + y * u for x, y in zip(a, b)])


def halve(z):
    """whole-body MKA3 record -> anim of the severed upper body"""
    tr = mka_convert.tracks(z)
    tracks = [(t, b, z[o:tr[i + 1][2]]) for i, (t, b, o) in enumerate(tr[:-1])]
    data = {(t, b): d for t, b, d in tracks}
    q0, q3 = rot_keys(data[4, 0]), rot_keys(data[4, 3])
    pos = [struct.unpack_from("<H3h", data[1, 0], o) for o in range(0, len(data[1, 0]), 8)]
    tk, rk, last = b"", b"", None
    for f, x, y, w in pos:
        p = rot_at(q0, f)
        q = unit(qmul(p, rot_at(q3, f)))
        if last and sum(a * b for a, b in zip(q, last)) < 0:
            q = tuple(-v for v in q)
        last = q
        v = qmul(qmul(p, SPINE + (0.0,)), (-p[0], -p[1], -p[2], p[3]))
        tk += struct.pack("<H3h", f, *[int(round(a + b)) for a, b in zip((x, y, w), v)])
        rk += pack_rot(f, q)
    new = [(1, 3, tk), (4, 3, rk)] + [(t, b, d) for t, b, d in tracks if b in UPPER and b != 3 and t != 1]
    head = bytearray(z[:0x3C])
    struct.pack_into("<2I", head, 0x1C, len(new), sum(mka_convert.TYPE_SIZE[t] for t, b, d in new))
    off, table, body = 0x3C + 12 * (len(new) + 1), b"", b""
    for t, b, d in new:
        table += struct.pack("<3I", t, b, off + len(body))
        body += d
    return bytes(head) + table + struct.pack("<3I", 0, 0, off + len(body)) + body + z[tr[-1][2]:]


def gore_cap(sh, sitems):
    """the burned flesh under the torso: an unskinned prop with its own texture"""
    g = mkda_rw.parse_clump(sitems[7][2])["geos"][0]
    tn = g.mats[0]["tex"]
    b = next(b for t, x, b in sitems if mkda_tex.is_texture(b) and ces.name_of(b) == tn)
    n3 = sum(1 for t, n, x in add_special.sec_items(sh) if t == 3)
    mod = bytearray(mkd_model.build_static_item(add_prop.static_template(), g, log=lambda *a: None)[0])
    struct.pack_into("<2I", mod, 0, n3, n3)
    print("  GORECAP: %d verts, texture %s" % (g.nv, tn))
    return add_special.sec_append(sh, [(4, "GORECAP", bytes(mod)), (3, tn.upper(), mkda_tex.encode_mkd(mkda_tex.decode_mkda(b)))])


def main(fp, sp, outp):
    import reptile_headbite as hb
    d, src = open(fp, "rb").read(), open(sp, "rb").read()
    T = ces.top_chunks(src)
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    sec = ces.top_chunks(d)[ak][1]
    sa = {mka_convert.name(b).lower(): b for t, x, b in ces.nested_items(T[10][1])[1] if b[:3] == b"MKA"}
    get = lambda n: mka_convert.retarget(sa[next(k for k in sa if k[:19] == (n + ".mka")[:19])])
    free = [i for i, (t, x, b) in enumerate(ces.nested_items(sec)[1][:-1]) if len(b) == 0]
    rep, own = {}, []
    for n, hold in (("ft_khan_in", 60), ("ft_khan_loop", 0), ("ft_khan_out", 1600)):
        slot = free.pop(0)
        rep[slot] = hb.hold_to(get(n), hold) if hold else get(n)
        own.append(0x190 + slot)
    print("  his anims: %s" % [hex(x) for x in own])
    vic = [hb.hold_to(get("ft_r_khan_in"), 260), get("ft_r_khan_loop")] + [halve(get("ft_r_khan_" + n)) for n in ("fall", "crawl", "die")]
    a = lambda slot: 0x1B3 + slot
    w = ins(728) + ins(0xFF000005, 0xD, 0) + ins(34, own[0], 0x23) + ins(35, a(1), 0x23)
    w += ins(276, F(1.0))
    w += hb.fighter(0x10) + ins(1413, hb.PH, F(1.0)) + hb.fighter(0x28) + ins(1413, hb.PH, F(1.0))
    w += ins(1432, 0x14) + ins(KH, 0x10, own[1], own[2], a(2), a(3), a(4), a(5)) + [0]
    ka.hook_startup(m, "khan_chest_start", ins(KH, 0))
    f = m.add_func("khan_laser_fatality", w, 0)
    fsec = cy.add_fatality(m, f, FAT_SEC, vic)
    sitems = ces.nested_items(T[2][1])[1]
    sh = cy.add_props(d, src, (("CHESTRING", 5),))
    sh = gore_cap(sh, sitems)
    ga = ces.nested_items(ces.top_chunks(open(os.path.join(os.path.dirname(os.path.abspath(sp)), "gameart.ssf"), "rb").read())[0][1])[1]
    sh = add_special.sec_append(sh, [(2, n, mkda_tex.encode_mkd(mkda_tex.decode_mkda(b))) for n, b in
                                     (("KHANBEAM", sitems[8][2]), ("KHANSEAR", sitems[9][2]), ("KHANSMOKE", ga[123][2]))])
    d = mkd_model.rebuild_ssf(d, {2: sh, mk: m.build(), ak: mkd_model.rebuild_section(sec, rep)})
    open(outp, "wb").write(mkd_model.append_sections(d, [(3, fsec)]))
    print("khan_laser_fatality = #%d, %s (%d bytes); wrote %s" % (f, FAT_SEC, len(fsec), outp))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
