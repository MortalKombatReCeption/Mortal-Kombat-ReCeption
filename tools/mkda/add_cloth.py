#!/usr/bin/env python3
"""Give a fighter MKDA's own cloth physics (skirts, coats, hair, tails, wings).

usage: add_cloth.py <fighter.ssf> <out.ssf> <mkda costume>       e.g. reptile, alt_kano, vamp_f

Both games share the cloth code: every bone with HAnim id 0x2000+ is a cloth bone, moved only when a script /
startup routine lists it in a table (id, 9 floats), with optional collision cylinders and planes on the body,
ground height, extra contact points and springs between two bones. MKDA sets this up in one engine routine per
costume; da_cloth.json holds what each of them does (read out of MKDA's executable by running the routines in a
small emulator). Here it becomes a Deception script function with the matching natives (names from the GameCube
version's symbols):
  303 cloth_bones_init_by_tbl   305/306 cb1/cb2 = cloth bone   307 insert_cloth_force_bones   309 set_ground_y
  310 add_coll_pt   311/312 coll_offset_xz / coll_offset   314 cc1 = cylinder(bone, radius)   315 expand_cyl
  316 ccp1 = plane(bone, distance, normal)   317/318 put cb1 under cc1 / ccp1   319/320 cylinder "inside" / "abs"
The function replaces the fighter's existing cloth function if it has one (Raiden, Shang Tsung, Kung Lao), else
it is added and the start + reload functions (#1, #2, both empty) point at it. A costume without cloth gets an
empty function, so both costumes of a fighter have the same function numbers.
"""
import json
import os
import struct
import sys
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import add_special  # noqa: E402
import mkd_model    # noqa: E402

DESC = bytes([0, 0, 0, 10, 0] + [2] * 9) + b"\0\0"     # baraka_cloth_data's type descriptor
CYL_FN = {0x42200: 320, 0x425B0: 319}


def setup(costume):
    return json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "da_cloth.json"))).get(costume, [])


def script(m, name, ops):
    """operations -> script words; adds the table proc(s)"""
    f = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]
    code = []

    def ins(nat, *args):
        code.extend([nat, 0x02980000 | len(args)] + list(args))
    for k, *a in ops:
        if k == "table":
            p = m.add_proc(name, DESC, b"".join(struct.pack("<I9f", *r) for r in a[0]), len(a[0]))
            ins(0xFF000012, 2, p)
            ins(0xFF000003, 0, 2)
            ins(0xFF000001, 0, 2)
            ins(303, p, len(a[0]))
        elif k in ("off_xz", "off", "ground", "pt"):
            ins(305, a[0])
            ins({"off_xz": 311, "off": 312, "ground": 309, "pt": 310}[k], *map(f, a[1:]))
        elif k == "cyl":
            bone, radius, lo, hi, fn, bones = a
            ins(314, bone, f(radius))
            if lo or hi:
                ins(315, f(hi), f(-lo))
            if fn:
                ins(CYL_FN[fn])
            for b in bones:
                ins(305, b)
                ins(317)
        elif k == "plane":
            bone, px, py, pz, nx, ny, nz, bones = a
            ln = (nx * nx + ny * ny + nz * nz) ** 0.5
            ins(316, bone, f((px * nx + py * ny + pz * nz) / ln), f(nx), f(ny), f(nz))
            for b in bones:
                ins(305, b)
                ins(318)
        elif k == "force":
            ins(305, a[0])
            ins(306, a[1])
            ins(307, f(a[2]), f(a[3]))
        else:
            raise ValueError(k)
    return code + [0]


def main():
    src, out, costume = sys.argv[1:4]
    d = open(src, "rb").read()
    k, m = add_special.main_module(d)
    ops = setup(costume)
    names = [m.name(f[0]) for f in m.funcs]
    base = names[0].replace("start_", "", 1)
    pname = "da_%s_cloth_data" % base
    have = [i for i, n in enumerate(names) if "cloth" in n]
    code = script(m, pname, ops)
    f = m.add_func("start_%s_cloth" % base, code)
    if have:
        for i in have:
            m.funcs[i][1] = m.funcs[f - 1][1]
        what = "instead of " + ", ".join(names[i] for i in have)
    elif ops:
        for i in (0, 1):            # start + reload: both were empty ('end')
            m.funcs[i][1] = m.funcs[f - 1][1]
        what = "from start / reload"
    else:
        what = "empty"
    # player data: start / reload function, the same for the alternate costume. Midway left the reload ones
    # out (0) in many fighters, and the cloth must be set up again after a reload
    pd = [p for p in m.procs if m.name(p[0]).endswith("_player_data")][0][2]
    for start, reload in ((8, 9), (17, 18)):
        s, r, main_r = [struct.unpack_from("<I", m.data, 4 * (pd + x))[0] for x in (start, reload, 9)]
        if not r:
            struct.pack_into("<I", m.data, 4 * (pd + reload), main_r or s)
    open(out, "wb").write(mkd_model.rebuild_ssf(d, {k: m.build()}))
    print("cloth of %s: %d bones, %d settings, function #%d (%s)"
          % (costume, sum(len(o[1]) for o in ops if o[0] == "table"), len(ops), f, what))


if __name__ == "__main__":
    main()
