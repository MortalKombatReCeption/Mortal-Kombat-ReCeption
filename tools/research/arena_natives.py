#!/usr/bin/env python3
"""arena_natives.py <orig/mkd> <out.json>: every script native Deception's arena / stage scripts use, from the
Xbox game only (no names from other versions; natives are named in docs/arena_engine/ from what their code does).

For each native: Xbox number, implementation address (native table 0x3F9CF0[n-1]), how many calls in which stage modules, the argument counts
seen and a few example argument lists (floats shown as floats). Stage modules = the stage table 0x3E4B00
(35 rows {pack descriptor, module name, title id, flags}), the module found in the pack by section name.
Also lists every function of every stage module (name, number) so arena scripts can be read.
Feeds docs/arena_engine/ (tools/research/arena_decompile.py)."""
import json, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(R, "tools", d) for d in ("ssf", "mkda", "editor")]
import ces, mko, mko_write
from xbe_tables import Xbe

def fmt(a):
    f = struct.unpack("<f", struct.pack("<I", a))[0]
    if a > 0x00800000 and 1e-4 < abs(f) < 1e6 and a != 0xBABABABA:
        return "%gf" % f
    return hex(a) if a > 9 else str(a)


def main():
    disc, out = sys.argv[1], sys.argv[2]
    X = Xbe(os.path.join(disc, "default.xbe") if os.path.exists(os.path.join(disc, "default.xbe")) else disc)
    stages = []
    for i in range(35):
        b = 0x3E4B00 + 16 * i
        pk, mn = X.u32(b), X.u32(b + 4)
        if not pk or not mn:
            continue
        ssf, secs = X.pack(pk)
        stages.append((i, ssf, X.str(mn), [s for s, _ in secs]))
    uses = {}
    modules = []
    seen = set()
    for sid, ssf, mod, secs in stages:
        path = os.path.join(disc, "art", ssf)
        if not os.path.exists(path):
            for f in os.listdir(os.path.join(disc, "art")):
                if f.lower() == ssf.lower():
                    path = os.path.join(disc, "art", f)
        if (ssf, mod) in seen or not os.path.exists(path):
            continue
        seen.add((ssf, mod))
        d = open(path, "rb").read()
        chunks = list(ces.top_chunks(d))
        k = next((i for i, s in enumerate(secs) if s.lower() == mod.lower()), None)
        if k is None or k >= len(chunks):
            continue
        try:
            m = mko_write.Module(chunks[k][1])
        except Exception:
            continue
        funcs = []
        for fi, (nm, cw, _) in enumerate(m.funcs):
            fname = m.name(nm)
            funcs.append(fname)
            for w, nat, iid, args in mko.instructions(bytes(m.code), cw):
                if nat is None:
                    break
                u = uses.setdefault(nat, {"calls": 0, "stages": {}, "argc": set(), "examples": [], "in": []})
                u["calls"] += 1
                u["stages"][mod] = u["stages"].get(mod, 0) + 1
                u["argc"].add(len(args))
                where = "%s:%s" % (mod[:-4], fname)
                if where not in u["in"]:
                    u["in"].append(where)
                ex = "%s: (%s)" % (fname, ", ".join(fmt(a) for a in args))
                if len(u["examples"]) < 4 and ex not in u["examples"]:
                    u["examples"].append(ex)
        modules.append({"stage": sid, "pack": ssf, "module": mod, "functions": funcs})
    # calls in every other pack's modules (fighters, menus, Konquest...): arena-only natives have 0
    other = {}
    stage_packs = set(ssf.lower() for _, ssf, _, _ in stages)
    for f in sorted(os.listdir(os.path.join(disc, "art"))):
        if not f.lower().endswith(".ssf") or f.lower() in stage_packs:
            continue
        try:
            chs = list(ces.top_chunks(open(os.path.join(disc, "art", f), "rb").read()))
        except Exception:
            continue
        for t, c in chs:
            if c[:4] == b" CES" or len(c) < 0x20:
                continue
            h = struct.unpack_from("<8I", c, 0)
            if h[0] == 0 or h[0] > 5000 or h[6] > 5000 or sum(h[1:6]) + h[7] > len(c):
                continue
            try:
                m = mko_write.Module(c)
                if m.build() != bytes(c):
                    continue
            except Exception:
                continue
            for nm, cw, _ in m.funcs:
                for w, nat, iid, args in mko.instructions(bytes(m.code), cw):
                    if nat is None:
                        break
                    other[nat] = other.get(nat, 0) + 1
    want = set(uses)
    res = []
    for n in sorted(want):
        if n >= 0xFF000000:
            nm = "core_%02X" % (n & 0xFF)
            addr = X.u32(0x3EEC60 + 4 * ((n & 0xFF) - 1)) if (n & 0xFF) else 0
        else:
            nm = "n%d" % n
            addr = X.u32(0x3F9CF0 + 4 * (n - 1)) if 0 < n <= 1700 else 0
        u = uses.get(n, {"calls": 0, "stages": {}, "argc": set(), "examples": [], "in": []})
        res.append({"native": n, "name": nm, "addr": addr,                     "calls": u["calls"], "stages": u["stages"], "argc": sorted(u["argc"]), "examples": u["examples"], "in": u["in"],
                    "other_calls": other.get(n, 0)})
    json.dump({"natives": res, "stages": modules}, open(out, "w"), indent=1)
    print("%d natives (%d used by stage scripts), %d stage modules" % (len(res), len(uses), len(modules)))


if __name__ == "__main__":
    main()
