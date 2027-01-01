#!/usr/bin/env python3
"""Character-editor mods: make a copy of a fighter as a new fighter, read and change its moves.

A copy is a normal mod (MODDING_REFERENCE.md): mods/<id>/mod.ini, roster.ini with one [fighter] section,
files/art/<id>.ssf (+ <id>_alt.ssf). The roster names every pack section (`pack =` / `alt_pack =`),
so styles can be swapped in place (section names change with them). mod.ini `requires =` lists the
mods the fighter's moves, sounds or art come from (the game skips the copy while one of them is off).

usage: fighter_mod.py copy <game> <fighter name|id> <new mod id> <NEW NAME>
       fighter_mod.py moves <game> <mod id>
       fighter_mod.py style <game> <mod id> <slot 1-3> <donor fighter name|id> <donor slot 1-3>
       fighter_mod.py rmstyle <game> <mod id> <slot 1-3>
       fighter_mod.py donormoves <game> <fighter>        (specials / fatalities it can give)
       fighter_mod.py addmove <game> <mod id> <donor> <function> special|fatality|harakiri <x|y|a|b>
                      <dir,dir,...|-> [window | fatality slot 1-2]
"""
import json
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf")]
import ces              # noqa: E402
import fighters         # noqa: E402
import mkd_model        # noqa: E402
import mko_write        # noqa: E402
import xbe_tables       # noqa: E402

GRID = 0x3F9210          # select grid: 24 x 0x28 {id, announcer, HEAD, HEAD_LOCKED, BODY, alt body sec, difficulty, 3 style names}
DIRS = {"forward": "/", "back": ":", "up": "(", "down": "{"}
BUTTONS = "xyab"
MODULE_BUDGET = 188404 + 1  # the biggest stock fighter (Ashrah) loads fine; same limit as build.py (the old 0x1C000 came from one unexplained DA Shang Tsung crash)
RX_FIRST, RX_LAST = 0x900, 0xBFF   # reaction rows the editor hands out (roster.inc.c RS_RX_ROWS 0xC00)
STYLE_TABLE = 60         # first field of the 5x5 button table in a style's *_data (pairs {?, function #})
LIMIT_SECTIONS = 22      # CLAUDE.md B9: a fighter pack registers at most 22 sections


class EditorError(Exception):
    pass


# --------------------------------------------------------------------------- stock data
def stock_specials():
    return json.load(open(os.path.join(HERE, "data", "stock_specials.json")))


def stock_grid(xbe):
    """{fighter id: {"portrait", "body", "alt" (pselect.ssf section of the alternate-costume picture),
    "styles": [3 names]}} from the select grid"""
    out = {}
    for k in range(24):
        a = GRID + 0x28 * k
        w = [xbe.u32(a + 4 * i) for i in range(10)]
        if w[0] in out:
            continue
        out[w[0]] = {"portrait": xbe.str(w[2]), "body": xbe.str(w[4]), "alt": xbe.str(w[5]) if w[5] else "",
                     "styles": [xbe.str(x).strip() for x in w[7:10] if x]}
    return out


def stock_kind(e):
    return "harakiri" if e.get("harakiri") else "fatality" if "fatality" in e else "special"


MOVE_KINDS = ("special", "air", "fatality", "harakiri")
# sidekick fighters (two characters in one, docs/TAG_FIGHTERS.md): the second character's own moves
PARTNER_KINDS = tuple("partner_" + k for k in MOVE_KINDS)


def special_line(e):
    """stock table entry -> roster value"""
    if e.get("harakiri"):
        return "%s %s" % (e["button"], " ".join(e["dirs"]))
    v = "%s %d %s window=%d" % (e["button"], e.get("fatality", e["func"]), " ".join(e["dirs"]), e["window"])
    if "fatality" not in e and e["cond"]:
        v += " id=0x%x" % e["cond"]
    return v


# --------------------------------------------------------------------------- pack helpers
def section_index(sections, name):
    for i, (n, t) in enumerate(sections):
        if n.lower() == name.lower():
            return i
    return None


def module_at(d, idx):
    c = ces.top_chunks(d)[idx][1]
    m = mko_write.Module(c)
    if m.build() != bytes(c):
        raise EditorError("section %d is not a script module" % idx)
    return m


def main_module(d, sections, module):
    i = section_index(sections, module) if module else None
    if i is None:                                    # fall back: first module with procs (MKDA-style packs)
        import add_special
        return add_special.main_module(d)
    return i, module_at(d, i)


def proc_words(m, suffix):
    for i, p in enumerate(m.procs):
        if m.name(p[0]).endswith(suffix):
            desc, nf, cnt = m.proc_desc(i + 1)
            return i + 1, list(struct.unpack_from("<%dI" % (nf * cnt), m.data, 4 * p[2])), nf
    return None, [], 0


def mstr(m, w):
    return bytes(m.s4c[w - 1:]).split(b"\0")[0].decode("latin1") if w else ""


def add_string(m, s):
    area = bytes(m.s4c)
    b = s.encode("latin1")
    i = area.find(b"\0" + b + b"\0")
    if i >= 0:
        return i + 2
    if area.startswith(b + b"\0"):
        return 1
    off = len(m.s4c) + 1
    m.s4c += b + b"\0"
    while len(m.s4c) % 4:
        m.s4c += b"\0"
    return off


def styles_of(m):
    """[style module name] x 3 from the main module's *_styles proc"""
    _, w, _ = proc_words(m, "_styles")
    return [mstr(m, x) for x in w[:3]]


def style_files(d, sections, style_mko):
    """(module, style .sec, anims .sec) section indices of a style, from its *_data strings"""
    mi = section_index(sections, style_mko)
    if mi is None:
        raise EditorError("the pack has no section %s" % style_mko)
    sm = module_at(d, mi)
    secs = []
    for i, p in enumerate(sm.procs):
        if sm.name(p[0]).endswith("_data"):
            desc, nf, cnt = sm.proc_desc(i + 1)
            ws = struct.unpack_from("<%dI" % (nf * cnt), sm.data, 4 * p[2])
            for w, t in zip(ws, list(desc[4:4 + nf]) * cnt):
                if t == 4 and mstr(sm, w).lower().endswith(".sec"):
                    secs.append(mstr(sm, w))
            break
    out = [mi]
    for want in (1, 2):                       # style label .sec (type 1), anims .sec (type 2)
        hit = [section_index(sections, s) for s in secs]
        hit = [i for i in hit if i is not None and sections[i][1] == want]
        if not hit:
            raise EditorError("style %s: no %s section found" % (style_mko, "label" if want == 1 else "anims"))
        out.append(hit[0])
    return out


def style_attack_count(sm):
    """how many button / direction pairs of a style module start an attack"""
    _, w, _ = proc_words(sm, "_data")
    return sum(1 for i in range(25) if w[STYLE_TABLE + 2 * i + 1])


