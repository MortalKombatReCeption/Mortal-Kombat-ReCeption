#!/usr/bin/env python3
"""Blaze, the boss of MK: Armageddon (Xbox), as a fighter for MK: Deception. He is bigger than and separate from
Deadly Alliance's Blaze (mod da_torch).

usage: bossblaze.py <MK: Armageddon Xbox folder with art/ and sndsxbox/> <deception art dir> <out mod dir>

Template = Deception's stock Drahmin (mkda_drahmin.ssf, 11 sections), whose main script module is data only.
  0/1 body + second colours, 2 effects   Armageddon's own sections (textures repacked, mkx.py)
  3   main module                        Drahmin's with Blaze's values; own_moves() = his special moves and throw
  6/7/10 Flames                          his one fighting style, translated on Baraka's Hung Gar
  8   his special-move animations
Host native 52 op 0xD0 (roster.inc.c rs_bz_teleport) is his Lava Teleport, native 50 op 2 his flames.
"""
import json
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import add_special      # noqa: E402
import gc_mko           # noqa: E402
import khameleon as kh  # noqa: E402
import mk7              # noqa: E402
import mkd_model        # noqa: E402
import mko_write        # noqa: E402
import mkx              # noqa: E402

ins, fbits, rows7, proc6, add_rows = kh.ins, kh.fbits, kh.rows7, kh.proc6, kh.add_rows
NAMES = ["bossblaze.sec 1", "bossblaze_ap.sec 1", "sh_bossblaze.sec 1", "bossblaze.mko 3", "blood_fx.mko 3",
         "fight_fx.mko 3", "s_blaze.mko 3", "style_flames.sec 1", "bossblaze_anims.sec 2", "pz_jax_anims.sec 2",
         "s_blaze_anims.sec 2"]
NATIVE = {int(k, 16): v for k, v in json.load(open(os.path.join(HERE, "mk7x_natives.json"))).items()}
NATIVE.update({0x300002e: 239, 0x300003c: 36, 0x300018e: 1167})
# n71 argument 2 (sound set of the swing and hit), from the scripts both games share
HIT = {0x3a: 0x39, 0x44: 0x37, 0x77: 0x69, 0x3d: 0x3e, 0x57: 0x43, 0x50: 0x3c, 0x82: 0x6a, 0x40: 0x33, 0x61: 0x8f,
       0x3f: 0x32, 0x1d: 0x1b, 0x81: 0x72, 0x14: 0x15, 0x62: 0x90, 0xb8: 0xb8}
HEIGHT = {0: 0, 1: 1, 2: 4, 4: 6}     # attributes field 12
STYLE_ID = 0x5F
SOUNDS = 0x6D00                       # voices +0.., bank c_blaze +0x60..
RX_ROLL, RX_THROW = 0xC6, 0xCA        # unused rows of Deception's reaction table
DIRS = ("", "_up", "_down", "_towards", "_away")


