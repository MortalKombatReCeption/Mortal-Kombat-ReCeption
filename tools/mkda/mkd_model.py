#!/usr/bin/env python3
"""Build MK: Deception (MKD) native Xbox fighter models from MK: Deadly Alliance (MKDA) models.

Format and loader rules: CLAUDE.md section B9 ("MKD model format SOLVED"). Summary of what the
game's own reader needs (FUN_000892a0 -> FUN_001c48e0 mesh, FUN_001c4510 skin):
  geometry Struct = u32 format, numTris, numVerts, numMorph(1), sphere(4f) + 2 u32 (0,0),
                    MaterialList chunk, Extension(BinMeshPLG without indices), native Struct, skin Struct
  native Struct   = 5, size, [u16 serial, u16 nMesh, 6, nv, stride, vbjunk, 0, begin, end],
                    nMesh * (minVert, numVerts, numIdx, idxOff, matjunk, 0), u16 index strips
                    (offsets relative to native-0x14, 16-aligned), then the vertex buffer at the next
                    0x80 boundary of the item and 0x7f-pre_pad bytes of padding after it.
  skin Struct     = 5, (numBones,numUsed,maxW,0), usedBones[numUsed], table1[256] node->palette,
                    table2[256] palette->node, maxUsed, numWeights, 0, 0, pad16, numBones*64 inverse
                    matrices, 15-pre_pad padding.  The Atomic chunk follows right after.
Everything outside the geometry (FrameList, Atomic, clump extension) is copied from an MKD template
model of a fighter with the same skeleton (Drahmin for MKDA fighters).
"""
import math
import struct
import sys
import os

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mkda_rw      # noqa: E402

PAD = b"PAD128"
CUSTOM_ID = 0x2000  # HAnim ids from here up are character-specific bones
MAX_PAL = 31        # largest per-material bone palette in Midway's MKD fighters (Drahmin's torso)
VER = 0x1803FFFF


