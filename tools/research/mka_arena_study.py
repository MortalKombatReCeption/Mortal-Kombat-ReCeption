#!/usr/bin/env python3
"""Study of MK: Armageddon (Xbox) arenas: everything in each arena pack and what its script does.

  mka_arena_study.py <MKA folder> <out dir> [arena stem ...]

Writes <out dir>/<stem>.md per arena and <out dir>/natives.md (every native the arena scripts call, with how often,
in which arenas, and its Deception counterpart when known). Default arenas: every fight arena of Armageddon's stage
table that is not Deception's own (subway ... kon_red_cave_fa).

Per arena:
  sections      every top section (kind, size, name) and its items (type, name, size, what it is: model, texture,
                sprite, animation (MKA), cut-scene file (NIS 0xC001BABE: curve objects, sound list), collision, script)
  script        entry points (the arena record: startup / reload / levels), every function with its native calls
                (Deception name when the converter knows it, else the raw Armageddon word), the functions each one
                starts, the animations (BGND_ANI_k = 3000 + k - 1, the arena's own anim sections) it plays and the
                sounds (bank / event) it makes
  data          every data proc (name, fields, count, values), strings
"""
import collections
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", x) for x in ("mka", "gc", "mkda", "ssf")]
import gc_sec        # noqa: E402
import mk7           # noqa: E402
import mk7_conv as mc  # noqa: E402
import mka_arena as A  # noqa: E402
import mkx           # noqa: E402

ARENAS = ["subway", "prison_arena", "armory", "belltower", "goros_lair_arena", "battlearena", "wastelands",
          "reptiles_lair", "hell", "lumbermill", "pyramidtop", "meteorstorm", "firewell", "soulchamber", "evil_tower",
          "outworldspire", "kon_jungle4_fa", "kon_icepath_arena", "kon_icepalace_arena", "kon_firemountain_arena",
          "kon_innerspire_arena1", "kon_throneroom_fa", "kon_maproom_fa", "kon_sk_throneroom_fa", "kon_sk_balcony_fa",
          "kon_scorpion_lair_fa", "kon_final_battle_fa", "kon_forest_fa", "kon_cave_fa", "kon_red_cave_fa"]
NIS = 0xC001BABE
ANIM_BASE = 3000          # BGND_ANI_k
CORE = {1: "patch", 2: "li", 3: "mov", 4: "core04", 5: "core05", 6: "core06", 7: "load", 8: "store", 9: "core09",
        0xA: "add", 0xB: "sub", 0xC: "mul", 0xD: "div", 0xE: "cmp", 0xF: "cmpf", 0x10: "jump", 0x11: "branch",
        0x12: "dataref", 0x14: "copy", 0x15: "core15", 0x16: "core16"}


def nat_name(w):
    """Armageddon native word -> (text, Deception number or None)"""
    x = mc.NAT.get(w)
    if isinstance(x, int):
        return "%s(%d)" % (mc.NAMES.get(str(x), "?"), x), x
    if x is None:
        return "?%08x" % w, None
    return "%08x=%s" % (w, x), None


def what(t, name, b):
    if len(b) >= 4 and struct.unpack_from("<I", b, 0)[0] == NIS:
        return "NIS cut-scene"
    if b[:3] == b"MKA":
        fr = struct.unpack_from("<I", b, 0x18)[0] if len(b) > 0x1C else 0
        return "animation, %d frames" % fr
    if t == 4:
        return "model"
    if t == 3:
        return "texture"
    if t == 2:
        return "sprite / texture"
    if t == 8:
        return "skeleton"
    if b[:4] in (b" CES", b"SEC "):
        return "nested section"
    return "type %d" % t


def nis_info(b):
    try:
        import mka_nis
        out = []
        for e in mka_nis.entries(b):
            out.append("entry %08x type %08x" % (e[1], e[2]))
        bl = mka_nis.blocks(b)
        for o in bl:
            objs = mka_nis.block(b, o)
            out.append("curve block @%x: %d objects, channels %s, length %.1f frames" %
                       (o, len(objs), [len(c) for c in objs], mka_nis.length(objs) * 60 if objs else 0))
        return out
    except Exception as e:
        return ["(not read: %s)" % e]


