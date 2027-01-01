#!/usr/bin/env python3
"""A fighter's sounds: the announcer's name call (select screen), the "<name> wins" call and the 92
fighter voice lines (grunts, hits, screams ...), as the game finds them, and replacing them in an editor
fighter's mod.

Where the game takes each one (src/recomp roster.inc.c / recomp_host.c):
  name call   roster `voice = n` -> sound 0x7000 + n = mods/*/audio/da_names/<n>[_text].<ext>; a
              Deception fighter's square has its own sound id (select grid +4); a new fighter without
              `voice =` is silent.
  win call    roster `win = n` -> 0x7100 + n = mods/*/audio/da_wins/<n>...; else player data field 27.
  voice k     roster `voice_base = B` -> sound B + k, looked up in the [sounds] lines of every mod's
              roster.ini (`0x2345 = <bank> <event> <gain> <category>`, bank `mod:<x>` = the file
              mods/*/audio/<x>/<event>[_text].<ext>); else the voice set of player data field 25 (the
              fighter's voice bank): sound table 0x3FC428[set] + k.
  sound id    < 0x1C38: the XBE descriptor (0x3FDFF0, 28 bytes: u16 bank, u16 event, f32 gain at +16,
              u8 category at +20; bank names 0x3FC490 + 36 i + 12); else a [sounds] line.
mkd_pc decodes mod files of any format with FFmpeg (wav, ogg, mp3, flac ...), so files are copied as given.

Replacing in an editor fighter (mods/<id>): name / win calls get a free number n in da_names / da_wins;
voice lines get a block of 0x80 sound ids of their own (voice_base) with a [sounds] line per index: the
original sound for untouched ones, `mod:ed_<stem> k` for replaced ones (files in audio/ed_<stem>/).
The original line of every index is kept in editor.json, so "Reset" puts it back.

usage: audio.py list <game> <fighter>
       audio.py wav <game> <fighter> name|win|<voice index> <out.wav>
       audio.py set <game> <mod id> name|win|<voice index> <file|->
"""
import json
import os
import re
import shutil
import struct
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("mkda", "ssf", "mka", "gc"):
    sys.path.insert(0, os.path.join(HERE, "..", sub))
sys.path.insert(0, HERE)

import fighters      # noqa: E402
import mkda_audio    # noqa: E402

NVOICE = 92
DESC, NDESC = 0x003FDFF0, 0x1C38
BANKS, NBANKS = 0x003FC490, 163
VOICE_SETS = 0x003FC428
GRID = 0x003F9210
AUDIO_EXT = (".wav", ".ogg", ".mp3", ".flac", ".opus", ".m4a", ".aac", ".wma")
# a few voice indices whose use is known (the rest: listen with Play)
KNOWN = {70: "falling scream (Sky Temple and other falls)", 90: "fence break (Sky Temple)"}


class AudioError(Exception):
    pass


