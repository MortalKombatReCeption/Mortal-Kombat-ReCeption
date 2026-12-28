"""Set or show a fighter pack's male flag (player data word 0, bit 0; the game says FINISH HIM when set,
FINISH HER when clear, 0x1BB900). Packs built before Dec 21 on Kitana's player data say HER for men.

    fix_gender.py <pack.ssf> [male|female] [--out <file>]     (no value: only show it)
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for d in ("../mkda", "../ssf", "../gc", "."):
    sys.path.insert(0, os.path.join(HERE, d))
import gc_mko      # noqa: E402
import mkd_model   # noqa: E402
import mko_write   # noqa: E402


def player_data(path):
    for k, (t, c) in enumerate(gc_mko.ssf_sections(path)):
        if c[:4] == b" CES":           # nested sections (models, textures, anims); modules start with their counts
            continue
        try:
            m = mko_write.Module(c)
        except Exception:
            continue
        for i, p in enumerate(m.procs):
            if m.name(p[0]).endswith("_player_data"):
                return k, m, 4 * p[2]
    raise SystemExit("no *_player_data in this pack")


def main(a):
    path, want = a[0], (a[1] if len(a) > 1 and not a[1].startswith("--") else None)
    out = a[a.index("--out") + 1] if "--out" in a else path
    d = open(path, "rb").read()
    k, m, at = player_data(path)
    v = struct.unpack_from("<I", m.data, at)[0]
    print("%s: %s (word 0 = 0x%X)" % (os.path.basename(path), "male" if v & 1 else "female", v))
    if want is None:
        return
    nv = (v & ~1) | (want == "male")
    if nv == v and out == path:
        return
    m.data = bytearray(m.data)
    struct.pack_into("<I", m.data, at, nv)
    open(out, "wb").write(mkd_model.rebuild_ssf(d, {k: m.build()}))
    print("  -> %s" % want)


if __name__ == "__main__":
    main(sys.argv[1:])
