#!/usr/bin/env python3
"""Which g_game_info fields Armageddon's arena scripts read / write: follows dataref(&g_game_info) through
op 8 (address arithmetic: dst = base + off [+ idx*scale]) to op 7 loads / op 9 stores. Prints offset -> uses."""
import collections, os, sys
sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", x) for x in ("mka", "mkda", "ssf", "gc")]
import mka_arena, mk7_conv
if len(sys.argv) < 2:
    sys.exit("usage: mka_gameinfo.py <extracted Armageddon Xbox folder>")
M = sys.argv[1]
use = collections.defaultdict(list)
for k, c in mka_arena.ARENAS.items():
    p = os.path.join(M, "art", c.get("file", k) + ".ssf")
    if not os.path.exists(p):
        continue
    d = open(p, "rb").read()
    try:
        b, a = mka_arena.find_module(d, mka_arena.sections(d))
    except Exception:
        continue
    gi = [i + 1 for i, q in enumerate(a["procs"]) if q["name"] == "g_game_info"]
    if not gi:
        continue
    for f in a["funcs"]:
        reg = {}
        for w, n, h, args in mk7_conv.instructions(a, f):
            op = n if 0 < n < 0x18 else None
            if op == 0x12:
                r = f["refs"][args[1] & 0xFFFF] if args[1] >> 16 == 0x8000 and (args[1] & 0xFFFF) < len(f["refs"]) else 0
                if r & 0x80000000 and (r & 0x7FFFFFFF) in gi and args[1] >> 16 == 0x8000:
                    if args[5]:
                        use[args[3]].append("%s %s load%d" % (k, f["name"], args[5])); reg.pop(args[0], None)
                    else:
                        reg[args[0]] = args[3] if args[2] == 0xE else None
                else:
                    reg.pop(args[0], None)
            elif op == 8 and args[1] in reg:
                b0 = reg[args[1]]
                reg[args[0]] = None if b0 is None or args[2] != 0xE else b0 + args[3]
            elif op == 7 and args[1] in reg:
                b0 = reg[args[1]]
                use["?" if b0 is None else b0 + args[3]].append("%s %s load%d" % (k, f["name"], args[5]))
                reg.pop(args[0], None)
            elif op == 9 and len(args) > 1 and args[1] in reg:
                b0 = reg[args[1]]
                use["?" if b0 is None else b0 + (args[3] if len(args) > 3 else 0)].append("%s %s op9 %s" % (k, f["name"], args))
            elif op is not None and op not in (7, 8, 9, 0x12) and args:
                reg.pop(args[0], None)
            elif n and op is None:
                reg.pop(0, None)
for o in sorted(use, key=lambda x: (isinstance(x, str), x)):
    v = use[o]
    print(o if isinstance(o, str) else "+%d (0x%x)" % (o, o), len(v), "; ".join(sorted(set(x.split(" load")[0] for x in v))[:6]))