# ----------------------------------------------------------------------------- game data
class Game:
    def __init__(self, game):
        import xbe_tables
        self.dir = game
        self.xbe = xbe_tables.Xbe(fighters.find_ci(os.path.join(game, "orig", "mkd"), "default.xbe"))
        self.mods = [m for m, on in fighters.enabled_mods(game) if on]
        self._sounds = None
        self._banks = {}

    def bank_name(self, i):
        return self.xbe.str(self.xbe.u32(BANKS + 36 * i + 12)) if 0 <= i < NBANKS else None

    def desc(self, sid):
        """sound id < 0x1C38 -> (bank name, event, gain, category)"""
        a = DESC + 28 * sid
        b, e = self.xbe.u32(a) & 0xFFFF, self.xbe.u32(a + 4) & 0xFFFF
        gain = struct.unpack("<f", struct.pack("<I", self.xbe.u32(a + 16)))[0]
        cat = self.xbe.u32(a + 20) & 0xFF
        return self.bank_name(b), e, gain, cat

    def sounds(self):
        """{sound id: (bank, event, gain, category, mod)} from every active mod's [sounds] (later mod wins)"""
        if self._sounds is None:
            self._sounds = {}
            for m in self.mods:
                p = os.path.join(fighters.mod_path(self.dir, m), "roster.ini")
                if os.path.exists(p):
                    for sid, v in read_sounds(p):
                        self._sounds[sid] = v + (m,)
        return self._sounds

    def resolve(self, sid):
        """sound id -> ("bank", bank, event, gain, cat) / ("mod", bank, index, gain, cat) / None"""
        if sid is None or sid < 0:
            return None
        if sid < NDESC:
            b, e, g, c = self.desc(sid)
            return ("bank", b, e, g, c) if b else None
        v = self.sounds().get(sid)
        if not v:
            return None
        b, e, g, c = v[:4]
        return ("mod", b[4:], e, g, c) if b.lower().startswith("mod:") else ("bank", b, e, g, c)

    def voice_set_of_bank(self, bank):
        for v in range(26):
            b = self.desc(self.xbe.u32(VOICE_SETS + 4 * v))[0]
            if b and b.lower() == bank.lower():
                return v
        return None

    # -- files
    def bank_file(self, bank, ext):
        """sndsxbox/<bank>.<ext>: the last active mod that has it, else the disc"""
        hit = None
        for m in self.mods:
            p = fighters.find_ci(os.path.join(fighters.mod_path(self.dir, m), "files"), "sndsxbox/%s.%s" % (bank, ext))
            hit = p or hit
        return hit or fighters.find_ci(os.path.join(self.dir, "orig", "mkd"), "sndsxbox/%s.%s" % (bank, ext))

    def mod_file(self, bank, idx):
        """mods/*/audio/<bank>/<idx>[_text].<ext> (decimal or 0x hex; the last mod wins)"""
        hit = None
        for m in self.mods:
            p = find_mod_sound(os.path.join(fighters.mod_path(self.dir, m), "audio"), bank, idx)
            hit = p or hit
        return hit

    def pcm(self, ref):
        """(samples, rate) of a resolved sound (the first sample of a game event), or None"""
        if not ref:
            return None
        kind, bank, ev = ref[:3]
        if kind == "mod":
            return None
        if bank not in self._banks:
            mbx, msx = self.bank_file(bank, "mbx"), self.bank_file(bank, "msx")
            if not mbx or not msx:
                self._banks[bank] = None
            else:
                import da_voices
                m = open(msx, "rb").read()
                self._banks[bank] = (da_voices.event_sids(open(mbx, "rb").read()), {e[0]: e for e in mkda_audio.entries(m)})
        b = self._banks[bank]
        if not b or ev >= len(b[0]) or b[0][ev] is None:
            return None
        sid = b[0][ev]
        e = b[1].get(sid) or next((x for k, x in b[1].items() if k & 0xFFFF == sid & 0xFFFF), None)
        if not e:
            return None
        return mkda_audio.pcm(e)


def find_mod_sound(audio_dir, bank, idx):
    d = fighters.find_ci(audio_dir, bank) if os.path.isdir(audio_dir) else None
    if not d or not os.path.isdir(d):
        return None
    for f in sorted(os.listdir(d)):
        st, ext = os.path.splitext(f)
        if ext.lower() not in AUDIO_EXT:
            continue
        head = st.split("_")[0]
        try:
            n = int(head, 16) if head.lower().startswith("0x") else int(head)
        except ValueError:
            continue
        if n == idx:
            return os.path.join(d, f)
    return None


def read_sounds(path):
    """[(sound id, (bank, event, gain, category))] of the [sounds] section of a roster.ini"""
    out, on = [], False
    for line in open(path, encoding="latin1"):
        s = line.split(";")[0].strip()
        if s.startswith("["):
            on = s.lower() == "[sounds]"
            continue
        if on and "=" in s:
            k, v = s.split("=", 1)
            w = v.split()
            try:
                sid = int(k.strip(), 0)
                out.append((sid, (w[0], int(w[1], 0), float(w[2]) if len(w) > 2 else 1.0,
                                  int(w[3], 0) if len(w) > 3 else 6)))
            except (ValueError, IndexError):
                pass
    return out


def player_data(f):
    import fighter_mod
    d = open(f.main, "rb").read()
    i, m = fighter_mod.main_module(d, f.sections, f.module)
    pi, w, nf = fighter_mod.proc_words(m, "_player_data")
    return w


def roster_values(f):
    r = {}
    for k, v in f.roster:
        r[k] = v
    return r


