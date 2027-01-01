"""mka_trap_natives.py <MKA Xbox folder>: every native used by the death-trap / level-transition code of the Armageddon
arenas (functions reachable from danger-zone callbacks and arena reaction slots), with how mka_arena_conv converts it."""
import sys, os, re, collections, struct
sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", x) for x in ("mka", "mkda", "ssf", "gc")]
import mk7, mk7_conv, mka_arena, mka_arena_conv
mka_arena_conv.arena_natives()
M = sys.argv[1]
use = collections.defaultdict(lambda: collections.Counter())
ROOT = {926, 735, 982, 912}


def fargs(n, args):
    v = mk7_conv.NAT.get(n)
    dn = v if isinstance(v, int) else (-v[1] if isinstance(v, tuple) and v[0] == "host" else None)
    if n == 0x13 and args:
        return [args[0]]
    return [x for j, x in enumerate(args) if dn is not None and mk7_conv.KINDS.get((dn, j)) == "func"], dn


for key in mka_arena.ARENAS:
    cfg = mka_arena.ARENAS[key]
    try:
        d = open(os.path.join(M, "art", cfg.get("file", key) + ".ssf"), "rb").read()
        big, a = mka_arena.find_module(d, mka_arena.sections(d))
    except Exception:
        continue
    F = a["funcs"]
    calls = collections.defaultdict(set)
    roots = set()
    for i, f in enumerate(F):
        for w, n, hi, args in mk7.ins(a, f):
            r = fargs(n, args)
            fs, dn = (r, None) if n == 0x13 else r
            for x in fs:
                if 0 < x <= len(F):
                    (roots.add(x) if dn in ROOT else calls[i + 1].add(x))
    seen, todo = set(), list(roots)
    while todo:
        k = todo.pop()
        if k in seen or not 0 < k <= len(F): continue
        seen.add(k); todo += list(calls[k])
    print("%s: %d trap functions" % (key, len(seen)), file=sys.stderr)
    for k in seen:
        for w, n, hi, args in mk7.ins(a, F[k - 1]):
            if n >= 0x18:
                use[n][key] += 1
print("%d natives" % len(use))
for n, c in sorted(use.items(), key=lambda t: -sum(t[1].values())):
    v = mk7_conv.NAT.get(n)
    print("%08x %-22s %4d  %s" % (n, v if not isinstance(v, int) else "mkd %d" % v, sum(c.values()), " ".join(sorted(c))))
