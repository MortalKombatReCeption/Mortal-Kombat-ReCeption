#!/usr/bin/env python3
"""MK: Deception GameCube sound banks (.mbg / .msg) -> Xbox banks (.mbx / .msx) the PC player reads.

.mbg = the Xbox .mbx layout, big-endian (version 0x11 vs 0x13):
  header u32 0 (0xB), u32 4 (version), u16 8/0xA (n_trk) /0xC (n_ev) /0xE, u32 0x10..0x2C offsets
  (0x18 track table, 0x1C commands, 0x20 event map); track table 16 bytes per track (u32 +8 =
  command count; GC fills +0 with 0x200F0000+t, Xbox 0); 48-byte commands {u32 sample id, u32
  (GC 0xFFFFFFFF, Xbox 0), u8 type, u8, u16 repeat, u32 x 9 (floats from +0x18)}; event map = s16
  track+1 per event. An "end" command (type 7) has sample id 0xFFFFFFFF on the Xbox.
.msg = sample container: u32 count at 4, u32 RAM data base at 8, 48-byte entries at 0x4C {u32 sample
  id, u32 data offset, u32 data size, u32 info offset (file), u32 info size 0x4E, u32 is_ram, ...};
  data offset = file offset for streamed samples (is_ram 0, e.g. announcr), base + offset for RAM
  samples (is_ram 1: every fighter / c_ bank); info = Nintendo DSP-ADPCM
  header variant: +0 channels?, +8 sample rate, +0x14 end nibble address, +0x18 start nibble (2),
  +0x20 16 x s16 coefficients, +0x42 initial predictor/scale, +0x44/+0x46 history.
Output .msx: u32 count at 4, u32 data base at 8, 24-byte entries at 0x34 {sample id, data offset
(relative to base, RAM sample), size, record offset, 0, 1}, record = 20 bytes + WAVEFORMATEX (PCM16
mono). Sample ids are kept as the GameCube ones (the converted .mbx uses them too).

usage: gc_audio.py bank <gc snd dir> <bank> <out dir>          -> <out>/<bank>.mbx/.msx
       gc_audio.py event <gc snd dir> <bank> <event> <out.wav>  -> the event's first sample
       gc_audio.py list <gc snd dir> <bank>                     -> events and their samples
"""
import os
import struct
import sys
import wave


def u32(d, o, e=">"):
    return struct.unpack_from(e + "I", d, o)[0]