def num(v):
    try:
        return int(str(v).split()[0], 0)
    except (ValueError, IndexError):
        return None


# ----------------------------------------------------------------------------- a fighter's sounds
class Sound:
    def __init__(self, key, label, ref, note=""):
        self.key, self.label, self.ref, self.note = key, label, ref, note

    def describe(self):
        if not self.ref:
            return "(none)"
        kind, bank, ev = self.ref[:3]
        return ("mod file %s/%d" if kind == "mod" else "%s event %d") % (bank, ev)


def fighter_sounds(game, f, G=None):
    """[Sound] for name, win and voice 0..91 of Fighter f"""
    G = G or Game(game)
    r = roster_values(f)
    try:
        pd = player_data(f)
    except Exception:
        pd = []
    out = []
    # name call
    if num(r.get("voice")) is not None:
        ref = ("mod", "da_names", num(r["voice"]), 1.0, 6)
    elif f.id is not None and f.id < 30:
        sid = None
        for k in range(24):
            if G.xbe.u32(GRID + 0x28 * k) == f.id:
                sid = G.xbe.u32(GRID + 0x28 * k + 4)
                break
        ref = G.resolve(sid)
    else:
        ref = None
    out.append(Sound("name", "Announcer: name (select screen)", ref,
                     "" if ref else "silent: new fighters have no name call until you give them one"))
    # win call
    if num(r.get("win")) is not None:
        ref = ("mod", "da_wins", num(r["win"]), 1.0, 6)
    else:
        ref = G.resolve(pd[27]) if len(pd) > 27 and pd[27] != 0xFFFFFFFF else None
    out.append(Sound("win", "Announcer: \"... wins\"", ref))
    # voices
    vb = num(r.get("voice_base"))
    vset = None
    if vb is None and len(pd) > 25:
        b = G.bank_name(pd[25])
        vset = G.voice_set_of_bank(b) if b else None
    for k in range(NVOICE):
        if vb is not None:
            ref = G.resolve(vb + k)
        elif vset is not None:
            ref = G.resolve(G.xbe.u32(VOICE_SETS + 4 * vset) + k)
        else:
            ref = None
        out.append(Sound(k, "Voice %d" % k, ref, KNOWN.get(k, "")))
    return out


def sound_wav(G, s, out):
    """write the sound as a WAV (game sounds) or return the mod file's path; None if there is none"""
    if not s.ref:
        return None
    if s.ref[0] == "mod":
        return G.mod_file(s.ref[1], s.ref[2])
    p = G.pcm(s.ref)
    if not p or not p[0]:
        return None
    mkda_audio.write_wav(out, p[0], p[1])
    return out


# ----------------------------------------------------------------------------- an editor fighter
def used_numbers(game, bank, key):
    """numbers already taken in audio/<bank>/ of any mod and by roster `<key> =` lines"""
    used = set()
    for m in fighters.mod_ids(game):
        d = os.path.join(fighters.mod_path(game, m), "audio", bank)
        if os.path.isdir(d):
            for f in os.listdir(d):
                h = f.split("_")[0].split(".")[0]
                if h.isdigit():
                    used.add(int(h))
        r = os.path.join(mods, m, "roster.ini")
        if os.path.exists(r):
            for ln in open(r, encoding="latin1"):
                s = ln.split(";")[0].strip()
                if "=" in s:
                    k, v = s.split("=", 1)
                    if k.strip().lower() == key and num(v) is not None:
                        used.add(num(v))
                    elif k.strip().isdigit() and num(v) is not None and key in ("voice", "win"):
                        pass
            # id-keyed [voices] / [wins]
            for k2, ids in fighters.roster_by_id(r).items():
                if k2 == key:
                    used |= {num(v) for v in ids.values() if num(v) is not None}
    return used


def used_sound_ids(game):
    ids = set()
    for m in fighters.mod_ids(game):
        r = os.path.join(fighters.mod_path(game, m), "roster.ini")
        if not os.path.exists(r):
            continue
        ids |= {sid for sid, _ in read_sounds(r)}
        for ln in open(r, encoding="latin1"):
            s = ln.split(";")[0].strip()
            if s.lower().startswith("voice_base") and "=" in s and num(s.split("=", 1)[1]) is not None:
                b = num(s.split("=", 1)[1])
                ids |= set(range(b, b + NVOICE))
    return ids


