#!/usr/bin/env python3
"""Kreate-a-Fighter library for the in-game builder (src/recomp/kreate.inc.c).

  kreate_lib.py <Armageddon Xbox folder> <mod dir>

<mod>/files/kreate/parts.txt   the menus: categories, parts, colours, stances, attacks (one line each, fields split by |)
<mod>/files/kreate/parts.bin   what they point at (offset,size): meshes with their colour masks, animations
<mod>/files/kreate/src/        the disc files a finished fighter is made from (cap.ssf, misc_anims_list.ssf, default.xbe)

parts.txt lines
  cat|<m or f>|<key>|<title>|<may be empty 0/1>        the `part` lines after it belong to it
  part|<label>|<bits: 1 S, 2 M, 4 L>|<S>|<M>|<L>|<colour 1>|<colour 2>    S/M/L = name:offset,size or empty; colours RRGGBB
  arm / leg|<m or f>|<whole>|<upper>|<lower>           the bare skin between clothes, same blob notation
  pal|<256 x RRGGBB>                                   16 hues x 16 shades
  stance|<label>|<offset,size>
  attack|<list number>|<label>|<function>|<offset,size>
  special|..., fatality|..., harakiri|..., voice|...    copied from kreate_moves.txt
Mesh blob (little-endian): "KPM1", vertices, indices, materials, textures, reserved x3;
  materials: texture, first index, index count, flags (1 = see-through); textures: w, h, offset of the picture in the blob;
  vertices 32 bytes: position 3 f32, normal 3 i8 + 0, uv 2 f32, joints 4 u8 (standard joint number; 0x80 + n = face bone n), weights 4 u8;
  indices u16, triangles; picture: 256 x u32 palette (0xAARRGGBB, a colour mask: G = skin, R = colour 1, B = colour 2), w*h bytes."""
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf", "editor")]
import cap_body            # noqa: E402
import cap_fighter as cf   # noqa: E402
import cap_lib             # noqa: E402
import khameleon as kh     # noqa: E402
import mkd_geo             # noqa: E402
import mkd_model           # noqa: E402
import mkda_tex            # noqa: E402
import mkx                 # noqa: E402

CATS = [("face", "FACE", 0), ("hair", "HAIR", 0), ("helmet", "HELMET", 1), ("head_accessory", "HEAD EXTRA", 1),
        ("torso", "TORSO", 0), ("glove", "GLOVES", 0), ("pants", "PANTS", 0), ("boot", "BOOTS", 0), ("belt", "BELT", 1),
        ("rag", "LOWER EXTRA", 1), ("chest_accessory", "CHEST EXTRA", 1), ("arm_accessory", "ARM EXTRA", 1), ("leg_accessory", "LEG EXTRA", 1)]
BARE = {"m": (("MARM_SW", "MARM_SE", "MARM_EW"), ("MLEG_TA", "MLEG_TK", "MLEG_KA")),
        "f": (("HFM_ARMSW", "HFM_ARMSE", "HFM_ARMEW"), ("FLEGS2", "FLEGS1", "FLEGS0"))}
PAL_AT = b"\x00\x00\x00\xff\x30\x05\x00\xff\x32\x0d\x00\xff\x39\x1d\x00\xff"     # the colour table in the executable


def strings(cap):
    m = cap.module("cap_strings_eng.mko")
    ty, rows, refs = kh.rows7(m, "string_list")
    return [cf.cstr(m, refs, r[0]) for r in rows]


def part_rows(cap, name):
    m = cap.module("cap_parts.mko")
    ty, rows, refs = kh.rows7(m, name)
    return [(r[1], cf.cstr(m, refs, r[2]), r[4], (r[6], r[7]), (r[8], r[9])) for r in rows]


def palette(mka):
    b = open(os.path.join(mka, "default.xbe"), "rb").read()
    at = b.find(PAL_AT)
    if at < 0:
        raise SystemExit("no colour table in this default.xbe")
    return [v & 0xFFFFFF for v in struct.unpack_from("<256I", b, at)]


def strip_tris(s):
    out = []
    for i in range(len(s) - 2):
        a, b, c = s[i:i + 3]
        if a != b and b != c and a != c:
            out += (b, a, c) if i & 1 else (a, b, c)
    return out


