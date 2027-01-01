#!/usr/bin/env python3
"""Make a fighting style of your own: a new style (name, HUD label, attacks) built from a base style
and attacks taken from any other styles, installed into a slot of an editor fighter, or of a fighter that
belongs to an installed mod (changed in place inside that mod: ModTarget; the original style is kept).

A Deception style is 3 pack sections:
  <x>.mko           script module: one function per attack (+ combo follow-ups), an `_attributes` proc
                    per attack, AI tables (they hold BUTTON-TABLE INDICES, not function numbers, so they
                    keep working whatever attack sits in a slot), then `<x>_data`
  style_<x>.sec     the HUD label: one 256x32 P8 texture named by `_data` field 3
  <x>_anims.sec     78 animation slots: 0-22 stance / walk / block / jump (engine, fixed numbers),
                    23-56 attacks (named by the functions: n71 / n14 / n34 ... arg 0), 57-77 reactions
`_data` (110 fields): 0 style id, 1 / 2 weapon desc procs (right / left hand, 0 = hand-to-hand),
3 label texture name, 4 label width in pixels (player 2's label is placed by it), 5 / 6 the two .sec
names, 7-31 tuning, 32-59 AI table procs (pairs 0, proc), 60-109 the BUTTON TABLE: 25 pairs (0, function #),
index = button * 5 + direction; buttons X Y A B + an extra row, directions none / up / down / towards / away.

The new style starts as a copy of the base style (its stance, walk, block, AI, tuning and weapon). Each
button-table entry can then be replaced by an attack of any other style: the attack's function and
everything it reaches (combo follow-ups via n2 jumps, hit / miss callbacks, attributes procs, strings)
is copied into the module, its animations go into free attack slots (23-56; slots used by no attack
left in the table are free). Weapon attacks need a weapon style as base (the weapon desc, trails and
the model come with the base), and the other way round.

usage: style_maker.py show <game> <fighter> <style slot 1-3>
       style_maker.py reapply <game> <mod>     (after the mod was imported again: build its styles again)
"""
import json
import os
import re
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("mkda", "ssf", "mka", "gc"):
    sys.path.insert(0, os.path.join(HERE, "..", sub))
sys.path.insert(0, HERE)

import ces            # noqa: E402
import fighter_mod    # noqa: E402
import fighters       # noqa: E402
import mko_write      # noqa: E402

BUTTONS = ["X", "Y", "A", "B", "extra"]
DIRS = ["", "up", "down", "towards", "away"]
TABLE0 = 60                    # `_data` field of button-table pair 0
ATTACK_SLOTS = range(23, 57)   # style anim slots used by attacks (scan of all 117 styles on the disc)
NSLOTS = 78
STOCK_MAX = 188404             # script bytes of the biggest stock fighter (Ashrah)
# natives whose argument names something that must be copied with an attack (style modules)
FUNC_ARGS = {(2, 0), (43, 0), (44, 0), (45, 0), (0xFF000013, 0), (777, 1), (778, 2)}
ANIM_ARGS = {(71, 0), (14, 0), (34, 0), (35, 0), (36, 0), (37, 0), (30, 0), (32, 0),
             (27, 0), (28, 0), (29, 0), (109, 0), (110, 1)}     # as add_special.AUTO_ANIM
PROC_ARGS = {(71, 1)}
PROC2_ARGS = {(0xFF000012, 1), (0xFF000018, 1)}
STR_ARGS = {(1472, 0), (1470, 0)}


class StyleError(Exception):
    pass


def slot_label(i):
    b, d = divmod(i, 5)
    if b == 4:
        return ("extra " + DIRS[d]).strip()
    return (DIRS[d] + " + " + BUTTONS[b]) if DIRS[d] else BUTTONS[b]


def f32(v):
    return struct.unpack("<f", struct.pack("<I", v))[0]


