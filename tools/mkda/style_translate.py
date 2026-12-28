#!/usr/bin/env python3
"""Translate a MK: Deadly Alliance fighting-style script module (kind-7 chunk) into an MKD style
module (.mko) plus its animation pack, using an existing MKD style as the structural template.

usage: style_translate.py <mkda.ssf> <script chunk> <anim chunk> <template.ssf> <tmpl module chunk>
                          <tmpl anims chunk> <style> <out_prefix> [--label TGA_NAME] [--label-width px] [--sec style.sec] [--anims-sec x_anims.sec]
  (--sec / --anims-sec: the section names the module asks for, e.g. when the style is written over
  an existing pack section such as Drahmin's style_iron_club.sec / iron_club_anims.sec)
  e.g. style_translate.py reptile.ssf 7 12 orig/mkd/art/baraka.ssf 9 17 crab out/crab
writes <out_prefix>.mko and <out_prefix>_anims.sec

Rules (learned from Midway's own conversions of the 11 legacy MKDA fighters, CLAUDE.md B9):
  * attack block  n117(anim, s, a, b, c, d, e, f) + n138(act, g, h, i, hit, k, l)  ->
      FF12(2,P) FF14(2,16, s,act,a,b,c,d,e,f, g,h,i,k,l, 0x20000002,0,1) FF12(2,P) FF03(0,2)
      FF01(0,3) n71(anim', P, hit); P = new `<func>_attributes` proc (same 16 words), also the
      function table's 3rd word. n164 / n177 (attack id / low flag) are dropped.
  * a lone n138 (no n117 before it) -> n239 (same args)
  * labels are MKDA code-word offsets of function starts -> MKD function numbers:
      n1(l) -> n2(f); n72/n73/n74(l) (on miss / blocked / hit) -> n1165() once, then n43/n44/n45(f)
  * n216 / n175 (MKDA cancel label tables) and n143+n142 pairs are dropped (Midway dropped them)
  * anim ids are slots in the style's anim pack: MKD = MKDA below 23, MKDA-38 from 61 up,
    blk_loop/blk_hit 17/18 -> 10/11.
  * <style>_data: template's record with its strings, AI tables (they hold button-table indices,
    not function numbers, so they are copied as they are) and the 5x5 button table rebuilt from
    function names (<style>_<b>[_up|_down|_towards|_away]).
"""
import os
import re
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mkda_vm      # noqa: E402
import mko_write    # noqa: E402
import mka_convert  # noqa: E402
import mkd_model    # noqa: E402
import reactions    # noqa: E402

# MKDA native -> MKD native, args unchanged (checked on the legacy pairs)
RENAME = {8: 75, 13: 129, 14: 130, 15: 131, 16: 132, 20: 136, 22: 138, 24: 140, 27: 143,
          50: 25, 53: 156, 56: 159, 58: 160, 84: 191, 127: 175, 128: 169, 132: 235, 137: 46,
          221: 297,
          # learned from Midway's own conversions (script_align.py, identical args in every pair)
          111: 218, 30: 146, 79: 187, 215: 295, 81: 188, 118: 223, 222: 298, 87: 193, 116: 222,
          102: 206, 103: 207, 125: 173, 5: 10, 36: 151, 89: 195, 131: 234, 119: 224, 90: 196,
          108: 212, 76: 185, 51: 154,
          130: 233, 213: 293, 21: 137}   # (Moloch / Blaze)
# MKDA n107(x) = MKD n211(x) = call engine routine 0x3E98D8[x]; only kept when that entry exists
# in this XBE (many MKDA routines were removed: NULL -> the script would jump to 0)
ENGINE_TABLE = 0x3E98D8
# no MKD counterpart found in any of the 24 legacy pairs (taunts, style entries, air combos,
# grapples of Jax / Kano / Hsu Hao): dropped, logged
UNMAPPED = {217, 171, 100, 96, 82, 214, 140, 44, 95, 59, 105, 7, 2}
ANIM_ARG0 = {9: 14, 57: 34}              # anim in arg 0, renamed
# dropped as Midway did: attack id/low flag, cancel-label tables, n143+n142 (style branch), n124,
# n227 (impale setup), n61 (sound: ids differ between the games), n218/n219 (AI drone helpers,
# no MKD counterpart), n86 (+ the repeated n46 condition after it, see jojutsu_2to4to4)
COLLECT = None   # dict: collect unknown natives instead of failing (survey, see style_survey)
DROP = {164, 177, 216, 175, 143, 142, 124, 227, 61, 218, 219}
CALLBACK = {72: 43, 73: 44, 74: 45}      # on miss / on blocked / on hit (label arg)
FF = lambda n: 0xFF000000 | n
TAIL = [0x20000002, 0, 1]


