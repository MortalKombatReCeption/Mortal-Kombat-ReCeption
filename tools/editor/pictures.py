#!/usr/bin/env python3
"""Select-screen pictures and the HUD face of an editor fighter.

Three pictures per fighter (plus one for the alternate costume):
  HEAD   the square on the select grid: 64x64 texture, picture in the top-left 62x46, plus a darkened
         _LOCKED twin. art/pselect.ssf sections 0 and 1.
  BODY   the big preview next to the grid: 256x256 bust (pselect section 0) and a 128x256 figure
         (section 1, made from the same picture).
  MINI   the face under the health bar: LILHEAD, 128x32 texture in the fighter's own pack (sh_ section),
         a slanted eye strip (tools/mkda/lilhead.py). Made from the HEAD picture unless one is given.
  ALT    the preview while the alternate costume is chosen: a one-section file
         files/art/body_ed_<stem>_alt.ssf (roster alt_body =).

All select pictures live in ONE file, art/pselect.ssf, and the last mod in load order that has one wins.
da_select (the importer's) already merges every other mod's pictures and is kept last, so the editor
writes its pictures INTO that file. Without da_select it keeps a shared mod `ed_select` (base = the
pselect.ssf that wins now, plus every other mod's pictures) and puts it last. Picture names are
HEAD_ED_<STEM>, HEAD_ED_<STEM>_LOCKED, BODY_ED_<STEM>; an edit replaces the items in place, and a later
importer run carries them over (it merges whatever the installed da_select has that its base lacks).

The user's original PNGs are kept in mods/<id>/pictures/ (head.png, body.png, mini.png, alt.png), so
the game files can always be made again.

usage: pictures.py set <game> <mod id> head|body|mini|alt <picture>
       pictures.py show <game> <fighter> <out prefix>      (PNG of each current picture)
"""
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("mkda", "ssf", "gc"):
    sys.path.insert(0, os.path.join(HERE, "..", sub))
sys.path.insert(0, HERE)

from PIL import Image  # noqa: E402

import add_special      # noqa: E402
import ces              # noqa: E402
import fighters         # noqa: E402
import gc_sec           # noqa: E402
import lilhead          # noqa: E402
import mkd_model        # noqa: E402
import mkda_portraits   # noqa: E402
import mkda_tex         # noqa: E402

KINDS = ("head", "body", "mini", "alt")
SHARED = "ed_select"
PSEL = "files/art/pselect.ssf"


class PictureError(Exception):
    pass


# ----------------------------------------------------------------------------- textures <-> images
def item_image(b):
    """Deception P8 texture item -> RGBA image (level 0)"""
    d = mkda_tex.decode_mkd(b)
    P = d["palette"]
    px = d["pixels"][:d["w"] * d["h"]]
    return Image.frombytes("RGBA", (d["w"], d["h"]),
                           bytes(c for p in px for c in (P[4 * p + 2], P[4 * p + 1], P[4 * p], P[4 * p + 3])))


def load(path):
    im = Image.open(path)
    im.load()
    return im.convert("RGBA")


