#!/usr/bin/env python3
"""A fighter's own MK: Deadly Alliance sounds -> mod sounds for Deception.
usage: mkda_sounds.py <mkda sndsxbox dir> <source> <base id> <out mod dir>    -> prints roster.ini lines

The banks of each fighter are in BANKS (several share a voice).
c_<x>.mbx/.msx (special moves, fatality): event e -> sound id base + e
fighter_<x>.mbx/.msx (voice)             : Deception voice index v -> sound id base + 0x40 + v
Each event is mixed to a WAV in <mod>/audio/da_<source>/<index>_<name>.wav, and roster.ini gets
  voice_base = <base + 0x40>   (the game asks for a voice by index 0-91: rs_plyr_snd_req)
  [sounds] <id> = mod:da_<source> <index> 1.0 <category>    (5 = effects, 6 = voices)

MKDA .mbx: word[2] >> 16 = table events, word[3] = sound events, word[6] = event table offset
({command count, first command} u32 pairs), word[7] = command table, word[8] = u16 map sound event ->
table event + 1 (0 = none). Commands are 44 bytes in event order: u32 sid, u8 type (1 play, 7 end), f32 start time
at +8, volume at +0x18, pitch at +0x20.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
import mkda_audio     # noqa: E402

# MKDA voice index k (0-58) -> sound event of fighter_<x> (DA XBE table 0x27E9B0)
EVENT = [0, 1, 2, 3, 4, 15, 16, 17, 18, 20, 21, 22, 25, 26, 27, 28, 30, 31, 32, 33, 35, 36, 37, 40, 41, 42, 45, 46,
         47, 50, 51, 55, 56, 57, 60, 61, 62, 65, 66, 70, 71, 75, 76, 80, 81, 85, 86, 90, 91, 95, 96, 97, 100, 101,
         105, 106, 110, 111, 115]


def _r(a, b):
    return list(range(a, b + 1))


# Deception voice index <- MKDA voice index, from the two games' voice groups (same group = same kind
# of shout; groups differ in size, so a shorter one repeats)
GROUPS = [(_r(0x01, 0x09), _r(0x00, 0x08)), (_r(0x0A, 0x0C), _r(0x09, 0x0B)), (_r(0x0D, 0x10), _r(0x0C, 0x0F)),
          (_r(0x12, 0x15), _r(0x10, 0x13)), (_r(0x16, 0x18), _r(0x14, 0x16)), (_r(0x19, 0x1B), _r(0x17, 0x19)),
          (_r(0x1C, 0x1F), _r(0x1A, 0x1C)), (_r(0x24, 0x25), _r(0x25, 0x26)), (_r(0x26, 0x27), _r(0x27, 0x28)),
          (_r(0x28, 0x29), _r(0x2D, 0x2E)), (_r(0x2B, 0x2C), _r(0x2F, 0x30)), (_r(0x2E, 0x30), _r(0x31, 0x33)),
          (_r(0x31, 0x32), _r(0x34, 0x35)), (_r(0x33, 0x34), _r(0x36, 0x37)), (_r(0x35, 0x38), _r(0x1F, 0x24)),
          (_r(0x39, 0x42), _r(0x0C, 0x0F)), (_r(0x47, 0x48), _r(0x38, 0x39))]


def events(mbx):
    """[[(sid, start, volume, pitch)]] per sound event"""
    w = struct.unpack_from("<9I", mbx, 0)
    ntab, nmap = w[2] >> 16, w[3]
    tab, pos = [], w[7]
    for e in range(ntab):
        cnt = struct.unpack_from("<I", mbx, w[6] + 8 * e)[0]
        cmds = []
        for i in range(cnt):
            sid, typ = struct.unpack_from("<IB", mbx, pos)
            t, vol, pitch = [struct.unpack_from("<f", mbx, pos + o)[0] for o in (8, 0x18, 0x20)]
            if typ == 1:
                cmds.append((sid, t, vol, pitch))
            pos += 44
        tab.append(cmds)
    m = struct.unpack_from("<%dH" % nmap, mbx, w[8])
    return [tab[k - 1] if 0 < k <= ntab else [] for k in m]     # 1-based, 0 = no sound


def mix(cmds, samples):
    rate, out = 22050, []
    for sid, t, vol, pitch in cmds:
        if sid not in samples:
            continue
        s, r = samples[sid]
        step = r / rate * (pitch if 0.1 < pitch < 8 else 1.0)
        if abs(step - 1.0) > 1e-3:
            n = int(len(s) / step)
            s = [s[min(len(s) - 1, int(i * step))] for i in range(n)]
        at = int(max(0.0, t) * rate)
        if len(out) < at + len(s):
            out += [0] * (at + len(s) - len(out))
        v = vol if 0.0 < vol <= 4.0 else 1.0
        for i, x in enumerate(s):
            out[at + i] += int(x * v)
    return [max(-32768, min(32767, x)) for x in out], rate


def find(d, name):
    """path of <d>/<name>, any letter case; None when missing"""
    for f in os.listdir(d) if os.path.isdir(d) else []:
        if f.lower() == name:
            return os.path.join(d, f)
    return None


def bank(d, name):
    samples = {e[0]: mkda_audio.pcm(e) for e in mkda_audio.entries(open(find(d, name + ".msx"), "rb").read())}
    return events(open(find(d, name + ".mbx"), "rb").read()), samples


# source -> (special-move bank, voice bank, first MKDA sound id of the move bank, its events in id order);
# from the MKDA executable: fighter table (name sound id 1238.. at +0x10 of the sound fields) and sound table
BANKS = {
    "jax": ("jax", "jax", 0x63, _r(0, 8) + [10, 16, 17, 18, 20, 21] + _r(23, 32)),
    "sonya": ("sonya", "ph", 0x7C, [0, 10, 11, 12] + _r(15, 26)),
    "quanchi": ("quanchi", "hs", 0x8C, _r(0, 4) + [10]),
    "kano": ("kano", "hs", 0xBB, _r(0, 3)),
    "subzerette": ("icegirl", "ph", 0xD3, [0, 1, 2, 6, 7, 8]),
    "cyrax": ("cyrax", "cyrax", 0xD9, _r(0, 17)),
    "khan": ("kahn", "cp", 0xEB, [0, 1, 2] + _r(10, 14)),
    "kunglao": ("kunglao", "cp", 0xF3, [0, 1, 10, 11]),
    "mavado": ("mavado", "sd", 0xF7, _r(0, 14)),
    "kitana": ("kitana", "ph", 0x106, _r(0, 4) + _r(10, 16) + [18, 22, 26]),
    "drahmin": ("drahmin", "drahmin", 0x115, _r(0, 5) + [10, 11]),
    "rayden": ("raiden", "cp", 0x11D, _r(0, 11) + _r(13, 19) + _r(25, 29)),
    "shangtsung": ("shangtsung", "hs", 0x135, [0, 1, 2] + _r(10, 17)),
    "cage": ("jonnycage", "eb", 0x146, _r(0, 8) + [10]),
    "vamp_f": ("nitara", "lb", 0x150, [0, 1, 2] + _r(10, 14)),
    "moloch": ("moloch", "moloch", 0x158, [0, 1] + _r(5, 11) + [13] + _r(15, 19) + [21, 22]),
    "reptile": ("reptile", "reptile", 0x169, _r(0, 3) + _r(10, 16)),
    "torch": ("blaze", "eb", 0x174, [0, 1, 2, 5]),
    "scorpion": ("scorpion", "eb", 0x92, _r(0, 3) + [5, 20, 21] + _r(30, 37)),
    "subzero": ("subzero", "sd", 0xA1, _r(0, 5) + _r(30, 36)),
    "blind": ("kenshi", "eb", 0xAE, _r(0, 4) + _r(10, 17)),
    "drunkenfighter": ("drunk", "hs", 0xBF, _r(0, 10) + _r(14, 17) + _r(20, 24)),
    "mokap": ("blaze", "cp", 0x174, [0, 1, 2, 5]),
}


# sounds of the shared bank fightfx1 that a fighter's fatality plays: sound id base + 0x20 + k <- event
# (MKDA sound table 0x274F20, 28 bytes: u32 bank, u32 event; bank 3 = fightfx1)
SHARED = {
    # ids 0x1A8 0x19A 0x19B 0x19C
    "shangtsung": [97, 80, 81, 82],
    # ids 0x1AD 0x193 0x192 0x1AC 0x191 0x1B4 0x1AB 0x1AA
    "kano": [106, 58, 57, 105, 56, 120, 101, 100],
    # ids 0x1A6 0x1AB 0x1B4
    "mavado": [95, 101, 120],
    # ids 0x1B4 0x1AB 0x1AD
    "jax": [120, 101, 106],
    "kitana": [95, 101, 120],
    # ids 0x187 0x189 0x1AB, first of the random groups 7 (cloth), 16 (throw) and 11 (swing)
    "quanchi": [101, 98],                 # ids 0x1AB 0x1A9
    "cage": [124, 130, 55],               # ids 0x1B8 0x1BC 0x190
    "sonya": [120, 122, 123, 124, 50, 51, 52],   # ids 0x1B4 0x1B6 0x1B7 0x1B8 0x18D 0x18E 0x18F
    "vamp_f": [95, 105, 124, 130, 101],   # ids 0x1A6 0x1AC 0x1B8 0x1BC 0x1AB
    "drahmin": [60],                      # id 0x194
    "kunglao": [30, 32, 101, 70, 85, 98],
}
SHARED_AT = {"jax": 0x30}            # his own bank uses events up to 0x20


def bank_files(source):
    """the disc files a fighter needs"""
    c, v = BANKS[source][:2]
    names = ["c_" + c, "fighter_" + v] + (["fightfx1"] if source in SHARED else [])
    return [n + x for n in names for x in (".mbx", ".msx")]


def id_map(source, base):
    """{MKDA sound id in scripts: mod sound id} for the fighter's special-move bank"""
    return {BANKS[source][2] + i: base + e for i, e in enumerate(BANKS[source][3])}


