#!/usr/bin/env python3
"""Give styles of a fighter pack a new name on the HUD (label picture, its texture name, its width).

usage: rename_style.py <fighter.ssf> <out.ssf> <module section>:<label section>=<NAME> ...
The picture is set in Deception's own lettering (label_font.py): lime, or silver for a weapon style.
The names on the select screen are the fighter's `styles =` line in roster.ini.
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf")]
import ces              # noqa: E402
import fighter_mod      # noqa: E402
import label_font       # noqa: E402
import mkd_model        # noqa: E402
import style_maker      # noqa: E402

ART = os.path.join(HERE, "..", "..", "orig", "mkd", "art")


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    d = open(sys.argv[1], "rb").read()
    T = ces.top_chunks(d)
    rep = {}
    for a in sys.argv[3:]:
        where, name = a.split("=", 1)
        ms, ls = (int(x) for x in where.split(":"))
        m = fighter_mod.module_at(d, ms)
        pi = next(k for k, p in enumerate(m.procs) if m.name(p[0]).endswith("_data")) + 1
        nf = m.proc_desc(pi)[1]
        data = list(struct.unpack_from("<%dI" % nf, m.data, 4 * m.procs[pi - 1][2]))
        old, silver = fighter_mod.mstr(m, data[3]), bool(data[1] or data[2])
        tga = "TGA_STYLE_" + re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")
        rep[ls], data[4] = style_maker.label_section(T[ls][1], tga, label_font.draw(ART, name.upper(), silver))
        data[3] = fighter_mod.add_string(m, tga)
        m.set_proc_words(pi, data, 1)
        rep[ms] = m.build()
        print("section %d: %s -> %s, %d pixels wide" % (ms, old, tga, data[4]))
    open(sys.argv[2], "wb").write(mkd_model.rebuild_ssf(d, rep))


if __name__ == "__main__":
    main()
