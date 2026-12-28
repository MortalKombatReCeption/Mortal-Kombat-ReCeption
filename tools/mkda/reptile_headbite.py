#!/usr/bin/env python3
"""Reptile's own fatality from MK: Deadly Alliance (he leaps onto the opponent's shoulders and bites
the head off), rebuilt as an MKD fatality script. MKDA ran it in engine code (only the camera was a
script), so only the animations come from MKDA; the script is modelled on Hotaru's
necktwist_fatality (hotaru.ssf chunk 2, function #14): same fighter lock (n276 / n1413 x2 / n156),
then the head comes off with n1418(victim, limb 0 = head, 1) as Midway's fatalities do
(victim = fatality block offset 0x1C, read with FF02/FF04/FF07/FF03/FF01).

usage: reptile_headbite.py <fighter.ssf> <mkda reptile.ssf> <out.ssf> [bite frame] [jump end]
  - rebuilds the fighter's fat_anims_spinerip.sec (stand-in Spine Rip) with Reptile's 6 fatality
    anims in slots 0-5; the head bite is fatality 1, fatality 2 is cleared
  - adds function `reptile_headbite_fatality`
  - *_fat_data_tbl: record 0 (fatality 1) = head bite, record 1 (fatality 2) = the old record 0
Anim ids: 0x1B3 + slot of the fatality's .sec (fighter independent; the victim plays them too).
"""
import os
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mkd_model    # noqa: E402
import mka_convert  # noqa: E402
import anim_swap    # noqa: E402
import add_special  # noqa: E402

PH = 0xBABABABA            # argument patched at run time by FF01
F = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]
# Limits found the hard way:
#  * a fighter pack can't have more than 22 sections (a 23rd is never registered:
#    FUN_001B2940 returns NULL and the fight load crashes in 0x1B28E0);
#  * fatality anims are ids 0x1B3..0x1B8 = slots 0-5 of the fatality's section only (anims put in
#    slots 6+ of a shared section crash the victim's fatality task in 0xFE99D).
#  * pointing a fatality record at a base-pack anim section (Drahmin's unused iron_club_anims.sec)
#    crashed while the fatality loaded it (FUN_000779D0 -> FUN_001B2E30 -> 0x12CEF2).
# So the anims REPLACE the stand-in Spine Rip's fatality section (an `extra` record, which loads
# fine at fatality time), in its layout (slots 1-3 the performer's phases, 4-5 the victim's), and
# the head bite becomes the only fatality (record 1 cleared).
# Slot 0 is NOT a script anim: the engine reads it when the fatality starts (a 2-frame
# "*_2plyr_start" anim whose type-7 track on 0x30000 = {frame, x, y, z (mm), 0, 3, 0, ...} places
# the victim relative to the performer; every MKD fatality section has one). It stays the
# template's FT_spinerip_1_2plyr (victim 1.45 m away), which matches the distance the MKDA victim
# anims are authored at (FT_R_reptile_turn root z -1.38..-1.47, same as FT_R_spinerip_1_in).
# Putting a normal anim there crashed at fatality start (0x1E6D96) or misplaced both fighters.
SLOTS = {1: "FT_reptile_jump.mka", 2: "FT_reptile_combined",
         3: "FT_reptile_jumpoff.", 4: "FT_R_reptile_turn.m", 5: "FT_R_reptile_fall.m"}
P_JUMP, P_COMBINED, P_JUMPOFF, V_TURN, V_FALL = 1, 2, 3, 4, 5
# The fatality's anim section is looked up BY NAME across all loaded packs, first match wins:
# keeping Scorpion's name "fat_anims_spinerip.sec" made the game load Scorpion's own section (his
# spine-rip anims played, Reptile's never did). So the section gets its own name; roster.ini's
# `extra` entry for this section must use the same name.
TARGET_NAME = "fat_anims_headbite.sec"


KEY_SIZE = {1: 8, 4: 8, 5: 4, 6: 4, 7: 20}   # every track is a list of keys starting with u16 frame