def convert(snd_dir, source, base, out_mod):
    """-> ([fighter] lines, [sounds] section lines), or [] when the disc folder has no such banks"""
    names = ["c_" + BANKS[source][0], "fighter_" + BANKS[source][1]]
    if any(not find(snd_dir, n + x) for n in names for x in (".mbx", ".msx")):
        return []
    od = os.path.join(out_mod, "audio", "da_" + source)
    os.makedirs(od, exist_ok=True)
    head, lines = ["voice_base = 0x%x" % (base + 0x40)], ["[sounds]"]
    ev, smp = bank(snd_dir, names[0])
    shared, at = SHARED.get(source, []), SHARED_AT.get(source, 0x20)
    if shared and find(snd_dir, "fightfx1.mbx") and find(snd_dir, "fightfx1.msx"):
        fev, fsmp = bank(snd_dir, "fightfx1")
        for k, e in enumerate(shared):
            s, r = mix(fev[e], fsmp)
            if any(s):
                mkda_audio.write_wav(os.path.join(od, "%d_fx%d.wav" % (at + k, e)), s, r)
                lines.append("0x%x = mod:da_%s %d 1.0 5" % (base + at + k, source, at + k))
    for e, cmds in enumerate(ev[:at if shared else 0x40]):
        s, r = mix(cmds, smp)
        if any(s):
            mkda_audio.write_wav(os.path.join(od, "%d_move%d.wav" % (e, e)), s, r)
            lines.append("0x%x = mod:da_%s %d 1.0 5" % (base + e, source, e))
    ev, smp = bank(snd_dir, names[1])
    used = {}
    for dst, src in GROUPS:
        for i, v in enumerate(dst):
            used[v] = src[i % len(src)]
    done = set()
    for v, k in sorted(used.items()):
        cmds = ev[EVENT[k]] if EVENT[k] < len(ev) else []
        if k not in done:
            s, r = mix(cmds, smp)
            if not any(s):             # none, or DA's silent placeholder clip
                continue
            mkda_audio.write_wav(os.path.join(od, "%d_voice%d.wav" % (0x40 + k, k)), s, r)
            done.add(k)
        lines.append("0x%x = mod:da_%s %d 1.0 6" % (base + 0x40 + v, source, 0x40 + k))
    return head, lines


def main():
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    r = convert(sys.argv[1], sys.argv[2], int(sys.argv[3], 0), sys.argv[4])
    print("\n".join(r[0] + r[1]) if r else "no banks for %s in %s" % (sys.argv[2], sys.argv[1]))


if __name__ == "__main__":
    main()