# sound ids the importers give out (the disc imports may come after an editor fighter was made, so these are
# never used for editor / Kreate-A-Fighter fighters even when that import isn't installed yet):
RESERVED = (
    (0x2000, 0x2400),   # Deadly Alliance Scorpion, Sub-Zero, Kenshi, Bo' Rai Cho (0x100 each)
    (0x2400, 0x2800),   # Armageddon arena scripts (0x20 per arena)
    (0x3000, 0x5C00),   # Armageddon fighters (0x200 each)
    (0x5C00, 0x6000),   # Armageddon arena cut-scene sounds (0x20 per arena)
    (0x6000, 0x6B00),   # Deception's built-in Deadly Alliance fighters, ids 30-40 (0x100 each)
    (0x6C00, 0x6F00),   # Khameleon, Blaze (boss), Chameleon
    (0x7000, 0x7E00),   # announcer calls, GameCube bosses, Deadly Alliance imports (0x100 each)
    (0x8000, 0x10000),  # Armageddon fighters from no 22 (0x200 each, Dec 31)
)


def reserved(sid):
    return any(a <= sid < b for a, b in RESERVED)


def free_blocks(used, size=0x80):
    """sound-id blocks of `size` no installed mod and no importer range uses"""
    return [b for b in range(0x2000, 0x8000, size)
            if not any(i in used or reserved(i) for i in range(b, b + size))]


def free_block(game, size=0x80):
    blocks = free_blocks(used_sound_ids(game), size)
    if blocks:
        return blocks[0]
    raise AudioError("no free block of sound ids left")