def padbytes(n, phase=0):
    """n bytes of the PAD128 text, continuing the pattern at `phase`."""
    s = PAD * ((n + phase) // 6 + 2)
    return s[phase % 6:phase % 6 + n]


def chunk(t, data, size=None):
    return struct.pack("<3I", t, len(data) if size is None else size, VER) + data


def r16(x):
    return (x + 15) & ~15


# ---------------------------------------------------------------- template (MKD) parsing
class Template:
    def __init__(self, item):
        self.item = item
        top = mkda_rw.chunks(item, 8, len(item))[0]
        self.clump_hdr_off = 8
        cl = mkda_rw.chunks(item, top[1], top[1] + top[2])
        self.clump_end = top[1] + top[2]
        self.pre = None
        for t, o, sz, v in cl:
            if t == 0x1A:
                self.pre = item[top[1]:o - 12]            # clump Struct + FrameList
                gl = mkda_rw.chunks(item, o, o + sz)
                geo = [c for c in gl if c[0] == 0x0F][0]
                gs = mkda_rw.chunks(item, geo[1], geo[1] + geo[2])[0]
                h = gs[1]
                self.fmt, self.ntri, self.nv, self.nmorph = struct.unpack_from("<4I", item, h)
                self.morph_tail = item[h + 32:h + 40]
                sub = mkda_rw.chunks(item, h + 40, gs[1] + gs[2])
                self.native = None
                last = h + 40
                for st, so, ssz, sv in sub:
                    last = so + ssz
                    if st == 0x08:
                        self.matlist = (so, ssz)
                    elif st == 0x01:
                        self.native = so
                        break
                if self.native is None:
                    # Deception's own bodies: the native Struct follows the Extension, outside the
                    # geometry Struct's size
                    t_, _, v_ = struct.unpack_from("<3I", item, last)
                    if t_ == 0x01 and struct.unpack_from("<I", item, last + 12)[0] == 5:
                        self.native = last + 12
                    else:
                        raise ValueError("no native mesh found")
                n = self.native
                nh = struct.unpack_from("<10I", item, n)
                self.serial = nh[2] & 0xFFFF
                self.vbjunk = nh[6]
                self.begin = nh[8]
                # walk the native layout exactly like the loader to find skin + atomic
                size = nh[1]
                p = n + 4 + size
                pre = (-p) % 0x80
                p += pre + nh[4] * nh[5] + (0x7F - pre)
                self.skin = p                              # skin Struct chunk header
                q = p + 12 + 4
                nb, nu, mw, _ = item[q:q + 4]
                self.nbones, self.maxw = nb, mw
                q += 4 + nu
                t2 = q
                self.table_tail = struct.unpack_from("<4I", item, t2 + 2048)
                q = t2 + 2048 + 16
                assert self.table_tail[3] == 0, "template skin has a skin vertex buffer"
                pre = (-q) % 16
                q += pre
                self.invmat = [item[q + 64 * i:q + 64 * i + 64] for i in range(nb)]
                q += 64 * nb + (15 - pre)
                self.geo_end = q
                self.post = item[q:self.clump_end]          # Atomic(s) + clump Extension
        # material chunks by texture name
        self.mats = mkda_rw.parse_material_list(item, *self.matlist)


# ---------------------------------------------------------------- materials
def tex_strings(mat_raw):
    """(texture name, mask name, texture Struct body) of a Material chunk's Texture, or None"""
    t, sz, v = struct.unpack_from("<3I", mat_raw, 0)
    for ct, co, csz, cv in mkda_rw.chunks(mat_raw, 12, 12 + sz):
        if ct == 0x06:
            names, st = [], None
            for tt, to, tsz, tv in mkda_rw.chunks(mat_raw, co, co + csz):
                if tt == 0x02:
                    names.append(mat_raw[to:to + tsz].split(b"\0")[0].decode("latin1"))
                elif tt == 0x01 and st is None:
                    st = mat_raw[to:to + tsz]
            return (names + ["", ""])[0], (names + ["", ""])[1], st
    return None


def material_chunk(tmpl_raw, tex_name, mask=None, tex_struct=None):
    """Clone an MKD Material chunk (incl. header) and swap its texture name (and, when given, the
    alpha-mask name and the texture Struct = filter / addressing flags)."""
    t, sz, v = struct.unpack_from("<3I", tmpl_raw, 0)
    cl = mkda_rw.chunks(tmpl_raw, 12, 12 + sz)
    out = b""
    for ct, co, csz, cv in cl:
        body = tmpl_raw[co:co + csz]
        if ct == 0x06 and tex_name is not None:
            tcl = mkda_rw.chunks(tmpl_raw, co, co + csz)
            tb = b""
            strs = 0
            for tt, to, tsz, tv in tcl:
                b2 = tmpl_raw[to:to + tsz]
                if tt == 0x02 and strs == 0:
                    nm = tex_name.encode("latin1") + b"\0"
                    nm += b"\0" * ((-len(nm)) % 4)
                    b2 = nm
                    strs += 1
                elif tt == 0x02:
                    if mask is not None and strs == 1:
                        b2 = mask.encode("latin1") + b"\0"
                        b2 += b"\0" * ((-len(b2)) % 4)
                    strs += 1
                elif tt == 0x01 and tex_struct is not None and len(tex_struct) == tsz:
                    b2 = tex_struct
                tb += chunk(tt, b2)
            body = tb
        out += chunk(ct, body)
    return chunk(0x07, out)


def set_bone_list(mat_raw, nodes):
    """Rewrite the MK material extension 0x895303: u32 5|0x60000000-ish, u32, f32, u32 count,
    count * u32 HAnim node index (the material's bone palette), then a 16-byte tail."""
    t, sz, v = struct.unpack_from("<3I", mat_raw, 0)
    out = b""
    for ct, co, csz, cv in mkda_rw.chunks(mat_raw, 12, 12 + sz):
        body = mat_raw[co:co + csz]
        if ct == 0x03:
            eb = b""
            for et, eo, esz, ev in mkda_rw.chunks(mat_raw, co, co + csz):
                e = mat_raw[eo:eo + esz]
                if et == 0x895303:
                    n = struct.unpack_from("<I", e, 12)[0]
                    e = e[:12] + struct.pack("<I", len(nodes)) + struct.pack("<%dI" % len(nodes), *nodes) + e[16 + 4 * n:]
                eb += chunk(et, e)
            body = eb
        out += chunk(ct, body)
    return chunk(t, out)


def mk_ext(mat_raw):
    """(head 12 bytes, tail 16 bytes) of a material's MK extension 0x895303, or None"""
    t, sz, v = struct.unpack_from("<3I", mat_raw, 0)
    for ct, co, csz, cv in mkda_rw.chunks(mat_raw, 12, 12 + sz):
        if ct == 0x03:
            for et, eo, esz, ev in mkda_rw.chunks(mat_raw, co, co + csz):
                if et == 0x895303:
                    e = mat_raw[eo:eo + esz]
                    n = struct.unpack_from("<I", e, 12)[0]
                    return e[:12], e[16 + 4 * n:]
    return None


def mk_or_id(mat_raw, bits):
    """OR bits into the MK material extension's head word 1 (material id | flags). 0x400 = the material
    belongs to the sidekick half of a two-character body (Noob-Smoke: FUN_00170000 shows/hides by it)."""
    out = bytearray(mat_raw)
    t, sz, v = struct.unpack_from("<3I", out, 0)
    for ct, co, csz, cv in mkda_rw.chunks(out, 12, 12 + sz):
        if ct == 0x03:
            for et, eo, esz, ev in mkda_rw.chunks(out, co, co + csz):
                if et == 0x895303:
                    struct.pack_into("<I", out, eo + 4, struct.unpack_from("<I", out, eo + 4)[0] | bits)
    return bytes(out)


# MK material extension tails as Midway ships them on the Xbox (colour, f32 gloss, 0, render type)
XBOX_TAIL_STUMP = bytes.fromhex("7f7f7fff000000000000000000020000")
XBOX_TAIL_SKIN = bytes.fromhex("ffffffff0000a0410000000000020000")


def copy_mk_ext(mat_raw, src_raw, stump=False):
    """Give mat_raw the source material's MK id / flags (head word 1: low bits = material id, which
    the game uses to hide/show parts such as the dismemberment stump caps; 0x20000000 is set on
    every Xbox material except stumps, on every GameCube one). The tail takes the Xbox values for
    that kind of material (the GameCube tunes colour/gloss differently)."""
    se = mk_ext(src_raw)
    if se is None:
        return mat_raw
    head = bytearray(se[0])
    w0, w1 = struct.unpack_from("<2I", head, 0)
    if w0 >> 31:            # environment map: a texture chunk would have to follow in the extension
        w1 &= ~0x10000000
        struct.pack_into("<2I", head, 0, w0 & 0x7FFFFFFF, w1)
    if w1 & 0x200:          # Armageddon: part of an invisible body (Khameleon's skin, recomp g_kham); not a limb number
        w1 &= ~0x200
        struct.pack_into("<I", head, 4, w1)
    if stump:
        # Xbox stump caps: flag 0x20000000 clear, dim colour, no gloss (GameCube sets the flag on all)
        struct.pack_into("<I", head, 4, w1 & ~0x20000000)
        tail = XBOX_TAIL_STUMP
    else:
        tail = XBOX_TAIL_SKIN
    head = bytes(head)
    t, sz, v = struct.unpack_from("<3I", mat_raw, 0)
    out = b""
    for ct, co, csz, cv in mkda_rw.chunks(mat_raw, 12, 12 + sz):
        body = mat_raw[co:co + csz]
        if ct == 0x03:
            eb = b""
            for et, eo, esz, ev in mkda_rw.chunks(mat_raw, co, co + csz):
                e = mat_raw[eo:eo + esz]
                if et == 0x895303:
                    n = struct.unpack_from("<I", e, 12)[0]
                    e = head + e[12:16 + 4 * n] + tail
                eb += chunk(et, e)
            body = eb
        out += chunk(ct, body)
    return chunk(t, out)


def material_list(mat_chunks):
    st = struct.pack("<I", len(mat_chunks)) + struct.pack("<%di" % len(mat_chunks), *([-1] * len(mat_chunks)))
    return chunk(0x08, chunk(0x01, st) + b"".join(mat_chunks))


# ---------------------------------------------------------------- geometry building
def body_item(items):
    """Index of the main RW clump in an MKDA archive item list (largest item that starts with
    part 0 and a clump header). Usually item 1, but Cyrax has an extra header item (2), Blaze 5,
    Moloch 0. None when there is none (e.g. Mokap's chunk 2 holds only textures, no weapon)."""
    c = [(len(b), i) for i, (t, x, b) in enumerate(items)
         if len(b) > 1000 and b[:4] == b"\0\0\0\0" and b[8:12] == b"\x10\0\0\0"]
    return max(c)[1] if c else None


def hanim_nodes(item):
    """[(node_id, index, flags)] of the clump's HAnim hierarchy."""
    for depth, off, t, sz, ver in _tree(item):
        if t == 0x11E and sz > 12:
            o = off + 12
            _, _, n, _, _ = struct.unpack_from("<5I", item, o)
            return [struct.unpack_from("<3I", item, o + 20 + 12 * i) for i in range(n)]
    return None


def _tree(item):
    import rwtree
    return rwtree.tree(item)


def hanim_parents(nodes):
    """Parent index of every node from RW push/pop flags (2 = push, 1 = pop)."""
    par = [-1] * len(nodes)
    stack = []
    last = -1
    for i, (nid, idx, fl) in enumerate(nodes):
        par[i] = last
        if fl & 2:
            stack.append(last)
        if fl & 1:
            last = stack.pop() if stack else -1
        else:
            last = i
        # RW semantics: node i's children follow; PUSH saves the parent for siblings
    return par


def hanim_parents_rw(nodes):
    par = [-1] * len(nodes)
    stack = []
    cur = -1
    for i, (nid, idx, fl) in enumerate(nodes):
        par[i] = cur
        if fl & 2:          # PUSH: this node has siblings after its subtree -> remember parent
            stack.append(cur)
        cur = i
        if fl & 1:          # POP: end of a branch -> back to saved parent
            cur = stack.pop() if stack else -1
    return par


def node_map(src_nodes, dst_nodes, allowed=None, same_custom=()):
    """src node index -> dst node index, by node id (low 16 bits); missing nodes go to the
    nearest ancestor that exists in dst; dst nodes outside `allowed` go to their nearest allowed
    dst ancestor (keeps the bone palette to what the template fighter animates)."""
    # ids >= 0x2000 are per-character extra bones (Reptile: tail + loincloth, Drahmin: chains on
    # his hands and hip) and mean different things in each fighter: never match them by id.
    dst = {nid & 0xFFFF: i for i, (nid, idx, fl) in enumerate(dst_nodes)
           if (nid & 0xFFFF) < CUSTOM_ID or (nid & 0xFFFF) in same_custom}
    par = hanim_parents_rw(src_nodes)
    dpar = hanim_parents_rw(dst_nodes)
    out = []
    for i, (nid, idx, fl) in enumerate(src_nodes):
        j = i
        while j >= 0 and (src_nodes[j][0] & 0xFFFF) not in dst:
            j = par[j]
        d = dst.get(src_nodes[j][0] & 0xFFFF, 0) if j >= 0 else 0
        if allowed is not None:
            while d >= 0 and d not in allowed:
                d = dpar[d]
            d = max(d, 0)
        out.append(d)
    return out


def frame_world(item):
    """{node_id: (R 3x3 rows, P)} bind-pose world transform of every frame of an MKDA clump.
    RW row-vector convention: world = local * parent. Frames with no HAnim id (0xFFFF) skipped."""
    c = mkda_rw.parse_clump(item)
    fs = c["frame_struct"]
    n = struct.unpack_from("<I", fs, 0)[0]
    W = []
    for i in range(n):
        v = struct.unpack_from("<12fi", fs, 4 + 56 * i)
        r, p, par = v[0:9], v[9:12], v[12]
        if par < 0:
            W.append((r, p))
        else:
            R, P = W[par]
            wp = tuple(p[0] * R[j] + p[1] * R[3 + j] + p[2] * R[6 + j] + P[j] for j in range(3))
            wr = tuple(sum(r[3 * a + k] * R[3 * k + b] for k in range(3)) for a in range(3) for b in range(3))
            W.append((wr, wp))
    ids = [struct.unpack_from("<I", item, off + 16)[0] & 0xFFFF for depth, off, t, sz, ver in _tree(item) if t == 0x11E]
    assert len(ids) == n, (len(ids), n)
    return {ids[i]: W[i] for i in range(n) if ids[i] != 0xFFFF}


def inv_matrix(R, P):
    """64-byte RW matrix of the inverse of world transform (R rows, P)."""
    rows = [[R[3 * b + a] for b in range(3)] for a in range(3)]      # transpose
    pos = [-sum(P[a] * R[3 * b + a] for a in range(3)) for b in range(3)]
    return struct.pack("<16f", *rows[0], 0.0, *rows[1], 0.0, *rows[2], 0.0, *pos, 0.0)


def _joint(m):
    f = struct.unpack("<16f", m)
    return tuple(-(f[12] * f[a] + f[13] * f[4 + a] + f[14] * f[8 + a]) for a in range(3))


def shifted_joints(geos, fw):
    """{rounded skin joint position: node id} for joints that sit nowhere on the skeleton: Sonya's and Nitara's
    alternates were skinned with the hands 4 cm off, Drahmin's with the head 11 cm off. Such a group is moved as a
    whole, so every cluster is matched one to one with the skeleton joints nobody uses, after taking out the shift."""
    D = lambda a, b: sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5
    free, left = dict((n, P) for n, (R, P) in fw.items()), []
    for j in {_joint(m) for g in geos for m in g.invmat}:
        n = min(fw, key=lambda k: D(fw[k][1], j))
        if D(fw[n][1], j) < 2e-3:
            free.pop(n, None)
        elif all(D(j, k) > 1e-4 for k in left):
            left.append(j)
    out = {}
    while left:
        c = [left.pop()]
        for j in c:                      # single linkage, grows while iterating
            near = [k for k in left if D(j, k) < 0.12]
            left = [k for k in left if k not in near]
            c += near
        best = None
        for a in c:
            for n, P in free.items():
                t = [P[i] - a[i] for i in range(3)]
                if D(t, (0, 0, 0)) > 0.2:
                    continue
                pairs = sorted((D([j[i] + t[i] for i in range(3)], Q), k, q) for k, j in enumerate(c) for q, Q in free.items())
                got, taken, err = {}, set(), 0.0
                for d, k, q in pairs:
                    if k not in got and q not in taken:
                        got[k] = q
                        taken.add(q)
                        err += d * d
                err += 0.05 * D(t, (0, 0, 0)) ** 2
                if len(got) == len(c) and (best is None or err < best[0]):
                    best = (err, got)
        assert best and best[0] < 5e-3 + 1e-3 * len(c), "skin joints match no part of the skeleton: %s" % c
        for k, q in best[1].items():
            out[tuple(round(v, 4) for v in c[k])] = q
            free.pop(q)
    return out


def skin_bone_ids(geo, fw, shifted={}):
    """MKDA skin bone order is not the hierarchy order and is not stored; each inverse bind matrix
    is the inverse of its joint's bind transform, so match it to the frame at that position."""
    out = []
    for m in geo.invmat:
        f = struct.unpack("<16f", m)
        j = [-(f[12] * f[a] + f[13] * f[4 + a] + f[14] * f[8 + a]) for a in range(3)]
        key = tuple(round(v, 4) for v in _joint(m))
        if key in shifted:
            out.append(shifted[key])
            continue
        best = sorted(fw.items(), key=lambda kv: sum((kv[1][1][a] - j[a]) ** 2 for a in range(3)))
        d0 = sum((best[0][1][1][a] - j[a]) ** 2 for a in range(3))
        assert d0 < 1e-4, "skin bone matches no joint (%.6f)" % d0
        same = [kv for kv in best if sum((kv[1][1][a] - j[a]) ** 2 for a in range(3)) - d0 <= 1e-8]
        if len(same) > 1:
            # joints at the same place (Moloch 0x200e / 0x2012): the inverse bind's rotation is the
            # joint's world rotation transposed; then prefer a joint not taken yet
            R = [f[0], f[4], f[8], f[1], f[5], f[9], f[2], f[6], f[10]]
            rot = lambda kv: sum((kv[1][0][i] - R[i]) ** 2 for i in range(9))
            same.sort(key=lambda kv: (round(rot(kv), 6), kv[0] in out))
        out.append(same[0][0])
    return out


def join_strips(strips):
    out = []
    for s in strips:
        if not s:
            continue
        if out:
            out += [out[-1], s[0]]
            if len(out) % 2:
                out.append(s[0])
        out += s
    return out


def tangents(pos, uv, nrm, tris):
    n = len(pos)
    t = [[0.0, 0.0, 0.0] for _ in range(n)]
    b = [[0.0, 0.0, 0.0] for _ in range(n)]
    for i0, i1, i2 in tris:
        p0, p1, p2 = pos[i0], pos[i1], pos[i2]
        u0, u1, u2 = uv[i0], uv[i1], uv[i2]
        e1 = [p1[k] - p0[k] for k in range(3)]
        e2 = [p2[k] - p0[k] for k in range(3)]
        du1, dv1 = u1[0] - u0[0], u1[1] - u0[1]
        du2, dv2 = u2[0] - u0[0], u2[1] - u0[1]
        det = du1 * dv2 - du2 * dv1
        if abs(det) < 1e-12:
            continue
        r = 1.0 / det
        tt = [(e1[k] * dv2 - e2[k] * dv1) * r for k in range(3)]
        bb = [(e2[k] * du1 - e1[k] * du2) * r for k in range(3)]
        for i in (i0, i1, i2):
            for k in range(3):
                t[i][k] += tt[k]
                b[i][k] += bb[k]

    def unit(v, fb):
        l = math.sqrt(sum(x * x for x in v))
        return [x / l for x in v] if l > 1e-9 else fb
    out = []
    for i in range(n):
        nn = nrm[i]
        tt = unit(t[i], [1.0, 0.0, 0.0])
        bb = unit(b[i], [0.0, 1.0, 0.0])
        out.append((tt, bb, nn))
    return out


def strip_tris(s):
    tris = []
    for i in range(len(s) - 2):
        a, b, c = s[i], s[i + 1], s[i + 2]
        if a == b or b == c or a == c:
            continue
        tris.append((a, b, c) if i % 2 == 0 else (b, a, c))
    return tris


# Body-part / limb number (hierarchy word bits 16-19, kept at bone+0x4C). Dismemberment
# (FUN_00130EE0 -> FUN_00131A90 -> FUN_00131B60) searches the skeleton breadth-first for the first
# bone whose part == limb id, copies that subtree into a limb object, and then sets the limb's
# root to the slot in the table at 0x3F5A6C (limb -> fighter bone slot). That slot must be in the
# copy, so the bone in each limb's root slot gets the limb number and every other bone inherits
# its parent's. (Midway's native fighters use extra duplicate "stump" nodes, flag 0x8000, instead.)
# With the legacy all-0xF numbering no limb is found and FUN_00134C40 crashes on the empty limb
# (any fatality with Reptile as the victim).
LIMB_ROOT = {0x1010: 0, 0x1019: 1, 0x1015: 2, 0x1011: 3, 0x1018: 4, 0x1014: 5, 0x100f: 6,
             0x1008: 7, 0x1005: 8, 0x1002: 9, 0x1007: 10, 0x1004: 11, 0x1001: 12, 0x1000: 13,
             0x1003: 14}


def number_limbs(item):
    """MKD body item with Midway's legacy numbering -> the same item (same size) with limb numbers"""
    out = bytearray(item)
    for depth, off, t, sz, ver in _tree(item):
        if t == 0x11E and sz > 12:
            n = struct.unpack_from("<I", item, off + 20)[0]
            raw = [struct.unpack_from("<3I", item, off + 32 + 12 * i) for i in range(n)]
            par, part = hanim_parents_rw(raw), []
            for i, (w, idx, fl) in enumerate(raw):
                part.append(LIMB_ROOT.get(w & 0xFFFF, part[par[i]] if par[i] >= 0 else 13))
                struct.pack_into("<I", out, off + 32 + 12 * i, (w & 0xFFF0FFFF) | (part[i] << 16))
            return bytes(out)
    raise ValueError("no HAnim hierarchy")


def mkd_framelist(src_item, body_parts=False):
    """MKDA FrameList chunk -> MKD (Midway's own conversion of Drahmin, checked byte for byte):
    versions restamped, MK's 4-byte 0x11F frame plugin dropped, the empty HAnim (id -1, no nodes)
    of the clump root frame dropped, and hierarchy nodes get the legacy fighters' type nibble in
    bits 16-19 (root 0xD, every other node 0xF; the game stores it at bone+0x4C).
    Returns (chunk bytes, [(node word, index, flags)])."""
    top = mkda_rw.chunks(src_item, 8, len(src_item))[0]
    fl = [c for c in mkda_rw.chunks(src_item, top[1], top[1] + top[2]) if c[0] == 0x0E][0]
    parts = mkda_rw.chunks(src_item, fl[1], fl[1] + fl[2])
    assert parts[0][0] == 0x01
    out = chunk(0x01, src_item[parts[0][1]:parts[0][1] + parts[0][2]])
    nframes = struct.unpack_from("<I", src_item, parts[0][1])[0]
    nodes = None
    exts = [c for c in parts[1:] if c[0] == 0x03]
    assert len(exts) == nframes, (len(exts), nframes)
    for t, o, sz, v in exts:
        body = b""
        for t2, o2, sz2, v2 in mkda_rw.chunks(src_item, o, o + sz):
            if t2 != 0x11E:
                continue
            h = bytearray(src_item[o2:o2 + sz2])
            ver, nid, n = struct.unpack_from("<3I", h, 0)
            if n == 0 and nid == 0xFFFFFFFF:
                continue
            if n:
                nodes = []
                raw = [struct.unpack_from("<3I", h, 20 + 12 * i) for i in range(n)]
                par = hanim_parents_rw(raw)
                part = []
                for i, (w, idx, fl_) in enumerate(raw):
                    nid = w & 0xFFFF
                    if not body_parts:
                        pt = 0xD if i == 0 else 0xF
                    elif nid in LIMB_ROOT:
                        pt = LIMB_ROOT[nid]
                    else:
                        pt = part[par[i]] if par[i] >= 0 else 13   # inherit the parent's limb
                    part.append(pt)
                    w = (w & 0xFFF0FFFF) | (pt << 16)
                    struct.pack_into("<I", h, 20 + 12 * i, w)
                    nodes.append((w, idx, fl_))
            body += chunk(0x11E, bytes(h))
        out += chunk(0x03, body)
    assert nodes, "source has no HAnim hierarchy"
    return chunk(0x0E, out), nodes


def build_item(template_item, src_item, tex_map=None, log=print, src_skeleton=False, body_parts=False,
               src=None, src_framelist=None, src_fw=None, stride=86, sphere=None):
    """Return a new MKD model item: the template with its geometry rebuilt from the MKDA clump in
    src_item.  tex_map maps MKDA texture names to the names used in the output (default: same).
    sphere = ((x, y, z), radius) for the geometry's bounding sphere instead of the one round its vertices
    (the game culls by it; props whose clips move the mesh far from its bind place need a bigger one)."""
    # src / src_framelist / src_fw: pre-decoded source (GameCube native geometry, tools/gc):
    # {"geos": [Geo]}, (FrameList chunk already in MKD format, its hierarchy nodes), frame_world
    # stride: 86 = body (pos, 3 weights, 3 x int16 3*palette index, normal, uv, tangent, binormal,
    # normal); 22 = REFLECT, the untextured reflection/shadow mesh (pos f3, int16 3*palette index of
    # its single bone, NORMPACKED3 normal, u32 0xFFFFFFFF; template must be an Xbox REFLECT item)
    T = Template(template_item)
    if src is None:
        src = mkda_rw.parse_clump(src_item)
    snodes = hanim_nodes(src_item)
    dnodes = hanim_nodes(template_item)
    if src_skeleton:
        # use the source fighter's own skeleton (e.g. Reptile's tail + loincloth). Nodes with id bit
        # 0x2000 become physics bones in game (FUN_000f9990 sets bone+0x54 |= 4, FUN_0005a7f0 makes
        # a cloth particle for each); fighter bone slots follow the *_bones table by id, so the
        # template's table still works as long as every id in it exists in the source.
        fl, dnodes = src_framelist if src_framelist else mkd_framelist(src_item, body_parts)
        cs = struct.unpack_from("<I", T.pre, 4)[0]
        assert struct.unpack_from("<I", T.pre, 12 + cs)[0] == 0x0E
        T.pre = T.pre[:12 + cs] + fl
    # Each MKD material has its own bone palette (list of HAnim nodes in its 0x895303 extension);
    # a vertex's bone field is 3 * index into its material's list. All nodes can be used.
    nd = len(dnodes)
    fw = src_fw if src_fw is not None else frame_world(src_item)
    # custom bones (id >= 0x2000) only match when the joint is in the same place as the template's
    # (same character); otherwise they are welded to their nearest standard ancestor
    same_custom = set()
    for di, (nid, idx, fl) in enumerate(dnodes):
        k = nid & 0xFFFF
        if k >= CUSTOM_ID and k in fw and di < len(T.invmat):
            f = struct.unpack("<16f", T.invmat[di])
            j = [-(f[12] * f[a] + f[13] * f[4 + a] + f[14] * f[8 + a]) for a in range(3)]
            if sum((fw[k][1][a] - j[a]) ** 2 for a in range(3)) < 1e-4:
                same_custom.add(k)
    if src_skeleton:
        same_custom = set(nid & 0xFFFF for nid, idx, fl_ in dnodes if (nid & 0xFFFF) >= CUSTOM_ID)
    smap = node_map(snodes, dnodes, same_custom=same_custom)   # src hierarchy index -> dst node
    sid_to_dst = {snodes[i][0] & 0xFFFF: smap[i] for i in range(len(snodes))}
    shifted = {}
    if not any(getattr(g, "skin_is_node_index", False) for g in src["geos"]):
        shifted = shifted_joints(src["geos"], fw)
        if shifted:
            print("  %d skin joints are off the skeleton: matched by group" % len(shifted))
    for g in src["geos"]:
        if getattr(g, "skin_is_node_index", False):
            # native MKD skins (GameCube source): skin bone k IS hierarchy node k; matching by joint
            # position would confuse the stump nodes that share a joint with their real bone
            g.bone_dst = [smap[k] for k in range(g.nbones)]
        else:
            g.bone_dst = [sid_to_dst[i] for i in skin_bone_ids(g, fw, shifted)]

    # ---- group all source meshes by output material (texture name / colour)
    groups = {}      # key -> list of (geo, strip)
    order = []
    mat_src = {}     # key -> source material (keep_materials)
    for g in src["geos"]:
        for mi, strip in g.meshes:
            m = g.mats[mi]
            key = (tex_map or {}).get(m["tex"], m["tex"]) if m["tex"] else "#" + m["color"].hex()
            if m.get("partner"):
                key += "\0partner"      # sidekick half: own material even with the same picture
            if getattr(g, "keep_materials", False):
                # one output material per source material (GameCube source: each carries its own
                # MK material id / flags, e.g. the hidden dismemberment stump caps)
                key = "%s\0%d.%d" % (key, id(g), mi)
                mat_src[key] = m
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append((g, strip))

    # ---- inverse bind matrices per destination node, from the source's bind-pose frames
    inv = list(T.invmat) + [T.invmat[0]] * max(0, nd - len(T.invmat))
    inv = inv[:max(T.nbones, nd)]
    src_inv_set = set()
    if src_skeleton and len(src["geos"]) == 1 and getattr(src["geos"][0], "skin_is_node_index", False):
        g0 = src["geos"][0]
        for di in range(min(len(inv), len(g0.invmat))):
            inv[di] = g0.invmat[di]
            src_inv_set.add(di)
    for di, (nid, idx, fl) in enumerate(dnodes):
        if (nid & 0xFFFF) in fw and ((nid & 0xFFFF) < CUSTOM_ID or (nid & 0xFFFF) in same_custom) and di < len(inv):
            inv[di] = inv_matrix(*fw[nid & 0xFFFF])
            src_inv_set.add(di)

    # ---- vertices per material mesh
    meshes = []      # (key, base, nverts, strip_out)
    verts = []       # (pos, w3, nodes3, nrm, uv)
    used_nodes = set()
    tri_all = []
    def skin_of(g, vi):
        # skin: 4 weights -> mapped nodes, merge duplicates, top 3, renormalise
        acc = {}
        for k in range(4):
            w = g.bw[vi][k]
            if w > 0:
                dn = g.bone_dst[g.bidx[vi][k]]
                acc[dn] = acc.get(dn, 0.0) + w
        top = sorted(acc.items(), key=lambda x: -x[1])[:3 if stride == 86 else 1]
        tot = sum(w for _, w in top) or 1.0
        return [(n, w / tot) for n, w in top] + [(0, 0.0)] * (3 - len(top))

    out_keys = []    # material key per output mesh (a split material appears more than once)
    for key in order:
        # whole-material strip first; split by triangles only if the bone palette is too big
        bones = set()
        for g, strip in groups[key]:
            for vi in strip:
                bones.update(n for n, w in skin_of(g, vi) if w > 0)
        if len(bones) <= MAX_PAL:
            parts = [[(g, [strip]) for g, strip in groups[key]]]
        else:
            parts, cur, cur_b = [], [], set()
            for g, strip in groups[key]:
                for t in strip_tris(strip):
                    tb_ = set(n for vi in t for n, w in skin_of(g, vi) if w > 0)
                    if len(cur_b | tb_) > MAX_PAL:
                        parts.append(cur)
                        cur, cur_b = [], set()
                    cur.append((g, [list(t)]))
                    cur_b |= tb_
            if cur:
                parts.append(cur)
            log("  material %s uses %d bones: split into %d meshes" % (key, len(bones), len(parts)))
        for part in parts:
            base = len(verts)
            strips = []
            remaps = {}
            for g, sl in part:
                remap = remaps.setdefault(id(g), {})
                for strip in sl:
                    s2 = []
                    for vi in strip:
                        if vi not in remap:
                            remap[vi] = len(verts)
                            top = skin_of(g, vi)
                            uv = g.uv[0][vi] if g.uv else (0.0, 0.0)
                            verts.append((g.pos[vi], top, g.nrm[vi], uv))
                        s2.append(remap[vi])
                    strips.append(s2)
            s = join_strips(strips)
            tri_all += strip_tris(s)
            meshes.append((key, base, len(verts) - base, s))
            out_keys.append(key)
    nv = len(verts)
    assert nv < 65536

    # ---- per-material bone palettes (order of first use)
    mesh_pal = []
    p_of_v = []
    for key, base, cnt, s in meshes:
        lst = []
        for v in verts[base:base + cnt]:
            for n, w in v[1]:
                if w > 0 and n not in lst:
                    lst.append(n)
        assert len(lst) <= MAX_PAL, (key, len(lst))
        mesh_pal.append(lst)
        idx = {n: i for i, n in enumerate(lst)}
        p_of_v += [idx] * cnt
    pal = list(range(max(len(l) for l in mesh_pal)))     # global skin table: identity filler

    vb = bytearray()
    if stride == 22:
        for (pos, top, nrm, uv), p_of in zip(verts, p_of_v):
            vb += struct.pack("<3fh", *pos, 3 * p_of[top[0][0]])
            vb += struct.pack("<2I", _normpacked3(nrm), 0xFFFFFFFF)
    tb = tangents([v[0] for v in verts], [v[3] for v in verts], [v[2] for v in verts], tri_all) if stride == 86 else []
    for (pos, top, nrm, uv), (tt, bb, nn), p_of in zip(verts, tb, p_of_v):
        vb += struct.pack("<3f", *pos)
        vb += struct.pack("<3f", *[w for _, w in top])
        vb += struct.pack("<3h", *[3 * p_of[n] if w > 0 else 0 for n, w in top])
        vb += struct.pack("<3f", *nrm)
        vb += struct.pack("<2f", *uv)
        vb += struct.pack("<9f", *tt, *bb, *nn)
    assert len(vb) == nv * stride

    # ---- material list (clone template materials, matched by texture name when possible)
    tmats = T.mats
    by_name = {m["tex"]: m for m in tmats if m["tex"]}
    mchunks = []
    real = [k.split("\0")[0] for k in order if not k.startswith("#")]
    for key, lst in zip(out_keys, mesh_pal):
        name = key.split("\0")[0]
        if name in by_name:
            raw = by_name[name]["raw"]
        elif not real:
            raw = tmats[0]["raw"]        # nothing textured (REFLECT): the template's own material
        else:
            # untextured source material: borrow the first real texture of this fighter
            raw = material_chunk(tmats[0]["raw"], real[0] if name.startswith("#") else name)
        raw = set_bone_list(raw, lst)
        if key in mat_src:
            raw = copy_mk_ext(raw, mat_src[key]["raw"], "stump" in name.lower())
        if "\0partner" in key:
            raw = mk_or_id(raw, 0x400)
        mchunks.append(raw)
    mlist = material_list(mchunks)

    # ---- BinMesh (no indices for native geometry)
    bm = struct.pack("<3I", 1, len(meshes), sum(len(m[3]) for m in meshes))
    for mi, m in enumerate(meshes):
        bm += struct.pack("<2I", len(m[3]), mi)
    ext = chunk(0x03, chunk(0x50E, bm))

    # ---- geometry Struct header part (offsets inside the item are needed for alignment)
    n = len(meshes)
    xs = [v[0][0] for v in verts]; ys = [v[0][1] for v in verts]; zs = [v[0][2] for v in verts]
    c = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2)
    rad = max(math.sqrt(sum((v[0][k] - c[k]) ** 2 for k in range(3))) for v in verts)
    if sphere is not None:
        c, rad = tuple(float(x) for x in sphere[0]), float(sphere[1])
    ghead = struct.pack("<4I", T.fmt, len(tri_all), nv, 1) + struct.pack("<4f", *c, rad) + T.morph_tail

    # native data body (relative layout); indices relative to native-0x14
    hdr_end = 0x28 + 24 * n
    off = r16(hdr_end + 0x14)
    recs = b""
    idx_blob = bytearray()
    blob_base = hdr_end          # native-relative position of idx_blob[0]
    for key, base, cnt, s in meshes:
        pos_native = off - 0x14
        while blob_base + len(idx_blob) < pos_native:
            idx_blob += b"\0"
        recs += struct.pack("<6I", base, cnt, len(s), off, 0, 0)
        idx_blob += struct.pack("<%dH" % len(s), *s)
        last = off + 2 * len(s)
        off = r16(last)
    size = r16(last) - 0x14 + (8 if n % 2 == 0 else 0)
    data_end = 4 + size              # native-relative end of the copied block
    while blob_base + len(idx_blob) < data_end:
        idx_blob += b"\0"
    nhead = struct.pack("<2I", 5, size) + struct.pack("<HH6I", T.serial, n, 6, nv, stride, T.vbjunk, 0, T.begin) \
        + struct.pack("<I", T.begin + 24 * n)
    native_body = bytearray(nhead + recs + idx_blob[:data_end - hdr_end])
    assert len(native_body) == data_end, (len(native_body), data_end)

    # ---- assemble the item
    out = bytearray(template_item[:8])
    clump_hdr_at = len(out)
    out += b"\0" * 12
    out += T.pre
    gl_hdr_at = len(out)
    out += b"\0" * 12
    out += chunk(0x01, struct.pack("<I", 1))
    geo_hdr_at = len(out)
    out += b"\0" * 12
    gs_hdr_at = len(out)
    out += b"\0" * 12
    out += ghead + mlist + ext
    nat_hdr_at = len(out)
    out += b"\0" * 12
    nat_at = len(out)
    out += native_body
    pre = (-len(out)) % 0x80
    out += padbytes(pre)
    out += vb
    out += padbytes(0x7F - pre)
    struct.pack_into("<3I", out, nat_hdr_at, 1, len(out) - nat_at, VER)
    # skin
    out += struct.pack("<3I", 1, 0xFFFFFFF4, VER)
    nb = len(inv)
    out += struct.pack("<I", 5) + bytes([nb, len(pal), T.maxw, 0]) + bytes(pal)
    t1 = [-1] * 256
    t2 = [0] * 256
    for i, nde in enumerate(pal):
        t1[nde] = i
        t2[i] = nde
    out += struct.pack("<256i", *t1) + struct.pack("<256i", *t2)
    out += struct.pack("<4I", len(pal), T.table_tail[1], 0, 0)
    pre = (-len(out)) % 16
    out += padbytes(pre)
    for m in inv:
        out += m
    out += padbytes(15 - pre)
    geo_end = len(out)
    struct.pack_into("<3I", out, gs_hdr_at, 1, geo_end - gs_hdr_at - 12, VER)
    struct.pack_into("<3I", out, geo_hdr_at, 0x0F, geo_end - geo_hdr_at - 12, VER)
    struct.pack_into("<3I", out, gl_hdr_at, 0x1A, geo_end - gl_hdr_at - 12, VER)
    out += T.post
    struct.pack_into("<3I", out, clump_hdr_at, 0x10, len(out) - clump_hdr_at - 12, VER)
    out += padbytes((-len(out)) % 0x80)
    log("custom bones kept: %s" % sorted(hex(x) for x in same_custom))
    log("model: %d verts, %d meshes, %d tris, material palettes %s, %d inverse matrices (%d from source)"
        % (nv, n, len(tri_all), [len(l) for l in mesh_pal], nb, len(src_inv_set)))
    return bytes(out), {"nv": nv, "meshes": meshes, "pal": pal, "mesh_pal": mesh_pal, "tris": tri_all, "order": order}


