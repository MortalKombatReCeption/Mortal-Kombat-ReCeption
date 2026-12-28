#!/usr/bin/env python3
"""Armageddon voice clips for the Deadly Alliance fighters -> mod `mka_da_voices`.

MK: Deadly Alliance recorded fewer fighter voices than Deception asks for (no fall scream, Deception
voice 70, which the Sky Temple / death-trap falls play), and many DA characters share one generic voice
actor. Every one of them is also in MK: Armageddon with a voice bank of its own, so this mod fills the
voice indices the DA import leaves empty with that character's Armageddon clip (tools/mka/voice_map.py
gives Deception index -> Armageddon event). DA's own clips stay: only indices outside DA's voice
groups (mkda_sounds.GROUPS) get a line, so the ids never clash with the DA mods.

The mod has only [sounds] lines (sound ids voice_base + index of the DA mods, which are fixed by their
recipes), so it can be installed before or after the Deadly Alliance import, and is harmless without it.

usage: da_voices.py <MKA Xbox sndsxbox dir> <out mod dir>
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "mkda")]
import mkda_audio       # noqa: E402
import mkda_sounds      # noqa: E402
import voice_map        # noqa: E402

# DA fighter (as it shows in the game) -> (voice_base of its DA mod, Armageddon voice bank)
FIGHTERS = {
    "Jax": (0x6040, "fighter_jax"), "Raiden": (0x6140, "fighter_raiden"), "Quan Chi": (0x6240, "fighter_qc"),
    "Kung Lao": (0x6340, "fighter_kl"), "Johnny Cage": (0x6440, "fighter_cage"), "Sonya": (0x6540, "fighter_sonya"),
    "Nitara": (0x6640, "fighter_nit"), "Shang Tsung": (0x6740, "fighter_st"), "Frost": (0x6840, "fighter_frost"),
    "Kitana": (0x6940, "fighter_kit"), "Drahmin": (0x6A40, "fighter_drahm"),
    "Cyrax": (0x7640, "fighter_cyrax"), "Kano": (0x7740, "fighter_kano"), "Hsu Hao": (0x7840, "fighter_hsu"),
    "Mavado": (0x7940, "fighter_mav"), "Mokap": (0x7A40, "fighter_mokap"), "Moloch": (0x7B40, "fighter_moloch"),
    "Reptile": (0x7C40, "fighter_rept"), "Blaze": (0x7D40, "fighter_blaze"),
    "Scorpion": (0x2040, "fighter_scorp"), "Sub-Zero": (0x2140, "fighter_sz"), "Kenshi": (0x2240, "fighter_kenshi"),
    "Bo' Rai Cho": (0x2340, "fighter_brc"),
}
BANKS = sorted({b for _, b in FIGHTERS.values()})


def da_indices():
    """Deception voice indices the DA import fills (its voice groups)"""
    return {v for dst, _ in mkda_sounds.GROUPS for v in dst}


def event_sids(mbx):
    """first played sample id of every event of a Deception/Armageddon .mbx (48-byte commands)"""
    ntrk, nev = struct.unpack_from("<HH", mbx, 0xA)
    o18, oev, omap = struct.unpack_from("<3I", mbx, 0x18)
    offs, c = [], oev
    for t in range(ntrk):
        offs.append(c)
        c += struct.unpack_from("<I", mbx, o18 + 16 * t + 8)[0] * 48
    out = []
    for e in range(nev):
        t = struct.unpack_from("<h", mbx, omap + 2 * e)[0] - 1
        sid = None
        if 0 <= t < ntrk:
            for k in range(struct.unpack_from("<I", mbx, o18 + 16 * t + 8)[0]):
                r = offs[t] + 48 * k
                if mbx[r + 8] == 1 and struct.unpack_from("<I", mbx, r)[0] not in (0, 0xFFFFFFFF):
                    sid = struct.unpack_from("<I", mbx, r)[0]
                    break
                if mbx[r + 8] == 7:
                    break
        out.append(sid)
    return out


def build(snd, mod, log=print):
    have = da_indices()
    lines = ["; voice clips from MK: Armageddon for the Deadly Alliance fighters (tools/mka/da_voices.py):",
             "; only voice indices the DA import has no clip for, e.g. the fall scream 70", "[sounds]"]
    n = 0
    for name, (base, bank) in FIGHTERS.items():
        mbx, msx = (os.path.join(snd, bank + x) for x in (".mbx", ".msx"))
        if not (os.path.isfile(mbx) and os.path.isfile(msx)):
            log("  %s: no %s on the disc" % (name, bank))
            continue
        sids = event_sids(open(mbx, "rb").read())
        smp = {e[0]: e for e in mkda_audio.entries(open(msx, "rb").read())}
        od = os.path.join(mod, "audio", "mka_" + bank[8:])
        k = 0
        for d, a in sorted(voice_map.D2A.items()):
            if d in have or a >= len(sids) or sids[a] not in smp:
                continue
            try:
                s, r = mkda_audio.pcm(smp[sids[a]])
            except Exception:
                continue
            if not any(s):
                continue
            os.makedirs(od, exist_ok=True)
            mkda_audio.write_wav(os.path.join(od, "%d_voice%d.wav" % (d, d)), s, r)
            lines.append("0x%X = mod:mka_%s %d 1.0 6    ; %s %d" % (base + d, bank[8:], d, name, d))
            k += 1
        n += k
        log("  %s: %d voices from %s" % (name, k, bank))
    open(os.path.join(mod, "roster.ini"), "w").write("\n".join(lines) + "\n")
    open(os.path.join(mod, "mod.ini"), "w").write(
        "[mod]\nname = Deadly Alliance voices from Armageddon\nauthor = imported from your own Xbox discs\nversion = 0.1\n"
        "description = Voice clips MK: Deadly Alliance never recorded (falling screams of the death traps and more), "
        "taken from each character's MK: Armageddon voice.\n")
    return n


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    os.makedirs(sys.argv[2], exist_ok=True)
    print("%d voice lines" % build(sys.argv[1], sys.argv[2]))
