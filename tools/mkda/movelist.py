#!/usr/bin/env python3
"""Rewrite the in-game move list (pause menu) of a fighter .ssf.

usage: movelist.py <fighter.ssf> <spec.txt> <out.ssf>

The list is the main module's *_movelist proc: records {u32 category, name, 0, input, input, 0}
(name/inputs = strings). Category = fighting style slot 0-2, 3 = special moves. Input glyphs:
/ forward, : back, { down, ( up, + together, , then; buttons X Y A B, L = throw.

spec.txt lines (in order; '#' comments):
  copy <category> = <donor.ssf> <donor category>   all of the donor's entries of that category
  keep <category>                                  keep the fighter's own entries of a category
  move <category> <NAME> = <input>                 one entry
"""
import os
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mkd_model    # noqa: E402
import add_special  # noqa: E402


def entries(m):
    pi = next(i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_movelist"))
    p = m.procs[pi]
    ws = struct.unpack_from("<%dI" % (6 * p[3]), m.data, 4 * p[2])
    s = lambda w: bytes(m.s4c[w - 1:]).split(b"\0")[0].decode("latin1") if w else ""
    return pi + 1, [(ws[6 * i], s(ws[6 * i + 1]), s(ws[6 * i + 3]), s(ws[6 * i + 4])) for i in range(p[3])]


def main():
    src, spec, out = sys.argv[1:4]
    d = open(src, "rb").read()
    mk, m = add_special.main_module(d)
    pidx, own = entries(m)
    new = []
    for ln in open(spec):
        ln = ln.split("#", 1)[0].strip()
        if not ln:
            continue
        kw, rest = ln.split(None, 1)
        if kw == "keep":
            c = int(rest)
            new += [e for e in own if e[0] == c]
        elif kw == "copy":
            c, src2 = [x.strip() for x in rest.split("=", 1)]
            path, dc = src2.rsplit(None, 1)
            dk, dm = add_special.main_module(open(path, "rb").read())
            new += [(int(c),) + e[1:] for e in entries(dm)[1] if e[0] == int(dc)]
        elif kw == "move":
            left, inp = [x.strip() for x in rest.split("=", 1)]
            c, name = left.split(None, 1)
            new.append((int(c), name.upper(), inp, inp))
    cache = {}

    def sref(t):
        if t not in cache:
            cache[t] = add_special.add_string(m, t.encode("latin1"))
        return cache[t]
    words = []
    for c, name, i1, i2 in new:
        # field 4 is the buffer the game copies field 3 into and mirrors in place for a fighter on the right:
        # shared between moves it was mirrored several times (wrong arrows), so each move with a / or : gets its own
        buf = sref(i2)
        if "/" in i1 or ":" in i1:
            buf = len(m.s4c) + 1
            m.s4c += i1.encode("latin1") + b"\0"
            m.s4c += bytes(-len(m.s4c) % 4)
        words += [c, sref(name), 0, sref(i1), buf, 0]
    m.set_proc_words(pidx, words, len(new))
    open(out, "wb").write(mkd_model.rebuild_ssf(d, {mk: m.build()}))
    for c in sorted({e[0] for e in new}):
        print("category %d: %d moves" % (c, sum(1 for e in new if e[0] == c)))
    print("wrote", out)


if __name__ == "__main__":
    main()
