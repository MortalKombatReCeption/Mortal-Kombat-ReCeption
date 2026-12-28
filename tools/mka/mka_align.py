#!/usr/bin/env python3
"""Learn MK: Armageddon (Xbox) -> MK: Deception script native numbers from the two discs.

usage: mka_align.py <MKA Xbox art dir> <deception art dir> <out.json> [--report]

Both games ship many of the same script modules (hand-to-hand styles, effects, shared reactions).
Functions are paired by name, their instructions are aligned on (argument count, arguments) with
difflib, and every aligned pair votes for "MKA instruction word -> Deception code word". A pairing
is kept when it has at least 2 votes and at least 70% of the votes of that MKA word agree.
Output: {"0x<mka word>": <deception word>, ...} in the format of mk7x_natives.json (Deception word
= 1-based native index, or 0xFF0000xx for the core table), plus "_votes" with the counts.
"""
import collections
import difflib
import glob
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import gc_mko       # noqa: E402
import mk7          # noqa: E402
import mko_write    # noqa: E402
import mkx          # noqa: E402


def mka_funcs(art):
    out = collections.defaultdict(list)
    for p in sorted(glob.glob(os.path.join(art, "*.ssf"))):
        try:
            secs = gc_mko.ssf_sections(p)
        except Exception:
            continue
        for t, c in secs:
            if not gc_mko.is_module(c, "<"):
                continue
            try:
                m = mk7.parse(mkx.to_be(c))
                for f in m["funcs"]:
                    out[f["name"]].append([(n, tuple(a)) for w, n, hi, a in mk7.ins(m, f)])
            except Exception:
                pass
    return out


def mkd_funcs(art):
    out = collections.defaultdict(list)
    for p in sorted(glob.glob(os.path.join(art, "*.ssf"))):
        try:
            secs = gc_mko.ssf_sections(p)
        except Exception:
            continue
        for t, c in secs:
            if not gc_mko.is_module(c, "<"):
                continue
            try:
                m = mko_write.Module(c)
                for i in range(len(m.funcs)):
                    w = mko_write.function_words(m, i + 1)
                    ins, k = [], 0
                    while k < len(w) and w[k]:
                        argc = w[k + 1] & 0xFFFF
                        ins.append((w[k], tuple(w[k + 2:k + 2 + argc])))
                        k += 2 + argc
                    out[m.name(m.funcs[i][0])].append(ins)
            except Exception:
                pass
    return out


def align(A, D):
    votes = collections.defaultdict(collections.Counter)
    shared = 0
    for name in set(A) & set(D):
        shared += 1
        best = None
        for a in A[name]:
            for d in D[name]:
                sm = difflib.SequenceMatcher(None, [x[1] for x in a], [x[1] for x in d], autojunk=False)
                r = sm.ratio()
                if not best or r > best[0]:
                    best = (r, a, d, sm)
        r, a, d, sm = best
        if r < 0.3:
            continue
        for blk in sm.get_matching_blocks():
            for k in range(blk.size):
                votes[a[blk.a + k][0]][d[blk.b + k][0]] += 1
    return votes, shared


def main():
    art, xart, out = sys.argv[1:4]
    A, D = mka_funcs(art), mkd_funcs(xart)
    votes, shared = align(A, D)
    res, vv = {}, {}
    for k, c in votes.items():
        (v, n), tot = c.most_common(1)[0], sum(c.values())
        if n >= 2 and n >= 0.7 * tot:
            res["%#x" % k] = v
            vv["%#x" % k] = [n, tot]
    print("%d MKA functions, %d Deception functions, %d shared names; %d natives mapped" %
          (len(A), len(D), shared, len(res)))
    json.dump(dict(res, _votes=vv), open(out, "w"), indent=0, sort_keys=True)
    if "--report" in sys.argv:
        old = {int(k, 16): v for k, v in json.load(open(os.path.join(HERE, "mk7x_natives.json"))).items()}
        bad = [(k, v, res.get("%#x" % k)) for k, v in old.items() if "%#x" % k in res and res["%#x" % k] != v]
        print("hand-made entries: %d, learned agree on %d, disagree on %d %s" %
              (len(old), sum(1 for k, v in old.items() if res.get("%#x" % k) == v), len(bad), bad[:10]))


if __name__ == "__main__":
    main()
