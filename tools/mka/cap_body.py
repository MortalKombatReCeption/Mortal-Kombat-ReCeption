#!/usr/bin/env python3
"""Join body parts of Armageddon's Kreate-a-Fighter (cap_lib.py) into one Deception body section.

A body is a list of parts by name (face, hair or helmet, torso, gloves, pants, boots, arms, legs, + extras).
All parts share one skeleton in a T pose; hair, cloth and breast parts add bones (0x2001..). Two parts can use the
same number for different bones, so extra bones are dropped here and their vertices follow the nearest body bone.
Faces are plain RenderWare geometry with 21 expression shapes; the first one (neutral) is used.
Textures are colour masks: green = skin, red = colour 1, blue = colour 2, brightness = shading. bake() makes the
picture for the chosen colours.

usage: cap_body.py <MK: Armageddon Xbox folder> <out.sec> <PART[:colour1[:colour2]]>... [--skin RRGGBB]
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("editor", "gc", "mkda", "ssf")]
import add_special   # noqa: E402
import cap_lib       # noqa: E402
import mkd_geo       # noqa: E402
import mkd_model     # noqa: E402
import mkda_rw       # noqa: E402
import mkda_tex      # noqa: E402
import mkx           # noqa: E402

SKIN = (222, 170, 132)
GREY = (128, 128, 128)
FEMALE_FACE = (0x1010, 0x1010, 1, 8, 3, 4, 5, 7, 2)      # head, head, jaw, eye lid, mouth corner, lips, lid, corner


def face_geo(b):
    """a face / helmet part: standard geometry, expression shape 0"""
    top = mkda_rw.chunks(b, 8, len(b))[0]
    gl = [c for c in mkda_rw.chunks(b, top[1], top[1] + top[2]) if c[0] == 0x1A][0]
    go = [c for c in mkda_rw.chunks(b, gl[1], gl[1] + gl[2]) if c[0] == 0x0F][0]
    p = go[1] + 12
    ssz = struct.unpack_from("<I", b, go[1] + 4)[0]
    fmt, ntri, nv, nmorph = struct.unpack_from("<4I", b, p)
    if fmt >> 24:
        raise ValueError("native face")
    g = mkda_rw.Geo()
    g.plain = True
    q = p + 16
    if fmt & 8:
        q += 4 * nv
    g.uv = [[struct.unpack_from("<2f", b, q + 8 * i) for i in range(nv)]]
    q += 8 * nv * max(1, (fmt >> 16) & 0xFF) + 8 * ntri
    hv, hn = struct.unpack_from("<2I", b, q + 16)
    if hv != 1 or hn != 1:
        raise ValueError("morph target header %d %d" % (hv, hn))
    def skip(o):                                     # arrays start at 16 byte steps; the gap says PAD16PAD1...
        while all(c in b"PAD16" for c in b[o:o + 4]):
            o += 4
        return o
    q = skip(q + 24)
    g.pos = [struct.unpack_from("<3f", b, q + 12 * i) for i in range(nv)]
    q = skip(q + 12 * nv)
    g.nrm = [struct.unpack_from("<3f", b, q + 12 * i) for i in range(nv)]
    if max(abs(sum(c * c for c in n) - 1) for n in g.nrm) > 0.1:
        raise ValueError("face normals not found")
    g.nv = nv
    e = p + ssz
    rest = mkda_rw.chunks(b, e, go[1] + go[2])
    ml = [c for c in rest if c[0] == 8][0]
    g.mats = mkda_rw.parse_material_list(b, ml[1], ml[2])
    ext = [c for c in rest if c[0] == 3][0]
    for t, o, sz, v in mkda_rw.chunks(b, ext[1], ext[1] + ext[2]):
        if t == 0x50E:
            fl, nm, tot = struct.unpack_from("<3I", b, o)
            r = o + 12
            g.meshes = []
            for _ in range(nm):
                ni, mi = struct.unpack_from("<2I", b, r)
                g.meshes.append((mi, list(struct.unpack_from("<%dI" % ni, b, r + 8))))
                r += 8 + 4 * ni
            if fl != 1:        # triangle list
                g.meshes = [(mi, s) for mi, x in g.meshes for s in (x[k:k + 3] for k in range(0, len(x), 3))]
        elif t == 0x116:
            nb, nu, mw, _ = b[o:o + 4]
            r = o + 4 + nu
            used = list(b[o + 4:r])          # the vertices count along this list of bones
            if used == list(range(nu)):      # the women's faces: an empty list (0, 1, 2...), bones found by place
                at = {n[0] & 0xFFFF: i for i, n in enumerate(mkd_model.hanim_nodes(b))}
                if nu > len(FEMALE_FACE):
                    raise ValueError("face with %d unknown bones" % nu)
                used = [at[x] for x in FEMALE_FACE]
            g.bidx = [tuple(used[k] if k < nu else 0 for k in b[r + 4 * i:r + 4 * i + 4]) for i in range(nv)]
            r += 4 * nv
            g.bw = [struct.unpack_from("<4f", b, r + 16 * i) for i in range(nv)]
            r += 16 * nv
            g.invmat = [b[r + 64 * i:r + 64 * i + 64] for i in range(nb)]
    return g


def native_geo(b):
    """every other part: Deception's own native layout (stride 86); expects the decode of mkd_geo.Body"""
    B = mkd_geo.Body.__new__(mkd_geo.Body)
    _decode(B, b)
    return B.geo


