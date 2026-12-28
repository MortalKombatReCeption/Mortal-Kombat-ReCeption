#!/usr/bin/env python3
"""unused_funcs.py <deception art dir> <default.xbe> [pack substring]: script functions in Deception's .ssf packs
that nothing seems to start. A function counts as used when
  - code in its module names it (add_special.ARG_KINDS "func" args: FF13, n43/44/45, n1234, n1235, n777/778;
    combo links n2 / n25 arg 0 and FF14 args 9 / 10),
  - a data proc names it (typedesc type 3 fields), or a data word is an AI move code 0x04000000 | func #,
  - an XBE special-move table starts it (tools/editor/data/stock_specials.json: kind 3 = main module,
    kind 2 = the fighter's style modules),
  - the XBE holds its name as a string (looked up by name, e.g. start / reload functions),
  - it is #1 / #2 of a module (start / reload).
Functions whose # is a kind-3 row of the hit-reaction table (0x3A30A0) are marked "(rx?)": those rows run
function # of the ATTACKER's main module. Results are leads, not proof (Konquest / cut-scene scripts can start
functions by name from other modules)."""
import os, re, struct, sys, json
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", d) for d in ("ssf", "mkda", "editor")]
import ces, mko, mko_write
from add_special import ARG_KINDS
from xbe_tables import Xbe

art, xbe_path = sys.argv[1], sys.argv[2]
want = sys.argv[3] if len(sys.argv) > 3 else ""
X = Xbe(xbe_path)
xstr = set(m.group().decode() for m in re.finditer(rb"[\x20-\x7e]{4,}", X.x))
FUNC_ARGS = {k for k, v in ARG_KINDS.items() if v == "func"} | {
    (2, 0), (25, 0),                  # combo links: n2 / n25 arg 0 hold the next hit's function #
    (0xFF000014, 9), (0xFF000014, 10)}  # attack attributes (FF14 block): the follow-up functions
rx = set()
for r in range(0x13A):
    kind, fn = X.u32(0x3A30A0 + 20 * r), X.u32(0x3A30A0 + 20 * r + 4)
    if kind == 3: rx.add(fn)
specials = json.load(open(os.path.join(HERE, "..", "editor", "data", "stock_specials.json")))
by_ssf = {}
for f in X.fighters():
    for s in (f["ssf"], f["alt_ssf"]):
        if s: by_ssf[s.lower()] = f["id"]


def modules(d):
    for k, (t, c) in enumerate(ces.top_chunks(d)):
        if c[:4] == b" CES" or len(c) < 0x20: continue
        h = struct.unpack_from("<8I", c, 0)
        if h[0] == 0 or h[0] > 5000 or h[6] > 5000 or sum(h[1:6]) + h[7] > len(c): continue
        try:
            m = mko_write.Module(c)
            if m.build() != bytes(c): continue
        except Exception:
            continue
        yield k, m


def used(m, ext):
    u = set(ext) | {1, 2}
    code = bytes(m.code)
    nf = len(m.funcs)
    for fi, (nm, cw, _) in enumerate(m.funcs):
        for w, nat, iid, args in mko.instructions(code, cw):
            if nat is None: break
            for i, a in enumerate(args):
                if (nat, i) in FUNC_ARGS and 0 < a <= nf: u.add(a)
    for p in range(1, len(m.procs) + 1):
        name, doff, widx, cnt = m.procs[p - 1]
        if not doff: continue
        try:
            desc, nfl, count = m.proc_desc(p)
        except Exception:
            continue
        types = desc[4:4 + nfl]
        n = nfl * cnt
        if 4 * (widx + n) > len(m.data): n = max(0, len(m.data) // 4 - widx)
        w = struct.unpack_from("<%dI" % n, m.data, 4 * widx)
        for k, v in enumerate(w):
            if nfl and types[k % nfl] == 3 and 0 < v <= nf: u.add(v)
    for v in struct.unpack_from("<%dI" % (len(m.data) // 4), m.data):
        if v >> 24 == 4 and 0 < (v & 0xFFFFFF) <= nf: u.add(v & 0xFFFFFF)
    for i, (nm, cw, _) in enumerate(m.funcs):
        if m.name(nm) in xstr: u.add(i + 1)
    return u


tot = 0
for fn in sorted(os.listdir(art)):
    if not fn.endswith(".ssf") or want not in fn: continue
    d = open(os.path.join(art, fn), "rb").read()
    try: mods = list(modules(d))
    except Exception: continue
    fid = by_ssf.get(fn.lower())
    sp = specials.get(str(fid), []) if fid is not None else []
    main_ext = {e["func"] for e in sp if e.get("kind") == 3}
    style_ext = {e["func"] for e in sp if e.get("kind") == 2}
    out = []
    for mi, (k, m) in enumerate(mods):
        ext = main_ext if mi == 0 else style_ext
        u = used(m, ext)
        for i, (nm, cw, _) in enumerate(m.funcs):
            if i + 1 not in u:
                out.append("    [%d] #%d %s%s" % (k, i + 1, m.name(nm), "  (rx?)" if mi == 0 and i + 1 in rx else ""))
    if out:
        tot += len(out)
        print("%s%s: %d" % (fn, "" if fid is None else " (fighter %d)" % fid, len(out)))
        print("\n".join(out))
print("total", tot, file=sys.stderr)