# ------------------------------------------------------------------ DSP-ADPCM
def dsp_decode(data, info):
    coefs = struct.unpack_from(">16h", info, 0x20)
    end = u32(info, 0x14)
    start = u32(info, 0x18)
    nsamp = (end // 16) * 14 + max(0, end % 16 - 2) + 1 - ((start // 16) * 14 + start % 16 - 2)
    h1, h2 = struct.unpack_from(">hh", info, 0x44)
    out = []
    for f in range(len(data) // 8):
        ps = data[8 * f]
        scale = 1 << (ps & 15)
        c1, c2 = coefs[2 * (ps >> 4 & 7)], coefs[2 * (ps >> 4 & 7) + 1]
        for k in range(14):
            b = data[8 * f + 1 + k // 2]
            n = (b >> 4) if k % 2 == 0 else (b & 15)
            if n >= 8:
                n -= 16
            s = ((n * scale) << 11) + 1024 + c1 * h1 + c2 * h2
            s >>= 11
            s = -32768 if s < -32768 else 32767 if s > 32767 else s
            h2, h1 = h1, s
            out.append(s)
            if len(out) >= nsamp:
                return out
    return out


def read_msg(path):
    """{sample id: (rate, [int16])}"""
    d = open(path, "rb").read()
    n = u32(d, 4)
    base = u32(d, 8)          # RAM-resident samples: data offset relative to this (like the Xbox .msx)
    out = {}
    for i in range(n):
        o = 0x4C + 0x30 * i
        sid, doff, dsz, ioff, isz, ram = struct.unpack_from(">6I", d, o)
        if not dsz or isz < 0x48:
            continue
        if ram:
            doff += base
        info = d[ioff:ioff + isz]
        out[sid] = (u32(info, 8), dsp_decode(d[doff:doff + dsz], info))
    return out


# ------------------------------------------------------------------ banks
class Mbg:
    def __init__(self, d):
        self.d = d
        self.n_trk, self.n_ev = struct.unpack_from(">HH", d, 0x0A)
        self.off_trk, self.off_cmd, self.off_map = struct.unpack_from(">3I", d, 0x18)
        self.trk_off = []
        o = self.off_cmd
        for t in range(self.n_trk):
            self.trk_off.append(o)
            o += 48 * u32(d, self.off_trk + 16 * t + 8)

    def track_of(self, ev):
        return struct.unpack_from(">h", self.d, self.off_map + 2 * ev)[0] - 1

    def commands(self, t):
        n = u32(self.d, self.off_trk + 16 * t + 8)
        return [self.d[self.trk_off[t] + 48 * c:self.trk_off[t] + 48 * c + 48] for c in range(n)]

    def samples_of(self, ev):
        t = self.track_of(ev)
        if t < 0:
            return []
        return [u32(c, 0) for c in self.commands(t) if c[8] == 1]

    def to_xbox(self):
        d = self.d
        out = bytearray(len(d))
        for o in range(0, len(d) - 3, 4):           # default: every word swapped
            out[o:o + 4] = d[o:o + 4][::-1]
        struct.pack_into("<II", out, 0, u32(d, 0), 0x13)
        struct.pack_into("<4H", out, 8, *struct.unpack_from(">4H", d, 8))
        for t in range(self.n_trk):
            struct.pack_into("<I", out, self.off_trk + 16 * t, 0)
            for c in range(u32(d, self.off_trk + 16 * t + 8)):
                o = self.trk_off[t] + 48 * c
                typ = d[o + 8]
                sid = u32(d, o)
                struct.pack_into("<II", out, o, 0xFFFFFFFF if typ == 7 else sid, 0)
                out[o + 8] = typ
                out[o + 9] = d[o + 9]
                struct.pack_into("<H", out, o + 10, struct.unpack_from(">H", d, o + 10)[0])
        for e in range(self.n_ev):
            struct.pack_into("<H", out, self.off_map + 2 * e, struct.unpack_from(">H", d, self.off_map + 2 * e)[0])
        return bytes(out)


def write_msx(samples):
    """{sid: (rate, pcm)} -> Xbox .msx bytes, all samples PCM16 mono, RAM-resident"""
    sids = sorted(samples)
    n = len(sids)
    tbl = 0x34
    rec = tbl + 24 * n
    rec_sz = 20 + 18 + 2
    base = rec + rec_sz * n
    base += (-base) % 0x800
    hdr = bytearray(base)
    struct.pack_into("<III", hdr, 0, 0, n, base)
    data = bytearray()
    for i, sid in enumerate(sids):
        rate, pcm = samples[sid]
        raw = struct.pack("<%dh" % len(pcm), *pcm)
        ro = rec + rec_sz * i
        struct.pack_into("<6I", hdr, tbl + 24 * i, sid, len(data), len(raw), ro, 0, 1)
        struct.pack_into("<HHIIHHH", hdr, ro + 20, 1, 1, rate, rate * 2, 2, 16, 0)
        data += raw
        data += b"\0" * ((-len(data)) % 4)
    return bytes(hdr) + bytes(data)


def write_wav(path, rate, pcm):
    w = wave.open(path, "wb")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(rate)
    w.writeframes(struct.pack("<%dh" % len(pcm), *pcm))
    w.close()


def convert_bank(gdir, bank, out, out_name=None):
    m = Mbg(open(os.path.join(gdir, bank + ".mbg"), "rb").read())
    s = read_msg(os.path.join(gdir, bank + ".msg"))
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, (out_name or bank) + ".mbx"), "wb").write(m.to_xbox())
    open(os.path.join(out, (out_name or bank) + ".msx"), "wb").write(write_msx(s))
    return m.n_ev, len(s)


def main():
    a = sys.argv[1:]
    if a and a[0] == "bank":
        ne, ns = convert_bank(a[1], a[2], a[3])
        print("%s: %d events, %d samples -> %s" % (a[2], ne, ns, a[3]))
    elif a and a[0] == "event":
        m = Mbg(open(os.path.join(a[1], a[2] + ".mbg"), "rb").read())
        s = read_msg(os.path.join(a[1], a[2] + ".msg"))
        sid = m.samples_of(int(a[3], 0))[0]
        write_wav(a[4], *s[sid])
        print("event %s -> sample 0x%x, %d samples @ %d Hz -> %s" % (a[3], sid, len(s[sid][1]), s[sid][0], a[4]))
    elif a and a[0] == "list":
        m = Mbg(open(os.path.join(a[1], a[2] + ".mbg"), "rb").read())
        for e in range(m.n_ev):
            print(e, m.track_of(e), ["0x%x" % x for x in m.samples_of(e)])
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
