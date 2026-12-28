#!/usr/bin/env python3
"""A neutral fighter for MK: Deception out of Armageddon's Kreate-a-Fighter parts (cap.ssf), based on no character.

usage: cap_fighter.py <MK: Armageddon Xbox folder> <deception art dir> <out mod dir> male|female [name]
       cap_fighter.py <MK: Armageddon Xbox folder> <deception art dir> <mods/mka_kreate> library

library = the mod the importer makes: files/kreate/ with both fighters as hidden bases for the editor's "Kreate New
Fighter" (they are not on the select screen) and library.ini, which also opens KREATE-A-FIGHTER in the main menu.

Body = plain body parts joined by cap_body.py, stance / steps / attacks from the Kreate-a-Fighter lists, victory pose from
its victory list. No special moves, no voice of its own. The files are those of any other fighter mod (roster.ini,
files/art/<x>.ssf), so the editor can copy it, put a custom model on it and change its styles.
STYLES below says which stance and which attack goes on which button; any row of the lists works (cap_moves.py list)."""
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf", "editor")]
import add_special       # noqa: E402
import cap_body          # noqa: E402
import cap_lib           # noqa: E402
import khameleon as kh   # noqa: E402
import mk7_conv          # noqa: E402
import mka_fighter as mf  # noqa: E402
import mkd_model         # noqa: E402
import mkda_tex          # noqa: E402
import mkx               # noqa: E402
import mko_write         # noqa: E402
import style_font        # noqa: E402

LISTS = {1: "hipunch", 2: "medpunch", 3: "lopunch", 4: "hikick", 5: "medkick", 6: "lokick", 7: "popup", 8: "sweep",
         9: "uppercut", 10: "knockdown", 11: "stun", 12: "stumble", 14: "hiweapon", 15: "medweapon", 16: "loweapon"}

# button 1-4 (X Y A B) x neutral, up, down, towards, away
STYLES = {
    "male": ("KICKBOXING", "FREESTYLE", [
        "kickboxing_1", "lhbf_1_up", "jeet_1_down", "shaolin_fist_1_towards", "bajiquan_attack1_away",
        "jeet_2", "kenpo_2_up", "mizong_2_down", "ba_shan_fan_2_towards", "kuo_shou_2_away",
        "jujutsu_3", "choujaio_3_up", "silate_3_down", "hapkido_3_towards", "kickboxing_3_away",
        "ninjitsu_4", "jun_fan_4_up", "ba_shan_fan_4_down", "fan_zi_4_towards", "hunggar_4_away"]),
    "female": ("JUN FAN", "FREESTYLE", [
        "nanchuan_1", "leopard_1_up", "silate_1_down", "monkey_1_towards", "crane_1_away",
        "leopard_2", "mian_2_up", "bagua_2_down", "silate_2_towards", "sunbin_2_away",
        "jun_fan_3", "zhachuan_3_up", "mizong_3_down", "bagua_3_towards", "judo_3_away",
        "eagleclaw_4", "hapkido_4_up", "karate_4_down", "choujaio_4_towards", "taichi_4_away"]),
}
# default outfit: (part, colour 1, colour 2) for the main costume; CLOTH2 = the same two colours for the mirror match
BODY = {"male": ("hmm_shaolin.sec", ("MFAC_SCAR:MFAC_NONE", "MHAR_MANCHUL:MHAR_FLATTOPL")),
        "female": ("hfm_snowboarder.sec", ("FHLM_KNITCAP:", "FHAC_GOGGLES:", "FBLT_UTILITY:"))}
CLOTH = {"male": ((58, 66, 92), (120, 104, 72)), "female": ((58, 66, 92), (120, 104, 72))}
CLOTH2 = {"male": ((104, 44, 38), (70, 70, 74)), "female": ((104, 44, 38), (70, 70, 74))}
HAIR = (66, 46, 32)
VICTORY = {"male": "KARATE", "female": "FEMALE"}
VOICE_FIELD = {"male": 0x55, "female": 0x5F}       # player data field 25, as Johnny Cage / Sonya
NO = {"male": 22, "female": 23}


