#!/usr/bin/env python3
"""Cut a few events out of an MK: Armageddon sound bank into a small bank of their own (Deception's format;
Armageddon's .mbx / .msx already are).

An Armageddon arena names its music in `<x>_data` words 18, 19, 21, 22 (sound ids -> shell_jukebox events, the
115 MB jukebox bank holds every arena's tracks) and its ambience in word 20 (-1 = none), the same layout as
Deception's words 14..22 (src/recomp/arena.inc.c ar_music). Deception's arena music banks have 4 events
(0, 1 = start / loop, 2, 3), so event k of the new bank = the k-th listed Armageddon event. Event -1 = a silent track.

.mbx: u16 samples / tracks / events at 8 / 0xA / 0xC; offsets at 0x10: samples (36 bytes), ?, tracks (16 bytes
{0, 0, command count, index}, commands of track t follow those of t-1), commands (48 bytes, sample id at +0,
type byte at +8: 1 play, 2 envelope, 5 random (sample id = sub-table index), 7 end), event map (s16 track + 1).
.msx: u32 count at 4, entries at 0x34 {sid, offset, size, format record offset, ?, is_ram}; WAVEFORMATEX at
record + 20. Written samples are streamed (absolute offsets, 0x800-aligned).

usage: mka_music.py <sndsxbox dir> <bank> <out dir> <out name> <event,event,...>
"""
import os
import struct
import sys


def read_bank(mbx):
    nsm, ntr, nev = struct.unpack_from("<3H", mbx, 8)
    o_t, o_c, o_m = struct.unpack_from("<3I", mbx, 0x18)
    tracks, k = [], 0
    for t in range(ntr):
        n = struct.unpack_from("<I", mbx, o_t + 16 * t + 8)[0]
        tracks.append([list(struct.unpack_from("<12I", mbx, o_c + 48 * (k + c))) for c in range(n)])
        k += n
    emap = [struct.unpack_from("<h", mbx, o_m + 2 * e)[0] - 1 for e in range(nev)]
    return tracks, emap


def subset(mbx, msx, events):
    tracks, emap = read_bank(mbx)
    out_tracks = []
    for e in events:
        t = emap[e] if 0 <= e < len(emap) else -1
        cmds = [list(c) for c in tracks[t]] if t >= 0 else []
        for c in cmds:
            if (c[2] & 0xFF) == 5:
                raise ValueError("event %d uses a random container" % e)
        if not cmds or (cmds[-1][2] & 0xFF) != 7:
            end = [0] * 12
            end[2] = 7
            cmds.append(end)
        out_tracks.append(cmds)
    sids = sorted({c[0] for cmds in out_tracks for c in cmds if (c[2] & 0xFF) == 1 and c[0] not in (0, 0xFFFFFFFF)})
    out = bytearray(0x60)
    struct.pack_into("<2I3H", out, 0, 0xB, 0x13, len(sids), len(out_tracks), len(out_tracks))
    o_s = len(out)
    for s in sids:
        out += struct.pack("<9I", 0, 0, s, 0, 0, 0, 0, 0, 1)
    out += b"\0" * ((-len(out)) % 16)
    o_u = len(out)
    out += b"\0" * 0x40
    o_t = len(out)
    for i, cmds in enumerate(out_tracks):
        out += struct.pack("<4I", 0, 0, len(cmds), i)
    o_c = len(out)
    for cmds in out_tracks:
        for c in cmds:
            out += struct.pack("<12I", *c)
    out += b"\0" * ((-len(out)) % 16)
    o_m = len(out)
    out += struct.pack("<%dh" % len(out_tracks), *range(1, len(out_tracks) + 1))
    out += b"\0" * ((-len(out)) % 32)
    end = len(out)
    struct.pack_into("<7I", out, 0x10, o_s, o_u, o_t, o_c, o_m, end, end)
    # samples
    n = struct.unpack_from("<I", msx, 4)[0]
    base_ram = struct.unpack_from("<I", msx, 8)[0]
    ents = {}
    for i in range(n):
        sid, doff, dsz, roff, u, ram = struct.unpack_from("<6I", msx, 0x34 + 24 * i)
        ents[sid] = ((base_ram if ram else 0) + doff, dsz, msx[roff + 20:roff + 40])
    keep = [s for s in sids if s in ents]
    rec = 0x34 + 24 * len(keep)
    base = rec + 40 * len(keep)
    base += (-base) % 0x800
    hdr = bytearray(base)
    struct.pack_into("<III", hdr, 0, 0, len(keep), base)
    data = bytearray()
    for i, s in enumerate(keep):
        off, sz, fmt = ents[s]
        ro = rec + 40 * i
        struct.pack_into("<6I", hdr, 0x34 + 24 * i, s, base + len(data), sz, ro, 0, 0)
        hdr[ro + 20:ro + 40] = fmt
        data += msx[off:off + sz]
        data += b"\0" * ((-len(data)) % 0x800)
    return bytes(out), bytes(hdr) + bytes(data)


def cut(src_dir, bank, out_dir, name, events):
    mbx = open(os.path.join(src_dir, bank + ".mbx"), "rb").read()
    msx = open(os.path.join(src_dir, bank + ".msx"), "rb").read()
    a, b = subset(mbx, msx, events)
    os.makedirs(out_dir, exist_ok=True)
    open(os.path.join(out_dir, name + ".mbx"), "wb").write(a)
    open(os.path.join(out_dir, name + ".msx"), "wb").write(b)
    return len(b)


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) < 5:
        sys.exit(__doc__)
    print(cut(a[0], a[1], a[2], a[3], [int(x) for x in a[4].split(",")]))