def _normpacked3(n):
    """D3DVSDT_NORMPACKED3: x 11 bits (/1023), y 11 bits (/1023), z 10 bits (/511), signed"""
    x, y, z = n
    l = math.sqrt(x * x + y * y + z * z) or 1.0
    x, y, z = x / l, y / l, z / l
    xi = max(-1023, min(1023, int(round(x * 1023)))) & 0x7FF
    yi = max(-1023, min(1023, int(round(y * 1023)))) & 0x7FF
    zi = max(-511, min(511, int(round(z * 511)))) & 0x3FF
    return xi | (yi << 11) | (zi << 22)


def build_static_item(template_item, geo, atomic_ext=None, log=print):
    """Unskinned MKD prop model (e.g. a fatality prop loaded by script native n1297, which never
    gets a bone hierarchy: a skinned geometry there crashes in 0x1CF64B). Layout copied from an
    Xbox unskinned prop such as Sub-Zero's ICEBLOCK: geometry format 0x01010037, native mesh with
    triangle strips (prim 6), stride 24 = pos f3, NORMPACKED3 normal, uv f2; no skin Struct, no
    HAnim. geo = mkda_rw.Geo-like (pos, nrm, uv[0], mats, meshes [(material, strip)]).
    atomic_ext: optional 16 bytes for the atomic's MK extension 0x895302."""
    item = template_item
    top = mkda_rw.chunks(item, 8, len(item))[0]
    cl = mkda_rw.chunks(item, top[1], top[1] + top[2])
    gl = [c for c in cl if c[0] == 0x1A][0]
    pre = item[top[1]:gl[1] - 12]
    geo_c = [c for c in mkda_rw.chunks(item, gl[1], gl[1] + gl[2]) if c[0] == 0x0F][0]
    gs = mkda_rw.chunks(item, geo_c[1], geo_c[1] + geo_c[2])[0]
    h = gs[1]
    fmt = struct.unpack_from("<I", item, h)[0]
    assert not fmt & 0x100, "template is skinned"
    morph_tail = item[h + 32:h + 40]
    matlist = native = None
    for st, so, ssz, sv in mkda_rw.chunks(item, h + 40, gs[1] + gs[2]):
        if st == 0x08:
            matlist = (so, ssz)
        elif st == 0x01:
            native = so
            break
        elif st == 0x03 and struct.unpack_from("<I", item, so + ssz)[0] == 0x01:
            native = so + ssz + 12      # the native Struct's size runs past the geometry Struct
            break
    nh = struct.unpack_from("<10I", item, native)
    serial, vbjunk, begin = nh[2] & 0xFFFF, nh[6], nh[8]
    p = native + 4 + nh[1]
    pd = (-p) % 0x80
    p += pd + nh[4] * nh[5] + (0x7F - pd)
    post = bytearray(item[p:top[1] + top[2]])
    assert struct.unpack_from("<I", post, 0)[0] == 0x14, "no Atomic after the template's native data"
    tmats = mkda_rw.parse_material_list(item, *matlist)

    # one strip per material (in order of first use)
    groups, order = {}, []
    for mi, strip in geo.meshes:
        if mi not in groups:
            groups[mi] = []
            order.append(mi)
        groups[mi].append(strip)
    verts, meshes, tri_all = [], [], []
    for mi in order:
        base = len(verts)
        remap = {}
        strips = []
        for strip in groups[mi]:
            s2 = []
            for vi in strip:
                if vi not in remap:
                    remap[vi] = len(verts)
                    verts.append((geo.pos[vi], geo.nrm[vi], geo.uv[0][vi] if geo.uv else (0.0, 0.0)))
                s2.append(remap[vi])
            strips.append(s2)
        s = join_strips(strips)
        tri_all += strip_tris(s)
        meshes.append((mi, base, len(verts) - base, s))
    nv = len(verts)
    assert nv < 65536
    # prelit templates (format & 0x08, e.g. Ermac's PROJECTILE: projectile models are drawn
    # unlit, so a lit-only prop renders black there): stride 28 = pos, normal, colour, uv
    prelit = bool(fmt & 0x08)
    stride = 28 if prelit else 24
    vb = bytearray()
    for pos, nrm, uv in verts:
        if prelit:
            vb += struct.pack("<3fII2f", *pos, _normpacked3(nrm), 0xFFFFFFFF, *uv)
        else:
            vb += struct.pack("<3fI2f", *pos, _normpacked3(nrm), *uv)

    def prop_mat(sm):
        # the source material's own mask name + texture flags: the template's (Sub-Zero's ICEBLOCK)
        # carried the alpha mask "ice_block2" and mirror addressing onto Goro's sai
        ts = tex_strings(sm["raw"]) if sm.get("raw") else None
        if ts:
            return material_chunk(tmats[0]["raw"], sm["tex"] or None, ts[1], ts[2])
        return material_chunk(tmats[0]["raw"], sm["tex"] or None)
    mlist = material_list([prop_mat(geo.mats[m[0]]) for m in meshes])
    bm = struct.pack("<3I", 1, len(meshes), sum(len(m[3]) for m in meshes))
    for k, m in enumerate(meshes):
        bm += struct.pack("<2I", len(m[3]), k)
    ext = chunk(0x03, chunk(0x50E, bm))

    n = len(meshes)
    xs = [v[0][0] for v in verts]; ys = [v[0][1] for v in verts]; zs = [v[0][2] for v in verts]
    c = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2)
    rad = max(math.sqrt(sum((v[0][k] - c[k]) ** 2 for k in range(3))) for v in verts)
    ghead = struct.pack("<4I", fmt if prelit else 0x01010037, len(tri_all), nv, 1) + struct.pack("<4f", *c, rad) + morph_tail

    hdr_end = 0x28 + 24 * n
    off = r16(hdr_end + 0x14)
    recs = b""
    idx_blob = bytearray()
    for mi, base, cnt, s in meshes:
        while hdr_end + len(idx_blob) < off - 0x14:
            idx_blob += b"\0"
        recs += struct.pack("<6I", base, cnt, len(s), off, 0, 0)
        idx_blob += struct.pack("<%dH" % len(s), *s)
        last = off + 2 * len(s)
        off = r16(last)
    size = r16(last) - 0x14 + (8 if n % 2 == 0 else 0)
    data_end = 4 + size
    while hdr_end + len(idx_blob) < data_end:
        idx_blob += b"\0"
    nhead = struct.pack("<2I", 5, size) + struct.pack("<HH6I", serial, n, 6, nv, stride, vbjunk, nh[7], begin) \
        + struct.pack("<I", begin + 24 * n)
    native_body = bytearray(nhead + recs + idx_blob[:data_end - hdr_end])
    assert len(native_body) == data_end

    if atomic_ext is not None:
        q = post.find(struct.pack("<I", 0x895302))
        if q >= 0:
            post[q + 12:q + 28] = atomic_ext

    out = bytearray(item[:8])
    clump_hdr_at = len(out)
    out += b"\0" * 12
    out += pre
    gl_hdr_at = len(out)
    out += b"\0" * 12
    out += chunk(0x01, struct.pack("<I", 1))
    geo_hdr_at = len(out)
    out += b"\0" * 12
    gs_hdr_at = len(out)
    out += b"\0" * 12
    out += ghead + mlist + ext
    nat_hdr_at = len(out)
    out += b"\0" * 12
    nat_at = len(out)
    out += native_body
    pd = (-len(out)) % 0x80
    out += padbytes(pd)
    out += vb
    out += padbytes(0x7F - pd)
    struct.pack_into("<3I", out, nat_hdr_at, 1, len(out) - nat_at, VER)
    geo_end = len(out)
    struct.pack_into("<3I", out, gs_hdr_at, 1, geo_end - gs_hdr_at - 12, VER)
    struct.pack_into("<3I", out, geo_hdr_at, 0x0F, geo_end - geo_hdr_at - 12, VER)
    struct.pack_into("<3I", out, gl_hdr_at, 0x1A, geo_end - gl_hdr_at - 12, VER)
    out += post
    struct.pack_into("<3I", out, clump_hdr_at, 0x10, len(out) - clump_hdr_at - 12, VER)
    out += padbytes((-len(out)) % 0x80)
    log("static model: %d verts, %d meshes, %d tris" % (nv, n, len(tri_all)))
    return bytes(out), {"nv": nv, "meshes": meshes, "tris": tri_all}


