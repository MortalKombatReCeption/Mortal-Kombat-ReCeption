#!/usr/bin/env python3
"""Khameleon (MK: Armageddon, Wii) as a fighter for MK: Deception.

usage: khameleon.py <wii art dir> <xbox art dir> <out mod dir> [<wii sndsgc dir>]

Template = Deception's stock Kitana (mkda_kitana.ssf): her main script module is data only, and Khameleon's
hand-to-hand style in Armageddon IS Kitana's Eagle Claw (same module, same animations). Result, 17 sections:
  0/1 body + second colours, 2 weapon / effects     converted from the Wii file (mka_body.py)
  3   main module                                   Kitana's data with Khameleon's values; specials below
  6-9 Ba Gua, Eagle Claw                            Deception's own (Armageddon gives her one unarmed style;
                                                    Ba Gua is Kitana's second)
  10/11/16 Falchion                                 her Armageddon weapon style, translated (falchion())
  12  her special-move animations
Specials: Deception still has the fighters hers were copied from in Armageddon, under the same script names, so
the scripts come from Tanya (fireball), Mileena (fall from above), Jade (teleport) and Li Mei (grab = her throw),
played with Khameleon's own animations. Square Wave only exists in Armageddon: square_wave() rebuilds it.
"""
import json
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import add_special   # noqa: E402
import ces           # noqa: E402
import gc_fighter    # noqa: E402
import gc_mko        # noqa: E402
import mk7           # noqa: E402
import mka_body as mb  # noqa: E402
import mkd_model     # noqa: E402
import mkda_tex      # noqa: E402
import mko_write     # noqa: E402

NAMES = ["khameleon.sec 1", "khameleon_ap.sec 1", "sh_khameleon.sec 1", "khameleon.mko 3", "blood_fx.mko 3",
         "fight_fx.mko 3", "bagua.mko 3", "style_bagua.sec 1", "eagleclaw.mko 3", "style_eagle_claw.sec 1",
         "falchion.mko 3", "style_falchion.sec 1", "khameleon_anims.sec 2", "pz_jax_anims.sec 2",
         "bagua_anims.sec 2", "eagleclaw_anims.sec 2", "falchion_anims.sec 2"]
STYLE_ID = 0x45              # Broadsword's: no style change of Eagle Claw / Ba Gua asks for it
NATIVE = {int(k, 16): v for k, v in json.load(open(os.path.join(HERE, "mk7_natives.json"))).items()}
# n71 argument 2 (swing / hit sound set) is numbered differently in the two games: pairs from the scripts of
# the fighters both games share
HIT = {0x76: 0x6a, 0x14: 0x15, 0x43: 0x36, 0x5a: 0x47, 0x23: 0x20, 0x37: 0x2c, 0x48: 0x5c, 0x2d: 0x29, 0x4b: 0x5e,
       7: 2, 0x11: 8, 0x63: 0x91, 0x67: 0x50, 6: 1, 0x78: 0x72, 0xae: 0x5e}
HEIGHT = {0: 0, 1: 1, 2: 4}   # attributes field 12: same comparison
VOICE, SOUNDS = 0x6C00, 0x6C60
# her skin and hair are see-through: the recomp draws texture kham_skin as a pale rim (g_kham), and runs
# kham_grad, the layer under her clothes, through its colours
SKIN = {"kham_skin": lambda r, g, b, a: (255, 255, 255, 255)}