def movelist(m):
    pi, w, nf = proc_words(m, "_movelist")
    if not pi:
        return None, []
    return pi, [(w[nf * i], mstr(m, w[nf * i + 1]), mstr(m, w[nf * i + 3])) for i in range(len(w) // nf)]


def set_movelist(m, pi, entries):
    """entries [(category, name, input)]: 6-field records; each input with arrows gets its own buffer"""
    cache, words = {}, []
    if not any(c == 0 for c, _, _ in entries):           # the pause menu's moves list hangs without a first page
        entries = [(0, "NO ATTACKS", "")] + list(entries)

    def sref(t):
        if t not in cache:
            cache[t] = add_string(m, t)
        return cache[t]
    for c, name, inp in entries:
        buf = sref(inp)
        if "/" in inp or ":" in inp:
            buf = len(m.s4c) + 1
            m.s4c += inp.encode("latin1") + b"\0"
            m.s4c += bytes(-len(m.s4c) % 4)
        words += [c, sref(name), 0, sref(inp), buf, 0]
    m.set_proc_words(pi, words, len(entries))


# --------------------------------------------------------------------------- roster.ini
class Roster:
    """the editor's roster.ini: one [fighter] section as ordered (key, value) lines"""
    def __init__(self, path):
        self.path = path
        self.lines = []
        self.head = []
        self.sounds = {}                # [sounds]: {sound id: "<bank> <event> <gain> <category>"}
        if os.path.exists(path):
            sec = fighters.roster_sections(path)
            self.lines = sec[0] if sec else []
            import audio
            self.sounds = {sid: "%s %d %g %d" % v for sid, v in audio.read_sounds(path)}
            for ln in open(path, encoding="latin1"):
                if ln.startswith(";") and not self.lines:
                    self.head.append(ln.rstrip("\n"))
                elif ln.startswith(";"):
                    self.head.append(ln.rstrip("\n"))
                else:
                    break

    def get(self, k, default=None):
        for kk, v in self.lines:
            if kk == k:
                return v
        return default

    def all(self, k):
        return [v for kk, v in self.lines if kk == k]

    def set(self, k, v):
        for i, (kk, _) in enumerate(self.lines):
            if kk == k:
                self.lines[i] = (k, v)
                return
        self.lines.append((k, v))

    def remove(self, k):
        self.lines = [(kk, v) for kk, v in self.lines if kk != k]

    def save(self):
        with open(self.path, "w", encoding="latin1") as f:
            for h in self.head:
                f.write(h + "\n")
            f.write("[fighter]\n")
            for k, v in self.lines:
                f.write("%s = %s\n" % (k, v))
            if self.sounds:
                f.write("\n[sounds]\n")
                for sid in sorted(self.sounds):
                    f.write("0x%x = %s\n" % (sid, self.sounds[sid]))


def write_mod_ini(path, name, requires, source):
    with open(path, "w", encoding="latin1") as f:
        f.write("[mod]\nname = %s\nauthor = MKD character editor\nversion = 0.1\n" % name)
        f.write("description = %s\n" % source)
        if requires:
            f.write("requires = %s\n" % ", ".join(requires))


def set_mod_requires(mdir, reqs):
    p = os.path.join(mdir, "mod.ini")
    lines = [ln for ln in open(p, encoding="latin1") if not ln.lower().startswith("requires")]
    if reqs:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.append("requires = %s\n" % ", ".join(dict.fromkeys(reqs)))
    open(p, "w", encoding="latin1").writelines(lines)


# --------------------------------------------------------------------------- copy
def find_fighter(game, key):
    fs = fighters.scan(game)
    for f in fs:
        if str(f.id) == str(key) or f.name.lower() == str(key).lower() or (f.mod and f.mod.lower() == str(key).lower()):
            return f
    raise EditorError("no fighter %s" % key)


def valid_mod_id(s):
    return bool(s) and all(c.isalnum() or c in "_-" for c in s) and len(s) <= 40


def copy_fighter(game, f, mod_id, name, log=print):
    """make mods/<mod_id> = a new fighter <name> that is a copy of Fighter f"""
    if not valid_mod_id(mod_id):
        raise EditorError("mod id may only use letters, digits, - and _ (max 40)")
    mdir = fighters.mod_path(game, mod_id)
    if os.path.exists(mdir):
        raise EditorError("mods/%s already exists" % mod_id)
    if len(f.sections) > LIMIT_SECTIONS:
        raise EditorError("%s has %d sections (limit %d)" % (f.name, len(f.sections), LIMIT_SECTIONS))
    stem = mod_id.lower()
    art = os.path.join(mdir, "files", "art")
    os.makedirs(art)
    shutil.copyfile(f.main, os.path.join(art, stem + ".ssf"))
    if f.alt:
        shutil.copyfile(f.alt, os.path.join(art, stem + "_alt.ssf"))
    r = Roster(os.path.join(mdir, "roster.ini"))
    r.head = ["; made by the MKD character editor: a copy of %s (%s)" % (f.name, f.source)]
    r.lines = [("name", name.upper()), ("base", str(f.base)), ("file", "art/%s.ssf" % stem)]
    if f.alt:
        r.lines.append(("alt_file", "art/%s_alt.ssf" % stem))
    r.lines.append(("module", f.module))
    r.lines.append(("pack", fighters.pack_str(f.sections)))
    if f.alt:
        r.lines.append(("alt_pack", fighters.pack_str(f.alt_sections or f.sections)))
    extra = [(k, v) for k, v in f.roster]
    if f.id is not None and f.id < 30:
        orig = os.path.join(game, "orig", "mkd")
        xbe = xbe_tables.Xbe(fighters.find_ci(orig, "default.xbe"))
        g = stock_grid(xbe).get(f.id)
        if g:
            extra += [("portrait", g["portrait"]), ("body", g["body"])]
            if g["styles"]:
                extra.append(("styles", ", ".join(g["styles"])))
        for e in stock_specials().get(str(f.id), []):
            extra.append((stock_kind(e), special_line(e)))
    have = {k for k, _ in r.lines}
    for k, v in extra:
        if k in ("portrait", "body", "styles", "voice", "win", "voice_base", "alt_body") and k in have:
            continue
        r.lines.append((k, v))
        have.add(k)
    if "spear" not in have:
        # Scorpion / Shujinko / Monster: the game places the spear by fighter id, so the copy's own spear needs the
        # roster line (modprops.inc.c) to keep working under its new id
        try:
            import add_spear
            sp = add_spear.own_spear(os.path.join(art, stem + ".ssf"))
        except Exception:
            sp = None
        if sp:
            r.lines.insert(3, ("spear", "%d %d %s" % (sp[0], sp[1], " ".join(map(str, sp[2])))))
            log("the copy keeps Scorpion's spear (roster spear line)")
    r.save()
    if f.id is not None and f.id < 30 and "alt_body" not in have:
        # the game's own alternate-costume picture sits in pselect.ssf; a new fighter needs a file of its own
        try:
            import pictures
            im = pictures.current(game, f).get("alt")
            if im is not None:
                pdir = os.path.join(mdir, "pictures")
                os.makedirs(pdir, exist_ok=True)
                im.save(os.path.join(pdir, "alt.png"))
                pictures.Pictures(game, mod_id).write_alt(log=lambda *a: None)
        except Exception as e:
            log("note: alternate-costume picture not copied (%s)" % e)
    reqs = list(dict.fromkeys(f.requires))
    write_mod_ini(os.path.join(mdir, "mod.ini"), "%s (copy of %s)" % (name.title(), f.name), reqs,
                  "New fighter %s made with the MKD character editor from %s." % (name.upper(), f.name))
    json.dump({"copied_from": {"name": f.name, "id": f.id, "base": f.base, "mod": f.mod, "requires": reqs}},
              open(os.path.join(mdir, "editor.json"), "w"), indent=1)
    log("made mods/%s (%s, base %d, %d sections%s)" % (mod_id, name.upper(), f.base, len(f.sections),
                                                        ", needs " + ", ".join(reqs) if reqs else ""))
    return mdir


# --------------------------------------------------------------------------- an editor mod
class EditMod:
    def __init__(self, game, mod_id):
        self.game, self.id = game, mod_id
        self.dir = fighters.mod_path(game, mod_id)
        self.roster = Roster(os.path.join(self.dir, "roster.ini"))
        if not self.roster.get("file"):
            raise EditorError("mods/%s has no fighter of its own" % mod_id)
        files = os.path.join(self.dir, "files")
        self.main = fighters.find_ci(files, self.roster.get("file"))
        self.alt = fighters.find_ci(files, self.roster.get("alt_file")) if self.roster.get("alt_file") else None
        self.sections = fighters.parse_pack(self.roster.get("pack", ""))
        self.alt_sections = fighters.parse_pack(self.roster.get("alt_pack", "")) or list(self.sections)
        self.module = self.roster.get("module", "")
        self.info = json.load(open(os.path.join(self.dir, "editor.json"))) if os.path.exists(os.path.join(self.dir, "editor.json")) else {}

    def requires(self):
        return fighters.mod_requires(self.game, self.id)

    def set_requires(self, reqs):
        set_mod_requires(self.dir, reqs)

    # ---------------------------------------------------------------- reading
    def moves(self):
        return read_moves(self.main, self.sections, self.module, self.roster.lines)

    def is_sidekick(self):
        """two characters in one fighter (roster `sidekick =`, made by tools/editor/sidekick.py)"""
        return any(k == "sidekick" and v.strip() not in ("", "0") for k, v in self.roster.lines)

    # ---------------------------------------------------------------- specials / fatalities
    def add_spear(self, button="x", dirs=("back", "forward"), window=None, name="SPEAR", log=print):
        """Scorpion's spear (tools/editor/add_spear.py: young Shujinko's spear from the disc + the roster
        `spear =` line the game needs) + its move-list line. Picking any fighter's *_throw_spear in
        add_move comes here."""
        import add_spear
        if any(k == "spear" for k, v in self.roster.lines):
            raise EditorError("this fighter already has Scorpion's spear")
        try:
            r = add_spear.install(self.game, self.id, button, ",".join(dirs), log, window=window)
        except SystemExit as e:
            raise EditorError(str(e))
        self.__init__(self.game, self.id)
        if r:
            self.set_specials([e for e in self.moves()["specials"]], {r["func"]: (name or "SPEAR")})
        return r

    def set_specials(self, entries, names=None):
        """entries: [{kind, button, func, dirs, window?, id?, extra?}] replaces every special/air/fatality line.
        The pause menu's move list follows: a special whose input changed gets the new input in its move-list
        line (found by the old input), names = {func #: new move-list name} renames lines / adds missing ones."""
        try:
            old = [e for e in self.moves()["specials"] if e["kind"] in ("special", "air")]
        except Exception:
            old = []
        keep = [(k, v) for k, v in self.roster.lines if k not in MOVE_KINDS + PARTNER_KINDS]
        for e in entries:
            keep.append((("partner_" if e.get("partner") else "") + e["kind"], format_special(e, e["kind"])))
        self.roster.lines = keep
        self.roster.save()
        self._sync_movelist(old, [e for e in entries if e["kind"] in ("special", "air")], names or {})

    def _sync_movelist(self, old, new, names):
        norm = lambda t: t.replace(",", "").replace(" ", "").upper()
        was = {}
        for e in old:                   # func # -> old input (only when one line uses that function)
            was.setdefault(e["func"], []).append(input_glyphs(e))
        jobs = []                       # (old input or None, new input, name or None)
        for e in new:
            g = input_glyphs(e)
            o = was.get(e["func"])
            o = o[0] if o and len(o) == 1 else None
            nm = (names.get(e["func"]) or "").strip().upper()[:30] or None
            if (o and norm(o) != norm(g)) or nm:
                jobs.append((o, g, nm))
        if not jobs:
            return
        for path, secs in ((self.main, self.sections), (self.alt, self.alt_sections)):
            if not path:
                continue
            d = open(path, "rb").read()
            mk, m = main_module(d, secs, self.module)
            mpi, ml = movelist(m)
            if not mpi:
                continue
            ml = list(ml)
            changed = False
            for o, g, nm in jobs:
                hit = next((i for i, (c, n, inp) in enumerate(ml) if c >= 3 and o and norm(inp) == norm(o)), None)
                if hit is None and nm:
                    hit = next((i for i, (c, n, inp) in enumerate(ml) if c >= 3 and norm(inp) == norm(g)), None)
                if hit is not None:
                    c, n, inp = ml[hit]
                    if inp != g or (nm and nm != n):
                        ml[hit] = (c, nm or n, g)
                        changed = True
                elif nm:
                    ml.append((3, nm, g))
                    changed = True
            if changed:
                set_movelist(m, mpi, ml)
                open(path, "wb").write(mkd_model.rebuild_ssf(d, {mk: m.build()}))

    def _edit_movelist(self, fn):
        """apply fn(list of (category, name, input)) -> new list or None to both costumes' move lists"""
        for path, secs in ((self.main, self.sections), (self.alt, self.alt_sections)):
            if not path:
                continue
            d = open(path, "rb").read()
            mk, m = main_module(d, secs, self.module)
            mpi, ml = movelist(m)
            if not mpi:
                continue
            new = fn(list(ml))
            if new is not None and new != list(ml):
                set_movelist(m, mpi, new)
                open(path, "wb").write(mkd_model.rebuild_ssf(d, {mk: m.build()}))

    def throw_name(self):
        """the move-list name of the throw (the special-move line with input L), or None"""
        try:
            d = open(self.main, "rb").read()
            mk, m = main_module(d, self.sections, self.module)
            return next((n for c, n, i in movelist(m)[1] if c >= 3 and i.strip().upper() == "L"), None)
        except Exception:
            return None

    def set_throw_name(self, name):
        """name the throw in the pause-menu move list (first special-move line, input L, as the stock fighters);
        empty = no line"""
        name = (name or "").strip().upper()[:30]

        def fn(ml):
            ml = [e for e in ml if not (e[0] >= 3 and e[2].strip().upper() == "L")]
            if name:
                i = next((k for k, e in enumerate(ml) if e[0] >= 3), len(ml))
                ml.insert(i, (3, name, "L"))
            return ml
        self._edit_movelist(fn)

    def drop_movelist_line(self, name):
        """take a special-move line off the move list by its name"""
        if name:
            self._edit_movelist(lambda ml: [e for e in ml if not (e[0] >= 3 and e[1].upper() == name.upper())])

    # ---------------------------------------------------------------- transplants
    def add_move(self, donor, func_name, kind="special", button="x", dirs=(), window=None, slot=1,
                 name=None, log=print, partner=False):
        """copy donor Fighter's script function func_name (+ helpers, anims, effects, reaction
        functions) into both costumes and give it a button; kind special|fatality (slot 1/2)|harakiri
        (record 3 of the fatality table; started by the loser while dizzy)|throw (becomes the fighter's
        throw on the Black button: player data field 79)"""
        if kind == "special" and is_spear_move(donor, func_name):
            r = self.add_spear(button, dirs, window, name, log)
            log("special %s from %s -> Scorpion's spear set up%s" % (func_name, donor.name,
                ", function #%d" % r["func"] if r else " (the fighter's own spear)"))
            return dict(r or {}, extra=[], reaction=[], warnings=[])
        st, note = move_status(donor, {"func_name": func_name})
        if st == "blocked":
            raise EditorError("%s can't be given to another fighter: %s" % (func_name, note))
        if donor.main and os.path.abspath(donor.main) in (os.path.abspath(self.main), os.path.abspath(self.alt or "")):
            raise EditorError("that move is already this fighter's own")
        rows = free_reaction_rows(self.game)
        spec = [("func", func_name), ("also", "auto"), ("anim", "auto"), ("particles", "auto"),
                ("textures", "auto"), ("remap_procs", "yes"), ("donor_pack", fighters.pack_str(donor.sections)),
                ("rx_rows", ", ".join("0x%x" % r for r in rows)),
                ("xbe", fighters.find_ci(os.path.join(self.game, "orig", "mkd"), "default.xbe"))]
        for k, v in donor.roster:
            if k == "reaction":
                spec.append(("reaction", v))
        try:
            props = sorted({p for op in move_host_ops(donor, func_name) for p in HOST_OP_PROPS.get(op, [])})
        except Exception:
            props = []
        if props:
            spec.append(("host_props", ", ".join(props)))
        if partner and kind in ("fatality", "harakiri") and not self.is_sidekick():
            raise EditorError("this fighter has no second character")
        rec = 3 if partner and kind in ("fatality", "harakiri") else 0   # records 4-6 = the second character's
        if kind == "fatality":
            spec.append(("fatality", str(slot + rec)))
        elif kind == "harakiri":
            spec.append(("fatality", str(3 + rec)))
        done, results = [], []
        try:
            for path, attr in ((self.main, "sections"), (self.alt, "alt_sections")):
                if not path:
                    continue
                tmp = path + ".new"
                res = _run_add_special(path, donor.main, spec, tmp, log)
                secs = list(getattr(self, attr)) + fighters.parse_pack(", ".join(res["extra"]))
                if len(secs) > LIMIT_SECTIONS:
                    raise EditorError("no room: the move needs %d more sections, the pack would have %d (limit %d)"
                                      % (len(res["extra"]), len(secs), LIMIT_SECTIONS))
                mb = module_bytes(open(tmp, "rb").read(), secs)
                if mb > MODULE_BUDGET:
                    raise EditorError("script modules would be 0x%x bytes, over the safe limit 0x%x"
                                      % (mb, MODULE_BUDGET))
                done.append((path, tmp, attr, secs))
                results.append(res)
                for w in res["warnings"]:
                    log("%s: %s" % (os.path.basename(path), w))
            if len({r["func"] for r in results}) > 1:
                raise EditorError("the two costumes gave different function numbers %s"
                                  % [r["func"] for r in results])
        except Exception:
            for _, tmp, _, _ in done:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            if os.path.exists(self.main + ".new"):
                os.unlink(self.main + ".new")
            if self.alt and os.path.exists(self.alt + ".new"):
                os.unlink(self.alt + ".new")
            raise
        res = results[0]
        e = {"button": button, "dirs": list(dirs), "window": window, "id": None, "extra": []}
        for path, tmp, attr, secs in done:
            if kind == "throw":                      # the throw button starts player data field 79
                nd = set_throw_field(open(tmp, "rb").read(), secs, self.module, res["func"])
                open(tmp, "wb").write(nd)
            if kind in ("special", "air") and name:  # pause-menu move list: category 3 = specials
                d = open(tmp, "rb").read()
                mk, m = main_module(d, secs, self.module)
                mpi, ml = movelist(m)
                if mpi:
                    set_movelist(m, mpi, ml + [(3, name.upper()[:30], input_glyphs(e))])
                    open(tmp, "wb").write(mkd_model.rebuild_ssf(d, {mk: m.build()}))
            os.replace(tmp, path)
            setattr(self, attr, secs)
        self.roster.set("pack", fighters.pack_str(self.sections))
        if self.alt:
            self.roster.set("alt_pack", fighters.pack_str(self.alt_sections))
        lines = self.roster.lines
        for rx in res["reaction"]:
            lines.append(("reaction", rx))
        key = ("partner_" if partner else "") + kind
        if kind == "fatality":
            e["window"] = window or 50
            lines[:] = [(k, v) for k, v in lines if not (k == key and parse_special(v)["func"] == slot)]
            e["func"] = slot
        elif kind == "harakiri":
            lines[:] = [(k, v) for k, v in lines if k != key]
            e["func"] = 3
        else:
            e["func"] = res["func"]
        if kind != "throw":                          # a throw needs no roster line (Black always starts field 79)
            lines.append((key, format_special(e, kind)))
        self.roster.save()
        reqs = self.requires() + [m for m in donor.requires if m not in self.requires()]
        self.set_requires(reqs)
        log("%s %s from %s -> function #%d%s%s" % (kind, func_name, donor.name, res["func"],
                                                  ", sections " + ", ".join(res["extra"]) if res["extra"] else "",
                                                  ", reactions " + "; ".join(res["reaction"]) if res["reaction"] else ""))
        return res

    # ---------------------------------------------------------------- styles
    def replace_style(self, slot, donor, donor_slot, log=print):
        """style slot 1-3 <- the donor Fighter's style donor_slot (module + label + anims sections)"""
        dd = open(donor.main, "rb").read()
        dk, dm = main_module(dd, donor.sections, donor.module)
        dstyle = styles_of(dm)[donor_slot - 1]
        didx = style_files(dd, donor.sections, dstyle)
        dsec = ces.top_chunks(dd)
        dn = struct.unpack_from("<I", dd, 0x10)[0]
        kinds = [struct.unpack_from("<4I", dd, 0x20 + 16 * i)[3] for i in range(dn)]
        new = [(donor.sections[i], kinds[i], dsec[i][1]) for i in didx]
        _, dml = movelist(dm)
        ml = [(n, i) for c, n, i in dml if c == donor_slot - 1]
        name = donor_style_name(donor, donor_slot) or dstyle.replace(".mko", "").upper()
        if not (donor.main and os.path.abspath(donor.main) == os.path.abspath(self.main)):
            new = self._style_reactions(donor, new, log)
        self.install_style(slot, new, name, ml, donor.requires, log)

    def _style_reactions(self, donor, new, log=print, funcs=None):
        """Throws in a style often send the opponent into a reaction row that runs a function of the
        ATTACKER's main module (kind 3: the game's own rows, or a mod's `reaction =` lines; e.g. Meat's
        back breaker / shoulder toss -> r_thrown_wrestling1/2 = his functions #31 / #35). In another fighter
        that number is some other function, so the throw never finishes. Those victim scripts are copied
        into this fighter's main module (both costumes), get reaction rows of their own, and the copied
        style module is pointed at the new rows. -> new with the patched module section."""
        self.rx_victims = []
        sys.path.insert(0, os.path.join(HERE, "..", "mkda"))
        import add_special
        import mko_write
        xbe = fighters.find_ci(os.path.join(self.game, "orig", "mkd"), "default.xbe")
        rx_donor = {}
        if xbe and os.path.exists(xbe):
            rx_donor = {r: row for r, row in add_special.xbe_rx_rows(xbe).items() if row[0] == 3}
        for k, v in donor.roster:
            if k == "reaction" and len(v.split()) >= 5:
                r, fn_, h, c, fl = [int(x, 0) for x in v.split()[:5]]
                rx_donor[r] = (3, fn_, h, c, fl)
        (nm_t, kind, sec), rest = new[0], new[1:]
        sm = mko_write.Module(sec)
        hits = {}
        n = len(sm.code) // 4
        for fno, f in enumerate(sm.funcs, 1):
            if funcs is not None and fno not in funcs:
                continue
            w = f[1]
            while w < n:
                nat = struct.unpack_from("<I", sm.code, 4 * w)[0]
                if nat == 0:
                    break
                argc = struct.unpack_from("<I", sm.code, 4 * w + 4)[0] & 0xFFFF
                for ai in range(argc):
                    a = struct.unpack_from("<I", sm.code, 4 * (w + 2 + ai))[0]
                    if (nat, ai) in add_special.RX_ARGS and a in rx_donor:
                        hits.setdefault(a, set()).add(w + 2 + ai)
                w += 2 + argc
        if not hits:
            return new
        dd = open(donor.main, "rb").read()
        dm = main_module(dd, donor.sections, donor.module)[1]
        rows = free_reaction_rows(self.game, n=len(hits))
        if len(rows) < len(hits):
            raise EditorError("no free reaction rows left for the style's throws")
        lines = self.roster.lines
        row_map = {}
        self.rx_victims = []                     # our function #s of the victim scripts (style_maker uses them)
        own_m = main_module(open(self.main, "rb").read(), self.sections, self.module)[1]
        for r in sorted(hits):
            fname = dm.name(dm.funcs[rx_donor[r][1] - 1][0])
            have = own_m.func_index(fname)          # copied before (another style with the same throw)
            if have:
                _, _, h, c, fl = rx_donor[r]
                old = next((int(v.split()[0], 0) for k, v in lines if k == "reaction" and len(v.split()) >= 5
                            and [int(x, 0) for x in v.split()[1:5]] == [have, h, c, fl]), None)
                if old is not None:
                    row_map[r] = old
                    self.rx_victims.append(have)
                    rows.append(rows.pop(0))         # keep the free row for later
                    log("style throw reaction 0x%x (%s) -> row 0x%x (already there)" % (r, fname, old))
                    continue
            spec = [("func", fname), ("also", "auto"), ("anim", "auto"), ("particles", "auto"),
                    ("textures", "auto"), ("remap_procs", "yes"), ("donor_pack", fighters.pack_str(donor.sections)),
                    ("rx_rows", ", ".join("0x%x" % x for x in free_reaction_rows(self.game, 8) if x not in rows)),
                    ("xbe", xbe)]
            for k, v in donor.roster:
                if k == "reaction":
                    spec.append(("reaction", v))
            done = []
            for path, attr in ((self.main, "sections"), (self.alt, "alt_sections")):
                if not path:
                    continue
                res = _run_add_special(path, donor.main, spec, path + ".new", log)
                done.append((path, attr, res))
            if len({d_[2]["func"] for d_ in done}) > 1:
                for path, _, _ in done:
                    os.unlink(path + ".new")
                raise EditorError("the two costumes gave different function numbers for %s" % fname)
            for path, attr, res in done:
                os.replace(path + ".new", path)
                setattr(self, attr, list(getattr(self, attr)) + fighters.parse_pack(", ".join(res["extra"])))
            res = done[0][2]
            for rx in res["reaction"]:
                lines.append(("reaction", rx))
            nr = rows.pop(0)
            _, _, h, c, fl = rx_donor[r]
            lines.append(("reaction", "0x%x %d %d %d 0x%x    ; %s (style throw)" % (nr, res["func"], h, c, fl, fname)))
            self.roster.save()
            row_map[r] = nr
            self.rx_victims.append(res["func"])
            log("style throw reaction 0x%x (%s) -> row 0x%x, function #%d" % (r, fname, nr, res["func"]))
        for r, offs in hits.items():
            for o in offs:
                struct.pack_into("<I", sm.code, 4 * o, row_map[r])
        self.roster.set("pack", fighters.pack_str(self.sections))
        if self.alt:
            self.roster.set("alt_pack", fighters.pack_str(self.alt_sections))
        self.roster.save()
        return [(nm_t, kind, bytes(sm.build()))] + list(rest)

    def install_style(self, slot, new, display, ml, requires=(), log=print):
        """style slot 1-3 <- new = [((module name, 3), kind, bytes), ((label .sec, 1), kind, bytes),
        ((anims .sec, 2), kind, bytes)]; ml = [(move name, input)] for the move list"""
        dstyle = new[0][0][0]
        have_n = sum(1 for x in self.style_names() if x)
        if slot > have_n + 1:
            raise EditorError("fill style slot %d first" % (have_n + 1))
        for path, secs_attr in ((self.main, "sections"), (self.alt, "alt_sections")):
            if not path:
                continue
            secs = getattr(self, secs_attr)
            d = open(path, "rb").read()
            mk, m = main_module(d, secs, self.module)
            cur = styles_of(m)
            old = cur[slot - 1]
            have = section_index(secs, dstyle)
            repl = {}
            if have is not None and old.lower() == dstyle.lower():    # same name (an edited own style)
                oidx = style_files(d, secs, old)
                for i, (nm_t, kind, data) in zip(oidx, new):
                    repl[i] = data
                    secs[i] = nm_t
                log("%s: slot %d %s updated" % (os.path.basename(path), slot, dstyle))
            elif have is not None:                       # already in the pack (e.g. the same style twice)
                log("%s: %s is already in the pack, slot %d now points at it" % (os.path.basename(path), dstyle, slot))
            else:
                try:
                    oidx = style_files(d, secs, old)
                except EditorError:
                    oidx = None
                others = [s for k, s in enumerate(cur) if k != slot - 1]
                if oidx and old not in others:          # overwrite the old style's three sections
                    for i, (nm_t, kind, data) in zip(oidx, new):
                        repl[i] = data
                        secs[i] = nm_t
                    log("%s: slot %d %s -> %s (sections %s replaced)" % (os.path.basename(path), slot, old, dstyle, oidx))
                else:                                   # shared with another slot: append
                    if len(secs) + 3 > LIMIT_SECTIONS:
                        raise EditorError("no room: %d sections + 3 is over the limit of %d" % (len(secs), LIMIT_SECTIONS))
                    d = mkd_model.append_sections(d, [(kind, data) for _, kind, data in new])
                    secs += [nm_t for nm_t, _, _ in new]
                    log("%s: slot %d %s -> %s (3 sections appended)" % (os.path.basename(path), slot, old, dstyle))
            pi, w, nf = proc_words(m, "_styles")
            w[slot - 1] = add_string(m, dstyle)
            m.set_proc_words(pi, w, len(w) // nf)
            # move list: the slot's category gets the new entries
            mpi, cur_ml = movelist(m)
            if mpi:
                cur_ml = [e for e in cur_ml if e[0] != slot - 1] + [(slot - 1, n, i) for n, i in ml]
                cur_ml.sort(key=lambda e: e[0])
                set_movelist(m, mpi, cur_ml)
            repl[mk] = m.build()
            open(path, "wb").write(mkd_model.rebuild_ssf(d, repl))
        self.roster.set("pack", fighters.pack_str(self.sections))
        if self.alt:
            self.roster.set("alt_pack", fighters.pack_str(self.alt_sections))
        names = [s.strip() for s in (self.roster.get("styles") or ",,").split(",")]
        names += [""] * (3 - len(names))
        names[slot - 1] = display
        self.roster.set("styles", ", ".join(names[:3]))
        self.roster.save()
        reqs = self.requires() + [r for r in requires if r not in self.requires()]
        self.set_requires(reqs)

    def style_names(self):
        """the three style module names ("" = empty slot)"""
        d = open(self.main, "rb").read()
        return styles_of(main_module(d, self.sections, self.module)[1])

    def remove_style(self, slot, log=print):
        """take a style away, in both costumes. The ones after it move up, so the filled slots come first
        (the game skips empty slots when the player changes style). The LAST style can't go: stance,
        walking and hit reactions live in it. It loses its attacks, its name and its HUD label instead."""
        cur = self.style_names()
        order = [k for k in range(3) if cur[k] and k != slot - 1]     # old slots (0-2) that stay
        if not cur[slot - 1]:
            raise EditorError("style slot %d is empty already" % slot)
        out = []
        weapon = False
        for path, attr in ((self.main, "sections"), (self.alt, "alt_sections")):
            if not path:
                continue
            secs = list(getattr(self, attr))
            d = open(path, "rb").read()
            mk, m = main_module(d, secs, self.module)
            names = styles_of(m)
            weapon |= any(proc_words(module_at(d, section_index(secs, names[slot - 1])), "_data")[1][1:3])
            gone, repl = [], {}
            if order:
                pi, w, nf = proc_words(m, "_styles")
                w[:3] = ([w[k] for k in order] + [0, 0, 0])[:3]
                m.set_proc_words(pi, w, len(w) // nf)
                moved = {k: i for i, k in enumerate(order)}
                if names[slot - 1] not in [names[k] for k in order]:
                    gone = self._unused_sections(d, secs, names[slot - 1], [names[k] for k in order], mk)
            else:
                moved = {}
                oidx = style_files(d, secs, names[slot - 1])
                repl[oidx[0]], repl[oidx[1]] = strip_style(d, oidx)
            mpi, ml = movelist(m)
            if mpi:
                ml = [(moved.get(c, c), n, i) for c, n, i in ml if c >= 3 or c in moved]
                ml.sort(key=lambda e: e[0])
                set_movelist(m, mpi, ml)
            repl[mk] = m.build()
            new = mkd_model.rebuild_ssf(d, repl)
            if gone:
                new = mkd_model.drop_sections(new, gone)
                secs = [s for i, s in enumerate(secs) if i not in gone]
            out.append((path, attr, new, secs))
            log("%s: style %d (%s) %s" % (os.path.basename(path), slot, names[slot - 1],
                                          "removed" if order else "has no attacks any more"))
        for path, attr, new, secs in out:
            open(path + ".new", "wb").write(new)
            os.replace(path + ".new", path)
            setattr(self, attr, secs)
        self.roster.set("pack", fighters.pack_str(self.sections))
        if self.alt:
            self.roster.set("alt_pack", fighters.pack_str(self.alt_sections))
        names = [s.strip() for s in (self.roster.get("styles") or "").split(",")] + ["", "", ""]
        self.roster.set("styles", ", ".join(names[k] or cur[k].replace(".mko", "").upper() for k in order))
        self.roster.save()
        # the recipes of styles made in the Styles tab follow their slots
        rec = self.info.get("styles", {})
        old = rec.get(str(slot))
        self.info["styles"] = {str(order.index(int(k) - 1) + 1): v for k, v in rec.items() if int(k) - 1 in order}
        if weapon:
            self.info["had_weapon"] = True               # style_maker.check_weapon: he may get one again
        json.dump(self.info, open(os.path.join(self.dir, "editor.json"), "w"), indent=1)
        if old:
            shutil.rmtree(os.path.join(self.dir, "editor_styles", old["stem"]), ignore_errors=True)

    def _unused_sections(self, d, secs, style, kept, mk):
        """the removed style's sections nothing else in the pack names (that makes room for moves)"""
        try:
            mine = style_files(d, secs, style)
        except EditorError:
            return []
        T = ces.top_chunks(d)
        used = set()
        for k in kept:
            used |= set(style_files(d, secs, k))
        mods = [bytes(T[i][1]).lower() for i, s in enumerate(secs) if s[1] == 3 and i != mine[0]]
        return [i for i in mine if i not in used and (i == mine[0] or not any(
            b"\0" + secs[i][0].lower().encode("latin1") + b"\0" in x for x in mods))]


def strip_style(d, oidx):
    """(module, label) of a style with no attacks on any button and an empty HUD label"""
    from PIL import Image
    import style_maker
    T = ces.top_chunks(d)
    sm = module_at(d, oidx[0])
    pi, w, nf = proc_words(sm, "_data")
    for i in range(25):
        w[STYLE_TABLE + 2 * i + 1] = 0
    label, w[4] = style_maker.label_section(T[oidx[1]][1], mstr(sm, w[3]), Image.new("RGBA", (256, 32), (0, 0, 0, 0)))
    sm.set_proc_words(pi, w, len(w) // nf)
    return sm.build(), label


# --------------------------------------------------------------------------- transplants
def used_reaction_rows(game):
    rows = set()
    for mid in fighters.mod_ids(game):
        p = os.path.join(fighters.mod_path(game, mid), "roster.ini")
        if os.path.exists(p):
            for ln in open(p, encoding="latin1"):
                k, _, v = ln.partition("=")
                if k.strip().lower() == "reaction" and v.split():
                    rows.add(int(v.split()[0], 0))
    return rows


def free_reaction_rows(game, n=8):
    used = used_reaction_rows(game)
    return [r for r in range(RX_FIRST, RX_LAST + 1) if r not in used][:n]


def fatality_func(f, slot):
    """donor function name of fatality 1/2 or the hara-kiri (3) (the fighter's *_fat_data_tbl)"""
    d = open(f.main, "rb").read()
    mk, m = main_module(d, f.sections, f.module)
    for i, p in enumerate(m.procs):
        if m.name(p[0]).endswith("_fat_data_tbl"):
            desc, nf, cnt = m.proc_desc(i + 1)
            if slot > cnt:
                return None
            fn = struct.unpack_from("<I", m.data, 4 * (p[2] + (slot - 1) * nf + 1))[0]
            return m.name(m.funcs[fn - 1][0]) if fn else None
    return None


def module_bytes(d, sections):
    return sum(len(c[1]) for (n, t), c in zip(sections, ces.top_chunks(d)) if t == 3)


THROW_FIELD = 79          # *_player_data field 79 = the throw (the Black button; started by the game for any fighter)


def throw_func(f, path=None):
    """name of Fighter f's throw (player data field 79), or None"""
    d = open(path or f.main, "rb").read()
    mk, m = main_module(d, f.sections, f.module)
    pi, words, nf = proc_words(m, "_player_data")
    v = words[THROW_FIELD] if pi and len(words) > THROW_FIELD else 0
    return m.name(m.funcs[v - 1][0]) if 0 < v <= len(m.funcs) else None


def set_throw_field(d, sections, module, func):
    """pack bytes with the main module's player data field 79 = function #func"""
    mk, m = main_module(d, sections, module)
    for i, p in enumerate(m.procs):
        if m.name(p[0]).endswith("_player_data"):
            struct.pack_into("<I", m.data, 4 * (p[2] + THROW_FIELD), func)
            return mkd_model.rebuild_ssf(d, {mk: m.build()})
    raise EditorError("the fighter has no player data")


def transplant_moves(game, f):
    """[{kind, func_name, name, button, dirs, window, slot?}] moves another fighter can give"""
    mv = fighter_moves(game, f)
    out = []
    try:
        tf = throw_func(f) if f.main else None
    except Exception:
        tf = None
    if tf:
        out.append({"kind": "throw", "func_name": tf, "name": "THROW", "button": "black", "dirs": [], "window": None})
    for e in mv["specials"]:
        if e["kind"] in ("fatality", "harakiri"):
            fn = fatality_func(f, 3 if e["kind"] == "harakiri" else e["func"])
            if not fn:
                continue
            out.append(dict(e, func_name=fn, slot=3 if e["kind"] == "harakiri" else e["func"]))
        elif e.get("func_name") not in (None, "?"):
            out.append(e)
    return out

# natives whose game code is tied to particular fighters (scan of the native table: code that compares
# fighter +0x1AC, tools/headless/scripts/natid.py) and natives proven to crash in a transplant
BLOCKED_NATIVES = {1138: "Scorpion's spear (the game's code only gives it to Scorpion-type fighters)",
                   1492: "Scorpion's spear", 1494: "Scorpion's spear", 678: "Scorpion's spear"}
ID_NATIVES = {49, 52, 232, 236, 297, 542, 680, 700, 703, 719, 725, 732, 789, 1116, 1151, 1371, 1428,
              1438, 1439, 1440, 1488, 1489, 1697}


# sh_ items host code loads by name for native 52 ops (src/recomp): a transplant of a move that uses the op
# copies them too (add_special host_props). Jax's machine gun 0x70-0x75: the gun, rings and sprites.
HOST_OP_PROPS = {op: ["WEAPON2", "DA_JAXBLAST", "DA_JAXBLASTTAIL", "MUZZLEFLASH", "BULLETSHELL"]
                 for op in range(0x70, 0x76)}


def move_host_ops(f, func_name):
    """native 52 ops (arg 0) used by a fighter's function and the functions it starts"""
    sys.path.insert(0, os.path.join(HERE, "..", "mkda"))
    import add_special
    d = open(f.main, "rb").read()
    mk, m = main_module(d, f.sections, f.module)
    todo, seen, ops = [func_name], set(), set()
    while todo:
        fi = m.func_index(todo.pop())
        if not fi or fi in seen:
            continue
        seen.add(fi)
        words = mko_write.function_words(m, fi)
        w = 0
        while w < len(words) and words[w]:
            nat, argc = words[w], words[w + 1] & 0xFFFF
            if nat == 52 and argc:
                ops.add(words[w + 2])
            for ai in range(argc):
                if add_special.ARG_KINDS.get((nat, ai)) == "func" and 0 < words[w + 2 + ai] <= len(m.funcs):
                    todo.append(m.name(m.funcs[words[w + 2 + ai] - 1][0]))
            w += 2 + argc
    return ops


def move_natives(f, func_name):
    """natives used by a fighter's function and the functions it starts"""
    sys.path.insert(0, os.path.join(HERE, "..", "mkda"))
    import add_special
    d = open(f.main, "rb").read()
    mk, m = main_module(d, f.sections, f.module)
    todo, seen, nats = [func_name], set(), set()
    while todo:
        fi = m.func_index(todo.pop())
        if not fi or fi in seen:
            continue
        seen.add(fi)
        words = mko_write.function_words(m, fi)
        w = 0
        while w < len(words) and words[w]:
            nat, argc = words[w], words[w + 1] & 0xFFFF
            nats.add(nat)
            for ai in range(argc):
                if add_special.ARG_KINDS.get((nat, ai)) == "func" and 0 < words[w + 2 + ai] <= len(m.funcs):
                    todo.append(m.name(m.funcs[words[w + 2 + ai] - 1][0]))
            w += 2 + argc
    return nats


_SURVEY = None


def is_spear_move(f, func_name):
    """Scorpion's / Shujinko's / Monster's spear throw (native 1138): add_move builds it with add_spear"""
    try:
        nats = move_natives(f, func_name)
    except Exception:
        return func_name.endswith("_throw_spear")
    return 1138 in nats and not ({n for n in nats if n in BLOCKED_NATIVES} - {1138})


SPEAR_NOTE = "Scorpion's spear: set up from young Shujinko's spear (needs 9 free animation slots)"


def move_status(f, e):
    """("ok" | "blocked" | "warn" | "untested", note) for a donor move (transplant_moves entry)"""
    global _SURVEY
    if _SURVEY is None:
        p = os.path.join(HERE, "data", "transplant_check.json")
        _SURVEY = json.load(open(p)) if os.path.exists(p) else {}
    r = _SURVEY.get("%s/%s" % (f.name, e["func_name"]))
    if r:
        return r["status"], r.get("note", "")
    try:
        nats = move_natives(f, e["func_name"])
    except Exception:
        return "untested", ""
    bad = sorted(n for n in nats if n in BLOCKED_NATIVES)
    if bad == [1138]:
        return "ok", SPEAR_NOTE
    if bad:
        return "blocked", BLOCKED_NATIVES[bad[0]]
    if nats & ID_NATIVES:
        return "warn", "uses game code tied to particular fighters; it may not work fully"
    return "untested", ""



def _run_add_special(fighter, donor, spec, out, log):
    # in-process (a frozen .exe / AppImage has no separate python to start); output parsed as text
    import contextlib
    import io
    import tempfile
    sys.path.insert(0, os.path.join(HERE, "..", "mkda"))
    import add_special
    import add_style
    xbe = dict(spec).get("xbe")
    if xbe:
        add_style.XBE = xbe            # the game's XBE, not the repo's (pack tables, shared fatalities)
    with tempfile.NamedTemporaryFile("w", suffix=".ini", delete=False) as t:
        t.write("[special]\n" + "".join("%s = %s\n" % kv for kv in spec))
    buf, argv = io.StringIO(), sys.argv
    try:
        sys.argv = ["add_special.py", fighter, donor, t.name, out]
        with contextlib.redirect_stdout(buf):
            add_special.main()
    except SystemExit as e:
        if e.code not in (None, 0):
            raise EditorError("transplant failed: %s" % e.code)
    except Exception as e:
        raise EditorError("transplant failed: %s: %s" % (type(e).__name__, e))
    finally:
        sys.argv = argv
        os.unlink(t.name)

    class R:
        stdout = buf.getvalue()
    r = R()
    res = {"func": None, "extra": [], "reaction": [], "warnings": []}
    for ln in r.stdout.splitlines():
        if ln.startswith("roster.ini: special = "):
            res["func"] = int(ln.split()[4])
        elif ln.startswith("roster.ini: add `"):
            res["extra"] = [x.strip() for x in ln.split("`")[1].split(",") if x.strip()]
        elif ln.startswith("roster.ini: reaction = "):
            res["reaction"].append(ln.split("=", 1)[1].strip())
        elif "WARNING" in ln:
            res["warnings"].append(ln.strip())
    return res



def read_moves(main, sections, module, roster_lines):
    """{styles, specials, movelist, functions} of a fighter pack + its roster lines"""
    d = open(main, "rb").read()
    mk, m = main_module(d, sections, module)
    funcs = [m.name(f[0]) for f in m.funcs]
    _, ml = movelist(m)
    names = []
    for k, v in roster_lines:
        if k == "styles":
            names = [x.strip() for x in v.split(",")]
    st = []
    for k, s in enumerate(styles_of(m)):
        n = None                                     # attacks (None: can't tell)
        if s:
            try:
                n = style_attack_count(module_at(d, section_index(sections, s)))
            except Exception:
                pass
        st.append({"slot": k + 1, "module": s, "attacks": n, "name": names[k] if k < len(names) and names[k] else
                   "(no attacks)" if n == 0 else s.replace(".mko", "").upper()})
    sp = []
    for i, (k, v) in enumerate(roster_lines):
        if k not in MOVE_KINDS + PARTNER_KINDS:
            continue
        e = parse_special(v)
        e["partner"] = k.startswith("partner_")
        k = k[8:] if e["partner"] else k
        e["kind"], e["line"] = k, i
        if k == "harakiri":
            e["func_name"] = "?"
        elif k != "fatality":
            e["func_name"] = funcs[e["func"] - 1] if 0 < e["func"] <= len(funcs) else "?"
        e["name"] = guess_name(e, ml)
        sp.append(e)
    return {"styles": st, "specials": sp, "movelist": ml, "functions": funcs}


def fighter_moves(game, f):
    """read_moves for a catalogue Fighter (built-in fighters 0-29: their stock button tables)"""
    lines = list(f.roster)
    if f.id is not None and f.id < 30:
        xbe = xbe_tables.Xbe(fighters.find_ci(os.path.join(game, "orig", "mkd"), "default.xbe"))
        g = stock_grid(xbe).get(f.id)
        if g and g["styles"] and not any(k == "styles" for k, _ in lines):
            lines.append(("styles", ", ".join(g["styles"])))
        for e in stock_specials().get(str(f.id), []):
            lines.append((stock_kind(e), special_line(e)))
    return read_moves(f.main, f.sections, f.module, lines)


def donor_style_name(f, slot):
    for k, v in f.roster:
        if k == "styles":
            n = [s.strip() for s in v.split(",")]
            return n[slot - 1] if slot <= len(n) else None
    return None


# --------------------------------------------------------------------------- special lines
def parse_special(v):
    w = v.split()
    hk = len(w) < 2 or w[1].lower() in DIRS            # hara-kiri lines have no function number
    e = {"button": w[0].lower(), "func": 3 if hk else int(w[1], 0), "dirs": [], "window": None, "id": None, "extra": []}
    for x in w[1 if hk else 2:]:
        if x in DIRS:
            e["dirs"].append(x)
        elif x.startswith("window="):
            e["window"] = int(x[7:], 0)
        elif x.startswith("id="):
            e["id"] = int(x[3:], 0)
        else:
            e["extra"].append(x)
    return e


def format_special(e, kind=None):
    if kind == "harakiri":
        v = "%s %s" % (e["button"], " ".join(e["dirs"]))
    else:
        v = "%s %d %s" % (e["button"], e["func"], " ".join(e["dirs"]))
    if e.get("window"):
        v += " window=%d" % e["window"]
    if e.get("id"):
        v += " id=0x%x" % e["id"]
    if e.get("extra"):
        v += " " + " ".join(e["extra"])
    return v


def input_glyphs(e):
    return ",".join(DIRS[d] for d in e["dirs"]) + "+" + e["button"].upper()


def guess_name(e, ml):
    """the move-list name of a special (category 3) with the same input"""
    if e["kind"] == "harakiri":
        return "HARA-KIRI"
    want = input_glyphs(e).replace(",", "")
    for c, n, i in ml:
        if c >= 3 and i.replace(",", "").replace(" ", "").upper() == want.upper():
            return n
    if e["kind"] == "fatality":
        return "FATALITY %d" % e["func"]
    if e["kind"] == "harakiri":
        return "HARA-KIRI"
    return e.get("func_name", "")


def main():
    cmd = sys.argv[1]
    if cmd == "copy":
        game, who, mid, name = sys.argv[2:6]
        copy_fighter(game, find_fighter(game, who), mid, name)
    elif cmd == "moves":
        game, mid = sys.argv[2:4]
        mv = EditMod(game, mid).moves()
        for s in mv["styles"]:
            print("style %d: %s (%s)" % (s["slot"], s["name"], s["module"]))
        for e in mv["specials"]:
            print("%-8s %-24s %s  (%s)" % (e["kind"], e["name"], format_special(e), e.get("func_name", "")))
    elif cmd == "style":
        game, mid, slot, who, dslot = sys.argv[2:7]
        EditMod(game, mid).replace_style(int(slot), find_fighter(game, who), int(dslot))
    elif cmd == "rmstyle":
        EditMod(*sys.argv[2:4]).remove_style(int(sys.argv[4]))
    elif cmd == "donormoves":
        game, who = sys.argv[2:4]
        for e in transplant_moves(game, find_fighter(game, who)):
            print("%-8s %-26s %-28s %s" % (e["kind"], e["name"], e["func_name"], format_special(e, e["kind"])))
    elif cmd == "addmove":
        # addmove <game> <mod> <donor> <func> <special|fatality> <button> <dir,dir|-> [window|slot]
        game, mid, who, fn, kind, btn, dirs = sys.argv[2:9]
        x = int(sys.argv[9], 0) if len(sys.argv) > 9 else None
        EditMod(game, mid).add_move(find_fighter(game, who), fn, kind, btn,
                                    [] if dirs == "-" else dirs.split(","),
                                    window=x if kind != "fatality" else None, slot=x or 1)
    else:
        print(__doc__)


if __name__ == "__main__":
    try:
        main()
    except EditorError as e:
        sys.exit("error: %s" % e)
