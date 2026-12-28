#!/usr/bin/env python3
"""Replace animation records of an MKD fighter .ssf by name with records from any .ssf (MKDA or
MKD), optionally adding a type-6 event track on bone 0.

usage: anim_replace.py <fighter.ssf> <map.txt> <out.ssf>
map.txt lines:   <target name in the pack> = <source name> @ <source.ssf> [events=f:v,f:v,...]
  e.g. F_kanoball_a.mka = F_reptile_ball_into @ reptile.ssf events=0:10,5:-1,10:10
The record keeps its slot (anim ids are slots), so the scripts that play the target now play the
source. Type 6 = event/marker track, 12 bytes = 3 keys {u16 frame, i16 value}; Kira's roll native
(n239) waits for these markers (F_kanoball_a: 0:10,5:-1,11:10; F_kanoball_c: 0:-1,22:7,49:-1)
and never finishes with an anim that lacks them.
"""
import os
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mkd_model    # noqa: E402
import mka_convert  # noqa: E402
import anim_swap    # noqa: E402


def add_events(z, keys):
    """MKA3 record -> same record with a type-6 track on bone 0 (first in the table)."""
    data = b"".join(struct.pack("<Hh", f, v) for f, v in keys)
    trk = mka_convert.tracks(z)
    n = len(trk) - 1
    t0 = 0x3C
    first_data = trk[0][2]
    head = bytearray(z[:t0])
    struct.pack_into("<I", head, 0x1C, n + 1)
    struct.pack_into("<I", head, 0x20, struct.unpack_from("<I", z, 0x20)[0] + mka_convert.TYPE_SIZE[6])
    shift = 12 + len(data)
    table = struct.pack("<3I", 6, 0, first_data + 12) + b"".join(
        struct.pack("<3I", t, b, o + shift) for t, b, o in trk)
    between = z[t0 + 12 * (n + 1):first_data]        # gap between table and data (usually none)
    return bytes(head + table + between + data + z[first_data:])


def main():
    fp, mp, outp = sys.argv[1:4]
    d = open(fp, "rb").read()
    cache = {}
    want = {}
    for ln in open(mp):
        ln = ln.split("#", 1)[0].strip()
        if not ln:
            continue
        tgt, rest = [x.strip() for x in ln.split("=", 1)]
        # "<source> @ <file> [events=...]"; the file path may contain spaces (game folders do)
        src, path = [x.strip() for x in rest.split("@", 1)]
        ev = None
        if " events=" in path:
            path, evs = path.rsplit(" events=", 1)
            path = path.strip()
            ev = [tuple(int(x) for x in kv.split(":")) for kv in evs.strip().split(",")]
        if path not in cache:
            cache[path] = anim_swap.anim_items(open(path, "rb").read())
        z = cache[path].get(src[:19])
        if z is None:
            raise SystemExit("no animation %s in %s" % (src, path))
        z = mka_convert.retarget(z, tgt)
        if ev:
            z = add_events(z, ev)
        want[tgt[:19]] = z
    repl = {}
    done = set()
    for ci, (k, c) in enumerate(ces.top_chunks(d)):
        r = ces.nested_items(c) if c[:4] == b" CES" else None
        if not r:
            continue
        rep = {i: want[mka_convert.name(b)[:19]] for i, (t, x, b) in enumerate(r[1])
               if b[:3] == b"MKA" and mka_convert.name(b)[:19] in want}
        if rep:
            repl[ci] = mkd_model.rebuild_section(c, rep)
            for i in rep:
                done.add(mka_convert.name(r[1][i][2])[:19])
                print("  [%d] slot %d %s <- %d frames" % (ci, i, mka_convert.name(r[1][i][2]), struct.unpack_from("<I", rep[i], 0x18)[0]))
    for t in want:
        if t not in done:
            print("  target not in the pack:", t)
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, repl))
    print("wrote", outp)


if __name__ == "__main__":
    main()