class Style:
    """one style: its module, label section, anims section, display name and move-list names"""
    def __init__(self, m, label_sec, anims_sec, name, ml, source="", requires=(), key=None, slot=0):
        self.m, self.label_sec, self.anims_sec = m, label_sec, anims_sec
        self.name, self.ml, self.source, self.requires = name, ml, source, list(requires)
        self.key, self.slot = key, slot
        self.data_pi = next(k for k, p in enumerate(self.m.procs) if self.m.name(p[0]).endswith("_data")) + 1
        desc, nf, cnt = self.m.proc_desc(self.data_pi)
        self.data = list(struct.unpack_from("<%dI" % nf, self.m.data, 4 * self.m.procs[self.data_pi - 1][2]))
        self.label_name = fighter_mod.mstr(self.m, self.data[3])
        self.anims = [b for t, x, b in ces.nested_items(self.anims_sec)[1]]
        self.weapon = bool(self.data[1] or self.data[2])
        self.module_name = None

    @classmethod
    def of(cls, f, slot):
        d = open(f.main, "rb").read()
        T = ces.top_chunks(d)
        _, mm = fighter_mod.main_module(d, f.sections, f.module)
        mname = fighter_mod.styles_of(mm)[slot - 1]
        idx = fighter_mod.style_files(d, f.sections, mname)
        name = fighter_mod.donor_style_name(f, slot)
        ml = [(n, i) for c, n, i in fighter_mod.movelist(mm)[1] if c == slot - 1]
        st = cls(fighter_mod.module_at(d, idx[0]), T[idx[1]][1], T[idx[2]][1], name, ml,
                 "%s - %s" % (f.name, name), f.requires, fighter_key(f), slot)
        st.module_name = mname
        st.f = f
        if not name:
            st.name = (st.label_name[10:] if st.label_name.upper().startswith("TGA_STYLE_") else
                       mname.replace(".mko", "")).replace("_", " ").upper()
            if not any(st.table()):
                st.name = "(NO ATTACKS)"
            st.source = "%s - %s" % (f.name, st.name)
        return st

    def save(self, folder):
        """snapshot (the base of a made style is kept in the mod folder, so it can be made again)"""
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, "base.mko"), "wb").write(self.m.build())
        open(os.path.join(folder, "base_label.sec"), "wb").write(self.label_sec)
        open(os.path.join(folder, "base_anims.sec"), "wb").write(self.anims_sec)
        json.dump({"name": self.name, "ml": self.ml, "source": self.source, "requires": self.requires,
                   "key": self.key, "slot": self.slot},
                  open(os.path.join(folder, "base.json"), "w"), indent=1)

    @classmethod
    def load(cls, folder):
        j = json.load(open(os.path.join(folder, "base.json")))
        rd = lambda n: open(os.path.join(folder, n), "rb").read()
        return cls(mko_write.Module(rd("base.mko")), rd("base_label.sec"), rd("base_anims.sec"), j["name"],
                   [tuple(x) for x in j["ml"]], j["source"], j["requires"], j.get("key"), j.get("slot", 0))

    def table(self):
        return [self.data[TABLE0 + 2 * i + 1] for i in range(25)]

    def func_name(self, fi):
        return self.m.name(self.m.funcs[fi - 1][0]) if 0 < fi <= len(self.m.funcs) else None

    def func_by_name(self, name):
        return next((k + 1 for k, f in enumerate(self.m.funcs) if self.m.name(f[0]) == name), 0)

    def attacks(self):
        """[(table index, slot label, function #, function name, move-list name or "")]"""
        out = []
        for i, fi in enumerate(self.table()):
            if fi:
                out.append((i, slot_label(i), fi, self.func_name(fi), self.move_name(i)))
        return out

    def move_name(self, i):
        b, d = divmod(i, 5)
        if b == 4:
            return ""
        g = {"": "", "up": "(", "down": "{", "towards": "/", "away": ":"}[DIRS[d]]
        want = (g + "+" if g else "") + BUTTONS[b]
        for n, inp in self.ml:
            if inp.replace(" ", "") == want:
                return n
        return ""


# ----------------------------------------------------------------------------- copying an attack
def _grab_pair(anims, a):
    """name of a grab whose attacker half ("..._m") is in slot a and opponent half ("..._s") in slot a+1, else None"""
    import mka_convert
    if a + 1 >= len(anims) or anims[a][:3] != b"MKA" or anims[a + 1][:3] != b"MKA":
        return None
    na, nb = (mka_convert.name(x).lower().replace(".mka", "") for x in (anims[a], anims[a + 1]))
    return na[:-2] if na.endswith("_m") and nb.endswith("_s") and na[:-2] == nb[:-2] else None


def closure(m, fi):
    """function #s reached from fi (itself first): combo jumps, callbacks"""
    out, todo = [], [fi]
    while todo:
        x = todo.pop(0)
        if x in out or not 0 < x <= len(m.funcs):
            continue
        out.append(x)
        w, k = mko_write.function_words(m, x), 0
        while k < len(w) and w[k]:
            n, args = w[k], w[k + 2:k + 2 + (w[k + 1] & 0xFFFF)]
            for ai, v in enumerate(args):
                if (n, ai) in FUNC_ARGS and v:
                    todo.append(v)
            k += 2 + len(args)
    return out


def anims_of(m, funcs):
    used = set()
    for x in funcs:
        w, k = mko_write.function_words(m, x), 0
        while k < len(w) and w[k]:
            n, args = w[k], w[k + 2:k + 2 + (w[k + 1] & 0xFFFF)]
            for ai, v in enumerate(args):
                if (n, ai) in ANIM_ARGS and v < NSLOTS:
                    used.add(v)
            k += 2 + len(args)
    return used


class Copier:
    """copies functions / procs / strings from donor module dm into m"""
    def __init__(self, m, dm, anim_map):
        self.m, self.dm, self.anim_map = m, dm, anim_map
        self.fmap, self.pmap, self.smap = {}, {}, {}

    def string(self, off):
        if off in self.smap:
            return self.smap[off]
        s = bytes(self.dm.s4c[off - 1:]).split(b"\0")[0]
        self.smap[off] = fighter_mod.add_string(self.m, s.decode("latin1"))
        return self.smap[off]

    def proc(self, p):
        if not p or p in self.pmap:
            return self.pmap.get(p, 0)
        desc, nf, cnt = self.dm.proc_desc(p)
        words = list(struct.unpack_from("<%dI" % (nf * cnt), self.dm.data, 4 * self.dm.procs[p - 1][2]))
        self.pmap[p] = None                       # recursion guard
        types = desc[4:4 + nf]
        for r in range(cnt):
            for k in range(nf):
                v = words[r * nf + k]
                t = types[k] if k < len(types) else 0
                if t == 0x85 and v:
                    words[r * nf + k] = self.proc(v)
                elif t == 4 and v:
                    words[r * nf + k] = self.string(v)
                elif t == 3 and v:
                    words[r * nf + k] = self.fmap.get(v, 0)
        name = self.dm.name(self.dm.procs[p - 1][0])
        n = self.m.add_proc(name, desc, struct.pack("<%dI" % len(words), *words), cnt)
        self.pmap[p] = n
        return n

    def functions(self, funcs):
        nxt = len(self.m.funcs) + 1
        for x in funcs:
            if x not in self.fmap:
                self.fmap[x] = nxt
                nxt += 1
        for x in funcs:
            w, k, out = mko_write.function_words(self.dm, x), 0, []
            while k < len(w):
                n = w[k]
                if n == 0:
                    out.append(0)
                    break
                meta = w[k + 1]
                args = list(w[k + 2:k + 2 + (meta & 0xFFFF)])
                for ai, v in enumerate(args):
                    if v == 0xBABABABA:
                        continue
                    if (n, ai) in FUNC_ARGS and v:
                        args[ai] = self.fmap.get(v, v)
                    elif (n, ai) in ANIM_ARGS and v < NSLOTS:
                        args[ai] = self.anim_map.get(v, v)
                    elif (n, ai) in PROC_ARGS and v:
                        args[ai] = self.proc(v)
                    elif (n, ai) in PROC2_ARGS and args[0] == 2 and v:
                        args[ai] = self.proc(v)
                    elif (n, ai) in PROC2_ARGS and args[0] == 0 and 1 <= v <= len(self.dm.procs) \
                            and "attrib" in self.dm.name(self.dm.procs[v - 1][0]):
                        args[ai] = self.proc(v)       # FF12(0, p): the attack's attributes (993 uses on disc)
                    elif (n, ai) in STR_ARGS and v:
                        args[ai] = self.string(v)
                out += [n, meta] + args
                k += 2 + len(args)
            attack = self.dm.funcs[x - 1][2]
            got = self.m.add_func(self.dm.name(self.dm.funcs[x - 1][0]), out, self.proc(attack) if attack else 0)
            assert got == self.fmap[x], (got, self.fmap[x])


