#!/usr/bin/env python3
"""Cyrax's animated chest display (Deadly Alliance): the texture cyrax_anim_01 is one picture of an 8-frame
loop that DA's engine swapped in turn. This adds the 8 frames to the fighter's sh_ section as type-2 textures
CYRAX_LED0..7 (from body chunk 0) and CYRAX_APLED0..7 (chunk 1, the second colours); the body keeps its own
texture. The recomp binds frame (tick >> 3) & 7 whenever cyrax_anim_01 / ap_cyrax_anim_01 is bound
(recomp_host.c shim_rw_settex). Armageddon's Cyrax needs nothing: his sh_ already has CYR_CYRAX_ANIM_000..007.
(The model tiles that texture, UVs -2..2, so the frames can't share one atlas texture.)

usage: cyrax_leds.py <in.ssf> <out.ssf> da <mkda cyrax.ssf>
A pack without cyrax_anim_01 (Cyrax's human alternate costume) is copied unchanged.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mkda_tex       # noqa: E402
import add_special    # noqa: E402


def da_frames(src, k, name):
    """item indices of the named picture in chunk k of the DA file and the unnamed pictures of its size after it"""
    items = ces.nested_items(ces.top_chunks(src)[k][1])[1]
    out, size = [], None
    for i, (t, n, b) in enumerate(items):
        if not mkda_tex.is_texture(b):
            continue
        nm = ces.name_of(b)
        x = None
        if nm == name:
            x = mkda_tex.decode_mkda(b)
            out, size = [i], (x["w"], x["h"])
        elif out and not nm:
            x = mkda_tex.decode_mkda(b)
            if (x["w"], x["h"]) == size:
                out.append(i)
    return out


def main():
    inp, outp, mode, srcp = sys.argv[1:5]
    if mode != "da":
        raise SystemExit(__doc__)
    d = open(inp, "rb").read()
    src = open(srcp, "rb").read()
    T = ces.top_chunks(d)
    names = [ces.name_of(b) for k in (0, 1) if T[k][1][:4] == b" CES" for ty, n, b in add_special.sec_items(T[k][1]) if ty == 3]
    sh = [n for ty, n, b in add_special.sec_items(T[2][1])]
    cur = inp
    tmp = outp + ".leds"
    for k, (name, pre) in enumerate((("cyrax_anim_01", "CYRAX_LED"), ("ap_cyrax_anim_01", "CYRAX_APLED"))):
        if name not in names or pre + "0" in sh:
            continue
        fr = da_frames(src, k, name)
        if len(fr) < 2:
            print("  leds: chunk %d: %s has no frames" % (k, name))
            continue
        fr = (fr * 8)[:8]
        args = [sys.executable, os.path.join(HERE, "add_prop.py"), cur, srcp, str(k), "-", "-", tmp]
        for j, i in enumerate(fr):
            args += ["--mkda-tex", "%d:%s%d" % (i, pre, j)]
        subprocess.run(args, check=True, stdout=subprocess.DEVNULL)
        os.replace(tmp, outp)
        cur = outp
        print("  leds: %s -> %s0..7 (DA items %s)" % (name, pre, fr))
    if cur == inp:
        shutil.copyfile(inp, outp)


if __name__ == "__main__":
    main()