def cstr(m, refs, i):
    return m["s4c"][refs[i - 1]:].split(b"\0")[0].decode("latin1") if i else ""


class Moves:
    """the Kreate-a-Fighter attack and stance lists"""
    def __init__(self, cap):
        self.cap = cap
        md = self.md = cap.module("cap_movedata.mko")
        ty, rows, refs = kh.rows7(md, "attack_category")
        self.attacks = []          # (list no, slot, name, function, weapon class, crouching)
        for c in LISTS:
            r = rows[c]
            if not r[5] & 0x80000000:
                continue
            t, rr, rf = kh.rows7(md, mf.deref(md, refs[r[5] & 0xFFFF]))
            for k, e in enumerate(rr[1:]):
                self.attacks.append((c, k, cstr(md, rf, e[0]), cstr(md, rf, e[1]),
                                     -1 if e[2] == 0xFFFFFFFF else e[2], bool(e[8])))
        t, self.st, rf = kh.rows7(md, "hth_stance_anims")
        self.stances = [cstr(md, rf, e[0]) for e in self.st]
        self._sec = {}

    def anims(self, name):
        if name not in self._sec:
            self._sec[name] = self.cap.items(name)
        return self._sec[name]

    def attack(self, func):
        for a in self.attacks:
            if a[3] == func:
                return a
        raise KeyError("no attack " + func)

    def anim(self, a):
        return mkx.anim(self.anims(LISTS[a[0]] + "_anims.sec")[a[1]][2])


class StyleEnv(mf.Env):
    """attacks name their animation by its place in the style they came from: always our own slot instead"""
    slot_now = None
    # reactions Deception does not have -> its nearest one, so that copies of this fighter need no table rows
    NEAR = {"r_chin3_flail_far": "r_chin3_backland", "r_face3_corkscrew": "r_face3_spinonback",
            "r_chin3_corkscrew_close": "r_chin3_2rotations", "r_face2_hyperbend": "r_face3_hyperbend"}

    def rx(self, c, v):
        if v < len(self.A.rx) and self.A.rx[v][0] == 6 and v not in self.rows:
            n = self.A.misc["funcs"][self.A.rx[v][1] - 1]["name"]
            if n not in self.D.rxname:
                if n not in self.NEAR:
                    self.log("  %s: Deception has no reaction %s" % (c.where, n))
                self.rows[v] = self.D.rxname[self.NEAR.get(n, "r_chin3_backland")][0]
        return super().rx(c, v)

    def sound(self, c, v):
        n = len(self.sndlines)
        r = super().sound(c, v)
        if len(self.sndlines) > n:                          # a sound only Armageddon has
            self.log("  %s: sound %s left out" % (c.where, self.sndlines.pop()[1:3]))
            r = self.snd[v] = 0
        return r

    def anim(self, c, v):
        if v < 100 and self.slot_now is not None:
            self.style_ids.add(v)
            return self.slot_now
        return super().anim(c, v)