def _decode(B, it):
    import types
    # Body.__init__ reads a pack; give it the item directly
    src = types.SimpleNamespace(it=it)
    tc, ni, ti = mkd_geo.ces.top_chunks, mkd_geo.ces.nested_items, mkd_geo.texture_items
    try:
        mkd_geo.ces.top_chunks = lambda s: [(0, b"")]
        mkd_geo.ces.nested_items = lambda s: (0, [(4, "X", src.it)])
        mkd_geo.texture_items = lambda s: {}
        mkd_geo.Body.__init__(B, b"", 0, 0)
    finally:
        mkd_geo.ces.top_chunks, mkd_geo.ces.nested_items, mkd_geo.texture_items = tc, ni, ti


def part_geo(b):
    try:
        return native_geo(b)
    except ValueError:
        return face_geo(b)


def bake(img, skin, c1, c2, gain=1.15):
    """colour mask -> picture; full green = the skin colour as given"""
    from PIL import Image                            # (no numpy: the game's AppImage has only Pillow)
    r, g, b = img.convert("RGB").split()
    chans = []
    # the masks are on average well below full brightness; gain brings them to normal texture brightness
    for k in range(3):
        fr, fg, fb = ([v * c[k] * gain / 255.0 for v in range(256)] for c in (c1, skin, c2))
        chans.append(bytes(min(255, int(fr[x] + fg[y] + fb[z])) for x, y, z in zip(r.tobytes(), g.tobytes(), b.tobytes())))
    return Image.merge("RGB", [Image.frombytes("L", img.size, c) for c in chans]).convert("RGBA")


def find_parts(cap, names):
    """{part name: (section, first texture items)} looked up over all part sections"""
    want, out = set(names), {}
    for s in cap.names:
        if not s.startswith(("hmm_", "hfm_")):
            continue
        its = cap.items(s)
        for t, n, b in its:
            if t == 4 and n in want and n not in out:
                f, l = struct.unpack_from("<2I", b, 0)
                tex = [x for x in its if x[0] == 3]
                out[n] = (b, tex[f:l + 1])
    miss = want - set(out)
    if miss:
        raise KeyError("parts not found: " + ", ".join(sorted(miss)))
    return out


def tex_name(b):
    return b[1:1 + b[0]].decode("latin1")


def rows(im):
    px = list(im.getdata())
    return [px[k:k + im.width] for k in range(0, len(px), im.width)]


