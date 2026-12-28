#!/usr/bin/env python3
"""Chameleon (the male one, MK: Armageddon, Xbox) as a fighter for MK: Deception.

usage: chameleon.py <MK: Armageddon Xbox folder with art/ and sndsxbox/> <deception art dir> <out mod dir>

Template = Deception's stock Kitana (mkda_kitana.ssf, data-only main module), like Khameleon. 17 sections:
  0/1 body + second colours, 2 weapon / effects     Armageddon's own (textures repacked, mkx.py)
  3   main module                                   Kitana's data with Chameleon's values; specials below
  6/7/14 Ba Gua                                     Kitana's (a bonus: he has two styles in Armageddon)
  8/9/15 Crane                                      his hand-to-hand style, translated on Baraka's Hung Gar
  10/11/16 Ninja Sword                              his weapon style, translated on Tanya's Tonfa
  12  main animations (his victory pose)
Specials: Armageddon's Chameleon borrows the male ninjas' moves, and Deception still has three of them under the
same script names: Ermac's fireball, Scorpion's teleport kick and Sub-Zero's Cold Shoulder (`*_propell`).
Rain's lightning has no Deception counterpart and is left out. His inputs in Armageddon are not known (the button
tables are shared by function number), so the inputs below are ours. (Dec 15: Armageddon's move list gives GREEN WAVE d,f+X, VANISHING KICK d,b+A,
FREEZING CHARGE b,f+B; LIZARD LIGHTING d,u+Y and SPEEDY SERPENT b,f+A are not ported.)
"""
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import add_special      # noqa: E402
import bossblaze as bb  # noqa: E402
import ces              # noqa: E402
import gc_mko           # noqa: E402
import khameleon as kh  # noqa: E402
import mk7              # noqa: E402
import mkd_model        # noqa: E402
import mko_write        # noqa: E402
import mkx              # noqa: E402

ins, fbits, rows7, proc6, add_rows = kh.ins, kh.fbits, kh.rows7, kh.proc6, kh.add_rows
NAMES = ["chameleon.sec 1", "chameleon_ap.sec 1", "sh_chameleon.sec 1", "chameleon.mko 3", "blood_fx.mko 3",
         "fight_fx.mko 3", "bagua.mko 3", "style_bagua.sec 1", "crane.mko 3", "style_crane.sec 1",
         "ninjasword.mko 3", "style_ninjasword.sec 1", "chameleon_anims.sec 2", "pz_jax_anims.sec 2",
         "bagua_anims.sec 2", "crane_anims.sec 2", "ninjasword_anims.sec 2"]
NATIVE = dict(bb.NATIVE)
NATIVE.update({0x3000026: 51, 0x3000025: 49})   # style change in a combo: next style's id / its function #
DROP = {0x3000023, 0x30000C1}                    # no Deception counterpart
CRANE_ID, SWORD_ID = 16, 84                      # Armageddon's (Crane's combos ask for 84)
SOUNDS = 0x6E00                                  # voices +0.. (fighter_cham), bank c_chameleon +0x60..
TRANSPLANTS = [("fireball", "ermac"), ("teleport", "scorpion"), ("shoulder", "subzero")]


def hit(v):
    return bb.HIT.get(v, kh.HIT.get(v, 0x15))


def translate(a, m, P, F, num, adesc, n49=None):
    """attributes + code of Armageddon style functions F into Deception module m"""
    for i, f in F:
        attr, at = 0, None
        if f["attr"]:
            r = rows7(a, a["procs"][f["attr"] - 1]["name"])[1][0]
            at = r[:12] + [bb.HEIGHT.get(r[12], 0), 0x20000002, 0, 1]
            attr = add_rows(m, f["name"] + "_attributes", adesc, [at])
        code = []
        for wd, n, hi, args in mk7.ins(a, f):
            if n in (0x12, 1, 0x14) or n in DROP:
                continue
            k = NATIVE[n]
            if k == 71:
                if at is None:
                    continue
                code += bb.attack_code(attr, at) + ins(71, args[0], attr, hit(args[2]))
            else:
                if k == 2:
                    args = [num[args[0]]]
                elif k == 49 and n49:
                    args = [n49(args[0])]
                code += ins(k, *args)
        m.add_func(f["name"], code + [0], attr)