def hold_to(z, n):
    """MKA3 record lengthened to `n` frames by holding the last pose: each track gets one more
    key at frame n copying its last key. (Only raising the header's frame count, as v1.7 did,
    made the engine read past the end of the dense root track: garbage root positions, the
    victim jumped ~9 m away.)"""
    tr = mka_convert.tracks(z)
    t0 = 0x3C
    datas = []
    for i, (t, b, o) in enumerate(tr[:-1]):
        d = z[o:tr[i + 1][2]]
        k = KEY_SIZE[t]
        assert len(d) % k == 0, (t, b, len(d))
        last = d[-k:]
        f_last = struct.unpack_from("<H", last)[0]
        # root translation keys (type 1) are dense (one per frame, indexed by frame): fill every
        # frame; the other tracks are sparse keyframe lists: one closing key is enough
        frames = range(f_last + 1, n + 1) if t == 1 else [n]
        datas.append(d + b"".join(struct.pack("<H", f) + last[2:] for f in frames if f > f_last))
    tail = z[tr[-1][2]:]
    head = bytearray(z[:t0])
    struct.pack_into("<I", head, 0x18, n)
    off = t0 + 12 * len(tr)
    table, body = b"", b""
    for (t, b, o), d in zip(tr[:-1], datas):
        table += struct.pack("<3I", t, b, off + len(body))
        body += d
    table += struct.pack("<3I", 0, 0, off + len(body))
    return bytes(head) + table + body + tail


def ins(nat, *args):
    return [nat, len(args)] + list(args)


def fighter_arg(off, arg):
    """Like fighter(), but patches argument `arg` (0-based) of the next instruction."""
    return (ins(0xFF000002, 0xA, 0) + ins(0xFF000004, 2, 3) + ins(0xFF000007, 2, 2, 0xA, off, 0xD4, 4)
            + ins(0xFF000003, 0, 2) + ins(0xFF000001, 0, 2 + arg))


VOMIT = 0x1F5        # s4c offset (1-based) of "vomit", the green spray of Bo' Rai Cho's puke
                     # (boraicho_fx.mko, already in the pack for the acid spit special)
SPRAY = (90, 102, 114, 126, 138, 150)   # combined-anim frames: acid sprayed onto the head


def fighter(off):
    """FF block that loads the fighter at fatality-block offset `off` into the next instruction's
    first argument (0x10 / 0x28 = the two fighters locked by n1413, 0x1C = the victim)."""
    return (ins(0xFF000002, 0xA, 0) + ins(0xFF000004, 2, 3) + ins(0xFF000007, 2, 2, 0xA, off, 0xD4, 4)
            + ins(0xFF000003, 0, 2) + ins(0xFF000001, 0, 2))


VOMIT_START = None   # function # of start_boraicho_vomit in the fighter's main module (set in main)
SPLAT = 0x1FD        # s4c offset of "vomitsplat"
COLLAPSE = 250.0     # jump-off frame at which the staggering body falls (SKULL only)
SND = 0x7C00         # da_reptile's sound ids (recipe `sounds = 0x7c00`): c_reptile event e = SND + e, voice v = SND + 0x40 + v
# DA 0x648C0's sounds (DA sound id -> c_reptile event via mkda_sounds.BANKS; voice groups via mkda_sounds.GROUPS)
S_LEAP, S_LAND, S_PUSH = SND + 0x4B, SND + 0x68, SND + 0x6B   # fighter_reptile voice 0x436 / groups 0xB, 0xC
S_SPRAY, S_SMOKE = SND + 0x0E, SND + 0x0D                     # 0x171, 0x170
S_TONGUE, S_T2, S_GULP, S_T4, S_T5 = SND + 0x0A, SND + 0x0B, SND + 0x0C, SND + 0x0F, SND + 0x10   # 0x16D 0x16E 0x16F 0x172 0x173
SKULL = False        # the pack has REPSKULL (add_prop.py before this step)