def style(mv, D, env, stem, tga, label_w, stance, funcs, log):
    """-> (module bytes, {anim slot: record})"""
    t = D.hunggar
    m = mf.blank(t)
    c = mk7_conv.Conv(mv.cap.module("cap_hth_moves.mko"), m, env, log)
    s = lambda x: add_special.add_string(m, x.encode())
    desc, ty, old = kh.proc6(t, "hunggar_data")
    dw = list(old[0])
    dw[0], dw[3:7] = 0x60 + env.f["no"], [s(tga), label_w, s(stem + "_label.sec"), s(stem + "_anims.sec")]
    row = mv.st[mv.stances.index(stance)]
    slots = [i for i, x in enumerate(ty) if x == 3][:25]
    for i in range(7, slots[0]):
        if ty[i] == 2 and i - 2 < len(row):
            dw[i] = row[i - 2]
        elif ty[i] == 0x85 and dw[i]:                       # what the CPU likes to press: button numbers, fit any style
            name = t.name(t.procs[dw[i] - 1][0])
            d2, t2, r2 = kh.proc6(t, name)
            dw[i] = kh.add_rows(m, name.replace("hunggar", stem), d2, r2)
    for i in range(slots[-1] + 1, len(ty)):
        if ty[i] in (3, 0x85, 4):
            dw[i] = 0
    order = list(dict.fromkeys(funcs))
    ids = {f: c.fidx[f] for f in order}
    for f in order:                                         # their data goes in front of the attributes
        for r in c.a["funcs"][ids[f] - 1]["refs"]:
            if r & 0x80000000 and "attributes" not in mf.deref(c.a, r) and c.a["procs"][(r & 0x7FFFFFFF) - 1]["count"]:
                c.proc(r & 0x7FFFFFFF)
    for i, j in enumerate(slots):
        dw[j] = order.index(funcs[i if i < len(funcs) else 15 + i % 5]) + 1
    kh.add_rows(m, stem + "_data", desc, [dw])
    m.s58 = len(m.procs)
    rec = {}
    for f in order:
        m.funcs.append([m.add_name(f), 0, 0])
        c.F[ids[f]] = len(m.funcs)
    for k, f in enumerate(order):
        g = c.a["funcs"][ids[f] - 1]
        c.where, env.slot_now, env.style_ids = f, 23 + k, set()
        words = c.code(g)
        if len(env.style_ids) > 1:
            log("  %s uses %d animations of its style" % (f, len(env.style_ids)))
        if g["attr"]:
            m.funcs[k][2] = c.proc(g["attr"])
        m.funcs[k][1] = len(m.code) // 4
        m.code += struct.pack("<%dI" % len(words), *words)
        rec[23 + k] = mv.anim(mv.attack(f))
    env.slot_now = None
    if len(m.funcs) != len(order):
        log("  %d extra scripts" % (len(m.funcs) - len(order)))
    st = mv.anims("hth_stance_anims.sec")
    at = 10 * mv.stances.index(stance)
    for k, q in enumerate(list(range(9)) + [20]):
        if st[at + k][2][:3] == b"MKA":
            rec[q] = mkx.anim(st[at + k][2])
    return m.build(), rec


def effects(cap, D):
    """sh_ section: blood, sparks; + the second blood set an Xbox fighter has"""
    its = []
    for t, n, b in cap.items("cap.sec"):
        if not n.startswith(("REFLECT", "FACEDAM", "CAP_DAM")):       # (CAP_DAM: Scorpion's mask, a leftover)
            its.append([t, n, b])
    k = next(i for i, x in enumerate(its) if x[1] == "BLOODPATH")
    its.insert(k + 1, [8, "ALT_BLOODPATH", its[k][2]])
    its = [(t, n, mkx.texture(b) if t in (2, 3) else b) for t, n, b in its]
    return cap_body.pack(D.kitana[2][1], its)


def shade(c):
    """mirror-match colours: the player's own colours, darker (a light colour) or lighter (a very dark
    one), so the two players stay apart without the clothes changing colour"""
    t = tuple(c) if not isinstance(c, int) else ((c >> 16) & 255, (c >> 8) & 255, c & 255)
    k = 0.55 if max(t) > 70 else None
    out = tuple(int(v * k) for v in t) if k else tuple(min(255, v + 60) for v in t)
    return out if not isinstance(c, int) else (out[0] << 16) | (out[1] << 8) | out[2]