def ai_rows(a, m, t, pre, tpre):
    P = {}
    have = {p["name"] for p in a["procs"]}
    for k in ("hi_fast", "hi_reach", "medium_attack", "medium", "low", "knockdown", "popup", "antiair", "test"):
        if pre + k in have:
            ok = []
            for r in rows7(a, pre + k)[1]:
                e = r.index(0xFFFFFFFF)
                if e and all(x < 25 for x in r[:e]):
                    ok.append(r)
            P["medium_attack" if k == "medium" else k] = add_rows(m, pre + k, proc6(t, tpre + "hi_fast")[0],
                                                                  ok + [[0xFFFFFFFF] + [0] * 15])
    return P


def blank(tmpl):
    m = mko_write.Module(tmpl)
    m.funcs, m.code, m.procs = [], bytearray(), []
    m.data, m.names, m.s4c = bytearray(), bytearray(), bytearray(b"\0\0\0\0")
    return m


def crane(src, tmpl, sword_src):
    """Armageddon's crane.mko -> Deception style module (Baraka's hunggar.mko gives the record layouts)"""
    a, w = mk7.parse(src), mk7.parse(sword_src)
    t, m = mko_write.Module(tmpl), blank(tmpl)
    s = lambda x: add_special.add_string(m, x.encode())
    P = ai_rows(a, m, t, "crane_", "hunggar_")
    F = [(i + 1, f) for i, f in enumerate(a["funcs"]) if f["name"].startswith("crane_")]
    num = {i: k + 1 for k, (i, f) in enumerate(F)}
    sw = [f["name"] for f in w["funcs"] if is_sword(f["name"])]
    n49 = lambda x: sw.index(w["funcs"][x - 1]["name"]) + 1
    desc, ty, old = proc6(t, "hunggar_data")
    ty7, r7, refs = rows7(a, "crane_data")
    w7, dw = r7[0], list(old[0])
    dw[0] = CRANE_ID
    dw[3:7] = [s("TGA_STYLE_CRANE"), kh.LABEL_W[0], s("style_crane.sec"), s("crane_anims.sec")]
    slots = [i for i, x in enumerate(ty) if x == 3][:25]
    slots7 = [i for i, x in enumerate(ty7) if x == 3][:25]
    for i in range(7, slots[0]):
        if ty[i] == 2 and ty7[i - 1] == 2:
            dw[i] = w7[i - 1]
        elif ty[i] == 0x85:
            r = w7[i - 1] if ty7[i - 1] == 0x85 else 0
            nm = a["procs"][(refs[r & 0xFFFF] & 0x7FFFFFFF) - 1]["name"].replace("crane_", "") if r else ""
            dw[i] = P.get(nm, 0)
    for i, j in zip(slots, slots7):
        dw[i] = num[w7[j]]
    add_rows(m, "crane_data", desc, [dw])
    m.s58 = len(m.procs)
    translate(a, m, P, F, num, proc6(t, "hunggar_1_attributes")[0], n49)
    return m.build()


def is_sword(n):
    return n.startswith("ninjasword") or n.startswith("ninsword")