# ---------------------------------------------------------------- archive rebuilding
def rebuild_section(sec, replace):
    """sec: MKD nested CES section bytes; replace: {item_index: new_bytes}. Item offsets are re-laid
    (0x80 alignment, PAD128 fill); the header, entry ids/types and name table are kept."""
    n = struct.unpack_from("<I", sec, 0x10)[0]
    ents = [list(struct.unpack_from("<4I", sec, 0x20 + 16 * i)) for i in range(n)]
    out = bytearray(sec[:ents[0][0]])
    for i, e in enumerate(ents):
        data = replace.get(i, sec[e[0]:e[0] + e[1]])
        if not data and i > 0:          # empty item: offset 0 as in Midway's files (the game reads it as NULL)
            e[0], e[1] = 0, 0
            continue
        if i > 0:
            gap = (-len(out)) % 0x80
            out += padbytes(gap, len(out))
        e[0], e[1] = len(out), len(data)
        out += data
    for i, e in enumerate(ents):
        struct.pack_into("<4I", out, 0x20 + 16 * i, *e)
    struct.pack_into("<I", out, 0x18, len(out))
    return bytes(out)


def rebuild_ssf(d, replace):
    """d: MKD .ssf bytes; replace: {top_index: new_section_bytes}."""
    n = struct.unpack_from("<I", d, 0x10)[0]
    ents = [list(struct.unpack_from("<4I", d, 0x20 + 16 * i)) for i in range(n)]
    out = bytearray(d[:ents[0][0]])
    for i, e in enumerate(ents):
        data = replace.get(i, d[e[0]:e[0] + e[1]])
        out += b"\0" * ((-len(out)) % 0x800)
        e[0], e[1] = len(out), len(data)
        out += data
    out += b"\0" * ((-len(out)) % 0x800)
    for i, e in enumerate(ents):
        struct.pack_into("<4I", out, 0x20 + 16 * i, *e)
    struct.pack_into("<I", out, 0x18, len(out))
    return bytes(out)