def texture(x):
    """-> (w, h, 256 colours, w*h indices)"""
    q = mkda_tex.decode_mkd(x)
    w, h = q["w"], q["h"]
    rgba = mkd_geo.texture_rgba(x)
    px = bytes(rgba[2] if isinstance(rgba, tuple) else rgba)
    pal, idx, out = {}, [], bytearray(w * h)
    for k, c in enumerate(struct.unpack("<%dI" % (w * h), px)):
        i = pal.get(c)
        if i is None:
            i = pal[c] = len(idx)
            idx.append(c)
        out[k] = i if i < 256 else 0
    if len(idx) > 256:
        raise ValueError("%d colours" % len(idx))
    pal = [(c & 0xFF00FF00) | (c >> 16 & 0xFF) | (c & 0xFF) << 16 for c in idx]      # RGBA bytes -> 0xAARRGGBB
    return w, h, pal + [0] * (256 - len(pal)), bytes(out)


def mesh(item, texs, mnodes):
    g = cap_body.part_geo(item)
    nm = mkd_model.node_map(mkd_model.hanim_nodes(item), mnodes)
    ids = [n[0] & 0xFF if n[0] & 0xF000 else 0x80 | n[0] & 0x7F for n in mnodes]          # 0x80 + n = the face's own bones
    names, pics, mats, idx = [], [], [], []
    for t, iname, b in texs:
        x = mkx.texture(b)
        names.append(cap_body.tex_name(x))
        pics.append(x)
    used, tex = {}, []
    for mi, s in sorted(g.meshes, key=lambda m: m[0]):
        m = g.mats[mi]
        tn = m["tex"] or ""
        if "stump" in tn or tn not in names:          # closes a cut: only seen after dismemberment
            continue
        if tn not in used:
            used[tn] = len(tex)
            tex.append(texture(pics[names.index(tn)]))
        tri = strip_tris(s) if getattr(g, "strip", True) else list(s)
        if tri:
            mats.append((used[tn], len(idx), len(tri), 0))
            idx += tri
    v = bytearray()
    for k in range(len(g.pos)):
        bw = sorted(((w, ids[nm[b]]) for b, w in zip(g.bidx[k], g.bw[k]) if w > 0), reverse=True)[:4] or [(1.0, 0)]
        t = sum(w for w, b in bw)
        q = [int(255 * w / t + 0.5) for w, b in bw]
        q[0] += 255 - sum(q)
        bw += [(0, 0)] * (4 - len(bw))
        q += [0] * (4 - len(q))
        n = [max(-127, min(127, int(round(127 * c)))) for c in g.nrm[k]]
        v += struct.pack("<3f3bx2f4B4B", *g.pos[k], *n, *g.uv[0][k], *[b for w, b in bw], *q)
    ib = struct.pack("<%dH" % len(idx), *idx)
    ib += bytes(-len(ib) % 4)
    at = 32 + 16 * len(mats) + 12 * len(tex) + len(v) + len(ib)
    tt, pd = b"", b""
    for w, h, pal, px in tex:
        tt += struct.pack("<3I", w, h, at + len(pd))
        pd += struct.pack("<256I", *pal) + px
    return struct.pack("<4s7I", b"KPM1", len(g.pos), len(idx), len(mats), len(tex), 0, 0, 0) + \
        b"".join(struct.pack("<4I", *m) for m in mats) + tt + bytes(v) + ib + pd


def _job(a):
    try:
        return a[0], mesh(*a[1:]), ""
    except (ValueError, KeyError, IndexError) as e:
        return a[0], None, "%s: %s" % (type(e).__name__, e)


def run_jobs(jobs):
    """meshes are independent of each other: one process per core (two on small machines)"""
    try:
        import multiprocessing as mp
        with mp.get_context("fork").Pool(max(1, min(6, (os.cpu_count() or 2) - 1))) as p:
            return {n: (b, e) for n, b, e in p.imap_unordered(_job, jobs, 8)}
    except (ImportError, ValueError, OSError):              # no fork (Windows) or no semaphores
        return {n: (b, e) for n, b, e in map(_job, jobs)}


