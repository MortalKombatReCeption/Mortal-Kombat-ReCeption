#!/usr/bin/env python3
"""Give an imported fighter a victory pose of its own game (player data field 78 = victory function).

usage: victory.py <fighter.ssf> <source.ssf> <into anim> <loop anim> <out.ssf> [--force]
  <source.ssf>  any .ssf holding the two records by name (MKDA <x>.ssf: V_<style>_into / _loop)
  <into anim>   `auto` = the first V_<x>_into / V_<x>_loop pair in <source.ssf>
  0x<id> 0x<id> anims already in the pack (Armageddon packs: 0x1b1 0x1b2 = main slots 33/34,
                mka_fighter.py puts Armageddon's victory items 58/59 there); <source.ssf> = -
A pack whose field 78 is already set (Deception, GameCube bosses, Midway's Raiden) is copied
unchanged unless --force.

Fighters without a victory function just stand in their stance at "<NAME> WINS". The script is
Midway's own legacy one, mkda_rayden_victory (mkda_rayden.ssf, chunk 2): set the win state, play
the intro (n14 0x1a2), wait for its end (n129), loop the second anim (n14 0x1a3 + n138), then idle.
Its two "start function" calls (Raiden's sparks, FF13 7 / FF13 4) become native 5 (empty) in place,
so the relative jump at its end keeps its target. The anims go into free main-anim slots.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces          # noqa: E402
import mka_convert  # noqa: E402
import mkd_model    # noqa: E402
import mko_write    # noqa: E402
import anim_swap    # noqa: E402
import add_special  # noqa: E402

DONOR = os.path.join(HERE, "..", "..", "orig", "mkd", "art", "mkda_rayden.ssf")
FIELD_VICTORY = 78
F = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]


def donor_words():
    d = open(DONOR, "rb").read()
    mk, m = add_special.main_module(d)
    return mko_write.function_words(m, m.func_index("mkda_rayden_victory"))


def frames(z):
    return struct.unpack_from("<I", z, 0x18)[0]


def auto_pair(srcs):
    names = list(srcs)
    for n in names:
        if n.startswith("V_") and n.endswith("_into.mka"):
            loop = (n[:-len("_into.mka")] + "_loop.mka")[:19]
            if loop in srcs:
                return n, loop
    raise SystemExit("no V_<x>_into / V_<x>_loop pair in the source")


def main():
    args = [a for a in sys.argv[1:] if a != "--force"]
    force = len(args) != len(sys.argv) - 1
    fp, sp, a_in, a_loop, outp = args[:5]
    d = open(fp, "rb").read()
    mk, m = add_special.main_module(d)
    pdi = next(k for k, p in enumerate(m.procs) if m.name(p[0]).endswith("_player_data"))
    at = 4 * (m.procs[pdi][2] + FIELD_VICTORY)
    old = struct.unpack_from("<I", m.data, at)[0]
    if old and not force:
        print("  victory function #%d already set: unchanged" % old)
        open(outp, "wb").write(d)
        return
    ak = add_special.main_anims(d, mk)
    sec = ces.top_chunks(d)[ak][1]
    items = ces.nested_items(sec)[1]
    rep, ids = {}, []
    if a_in.startswith("0x"):
        ids = [int(a_in, 16), int(a_loop, 16)]
        lens = []
        for i in ids:
            z = items[i - 0x190][2]
            if z[:3] != b"MKA":
                print("  main slot %d is empty: no victory pose" % (i - 0x190))
                open(outp, "wb").write(d)
                return
            lens.append(frames(z))
        n_in = lens[0]
        print("  pack anims 0x%x (%s, %d frames) / 0x%x (%s)" % (ids[0], mka_convert.name(items[ids[0] - 0x190][2]),
                                                                n_in, ids[1], mka_convert.name(items[ids[1] - 0x190][2])))
    else:
        srcs = anim_swap.anim_items(open(sp, "rb").read())
        if a_in == "auto":
            a_in, a_loop = auto_pair(srcs)
        free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0]
        for n in (a_in, a_loop):
            z = srcs[(n if n.lower().endswith(".mka") else n + ".mka")[:19]]
            if z[:4] == b"MKA1":
                z = mka_convert.retarget(mka_convert.convert(z))
            slot = free.pop(0)
            rep[slot] = z
            ids.append(0x190 + slot)
            print("  %s -> main slot %d (id 0x%x), %d frames" % (n, slot, 0x190 + slot, frames(z)))
        n_in = frames(rep[ids[0] - 0x190])
    w = donor_words()
    i = 0
    while w[i]:
        nat, argc = w[i], w[i + 1] & 0xFFFF
        a = i + 2
        if nat == 0xFF000013:
            w[i] = 5                                  # Raiden's sparks -> empty native, same length
        elif nat == 14 and w[a] in (0x1A2, 0x1A3):
            w[a] = ids[w[a] - 0x1A2]
        elif nat == 129 and w[a] == F(145.0):
            w[a] = F(max(1.0, n_in - 5.0))            # wait for the intro's end
        i = a + argc
    fn = m.add_func("da_victory", w, 0)
    struct.pack_into("<I", m.data, at, fn)
    print("  da_victory = function #%d (player data field %d was %d)" % (fn, FIELD_VICTORY, old))
    repl = {mk: m.build()}
    if rep:
        repl[ak] = mkd_model.rebuild_section(sec, rep)
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, repl))


if __name__ == "__main__":
    main()