def append_sections(d, extra):
    """d: MKD .ssf bytes; extra: [(kind, section_bytes)] appended after the existing sections."""
    n = struct.unpack_from("<I", d, 0x10)[0]
    ents = [list(struct.unpack_from("<4I", d, 0x20 + 16 * i)) for i in range(n)]
    hdr_end = 0x20 + 16 * (n + len(extra))
    if hdr_end > ents[0][0]:
        raise ValueError("no room in the .ssf header table for more sections")
    out = bytearray(d[:ents[0][0]])
    allents = ents + [[0, 0, ents[0][2], k] for k, _ in extra]
    datas = [d[e[0]:e[0] + e[1]] for e in ents] + [b for _, b in extra]
    for e, data in zip(allents, datas):
        out += b"\0" * ((-len(out)) % 0x800)
        e[0], e[1] = len(out), len(data)
        out += data
    out += b"\0" * ((-len(out)) % 0x800)
    struct.pack_into("<I", out, 0x10, len(allents))
    for i, e in enumerate(allents):
        struct.pack_into("<4I", out, 0x20 + 16 * i, *e)
    struct.pack_into("<I", out, 0x18, len(out))
    return bytes(out)


def drop_sections(d, gone):
    """d: MKD .ssf bytes without the top sections whose indices are in `gone`."""
    n = struct.unpack_from("<I", d, 0x10)[0]
    ents = [list(struct.unpack_from("<4I", d, 0x20 + 16 * i)) for i in range(n)]
    keep = [e for i, e in enumerate(ents) if i not in gone]
    out = bytearray(d[:ents[0][0]])
    out[0x20:0x20 + 16 * n] = bytes(16 * n)
    for i, e in enumerate(keep):
        data = d[e[0]:e[0] + e[1]]
        out += b"\0" * ((-len(out)) % 0x800)
        struct.pack_into("<4I", out, 0x20 + 16 * i, len(out), *e[1:])
        out += data
    out += b"\0" * ((-len(out)) % 0x800)
    struct.pack_into("<I", out, 0x10, len(keep))
    struct.pack_into("<I", out, 0x18, len(out))
    return bytes(out)