def build(mka, art, mod, body="male", name=None, log=print, recipe=None):
    """recipe (Kreate-A-Fighter, tools/mka/kreate_make.py): {key, parts [(item, rgb1, rgb2)], skin rgb, stance, funcs [20]}"""
    A, D = mf.Mka(mka), mf.Mkd(art)
    cap = cap_lib.Cap(mka)
    mv = Moves(cap)
    key = recipe["key"] if recipe else "blank_" + body
    stance, sname, funcs = STYLES[body]
    if recipe:
        stance, funcs = recipe["stance"], recipe["funcs"]
    name = (name or "NEW %s" % body).upper()
    f = dict(key=key, name=name, no=NO[body], alt=False, moves={}, styles=(sname,), voice="", bank="")
    env = StyleEnv(f, A, D, [], log)
    nm = mf.names_of(key)
    a = cap.module("cap.mko")
    pd = next(p for p in a["procs"] if p["name"] == "cap_player_data")
    a["data"] = bytearray(a["data"])
    for i in (8, 9, 17, 18, 76, 78, 79, 81, 82, 83):          # its start-up scripts put the parts together: not needed
        a["data"][4 * (pd["idx"] + i):4 * (pd["idx"] + i) + 4] = bytes(4)
    m, fn, ml = mf.main_module(f, A, D, a, env, log)
    i = m.proc_index(nm("_player_data"))
    struct.pack_into("<I", m.data, 4 * m.procs[i - 1][2] + 4 * 25, VOICE_FIELD[body])
    at = 4 * m.procs[i - 1][2]                                # word 0 bit 0 = male (FINISH HIM / HER)
    struct.pack_into("<I", m.data, at, (struct.unpack_from("<I", m.data, at)[0] & ~1) | (body == "male"))
    i = m.proc_index(nm("_styles"))                           # one style; the editor can fill the two empty places
    struct.pack_into("<2I", m.data, 4 * m.procs[i - 1][2] + 4, 0, 0)
    i = m.proc_index(nm("_particles"))                        # no effects of its own
    struct.pack_into("<I", m.data, 4 * m.procs[i - 1][2] + 8, 0)
    m.s58 = len(m.procs)

    K = D.kitana
    tt = next(b for t, n, b in add_special.sec_items(K[0][1]) if t == 3 and mkda_tex.is_texture(b))
    parts = [n for t, n, b in cap.items(BODY[body][0]) if t == 4]
    for x in BODY[body][1]:
        old, new = x.split(":")
        parts = [new if n == old else n for n in parts if n != old or new]
    skin = recipe["skin"] if recipe else cap_body.SKIN
    if recipe:
        colours = {n: (a, b) for n, a, b in recipe["parts"]}
        parts = list(colours)
    secs, names = [], []

    def add(n, kind, c):
        names.append("%s %d" % (n, kind))
        secs.append(c)
    for ap, (n, (c1, c2)) in enumerate(((nm(".sec"), CLOTH[body]), (nm("_ap.sec"), CLOTH2[body]))):
        if recipe:                                          # mirror match: the two colours swapped
            pl = [(p,) + (colours[p] if not ap or "HAR_" in p else tuple(shade(c) for c in colours[p])) for p in parts]
        else:
            pl = [(p, HAIR, HAIR) if "HAR_" in p else (p, c1, c2) for p in parts]
        add(n, 1, cap_body.build(cap, pl, K[0][1], skin=skin, tex_template=tt, log=log,
                                   reflect="REFLECTM" if body == "male" else "REFLECTF")[0])
    add(nm("_sh.sec"), 1, effects(cap, D))
    add(nm(".mko"), 3, m)
    add("blood_fx.mko", 3, K[4][1])
    add("fight_fx.mko", 3, K[5][1])
    tga = "TGA_STYLE_BL%s" % body[0].upper()
    lab, lw = style_font.write(art, K[9][1], sname, tga, False)
    stem = nm("_a")
    sm, rec = style(mv, D, env, stem, tga, lw, stance, funcs, log)
    add(stem + ".mko", 3, sm)
    add(stem + "_label.sec", 1, lab)
    glyph = dict(zip(range(5), ("", "(+", "{+", "/+", ":+")))
    mf.set_movelist(m, ml, [(0, mv.attack(x)[2], glyph[i % 5] + "XYAB"[i // 5]) for i, x in enumerate(funcs)])
    secs[names.index(nm(".mko") + " 3")] = m.build()
    vic = {n.split("__")[-1]: b for t, n, b in cap.items("victory_anims.sec")}
    main = {33: mkx.anim(vic["V_%s_INTO" % VICTORY[body]]), 34: mkx.anim(vic["V_%s_LOOP" % VICTORY[body]])}
    main.update(env.recs)
    add(nm("_anims.sec"), 2, mf.put(K[12][1], main))
    add("pz_jax_anims.sec", 2, K[13][1])
    tm = add_special.sec_items(K[15][1])
    for q in range(min(len(tm) - 1, 78)):
        if q not in rec and tm[q][2][:3] == b"MKA":
            rec[q] = tm[q][2]
    add(stem + "_anims.sec", 2, mf.put(K[15][1], rec))
    if env.rxlines or env.sndlines:
        log("  needs %d reaction rows, %d sounds of its own" % (len(env.rxlines), len(env.sndlines)))
    out = os.path.join(mod, "files", "art")
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "mka_%s.ssf" % key), "wb").write(kh.top_ssf([[mf.k_of(n), c] for c, n in zip(secs, names)]))
    f = os.path.join(out, "mka_%s.ssf" % key)                  # the script that plays the victory animations (main slots 33 / 34)
    subprocess.run([sys.executable, os.path.join(HERE, "..", "mkda", "victory.py"), f, "-", "0x1b1", "0x1b2", f + ".tmp"], check=True)
    os.replace(f + ".tmp", f)
    open(os.path.join(mod, "roster.ini"), "w").write("""; neutral fighter from Armageddon's Kreate-a-Fighter parts (tools/mka/cap_fighter.py)
[fighter]
name = %s
base = 39
file = art/mka_%s.ssf
module = %s
styles = %s
pack = %s
""" % (name, key, nm(".mko"), sname, ", ".join(names)) + "\n".join(x for x in env.rxlines if x) + "\n")
    open(os.path.join(mod, "mod.ini"), "w").write("""[mod]
name = %s
author = made from your own MK: Armageddon disc
version = 0.1
description = A neutral fighter to build your own on.
""" % name.title())
    log("%s: %d sections" % (name, len(secs)))


def library(mka, art, mod, log=print):
    import shutil
    import tempfile
    d = os.path.join(mod, "files", "kreate")
    os.makedirs(d, exist_ok=True)
    for body in ("male", "female"):
        with tempfile.TemporaryDirectory() as tmp:
            build(mka, art, tmp, body, log=log)
            shutil.copyfile(os.path.join(tmp, "files", "art", "mka_blank_%s.ssf" % body), os.path.join(d, "blank_%s.ssf" % body))
            shutil.copyfile(os.path.join(tmp, "roster.ini"), os.path.join(d, "blank_%s.ini" % body))
    import kreate_lib                                   # the in-game builder's parts, stances, attacks (files/kreate/parts.*, src/)
    kreate_lib.build(mka, mod, log=log)
    open(os.path.join(d, "library.ini"), "w").write("""; Kreate-a-Fighter parts from your own MK: Armageddon disc (tools/mka/cap_fighter.py)
[library]
version = 1
bases = blank_male, blank_female
""")
    open(os.path.join(mod, "mod.ini"), "w").write("""[mod]
name = Kreate-A-Fighter library (MK: Armageddon)
author = made from your own Xbox disc
version = 0.1
description = Kreate-A-Fighter in the main menu (parts, stances and attacks from MK: Armageddon), and the neutral male and female fighters the editor builds new characters on. Adds nobody to the select screen.
""")


if __name__ == "__main__":
    if len(sys.argv) < 5:
        sys.exit(__doc__)
    if sys.argv[4] == "library":
        library(*sys.argv[1:4])
    else:
        build(*sys.argv[1:6])