def script(bite, jump_end, combined_end, head_off=0x1C):
    """Same shape as Hotaru's necktwist / the spine rip: 'in' pair (n34 performer + n35 victim),
    fighter lock, then the 2-fighter anim queued with n28 (it moves both fighters relative to each
    other, so the victim ends up where Reptile lands), then the 'out' pair."""
    a = lambda slot: 0x1B3 + slot
    w = []
    # n728 returns the victim and FF05 keeps it in register 0xD, which n35 (victim anim) uses;
    # without it the victim task crashes in 0xFE99D
    w += ins(728) + ins(0xFF000005, 0xD, 0)
    w += ins(34, a(P_JUMP), 0x23)            # Reptile: crouch and leap
    if SKULL:
        w += ins(162, S_LEAP)
    w += ins(35, a(V_TURN), 0x23)            # victim: turn
    # FUN_00077A40 sets object flags 0x100 / 0x200 on the fighters when the fatality starts; with
    # bit 9 (0x200) the floor-contact code (0x135F7F..0x136032) keeps pulling the fighter down
    # until his lowest collision sphere touches the floor, which capped Reptile's pelvis at ~1.2 m.
    # Sindel's levitation fatality clears both bits on the performer (participant +0x04) with
    # n103(obj, 8, 0) / n103(obj, 9, 0); same here so the leap and the shoulder ride keep their height.
    w += fighter(0x04) + ins(103, PH, 8, 0)
    w += fighter(0x04) + ins(103, PH, 9, 0)
    w += ins(276, F(1.0))
    w += fighter(0x10) + ins(1413, PH, F(1.0))
    w += fighter(0x28) + ins(1413, PH, F(1.0))
    w += ins(156)
    if SKULL:
        w += ins(52, 0xEB, 0)                # our cameras (host native 52 op 0xEB, classic.inc.c)
    w += ins(28, a(P_COMBINED), F(1.0))      # queue the 2-fighter anim (on the shoulders, bite)
    if SKULL:
        w += ins(129, F(40.0)) + ins(52, 0xEB, 1) + ins(162, S_LAND)
    else:
        w += ins(1432, 0x14)                 # (a voice call)
    # acid spray from Reptile's mouth (performer object +0x04, bone slot 16 = head) while he leans
    # over the victim's head, as in MKDA: n1470(effect, object, bone) as start_boraicho_vomit
    # attaches it to its projectile; re-started every 12 frames for a continuous stream
    # DA: combined frame 124 the acid drips from his mouth for 88 ticks, 130 green smoke rises from her head
    # (host native 52 op 0xEE 0 / 1, classic.inc.c), 175 the head is gone
    if SKULL:
        w += ins(129, F(124.0)) + ins(52, 0xEB, 2) + ins(52, 0xEE, 0) + ins(162, S_SPRAY)
        w += ins(129, F(130.0)) + ins(52, 0xEE, 1) + ins(162, S_SMOKE)
    for fr in (SPRAY if not SKULL else ()):
        w += ins(129, F(fr))
        if SKULL and fr == SPRAY[0]:
            w += ins(52, 0xEB, 2)
        if VOMIT_START:     # a real acid stream: the spit special's projectile, as a child task
            w += ins(0xFF000013, VOMIT_START)
        w += fighter_arg(0x04, 1) + ins(1470, VOMIT, PH, 0x10)        # glob at the mouth
        if not SKULL:      # (the splash stayed in the air where the head had been)
            w += fighter_arg(head_off, 1) + ins(1470, SPLAT, PH, 0x10)    # splash on her head
    w += ins(129, F(bite))
    # head off: n1418(victim fighter object, limb 0 = head, 1) creates the severed head as its own
    # object (FUN_0015D580 -> FUN_00130EE0, which crashes on NULL).
    # Participant block (FUN_00077A40 passes &DAT_0046BC50): +0x04 performer object, +0x10
    # performer anim controller, +0x1C victim object, +0x28 victim anim controller. As in
    # spear2head_fatality: n1418 makes the head piece, n1467(victim, limb, 1) takes it off the body.
    if SKULL:   # DA: the acid melts the head down to the skull (host native 52 op 0xEA, classic.inc.c)
        w += ins(52, 0xEA)
    else:
        w += fighter(head_off) + ins(1418, PH, 0, 1)
        w += fighter(head_off) + ins(1467, PH, 0, 1)
        w += ins(175, 5)
    w += ins(129, F(combined_end))
    w += ins(156)
    w += ins(35, a(V_FALL), 0x23)            # victim: collapse
    w += ins(34, a(P_JUMPOFF), 0x23)         # Reptile: jump off
    if SKULL:
        w += ins(52, 0xEB, 3)
        # DA's "fall" is a headless stagger and DA dropped the body in engine code: op 0xEC 0 puts her
        # object back on the floor (the 2-fighter anim left it ~0.9 m low: she staggered inside the
        # floor), op 0xEC 1 makes her fall on her back and stay down (classic.inc.c cl_rp_body)
        w += ins(52, 0xEC, 0)
        w += ins(129, F(24.0)) + ins(162, S_PUSH)
        # DA: at jump-off frame 124 his long tongue reaches out to the skull (op 0xEE 2), at 175 the skull comes off
        # and the tongue pulls it into his mouth (op 0xED; face poses from tools/mkda/face_anims.py)
        w += ins(129, F(124.0)) + ins(52, 0xEE, 2) + ins(162, S_TONGUE)
        w += ins(129, F(138.0)) + ins(162, S_T2)
        w += ins(129, F(175.0)) + ins(52, 0xED) + ins(162, S_GULP)
        w += ins(129, F(185.0)) + ins(162, S_T4)
        w += ins(129, F(COLLAPSE)) + ins(52, 0xEC, 1) + ins(52, 0xEB, 4)
        w += ins(129, F(320.0)) + ins(162, S_T5)
    # wait for the whole jump-off / collapse (both 399 frames): ending earlier let the victim's
    # task go back to her stance and she got up again
    w += ins(129, F(398.0))
    w += ins(156)
    return w + [0]