def ninja_sword(src, tonfa):
    """Armageddon's ninjasword.mko -> Deception weapon style (Tanya's tonfa.mko gives the record layouts)"""
    a = mk7.parse(src)
    t, m = mko_write.Module(tonfa), blank(tonfa)
    s = lambda x: add_special.add_string(m, x.encode())
    P = {}
    for k in ("trail_anchors", "weapon_bones", "trail_bones", "trail_tails"):
        P[k] = add_rows(m, "ninjasword_" + k, proc6(t, "tonfa_" + k)[0], rows7(a, "ninjasword_" + k)[1])
    desc, ty, old = proc6(t, "tonfa_right_desc")
    wd = rows7(a, "ninjasword_desc")[1][0][:28]
    names = {0: "WEAPON", 12: "WEAPON_TR", 17: "WEAPON_RF"}
    refs = {1: "weapon_bones", 13: "trail_bones", 15: "trail_anchors", 16: "trail_tails"}
    for i in range(28):
        if i in names:
            wd[i] = s(names[i])
        elif i in refs:
            wd[i] = P[refs[i]]
    wd[23] = old[0][23]
    P["desc"] = add_rows(m, "ninjasword_weapon_desc", desc, [wd])
    P.update(ai_rows(a, m, t, "ninjasword_", "tonfa_"))
    F = [(i + 1, f) for i, f in enumerate(a["funcs"]) if is_sword(f["name"])]
    num = {i: k + 1 for k, (i, f) in enumerate(F)}
    byname = {f["name"]: num[i] for i, f in F}
    desc, ty, old = proc6(t, "tonfa_data")
    dw = list(old[0])
    ty7, r7, refs7 = rows7(a, "ninjasword_data")
    b7 = r7[0]
    dw[0:7] = [SWORD_ID, P["desc"], 0, s("TGA_STYLE_NINSWORD"), kh.LABEL_W[0], s("style_ninjasword.sec"),
               s("ninjasword_anims.sec")]
    ai = False
    for i in range(7, len(ty)):
        if ty[i] == 0x85:
            ai = True
        if not ai and ty[i] == 2 and ty7[i - 1] == 2:
            dw[i] = b7[i - 1]
    for i in range(7, len(ty)):
        if ty[i] == 0x85:
            r = b7[i - 1] if ty7[i - 1] == 0x85 else 0
            nm = ""
            if r & 0x80000000:
                q = refs7[r & 0xFFF]
                nm = a["procs"][(q & 0x7FFFFFFF) - 1]["name"].replace("ninjasword_", "")
            dw[i] = P.get(nm, 0)
    slots = [i for i, x in enumerate(ty) if x == 3]
    slots7 = [i for i, x in enumerate(ty7) if x == 3][:25]
    for i, j in zip(slots, slots7):
        dw[i] = num.get(b7[j], byname["ninjasword_1"])
    add_rows(m, "ninjasword_data", desc, [dw])
    m.s58 = len(m.procs)
    translate(a, m, P, F, num, proc6(t, "tonfa_1_attributes")[0])
    return m.build()


def labels(T, xart):
    lab = lambda f, k: kh.letters(kh.label_image(xart, f, k))
    gap = (0, 5, {})
    cho, dra, leo = lab("ashrah.ssf", 8), lab("subzero.ssf", 10), lab("cassius.ssf", 10)
    crane_ = kh.write_label(T[9][1], [cho[0], dra[1], dra[2], dra[5], leo[1]], "TGA_STYLE_CRANE")
    cw = kh.LABEL_W[0]
    kat, mug, joj, sai, hook = (lab("kenshi.ssf", 12), lab("scorpion.ssf", 12), lab("boraicho.ssf", 12),
                                lab("mileena.ssf", 12), lab("kabal.ssf", 12))
    sword = kh.write_label(T[11][1], [kat[4], mug[4], kat[4], joj[0], kat[1], gap, sai[0], hook[5], hook[6],
                                      hook[7], hook[8]], "TGA_STYLE_NINSWORD")
    return crane_, cw, sword, kh.LABEL_W[0]