def floats(ws):
    out = []
    for w in ws:
        f = struct.unpack("<f", struct.pack("<I", w))[0]
        if w & 0x80000000 and (w & 0x7FFFFFFF) < 0x10000:
            out.append("&%d" % (w & 0x7FFFFFFF))
        elif w < 0x100000:
            out.append(str(w))
        elif 1e-4 < abs(f) < 1e5:
            out.append("%.4g" % f)
        else:
            out.append("0x%x" % w)
    return out


class Study:
    def __init__(self, mka):
        self.mka = mka
        import mka_fighter
        self.mk = mka_fighter.Mka(mka)
        self.nat_use = collections.defaultdict(lambda: [0, set()])

    def sound(self, v):
        try:
            b, e, g, c = self.mk.sound(v)
            return "%s/%d" % (b, e)
        except Exception:
            return "?"

    def arena(self, stem, out):
        d = open(os.path.join(self.mka, "art", stem + ".ssf"), "rb").read()
        S = A.sections(d)
        names = self.section_names(d, len(S))
        L = ["# %s (Armageddon Xbox `art/%s.ssf`)" % (stem, stem), ""]
        L += ["## Sections", ""]
        anims = []
        for i, s in enumerate(S):
            off, sz, x, kind = s
            sec = d[off:off + sz]
            L.append("- [%d] kind %d, %d bytes, `%s`" % (i, kind, sz, names[i] if i < len(names) else "?"))
            try:
                its = gc_sec.items(sec)
            except Exception:
                its = None
            if its is None or (len(its) == 0 and sec[:4] not in (b" CES", b"SEC ")):
                if b"MKA" == sec[:3]:
                    L.append("    - single animation")
                continue
            for k, (t, nm, b) in enumerate(its):
                w = what(t, nm, b)
                L.append("    - %d: `%s` %s, %d bytes" % (k, nm or "(no name)", w, len(b)))
                if w.startswith("animation"):
                    anims.append((i, k, nm, w))
                if w == "NIS cut-scene":
                    L += ["        - " + x for x in nis_info(b)]
        L.append("")
        try:
            big, a = A.find_module(d, S)
        except Exception as e:
            L.append("No arena script found (%s)." % e)
            open(out, "w").write("\n".join(L) + "\n")
            return
        L += ["## Script", "", "Model section: [%d]. Script prefix `%s`: %d functions, %d data procs." %
              (big, a["prefix"], len(a["funcs"]), len(a["procs"])), ""]
        L += self.script(a, stem)
        L += ["## Data procs", ""]
        for k, p in enumerate(a["procs"]):
            try:
                at = p["desc"]
                nf = a["desc"][at + 3]
                ws = list(struct.unpack_from(">%dI" % (nf * max(1, p["count"])), a["data"], 4 * p["idx"]))
            except Exception:
                ws = []
            refs = ["`%s`" % a["procs"][(r & 0x7FFFFFFF) - 1]["name"] for r in p["refs"]
                    if r & 0x80000000 and 0 < (r & 0x7FFFFFFF) <= len(a["procs"])]
            v = floats(ws)
            L.append("- #%d `%s` (%d words%s): %s%s" % (k + 1, p["name"], len(ws),
                     ", count %d" % p["count"] if p["count"] > 1 else "", " ".join(v[:48]),
                     " ..." if len(v) > 48 else ""))
            if refs:
                L.append("    - refs: " + ", ".join(refs[:30]))
        strs = [s.decode("latin1") for s in a["s4c"].split(b"\0") if s]
        L += ["", "## Strings", "", ", ".join("`%s`" % s for s in strs), ""]
        open(out, "w").write("\n".join(L) + "\n")

    def section_names(self, d, n):
        try:
            nsz = struct.unpack_from("<I", d, 0x14)[0]
            base = 0x20 + 16 * n
            raw = d[base:base + nsz]
            S = A.sections(d)
            return [raw[s[2]:].split(b"\0")[0].decode("latin1") if s[2] < len(raw) else "" for s in S]
        except Exception:
            return []

    def script(self, a, stem):
        L = []
        fname = lambda k: a["funcs"][k - 1]["name"] if 0 < k <= len(a["funcs"]) else "#%d" % k
        for fi, f in enumerate(a["funcs"]):
            calls, starts, anims, snds = [], set(), [], []
            for w, n, l, ar in mc.instructions(a, f):
                if n == 0:
                    calls.append("return")
                    continue
                if n < 0x18:
                    if n == 0x13 and ar:
                        calls.append("START %s(%s)" % (fname(ar[0]), ",".join(floats(ar[1:]))))
                        starts.add(fname(ar[0]))
                    elif n == 0x17 and len(ar) > 1 and 0 < ar[1] <= len(a.get("refs", [])):
                        calls.append("str r%d" % ar[0])
                    else:
                        calls.append("%s(%s)" % (CORE.get(n, "core%02x" % n), ",".join(floats(ar))))
                    continue
                txt, dn = nat_name(n)
                u = self.nat_use[n]
                u[0] += 1
                u[1].add(stem)
                nm = txt.split("(")[0]
                args = []
                for j, x in enumerate(ar):
                    kind = mc.KINDS.get((dn, j)) if dn else None
                    if kind == "func" and 0 < x <= len(a["funcs"]):
                        args.append("fn:" + fname(x))
                        starts.add(fname(x))
                    elif x & 0x80000000 and 0 < (x & 0x7FFFFFFF) <= len(a["procs"]) and x != 0xDEADBEEF:
                        args.append("@" + a["procs"][(x & 0x7FFFFFFF) - 1]["name"])
                    else:
                        args.append(mk7.fa(x))
                if "snd" in nm and ar:
                    for x in ar:
                        if 0x10000 <= x < 0x01000000 and (x >> 16) < 0x100:
                            snds.append(self.sound(x))
                            break
                if "ani" in nm:
                    for x in ar:
                        if ANIM_BASE <= x < ANIM_BASE + 200:
                            anims.append("BGND_ANI_%d" % (x - ANIM_BASE + 1))
                calls.append("%s(%s)" % (txt, ", ".join(args)))
            L.append("### %d `%s` (%d bytes)" % (fi + 1, f["name"], f["size"]))
            if starts:
                L.append("- starts: " + ", ".join(sorted(starts)))
            if anims:
                L.append("- anims: " + ", ".join(anims))
            if snds:
                L.append("- sounds: " + ", ".join(snds))
            L.append("")
            L.append("```")
            L += calls
            L.append("```")
            L.append("")
        return L

    def natives(self, out):
        L = ["# Natives called by Armageddon's arena scripts", "",
             "| Armageddon word | Deception | calls | arenas |", "|---|---|---|---|"]
        for w, (n, ar) in sorted(self.nat_use.items(), key=lambda x: -x[1][0]):
            txt, dn = nat_name(w)
            L.append("| %08x | %s | %d | %d: %s |" % (w, txt if dn or "=" in txt else "**unknown**", n, len(ar),
                                                     ", ".join(sorted(ar)[:6]) + (" ..." if len(ar) > 6 else "")))
        open(out, "w").write("\n".join(L) + "\n")


def main(a):
    if len(a) < 2:
        raise SystemExit(__doc__)
    st = Study(a[0])
    os.makedirs(a[1], exist_ok=True)
    for x in a[2:] or ARENAS:
        try:
            st.arena(x, os.path.join(a[1], x + ".md"))
            print("ok", x)
        except Exception as e:
            import traceback
            traceback.print_exc()
            print("FAILED", x, e)
    st.natives(os.path.join(a[1], "natives.md"))


if __name__ == "__main__":
    main(sys.argv[1:])