def fit(im, w, h, bottom=False):
    """picture scaled to fit w x h (aspect kept), centred (or standing on the bottom), transparent around"""
    im = im.convert("RGBA")
    s = min(w / im.width, h / im.height)
    r = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    out = Image.new("RGBA", (w, h))
    out.paste(r, ((w - r.width) // 2, h - r.height if bottom else (h - r.height) // 2))
    return out


def body_images(im):
    """any picture -> (256x256 bust for section 0, 128x256 figure for section 1)"""
    bust = fit(im, 256, 256)
    return bust, fit(im, 128, 256, bottom=True)


def head_preview(item_or_img):
    """what the grid square shows: the top-left 62x46"""
    im = item_or_img if hasattr(item_or_img, "size") else item_image(item_or_img)
    return im.crop((0, 0) + mkda_portraits.DST_SIZE)


# ----------------------------------------------------------------------------- pselect.ssf
def stem_of(mod_id):
    s = "".join(c for c in mod_id.upper() if c.isalnum() or c == "_")
    return s[:24] or "X"


def names(mod_id):
    s = stem_of(mod_id)
    return {"head": "HEAD_ED_" + s, "locked": "HEAD_ED_%s_LOCKED" % s, "body": "BODY_ED_" + s,
            "alt": "body_ed_%s_alt" % s.lower()}


def pselect_owner(game):
    """mod whose pselect.ssf the game uses (last in load order among the active ones), or None = disc"""
    win = None
    for m, on in fighters.enabled_mods(game):
        if on and fighters.find_ci(fighters.mod_path(game, m), PSEL):
            win = m
    return win


def winning_pselect(game):
    m = pselect_owner(game)
    if m:
        return fighters.find_ci(fighters.mod_path(game, m), PSEL)
    return fighters.find_ci(os.path.join(game, "orig", "mkd"), "art/pselect.ssf")


def sec_lookup(sec, name):
    for j, (t, nm, b) in enumerate(gc_sec.items(sec)):
        if nm.lower() == name.lower():
            return j, b
    return None, None


def find_item(psel_bytes, name, section=0):
    T = ces.top_chunks(psel_bytes)
    return sec_lookup(T[section][1], name)[1]


def put_items(d, per_section):
    """pselect bytes + {section: [(name, item)]} -> bytes; same-named items are replaced, others appended"""
    T = ces.top_chunks(d)
    rep = {}
    for si, items in per_section.items():
        sec = T[si][1]
        new = []
        for name, it in items:
            j, old = sec_lookup(sec, name)
            if j is not None and len(old) == len(it):
                sec = mkd_model.rebuild_section(sec, {j: it})
            else:
                if j is not None:
                    raise PictureError("%s in pselect section %d has another size" % (name, si))
                new.append((2, name, it))
        if new:
            sec = add_special.sec_append(sec, new)
        rep[si] = sec
    return mkd_model.rebuild_ssf(d, rep)


def ensure_shared(game, log=print):
    """the pselect.ssf the editor writes into: da_select's, else mods/ed_select's (made on first use)"""
    mods = os.path.join(game, "mods")
    da = fighters.find_ci(os.path.join(mods, "da_select"), PSEL) if os.path.isdir(os.path.join(mods, "da_select")) else None
    d = os.path.join(mods, SHARED)
    if da:
        # an ed_select made before the first import stays up to date too (whichever is last wins)
        own = fighters.find_ci(d, PSEL) if os.path.isdir(d) else None
        return [da] + ([own] if own else [])
    p = os.path.join(d, PSEL)
    if not os.path.exists(p):
        base = winning_pselect(game)
        if not base:
            raise PictureError("no art/pselect.ssf on the disc (orig/mkd/art)")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        data = open(base, "rb").read()
        # pictures of every other mod's own pselect.ssf (this copy hides them once it is last)
        for m, on in fighters.enabled_mods(game):
            o = fighters.find_ci(os.path.join(mods, m), PSEL)
            if o and os.path.abspath(o) != os.path.abspath(base) and m != SHARED:
                data = merge_missing(data, open(o, "rb").read())
        open(p, "wb").write(data)
        open(os.path.join(d, "mod.ini"), "w").write(
            "[mod]\nname = Select-screen pictures of editor fighters\nauthor = MKD character editor\nversion = 1.0\n"
            "description = Portraits made with the character editor. Keep it last in the load order.\n")
        log("made mods/%s (shared select pictures)" % SHARED)
    keep_last(game, SHARED)
    return [p]


def merge_missing(d, other):
    """every picture of `other` (sections 0, 1) that d lacks"""
    T, O = ces.top_chunks(d), ces.top_chunks(other)
    per = {}
    for si in (0, 1):
        have = {nm.lower() for t, nm, b in gc_sec.items(T[si][1])}
        per[si] = [(nm, b) for t, nm, b in gc_sec.items(O[si][1]) if nm.lower() not in have]
    return put_items(d, {k: v for k, v in per.items() if v}) if any(per.values()) else d


def keep_last(game, mod_id):
    lo = os.path.join(game, "mods", "load_order.txt")
    lines = [ln.rstrip("\r\n") for ln in open(lo, encoding="latin1")] if os.path.exists(lo) else []
    if lines and lines[-1].strip().lower() == mod_id.lower():
        return
    lines = [ln for ln in lines if ln.strip().lstrip("+-").strip().lower() != mod_id.lower()]
    lines.append(mod_id)
    open(lo, "w", encoding="latin1").write("\n".join(lines) + "\n")


# ----------------------------------------------------------------------------- one editor mod
class Pictures:
    def __init__(self, game, mod_id):
        import fighter_mod
        self.game, self.id = game, mod_id
        self.mod = fighter_mod.EditMod(game, mod_id)
        self.dir = os.path.join(self.mod.dir, "pictures")
        self.names = names(mod_id)
        # the template LILHEAD item is read from the game's own disc (the tools may sit elsewhere)
        lilhead.TEMPLATE_PACK = fighters.find_ci(os.path.join(game, "orig", "mkd"), "art/baraka.ssf") or lilhead.TEMPLATE_PACK

    def _roster(self, k, v):
        self.mod.roster.remove(k)          # one line only (a later line would win in the game)
        if v:
            self.mod.roster.lines.append((k, v))

    def source(self, kind):
        p = os.path.join(self.dir, kind + ".png")
        return p if os.path.exists(p) else None

    def set(self, kind, path, log=print):
        """use the picture at `path` for head / body / mini / alt (None: forget the own picture of
        mini / alt; mini is then made from the head again)"""
        if kind not in KINDS:
            raise PictureError("kind must be one of " + ", ".join(KINDS))
        os.makedirs(self.dir, exist_ok=True)
        dst = os.path.join(self.dir, kind + ".png")
        if path:
            load(path).save(dst)
        elif os.path.exists(dst):
            os.remove(dst)
        if kind == "head":
            self.write_select(log)
            if not self.source("mini"):
                self.write_mini(log)
        elif kind == "body":
            self.write_select(log)
        elif kind == "mini":
            self.write_mini(log)
        else:
            self.write_alt(log)

    # -- game files
    def write_select(self, log=print):
        head, body = self.source("head"), self.source("body")
        if not head and not body:
            return
        per = {0: [], 1: []}
        for p in ensure_shared(self.game, log):
            d = open(p, "rb").read()
            T = ces.top_chunks(d)
            tmpl_h = sec_lookup(T[0][1], "HEAD_BARAKA")[1]
            if head:
                im = load(head)
                h = mkda_portraits.head_from_image(im, tmpl_h)
                lk = mkda_portraits.head_from_image(mkda_portraits.locked_image(im), tmpl_h)
                for si in (0, 1):
                    per[si] += [(self.names["head"], h), (self.names["locked"], lk)]
            if body:
                bust, full = body_images(load(body))
                for si, im in ((0, bust), (1, full)):
                    tb = sec_lookup(T[si][1], "BODY_BARAKA")[1]
                    per[si].append((self.names["body"], mkda_portraits.body_item(tb, im)))
            open(p, "wb").write(put_items(d, per))
            log("pictures written into %s" % os.path.relpath(p, self.game))
            per = {0: [], 1: []}
        if head:
            self._roster("portrait", self.names["head"])
        if body:
            self._roster("body", self.names["body"])
        self.mod.roster.save()

    def mini_image(self):
        if self.source("mini"):
            return lilhead.cut(fit(load(self.source("mini")), 64, 64).convert("RGB"), "")
        if self.source("head"):
            # the strip is cut from the portrait as the grid shows it (62x46 in a 64x64)
            h = load(self.source("head"))
            sq = Image.new("RGB", (64, 64))
            sq.paste(mkda_portraits_head_rgb(h), (0, 0))
            return lilhead.cut(sq, "")
        return None

    def write_mini(self, log=print):
        im = self.mini_image()
        if im is None:
            return
        item = lilhead.encode(im)
        for pack in (self.mod.main, self.mod.alt):
            if not pack:
                continue
            data, what = lilhead.patch(pack, item, force=True)
            open(pack, "wb").write(data)
            log("mini face %s (%s)" % (what, os.path.basename(pack)))

    def write_alt(self, log=print):
        src = self.source("alt")
        rel = "art/%s.ssf" % self.names["alt"]
        dst = os.path.join(self.mod.dir, "files", rel)
        if not src:
            if os.path.exists(dst):
                os.remove(dst)
            self.mod.roster.remove("alt_body")
            self.mod.roster.save()
            return
        base = winning_pselect(self.game)
        d = open(base, "rb").read()
        bust = body_images(load(src))[0]
        open(dst, "wb").write(mkda_portraits.alt_ssf(d, ces.top_chunks(d)[3][1], bust))
        self._roster("alt_body", self.names["alt"])
        self.mod.roster.save()
        log("alternate-costume picture %s" % rel)


def mkda_portraits_head_rgb(im):
    """the 62x46 grid picture head_from_image makes from `im`, as RGB"""
    # the same framing as mkda_portraits.head_from_image, without writing an item
    im = im.convert("RGBA")
    w, h = im.size
    bg = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    bg.alpha_composite(im)
    box = bg.convert("RGB").point(lambda v: 255 if v > 8 else 0).getbbox() or (0, 0, w, h)
    bw, bh = box[2] - box[0], box[3] - box[1]
    dw, dh = mkda_portraits.DST_SIZE
    if abs(bw / bh - dw / dh) > 0.15:
        ch = bw * 3 // 4
        top = box[1] + max(0, (bh - ch) // 3)
        box = (box[0], top, box[2], top + ch)
    return bg.crop(box).resize((dw, dh), Image.LANCZOS).convert("RGB")


# ----------------------------------------------------------------------------- any fighter (read only)
def current(game, f):
    """{kind: RGBA image or None} of what the game shows for Fighter f now"""
    import fighter_mod
    out = dict.fromkeys(KINDS)
    r = {}
    for k, v in f.roster:
        r[k] = v                        # a later line wins, like roster.inc.c
    stock_alt = None
    if f.id is not None and f.id < 30:
        import xbe_tables
        xbe = xbe_tables.Xbe(fighters.find_ci(os.path.join(game, "orig", "mkd"), "default.xbe"))
        g = fighter_mod.stock_grid(xbe).get(f.id, {})
        r.setdefault("portrait", g.get("portrait"))
        r.setdefault("body", g.get("body"))
        if g.get("alt"):
            # the game's own alternate art: a section of pselect.ssf (its place in the pack descriptor)
            names_ = [n.lower() for n, t in xbe.pack(0x003900F8)[1]]
            if g["alt"].lower() in names_:
                stock_alt = names_.index(g["alt"].lower())
    p = winning_pselect(game)
    if p:
        d = open(p, "rb").read()
        if r.get("portrait"):
            b = find_item(d, r["portrait"])
            out["head"] = item_image(b) if b else None
        if r.get("body"):
            b = find_item(d, r["body"])
            out["body"] = item_image(b) if b else None
    if stock_alt is not None and not r.get("alt_body") and p:
        T = ces.top_chunks(open(p, "rb").read())
        if stock_alt < len(T):
            b = sec_lookup(T[stock_alt][1], "BODY_ALT")[1]
            out["alt"] = item_image(b) if b else None
    if r.get("alt_body"):
        # the game finds the file through every mod's files/ (the last one in load order wins)
        a = None
        for m, on in fighters.enabled_mods(game):
            a = (on and fighters.find_ci(os.path.join(fighters.mod_path(game, m), "files"), "art/%s.ssf" % r["alt_body"])) or a
        if a:
            T = ces.top_chunks(open(a, "rb").read())
            b = sec_lookup(T[0][1], "BODY_ALT")[1]
            out["alt"] = item_image(b) if b else None
    if f.main:
        b = lilhead.pack_icon(f.main)
        out["mini"] = item_image(b) if b else None
    return out


def main(a):
    if len(a) >= 5 and a[0] == "set":
        Pictures(a[1], a[2]).set(a[3], a[4] if a[4] != "-" else None)
    elif len(a) == 4 and a[0] == "show":
        import fighter_mod
        f = fighter_mod.find_fighter(a[1], a[2])
        for k, im in current(a[1], f).items():
            if im:
                im.save("%s_%s.png" % (a[3], k))
                print(k, im.size)
            else:
                print(k, "none")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
