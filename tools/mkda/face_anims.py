#!/usr/bin/env python3
"""Give an imported MKDA fighter MKDA's own face poses (Reptile: rest, blink, grin, pain, psychotic, snarl,
breathe_01..05 = face indices 0..10, the same order as Deception's <x>_rest / _blink / _grin / _pain ...).
Deception's face table is the fighter's main anim slots 48.. (type-5 keys on bone 0x10 pick index k = slot
48 + k); the legacy packs leave them empty, so face keys did nothing (Reptile's tongue never came out in
his head-bite fatality: DA's grin / pain poses push it ~0.2 m out of the mouth). Tracks of bones 48-57 are
kept: the fighter's *_bones table maps them to its face nodes (Reptile: 0x1..0xA; the tongue is 0x3..0x5).

usage: face_anims.py <in.ssf> <out.ssf> <mkda fighter.ssf> [main anim section]
The section defaults to the first anim section whose slots 48..58 are all empty.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mka_convert    # noqa: E402
import mkd_model      # noqa: E402

ORDER = ["rest", "blink", "grin", "pain", "psychotic", "snarl", "breathe_01", "breathe_02", "breathe_03",
         "breathe_04", "breathe_05"]


def main():
    inp, outp, srcp = sys.argv[1:4]
    want = int(sys.argv[4]) if len(sys.argv) > 4 else None
    d = open(inp, "rb").read()
    src = open(srcp, "rb").read()
    faces = {}
    for t, c in ces.top_chunks(src):
        if c[:4] != b" CES":
            continue
        for tt, x, b in ces.nested_items(c)[1]:
            if b[:3] == b"MKA":
                nm = mka_convert.name(b)
                rest = nm.split("_", 1)[1] if "_" in nm else ""
                rest = rest[:-4] if rest.endswith(".mka") else rest.rstrip(".m").rstrip(".")
                for k, f in enumerate(ORDER):
                    if rest and f.startswith(rest) and len(rest) >= min(len(f), 5) and not nm.startswith(("F_", "FT_", "R_")):
                        faces.setdefault(k, b)
    if not faces:
        print("  faces: none in %s" % srcp)
        open(outp, "wb").write(d)
        return
    T = ces.top_chunks(d)
    sec = want
    if sec is None:
        for k, (t, c) in enumerate(T):
            if c[:4] != b" CES":
                continue
            it = ces.nested_items(c)[1]
            if len(it) > 58 and any(b[:3] == b"MKA" for tt, x, b in it) and all(not it[i][2] for i in range(48, 59)):
                sec = k
                break
    if sec is None:
        raise SystemExit("no anim section with free face slots 48..58")
    rep = {48 + k: mka_convert.retarget(b, keep=lambda bone: 48 <= bone <= 57) for k, b in faces.items()}
    new = mkd_model.rebuild_section(T[sec][1], rep)
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, {sec: new}))
    print("  faces: %d poses into section %d slots 48..%d" % (len(rep), sec, 48 + max(faces)))


if __name__ == "__main__":
    main()
