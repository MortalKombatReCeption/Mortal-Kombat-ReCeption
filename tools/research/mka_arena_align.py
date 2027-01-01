#!/usr/bin/env python3
"""Learn Armageddon -> Deception native numbers from the arenas both games ship (Sky Temple, Falling Cliffs,
Hell's Foundry, Netherbelly) plus every other script function the two discs share by name.

  mka_arena_align.py <MKA art dir> <Deception art dir> <out.json> [--all]

Like tools/mka/mka_align.py, but arguments are compared by SHAPE: data references (0x8000xxxx), string offsets and
function numbers differ between the two builds, so they count as "ref"; small integers and floats must match.
Functions are paired by name; instructions aligned with difflib on (argc, shape); every aligned native pair votes.
A pair is kept with >= 2 votes and >= 70% agreement, or 1 vote when the two instructions' arguments are identical
apart from refs. Output {"0x<mka word>": <deception native>, "_votes": {...}}; only words mk7x_*.json don't map
are written unless --all.
"""
import collections
import difflib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", x) for x in ("mka", "gc", "mkda", "ssf")]
import mka_align     # noqa: E402
import mk7_conv as mc  # noqa: E402


def shape(args):
    out = []
    for x in args:
        if x & 0x80000000 and (x & 0x7FFFFFFF) < 0x100000:
            out.append("ref")
        elif x < 0x10000:
            out.append(("i", x))
        else:
            f = struct.unpack("<f", struct.pack("<I", x))[0]
            out.append(("f", round(f, 3)) if abs(f) < 1e6 else ("w", x))
    return tuple(out)


def native(w):
    return w and w >= 0x18 and w < 0xFF000000


def main(a):
    art, xart, out = a[:3]
    A, D = mka_align.mka_funcs(art), mka_align.mkd_funcs(xart)
    votes = collections.defaultdict(collections.Counter)
    shared = set(A) & set(D)
    for name in shared:
        best = None
        for x in A[name]:
            for y in D[name]:
                sa = [(len(i[1]), shape(i[1]) if not native(i[0]) else len(i[1])) for i in x]
                sd = [(len(i[1]), shape(i[1]) if not (i[0] and i[0] < 0xFF000000) else len(i[1])) for i in y]
                sm = difflib.SequenceMatcher(None, sa, sd, autojunk=False)
                r = sm.ratio()
                if not best or r > best[0]:
                    best = (r, x, y, sm)
        if not best or best[0] < 0.5:
            continue
        r, x, y, sm = best
        for op, i0, i1, j0, j1 in sm.get_opcodes():
            if op == "equal" or (op == "replace" and i1 - i0 == j1 - j0):
                for k in range(i1 - i0):
                    wa, wd = x[i0 + k][0], y[j0 + k][0]
                    if native(wa) and wd and wd < 0xFF000000 and len(x[i0 + k][1]) == len(y[j0 + k][1]):
                        same = shape(x[i0 + k][1]) == shape(y[j0 + k][1])
                        votes[wa][wd] += 2 if (op == "equal" and same) else 1
    res, vv = {}, {}
    for k, c in votes.items():
        (v, n), tot = c.most_common(1)[0], sum(c.values())
        known = mc.NAT.get(k)
        if (n >= 2 and n >= 0.7 * tot) and (known is None or "--all" in a):
            res["%#x" % k] = v
            vv["%#x" % k] = [n, tot, mc.NAMES.get(str(v), "?"), known]
    print("%d shared function names; %d new native pairs" % (len(shared), len(res)))
    json.dump(dict(res, _votes=vv), open(out, "w"), indent=0, sort_keys=True)


if __name__ == "__main__":
    main(sys.argv[1:])