def flames(src, tmpl):
    """Armageddon's s_blaze.mko -> a Deception style module (Baraka's hunggar.mko gives the record layouts)"""
    a = mk7.parse(src)
    t, m = mko_write.Module(tmpl), mko_write.Module(tmpl)
    m.funcs, m.code, m.procs = [], bytearray(), []
    m.data, m.names, m.s4c = bytearray(), bytearray(), bytearray(b"\0\0\0\0")
    s = lambda x: add_special.add_string(m, x.encode())
    have = {p["name"] for p in a["procs"]}
    P = {}
    for k in ("hi_fast", "hi_reach", "medium_attack", "low", "knockdown", "popup", "antiair", "test"):
        if "s_blaze_" + k in have:          # rows of button numbers; Armageddon's special codes are left out
            ok = []
            for r in rows7(a, "s_blaze_" + k)[1]:
                e = r.index(0xFFFFFFFF)
                if e and all(x < 25 for x in r[:e]):
                    ok.append(r)
            P[k] = add_rows(m, "s_blaze_" + k, proc6(t, "hunggar_hi_fast")[0], ok + [[0xFFFFFFFF] + [0] * 15])
    F = [(i + 1, f) for i, f in enumerate(a["funcs"]) if f["name"].startswith("s_blaze")]
    num = {i: k + 1 for k, (i, f) in enumerate(F)}
    # <style>_data: Armageddon's record is Deception's without the label section's name (field 5)
    desc, ty, old = proc6(t, "hunggar_data")
    ty7, r7, refs = rows7(a, "s_blaze_data")
    w7, dw = r7[0], list(old[0])
    dw[0] = STYLE_ID
    dw[3:7] = [s("TGA_STYLE_FLAMES"), kh.LABEL_W[0], s("style_flames.sec"), s("s_blaze_anims.sec")]
    slots = [i for i, x in enumerate(ty) if x == 3][:25]
    slots7 = [i for i, x in enumerate(ty7) if x == 3][:25]
    for i in range(7, slots[0]):
        if ty[i] == 2:
            assert ty7[i - 1] == 2
            dw[i] = w7[i - 1]
        elif ty[i] == 0x85:
            r = w7[i - 1]
            nm = a["procs"][(refs[r & 0xFFFF] & 0x7FFFFFFF) - 1]["name"].replace("s_blaze_", "") if r else ""
            dw[i] = P.get(nm, 0)
    for i, j in zip(slots, slots7):
        dw[i] = num[w7[j]]
    add_rows(m, "s_blaze_data", desc, [dw])
    m.s58 = len(m.procs)
    adesc = proc6(t, "hunggar_1_attributes")[0]
    for i, f in F:
        r = rows7(a, a["procs"][f["attr"] - 1]["name"])[1][0]
        at = r[:12] + [HEIGHT[r[12]], 0x20000002, 0, 1]
        attr = add_rows(m, f["name"] + "_attributes", adesc, [at])
        code = []
        for wd, n, hi, args in mk7.ins(a, f):
            if n in (0x12, 1, 0x14):              # the attributes pointer, rebuilt with the n71 below
                continue
            k = NATIVE[n]
            if k == 71:
                code += attack_code(attr, at) + ins(71, args[0], attr, HIT[args[2]])
            else:
                if k == 2:
                    args = [num[args[0]]]
                code += ins(k, *args)
        m.add_func(f["name"], code + [0], attr)
    return m.build()


def attack_code(p, at):
    return ins(0xFF000012, 2, p) + ins(0xFF000014, 2, 0x10, *at) + ins(0xFF000012, 2, p) + \
        ins(0xFF000003, 0, 2) + ins(0xFF000001, 0, 3)


def label(sec, xart):
    lab = lambda f, k: kh.letters(kh.label_image(xart, f, k))
    moi, leo, sumo = lab("freak.ssf", 10), lab("cassius.ssf", 10), lab("boraicho.ssf", 10)
    return kh.write_label(sec, [moi[3], leo[0], leo[4], moi[0], leo[1], sumo[0]], "TGA_STYLE_FLAMES")


def main_module(old, src):
    a = mk7.parse(src)
    m = mko_write.Module(old)
    for tab in (m.funcs, m.procs):
        for r in tab:
            r[0] = m.add_name(m.name(r[0]).replace("mkda_drahmin", "bossblaze"))
    s = lambda x: add_special.add_string(m, x.encode())
    for n in ("bones", "obj_to_shadow_bones_map", "ground_collision", "limb_piece_pivots", "limb_assembly_pivots"):
        r = rows7(a, "bossblaze_" + n)[1]
        m.set_proc_words(m.proc_index("bossblaze_" + n), [x for q in r for x in q], len(r))
    m.set_proc_words(m.proc_index("bossblaze_styles"), [s("s_blaze.mko")] * 3, 3)
    f = m.add_func("bossblaze_flames", ins(50, 2) + [0])
    for k in (0, 1):
        m.funcs[k][1] = m.funcs[f - 1][1]
    at = 4 * m.procs[m.proc_index("bossblaze_player_data") - 1][2]
    r7 = rows7(a, "bossblaze_player_data")[1][0]
    pd = lambda k, v: struct.pack_into("<I", m.data, at + 4 * k, v)
    for ks, v in (((1, 10), "bossblaze.sec"), ((3, 12), "bossblaze_anims.sec"), ((19, 21), "bossblaze_ap.sec"),
                  ((2, 11, 20, 22), "blaze_head"), ((23,), "sh_bossblaze.sec")):
        for k in ks:
            pd(k, s(v))
    for k in (7, 16):
        pd(k, r7[7])
    for k in (17, 18):
        pd(k, k - 16)
    return m