class EditAudio:
    def __init__(self, game, mod_id):
        import fighter_mod
        self.game, self.id = game, mod_id
        self.mod = fighter_mod.EditMod(game, mod_id)
        self.dir = self.mod.dir
        # bank name "mod:<stem>": the game keeps 23 characters of it (recomp g_rs_snd bank[24])
        base = re.sub(r"[^a-z0-9_]", "", mod_id.lower())
        self.stem = (base if base.startswith("ed_") else "ed_" + base)[:19]
        self.info_path = os.path.join(self.dir, "editor.json")
        self.info = json.load(open(self.info_path)) if os.path.exists(self.info_path) else {}

    def _save_info(self):
        json.dump(self.info, open(self.info_path, "w"), indent=1)

    def _fighter(self):
        import fighter_mod
        for f in fighters.scan(self.game):
            if f.mod == self.id:
                return f
        raise AudioError("mods/%s: fighter not found" % self.id)

    def _copy(self, src, bank, n, label):
        d = os.path.join(self.dir, "audio", bank)
        os.makedirs(d, exist_ok=True)
        for f in os.listdir(d):                        # the old file of this number
            if f.split("_")[0].split(".")[0] == str(n):
                os.remove(os.path.join(d, f))
        ext = os.path.splitext(src)[1].lower()
        if ext not in AUDIO_EXT:
            raise AudioError("use a sound file (%s)" % " ".join(AUDIO_EXT))
        dst = os.path.join(d, "%d_%s%s" % (n, label, ext))
        shutil.copyfile(src, dst)
        return dst

    def _remove(self, bank, n):
        d = os.path.join(self.dir, "audio", bank)
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.split("_")[0].split(".")[0] == str(n):
                    os.remove(os.path.join(d, f))

    def set(self, key, path, log=print):
        if key in ("name", "win"):
            return self._set_call(key, path, log)
        return self._set_voice(int(key), path, log)

    def _set_call(self, key, path, log):
        bank, rkey = ("da_names", "voice") if key == "name" else ("da_wins", "win")
        own = self.info.setdefault("audio", {}).get(key)
        if path is None:
            if own is not None:
                self._remove(bank, own)
            self.mod.roster.remove(rkey)
            orig = self.info["audio"].pop(key + "_orig", None)
            if orig is not None:
                self.mod.roster.lines.append((rkey, str(orig)))
            self.info["audio"].pop(key, None)
        else:
            if own is None:
                cur = num(self.mod.roster.get(rkey))
                if cur is not None:
                    self.info["audio"][key + "_orig"] = cur
                taken = used_numbers(self.game, bank, rkey)
                own = next(n for n in range(64, 200) if n not in taken)   # 200+: Armageddon fighters from no 32
                self.info["audio"][key] = own
            self._copy(path, bank, own, self.stem)
            self.mod.roster.remove(rkey)
            self.mod.roster.lines.append((rkey, str(own)))
            log("%s call: audio/%s/%d (%s = %d)" % (key, bank, own, rkey, own))
        self.mod.roster.save()
        self._save_info()

    def _set_voice(self, k, path, log):
        if not 0 <= k < NVOICE:
            raise AudioError("voice index 0..%d" % (NVOICE - 1))
        a = self.info.setdefault("audio", {})
        lines = self.mod.roster.sounds
        if "block" not in a:
            if path is None:
                return                                  # nothing of ours yet
            self.take_voices(self._fighter(), log)
        block = a["block"]
        orig = a.get("voice_orig", {})
        if path is None:
            self._remove(self.stem, k)
            o = orig.get(str(k)) or orig.get(k)
            if o:
                lines[block + k] = o
            else:
                lines.pop(block + k, None)
        else:
            self._copy(path, self.stem, k, "voice%d" % k)
            lines[block + k] = "mod:%s %d 1 6" % (self.stem, k)
            log("voice %d: audio/%s/%d" % (k, self.stem, k))
        self.mod.roster.save()
        self._save_info()

    def take_voices(self, f, log=print, save=False):
        """every voice line -> a block of sound ids of our own, playing what Fighter f says now (f = this
        fighter: its current voices; another fighter: use that fighter's voice). Lines replaced with own
        files stay."""
        a = self.info.setdefault("audio", {})
        lines = self.mod.roster.sounds
        if True:
            G = Game(self.game)
            snd = fighter_sounds(self.game, f, G)
            block = a.get("block")
            if block is None:
                block = free_block(self.game)
            orig = {}
            for s in snd[2:]:
                if s.ref:
                    kind, bank, ev, gain, cat = s.ref
                    orig[s.key] = "%s %d %g %d" % (("mod:" + bank) if kind == "mod" else bank, ev, gain, cat)
            a.setdefault("voice_base_orig", self.mod.roster.get("voice_base"))
            a["block"], a["voice_orig"] = block, orig
            own = {k for k in range(NVOICE) if find_mod_sound(os.path.join(self.dir, "audio"), self.stem, k)}
            for i in range(NVOICE):
                if i in own:
                    continue
                if i in orig:
                    lines[block + i] = orig[i]
                else:
                    lines.pop(block + i, None)
            self.mod.roster.remove("voice_base")
            self.mod.roster.lines.append(("voice_base", "0x%x" % block))
            log("voice lines: sound ids 0x%x..0x%x (%s)" % (block, block + NVOICE - 1, f.name))
            if save:
                self.mod.roster.save()
                self._save_info()

    def replaced(self):
        """{key: path of our file} of what this mod replaced"""
        out = {}
        a = self.info.get("audio", {})
        for key, bank in (("name", "da_names"), ("win", "da_wins")):
            if a.get(key) is not None:
                p = find_mod_sound(os.path.join(self.dir, "audio"), bank, a[key])
                if p:
                    out[key] = p
        if "block" in a:
            for k in range(NVOICE):
                p = find_mod_sound(os.path.join(self.dir, "audio"), self.stem, k)
                if p:
                    out[k] = p
        return out


def main(a):
    if len(a) == 3 and a[0] == "list":
        import fighter_mod
        G = Game(a[1])
        f = fighter_mod.find_fighter(a[1], a[2])
        for s in fighter_sounds(a[1], f, G):
            print("%-36s %s %s" % (s.label, s.describe(), s.note))
    elif len(a) == 5 and a[0] == "wav":
        import fighter_mod
        G = Game(a[1])
        f = fighter_mod.find_fighter(a[1], a[2])
        key = a[3] if a[3] in ("name", "win") else int(a[3])
        s = next(x for x in fighter_sounds(a[1], f, G) if x.key == key)
        print(sound_wav(G, s, a[4]))
    elif len(a) == 5 and a[0] == "set":
        EditAudio(a[1], a[2]).set(a[3], a[4] if a[4] != "-" else None)
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