# ----------------------------------------------------------------------------- the label
def label_text(game, text, weapon):
    """the style's name in the game's own lettering (label_font.py: lime, silver for weapon styles), or in
    a plain font when it has characters the game's labels lack"""
    try:
        import label_font
        return label_font.draw(fighters.find_ci(os.path.join(game, "orig", "mkd"), "art"), text.upper(), weapon)
    except (ImportError, ValueError):
        return label_image(text)


def label_image(text, w=256, h=32):
    """the style's name in Deception's lime HUD colour with a dark outline (RGBA)"""
    from PIL import Image, ImageDraw, ImageFont
    font = None
    for p in ("DejaVuSans-BoldOblique.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
              "arialbi.ttf", "C:/Windows/Fonts/arialbi.ttf", "LiberationSans-BoldItalic.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf"):
        try:
            font = ImageFont.truetype(p, 22)
            break
        except Exception:
            pass
    if font is None:
        try:
            font = ImageFont.load_default(size=22)
        except TypeError:
            font = ImageFont.load_default()
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    t = text.upper()
    size = 22
    while size > 10:
        bb = dr.textbbox((0, 0), t, font=font, stroke_width=2)
        if bb[2] - bb[0] <= w - 4:
            break
        size -= 1
        try:
            font = font.font_variant(size=size)
        except Exception:
            break
    bb = dr.textbbox((0, 0), t, font=font, stroke_width=2)
    x0, y0 = 2 - bb[0], (h - (bb[3] - bb[1])) // 2 - bb[1]
    # text mask, then the game's look: yellow-lime gradient top to bottom, dark green rim, drop shadow
    from PIL import ImageFilter, ImageChops
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).text((x0, y0), t, font=font, fill=255)
    rim = Image.new("L", (w, h), 0)
    ImageDraw.Draw(rim).text((x0, y0), t, font=font, fill=255, stroke_width=2, stroke_fill=255)
    shadow = rim.filter(ImageFilter.GaussianBlur(1.5))
    im.paste((0, 0, 0, 200), (2, 3), ImageChops.offset(shadow, 0, 0).crop((0, 0, w - 2, h - 3)))
    im.paste((24, 52, 4, 255), (0, 0), rim)
    grad = Image.new("RGBA", (w, h))
    top_, bot_ = (232, 250, 90), (92, 170, 14)
    ys = [y for y in range(h) if any(mask.getpixel((x, y)) for x in range(0, w, 2))] or [0, h - 1]
    a_, b_ = min(ys), max(ys)
    gd = ImageDraw.Draw(grad)
    for y in range(h):
        k = min(1.0, max(0.0, (y - a_) / max(1, b_ - a_)))
        gd.line([(0, y), (w, y)], fill=tuple(int(top_[c] + (bot_[c] - top_[c]) * k) for c in range(3)) + (255,))
    im.paste(grad, (0, 0), mask)
    return im