def fbits(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def ins(nat, *args):
    return [nat, 0x00010000 | len(args)] + [fbits(a) if isinstance(a, float) else a & 0xFFFFFFFF for a in args]


def rows7(m, name):
    """data proc of an Armageddon module -> (types, [rows of u32], refs)"""
    p = next(p for p in m["procs"] if p["name"] == name)
    d = p["desc"] - 1
    nf = m["desc"][d + 4]
    ty = list(m["desc"][d + 5:d + 5 + nf])
    w = struct.unpack_from(">%dI" % (nf * p["count"]), m["data"], 4 * p["idx"])
    return ty, [list(w[nf * i:nf * i + nf]) for i in range(p["count"])], p["refs"]


def proc6(m, name):
    """Deception module: (type descriptor, types, [rows])"""
    i = m.proc_index(name)
    d, nf, cnt = m.proc_desc(i)
    w = struct.unpack_from("<%dI" % (nf * cnt), m.data, 4 * m.procs[i - 1][2])
    return d, list(d[4:4 + nf]), [list(w[nf * k:nf * k + nf]) for k in range(cnt)]


def add_rows(m, name, desc, rows):
    flat = [x for r in rows for x in r]
    return m.add_proc(name, desc, struct.pack("<%dI" % len(flat), *flat), len(rows))


# ------------------------------------------------------------------ Falchion
def falchion(src, tonfa):
    """Armageddon's kham_kriss.mko -> a Deception style module (Tanya's tonfa.mko gives the record layouts)"""
    a = mk7.parse(src)
    t = mko_write.Module(tonfa)
    m = mko_write.Module(tonfa)
    m.funcs, m.code, m.procs = [], bytearray(), []
    m.data, m.names, m.s4c = bytearray(), bytearray(), bytearray(b"\0\0\0\0")
    s = lambda x: add_special.add_string(m, x.encode())
    P = {}
    # weapon: bones, trail, description
    for k in ("trail_anchors", "weapon_bones", "trail_bones", "trail_tails"):
        P[k] = add_rows(m, "kriss_" + k, proc6(t, "tonfa_" + k)[0], rows7(a, "kriss_" + k)[1])
    desc, ty, old = proc6(t, "tonfa_right_desc")
    w = rows7(a, "kriss_weapon_desc")[1][0][:28]
    names = {0: "WEAPON", 12: "WEAPON_TR", 17: "WEAPON_RF"}
    refs = {1: "weapon_bones", 13: "trail_bones", 15: "trail_anchors", 16: "trail_tails"}
    for i in range(28):
        if i in names:
            w[i] = s(names[i])
        elif i in refs:
            w[i] = P[refs[i]]
    w[23] = old[0][23]                        # 0xcd in Armageddon, 0xc5 on every Deception blade
    P["desc"] = add_rows(m, "kriss_weapon_desc", desc, [w])
    # computer opponent: rows of button numbers; Armageddon's special codes (air attacks ...) are left out
    for k in ("hi_fast", "hi_reach", "medium_attack", "low", "knockdown", "popup", "antiair", "test"):
        ok = []
        for r in rows7(a, "kriss_" + k)[1]:
            e = r.index(0xFFFFFFFF)
            if e and all(x < 25 for x in r[:e]):
                ok.append(r)
        P[k] = add_rows(m, "kriss_" + k, proc6(t, "tonfa_hi_fast")[0], ok + [[0xFFFFFFFF] + [0] * 15])
    # functions: kriss_*, in their order
    F = [(i + 1, f) for i, f in enumerate(a["funcs"]) if "kriss" in f["name"]]
    num = {i: k + 1 for k, (i, f) in enumerate(F)}
    byname = {f["name"]: num[i] for i, f in F}
    byname["kriss_5"] = byname["kriss_1"]
    # <style>_data
    desc, ty, old = proc6(t, "tonfa_data")
    dw = list(old[0])
    b7 = rows7(a, "kriss_data")[1][0]
    dw[0:7] = [STYLE_ID, P["desc"], 0, s("TGA_STYLE_FALCHION"), LABEL_W[0], s("style_falchion.sec"), s("falchion_anims.sec")]
    tn = [t.name(p[0]) for p in t.procs]
    ai = False
    for i in range(7, len(ty)):
        if ty[i] == 0x85:
            ai = True
        if not ai and ty[i] == 2:
            dw[i] = b7[i - 1]
    # the references to the AI tables, in Armageddon's order (Deception has no throw table)
    ref7 = [i for i, x in enumerate(b7) if rows7(a, "kriss_data")[0][i] == 0x85 and i > 5]
    for i in range(7, len(ty)):
        if ty[i] == 0x85:
            src_i = i - 1
            r = b7[src_i] if src_i in ref7 else 0
            nm = ""
            if r & 0x80000000:
                q = rows7(a, "kriss_data")[2][r & 0xFFF]
                nm = a["procs"][(q & 0x7FFFFFFF) - 1]["name"].replace("kriss_", "")
            dw[i] = P.get(nm, 0)
    slots = [i for i, x in enumerate(ty) if x == 3]
    assert len(slots) == 25
    dirs = ["", "_up", "_down", "_towards", "_away"]
    for b in range(5):
        for k, d in enumerate(dirs):
            n = "kriss_%d" % (b + 1)
            dw[slots[5 * b + k]] = byname.get(n + d, byname[n]) if b < 4 else byname["kriss_1"]
    add_rows(m, "falchion_data", desc, [dw])
    m.s58 = len(m.procs)
    # attributes + code
    adesc = proc6(t, "tonfa_1_attributes")[0]
    for i, f in F:
        attr = 0
        if f["attr"]:
            r = rows7(a, a["procs"][f["attr"] - 1]["name"])[1][0]
            at = r[:12] + [HEIGHT[r[12]], 0x20000002, 0, 1]
            attr = add_rows(m, f["name"] + "_attributes", adesc, [at])
        code = []
        if f["name"].startswith("kriss_5"):
            code = ins(2, byname["kriss_1"])
        else:
            for wd, n, hi, args in mk7.ins(a, f):
                if n in (0x12, 1):
                    continue                  # the attributes pointer, rebuilt with the n71 below
                k = NATIVE[n]
                if k == 71:
                    code += ins(0xFF000012, 2, attr) + ins(0xFF000014, 2, 0x10, *at) + ins(0xFF000012, 2, attr)
                    code += ins(0xFF000003, 0, 2) + ins(0xFF000001, 0, 3) + ins(71, args[0], attr, HIT[args[2]])
                else:
                    if k == 2:
                        args = [num[args[0]]]
                    code += ins(k, *args)
        m.add_func(f["name"], code + [0], attr)
    return m.build()


# ------------------------------------------------------------------ style labels
LABEL_W = [0]


def label_image(xart, f, k):
    """the style label in section k of a Deception fighter file"""
    from PIL import Image
    b = add_special.sec_items(gc_mko.ssf_sections(os.path.join(xart, f))[k][1])[0][2]
    t = mkda_tex.decode_mkd(b)
    p = t["palette"]
    im = Image.new("RGBA", (t["w"], t["h"]))
    im.putdata([(p[4 * x + 2], p[4 * x + 1], p[4 * x], p[4 * x + 3]) for x in t["pixels"]])
    return im


def letters(im):
    """connected groups of bright pixels, left to right, each with the dark outline around it"""
    W, H = im.size
    px = im.load()
    lit = {(x, y) for x in range(W) for y in range(H) if px[x, y][3] > 128 and sum(px[x, y][:3]) > 200}
    out = []
    while lit:
        todo = [lit.pop()]
        grp = set(todo)
        while todo:
            x, y = todo.pop()
            for q in ((x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                if q in lit:
                    lit.discard(q)
                    grp.add(q)
                    todo.append(q)
        if len(grp) > 12:
            out.append(grp)
    out.sort(key=lambda g: sum(x for x, y in g) / len(g))
    res = []
    for g in out:
        near = {(x + i, y + j) for x, y in g for i in range(-2, 4) for j in range(-2, 4)}
        x0 = min(x for x, y in g)
        others = set().union(*[o for o in out if o is not g])
        res.append((x0, max(x for x, y in g), {(x - x0, y): px[x, y] for x, y in near
                                               if 0 <= x < W and 0 <= y < H and px[x, y][3] and (x, y) not in others}))
    return res


def write_label(sec, word, name):
    """label section `sec` with the letters `word` (from letters()) and the texture name `name`"""
    from PIL import Image
    im = Image.new("RGBA", (256, 32))
    x = 3
    d = im.load()
    for x0, x1, pix in word:
        for (px_, y), c in pix.items():
            if 0 <= x + px_ < 256 and c[3] > d[x + px_, y][3] or (0 <= x + px_ < 256 and sum(c[:3]) > sum(d[x + px_, y][:3])):
                d[x + px_, y] = c
        x += x1 - x0 + 1
    LABEL_W[0] = x + 8
    sec = bytearray(sec)
    tmpl = add_special.sec_items(bytes(sec))[0][2]
    rows = list(im.getdata())
    import gc_tex
    px = gc_tex.to_xbox_item("", 256, 32, [rows[256 * y:256 * y + 256] for y in range(32)], tmpl)
    t, n = mkda_tex.decode_mkd(tmpl), mkda_tex.decode_mkd(px)
    item = bytearray(tmpl)
    item[t["pal_off"]:t["pal_off"] + 1024] = n["palette"]
    o, lin, w, h = t["pix_off"], list(n["pixels"]), 256, 32
    for lvl in range(t["levels"]):
        item[o:o + w * h] = mkda_tex.swizzle(lin, w, h)
        o += w * h
        lin = [lin[2 * y * w + 2 * x] for y in range(h // 2) for x in range(w // 2)]
        w, h = w // 2, h // 2
    k = struct.unpack_from("<I", sec, 0x14)[0]
    nm = name.encode()
    assert len(nm) < k
    sec[0x2C:0x2C + k] = nm + b"\0" * (k - len(nm))
    if os.environ.get("KH_DEBUG"):
        bg = Image.new("RGB", (256, 32), (90, 0, 90))
        bg.paste(im, (0, 0), im)
        bg.save(os.environ["KH_DEBUG"])
    return mkd_model.rebuild_section(bytes(sec), {0: bytes(item)})


def label(tops, xart):
    """FALCHION with the letters of Deception's silver weapon labels (none exists in Armageddon)"""
    lab = lambda f, k: letters(label_image(xart, f, k))
    nun, iron = lab("liukang.ssf", 12), lab("mkda_drahmin.ssf", 7)          # NUNCHAKU, IRON CLUB
    word = [lab("mkda_jax.ssf", 11)[3], nun[5], iron[5], nun[3], nun[4], iron[0], iron[2], iron[3]]
    return write_label(tops[11][1], word, "TGA_STYLE_FALCHION")


# ------------------------------------------------------------------ weapon / effects section
def sh_section(sec, donors, donor_trail, log=print):
    its = mb.gc_items(sec)
    rep = {}
    for i, tex in mb.textures(its).items():
        t, n, b = its[i]
        if t == 2 and n in donors.particles and not n.startswith("BLOOD"):
            rep[i] = donors.particles[n]          # the same picture on the Xbox disc
        else:
            if n == "KH_KHAMELEON_TRAIL_000":     # hers is far too bright in Deception: the Broadsword's, in gold
                q = donor_trail
                tex = (tex[0], q[0], q[1], [[(min(255, (r + g + b) // 3 * 4 // 3), (r + g + b) // 3, (r + g + b) // 8, al)
                                             for r, g, b, al in row] for row in q[2]])
            rep[i] = mb.xbox_texture(tex, donors.tex_tmpl)
    names = [mb.tex_name(b) for t, n, b in its if t == 3]
    for i, (t, n, b) in enumerate(its):
        if n == "WEAPON_TR":
            rep[i], _ = gc_fighter.trail_model(b, donors.trail_tmpl, names)
        elif t == 4:
            rep[i], info = gc_fighter.convert_model(b, donors.weapon_tmpl, donors.static_tmpl)
            log("  model %s: %d verts" % (n, info["nv"]))
        elif t == 8:
            rep[i] = b"".join(b[k:k + 4][::-1] for k in range(0, len(b) - 3, 4))
    return mkd_model.rebuild_section(gc_fighter.le_section(sec), rep)


def broadsword_trail(xart):
    T = ces.top_chunks(open(os.path.join(xart, "mkda_quanchi.ssf"), "rb").read())
    t = mkda_tex.decode_mkd(next(b for t, n, b in add_special.sec_items(T[2][1]) if n == "QC_BROADSWORD_TRAIL_000"))
    p, w = t["palette"], t["w"]
    px = [(p[4 * x + 2], p[4 * x + 1], p[4 * x], p[4 * x + 3]) for x in t["pixels"][:w * t["h"]]]
    return w, t["h"], [px[w * y:w * y + w] for y in range(t["h"])]


def put_anims(shell, recs):
    """animation section `shell` (Xbox) with {slot: Xbox record}"""
    return mkd_model.rebuild_section(shell, recs)


# ------------------------------------------------------------------ main module
def main_module(old, src):
    """Kitana's data-only module with Khameleon's names and values"""
    a = mk7.parse(src)
    m = mko_write.Module(old)
    for tab in (m.funcs, m.procs):
        for r in tab:
            r[0] = m.add_name(m.name(r[0]).replace("mkda_kitana", "khameleon"))
    s = lambda x: add_special.add_string(m, x.encode())

    def values(dst, srcname):
        w = [x for r in rows7(a, srcname)[1] for x in r]
        m.set_proc_words(m.proc_index(dst), w, len(rows7(a, srcname)[1]))
    values("khameleon_bones", "khameleon_bone_list")
    values("khameleon_obj_to_shadow_bones_map", "khameleon_obj_to_shadow_bones_map")
    values("khameleon_ground_collision", "khameleon_ground_collision_map")
    i = m.proc_index("khameleon_shadow_bones_map")
    struct.pack_into("<I", m.data, 4 * m.procs[i - 1][2], rows7(a, "khameleon_shadow_bone_list")[1][0][0])
    i = m.proc_index("khameleon_styles")
    m.set_proc_words(i, [s("eagleclaw.mko"), s("bagua.mko"), s("falchion.mko")], 3) if m.procs[i - 1][3] == 3 else \
        struct.pack_into("<I", m.data, 4 * (m.procs[i - 1][2] + 2), s("falchion.mko"))
    # cloth: skirt / scarf bones 0x2001-0x2006
    import add_cloth
    rows = [[r[0]] + r[1:10] for r in rows7(a, "khameleon_cloth_data")[1]]
    p = m.add_proc("khameleon_cloth_data", add_cloth.DESC, b"".join(struct.pack("<10I", *r) for r in rows), len(rows))
    f = m.add_func("khameleon_cloth", ins(0xFF000012, 2, p) + ins(0xFF000003, 0, 2) + ins(0xFF000001, 0, 2) +
                   ins(303, p, len(rows)) + [0])
    for k in (0, 1):
        m.funcs[k][1] = m.funcs[f - 1][1]
    # player data
    i = m.proc_index("khameleon_player_data")
    at = 4 * m.procs[i - 1][2]
    pd = lambda k, v: struct.pack_into("<I", m.data, at + 4 * k, v)
    for k in (1, 10):
        pd(k, s("khameleon.sec"))
    for k in (3, 12):
        pd(k, s("khameleon_anims.sec"))
    for k in (19, 21):
        pd(k, s("khameleon_ap.sec"))
    pd(23, s("sh_khameleon.sec"))
    for k in (7, 16):
        pd(k, fbits(0.04))
    for k in (17, 18):
        pd(k, k - 16)
    return m.build()


def top_ssf(secs):
    """[(type, bytes)] -> Xbox .ssf"""
    hdr = bytearray(0x800)
    hdr[0:4] = b" CES"
    struct.pack_into("<4I", hdr, 4, 4, 0, 0x80, len(secs))
    hdr[0x14:0x18] = b"0.2\0"
    struct.pack_into("<I", hdr, 0x1C, 1)
    out = bytearray(hdr)
    for i, (t, c) in enumerate(secs):
        out += b"\0" * (-len(out) % 0x800)
        struct.pack_into("<4I", out, 0x20 + 16 * i, len(out), len(c), 0, t)
        out += c
    out += b"\0" * (-len(out) % 0x800)
    struct.pack_into("<I", out, 0x18, len(out))
    return bytes(out)


def base_file(wii, xart, log=print):
    W = gc_mko.ssf_sections(os.path.join(wii, "khameleon.ssf"))
    T = ces.top_chunks(open(os.path.join(xart, "mkda_kitana.ssf"), "rb").read())
    tanya = ces.top_chunks(open(os.path.join(xart, "tanya.ssf"), "rb").read())
    donors = gc_fighter.XboxDonors(xart)
    secs = [list(x) for x in T]
    secs[0][1] = mb.body_section(W[0][1], donors, log, SKIN)
    secs[1][1] = mb.body_section(W[1][1], donors, lambda *a: None, SKIN)
    secs[2][1] = sh_section(W[2][1], donors, broadsword_trail(xart), log)
    secs[3][1] = main_module(T[3][1], W[3][1])
    secs[11][1] = label(T, xart)
    secs[10][1] = falchion(W[8][1], tanya[11][1])
    recs = lambda sec: {i: mb.anim(b) for i, (t, n, b) in enumerate(mb.gc_items(sec)) if b[:3] == b"MKA"}
    k = recs(W[9][1])
    k[33], k[34] = k.pop(58), k.pop(59)           # victory
    k[20] = k.pop(35)                             # the victim's fall from her grab (anim id 600 for the victim)
    secs[12][1] = put_anims(T[12][1], k)
    n = struct.unpack_from("<I", T[16][1], 0x10)[0]
    k = {i: b for i, b in recs(W[12][1]).items() if i < min(n - 1, 78)}
    for i in range(n - 1):
        k.setdefault(i, b"")
    secs[16][1] = put_anims(T[16][1], k)
    log("sections:", [len(c) for t, c in secs], "scripts:", sum(len(c) for (t, c), nm in zip(secs, NAMES) if nm.endswith(" 3")))
    return top_ssf(secs)


# ------------------------------------------------------------------ special moves
TRANSPLANTS = [("surge", "tanya"), ("teleport", "jade"), ("sky", "mileena"), ("victory", "limei")]
RX_GRAB = 0x9E               # an unused row of Deception's reaction table (and her grab's number in Armageddon)


def own_moves(m, tonfa):
    """Square Wave and the Slithery Grab: no Deception fighter has them, rebuilt from her Armageddon scripts"""
    adesc = proc6(mko_write.Module(tonfa), "tonfa_1_attributes")[0]

    def attack(name, at, anim, hit):
        p = add_rows(m, name, adesc, [at])
        return p, ins(0xFF000012, 2, p) + ins(0xFF000014, 2, 0x10, *at) + ins(0xFF000012, 2, p) + \
            ins(0xFF000003, 0, 2) + ins(0xFF000001, 0, 3) + ins(71, anim, p, hit)
    F = fbits
    # Square Wave: hop up, hang there, then the punch forward
    p, hitcode = attack("khameleon_square_wave_attributes",
                        [F(32.0), F(41.0), F(0.2), F(1.0), F(1.0), 0x10000, 0x50007, 3, 6, F(2.0), 0, F(0.12),
                         0, 0x20000002, 0, 1], 0xFFFA4BFA, 0x5E)
    end = m.add_func("khameleon_square_wave_end",
                     ins(138, 1.2) + ins(129, 60.0) + ins(1163, -0.015) + ins(1158, 0, 0.05) + ins(207) + ins(140) +
                     ins(13, 0xA, 0, 0, 0, 1, 0) + [0])
    hit = m.add_func("khameleon_square_wave_hit", ins(182) + ins(1398) + ins(1, 0xA) + ins(3, end) + [0])
    wave = m.add_func("khameleon_square_wave",
                      ins(140) + ins(154) + ins(162, SOUNDS + 8) + ins(194) + ins(138, 1.0) + ins(14, 0x190, 3, 0.33) +
                      ins(129, 5.0) + ins(143) + ins(136, 0x3202) + ins(1163, -0.001) + ins(1158, 0, 0.07) + ins(1154) +
                      ins(138, 2.0) + ins(1, 5) + ins(182) + ins(1163, -0.0001) + ins(138, 1.2) + ins(129, 32.0) +
                      ins(159, -0.2, 0x16, 0.85, 6) + ins(1166) + ins(138, 1.0) + hitcode + ins(1165) + ins(45, hit) +
                      ins(44, end) + ins(129, 44.0) + ins(1398) + ins(1, 4) + ins(3, end) + [0], p)
    # Slithery Grab (the throw button)
    p, hitcode = attack("khameleon_grab_attributes",
                        [F(9.0), F(13.0), F(0.1), F(1.0), F(1.0), 0x50000, 0x50007, 3, 10, F(1.0), 0, F(0.07),
                         6, 0x20000002, 0, 1], 0x108, 0xB8)
    miss = m.add_func("khameleon_grab_miss", ins(138, 0.5) + ins(130, 7.0) + ins(75, 0x14, 0xA, 0, 5, 1, 0) + [0])
    vic = m.add_func("r_khameleon_grab",
                     ins(198) + ins(173, 2, 0.02, 9, 0) + ins(175, 5) + ins(140) + ins(159, 0.075, 0xA, 0.95, 0x1E) +
                     ins(34, 0x258, 0) + ins(138, 0.6) + ins(222, 2.0) + ins(143) + ins(136, 0x60C) + ins(129, 27.0) +
                     ins(140) + ins(129, 29.0) + ins(143) + ins(129, 43.0) + ins(140) + ins(173, 2, 0.01, 9, 0) +
                     ins(129, 45.0) + ins(143) + ins(156) + ins(140) + ins(156) + ins(10, 0xA) + [0])
    grab = m.add_func("khameleon_grab",
                      ins(136, 0x120C) + hitcode + ins(1165) + ins(43, miss) + ins(44, miss) + ins(300, 4) +
                      ins(14, 0x198, 0xB, 0.1) + ins(138, 0.8) + ins(129, 7.0) + ins(239, 10.0, 9, 1.5, 0.3, 0xB8, 0.1, 5) +
                      ins(175, 1) + ins(27, 0x199, 1.2) + ins(129, 13.0) + ins(169, 1) + ins(189, 5) + ins(297, 8) +
                      ins(138, 0.75) + ins(156) + ins(201, 0.12) + ins(202, RX_GRAB) + ins(34, 0x19A, 3) + ins(130, 10.0) +
                      ins(197, 0x4228, 0x32) + ins(75, 0x14, 0x14, 0x14, 0x14, 1, 0) + [0], p)
    return wave, grab, vic


def remap_sounds(m, table):
    """donor sound ids -> Khameleon's own in every function but the first two"""
    for i in range(3, len(m.funcs) + 1):
        o = m.funcs[i - 1][1]
        w = mko_write.function_words(m, i)
        k = 0
        while k < len(w) and w[k]:
            n = w[k + 1] & 0xFFFF
            if w[k] in (162, 1245):
                for j in range(n):
                    if w[k + 2 + j] in table:
                        struct.pack_into("<I", m.code, 4 * (o + k + 2 + j), table[w[k + 2 + j]])
            k += 2 + n


def build(wii, xart, mod, snd, work, log=print):
    cur = os.path.join(work, "khameleon.ssf")
    open(cur, "wb").write(base_file(wii, xart, log))
    names = list(NAMES)

    def tool(script, *args):
        r = subprocess.run([sys.executable, os.path.join(HERE, "..", "mkda", script)] + list(args), cwd=REPO,
                           capture_output=True, text=True)
        if r.returncode:
            raise SystemExit("%s %s failed:\n%s%s" % (script, args, r.stdout[-2000:], r.stderr[-3000:]))
        return r.stdout
    for k, donor in TRANSPLANTS:
        nxt = os.path.join(work, "khameleon_%s.ssf" % k)
        txt = tool("add_special.py", cur, os.path.join(xart, donor + ".ssf"),
                   os.path.join(HERE, "fighters", "khameleon_%s.ini" % k), nxt)
        for ln in txt.splitlines():
            if "WARNING" in ln:
                log("  %s: %s" % (k, ln.strip()))
            if "to the end of `extra =`" in ln:
                names += [x.strip() for x in ln.split("`")[1].split(",")]
        cur = nxt
    nxt = os.path.join(work, "khameleon_moves.ssf")
    tool("movelist.py", cur, os.path.join(HERE, "fighters", "khameleon_movelist.txt"), nxt)
    d = open(nxt, "rb").read()
    mk, m = add_special.main_module(d)
    tonfa = ces.top_chunks(open(os.path.join(xart, "tanya.ssf"), "rb").read())[11][1]
    wave, grab, vic = own_moves(m, tonfa)
    remap_sounds(m, {0x337: SOUNDS + 6, 0x338: SOUNDS + 7})
    i = m.proc_index("khameleon_player_data")
    for field, fn in ((78, m.func_index("khameleon_victory")), (79, grab)):
        struct.pack_into("<I", m.data, 4 * (m.procs[i - 1][2] + field), fn)
    d = mkd_model.rebuild_ssf(d, {mk: m.build()})
    T = ces.top_chunks(d)
    scripts = sum(len(c) for (t, c), nm in zip(T, names) if nm.endswith(" 3"))
    log("%d sections, scripts %d bytes" % (len(T), scripts))
    log([(nm, len(c)) for (t, c), nm in zip(T, names) if nm.endswith(" 3")])
    assert len(T) == len(names) <= 22          # (Deception's own Jade has 0x22F00 bytes of scripts)
    art = os.path.join(mod, "files", "art")
    os.makedirs(art, exist_ok=True)
    open(os.path.join(art, "da_khameleon.ssf"), "wb").write(d)
    roster = """; KHAMELEON (MK: Armageddon, Wii version), converted by tools/mka/khameleon.py from the user's own disc
[fighter]
name = KHAMELEON
base = 39
file = art/da_khameleon.ssf
module = khameleon.mko
portrait = HEAD_MKA_KHAMELEON
body = BODY_MKA_KHAMELEON
styles = EAGLE CLAW, BA GUA, FALCHION
voice = 26
win = 26
pack = %s
special = x %d down back id=0x4221       ; YELLOW SURGE      d,b+X
special = x %d back forward id=0x4228    ; SERPENT'S SHADOW  b,f+X
special = y %d down back                 ; SQUARE WAVE       d,b+Y
special = b %d forward forward           ; VENOM FROM ABOVE  f,f+B
; no fatality: Armageddon has none of her own, so the match ends with the last round
reaction = 0x%X %d 0 0 0x52              ; let go by the Slithery Grab
""" % (", ".join(names), m.func_index("khameleon_yellow_surge"), m.func_index("khameleon_teleport"), wave,
       m.func_index("khameleon_sky"), RX_GRAB, vic)
    if snd:
        import gc_audio
        ev, _ = gc_audio.convert_bank(snd, "c_khameleon", os.path.join(mod, "files", "sndsxbox"))
        roster += "\n; her own sounds (Armageddon's bank c_khameleon)\n[sounds]\n" + "".join(
            "0x%X = c_khameleon %d 1.000 5\n" % (SOUNDS + e, e) for e in range(2, ev))
        ann = os.path.join(mod, "audio", "da_names")
        os.makedirs(ann, exist_ok=True)
        # her select row asks for announcr event 0x26 = "Chameleon" (same name when spoken;
        # 99 = 0x63 is Taven: the sound word sits BEFORE each HEAD_ pointer in the select table)
        tool("../gc/gc_audio.py", "event", snd, "announcr", "38", os.path.join(ann, "26_khameleon.wav"))
        # "Chameleon wins": event 0x69, the word after 0x80026 in her player data
        os.makedirs(os.path.join(mod, "audio", "da_wins"), exist_ok=True)
        tool("../gc/gc_audio.py", "event", snd, "announcr", "105", os.path.join(mod, "audio", "da_wins", "26_khameleon.wav"))
    open(os.path.join(mod, "roster.ini"), "w").write(roster)
    open(os.path.join(mod, "mod.ini"), "w").write("""[mod]
name = Khameleon (MK: Armageddon)
author = imported from your own Wii disc
version = 0.1
description = Khameleon from the Wii version of MK: Armageddon, with her own body, Falchion and special moves.
""")


if __name__ == "__main__":
    import tempfile
    a = sys.argv[1:]
    with tempfile.TemporaryDirectory() as w:
        build(a[0], a[1], a[2], a[3] if len(a) > 3 else None, w)