def drop_root(z, f0, f1, y1):
    """MKA3 anim: from frame f0 the root (type-1 track of bone 0, dense keys u16 frame + s16 x, y, z mm) falls
    with gravity from its height at f0 to y1 at f1 and stays there; x / z are kept."""
    import mka_convert
    tr = mka_convert.tracks(z)
    j = next(j for j, (t, b, o) in enumerate(tr[:-1]) if t == 1 and b == 0)
    o, e = tr[j][2], tr[j + 1][2]
    out = bytearray(z)
    y0 = next(struct.unpack_from("<H3h", z, q)[2] for q in range(o, e, 8) if struct.unpack_from("<H", z, q)[0] == f0)
    for q in range(o, e, 8):
        f, x, y, zz = struct.unpack_from("<H3h", z, q)
        if f > f0:
            u = min(1.0, (f - f0) / float(f1 - f0))
            struct.pack_into("<h", out, q + 4, int(round(y0 + (y1 - y0) * u * u)))
    return bytes(out)


def own_moves(m, adesc):
    """his Armageddon scripts in Deception's natives; returns {name: function number}"""
    F = fbits
    fn = {}
    snd = lambda k: ins(162, SOUNDS + 0x60 + 26 + k)      # 26 roll, 27 teleport, 28 charge, 29 slam
    # Steam Roller
    end = m.add_func("bossblaze_steamroll_end", ins(182) + ins(156) + ins(14, 0x199, 3, 0.33) + ins(297, 8) + ins(129, 10.0) +
                     ins(140) + ins(197, 0x42B1, 0x3C) + ins(130, 20.0) + ins(75, 0x14, 0, 0, 0, 1, 0) + [0])
    turn = lambda f: ins(239, f, 0xB, 1.0, 0.2, RX_ROLL, 0.21, 2) + ins(1165) + ins(45, end) + ins(44, end) + ins(297, 8)
    fn["roll"] = m.add_func("bossblaze_steamroll",
                            ins(140) + ins(154) + ins(194) + ins(138, 1.2) + ins(14, 0x197, 3, 0.2) + ins(129, 7.0) +
                            ins(169, 1) + ins(129, 11.0) + ins(159, -0.14, 0x19, 0.9, 5) + ins(297, 8) + snd(0) +
                            ins(129, 16.0) + ins(143) + turn(24.0) + ins(34, 0x198, 0) + ins(1167) + turn(28.0) +
                            ins(1167) + turn(28.0) + ins(3, end) + [0])
    fn["r_roll"] = m.add_func("r_bossblaze_steamroll",
                              ins(140) + ins(293, 4, 0xC, 2, 3, 3, 0, 0) + ins(138, 1.2) + ins(36, 0x258, 0, 0.33, 5.0) +
                              ins(129, 37.0) + ins(131, 0.5, 47.0) + ins(138, 1.0) + ins(10, 8) + [0])
    # Quake Slam
    fn["slam"] = m.add_func("bossblaze_groundpound",
                            ins(140) + ins(14, 0x194, 3, 0.2) + ins(129, 17.0) + ins(169, 1) + ins(129, 31.0) + ins(297, 8) +
                            ins(129, 37.0) + ins(160, 3, 0.025) + ins(175, 5) + snd(3) + ins(211, 0) +
                            ins(197, 0x425D, 0x3C) + ins(130, 20.0) + ins(75, 0x14, 0, 0, 0, 1, 0) + [0])
    # Charge Up
    fn["charge"] = m.add_func("bossblaze_supercharge",
                              ins(140) + snd(2) + ins(14, 0x195, 3, 0.1) + ins(129, 17.0) + ins(169, 1) +
                              ins(197, 0x426E, 0x78) + ins(200, -0.1) + ins(130, 20.0) + ins(75, 0x14, 0, 0, 0, 1, 0) + [0])
    # Melting Lava Teleport
    fn["teleport"] = m.add_func("bossblaze_teleport",
                                ins(140) + ins(169, 1) + snd(1) + ins(138, 1.2) + ins(14, 0x196, 3, 0.2) + ins(129, 12.0) +
                                ins(52, 0xD0) + ins(136, 0x4229) + ins(197, 0x4229, 0x5A) + ins(130, 30.0) +
                                ins(75, 0xA, 0, 0, 0, 1, 0) + [0])
    # Inferno Throw (MKA waits for the 24-frame two-fighter anim with its native 0x1A before letting go;
    # without that wait the victim was released at once and hung in the air: n129 to its last frame)
    at = [F(9.0), F(11.0), F(0.1), F(0.8), F(1.0), 0x50000, 0x50007, 3, 10, F(3.0), F(-0.2), F(0.07), 6, 0x20000002, 0, 1]
    p = add_rows(m, "bossblaze_throw_attributes", adesc, [at])
    miss = m.add_func("bossblaze_throw_miss", ins(138, 0.4) + ins(130, 5.0) + ins(75, 0x14, 0xA, 0x14, 5, 1, 0) + [0])
    # the victim: THW_R_MOTARO_1_OUT only moves her for 9 frames and then holds her ~2 m up (Armageddon
    # drops her with engine code); base_file() gives its root a fall to the floor (drop_root), she lands at 30
    fn["r_throw"] = m.add_func("r_bossblaze_throw", ins(34, 0x259, 3) + ins(138, 0.8) + ins(129, 30.0) +
                               ins(293, 4, 8, 1, 0, 0, 0, 1) + ins(140) + ins(156) + ins(10, 0xB) + [0])
    fn["throw"] = m.add_func("bossblaze_throw",
                             ins(136, 0x120C) + ins(138, 0.8) + attack_code(p, at) + ins(71, 0x1A0, p, 0xB8) + ins(1165) +
                             ins(43, miss) + ins(44, miss) + ins(169, 0xF) + ins(156) + ins(146) + ins(27, 0x1A1, 0.875) + ins(129, 23.0) +
                             ins(156) + ins(201, 0.12) + ins(202, RX_THROW) + ins(34, 0x1A2, 3) + ins(138, 0.8) + ins(130, 20.0) +
                             ins(75, 0x14, 0, 0, 0, 1, 0) + [0], p)
    return fn