def label_section(template_sec, tga_name, im):
    """style_<x>.sec bytes: the template's label item with the picture `im` (RGBA, cropped to the
    template's size) and the texture renamed; -> (bytes, label width in pixels)"""
    import mkda_tex
    import mkd_model
    sec = bytearray(template_sec)
    old = ces.nested_items(bytes(sec))[1][0][2]
    t = mkda_tex.decode_mkd(old)
    W, H = t["w"], t["h"]
    im = im.convert("RGBA")
    if im.size != (W, H):
        im.thumbnail((W, H))
        c = im.__class__.new("RGBA", (W, H), (0, 0, 0, 0))
        c.paste(im, (0, (H - im.size[1]) // 2))
        im = c
    a = im.getchannel("A")
    q = im.convert("RGB").quantize(255)
    pal = q.getpalette()[:255 * 3]
    px = list(q.getdata())
    al = list(a.getdata())
    lin = [255 if al[i] < 40 else px[i] for i in range(W * H)]
    pal_bgra = bytearray(1024)
    for i in range(255):
        r, g, b = pal[3 * i:3 * i + 3] if 3 * i + 2 < len(pal) else (0, 0, 0)
        pal_bgra[4 * i:4 * i + 4] = bytes([b, g, r, 0x80])       # Xbox P8 alpha 0x80 = opaque
    pal_bgra[4 * 255:4 * 256] = b"\0\0\0\0"
    # keep the template's alpha scale: its most opaque entry
    top = max(t["palette"][4 * i + 3] for i in range(256))
    for i in range(255):
        pal_bgra[4 * i + 3] = top
    item = bytearray(old)
    item[t["pal_off"]:t["pal_off"] + 1024] = pal_bgra
    qo, w, h = t["pix_off"], W, H
    for lvl in range(t["levels"]):
        item[qo:qo + w * h] = mkda_tex.swizzle(lin, w, h)
        qo += w * h
        lin = [lin[(2 * y) * w + 2 * x] for y in range(h // 2) for x in range(w // 2)]
        w, h = w // 2, h // 2
    # name table: 0x2C up to the item (header 0x1C + one 16-byte entry); it may grow into the padding
    room = struct.unpack_from("<I", sec, 0x20)[0] - 0x2C
    n = struct.unpack_from("<I", sec, 0x14)[0]
    nm = tga_name.encode()
    if len(nm) >= room:
        raise StyleError("style name too long for the label (%d characters max)" % (room - 1 - len("TGA_STYLE_")))
    n2 = max(n, (len(nm) + 4) & ~3)
    sec[0x2C:0x2C + n2] = nm + b"\0" * (n2 - len(nm))
    struct.pack_into("<I", sec, 0x14, n2)
    width = 1 + max((x for x in range(W) for y in range(H) if al[y * W + x] >= 40), default=W - 1)
    return mkd_model.rebuild_section(bytes(sec), {0: bytes(item)}), width


def label_preview(sec):
    """the label texture of a style_<x>.sec as a PIL RGBA image"""
    import mkda_tex
    from PIL import Image
    item = ces.nested_items(sec)[1][0][2]
    t = mkda_tex.decode_mkd(item)
    w, h = t["w"], t["h"]
    pal = t["palette"]
    src = item[t["pix_off"]:t["pix_off"] + w * h]
    lin = mkda_tex.unswizzle(src, w, h)
    top = max(pal[4 * i + 3] for i in range(256)) or 1
    rgba = bytearray()
    for v in lin:
        b, g, r, a = pal[4 * v:4 * v + 4]
        rgba += bytes((r, g, b, min(255, a * 255 // top)))
    return Image.frombytes("RGBA", (w, h), bytes(rgba))


# ----------------------------------------------------------------------------- building
def file_stem(name):
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if not s:
        raise StyleError("the style needs a name with letters or digits")
    return s[:14]


def build(name, base, assign, label=None, log=print, names=None):
    """-> dict(mko, label, anims = section bytes, files = [(name, type, kind)] x3, display, movelist)
    assign = {table index: (Style, function #) or None (empty slot)}; label = RGBA image or None (text)
    names = (module, label .sec, anims .sec) to use as section names (default: made from the name)"""
    import mkd_model
    stem = file_stem(name)
    m = mko_write.Module(base.m.build())
    data = list(base.data)
    table = base.table()
    for i, src in assign.items():
        if src is None:
            table[i] = 0
            continue
        st, fi = src
        if st.weapon != base.weapon:
            raise StyleError("%s: %s (%s) is a %s attack, the base style is %s" % (
                slot_label(i), st.func_name(fi), st.source, "weapon" if st.weapon else "hand-to-hand",
                "a weapon style" if base.weapon else "hand-to-hand"))
    # animation slots: those of attacks still in the table (and entry functions other styles jump to)
    keep_funcs = set()
    for i, fi in enumerate(table):
        if fi and i not in assign:
            keep_funcs |= set(closure(m, fi))
    for k in range(1, len(m.funcs) + 1):
        if "entry" in m.name(m.funcs[k - 1][0]):
            keep_funcs |= set(closure(m, k))
    used = anims_of(m, keep_funcs)
    origin = {k: (base.key, base.slot) for k in keep_funcs}       # function -> fighter it came from (throw reactions)
    free = [s for s in ATTACK_SLOTS if s not in used]
    anims = list(base.anims)
    copied = {}
    for i in sorted(assign):
        src = assign[i]
        if src is None:
            continue
        st, fi = src
        funcs = closure(st.m, fi)
        need = sorted(anims_of(st.m, funcs))
        amap = {}
        for a in need:
            key = (id(st), a)
            if key in copied:
                amap[a] = copied[key]
                continue
            if a not in ATTACK_SLOTS:          # engine slots: same meaning in every style
                amap[a] = a
                continue
            pair = _grab_pair(st.anims, a)
            if pair:            # grab: the opponent's "_s" half is taken from the NEXT slot by the game
                s = next((x for x in free if x + 1 in free), None)
                if s is None:
                    raise StyleError("no two neighbouring free animation slots left for the grab %s" % pair)
                free.remove(s)
                free.remove(s + 1)
                anims[s], anims[s + 1] = st.anims[a], st.anims[a + 1]
                amap[a] = copied[key] = s
                copied[(id(st), a + 1)] = s + 1
                continue
            if not free:
                raise StyleError("no free animation slots left (a style has 34): use fewer attacks with long combos")
            s = free.pop(0)
            anims[s] = st.anims[a]
            amap[a] = copied[key] = s
        cp = Copier(m, st.m, amap)
        cp.functions(funcs)
        for x in funcs:
            origin[cp.fmap[x]] = (st.key, st.slot)
        table[i] = cp.fmap[fi]
        log("%s <- %s %s (%d functions, %d animations)" % (slot_label(i), st.source, st.func_name(fi), len(funcs), len(need)))
    for i, fi in enumerate(table):
        data[TABLE0 + 2 * i + 1] = fi
    # names: label texture and the two section files
    tga = "TGA_STYLE_" + stem.upper()
    lab = label if label is not None else label_image(name)
    label_bytes, width = label_section(base.label_sec, tga, lab)
    data[3] = fighter_mod.add_string(m, tga)
    data[4] = width
    names = names or ("%s.mko" % stem, "style_%s.sec" % stem, "%s_anims.sec" % stem)
    data[5] = fighter_mod.add_string(m, names[1])
    data[6] = fighter_mod.add_string(m, names[2])
    desc, nf, cnt = m.proc_desc(base.data_pi)
    m.set_proc_words(base.data_pi, data, 1)
    items = ces.nested_items(base.anims_sec)[1]
    rep = {s: anims[s] for s in range(len(items)) if anims[s] is not items[s][2]}
    anims_bytes = mkd_model.rebuild_section(base.anims_sec, rep) if rep else base.anims_sec
    # move list: names of the attacks in the table
    ml = []
    for i, fi in enumerate(table):
        if not fi:
            continue
        src = assign.get(i)
        if src:
            st, sfi = src
            k = next((k for k, x in enumerate(st.table()) if x == sfi and st.move_name(k)), i)
            nm = st.move_name(k)
        else:
            nm = base.move_name(i)
        if nm and i < 20:
            b, d = divmod(i, 5)
            g = {"": "", "up": "(", "down": "{", "towards": "/", "away": ":"}[DIRS[d]]
            ml.append((nm, (g + "+" if g else "") + BUTTONS[b]))
    return {"mko": m.build(), "label": label_bytes, "anims": anims_bytes, "stem": stem,
            "files": [(names[0], 3), (names[1], 1), (names[2], 2)],
            "display": name.upper(), "movelist": ml, "weapon": base.weapon, "origin": origin}


# ----------------------------------------------------------------------------- recipes (editor.json)
def fighter_key(f):
    return "disc:%d" % f.id if f.mod is None else "%s:%s" % (f.mod, f.name)


def find_key(fs, key):
    for f in fs:
        if fighter_key(f) == key:
            return f
    raise StyleError("fighter %s is not installed (or its mod is switched off)" % key)


def is_editor_mod(game, mod_id):
    return bool(mod_id) and os.path.exists(os.path.join(fighters.mod_path(game, mod_id), "editor.json"))


def mod_of(game, f):
    """the mod whose files hold fighter f's pack (None: the game disc's own file)"""
    if f.mod:
        return f.mod
    for root in ("mods", fighters.KFIGHTERS):
        rel = os.path.relpath(f.main, os.path.join(game, root)).replace("\\", "/")
        if not (rel.startswith("..") or os.path.isabs(rel)):
            parts = rel.split("/")
            if root == "mods" and len(parts) > 2 and not os.path.isfile(os.path.join(game, root, parts[0], "mod.ini")):
                return parts[1]                  # mods/<group>/<id>
            return parts[0]
    return None


def style_root(game, mod_id, f=None):
    """where made styles are kept: editor fighters directly, a mod's fighters in a folder each"""
    root = os.path.join(fighters.mod_path(game, mod_id), "editor_styles")
    if is_editor_mod(game, mod_id):
        return root
    return os.path.join(root, re.sub(r"[^a-z0-9]+", "_", f.name.lower()).strip("_") + ("" if f.id is None else "_%d" % f.id))


def recipe_file(game, mod_id, f=None):
    return (os.path.join(fighters.mod_path(game, mod_id), "editor.json") if is_editor_mod(game, mod_id) else
            os.path.join(style_root(game, mod_id, f), "styles.json"))


def recipes(game, mod_id, f=None):
    p = recipe_file(game, mod_id, f)
    return (json.load(open(p)).get("styles", {}) if os.path.exists(p) else {})


def slot_modules(f):
    """the three style module names of a Fighter ("" = no style in that slot)"""
    d = open(f.main, "rb").read()
    return (fighter_mod.styles_of(fighter_mod.main_module(d, f.sections, f.module)[1]) + ["", "", ""])[:3]


def module_is_weapon(mko):
    m = mko_write.Module(mko)
    pi = next(k for k, p in enumerate(m.procs) if m.name(p[0]).endswith("_data"))
    return any(struct.unpack_from("<3I", m.data, 4 * m.procs[pi][2])[1:])


def check_weapon(pack, sections, module, root):
    """a weapon style shows the FIGHTER's own weapon in his hand. One who never had a weapon style is
    refused: some have a WEAPON model all the same, but it can't be held (Armageddon's Moloch crashed
    when the fight loaded). root = the made styles' folder: the originals kept there count too"""
    _, m = fighter_mod.main_module(pack, sections, module)
    T = ces.top_chunks(pack)
    mods = [bytes(T[i][1]) for i in (fighter_mod.section_index(sections, n) for n in fighter_mod.styles_of(m) if n) if i is not None]
    for r, _, files in os.walk(root):
        mods += [open(os.path.join(r, n), "rb").read() for n in files if n in ("main_0.bin", "base.mko")
                 and (n == "main_0.bin" or is_editor_mod_dir(root))]
    ej = os.path.join(os.path.dirname(root), "editor.json")          # his weapon style was removed earlier
    if os.path.exists(ej) and json.load(open(ej)).get("had_weapon"):
        return
    if not any(module_is_weapon(x) for x in mods):
        raise StyleError("this fighter has no weapon of his own, so he can't use a weapon style")


def is_editor_mod_dir(root):
    return os.path.exists(os.path.join(os.path.dirname(root), "editor.json"))


# ----------------------------------------------------------------------------- fighters of other mods
class ModTarget:
    """style slots of a fighter that belongs to an installed mod, changed inside that mod's files.
    The three sections of the slot are replaced under their old names, so the pack's section list (roster
    `pack` / `extra`, or the game's own table) stays valid. editor_styles/<fighter>/original_<slot>/ keeps
    what was there."""
    def __init__(self, game, f):
        self.game, self.f, self.mod = game, f, mod_of(game, f)
        if not self.mod:
            raise StyleError("%s is on the game disc: make a copy (Kopy Fighter) and give the copy the style" % f.name)
        self.dir = fighters.mod_path(game, self.mod)
        self.root = style_root(game, self.mod, f)
        self.packs = [("main", f.main, f.sections)]
        if f.alt:
            self.packs.append(("alt", f.alt, f.alt_sections or f.sections))

    def _read(self, path, sections, slot):
        d = open(path, "rb").read()
        mk, m = fighter_mod.main_module(d, sections, self.f.module)
        cur = fighter_mod.styles_of(m)
        if slot > len(cur) or not cur[slot - 1]:
            raise StyleError("%s has no style %d" % (self.f.name, slot))
        idx = fighter_mod.style_files(d, sections, cur[slot - 1])
        return d, mk, m, idx

    def names(self, slot):
        _, path, secs = self.packs[0]
        return tuple(secs[i][0] for i in self._read(path, secs, slot)[3])

    def keep_original(self, slot):
        o = os.path.join(self.root, "original_%d" % slot)
        if os.path.exists(os.path.join(o, "original.json")):
            return
        os.makedirs(o, exist_ok=True)
        info = {"display": fighter_mod.donor_style_name(self.f, slot), "requires": fighters.mod_requires(self.game, self.mod), "ml": {}}
        for tag, path, secs in self.packs:
            d, mk, m, idx = self._read(path, secs, slot)
            T = ces.top_chunks(d)
            for k, i in enumerate(idx):
                open(os.path.join(o, "%s_%d.bin" % (tag, k)), "wb").write(T[i][1])
            info["ml"][tag] = [[n, i] for c, n, i in fighter_mod.movelist(m)[1] if c == slot - 1]
        json.dump(info, open(os.path.join(o, "original.json"), "w"), indent=1)

    def install(self, slot, blobs, ml, display, log=print):
        """blobs = {"main": (mko, label, anims), "alt": ...}; ml the same way"""
        import mkd_model
        out = []
        for tag, path, secs in self.packs:                # build both costumes before writing either
            d, mk, m, idx = self._read(path, secs, slot)
            rep = dict(zip(idx, blobs[tag]))
            pi, cur = fighter_mod.movelist(m)
            if pi:
                cur = [e for e in cur if e[0] != slot - 1] + [(slot - 1, n, i) for n, i in ml[tag]]
                cur.sort(key=lambda e: e[0])
                fighter_mod.set_movelist(m, pi, cur)
            rep[mk] = m.build()
            new = mkd_model.rebuild_ssf(d, rep)
            total, limit = (fighter_mod.module_bytes(x, secs) for x in (new, d))
            limit = max(limit, STOCK_MAX)
            if total > limit:
                raise StyleError("the fighter's scripts would be %d bytes, over the largest the game has (%d): "
                                 "use fewer attacks with long combos" % (total, limit))
            # a costume that only exists on the disc gets its own file in the mod
            if all(os.path.relpath(path, os.path.join(self.game, x)).startswith("..") for x in ("mods", fighters.KFIGHTERS)):
                path = os.path.join(self.dir, "files", "art", os.path.basename(path))
                os.makedirs(os.path.dirname(path), exist_ok=True)
            out.append((path, new))
        for path, new in out:
            open(path + ".tmp", "wb").write(new)
            os.replace(path + ".tmp", path)
            log("%s: slot %d %s replaced" % (os.path.basename(path), slot, self.names(slot)[0]))
        if display:
            self._roster_name(slot, display)

    def _roster_name(self, slot, display):
        """the `styles =` line (select screen) of this fighter's [fighter] section; the rest stays as it is"""
        p = os.path.join(self.dir, "roster.ini")
        lines = open(p, encoding="latin1").read().split("\n") if os.path.exists(p) else []
        old = next((v for k, v in self.f.roster if k == "styles"), "")
        names = [x.strip() for x in old.split(",")] if old else []
        mods, auto = [], []
        for k in range(1, 4):                       # names the roster doesn't give; slots that share one style
            try:
                st = Style.of(self.f, k)
                mods.append(st.module_name)
                auto.append(st.name)
            except Exception:
                break
        names += auto[len(names):]
        names += [""] * (slot - len(names))
        for k in range(len(names)):
            if k == slot - 1 or (k < len(mods) and slot <= len(mods) and mods[k] == mods[slot - 1]):
                names[k] = display.replace(",", " ")
        val = "styles = " + ", ".join(names)
        starts = [i for i, x in enumerate(lines) if x.strip().lower().startswith("[fighter]")]
        for a in starts:
            b = next((i for i in range(a + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
            kv = {}
            for i in range(a + 1, b):
                x = lines[i].split(";")[0]
                if "=" in x and not x.strip().startswith("#"):
                    kv.setdefault(x.split("=")[0].strip().lower(), (i, x.split("=", 1)[1].strip()))
            if self.f.id is not None:
                hit = "replace" in kv and int(kv["replace"][1], 0) == self.f.id
            else:
                hit = "name" in kv and kv["name"][1].lower() == self.f.name.lower()
            if hit:
                if "styles" in kv:
                    lines[kv["styles"][0]] = val
                else:
                    last = max(i for i, _ in kv.values())
                    lines.insert(last + 1, val)
                open(p, "w", encoding="latin1").write("\n".join(lines))
                return
        if self.f.id is not None:
            lines += ["[styles]", "%d = %s" % (self.f.id, val[9:]), ""]
            open(p, "w", encoding="latin1").write("\n".join(lines))

    def set_requires(self, reqs):
        fighter_mod.set_mod_requires(self.dir, reqs)

    def restore(self, slot, log=print):
        """the original style back into the slot"""
        o = os.path.join(self.root, "original_%d" % slot)
        info = json.load(open(os.path.join(o, "original.json")))
        blobs = {t: tuple(open(os.path.join(o, "%s_%d.bin" % (t, k)), "rb").read() for k in range(3)) for t, _, _ in self.packs}
        self.install(slot, blobs, {t: info["ml"][t] for t in blobs}, info["display"], log)
        p = recipe_file(self.game, self.mod, self.f)
        j = json.load(open(p))
        old = j["styles"].pop(str(slot), None)
        json.dump(j, open(p, "w"), indent=1)
        if old:
            shutil.rmtree(os.path.join(self.root, old["stem"]), ignore_errors=True)
        shutil.rmtree(o, ignore_errors=True)
        self.update_requires(info["requires"])

    def update_requires(self, original=None):
        """mod.ini `requires`: what the mod needed before + what the styles made for its fighters need"""
        root = os.path.join(self.dir, "editor_styles")
        p = os.path.join(root, "requires.json")
        if not os.path.exists(p):
            os.makedirs(root, exist_ok=True)
            json.dump(fighters.mod_requires(self.game, self.mod), open(p, "w"))
        reqs = json.load(open(p))
        for r, _, files in os.walk(root):
            if "styles.json" in files:
                for rec in json.load(open(os.path.join(r, "styles.json")))["styles"].values():
                    reqs += rec.get("requires", [])
        reqs = [r for r in dict.fromkeys(reqs) if r != self.mod]
        if reqs != fighters.mod_requires(self.game, self.mod):
            self.set_requires(reqs)


def make(game, mod_id, slot, name, base, assign, label_png=None, log=print, f=None, rendered=None):
    """make (or make again) style `name` in slot 1-3 of editor fighter mod_id, or (f given) of Fighter f of
    an installed mod.
    base = Style (first time: it is snapshot into the mod's editor_styles folder) or None (use the
    snapshot of the slot's recipe); assign = {table index: (fighter key, style slot, function name) | None}.
    label_png = picture for the HUD label (else the name is drawn; rendered = that picture made earlier)"""
    from PIL import Image
    own = is_editor_mod(game, mod_id)
    if not own and f is None:
        raise StyleError("no fighter given")
    target = None if own else ModTarget(game, f)
    stem = file_stem(name)
    root = style_root(game, mod_id, f)
    rec = recipes(game, mod_id, f)
    old = rec.get(str(slot))
    folder = os.path.join(root, stem)
    if any(k != str(slot) and v["stem"] == stem for k, v in rec.items()):
        raise StyleError("another style of this fighter already has that name")
    if own:
        em = fighter_mod.EditMod(game, mod_id)
        pack, secs = open(em.main, "rb").read(), em.sections
    else:
        pack, secs = open(f.main, "rb").read(), f.sections
    if base is not None:
        if base.weapon:
            check_weapon(pack, secs, em.module if own else f.module, root)
        base.save(folder)
        if old and old["stem"] != stem:
            shutil.rmtree(os.path.join(root, old["stem"]), ignore_errors=True)
    elif old:
        if old["stem"] != stem:            # renamed: move the snapshot
            shutil.rmtree(folder, ignore_errors=True)
            os.replace(os.path.join(root, old["stem"]), folder)
            if label_png and not os.path.exists(label_png):      # its picture moved along
                label_png = os.path.join(folder, os.path.basename(label_png))
    else:
        raise StyleError("no base style")
    base = Style.load(folder)
    fs = fighters.scan(game)
    cache, use, reqs = {}, {}, list(base.requires)
    for i, v in assign.items():
        if v is None:
            use[int(i)] = None
            continue
        key, sl, fname = v
        if (key, sl) not in cache:
            cache[(key, sl)] = Style.of(find_key(fs, key), sl)
        st = cache[(key, sl)]
        fi = st.func_by_name(fname)
        if not fi:
            raise StyleError("%s has no attack %s any more" % (st.source, fname))
        use[int(i)] = (st, fi)
        reqs += [r for r in st.requires if r not in reqs and r != mod_id]
    reqs = [q for q in reqs if q != mod_id]
    if label_png:
        lab = Image.open(label_png)
    elif rendered:
        lab = Image.open(rendered)
    else:
        lab = label_text(game, name, base.weapon)
    lab.load()
    if not label_png:
        lab.save(os.path.join(folder, "label_text.png"))
    r = build(name, base, use, lab, log, None if own else target.names(slot))
    blob = (r["mko"], r["label"], r["anims"])
    if own:
        new = [((n, t), t, b) for (n, t), b in zip(r["files"], blob)]
        new = throw_reactions(em, fs, base, r["origin"], new, log)
        em.install_style(slot, new, r["display"], r["movelist"], reqs, log)
    else:
        target.keep_original(slot)
        target.install(slot, {t: blob for t, _, _ in target.packs}, {t: r["movelist"] for t, _, _ in target.packs}, r["display"], log)
    p = recipe_file(game, mod_id, f)
    info = json.load(open(p)) if os.path.exists(p) else {}
    if not own:
        info["fighter"] = {"key": fighter_key(f), "name": f.name, "id": f.id}
    mdir = fighters.mod_path(game, mod_id)
    label = None
    if label_png:
        dst = os.path.join(folder, "label.png")
        if os.path.abspath(label_png) != os.path.abspath(dst):
            lab.save(dst)
        label = os.path.relpath(dst, mdir).replace("\\", "/")
    info.setdefault("styles", {})[str(slot)] = {
        "name": name, "stem": stem, "base": base.source, "assign": {str(k): v for k, v in assign.items()},
        "label": label, "requires": reqs}
    json.dump(info, open(p, "w"), indent=1)
    if not own:
        target.update_requires()
    log("style %s in slot %d: %d attacks in the button table" % (r["display"], slot, sum(1 for x in r["movelist"])))
    return r


def throw_reactions(em, fs, base, origin, new, log=print):
    """throws whose victim script is a function of the ATTACKER's main module (kind-3 reaction rows, e.g.
    Meat's back breaker): copy those scripts into this fighter, per fighter the attacks came from
    (fighter_mod.EditMod._style_reactions)"""
    import mkd_model
    groups = {}
    for fi, (key, sl) in origin.items():
        if key is None and base.source:                 # snapshot from before keys were kept: by name
            nm = base.source.split(" - ")[0]
            f = next((x for x in fs if x.name == nm), None)
            key, sl = (fighter_key(f) if f else None), (sl or 1)
        if key:
            groups.setdefault((key, sl), set()).add(fi)
    rep = {}
    items = ces.nested_items(new[2][2])[1]
    for (key, sl), funcs in groups.items():
        try:
            donor = find_key(fs, key)
        except StyleError as e:
            log("throw reactions: %s" % e)
            continue
        if donor.main and os.path.abspath(donor.main) in (os.path.abspath(em.main), os.path.abspath(em.alt or "")):
            continue
        new = em._style_reactions(donor, new, log, funcs)
        if not em.rx_victims:
            continue
        # the victim plays the THROWER's style slots 57+n (anim id 500+n): bring the donor style's ones along
        st = Style.of(donor, sl) if sl else None
        if st is None:
            continue
        mm = fighter_mod.main_module(open(em.main, "rb").read(), em.sections, em.module)[1]
        for v in em.rx_victims:
            for x in closure(mm, v):
                w, k = mko_write.function_words(mm, x), 0
                while k < len(w) and w[k]:
                    n_, argc = w[k], w[k + 1] & 0xFFFF
                    for ai in range(argc):
                        a = w[k + 2 + ai]
                        if (n_, ai) in ANIM_ARGS and 500 <= a < 500 + NSLOTS - 57:
                            slot = 57 + a - 500
                            want = st.anims[slot] if slot < len(st.anims) else b""
                            have = rep.get(slot, items[slot][2] if slot < len(items) else b"")
                            if want[:3] != b"MKA" or have == want:
                                continue
                            if have[:3] == b"MKA":
                                log("WARNING: throw victim animation slot %d is taken in this style (%s needs it)"
                                    % (slot, mm.name(mm.funcs[x - 1][0])))
                                continue
                            rep[slot] = want
                            log("throw victim animation -> style slot %d" % slot)
                    k += 2 + argc
    if rep:
        (nm_t, kind, sec) = new[2]
        new = new[:2] + [(nm_t, kind, mkd_model.rebuild_section(sec, rep))] + new[3:]
    return new


def restore(game, f, slot, log=print):
    ModTarget(game, f).restore(slot, log)


def reapply(game, mod_id, log=print):
    """build the styles made for a mod's fighters again: its packs are new (imported again), its
    editor_styles folder is the old one. Returns the number of styles built."""
    root = os.path.join(fighters.mod_path(game, mod_id), "editor_styles")
    if is_editor_mod(game, mod_id) or not os.path.isdir(root):
        return 0
    done = 0
    if os.path.exists(os.path.join(root, "requires.json")):
        os.remove(os.path.join(root, "requires.json"))         # the new mod.ini counts
    for sub in sorted(os.listdir(root)):
        p = os.path.join(root, sub, "styles.json")
        if not os.path.exists(p):
            continue
        j = json.load(open(p))
        for slot in ("1", "2", "3"):
            shutil.rmtree(os.path.join(root, sub, "original_" + slot), ignore_errors=True)
        for slot, rec in sorted(j["styles"].items()):
            try:
                f = find_key(fighters.scan(game), j["fighter"]["key"])
                lab = os.path.join(fighters.mod_path(game, mod_id), rec["label"]) if rec.get("label") else None
                txt = os.path.join(root, sub, rec["stem"], "label_text.png")
                make(game, mod_id, int(slot), rec["name"], None, {int(k): v for k, v in rec["assign"].items()}, lab,
                     lambda *a: None, f, None if lab or not os.path.exists(txt) else txt)
                log("%s: your style %s is back in slot %s" % (f.name, rec["name"].upper(), slot))
                done += 1
            except Exception as e:
                log("%s: your style %s could not be built again: %s" % (j["fighter"]["name"], rec["name"], e))
    return done


def main(a):
    if len(a) == 4 and a[0] == "show":
        f = fighter_mod.find_fighter(a[1], a[2])
        s = Style.of(f, int(a[3]))
        print("%s style %d: %s (%s, %s), %s" % (f.name, s.slot, s.name, s.module_name, s.label_name,
                                                "weapon" if s.weapon else "hand-to-hand"))
        for i, lab, fi, fn, mn in s.attacks():
            print("  %-12s #%-3d %-28s %s" % (lab, fi, fn, mn))
    elif len(a) == 3 and a[0] == "reapply":
        print("%d styles built again" % reapply(a[1], a[2]))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
