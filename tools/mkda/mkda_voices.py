#!/usr/bin/env python3
"""Announcer voices for the imported MK: Deadly Alliance fighters.

usage: mkda_voices.py <mkda sndsxbox dir> <out mod dir>

MKDA sndsxbox/announcr_names.msx holds one name call per fighter (sids 0x20000001.., 24 clips); which clip is
whose: CLIP_ORDER (alphabetical, checked by ear). This writes
  <out>/audio/da_names/<clip>_<name>.wav       played as mod sound 0x7000 + clip
  <out>/roster.ini  [voices] <fighter id> = n   for Deception's built-in MKDA fighters 30-40
                    (appended; imported fighters use `voice = n` in their own roster.ini)
  <out>/audio/da_wins/<clip>_<name>.wav        "<name> wins" (announcr.msx), mod sound 0x7100 + clip
  <out>/roster.ini  [wins] <fighter id> = n     the same for 30-40 (imported fighters: `win = n`)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mkda_audio  # noqa: E402

# Clip k of announcr_names.msx (sid 0x20000001 + k) = this fighter: alphabetical by display name, then
# Kenshi and Blaze (added last). Checked by ear in game (Dec 6): an earlier table derived from the
# .mbx event order was wrong for all but Mavado.
CLIP_ORDER = ["boraicho", "cyrax", "drahmin", "frost", "hsuhao", "jax", "cage", "kano", "kitana",
              "kunglao", "limei", "mavado", "mokap", "moloch", "nitara", "quanchi", "raiden", "reptile",
              "scorpion", "shangtsung", "sonya", "subzero", "kenshi", "blaze"]
EVENT_ORDER = CLIP_ORDER


def clip_of(mbx=None):
    """{fighter: clip index}"""
    return {name: k for k, name in enumerate(CLIP_ORDER)}


# "<name> wins" = announcr.msx sid 0x20000001 + WIN_CLIP[name]: DA's fighter table (0x2439E4 + id*0x110,
# +0xE4 = name sound 1238..1261) pairs each name call with win sound (name sound - 24, 1214..1237), whose
# descriptor (0x26D20C) names the announcr event; the clips are 48 + alphabetical rank (Li Mei 59 unused).
WIN_CLIP = {"boraicho": 48, "cyrax": 49, "drahmin": 50, "frost": 51, "hsuhao": 52, "jax": 53, "cage": 54,
            "kano": 55, "kenshi": 56, "kitana": 57, "kunglao": 58, "limei": 59, "mavado": 60, "mokap": 61,
            "moloch": 62, "nitara": 63, "quanchi": 64, "raiden": 65, "reptile": 66, "scorpion": 67,
            "shangtsung": 68, "sonya": 69, "subzero": 70, "blaze": 73}

BUILTIN = {30: "jax", 31: "raiden", 32: "quanchi", 33: "kunglao", 34: "cage", 35: "sonya",
           36: "nitara", 37: "shangtsung", 38: "frost", 39: "kitana", 40: "drahmin"}


def main():
    snd, out = sys.argv[1:3]
    names = mkda_audio.entries(open(os.path.join(snd, "announcr_names.msx"), "rb").read())
    clip = clip_of(open(os.path.join(snd, "announcr_names.mbx"), "rb").read())
    who = {v: k for k, v in clip.items()}
    d = os.path.join(out, "audio", "da_names")
    if os.path.isdir(d):
        for f in os.listdir(d):
            os.remove(os.path.join(d, f))
    os.makedirs(d, exist_ok=True)
    for n, e in enumerate(names[:len(EVENT_ORDER)]):
        s, r = mkda_audio.pcm(e)
        mkda_audio.write_wav(os.path.join(d, "%d_%s.wav" % (n, who.get(n, "unknown"))), s, r)
    wd = os.path.join(out, "audio", "da_wins")
    if os.path.isdir(wd):
        for f in os.listdir(wd):
            if f.split("_")[0].isdigit() and int(f.split("_")[0]) < 24:
                os.remove(os.path.join(wd, f))
    os.makedirs(wd, exist_ok=True)
    nw = 0
    if os.path.isfile(os.path.join(snd, "announcr.msx")):
        ann = {e[0]: e for e in mkda_audio.entries(open(os.path.join(snd, "announcr.msx"), "rb").read())}
        for name, n in clip.items():
            e = ann.get(0x20000001 + WIN_CLIP.get(name, -2))
            if e:
                s, r = mkda_audio.pcm(e)
                mkda_audio.write_wav(os.path.join(wd, "%d_%s.wav" % (n, name)), s, r)
                nw += 1
    rp = os.path.join(out, "roster.ini")
    txt = open(rp).read() if os.path.exists(rp) else ""
    if "\n; \"<name> wins\"" in txt:
        txt = txt[:txt.index("\n; \"<name> wins\"")]
    if "[voices]" in txt:
        txt = txt[:txt.index("\n; select-screen name calls")] if "\n; select-screen name calls" in txt else txt[:txt.index("[voices]")]
    txt += "\n; select-screen name calls (mods/<this mod>/audio/da_names/<clip>_<name>.wav)\n[voices]\n"
    txt += "".join("%d = %d\n" % (i, clip[n]) for i, n in sorted(BUILTIN.items()))
    if nw:
        txt += "\n; \"<name> wins\" (mods/<this mod>/audio/da_wins/<clip>_<name>.wav)\n[wins]\n"
        txt += "".join("%d = %d\n" % (i, clip[n]) for i, n in sorted(BUILTIN.items()))
    open(rp, "w").write(txt)
    print("clips: " + ", ".join("%s %d" % (k, v) for k, v in sorted(clip.items(), key=lambda kv: kv[1])))
    print("%d name calls -> %s, %d win calls -> %s" % (len(EVENT_ORDER), d, nw, wd))


if __name__ == "__main__":
    main()