def main_module(old, src):
    """Kitana's data-only module with Chameleon's names and values"""
    a = mk7.parse(src)
    m = mko_write.Module(old)
    for tab in (m.funcs, m.procs):
        for r in tab:
            r[0] = m.add_name(m.name(r[0]).replace("mkda_kitana", "chameleon"))
    s = lambda x: add_special.add_string(m, x.encode())

    def values(dst, srcname):
        r = rows7(a, srcname)[1]
        m.set_proc_words(m.proc_index(dst), [x for q in r for x in q], len(r))
    values("chameleon_bones", "chameleon_bone_list")
    values("chameleon_obj_to_shadow_bones_map", "chameleon_obj_to_shadow_bones_map")
    values("chameleon_ground_collision", "chameleon_ground_collision_map")
    values("chameleon_limb_piece_pivots", "chameleon_limb_piece_pivots")
    values("chameleon_limb_assembly_pivots", "chameleon_limb_assembly_pivots")
    i = m.proc_index("chameleon_shadow_bones_map")
    struct.pack_into("<I", m.data, 4 * m.procs[i - 1][2], rows7(a, "chameleon_shadow_bone_list")[1][0][0])
    i = m.proc_index("chameleon_styles")
    m.set_proc_words(i, [s("crane.mko"), s("bagua.mko"), s("ninjasword.mko")], 3)
    import add_cloth
    rows = [[r[0]] + r[1:10] for r in rows7(a, "chameleon_cloth_data")[1]]
    p = m.add_proc("chameleon_cloth_data", add_cloth.DESC, b"".join(struct.pack("<10I", *r) for r in rows), len(rows))
    f = m.add_func("chameleon_cloth", ins(0xFF000012, 2, p) + ins(0xFF000003, 0, 2) + ins(0xFF000001, 0, 2) +
                   ins(303, p, len(rows)) + [0])
    for k in (0, 1):
        m.funcs[k][1] = m.funcs[f - 1][1]
    i = m.proc_index("chameleon_player_data")
    at = 4 * m.procs[i - 1][2]
    pd = lambda k, v: struct.pack_into("<I", m.data, at + 4 * k, v)
    pd(0, struct.unpack_from("<I", m.data, at)[0] | 1)      # male (FINISH HIM; Kitana's player data says female)
    for ks, v in (((1, 10), "chameleon.sec"), ((3, 12), "chameleon_anims.sec"), ((19, 21), "chameleon_ap.sec"),
                  ((23,), "sh_chameleon.sec")):
        for k in ks:
            pd(k, s(v))
    for k in (7, 16):
        pd(k, fbits(0.04))
    for k in (17, 18):
        pd(k, k - 16)
    return m.build()


def no_envmap(sec):
    """Armageddon flags 13 of his body materials as environment-mapped (MK material extension 0x895303
    word 0 bit 31, word 1 bit 0x10000000) without the texture chunk Deception's reader then expects:
    the material got no env-map data and drawing it crashed (0x1EEA89). Cleared in place."""
    b = mkx.envmap(sec)
    # his skin is invisible in Armageddon (only a faint rim shows), like Khameleon's: the 2x2 texture "skin"
    # gets the name "chsk" (same length: material String chunks and the texture's own name are rewritten in
    # place), which the recomp (limbcut.inc.c) draws see-through. Other fighters' "skin" stays untouched.
    b = bytes(b).replace(b"\x02\x00\x00\x00\x08\x00\x00\x00\xff\xff\x03\x18skin\x00",
                         b"\x02\x00\x00\x00\x08\x00\x00\x00\xff\xff\x03\x18chsk\x00")
    old = b"\x04skin\x02\x00\x00\x00\x02\x00\x00\x00"
    assert b.count(old) == 1
    return b.replace(old, b"\x04chsk" + old[5:])


def trail(sec, xart):
    """Armageddon's WEAPON_TR has no MK material data, and drawing it crashed (0x1EEA89, NULL material
    plugin). Deception's trails are all the same generic mesh: take Drahmin's and write the sword's
    trail texture name into it (as gc_fighter.trail_model does for the GameCube bosses)."""
    items = add_special.sec_items(sec)
    i, item = next((i, b) for i, (t, n, b) in enumerate(items) if n == "WEAPON_TR")
    sh = ces.top_chunks(open(os.path.join(xart, "mkda_drahmin.ssf"), "rb").read())[2][1]
    out = bytearray(next(b for t, n, b in add_special.sec_items(sh) if n == "WEAPON_TR"))
    q = out.find(b"broadsword_trail")
    size = struct.unpack_from("<I", out, q - 8)[0]
    nb = b"fujin_katana_trail"
    assert struct.unpack_from("<I", out, q - 12)[0] == 2 and len(nb) < size and nb in item
    out[q:q + size] = nb + bytes(size - len(nb))
    out[0:8] = item[0:8]                         # texture range of this model
    return mkd_model.rebuild_section(sec, {i: bytes(out)})