SPILL = {}                   # MKDA slot 23..60 -> free MKD slot (per style, set up by main)
FREE = [17, 18] + list(range(77, 40, -1))   # MKD 17/18 are never targets; high slots if unused


def anim_slot(s):
    if s in (17, 18):
        return s - 7
    if s < 23:
        return s
    if s < 61:
        # MKDA slots 23-60 have no counterpart in MKD's 78-slot layout: give them a free slot
        if s not in SPILL:
            assert FREE, "MKDA anim slot %d: no free MKD slot left" % s
            SPILL[s] = FREE.pop(0)
        return SPILL[s]
    return s - 38


_engine = None


def engine_ok(x):
    global _engine
    if _engine is None:
        xbe = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "orig/mkd/default.xbe"), "rb").read()
        o = ENGINE_TABLE - 0x3E3580 + 0x3D5000
        _engine = struct.unpack_from("<64I", xbe, o)
    return 0 <= x < 64 and _engine[x] != 0


# MKDA's weapon table (its executable, 0x246E38, 0x58 bytes per weapon): which hands hold the weapon, grip offset,
# offset along the blade, turn; trail anchors {u32 x3, f32 x3}; contact radius and the tip. Same fields as *_weapon_desc.
WEAPONS = {
    "scorpion": {"hands": [(25, [-0.1, -0.01, 0.0], [0.0, 0.0, 0.25], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, 0.0, 1.0], [7, 0, 0, 0.0, 0.0, 0.6], [1, 0, 0, 0.0, 0.0, 1.45]], "reach": [0.2, 0.0, 0.16, 1.1]},
    "blind": {"hands": [(25, [-0.1, -0.01, 0.0], [0.0, 0.0, 0.25], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, 0.06, 1.0], [7, 0, 0, 0.0, 0.01, 0.65], [1, 0, 0, 0.0, 0.16, 1.39]], "reach": [0.2, 0.0, 0.16, 1.13]},
    "subzero": {"hands": [(25, [-0.1, -0.01, 0.0], [0.0, 0.0, 0.15], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, 0.0, 0.81], [7, 0, 0, 0.0, 0.0, 0.32], [1, 0, 0, 0.0, 0.074, 1.22]], "reach": [0.16, 0.0, 0.074, 1.0]},
    "drunkenfighter": {"hands": [(24, [0.087, -0.017, 0.0], [0.0, 0.0, 0.312], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, 0.0, 1.25], [7, 0, 0, 0.0, 0.0, 1.0], [1, 0, 0, 0.0, 0.0, 1.5]], "reach": [0.2, 0.0, 0.0, 1.2]},
    "kano": {"hands": [(25, [-0.1, -0.01, 0.0], [0.0, 0.0, 0.05], [0.0, 0.0, 0.0]), (24, [0.1, -0.01, 0.0], [0.0, 0.0, 0.05], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, 0.05, 0.5], [7, 0, 0, 0.0, 0.05, 0.25], [1, 0, 0, 0.0, 0.05, 0.7]], "reach": [0.1, 0.0, 0.0, 0.5]},
    "mavado": {"hands": [(25, [-0.1, -0.03, 0.0], [0.0, 0.0, 0.35], [0.0, 0.0, 0.0]), (24, [0.1, -0.03, 0.0], [0.0, 0.0, 0.35], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, 0.0, 0.75], [7, 0, 0, 0.0, 0.0, 0.5], [1, 0, 0, 0.0, 0.0, 1.0]], "reach": [0.16, 0.0, 0.074, 0.9]},
    "quanchi": {"hands": [(25, [-0.1, -0.01, 0.0], [0.0, 0.0, 0.15], [0.0, 0.0, 0.0]), (24, [0.1, -0.01, 0.0], [0.0, 0.0, 0.15], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, 0.0, 0.81], [7, 0, 0, 0.0, 0.0, 0.32], [1, 0, 0, 0.0, 0.074, 1.12]], "reach": [0.16, 0.0, 0.074, 0.9]},
    "vamp_f": {"hands": [(25, [-0.1, -0.01, 0.0], [0.0, -0.02, 0.15], [0.0, 0.0, 0.0]), (24, [0.1, -0.01, 0.0], [0.0, -0.02, 0.15], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, -0.12, 0.74], [7, 0, 0, 0.0, 0.0, 0.65], [1, 0, 0, 0.0, -0.29, 0.66]], "reach": [0.25, 0.0, 0.0, 0.4]},
    "shangtsung": {"hands": [(25, [-0.1, -0.01, 0.0], [0.0, 0.0, 0.2], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, 0.0, 0.8], [7, 0, 0, 0.0, 0.0, 0.4], [1, 0, 0, 0.0, 0.0, 1.2]], "reach": [0.2, 0.0, 0.0, 0.8]},
    "reptile": {"hands": [(25, [-0.1, -0.01, 0.0], [0.0, 0.0, 0.164], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, 0.0, 0.8], [7, 0, 0, 0.0, 0.0, 0.35], [1, 0, 0, 0.0, 0.074, 1.2]], "reach": [0.2, 0.0, 0.074, 0.9]},
    "cyrax": {"hands": [(25, [-0.1, -0.01, 0.0], [0.0, 0.0, 0.16], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, 0.0, 0.77], [7, 0, 0, 0.0, 0.0, 0.3], [1, 0, 0, 0.0, 0.0, 1.28]], "reach": [0.2, 0.0, 0.16, 0.9]},
    "subzerette": {"hands": [(25, [-0.1, -0.01, 0.0], [0.0, 0.0, 0.15], [0.0, 0.0, 0.0]), (24, [0.1, -0.01, 0.0], [0.0, 0.0, 0.15], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, 0.0, 0.65], [7, 0, 0, 0.0, 0.0, 0.25], [1, 0, 0, 0.0, 0.0, 0.7]], "reach": [0.16, 0.0, 0.074, 0.55]},
    "khan": {"hands": [(25, [-0.11, -0.06, 0.0], [0.0, 0.0, 0.04], [0.0, 0.0, 0.0]), (24, [0.11, -0.06, 0.0], [0.0, 0.0, 0.04], [0.0, 0.0, 0.0])],
             "trail": [[0, 0, 1, 0.0, -0.02, 0.0], [7, 0, 0, 0.0, -0.07, -0.57], [1, 0, 0, 0.0, -0.07, 0.57]], "reach": [0.16, 0.0, 0.074, 0.4]},
}


