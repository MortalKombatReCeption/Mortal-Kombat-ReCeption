#!/usr/bin/env python3
"""An arena's own music from any audio file (WAV, OGG, MP3, FLAC: whatever mkd_pc's FFmpeg reads).

A stock music bank (music_tune_*) has 4 events: 0 = the fight music (intro sample, then a long loop), 1..3 = short
jingles. The bank made here: event 0 loops sample 0x20000001; events 1..3 play nothing. Its .msx holds a short
silent PCM sample under that id; mkd_pc plays the mod's replacement file instead (mods/<id>/audio/<bank>/0x20000001.*,
see MODDING_REFERENCE.md "Music and sounds"). The arena .ini then says  music = <stock name>  (whose bank id and sound
ids the arena's module uses) and  bank = <that bank id> <this bank>  (swapped while the arena is loaded).

  arena_music.py <out sndsxbox dir> <bank name>
"""
import os
import shutil
import struct
import sys

SID = 0x20000001
MUSIC_BANK = {'beetlelair': 0x0D, 'courtyard': 0x1A, 'kangtomb': 0x0C, 'livingforest': 0x18, 'nexus': 0x12,
              'portal': 0x19, 'thepit': 0x1B}           # stock music names (arena.ini music =) and their bank ids


def _f(v):
    return struct.unpack("<I", struct.pack("<f", v))[0]


def mbx():
    play = [SID, 0, 1 | (0 << 16), 0, 0, 0, _f(0.0), _f(0.0), _f(1.0), _f(0.0), _f(1.0), 0]   # type 1, repeat 0 = loop
    end = [0xFFFFFFFF, 0, 7, 0, 0, 0, _f(-1.0), 0, 0, 0, _f(1.0), 0]
    tracks = [[play, end], [end]]
    emap = [1, 2, 2, 2]                                         # event k -> track + 1
    out = bytearray(0x60)
    struct.pack_into("<2I3H", out, 0, 0xB, 0x13, 1, len(tracks), len(emap))
    o_s = len(out)
    out += struct.pack("<9I", 0, 0, SID, 0, 0, 0, 0, 0, 1)
    out += b"\0" * ((-len(out)) % 16)
    o_u = len(out)
    out += b"\0" * 0x40
    o_t = len(out)
    k = 0
    for cmds in tracks:
        out += struct.pack("<4I", 0, 0, len(cmds), k)
        k += len(cmds)
    o_c = len(out)
    for cmds in tracks:
        for m in cmds:
            out += struct.pack("<12I", *m)
    out += b"\0" * ((-len(out)) % 16)
    o_m = len(out)
    out += struct.pack("<%dh" % len(emap), *emap)
    out += b"\0" * ((-len(out)) % 32)
    end_ = len(out)
    struct.pack_into("<7I", out, 0x10, o_s, o_u, o_t, o_c, o_m, end_, end_)
    return bytes(out)


def msx(seconds=0.1, rate=48000):
    raw = b"\0" * (int(seconds * rate) * 4)
    rec = 0x34 + 24
    base = rec + 40
    base += (-base) % 0x800
    hdr = bytearray(base)
    struct.pack_into("<III", hdr, 0, 0, 1, base)
    struct.pack_into("<6I", hdr, 0x34, SID, base, len(raw), rec, 0, 0)
    struct.pack_into("<HHIIHHH", hdr, rec + 20, 1, 2, rate, rate * 4, 4, 16, 0)
    return bytes(hdr) + raw + b"\0" * ((-len(raw)) % 0x800)


def make(mod_dir, bank, audio_file):
    """write the bank into <mod>/files/sndsxbox and the audio as its replacement sample; -> audio path in the mod"""
    snd = os.path.join(mod_dir, "files", "sndsxbox")
    os.makedirs(snd, exist_ok=True)
    open(os.path.join(snd, bank + ".mbx"), "wb").write(mbx())
    open(os.path.join(snd, bank + ".msx"), "wb").write(msx())
    rep = os.path.join(mod_dir, "audio", bank)
    if os.path.isdir(rep):
        shutil.rmtree(rep)
    os.makedirs(rep)
    dst = os.path.join(rep, "0x%08x%s" % (SID, os.path.splitext(audio_file)[1].lower()))
    shutil.copyfile(audio_file, dst)
    return dst


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    os.makedirs(sys.argv[1], exist_ok=True)
    open(os.path.join(sys.argv[1], sys.argv[2] + ".mbx"), "wb").write(mbx())
    open(os.path.join(sys.argv[1], sys.argv[2] + ".msx"), "wb").write(msx())