MK_ATOMIC_EXT = 0x895302      # u32 count, u32 flags (0x80000000 = draw see-through, after the solid parts), 0, render type


def set_see_through(item, tex_names, log=print):
    """blend the materials using one of `tex_names` (cut-out alpha, e.g. a ragged kilt hem): the MK atomic
    extension's see-through bit + 0x40010000 on those materials' MK extension (as copy_translucent does
    for a whole weapon). Fighter textures are otherwise drawn without alpha test (alpha = gloss mask)."""
    if not tex_names:
        return item
    mats = [m["tex"] for m in Template(item).mats]
    out = bytearray(item)
    exts = []
    i = out.find(struct.pack("<I", MK_ATOMIC_EXT + 1))
    while i >= 0:
        if struct.unpack_from("<I", out, i + 4)[0] < 0x400 and struct.unpack_from("<H", out, i + 8)[0] == 0xFFFF:
            exts.append(i)
        i = out.find(struct.pack("<I", MK_ATOMIC_EXT + 1), i + 4)
    if len(exts) != len(mats):
        log("see-through: %d materials but %d material extensions, left opaque" % (len(mats), len(exts)))
        return item
    n = 0
    for e, t in zip(exts, mats):
        if t in tex_names:
            struct.pack_into("<I", out, e + 16, struct.unpack_from("<I", out, e + 16)[0] | 0x40010000)
            n += 1
    a = out.find(struct.pack("<I", MK_ATOMIC_EXT))
    while a >= 0:
        if struct.unpack_from("<I", out, a + 4)[0] < 64 and struct.unpack_from("<H", out, a + 8)[0] == 0xFFFF:
            struct.pack_into("<I", out, a + 16, struct.unpack_from("<I", out, a + 16)[0] | 0x80000000)
            break
        a = out.find(struct.pack("<I", MK_ATOMIC_EXT), a + 4)
    log("see-through: %d material(s) using %s" % (n, ", ".join(sorted(tex_names))))
    return bytes(out)


