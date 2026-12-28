#!/usr/bin/env python3
"""Numeric check of a built MKD fighter model against its MKDA source.

usage: verify_model.py <built_mkd.ssf> <mkda_source.ssf> [chunk]
Walks the built body item with the game's loader rules (no chunk sizes used), decodes every
mesh strip and the vertex buffer, and compares triangles (by vertex position), bounds, weights and
bone indices with the source clump.
"""
import math
import os
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mkd_model    # noqa: E402
import mkda_rw      # noqa: E402


def decode(item):
    T = mkd_model.Template(item)
    n = T.native
    h = struct.unpack_from("<10I", item, n)
    nm, nv, st = h[2] >> 16, h[4], h[5]
    base = n - 0x14
    meshes = []
    for i in range(nm):
        mv, cnt, ni, off, _, _ = struct.unpack_from("<6I", item, n + 40 + 24 * i)
        meshes.append((mv, cnt, list(struct.unpack_from("<%dH" % ni, item, base + off))))
    p = n + 4 + h[1]
    vb = p + (-p) % 0x80
    verts = [struct.unpack_from("<3f3f3h3f2f", item, vb + st * i) for i in range(nv)]
    nu = item[T.skin + 17]
    return T, meshes, verts, nu


def main():
    out = open(sys.argv[1], "rb").read()
    src = open(sys.argv[2], "rb").read()
    ci = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    item = ces.nested_items(ces.top_chunks(out)[ci][1])[1][1][2]
    T, meshes, verts, nu = decode(item)
    sc = mkda_rw.parse_clump(ces.nested_items(ces.top_chunks(src)[ci][1])[1][1][2])
    key = lambda ps: tuple(sorted(tuple(round(c, 5) for c in p) for p in ps))
    got, bad_idx = set(), 0
    for mv, cnt, s in meshes:
        for t in mkd_model.strip_tris(s):
            if not all(mv <= i < mv + cnt for i in t):
                bad_idx += 1
            got.add(key([verts[i][0:3] for i in t]))
    want = set()
    for g in sc["geos"]:
        for mi, s in g.meshes:
            for t in mkd_model.strip_tris(s):
                want.add(key([g.pos[i] for i in t]))
    print("triangles: built %d, source %d, missing %d, extra %d, indices outside mesh range %d"
          % (len(got), len(want), len(want - got), len(got - want), bad_idx))
    for k, nm in ((0, "x"), (1, "y"), (2, "z")):
        a = [v[k] for v in verts]
        b = [p[k] for g in sc["geos"] for p in g.pos]
        print("bounds %s: built %.4f..%.4f  source %.4f..%.4f" % (nm, min(a), max(a), min(b), max(b)))
    ws = [sum(v[3:6]) for v in verts]
    bones = {b for v in verts for b, w in zip(v[6:9], v[3:6]) if w > 0}
    bad_pal = 0
    for (mv, cnt, s), m in zip(meshes, T.mats):
        r = m["raw"]
        i = r.find(b"\x03\x53\x89\x00")
        npal = struct.unpack_from("<I", r, i + 24)[0]
        for v in verts[mv:mv + cnt]:
            for b, w in zip(v[6:9], v[3:6]):
                if w > 0 and (b % 3 or b // 3 >= npal):
                    bad_pal += 1
    print("bone fields outside their material palette: %d" % bad_pal)
    nl = [math.sqrt(sum(x * x for x in v[9:12])) for v in verts]
    print("weights sum %.5f..%.5f; bone fields %s (palette %d); normal len %.4f..%.4f"
          % (min(ws), max(ws), sorted(bones)[-3:], nu, min(nl), max(nl)))
    ok = not (want - got) and not (got - want) and not bad_idx and not bad_pal
    print("OK" if ok else "MISMATCH")


if __name__ == "__main__":
    main()