def da_weapon(keep, src, tstyle):
    """template procs [(name, desc, words, count)]: give the weapon description MKDA's own values and, for a
    pair of weapons, add one for the left hand -> name of the left description or None"""
    w = WEAPONS.get(src)
    at = [i for i, k in enumerate(keep) if k[0].endswith("_weapon_desc")]
    if not w or not at:
        return None
    f = lambda *v: list(struct.unpack("<%dI" % len(v), struct.pack("<%df" % len(v), *v)))
    for n, d, words, count in keep:
        if n.endswith("_trail_anchors"):
            words[:] = sum(([int(x) for x in r[:3]] + f(*r[3:]) for r in w["trail"]), [])
    n, d, words, count = keep[at[0]]
    descs = []
    for hand, grip, along, turn in w["hands"]:
        x = list(words)
        x[2:12] = [hand] + f(*grip) + f(*along) + f(*turn)
        x[19:23] = f(*w["reach"])
        descs.append(x)
    words[:] = descs[0]
    if len(descs) > 1 and len(at) > 1:        # the template holds a pair too: its left hand keeps its own flags
        keep[at[1]][2][2:12], keep[at[1]][2][19:23] = descs[1][2:12], descs[1][19:23]
        return None
    if len(descs) == 1:
        return None
    keep.insert(at[0] + 1, (n + "_l", d, descs[1], count))
    return n + "_l"


def ins(nat, args):
    return [nat, len(args)] + list(args)


