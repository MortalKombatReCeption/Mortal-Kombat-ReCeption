#!/usr/bin/env python3
"""Read MK sound banks (.msx) of both games, decode Xbox IMA ADPCM, write WAVs.

MKDA .msx: u32 1, u32 count, u32 ?, u32 0, u32 data size, u32 0, then count x {u32 sid, u32 offset,
u32 size} from 0x18; each sample is a complete RIFF WAVE file (fmt 0x69 Xbox ADPCM, mono 22050 Hz,
36-byte blocks of 64 samples) - decode from its data chunk, not from the RIFF header.
MKD  .msx: count at 0x04, RAM data base at 0x08, entries at 0x34 + 24 i {sid, data off, size,
WAVEFORMATEX off (- 20), ?, is_ram}; data offset = (is_ram ? base : 0) + off (CLAUDE.md C).

usage: mkda_audio.py wav <bank.msx> <index> <out.wav>
       mkda_audio.py list <bank.msx>
"""
import struct
import sys
import wave

STEP = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66,
        73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408,
        449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
        2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630,
        9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767]
IDX = [-1, -1, -1, -1, 2, 4, 6, 8]


def adpcm_mono(data):
    """Xbox IMA ADPCM mono: per 36-byte block int16 predictor, u8 index, pad, 32 bytes (64 nibbles)."""
    out = []
    for b in range(0, len(data) - 35, 36):
        pred, idx = struct.unpack_from("<hB", data, b)
        idx = min(idx, 88)
        for byte in data[b + 4:b + 36]:
            for nib in (byte & 15, byte >> 4):
                step = STEP[idx]
                diff = step >> 3
                if nib & 1: diff += step >> 2
                if nib & 2: diff += step >> 1
                if nib & 4: diff += step
                pred = max(-32768, min(32767, pred - diff if nib & 8 else pred + diff))
                idx = max(0, min(88, idx + IDX[nib & 7]))
                out.append(pred)
    return out


def riff(sid, b):
    """MKDA samples are complete RIFF WAVE files (fmt 0x69 Xbox ADPCM): decode from their data chunk."""
    if b[:4] != b"RIFF":
        return (sid, b, 22050, 1, 0x69)
    p, tag, ch, rate, data = 12, 0x69, 1, 22050, b""
    while p + 8 <= len(b):
        cid, sz = b[p:p + 4], struct.unpack_from("<I", b, p + 4)[0]
        if cid == b"fmt ":
            tag, ch, rate = struct.unpack_from("<HHI", b, p + 8)
        elif cid == b"data":
            data = b[p + 8:p + 8 + sz]
        p += 8 + sz + (sz & 1)
    return (sid, data, rate, ch, tag)


def entries(m):
    """[(sid, data bytes, rate, channels, format tag)]"""
    if struct.unpack_from("<I", m, 0)[0] == 1 and struct.unpack_from("<I", m, 0xC)[0] == 0:
        n = struct.unpack_from("<I", m, 4)[0]
        out = []
        for i in range(n):
            sid, off, sz = struct.unpack_from("<3I", m, 0x18 + 12 * i)
            if sz:
                out.append(riff(sid, m[off:off + sz]))
        return out
    n, base = struct.unpack_from("<2I", m, 4)
    out = []
    for i in range(n):
        sid, off, sz, roff, _, ram = struct.unpack_from("<6I", m, 0x34 + 24 * i)
        if roff + 28 > len(m) or sz == 0:
            continue
        tag, ch, rate = struct.unpack_from("<HHI", m, roff + 20)
        o = (base if ram else 0) + off
        out.append((sid, m[o:o + sz], rate, ch, tag))
    return out


def pcm(entry):
    sid, data, rate, ch, tag = entry
    if tag == 0x69 and ch == 1:
        return adpcm_mono(data), rate
    if tag == 0x69 and ch == 2:   # interleaved 72-byte blocks: take the left channel
        left = b"".join(data[b:b + 36] for b in range(0, len(data) - 71, 72))
        return adpcm_mono(left), rate
    if tag == 1:
        s = struct.unpack("<%dh" % (len(data) // 2), data[:len(data) // 2 * 2])
        return list(s[::ch]), rate
    raise ValueError("format 0x%x" % tag)


def write_wav(path, samples, rate):
    w = wave.open(path, "wb")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(rate)
    w.writeframes(struct.pack("<%dh" % len(samples), *samples))
    w.close()


if __name__ == "__main__":
    cmd = sys.argv[1]
    m = open(sys.argv[2], "rb").read()
    E = entries(m)
    if cmd == "list":
        for i, e in enumerate(E):
            print(i, hex(e[0]), len(e[1]), e[2], e[3], hex(e[4]))
    elif cmd == "wav":
        s, r = pcm(E[int(sys.argv[3])])
        write_wav(sys.argv[4], s, r)
