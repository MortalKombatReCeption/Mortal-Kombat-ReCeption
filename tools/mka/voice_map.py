#!/usr/bin/env python3
"""Deception fighter-voice index -> Armageddon voice-bank event.

Deception's engine asks a fighter for voice <idx> (0..91, FUN_001B6EB0); every Deception fighter
bank has event == idx. Armageddon's banks have 78 events in another order (Armageddon dropped
clips and renumbered; its own scripts use its own numbers, e.g. the Sky Temple fall scream is
Deception 70 = Armageddon 49). The map is learned from fighters whose recordings are the same in
both games (sample data compared), so it is exact where a clip survived and absent where not.

usage: voice_map.py <MKA Xbox sndsxbox dir> <Deception sndsxbox dir>   prints the map as JSON
"""
import hashlib, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mkda"))
import mkda_audio

# learned with learn() from the 14 fighter banks both discs share (every pair agreed); 90 -> 77 from
# the two games' Sky Temple fence-break scripts (Deception plyr_snd_req 0x46 / 0x5A, Armageddon 0x31 / 0x4D)
D2A = {0: 0, 1: 1, 2: 2, 3: 3, 5: 4, 6: 5, 7: 6, 9: 7, 10: 8, 11: 9, 12: 10, 13: 11, 14: 12, 15: 13, 17: 14, 18: 15,
       19: 16, 21: 17, 22: 18, 24: 19, 25: 20, 27: 21, 28: 22, 29: 23, 31: 24, 32: 25, 33: 26, 34: 27, 35: 28, 36: 29,
       37: 30, 38: 31, 39: 32, 40: 33, 42: 34, 43: 35, 45: 36, 46: 37, 48: 38, 49: 39, 50: 40, 51: 41, 52: 42, 53: 43,
       54: 44, 66: 45, 67: 46, 68: 47, 69: 48, 70: 49, 71: 50, 72: 51, 73: 52, 74: 53, 75: 66, 81: 54, 82: 55, 84: 73,
       85: 74, 86: 75, 87: 56, 88: 57, 89: 76, 90: 77}
A2D = {a: d for d, a in D2A.items()}
EXTRA = 92          # Armageddon-only clips: index EXTRA + k (only scripts ask for them), sound id voice_base + 0x1C0 + k
EXTRA_AT = 0x1C0


def mka_to_mkd(e):
    """Armageddon voice number (as its scripts pass it) -> the index our voice hook gets"""
    if e in A2D:
        return A2D[e]
    only = sorted(set(range(78)) - set(A2D))
    return EXTRA + only.index(e) if e in only else e


def slot(e):
    """sound-id offset from voice_base of Armageddon voice event e"""
    d = mka_to_mkd(e)
    return d if d < EXTRA else EXTRA_AT + d - EXTRA


def roster_lines(base, bank, nev=78):
    """{sound id: '<bank> <event>'} for an Armageddon voice bank used by a fighter with voice_base = base"""
    out = {base + d: (bank, a) for d, a in D2A.items() if a < nev}
    only = sorted(set(range(78)) - set(A2D))
    for k, e in enumerate(only):
        if e < nev:
            out[base + EXTRA_AT + k] = (bank, e)
    return out


def clips(p):
    out = {}
    for e in mkda_audio.entries(open(p, "rb").read()):
        try:
            s, r = mkda_audio.pcm(e)
        except Exception:
            continue
        if len(s) < 2000:
            continue
        out[(e[0] & 0xFFFF) - 1] = hashlib.md5(repr(list(s[:6000])).encode()).hexdigest()
    return out


def learn(mka, mkd):
    votes = {}
    for f in sorted(os.listdir(mkd)):
        if not (f.startswith("fighter_") and f.endswith(".msx")) or not os.path.exists(os.path.join(mka, f)):
            continue
        d, a = clips(os.path.join(mkd, f)), clips(os.path.join(mka, f))
        inv = {}
        for k, h in a.items():
            inv.setdefault(h, []).append(k)
        for i, h in d.items():
            if len(inv.get(h, [])) == 1:
                votes.setdefault(i, {}).setdefault(inv[h][0], []).append(f[8:-4])
    m = {}
    for i, v in sorted(votes.items()):
        best = max(v, key=lambda k: len(v[k]))
        m[i] = (best, len(v[best]), sum(len(x) for x in v.values()))
    return m


if __name__ == "__main__":
    m = learn(sys.argv[1], sys.argv[2])
    for i, (e, n, t) in m.items():
        print("%2d -> %2d  (%d/%d)" % (i, e, n, t), file=sys.stderr)
    print(json.dumps({i: e for i, (e, n, t) in m.items()}))
