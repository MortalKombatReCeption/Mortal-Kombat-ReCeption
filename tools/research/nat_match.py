"""nat_match.py <MKA default.xbe> <Deception default.xbe> <natives.md> <out.json>: each Armageddon native the
arena study marks unknown (groups 1-4) -> best Deception native by code (wrapper + called functions, addresses
masked); writes best, score, runner-up"""
import json
import sys
import xbe_code as X

TABLES = {1: (0x565514, 0), 2: (0x565D48, -1), 3: (0x566530, -1), 4: (0x566EA0, -1)}


def main(a):
    A, D = X.Xbe(a[0]), X.Xbe(a[1])
    names = json.load(open(__file__.rsplit("/", 2)[0] + "/mka/mkd_native_names.json"))
    un = []
    for l in open(a[2]):
        if "unknown" in l:
            un.append(int(l.split("|")[1].strip(), 16))
    dsig = {}
    for n in range(1, 1701):
        fa = D.u32(0x3F9CF0 + 4 * (n - 1))
        if fa and D.is_code(fa):
            dsig[n] = X.deep(D, fa)
    out = {}
    for w in un:
        g = w >> 24
        if g not in TABLES:
            continue
        t, adj = TABLES[g]
        fa = A.u32(t + 4 * ((w & 0xFFFF) + adj))
        if not fa or not A.is_code(fa):
            continue
        s = X.deep(A, fa)
        sc = sorted(((X.similar(s, v), n) for n, v in dsig.items() if abs(len(v) - len(s)) < max(8, len(s))),
                    reverse=True)[:3]
        out["%#x" % w] = {"fn": "%#x" % fa, "len": len(s),
                          "best": [(n, names.get(str(n), "?"), round(r, 3)) for r, n in sc]}
        print("%#x" % w, out["%#x" % w]["best"][:2], flush=True)
    json.dump(out, open(a[3], "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