def see_through(item):
    """texture names of the materials set_see_through (or Midway) marked as blended"""
    try:
        mats = [m["tex"] for m in Template(item).mats]
    except Exception:
        return set()
    exts = []
    i = item.find(struct.pack("<I", MK_ATOMIC_EXT + 1))
    while i >= 0:
        if struct.unpack_from("<I", item, i + 4)[0] < 0x400 and struct.unpack_from("<H", item, i + 8)[0] == 0xFFFF:
            exts.append(i)
        i = item.find(struct.pack("<I", MK_ATOMIC_EXT + 1), i + 4)
    if len(exts) != len(mats):
        return set()
    return {t for e, t in zip(exts, mats) if t and struct.unpack_from("<I", item, e + 16)[0] & 0x40000000}


def copy_translucent(dst, src):
    """carry the MK atomic extension's see-through flag from an MKDA clump item to a built MKD item
    (Cyrax's Pulse Blade; Deception's own Sub-Zero sword has it too)"""
    def at(b):
        i = b.find(struct.pack("<I", MK_ATOMIC_EXT))
        while i >= 0:
            if struct.unpack_from("<I", b, i + 4)[0] < 64 and struct.unpack_from("<H", b, i + 8)[0] == 0xFFFF:
                return i + 16
            i = b.find(struct.pack("<I", MK_ATOMIC_EXT), i + 4)
        return None
    s, d = at(src), at(dst)
    if s is None or d is None:
        return dst, 0
    f = struct.unpack_from("<I", src, s)[0] & 0x80000000
    out = bytearray(dst)
    struct.pack_into("<I", out, d, (struct.unpack_from("<I", dst, d)[0] & 0x7FFFFFFF) | f)
    # a skinned mesh is only blended when its material says so too (0x40010000, as on Sub-Zero's sword;
    # 0x40000000 = see-through is also on Kira's, Mileena's and Smoke's costumes)
    i = out.find(struct.pack("<I", MK_ATOMIC_EXT + 1)) if f else -1
    while i >= 0:
        if struct.unpack_from("<I", out, i + 4)[0] < 0x400 and struct.unpack_from("<H", out, i + 8)[0] == 0xFFFF:
            struct.pack_into("<I", out, i + 16, struct.unpack_from("<I", out, i + 16)[0] | 0x40010000)
        i = out.find(struct.pack("<I", MK_ATOMIC_EXT + 1), i + 4)
    return bytes(out), f
