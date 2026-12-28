#!/usr/bin/env python3
"""Translate MK: Deadly Alliance fighter special-move scripts (top chunk 3 of artxbox/<x>.ssf) into
functions of an MKD fighter's main module, for Deception's built-in MKDA fighters (ids 30-40,
art/mkda_<x>.ssf), whose main modules only have start/reload.

usage: builtin_specials.py [--n135=6=func,7=func] [--native=99=20] [--n107=6=22,...] [--reactions=r_x,r_y] [--bones=58,59] [--snd=cyrax:0x7600] <mkd fighter.ssf> <mkda fighter.ssf> <out.ssf> <func> [<func> ...]
  Functions reached through labels (miss / blocked / hit callbacks, jumps) are added too.
  --bones: extra bone slots whose anim tracks are kept (default: body 0-25 only), e.g. Cyrax's chest doors.
  --snd=<source>:<mod sound base>: n61(sound) -> n162(sound'), see mkda_sounds.py.
  Prints `<name> = #<function number>` for roster.ini `special =` lines.

Rules = how Midway converted Jax's, Kung Lao's and Raiden's specials (compare
mkda_jax.ssf / mkda_kunglao.ssf / mkda_rayden.ssf with MKDA jax/kunglao/rayden chunk 3):
  n117(anim, 7 args)  -> n30(anim', same)        (inline attack definition, no attributes proc)
  n138(7 args)        -> n239(same) + n1167      (hit phase)
  n139(8 args) second hit of the same attack -> n239(first 7) + n1167
  n140(7 args)        -> n239(same) + n1167      (guess: same shape as n138; Cage/Sonya/Quan Chi)
  n72/n73/n74(label)  -> n1165 once, then n43/n44/n45(function #)   (miss / blocked / hit)
  n1(label) -> n2(function #); n8(6) -> n12(same); n7(a,b,c,d) -> n12(a,b,a,b,c,d)
  n9/n57 -> n14/n34 and n100/n101 -> n27 with the anim remapped; n106 -> n210, n91 -> n197,
  n125 -> n173, n128 -> n169, n107(x) -> n211(x) when the engine routine exists in MKD,
  other renames from style_translate.RENAME. Dropped: n164 n177 n171 n61 (sound ids differ) n135
  (MKDA engine projectile/effect spawns) n96 n95 n82 n94 n66 n120 n38 n3 n5 n175 n216.
Animations: MKDA ids 0x190+slot of chunk 10 (special anims). Midway already converted most of them
into the fighter's main anim section (same names, other slots; TW_ became THW_); the rest are
converted (MKA1 -> MKA3) into free slots of that section. MKD id = 0x190 + slot.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf")]
import ces            # noqa: E402
import mkda_vm        # noqa: E402
import mkda_sounds    # noqa: E402
import mko_write      # noqa: E402
import mka_convert    # noqa: E402
import mkd_model      # noqa: E402
import add_special    # noqa: E402
import style_translate as st   # noqa: E402
import reactions      # noqa: E402

DROP = {164, 177, 171, 61, 135, 96, 95, 82, 94, 66, 120, 38, 3, 5, 175, 216, 86, 143, 142}
ANIM0 = {9: 14, 57: 34, 100: 27, 101: 27, 59: 36}   # 59 (anim, 3, blend, start frame) = MKD n36
REN = dict(st.RENAME)
REN.update({106: 210, 91: 197, 125: 173, 128: 169, 8: 12})
HIT = {138, 140}
CALLBACK = {72: 43, 73: 44, 74: 45}


def anim_name(b):
    return mka_convert.name(b).lower()


def main():
    a = sys.argv[1:]
    if len(a) < 4:
        raise SystemExit(__doc__)
    n135 = {}                      # --n135 6=start_x,7=start_y : MKDA n135(x) -> FF13 (start child task)
    natmap = {}                    # --native 99=20 : MKDA native -> MKD (host) native, same args
    n107map = {}                   # --n107 6=22,7=22 : MKDA n107(x) -> MKD (host) native(x)
    restore = []                   # --reactions=r_a,r_b : MKDA reactions Deception removed -> functions here
    bones, snd = set(), {}
    while a and a[0].startswith("--"):
        opt, val = a.pop(0).split("=", 1)
        if opt == "--reactions":
            restore = val.split(",")
            continue
        if opt == "--bones":
            bones = {int(x_, 0) for x_ in val.split(",")}
            continue
        if opt == "--snd":
            who, base = val.split(":")
            snd.update(mkda_sounds.id_map(who, int(base, 0)))
            continue
        for kv in val.split(","):
            x_, f_ = kv.split("=")
            if opt == "--n135":    # with a function already in the MKD module (e.g. added by add_special: Cyrax's bombs)
                n135[int(x_, 0)] = f_.strip()
            elif opt == "--native":
                natmap[int(x_, 0)] = int(f_, 0)
            elif opt == "--n107":
                n107map[int(x_, 0)] = int(f_, 0)
            else:
                raise SystemExit("unknown option " + opt)
    mkd_p, mkda_p, out_p, want = a[0], a[1], a[2], a[3:]
    d = open(mkd_p, "rb").read()
    src = open(mkda_p, "rb").read()
    S = ces.top_chunks(src)
    # fighter script = the first kind-7 chunk (3, or 2 for fighters without a weapon chunk: Moloch, Blaze)
    sk = next(k for k, (kind, c) in enumerate(S) if kind == 7)
    mm = mkda_vm.parse(S[sk][1])
    # special anims chunk: the first kind-8 anim pack after the scripts (10, or 9 without a weapon)
    ach = next(k for k in range(sk + 6, len(S)) if S[k][1][:4] == b" CES" and
               any(b[:3] == b"MKA" for t, x, b in ces.nested_items(S[k][1])[1]))
    sitems = ces.nested_items(S[ach][1])[1]
    mk, m = add_special.main_module(d)
    ak = add_special.main_anims(d, mk)
    tops = ces.top_chunks(d)
    sec = tops[ak][1]
    items = ces.nested_items(sec)[1]
    have = {}
    for i, (t, x, b) in enumerate(items):
        if b[:3] == b"MKA":
            have.setdefault(anim_name(b), i)
    free = [i for i, (t, x, b) in enumerate(items[:-1]) if len(b) == 0]
    print("MKD main module chunk %d (%d functions), anims chunk %d (%d slots, %d free); MKDA anims chunk %d"
          % (mk, len(m.funcs), ak, len(items), len(free), ach))

    rep = {}
    amap = {}

    def anim(x):
        if x < 0x190:
            return x                     # shared/generic anim id
        if x in amap:
            return amap[x]
        s = x - 0x190
        b = sitems[s][2]
        if b[:3] != b"MKA":
            raise SystemExit("MKDA anim 0x%x is not an animation" % x)
        n = anim_name(b)
        for cand in (n, n.replace("tw_", "thw_", 1)):
            if cand[:19] in {k[:19] for k in have}:
                slot = next(v for k, v in have.items() if k[:19] == cand[:19])
                print("  anim 0x%x %s -> Midway's slot %d" % (x, n, slot))
                break
        else:
            slot = free.pop(0)
            rep[slot] = mka_convert.retarget(b, keep=lambda k: k < 26 or k in bones or k >= 0x10000)
            have[n] = slot
            print("  anim 0x%x %s -> converted into free slot %d" % (x, n, slot))
        amap[x] = 0x190 + slot
        return amap[x]

    names = [n for n, w in mm["funcs"]]
    start = {w: n for n, w in mm["funcs"]}
    # functions to translate: requested + label targets, transitively
    order, todo = [], list(want)
    while todo:
        n = todo.pop(0)
        if n in order:
            continue
        if n not in names:
            raise SystemExit("MKDA module has no function %s (has %s)" % (n, ", ".join(names)))
        order.append(n)
        w = dict(mm["funcs"])[n]
        for ww, nat, fl, args in mkda_vm.instructions(mm["code"], w):
            if nat in CALLBACK or nat == 1:
                todo.append(start[args[0]])
    first = len(m.funcs) + 1
    fnum = {n: first + i for i, n in enumerate(order)}

    for n in order:
        w = dict(mm["funcs"])[n]
        code, cb_open, pend1167, armed = [], False, False, False
        for ww, nat, fl, args in mkda_vm.instructions(mm["code"], w):
            if nat is None:
                break
            if nat not in CALLBACK:
                cb_open = False
                if pend1167:
                    code += st.ins(1167, [])
                    pend1167 = False
            if nat == 135 and args[0] in n135:
                fi_ = m.func_index(n135[args[0]])
                if not fi_:
                    raise SystemExit("--n135: the module has no function " + n135[args[0]])
                code += st.ins(0xFF000013, [fi_])
                print("  %s: n135(%d) -> FF13 %s (#%d)" % (n, args[0], n135[args[0]], fi_))
                continue
            if nat in natmap:
                code += st.ins(natmap[nat], args)
                print("  %s: n%d %s -> host native %d" % (n, nat, args, natmap[nat]))
                continue
            if nat == 107 and args[0] in n107map:
                code += st.ins(n107map[args[0]], args)
                print("  %s: n107(0x%x) -> host native %d" % (n, args[0], n107map[args[0]]))
                continue
            if nat == 61 and args[0] in snd:
                code += st.ins(162, [snd[args[0]]])
                continue
            if nat in DROP:
                print("  %s: n%d %s dropped" % (n, nat, args))
                continue
            if nat == 117:
                code += st.ins(30, [anim(args[0])] + args[1:])
                armed = True
            elif nat in HIT or nat == 139:
                # n239 starts the attack window, n1167 re-arms the attack for another hit (fighter
                # +0x1BC = 3; n239 only tests for contact while it is -1 or 3). Callbacks right after an
                # MKDA n138/n140 (n72/73/74) must be registered between the two, as in Deception's own
                # scripts (kira_ball: 239, 1165, 44, 45). An on-hit callback with a hit of its own runs
                # before the parent's n1167, so it re-arms first (Hsu Hao kahn_foot_yes)
                if not armed:
                    code += st.ins(1167, [])
                    armed = True
                code += st.ins(239, args[:4] + [reactions.rx(args[4], print, n)] + args[5:7])
                pend1167 = True
                continue
            elif nat in CALLBACK:
                if not cb_open:
                    code += st.ins(1165, [])
                    cb_open = True
                code += st.ins(CALLBACK[nat], [fnum[start[args[0]]]])
                continue
            elif nat == 1:
                code += st.ins(2, [fnum[start[args[0]]]])
            elif nat == 7:
                p, q, r, s_ = args
                code += st.ins(12, [p, q, p, q, r, s_])
            elif nat in ANIM0:
                code += st.ins(ANIM0[nat], [anim(args[0])] + args[1:])
            elif nat == 107:
                if st.engine_ok(args[0]):
                    code += st.ins(211, args)
                else:
                    print("  %s: n107(0x%x) engine routine missing in MKD, dropped" % (n, args[0]))
            elif nat in REN:
                code += st.ins(REN[nat], args)
            else:
                raise SystemExit("%s: MKDA native n%d %s has no rule" % (n, nat, args))
        if pend1167:
            code += st.ins(1167, [])
        f = m.add_func(n, code + [0], 0)
        assert f == fnum[n]
        print("  %s = #%d (%d words)" % (n, f, len(code) + 1))

    if restore:
        # victim-side scripts from MKDA's shared module, started by MKD reaction rows of kind 3
        # (roster.ini `reaction =`)
        misc = os.path.join(os.path.dirname(os.path.abspath(mkda_p)), "misc_anims_list.ssf")
        rc = reactions.translate(misc, os.path.join(HERE, "..", "..", "orig", "mkd", "art", "misc_anims_list.ssf"), restore)
        for n in restore:
            row = [r for r, x in reactions.RESTORABLE.items() if x == n]
            print("  reaction %s = #%d (MKD row 0x%x)" % (n, m.add_func(n, rc[n], 0), row[0] + 0x28))

    repl = {mk: m.build()}
    if rep:
        repl[ak] = mkd_model.rebuild_section(sec, rep)
    open(out_p, "wb").write(mkd_model.rebuild_ssf(d, repl))
    print("wrote", out_p)
    for n in want:
        print("%s = #%d" % (n, fnum[n]))


if __name__ == "__main__":
    main()