def base_file(mka, xart, log=print):
    X = gc_mko.ssf_sections(os.path.join(mka, "art", "chameleon.ssf"))
    T = ces.top_chunks(open(os.path.join(xart, "mkda_kitana.ssf"), "rb").read())
    hg = ces.top_chunks(open(os.path.join(xart, "baraka.ssf"), "rb").read())[9][1]
    tonfa = ces.top_chunks(open(os.path.join(xart, "tanya.ssf"), "rb").read())[11][1]
    assert len(X) == 13 and len(T) == len(NAMES)
    secs = [list(x) for x in T]
    secs[0][1] = no_envmap(mkx.section(X[0][1]))
    secs[1][1] = no_envmap(mkx.section(X[1][1]))
    secs[2][1] = trail(mkx.section(X[2][1]), xart)
    secs[3][1] = main_module(T[3][1], mkx.to_be(X[3][1]))
    secs[9][1], cw, secs[11][1], sw = labels(T, xart)
    kh.LABEL_W[0] = cw
    secs[8][1] = crane(mkx.to_be(X[7][1]), hg, mkx.to_be(X[8][1]))
    kh.LABEL_W[0] = sw
    secs[10][1] = ninja_sword(mkx.to_be(X[8][1]), tonfa)
    recs = lambda sec: {i: mkx.anim(b) for i, (t, n, b) in enumerate(add_special.sec_items(sec)) if b[:3] == b"MKA"}
    k = recs(X[9][1])
    vic = {33: k[58], 34: k[59]}                     # V_kunlao_1 into / loop
    secs[12][1] = mkd_model.rebuild_section(T[12][1], vic)
    for dst, src in ((15, 11), (16, 12)):
        n = len(add_special.sec_items(T[dst][1]))
        r = recs(X[src][1])
        secs[dst][1] = mkd_model.rebuild_section(T[dst][1], {i: r.get(i, b"") for i in range(min(n - 1, 78))})
    log("sections:", [len(c) for t, c in secs])
    return kh.top_ssf(secs)


