#!/usr/bin/env python3
"""Put MK: Deadly Alliance animations into an MKD fighter pack under the names its scripts use.

usage: anim_swap.py <in_mkd.ssf> <mkda_source.ssf> <map.txt> <out.ssf>

map.txt: one "target_name = source_name" per line ('#' comments). target is an animation the
MKD pack already has (its scripts ask for it by name, e.g. DM_stance_club.mka); source is an
animation in the MKDA file (e.g. ABS_stance.mka). Names match on the first 19 characters, the
length the records store. The source is converted MKA1 -> MKA3 (tools/mkda/mka_convert.py),
renamed to the target, and per-character extra bones (Reptile's tail) are dropped.
The archive is rebuilt with mkd_model.rebuild_ssf. A fighter added through roster.ini needs
nothing else; a file that replaces a built-in fighter also needs build_fighter's _sections.ini
regenerated for the new layout.
"""
import os
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mka_convert  # noqa: E402
import mkd_model    # noqa: E402


def anim_items(d):
    """{name19: record} for every MKA record in an .ssf (either game)."""
    out = {}
    for k, c in ces.top_chunks(d):
        r = ces.nested_items(c) if c[:4] == b" CES" else None
        if not r:
            continue
        for t, x, b in r[1]:
            if b[:3] == b"MKA":
                out.setdefault(mka_convert.name(b)[:19], b)
    return out


def main():
    src_mkd, src_mkda, map_path, out_path = sys.argv[1:5]
    d = open(src_mkd, "rb").read()
    srcs = anim_items(open(src_mkda, "rb").read())
    pairs = []
    for ln in open(map_path):
        ln = ln.split("#", 1)[0].strip()
        if "=" in ln:
            a, b = [x.strip() for x in ln.split("=", 1)]
            pairs.append((a, b))
    want = {a[:19]: b for a, b in pairs}
    done = set()
    repl = {}
    for ci, (k, c) in enumerate(ces.top_chunks(d)):
        r = ces.nested_items(c) if c[:4] == b" CES" else None
        if not r:
            continue
        rep = {}
        for ii, (t, x, b) in enumerate(r[1]):
            if b[:3] != b"MKA":
                continue
            nm = mka_convert.name(b)
            src = want.get(nm[:19])
            if src is None:
                continue
            z = srcs.get(src[:19])
            if z is None:
                print("  source animation not found:", src)
                continue
            rep[ii] = mka_convert.retarget(z, nm)
            done.add(nm[:19])
            print("  [%d] %-20s <- %s (%d frames)" % (ci, nm, src, int.from_bytes(z[0x18:0x1C], "little")))
        if rep:
            repl[ci] = mkd_model.rebuild_section(c, rep)
    for a, b in pairs:
        if a[:19] not in done:
            print("  target not in the pack:", a)
    open(out_path, "wb").write(mkd_model.rebuild_ssf(d, repl))
    print("wrote", out_path)


if __name__ == "__main__":
    main()
