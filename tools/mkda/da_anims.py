#!/usr/bin/env python3
"""MKDA fighter's special-move animations -> the same slots of the fighter's main anim section.
usage: da_anims.py <fighter.ssf> <mkda fighter.ssf> <out.ssf> [last slot, default 32]

Both games number these slots alike (0.. = the fighter's own moves, 20.. = what they do to the victim),
so Deception's scripts for the same fighter (add_special.py) find the right animation. Slots the MKDA
fighter doesn't use are emptied (they hold the template's moves).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mka_convert    # noqa: E402
import mkd_model      # noqa: E402
import add_special    # noqa: E402


def main(fp, sp, outp, last=32):
    d = open(fp, "rb").read()
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    T, S = ces.top_chunks(d), ces.top_chunks(open(sp, "rb").read())
    src = ces.nested_items(S[10][1])[1]
    items = ces.nested_items(T[ak][1])[1]
    rep = {}
    for i in range(last + 1):
        b = src[i][2]
        if b[:3] == b"MKA":
            rep[i] = mka_convert.retarget(b)
        elif len(items[i][2]):
            rep[i] = b""
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, {ak: mkd_model.rebuild_section(T[ak][1], rep)}))
    print("main anims: %d from MKDA" % sum(1 for x in rep.values() if x))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], *[int(x) for x in sys.argv[4:]])