def movelist(m):
    import movelist as ml
    words = []
    sref = lambda t: add_special.add_string(m, t.encode("latin1"))
    for ln in open(os.path.join(HERE, "fighters", "bossblaze_movelist.txt")):
        if not ln.startswith("move "):
            continue
        left, inp = [x.strip() for x in ln[5:].split("=", 1)]
        c, name = left.split(None, 1)
        buf = sref(inp)
        if "/" in inp or ":" in inp:              # the game mirrors the arrows there in place (movelist.py)
            buf = len(m.s4c) + 1
            m.s4c += inp.encode("latin1") + b"\0"
            m.s4c += bytes(-len(m.s4c) % 4)
        words += [int(c), sref(name), 0, sref(inp), buf, 0]
    m.set_proc_words(ml.entries(m)[0], words, len(words) // 6)


def roll_once(m):
    """the Steam Roller's rumble (event 26, track 9) loops until Armageddon's engine stops it: play it once"""
    o18, at = struct.unpack_from("<2I", m, 0x18)
    at += 48 * sum(struct.unpack_from("<I", m, o18 + 16 * t + 8)[0] for t in range(8))
    assert m[at + 8] == 1 and m[at + 48 + 8] == 2, "c_blaze.mbx: unexpected track 9"
    struct.pack_into("<h", m, at + 10, 1)
    struct.pack_into("<f", m, at + 0x20, 1.0)
    m[at + 48 + 8] = 7


def build(mka, xart, mod, log=print):
    X = gc_mko.ssf_sections(os.path.join(mka, "art", "bossblaze.ssf"))
    T = gc_mko.ssf_sections(os.path.join(xart, "mkda_drahmin.ssf"))
    B = gc_mko.ssf_sections(os.path.join(xart, "baraka.ssf"))
    assert len(X) == 10 and len(T) == len(NAMES)
    secs = [list(x) for x in T]
    for k in (0, 1):
        body = mkx.section(X[k][1])
        face = next(b for t, n, b in add_special.sec_items(body) if t == 3)
        # Deception swaps the face texture as the fight goes on (FACEDAM: first of three): his stays as it is
        secs[k][1] = add_special.sec_append(body, [(1, "FACEDAM", struct.pack("<3I", 3, 3, 0))] +
                                            [(3, "BOSSBLAZE_DAMAGE_00%d" % i, face) for i in range(3)])
    sh = mkx.section(X[2][1])
    blast = next(b for t, n, b in add_special.sec_items(sh) if n == "BLAST")
    secs[2][1] = add_special.sec_append(sh, [(2, "BL_FLAME", blast)])
    secs[7][1] = label(T[7][1], xart)
    secs[6][1] = flames(mkx.to_be(X[6][1]), B[9][1])
    recs = lambda sec: {i: mkx.anim(b) for i, (t, n, b) in enumerate(add_special.sec_items(sec)) if b[:3] == b"MKA"}
    k = recs(X[7][1])
    for dst, src in ((33, 10), (34, 11), (17, 55), (18, 56), (20, 35), (21, 44)):
        k[dst] = k.pop(src)
    k[21] = drop_root(k[21], 9, 24, 270)        # the thrown victim falls instead of hanging in the air (her object
                                                 # is ~0.48 m up after the two-fighter anim: lands at ~0.75 m)
    n = len(add_special.sec_items(T[8][1]))
    secs[8][1] = mkd_model.rebuild_section(T[8][1], {i: b for i, b in k.items() if i < min(35, n - 1)})
    n = len(add_special.sec_items(T[10][1]))
    r = recs(X[9][1])
    # MKA leaves some slots NULL that Deception plays: block / duck block OUT (= the INTO anim, played back;
    # an empty slot crashed in 0xFE99D the moment a Blaze let go of block), flip stance, power-up, victory and
    # two attacks: those take Armageddon's INTO anim or else the template's record
    tm = add_special.sec_items(T[10][1])
    r.setdefault(12, r.get(9)); r.setdefault(16, r.get(13))
    secs[10][1] = mkd_model.rebuild_section(T[10][1], {i: r.get(i) or tm[i][2] for i in range(n - 1)})
    m = main_module(T[3][1], mkx.to_be(X[3][1]))
    fn = own_moves(m, proc6(mko_write.Module(B[9][1]), "hunggar_1_attributes")[0])
    at = 4 * m.procs[m.proc_index("bossblaze_player_data") - 1][2]
    struct.pack_into("<I", m.data, at + 4 * 79, fn["throw"])
    movelist(m)
    secs[3][1] = m.build()
    log("sections:", [len(c) for t, c in secs], fn)
    art = os.path.join(mod, "files", "art")
    os.makedirs(art, exist_ok=True)
    open(os.path.join(art, "mka_blaze.ssf"), "wb").write(kh.top_ssf(secs))
    roster = """; BLAZE, the boss of MK: Armageddon (Xbox), converted by tools/mka/bossblaze.py from the user's own disc
[fighter]
name = BLAZE
base = 40
file = art/mka_blaze.ssf
module = bossblaze.mko
portrait = HEAD_MKA_BLAZE
body = BODY_MKA_BLAZE
styles = FLAMES, FLAMES, FLAMES
voice = 27
win = 27
voice_base = 0x%X
pack = %s
special = y %d down down id=0x425D       ; QUAKE SLAM        d,d+Y
special = x %d forward forward id=0x42B1 ; STEAM ROLLER      f,f+X
special = y %d up up id=0x426E           ; CHARGE UP         u,u+Y
special = x %d down up id=0x4229         ; LAVA TELEPORT     d,u+X
; no fatality: Armageddon has none of his own, so the match ends with the last round
reaction = 0x%X %d 0 0 0x52              ; run over by the Steam Roller
reaction = 0x%X %d 0 0 0x52              ; let go by the Inferno Throw
""" % (SOUNDS, ", ".join(NAMES), fn["slam"], fn["roll"], fn["charge"], fn["teleport"], RX_ROLL, fn["r_roll"], RX_THROW, fn["r_throw"])
    snd = os.path.join(mod, "files", "sndsxbox")
    os.makedirs(snd, exist_ok=True)
    roster += "\n; his own sounds\n[sounds]\n"
    for bank, at, cat in (("fighter_blaze", 0, 6), ("c_blaze", 0x60, 5)):   # not 2 (= music category)
        for e in (".mbx", ".msx"):
            b = bytearray(open(os.path.join(mka, "sndsxbox", bank + e), "rb").read())
            if bank + e == "c_blaze.mbx":
                roll_once(b)
            open(os.path.join(snd, bank + e), "wb").write(b)
        nev = struct.unpack_from("<H", open(os.path.join(snd, bank + ".mbx"), "rb").read(), 0xC)[0]
        if at == 0:     # voice lines keyed by Deception's voice index (tools/mka/voice_map.py; Sky Temple scream = 70)
            import voice_map
            for sid, (_, e) in sorted(voice_map.roster_lines(SOUNDS, bank, nev).items()):
                roster += "0x%X = %s %d 1.000 %d\n" % (sid, bank, e, cat)
            continue
        for e in range(nev):
            roster += "0x%X = %s %d 1.000 %d\n" % (SOUNDS + at + e, bank, e, cat)
    import mkda_audio                                  # the announcer: "Blaze" = announcr sample 0x20000025
    # (name calls are sample 0x23 + alphabetical rank: Ashrah 0x23, Baraka 0x24, Blaze 0x25, Bo' Rai Cho 0x26,
    # Chameleon 0x27 = Khameleon's Wii clip sample for sample; the user heard 0x24 as Baraka)
    ann = os.path.join(mod, "audio", "da_names")
    os.makedirs(ann, exist_ok=True)
    e = next(e for e in mkda_audio.entries(open(os.path.join(mka, "sndsxbox", "announcr.msx"), "rb").read()) if e[0] == 0x20000025)
    mkda_audio.write_wav(os.path.join(ann, "27_blaze.wav"), *mkda_audio.pcm(e))
    import mka_fighter                                 # "Blaze wins" (win call 0x80067 = sample 0x20000068)
    mka_fighter.win_call(mka, "bossblaze", 0x80024, os.path.join(mod, "audio", "da_wins", "27_blaze.wav"))
    open(os.path.join(mod, "roster.ini"), "w").write(roster)
    open(os.path.join(mod, "mod.ini"), "w").write("""[mod]
name = Blaze, the boss (MK: Armageddon)
author = imported from your own Xbox disc
version = 0.1
description = The giant Blaze from MK: Armageddon, with his own body, fighting style and special moves.
""")


if __name__ == "__main__":
    build(*sys.argv[1:4])