def build(cap, parts, template_sec, skin=SKIN, log=print, tex_template=None, reflect="REFLECTM"):
    """parts = [(name, colour1, colour2)] -> body section (COSTUME + textures) for a Deception pack.
    template_sec: a Deception body section whose items we replace"""
    import gc_tex
    from PIL import Image
    P = find_parts(cap, [p[0] for p in parts])
    src = {n: part_geo(P[n][0]) for n, _, _ in parts}
    # master skeleton: the plain body bones, in the order of a part without extra ones
    master = None
    for n, _, _ in parts:
        if getattr(src[n], "plain", False):       # faces have no native mesh to use as template
            continue
        ids = [x[0] & 0xFFFF for x in mkd_model.hanim_nodes(P[n][0])]
        k = sum(1 for i in ids if i & 0x2000)
        if master is None or k < master[0]:
            master = (k, P[n][0], n)
    mitem = master[1]
    mnodes = mkd_model.hanim_nodes(mitem)
    G = mkda_rw.Geo()
    G.pos, G.nrm, G.uv, G.bidx, G.bw, G.meshes, G.mats = [], [], [[]], [], [], [], []
    texs, used = [], {}
    for n, c1, c2 in parts:
        g, item = src[n], P[n][0]
        nm = mkd_model.node_map(mkd_model.hanim_nodes(item), mnodes)
        base, mbase = len(G.pos), len(G.mats)
        G.pos += g.pos
        G.nrm += g.nrm
        G.uv[0] += g.uv[0]
        G.bidx += [tuple(nm[k] if w > 0 else 0 for k, w in zip(bi, bw)) for bi, bw in zip(g.bidx, g.bw)]
        G.bw += g.bw
        G.meshes += [(mi + mbase, [v + base for v in s]) for mi, s in g.meshes]
        ren = {}
        for t, iname, b in P[n][1]:
            x = mkx.texture(b)
            tn = tex_name(x)
            if "stump" in tn:
                ren[tn] = tn
                if tn not in used:
                    used[tn] = 1
                    texs.append((3, iname, x))
                continue
            new = "cp%02d_%s" % (len(texs), tn)
            new = new[:15]
            ren[tn] = new
            r = mkd_geo.texture_rgba(x)
            q = mkda_tex.decode_mkd(x)
            im = Image.frombytes("RGBA", (q["w"], q["h"]), bytes(r[2] if isinstance(r, tuple) else r))
            im = bake(im, skin, c1 or GREY, c2 or GREY)
            texs.append((3, "CP%02d_%s" % (len(texs), iname[-20:]), gc_tex.to_xbox_item(new, q["w"], q["h"], rows(im), tex_template)))
        for m in g.mats:
            m = dict(m)
            if m["tex"] and m["tex"] not in ren:
                log("%s: texture %s is not in the part" % (n, m["tex"]))
            m["tex"] = ren.get(m["tex"], m["tex"])
            G.mats.append(m)
        log("%-16s %4d vertices, %d materials" % (n, len(g.pos), len(g.mats)))
    G.nv = len(G.pos)
    G.skin_is_node_index = G.keep_materials = G.skinned = G.strip = True
    G.nbones = len(mnodes)
    import mkd_model as mm
    T = mm.Template(mitem)
    G.invmat = list(T.invmat)
    cs = struct.unpack_from("<I", T.pre, 4)[0]
    fl = T.pre[12 + cs:]
    item, info = mm.build_item(mitem, mitem, log=log, src_skeleton=True, src={"geos": [G]},
                               src_framelist=(fl, mnodes), src_fw={})
    item = struct.pack("<2I", 0, len(texs) - 1) + item[8:]
    shadow = next(b for t, n, b in cap.items("cap.sec") if n == reflect)
    # the order of Deception's own files: face damage (none here), body, reflection mesh, textures
    return pack(template_sec, [(1, "FACEDAM", struct.pack("<3I", 3, 0, 0)), (4, "COSTUME", item), (4, "REFLECT", shadow)] + texs), info


def pack(tmpl, items):
    """art section with exactly these items [(type, name, bytes)] (header words of `tmpl`)"""
    names, ents = bytearray(), []
    for t, n, b in items:
        ents.append((t, len(names), b))
        names += n.encode() + b"\0"
    n = len(ents)
    off = 0x1C + 16 * n + len(names)
    off += -off % 0x80
    out, data, tab = bytearray(tmpl[:0x1C]), bytearray(), b""
    for t, no, b in ents:
        data += bytes(-(off + len(data)) % 0x80)
        tab += struct.pack("<4I", t, off + len(data), len(b), no)
        data += b
    data += bytes(-len(data) % 0x80)
    out += tab + names
    out += bytes(off - len(out)) + data
    struct.pack_into("<3I", out, 0x10, n, len(names), len(out))
    return bytes(out)
