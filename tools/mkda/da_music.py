#!/usr/bin/env python3
"""MK: Deadly Alliance sound bank (.mbx / .msx) -> MK: Deception bank the PC player reads (music, ambience).

DA .mbx (version 0x13 like Deception's, header word 0 = 6): u16 n_samples / n_tracks / n_events at 8 / 0xA / 0xC,
offsets at 0x10.. (0x18 track table, 0x1C commands, 0x20 event map). Track table = 8 bytes per track
{u32 command count, u32 index}; commands are 44 bytes {u32 sample id, u8 type, u8, u16 repeat, f32 delay before
this command, 2 x u32, u32 loop point?, f32 volume, f32 pan, f32 pitch, 2 x u32}; event map = s16 track + 1.
Deception's .mbx (audio_sdl.c, CLAUDE.md C): track table 16 bytes {0, 0, count, index}, 48-byte commands
{sample id, 0, type word, .., f32 delay at +24, volume +32, pan +36, pitch +40}.
Only play (1) and end (7) commands are kept (DA's type-2 envelopes are dropped).
DA .msx: {1, count, ...}, entries {sid, offset, size} at 0x18, each sample a RIFF WAVE (Xbox ADPCM 0x69).
Written .msx: Deception layout, samples streamed (absolute, 0x800-aligned), ADPCM data unchanged.

usage: da_music.py <da bank dir> <da bank> <out dir> <out name> [event order, e.g. 0,3,1,2]
  event order: Deception event k plays DA event order[k] (Deception's arena music banks have 4 events).
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mkda_audio    # noqa: E402


def convert_mbx(d, order=None):
    nsm, ntr, nev = struct.unpack_from("<3H", d, 8)
    o_trk, o_cmd, o_map = struct.unpack_from("<3I", d, 0x18)
    tracks, k = [], 0
    for t in range(ntr):
        cnt = struct.unpack_from("<I", d, o_trk + 8 * t)[0]
        cmds = []
        for c in range(cnt):
            w = struct.unpack_from("<11I", d, o_cmd + 44 * (k + c))
            typ = w[1] & 0xFF
            if typ not in (1, 7):
                continue
            m = [0] * 12
            m[0], m[2], m[6] = w[0], w[1], w[2]
            m[8], m[9], m[10] = w[6], w[7], w[8]
            cmds.append(m)
        k += cnt
        tracks.append(cmds)
    emap = [struct.unpack_from("<h", d, o_map + 2 * e)[0] for e in range(nev)]
    if order:
        emap = [emap[i] for i in order]
    sids = sorted({m[0] for cmds in tracks for m in cmds if m[0] not in (0, 0xFFFFFFFF)})
    out = bytearray(0x60)
    struct.pack_into("<2I3H", out, 0, 0xB, 0x13, len(sids), len(tracks), len(emap))
    o_s = len(out)
    for s in sids:
        out += struct.pack("<9I", 0, 0, s, 0, 0, 0, 0, 0, 1)
    out += b"\0" * ((-len(out)) % 16)
    o_u = len(out)
    out += b"\0" * 0x40
    o_t = len(out)
    for i, cmds in enumerate(tracks):
        out += struct.pack("<4I", 0, 0, len(cmds), i)
    o_c = len(out)
    for cmds in tracks:
        for m in cmds:
            out += struct.pack("<12I", *m)
    out += b"\0" * ((-len(out)) % 16)
    o_m = len(out)
    out += struct.pack("<%dh" % len(emap), *emap)
    out += b"\0" * ((-len(out)) % 32)
    end = len(out)
    struct.pack_into("<7I", out, 0x10, o_s, o_u, o_t, o_c, o_m, end, end)
    return bytes(out)


def convert_msx(m):
    ents = mkda_audio.entries(m)
    n = len(ents)
    rec = 0x34 + 24 * n
    rsz = 20 + 20
    base = rec + rsz * n
    base += (-base) % 0x800
    hdr = bytearray(base)
    struct.pack_into("<III", hdr, 0, 0, n, base)
    data = bytearray()
    for i, (sid, raw, rate, ch, tag) in enumerate(ents):
        ro = rec + rsz * i
        struct.pack_into("<6I", hdr, 0x34 + 24 * i, sid, base + len(data), len(raw), ro, 0, 0)
        if tag == 0x69:
            struct.pack_into("<HHIIHHHH", hdr, ro + 20, 0x69, ch, rate, rate * 36 * ch // 64, 36 * ch, 4, 2, 64)
        else:
            struct.pack_into("<HHIIHHH", hdr, ro + 20, tag, ch, rate, rate * 2 * ch, 2 * ch, 16, 0)
        data += raw
        data += b"\0" * ((-len(data)) % 0x800)
    return bytes(hdr) + bytes(data)


def convert(src_dir, bank, out_dir, name, order=None):
    mbx = open(os.path.join(src_dir, bank + ".mbx"), "rb").read()
    msx = open(os.path.join(src_dir, bank + ".msx"), "rb").read()
    os.makedirs(out_dir, exist_ok=True)
    open(os.path.join(out_dir, name + ".mbx"), "wb").write(convert_mbx(mbx, order))
    open(os.path.join(out_dir, name + ".msx"), "wb").write(convert_msx(msx))


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) < 4:
        sys.exit(__doc__)
    convert(a[0], a[1], a[2], a[3], [int(x) for x in a[4].split(",")] if len(a) > 4 else None)