def translate(mkda_mod, label_to_func, func_index, log):
    """-> {name: (code words, attributes words or None)}"""
    out = {}
    for name, w in mkda_mod["funcs"]:
        code, attrs, pend, cb_open, pend_pos = [], None, None, False, 0
        extra, last_attack, prev, skip_dup = [], None, None, None
        for ww, nat, fl, args in mkda_vm.instructions(mkda_mod["code"], w):
            if nat is None:
                break
            if skip_dup is not None:
                if (nat, args) == skip_dup:
                    skip_dup = None
                    continue
                skip_dup = None
            if nat == 86:
                skip_dup = prev
                continue
            prev = (nat, args)
            if nat == 6:
                # MKDA ending with a blend time and a wait (no n8 after it): standard MKD recovery
                code += ins(129, [args[1]]) + ins(75, [args[0], 0x14, 1, 0xA, 1, args[2]])
                continue
            if nat == 139 and last_attack is not None:
                # second hit of the same attack: new attributes proc, n71 anim 0xFFFA4BFA = keep anim
                a, b = last_attack, args
                at2 = [a[1], b[0], a[2], a[3], a[4], a[5], a[6], a[7], b[1], b[2], b[3], b[5], b[6]] + TAIL
                tag = "P%d" % (len(extra) + 2)
                extra.append(at2)
                code += ins(FF(0x12), [2, tag]) + ins(FF(0x14), [2, 0x10] + at2) + ins(FF(0x12), [2, tag]) \
                    + ins(FF(0x03), [0, 2]) + ins(FF(0x01), [0, 3]) + ins(71, [0xFFFA4BFA, tag, reactions.rx(b[4], log, name)])
                continue
            if nat not in CALLBACK:
                cb_open = False
            if nat in DROP:
                continue
            if nat == 117:
                if pend is not None:      # previous attack anim never got a hit: just play it
                    code[pend_pos:pend_pos] = ins(14, [anim_slot(pend[0]), 3, 0x3DCCCCCD])
                pend, pend_pos = args, len(code)
                continue
            if nat == 107:
                if args and engine_ok(args[0]):
                    code += ins(211, args)
                else:
                    log("  %s: n107(%s) engine routine missing in MKD, dropped" % (name, args))
                continue
            if nat == 135:
                # MKDA n135(label) = start a child task at that function (MKD core FF13 <func #>)
                if args and args[0] in label_to_func:
                    code += ins(FF(0x13), [label_to_func[args[0]]])
                else:
                    log("  %s: n135 %s target is not a function start, dropped" % (name, args))
                continue
            if nat in UNMAPPED:
                log("  %s: n%d %s has no MKD counterpart, dropped" % (name, nat, args))
                continue
            if nat == 138 and pend is not None:
                a, b = pend, args
                attrs = [a[1], b[0], a[2], a[3], a[4], a[5], a[6], a[7], b[1], b[2], b[3], b[5], b[6]] + TAIL
                code += ins(FF(0x12), [2, "P"]) + ins(FF(0x14), [2, 0x10] + attrs) + ins(FF(0x12), [2, "P"]) \
                    + ins(FF(0x03), [0, 2]) + ins(FF(0x01), [0, 3]) + ins(71, [anim_slot(a[0]), "P", reactions.rx(b[4], log, name)])
                last_attack = pend
                pend = None
                continue
            if nat == 138:
                code += ins(239, args[:4] + [reactions.rx(args[4], log, name)] + args[5:])
                continue
            if nat == 1:
                code += ins(2, [label_to_func[args[0]]])
                continue
            if nat in CALLBACK:
                if not cb_open:
                    code += ins(1165, [])
                    cb_open = True
                code += ins(CALLBACK[nat], [label_to_func[args[0]]])
                continue
            if nat in ANIM_ARG0:
                code += ins(ANIM_ARG0[nat], [anim_slot(args[0])] + args[1:])
                continue
            if nat in RENAME:
                code += ins(RENAME[nat], args)
                continue
            if COLLECT is not None:          # survey mode: record and skip
                COLLECT.setdefault(nat, []).append((name, args))
                continue
            raise SystemExit("%s: MKDA native n%d %s has no translation rule" % (name, nat, args))
        if pend is not None:
            # an attack anim with no hit phase (taunts, escapes, style entries): play it as an anim
            code[pend_pos:pend_pos] = ins(14, [anim_slot(pend[0]), 3, 0x3DCCCCCD])
        out[name] = (code + [0], attrs, extra)
        log("  %-28s %3d words%s%s" % (name, len(code) + 1, " + attributes" if attrs else "", " + %d more hit(s)" % len(extra) if extra else ""))
    return out


