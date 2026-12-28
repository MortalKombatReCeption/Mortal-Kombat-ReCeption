#!/usr/bin/env python3
"""Pair MKDA script modules (kind-7 chunks of MKDA artxbox/*.ssf) with Midway's MKD conversions
(modules in orig/mkd/art/mkda_*.ssf) by shared function names. Saves a pickle of
[{'a': (file, chunk, raw bytes), 'b': (file, chunk, raw bytes), 'common': n}] for translator tests.
usage: style_corpus.py <mkda artxbox dir> <out.pkl>   (run from repo root)"""
import sys, glob, pickle, os
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces, mko, mkda_vm

def mkd_modules():
    out = []
    for path in sorted(glob.glob("orig/mkd/art/mkda_*.ssf")):
        d = open(path, "rb").read()
        for k, (t, c) in enumerate(ces.top_chunks(d)):
            if c[:4] == b" CES" or len(c) < 0x20:
                continue
            try:
                m = mko.parse(c)
            except Exception:
                continue
            if m["funcs"] and m["hdr"][0] < 3000 and sum(m["hdr"][1:6]) + m["hdr"][7] <= len(c):
                out.append((os.path.basename(path), k, bytes(c), set(n for n, o, x in m["funcs"])))
    return out

def mkda_modules(dirp):
    out = []
    for path in sorted(glob.glob(dirp + "/*.ssf")):
        b = os.path.basename(path)
        if b.startswith(("Journey", "journey", "alt_")):
            continue
        d = open(path, "rb").read()
        try:
            tops = ces.top_chunks(d)
        except Exception:
            continue
        for k, (t, c) in enumerate(tops):
            if t != 7:
                continue
            try:
                m = mkda_vm.parse(c)
            except Exception:
                continue
            if m["funcs"]:
                out.append((b, k, bytes(c), set(n for n, o in m["funcs"])))
    return out

B = mkd_modules(); A = mkda_modules(sys.argv[1])
pairs = []
for a in A:
    best = max(B, key=lambda b: len(a[3] & b[3]))
    n = len(a[3] & best[3])
    if n >= 3:
        pairs.append({"a": a[:3], "b": best[:3], "common": n, "na": len(a[3]), "nb": len(best[3])})
for p in pairs:
    print("%-16s %2d -> %-22s %2d  common %3d / %3d / %3d" % (p["a"][0], p["a"][1], p["b"][0], p["b"][1], p["common"], p["na"], p["nb"]))
pickle.dump(pairs, open(sys.argv[2], "wb"))