def build(mka, xart, mod, work, log=print):
    cur = os.path.join(work, "chameleon.ssf")
    open(cur, "wb").write(base_file(mka, xart, log))
    names = list(NAMES)

    def tool(script, *args):
        r = subprocess.run([sys.executable, os.path.join(HERE, "..", "mkda", script)] + list(args), cwd=REPO,
                           capture_output=True, text=True)
        if r.returncode:
            raise SystemExit("%s %s failed:\n%s%s" % (script, args, r.stdout[-2000:], r.stderr[-3000:]))
        return r.stdout
    for k, donor in TRANSPLANTS:
        nxt = os.path.join(work, "chameleon_%s.ssf" % k)
        txt = tool("add_special.py", cur, os.path.join(xart, donor + ".ssf"),
                   os.path.join(HERE, "fighters", "chameleon_%s.ini" % k), nxt)
        for ln in txt.splitlines():
            if "WARNING" in ln:
                log("  %s: %s" % (k, ln.strip()))
            if "to the end of `extra =`" in ln:
                names += [x.strip() for x in ln.split("`")[1].split(",")]
        cur = nxt
    nxt = os.path.join(work, "chameleon_moves.ssf")
    tool("movelist.py", cur, os.path.join(HERE, "fighters", "chameleon_movelist.txt"), nxt)
    d = open(nxt, "rb").read()
    mk, m = add_special.main_module(d)
    fn = {k: m.func_index("chameleon_" + k) for k, donor in TRANSPLANTS}
    T = ces.top_chunks(d)
    log("%d sections, scripts %d bytes" % (len(T), sum(len(c) for (t, c), nm in zip(T, names) if nm.endswith(" 3"))))
    assert len(T) == len(names) <= 22
    art = os.path.join(mod, "files", "art")
    os.makedirs(art, exist_ok=True)
    open(os.path.join(art, "mka_chameleon.ssf"), "wb").write(d)
    roster = """; CHAMELEON (MK: Armageddon, Xbox), converted by tools/mka/chameleon.py from the user's own disc
[fighter]
name = CHAMELEON
base = 39
file = art/mka_chameleon.ssf
module = chameleon.mko
portrait = HEAD_MKA_CHAMELEON
body = BODY_MKA_CHAMELEON
styles = CRANE, BA GUA, NINJA SWORD
voice = 28
win = 28
voice_base = 0x%X
pack = %s
special = x %d down forward              ; GREEN WAVE        d,f+X  (Ermac's fireball)
special = a %d down back                 ; VANISHING KICK    d,b+A  (Scorpion's teleport kick)
special = b %d back forward window=30 id=0x1214 ; FREEZING CHARGE b,f+B (Sub-Zero's Cold Shoulder)
; no fatality: Armageddon has none of his own, so the match ends with the last round
""" % (SOUNDS, ", ".join(names), fn["fireball"], fn["teleport"], fn["shoulder"])
    snd = os.path.join(mod, "files", "sndsxbox")
    os.makedirs(snd, exist_ok=True)
    roster += "\n; his own sounds\n[sounds]\n"
    for bank, at, cat in (("fighter_cham", 0, 6), ("c_chameleon", 0x60, 5)):   # not 2 (= music category)
        for e in (".mbx", ".msx"):
            open(os.path.join(snd, bank + e), "wb").write(open(os.path.join(mka, "sndsxbox", bank + e), "rb").read())
        nev = struct.unpack_from("<H", open(os.path.join(snd, bank + ".mbx"), "rb").read(), 0xC)[0]
        if at == 0:     # voice lines keyed by Deception's voice index (tools/mka/voice_map.py; Sky Temple scream = 70)
            import voice_map
            for sid, (_, e) in sorted(voice_map.roster_lines(SOUNDS, bank, nev).items()):
                roster += "0x%X = %s %d 1.000 %d\n" % (sid, bank, e, cat)
            continue
        for e in range(nev):
            roster += "0x%X = %s %d 1.000 %d\n" % (SOUNDS + at + e, bank, e, cat)
    import mkda_audio              # the announcer: "Chameleon" = announcr sample 0x20000027 (identical to Khameleon's Wii clip; 0x26 is Bo' Rai Cho)
    ann = os.path.join(mod, "audio", "da_names")
    os.makedirs(ann, exist_ok=True)
    e = next(e for e in mkda_audio.entries(open(os.path.join(mka, "sndsxbox", "announcr.msx"), "rb").read())
             if e[0] == 0x20000027)
    mkda_audio.write_wav(os.path.join(ann, "28_chameleon.wav"), *mkda_audio.pcm(e))
    import mka_fighter                             # "Chameleon wins" (win call 0x80069)
    mka_fighter.win_call(mka, "chameleon", 0x80026, os.path.join(mod, "audio", "da_wins", "28_chameleon.wav"))
    open(os.path.join(mod, "roster.ini"), "w").write(roster)
    open(os.path.join(mod, "mod.ini"), "w").write("""[mod]
name = Chameleon (MK: Armageddon)
author = imported from your own Xbox disc
version = 0.1
description = The male Chameleon from MK: Armageddon, with his own body, Crane and Ninja Sword styles, voice and borrowed ninja specials.
""")


if __name__ == "__main__":
    import tempfile
    a = sys.argv[1:]
    with tempfile.TemporaryDirectory() as w:
        build(a[0], a[1], a[2], w)