def button_moves(style, fnum0):
    """{(button 1-4, "" | "_down" | ...): function #}. MKDA names a style's button attacks
    <style>_1_down, <style>_attack1_down (Karate, Hung Gar, Taekwondo, Butterfly), z_moloch_1_down or with
    a short prefix (pulse_1_down): the style's own prefix first, then the most used one."""
    pre = {}
    for n, f in fnum0.items():
        g = re.match(r"(.*_(?:attack)?)([1-4])(|_up|_down|_towards|_away)$", n)
        if not g or re.match(r"r_", n) or re.search(r"entry|miss|taunt|slam|combo|charge|pound|impale", n):
            continue
        pre.setdefault(g.group(1), {})[(int(g.group(2)), g.group(3))] = f
    out = {}
    own = (style + "_", style + "_attack")
    for q in sorted(pre, key=lambda q: (q not in own, -len(pre[q]), q)):
        if q in own or len(pre[q]) >= 2:
            for k, f in pre[q].items():
                out.setdefault(k, f)
    return out


def main():
    a = sys.argv[1:]
    opts = {}
    for k in ("--label", "--label-width", "--sec", "--anims-sec"):
        if k in a:
            i = a.index(k)
            opts[k] = a[i + 1]
            del a[i:i + 2]
    src_p, sch, ach, tmpl_p, tch, tach, style, outp = a[:8]
    sch, ach, tch, tach = int(sch), int(ach), int(tch), int(tach)
    src = open(src_p, "rb").read()
    tmpl = open(tmpl_p, "rb").read()
    S, T = ces.top_chunks(src), ces.top_chunks(tmpl)
    mm = mkda_vm.parse(S[sch][1])
    tm = mko_write.Module(T[tch][1])
    tname = tm.name(tm.procs[[i for i, p in enumerate(tm.procs) if tm.name(p[0]).endswith("_data")][0]][0])
    tstyle = tname[:-5]

    # function order: MKDA order; labels = code-word offsets of function starts
    names = [n for n, w in mm["funcs"]]
    label_to_func = {w: i + 1 for i, (n, w) in enumerate(mm["funcs"])}
    print("translating %d functions of %s chunk %d" % (len(names), src_p, sch))
    # free MKD anim slots for MKDA slots 23-60: 17/18, then high slots the MKDA pack doesn't fill
    sit = ces.nested_items(S[ach][1])[1]
    n_tmpl = struct.unpack_from("<I", T[tach][1], 0x10)[0] - 1
    taken = set()
    for s_, (t_, x_, b_) in enumerate(sit):
        if b_[:3] == b"MKA" and not (23 <= s_ < 61):
            taken.add(s_ - 7 if s_ in (17, 18) else (s_ if s_ < 23 else s_ - 38))
    # every MKD slot no MKDA anim lands on, high slots first
    FREE[:] = [d for d in range(n_tmpl - 1, -1, -1) if d not in taken]
    SPILL.clear()
    tr = translate(mm, label_to_func, {n: i + 1 for i, n in enumerate(names)}, print)

    # ---- new module on the template's skeleton
    m = mko_write.Module(T[tch][1])
    old_procs = [(m.name(p[0]), p) for p in m.procs]
    attr_desc = None
    keep = []
    for n, p in old_procs:
        i = old_procs.index((n, p)) + 1
        d, nf, cnt = m.proc_desc(i)
        name_, doff, widx, count = p
        words = list(struct.unpack_from("<%dI" % (nf * count), m.data, 4 * widx))
        if n.endswith("_attributes"):
            attr_desc = d
            continue
        keep.append((n, d, words, count))
    left = da_weapon(keep, os.path.splitext(os.path.basename(src_p))[0], tstyle)
    m.funcs, m.code, m.procs, m.data, m.names = [], bytearray(), [], bytearray(), bytearray()
    import add_special
    for n, d, words, count in keep:
        if n == tname:
            data_words = words
            data_desc = d
            continue
        m.add_proc(n.replace(tstyle, style, 1), d, struct.pack("<%dI" % len(words), *words), count)
    fnum0 = {n: i + 1 for i, n in enumerate(names)}
    # <style>_data
    types = list(data_desc[4:4 + data_desc[3]])
    dw = list(data_words)
    assert types[3] == 4 and types[5] == 4 and types[6] == 4
    dw[3] = add_special.add_string(m, opts.get("--label", "TGA_STYLE_" + style.upper()).encode())
    dw[5] = add_special.add_string(m, opts.get("--sec", "style_%s.sec" % style).encode())
    dw[6] = add_special.add_string(m, opts.get("--anims-sec", "%s_anims.sec" % style).encode())
    dw[4] = int(opts.get("--label-width", dw[4]))
    dirs = ["", "_up", "_down", "_towards", "_away"]
    slots = [i for i, t in enumerate(types) if t == 3]
    assert len(slots) == 25, len(slots)
    moves = button_moves(style, fnum0)
    for b in range(5):
        n = min(b + 1, 4)
        base = moves.get((n, ""), moves.get((1, ""), 0))
        assert base, "%s: no function for attack button %d in %s" % (style, n, sorted(fnum0))
        for k, dname in enumerate(dirs):
            dw[slots[b * 5 + k]] = moves.get((n, dname), base) if b < 4 else base
    # proc refs in the data record point at the copied AI procs by name
    by_name = {m.name(p[0]): i + 1 for i, p in enumerate(m.procs)}
    old_names = [n for n, p in old_procs]
    for i, t in enumerate(types):
        if t == 0x85 and dw[i]:
            on = old_names[dw[i] - 1]
            dw[i] = by_name[on.replace(tstyle, style, 1)]
    if left:
        dw[2] = by_name[left.replace(tstyle, style, 1)]
        m.s58 += 1
        # the copied procs after it moved one up
        print("  a weapon in each hand")
    m.add_proc(style + "_data", data_desc, struct.pack("<%dI" % len(dw), *dw), 1)
    assert len(m.procs) == m.s58, "leading procs %d != header s58 %d" % (len(m.procs), m.s58)
    # attributes procs + functions
    fnum = {}
    for i, n in enumerate(names):
        code, attrs, extra = tr[n]
        p = 0
        if attrs:
            p = m.add_proc(n + "_attributes", attr_desc, struct.pack("<16I", *attrs), 1)
        tags = {"P": p}
        for j, at2 in enumerate(extra):
            tags["P%d" % (j + 2)] = m.add_proc("%s_attributes%d" % (n, j + 2), attr_desc, struct.pack("<16I", *at2), 1)
        code = [tags.get(x, x) if isinstance(x, str) else x for x in code]
        f = m.add_func(n, code, p)
        assert f == fnum0[n]
        fnum[n] = f
    print("button table:", [names[v - 1] if v else "-" for v in (dw[s] for s in slots)])
    open(outp + ".mko", "wb").write(m.build())

    # ---- anim pack: template's pack shell, slots from the MKDA pack
    sec = T[tach][1]
    n_t = struct.unpack_from("<I", sec, 0x10)[0]
    srcitems = ces.nested_items(S[ach][1])[1]
    rep = {i: b"" for i in range(n_t - 1)}            # last item: keep (pack trailer)
    used = []
    for s, (t, x, b) in enumerate(srcitems):
        if b[:3] != b"MKA":
            continue
        try:
            d = anim_slot(s)
        except AssertionError:
            print("  anim slot %d (%s) skipped" % (s, mka_convert.name(b)))
            continue
        if d >= n_t - 1:
            continue
        rep[d] = mka_convert.retarget(b)
        used.append("%d->%d %s" % (s, d, mka_convert.name(b)))
    open(outp + "_anims.sec", "wb").write(mkd_model.rebuild_section(sec, rep))
    print("anims:", ", ".join(used))
    print("wrote %s.mko and %s_anims.sec" % (outp, outp))


if __name__ == "__main__":
    main()