def main():
    fp, mp, outp = sys.argv[1:4]
    bite = float(sys.argv[4]) if len(sys.argv) > 4 else None
    jump_end = float(sys.argv[5]) if len(sys.argv) > 5 else 85.0
    d = open(fp, "rb").read()
    R = anim_swap.anim_items(open(mp, "rb").read())
    T = ces.top_chunks(d)
    # template: the fighter's Scorpion spine-rip fatality section (13 items, slot 0 = 2-player anim)
    tmpl = tk = None
    for k, (t, c) in enumerate(T):
        r = ces.nested_items(c) if c[:4] == b" CES" else None
        if r and any(b[:3] == b"MKA" and mka_convert.name(b).startswith("FT_spinerip") for tt, x, b in r[1]):
            tmpl, tk = c, k
            break
    if tmpl is None:
        raise SystemExit("no fat_anims_spinerip.sec in the fighter to use as template")
    n = struct.unpack_from("<I", tmpl, 0x10)[0]
    rep = {i: b"" for i in range(1, n - 1)}      # slot 0 (the 2plyr placement anim) is kept
    for slot, nm in SLOTS.items():
        z = R[nm[:19]]
        rec = bytearray(mka_convert.retarget(z))
        if slot == V_TURN:
            # the victim's 'in' anim must last as long as Reptile's leap (the spine rip's R_in and
            # in are both 121 frames): a 9-frame turn runs out and the victim task crashes in
            # 0xFE99D. Longer frame count, same keys: the last pose is held.
            # cover the leap AND the ride: the victim's own anim task keeps reading this anim
            # while the 2-fighter anim plays, and running past its end crashed in 0xFE99D
            jl = struct.unpack_from("<I", R[SLOTS[P_JUMP][:19]], 0x18)[0]
            cl = struct.unpack_from("<I", R[SLOTS[P_COMBINED][:19]], 0x18)[0]
            rec = bytearray(hold_to(bytes(rec), jl + cl + 30))
        if slot == V_FALL:
            # the script waits 398 frames for the jump-off; the collapse is held lying down well past
            # that so the victim's task never runs off its end before the fatality is over
            rec = bytearray(hold_to(bytes(rec), 600))
        rep[slot] = bytes(rec)
        print("  slot %d (anim 0x%x) %s, %d frames" % (slot, 0x1B3 + slot, nm, struct.unpack_from("<I", z, 0x18)[0]))
    combined_end = struct.unpack_from("<I", R["FT_reptile_combined"], 0x18)[0] - 1.0
    sec = mkd_model.rebuild_section(tmpl, rep)

    global SKULL
    SKULL = any(c[:4] == b" CES" and any(n == "REPSKULL" for t, n, b in add_special.sec_items(c)) for t, c in T)
    print("REPSKULL in the pack: %s" % SKULL)
    if bite is None:
        bite = 175.0 if SKULL else 156.0     # DA swaps the head for the skull at combined frame 175
    k, m = add_special.main_module(d)
    global VOMIT_START
    VOMIT_START = next((i + 1 for i, fn in enumerate(m.funcs) if m.name(fn[0]) == "start_boraicho_vomit"), None)
    print("start_boraicho_vomit = function #%s" % VOMIT_START)
    f = m.add_func("reptile_headbite_fatality", script(bite, jump_end, combined_end))
    ti = [i for i, p in enumerate(m.procs) if m.name(p[0]).endswith("_fat_data_tbl")][0]
    name, doff, widx, count = m.procs[ti]
    words = list(struct.unpack_from("<%dI" % (6 * count), m.data, 4 * widx))
    old0 = words[0:6]
    words[6:12] = [0] * 6                                 # no fatality 2 (its anims are gone)
    words[0:6] = [add_special.add_string(m, TARGET_NAME.encode()), f, 0, F(2.0), F(4.0), 0x20]
    m.set_proc_words(ti + 1, words, count)
    d = mkd_model.rebuild_ssf(d, {k: m.build(), tk: sec})
    open(outp, "wb").write(d)
    print("function #%d reptile_headbite_fatality (bite at frame %g); fatality 1 = head bite, no fatality 2; wrote %s"
          % (f, bite, outp))


if __name__ == "__main__":
    main()