def build(mka, mod, log=print):
    cap = cap_lib.Cap(mka)
    text, pal = strings(cap), palette(mka)
    d = os.path.join(mod, "files", "kreate")
    os.makedirs(os.path.join(d, "src", "art"), exist_ok=True)
    have = {}
    for s in cap.names:
        if s.startswith(("hmm_", "hfm_")):
            its = cap.items(s)
            tx = [x for x in its if x[0] == 3]
            for t, n, b in its:
                if t == 4 and n not in have:
                    f, l = struct.unpack_from("<2I", b, 0)
                    have[n] = (b, tx[f:l + 1])
    out, at, lines, bad = open(os.path.join(d, "parts.bin"), "wb"), 0, ["pal|" + ",".join("%06X" % c for c in pal)], 0

    def put(b):
        nonlocal at
        b += bytes(-len(b) % 4)
        out.write(b)
        at += len(b)
        return "%d,%d" % (at - len(b), len(b))

    def rgb(c):
        return "%06X" % (pal[16 * min(c[1], 15) + c[0]] if c[0] < 16 else 0x808080)
    for sex, p in (("m", "hmm_"), ("f", "hfm_")):
        body = "MTRS_KARATEGI" if sex == "m" else "FTRS_FNONE"
        master = min((have[n][0] for n in have if n.startswith(body[:5])),
                     key=lambda b: sum(1 for i in mkd_model.hanim_nodes(b) if i[0] & 0x2000))
        mnodes = [n for n in mkd_model.hanim_nodes(master)]
        done, want = {}, set(BARE[sex][0] + BARE[sex][1])
        for key, title, opt in CATS:
            for sid, pat, bits, c1, c2 in part_rows(cap, p + key):
                want |= {pat.replace("%", z) for z in ("S", "M", "L", "")}
        made = run_jobs([(n, have[n][0], have[n][1], mnodes) for n in sorted(want) if n in have])

        def blob(n):
            nonlocal bad
            if n not in have:
                return ""
            if n not in done:
                b, err = made[n]
                if err:
                    log("  %s left out: %s" % (n, err))
                    bad += 1
                done[n] = n + ":" + put(b) if b else ""
            return done[n]
        for key, title, opt in CATS:
            lines.append("cat|%s|%s|%s|%d" % (sex, key, title, opt))
            seen = {}
            for sid, pat, bits, c1, c2 in part_rows(cap, p + key):
                if not pat:
                    continue
                v = []
                for k, z in enumerate("SML"):
                    n = pat.replace("%", z)
                    hit = blob(n) if bits >> k & 1 else ""
                    v.append(hit)
                if not any(v):
                    v[0] = blob(pat.replace("%", "")) or blob(pat.replace("%", "S"))
                bits = sum(1 << k for k in range(3) if v[k])
                if not bits:
                    continue
                name = text[sid] if sid < len(text) and text[sid] else pat.split("_")[1].strip("%")
                seen[name] = seen.get(name, 0) + 1
                if seen[name] > 1:
                    name += " %d" % seen[name]
                lines.append("part|%s|%d|%s|%s|%s|%s|%s" % ((name.replace("|", "/"), bits) + tuple(v) + (rgb(c1), rgb(c2))))
        for w, ns in zip(("arm", "leg"), BARE[sex]):
            lines.append("%s|%s|%s" % (w, sex, "|".join(blob(n) for n in ns)))
    mv = cf.Moves(cap)
    st = mv.anims("hth_stance_anims.sec")
    for i, n in enumerate(mv.stances):
        if n in ("FATALITY", "NOOB SMOKE") or st[10 * i][2][:3] != b"MKA":
            continue
        lines.append("stance|%s|%s" % (n, put(mkx.anim(st[10 * i][2]))))
    dup = {}
    for a in mv.attacks:
        if a[0] > 12 or a[4] != -1 or not a[2]:                # attacks with weapons need a weapon
            continue
        try:
            an = mv.anim(a)
        except (IndexError, ValueError):
            continue
        if an[:3] == b"MKA" and (a[0], a[2]) not in dup:
            dup[a[0], a[2]] = 1
            lines.append("attack|%d|%s|%s|%s" % (a[0], a[2], a[3], put(an)))
    out.close()
    lines += [x.strip() for x in open(os.path.join(HERE, "kreate_moves.txt")) if x.strip() and x[0] != ";"]
    open(os.path.join(d, "parts.txt"), "w").write("\n".join(lines) + "\n")
    for f in ("default.xbe", "art/cap.ssf", "art/misc_anims_list.ssf"):
        shutil.copyfile(os.path.join(mka, f), os.path.join(d, "src", f))
    n = [sum(x.startswith(k) for x in lines) for k in ("part|", "stance|", "attack|")]
    log("Kreate-a-Fighter parts: %d parts, %d stances, %d attacks, %.0f MB%s" % (*n, at / 1e6, ", %d left out" % bad if bad else ""))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    build(*sys.argv[1:])
