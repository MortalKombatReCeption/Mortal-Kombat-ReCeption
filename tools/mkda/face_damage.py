#!/usr/bin/env python3
"""Give an imported fighter his own bruised faces.
usage: face_damage.py <fighter.ssf> <mkda body.ssf> <mkda main.ssf> <mkda alt.ssf | -> <out.ssf>

Both games swap the texture of the face material for one of three damaged ones as the fight goes on. The
item FACEDAM is {3, index of the first one among the section's type-3 textures, 0}; the face material is
found by its texture's name, kept in the fighter's player data (field 2 main costume, 20 its second
colours, 11 alternate costume, 22 its second colours). An imported fighter had Drahmin's name ("dface")
there, so his face never changed. <body.ssf> = the file whose body this pack has (main or alternate).
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import add_special    # noqa: E402
import mkda_tex       # noqa: E402
import mkd_model      # noqa: E402
import build_fighter  # noqa: E402


# face texture names in MKDA's costume records (some faces are the wrong size for the guess below)
KNOWN = set("""apbrc_head altbrc_head brc_head altsz_face sz_head dface alt_vamp_damage vamp_damage ap_face face hi-face jc_face
m_face qhead apaltfr_face apfr_face altfr_face fr_face sb_face apalthh_head2 aphh_head2 althh_head2 hh_head2 ap_cyrax_head
alt_cyrax_face cyrax_head blindalt_face apaltlm_face aplm_face lmface_256 lm_face kl_face apaltstface shangtsungface altstface
shangtsungtexture3 jx_face alt_face sc_face""".split())


def faces(path):
    """MKDA file -> per colour set (normal, second): (face texture name, the 3 damaged textures) or None"""
    out = []
    for c in build_fighter.body_chunks(ces.top_chunks(open(path, "rb").read())):
        items = ces.nested_items(c)[1]
        tx = [mkda_tex.decode_mkda(b) | {"name": ces.name_of(b) or ""} for t, x, b in items if mkda_tex.is_texture(b)]
        best = None
        for t, x, b in items:
            if len(b) != 12:
                continue
            n, first, z = struct.unpack("<3I", b)
            dam = tx[first:first + n]
            if n != 3 or len(dam) != 3 or any(d["name"] for d in dam):
                continue                 # animated textures (Cyrax's display, Blaze) use the same record
            cand = [f for f in tx if f["name"] and (f["w"], f["h"]) == (dam[0]["w"], dam[0]["h"])]

            def diff(f):                 # the face is the named texture closest to its damaged copy
                p, q, r = 0, dam[0], f
                for k in range(0, f["w"] * f["h"], 7):
                    a, b2 = 4 * q["pixels"][k], 4 * r["pixels"][k]
                    p += sum(abs(q["palette"][a + j] - r["palette"][b2 + j]) for j in range(3))
                return p
            known = [f for f in tx if f["name"].lower() in KNOWN]
            if len(known) == 1:
                cand = known
            if cand:
                best = (cand[0] if len(cand) == 1 else min(cand, key=diff), dam)
        out.append(best)
    return out


def main():
    inp, body, mainf, altf, outp = sys.argv[1:6]
    d = open(inp, "rb").read()
    T = ces.top_chunks(d)
    f = {p: faces(p) for p in {body, mainf, altf} if p != "-"}
    rep = {}
    own = f[body]
    for ci in (0, 1):
        if not own[ci]:
            continue
        items = add_special.sec_items(T[ci][1])
        slots = [i for i, (t, n, b) in enumerate(items) if t == 3 and "DAMAGE" in n]
        r = {i: mkda_tex.encode_mkd(x) for i, x in zip(slots, own[ci][1])}
        rep[ci] = mkd_model.rebuild_section(T[ci][1], r)
    k, m = add_special.main_module(d)
    pd = [i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_player_data")][0]
    widx = m.procs[pd][2]
    done = []
    for field, path, ci in ((2, mainf, 0), (20, mainf, 1), (11, altf, 0), (22, altf, 1)):
        if path == "-" and field in (2, 20):
            continue                     # built-in fighter: Midway's own name
        hit = f[path if path in f else mainf][ci]      # no alternate costume: START shows the main one
        off = add_string(m, hit[0]["name"]) if hit else 0
        struct.pack_into("<I", m.data, 4 * (widx + field), off)
        done.append(hit[0]["name"] if hit else "-")
    rep[k] = m.build()
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, rep))
    print("face damage: %s" % ", ".join(done))


def add_string(m, s):
    s = s.encode("latin1")
    i = (b"\0" + bytes(m.s4c)).find(b"\0" + s + b"\0")
    if i >= 0:
        return i + 1
    off = len(m.s4c) + 1
    m.s4c += s + b"\0"
    while len(m.s4c) % 4:
        m.s4c += b"\0"
    return off


if __name__ == "__main__":
    main()
