#!/usr/bin/env python3
"""Fighter body <-> glTF 2.0 binary (.glb), the exchange format with Blender (and other 3D programs).

Export: skeleton (one glTF node per RW frame, named bone_<HAnim id>), skinned mesh (one primitive per
game material, up to 4 joints per vertex), inverse bind matrices, textures as PNG. Game data Blender
must not lose rides in "extras": per node the full HAnim word (limb part in bits 16-19, cloth flag),
per material the texture name and the game material it came from, at the root the source pack.
Blender's own glTF importer/exporter keeps extras as custom properties.

Import: .glb -> mkda_rw.Geo for mkd_model.build_item (the body is rebuilt in a template item of the same
fighter: its skeleton is kept, glTF joints are matched to it by bone name).

usage: gltf_io.py export <fighter.ssf> <out.glb> [chunk] [--anim <name>]...   (--anim all = every animation)
       gltf_io.py build <fighter.ssf> <edited.glb> <out.ssf> [chunk]   replace the body
       gltf_io.py roundtrip <fighter.ssf> <out.ssf> [chunk]    export, import and rebuild (test)
"""
import io
import json
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.append(os.path.join(HERE, "..", "gc"))
import mkd_geo      # noqa: E402

GLB_MAGIC, JSON_CHUNK, BIN_CHUNK = 0x46546C67, 0x4E4F534A, 0x004E4942
FLOAT, USHORT, UINT, UBYTE = 5126, 5123, 5125, 5121


def bone_name(hid):
    return "bone_%04x" % (hid & 0xFFFF)


class _Buf:
    def __init__(self):
        self.data = bytearray()
        self.views, self.accessors = [], []

    def view(self, raw, target=None):
        self.data += b"\0" * ((-len(self.data)) % 4)
        v = {"buffer": 0, "byteOffset": len(self.data), "byteLength": len(raw)}
        if target:
            v["target"] = target
        self.data += raw
        self.views.append(v)
        return len(self.views) - 1

    def accessor(self, values, ctype, typ, target=None, minmax=False):
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[typ]
        fmt = {FLOAT: "f", USHORT: "H", UINT: "I", UBYTE: "B"}[ctype]
        flat = [x for v in values for x in (v if n > 1 else (v,))]
        a = {"bufferView": self.view(struct.pack("<%d%s" % (len(flat), fmt), *flat), target),
             "componentType": ctype, "count": len(values), "type": typ}
        if minmax:
            vv = values if n > 1 else [(v,) for v in values]
            a["min"] = [min(v[k] for v in vv) for k in range(n)]
            a["max"] = [max(v[k] for v in vv) for k in range(n)]
        self.accessors.append(a)
        return len(self.accessors) - 1


def _mat4_rw(R, P):
    """RW row-vector matrix -> glTF column-major list"""
    return [R[0], R[1], R[2], 0.0, R[3], R[4], R[5], 0.0, R[6], R[7], R[8], 0.0, P[0], P[1], P[2], 1.0]


def _mul(r, p, R, P):
    """RW row-vector product (r, p) * (R, P)"""
    wp = tuple(p[0] * R[j] + p[1] * R[3 + j] + p[2] * R[6 + j] + P[j] for j in range(3))
    wr = tuple(sum(r[3 * a + k] * R[3 * k + b] for k in range(3)) for a in range(3) for b in range(3))
    return wr, wp


def _inv(R, P):
    """inverse of a rigid RW matrix"""
    T = (R[0], R[3], R[6], R[1], R[4], R[7], R[2], R[5], R[8])
    return T, tuple(-(P[0] * T[j] + P[1] * T[3 + j] + P[2] * T[6 + j]) for j in range(3))


def _png(w, h, rgba):
    from PIL import Image
    b = io.BytesIO()
    Image.frombytes("RGBA", (w, h), rgba).save(b, "PNG")
    return b.getvalue()


def _quat_rw(R):
    """RW row-vector rotation rows -> glTF quaternion (x, y, z, w) of the same rotation"""
    m = [[R[3 * j + i] for j in range(3)] for i in range(3)]       # column-vector matrix = R transposed
    t = m[0][0] + m[1][1] + m[2][2]
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = ((m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s, 0.25 * s)
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2
        q = (0.25 * s, (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s, (m[2][1] - m[1][2]) / s)
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2
        q = ((m[0][1] + m[1][0]) / s, 0.25 * s, (m[1][2] + m[2][1]) / s, (m[0][2] - m[2][0]) / s)
    else:
        s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2
        q = ((m[0][2] + m[2][0]) / s, (m[1][2] + m[2][1]) / s, 0.25 * s, (m[1][0] - m[0][1]) / s)
    n = math.sqrt(sum(x * x for x in q)) or 1.0
    return tuple(x / n for x in q)


def _animations(B, body, anims, bones_table, fps=60.0):
    """glTF animations (one per game animation): every skeleton node's local rotation + translation per
    frame, sampled at the game's 60 frames a second (the importer anim_to_mka.py reads them back)"""
    import mkd_anim
    fr = body.frames
    out = []
    for name, an in anims:
        nf = max(1, an.frames) + 1             # keys 0..frames (the game's last key closes the cycle)
        times = B.accessor([f / fps for f in range(nf)], FLOAT, "SCALAR", minmax=True)
        locs = [[None] * nf for _ in fr]
        for f in range(nf):
            W = mkd_anim.pose(body, an, f, bones_table)
            for i, f_ in enumerate(fr):
                locs[i][f] = W[i] if f_.parent < 0 else _mul(*W[i], *_inv(*W[f_.parent]))
        samplers, channels = [], []
        for i, f_ in enumerate(fr):
            if f_.hid is None:
                continue
            r = B.accessor([_quat_rw(R) for R, P in locs[i]], FLOAT, "VEC4")
            t = B.accessor([tuple(P) for R, P in locs[i]], FLOAT, "VEC3")
            for acc, path in ((r, "rotation"), (t, "translation")):
                samplers.append({"input": times, "output": acc, "interpolation": "LINEAR"})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": i, "path": path}})
        out.append({"name": name, "samplers": samplers, "channels": channels})
    return out


def export_body(body, path, source="", geo=None, bind=None, images=None, anims=None, bones_table=None):
    """body: mkd_geo.Body (skeleton, materials, textures). Overrides for a new model on that skeleton
    (autorig): geo = Geo with its own mats [{tex}], bind = {HAnim id: (R, P)} rest pose,
    images = {texture name: (w, h, RGBA bytes)}. anims = [(name, mkd_anim.Anim)] -> glTF animations
    (bones_table = the fighter's anim bone -> HAnim id table, mkd_anim.bones_table)."""
    import mkd_model
    B = _Buf()
    g = geo or body.geo
    mats_list = g.mats if geo is not None else body.materials
    fr = body.frames
    nodes = []
    # rest pose = the skin's bind pose (the FrameList holds another pose); frames that are not skin
    # bones keep their FrameList offset from their parent
    bw = bind or body.bind_world()
    W = []
    for i, f in enumerate(fr):
        if f.hid is not None and (f.hid & 0xFFFF) in bw:
            W.append(bw[f.hid & 0xFFFF])
        elif f.parent < 0:
            W.append((f.R, f.P))
        else:
            W.append(_mul(f.R, f.P, *W[f.parent]))
    for i, f in enumerate(fr):
        if f.parent < 0:
            R, P = W[i]
        else:
            R, P = _mul(*W[i], *_inv(*W[f.parent]))
        n = {"name": bone_name(f.hid) if f.hid is not None else "frame_%d" % i, "matrix": _mat4_rw(R, P)}
        if f.hid is not None:
            n["extras"] = {"hanim": f.hid}
        nodes.append(n)
    for i, f in enumerate(fr):
        if f.parent >= 0:
            nodes[f.parent].setdefault("children", []).append(i)
    # skin joints in HAnim index order (the vertex bone indices are HAnim indices)
    by_id = {f.hid & 0xFFFF: i for i, f in enumerate(fr) if f.hid is not None}
    # skin nodes without a frame of their own (Deception's / the GameCube's 0x9nnn stump copies of bone
    # 0x1nnn, repeated ids) get a joint node of their own riding on that bone (or on their skin parent)
    import mkd_model
    gi = body.geo.invmat if geo is None or bind is None else None
    node_bind = []
    for k, (nid, idx, fl) in enumerate(body.nodes):
        if gi is not None and k < len(gi):
            m = gi[k]
            node_bind.append(_inv((m[0], m[1], m[2], m[4], m[5], m[6], m[8], m[9], m[10]), (m[12], m[13], m[14])))
        else:
            node_bind.append(bw[nid & 0xFFFF])
    sparent = mkd_model.hanim_parents_rw(body.nodes)
    joints, used, world_of = [], set(), {}
    for k, (nid, idx, fl) in enumerate(body.nodes):
        i = by_id.get(nid & 0xFFFF)
        if i is not None and i not in used:
            used.add(i)
            joints.append(i)
            world_of[i] = W[i]
            continue
        host = by_id.get(0x1000 | (nid & 0xFFF)) if nid & 0xF000 == 0x9000 else None
        if host is None:
            host = joints[sparent[k]] if sparent[k] >= 0 else next(j for j, f in enumerate(fr) if f.parent < 0)
        R, P = _mul(*node_bind[k], *_inv(*world_of.get(host, W[host] if host < len(W) else node_bind[k])))
        j = len(nodes)
        nm = bone_name(nid)
        if any(n["name"] == nm for n in nodes):
            nm += "_%d" % k
        nodes.append({"name": nm, "matrix": _mat4_rw(R, P), "extras": {"hanim": nid, "mkd_skin_node": k}})
        nodes[host].setdefault("children", []).append(j)
        world_of[j] = node_bind[k]
        joints.append(j)
    ibm = [_mat4_rw(*_inv(*node_bind[k])) for k in range(len(body.nodes))]
    skin = {"joints": joints, "inverseBindMatrices": B.accessor(ibm, FLOAT, "MAT4"), "skeleton": next(i for i, f in enumerate(fr) if f.parent < 0)}
    pos = B.accessor(g.pos, FLOAT, "VEC3", 34962, minmax=True)
    nrm = B.accessor(g.nrm, FLOAT, "VEC3", 34962)
    uv = B.accessor(g.uv[0], FLOAT, "VEC2", 34962)
    jt = B.accessor(g.bidx, USHORT, "VEC4", 34962)
    wt = []
    for w in g.bw:
        s = sum(w) or 1.0
        wt.append(tuple(x / s for x in w))
    wa = B.accessor(wt, FLOAT, "VEC4", 34962)
    texs = dict(images or {})
    images, textures, tex_of = [], [], {}
    for name, it in body.textures.items():
        if name in texs:
            continue
        try:
            texs[name] = mkd_geo.texture_rgba(it)
        except Exception:
            continue
    for name, (w, h, rgba) in texs.items():
        images.append({"name": name, "mimeType": "image/png", "bufferView": B.view(_png(w, h, rgba))})
        textures.append({"source": len(images) - 1, "name": name})
        tex_of[name.lower()] = len(textures) - 1
    materials, prims = [], []
    by_mat = {}
    for mi, strip in g.meshes:
        by_mat.setdefault(mi, []).extend(mkd_model.strip_tris(strip))
    for mi, tris in by_mat.items():
        m = mats_list[mi]
        mat = {"name": "%02d_%s" % (mi, m["tex"] or "untextured"), "doubleSided": False,
               "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 1.0},
               "extras": {"mkd_material": mi, "mkd_texture": m["tex"] or ""}}
        if m.get("partner"):             # sidekick half (two characters in one fighter, docs/TAG_FIGHTERS.md)
            mat["name"] = "sidekick_" + mat["name"]
            mat["extras"]["mkd_partner"] = 1
        t = tex_of.get((m["tex"] or "").lower())
        if t is not None:
            mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": t}
        materials.append(mat)
        flat = [x for t in tris for x in t]
        ia = B.accessor(flat, UINT if g.nv > 65535 else USHORT, "SCALAR", 34963)
        prims.append({"attributes": {"POSITION": pos, "NORMAL": nrm, "TEXCOORD_0": uv, "JOINTS_0": jt, "WEIGHTS_0": wa},
                      "indices": ia, "material": len(materials) - 1})
    animations = _animations(B, body, anims, bones_table) if anims else []
    mesh_node = len(nodes)
    nodes.append({"name": "body", "mesh": 0, "skin": 0})
    roots = [i for i, f in enumerate(fr) if f.parent < 0] + [mesh_node]
    doc = {"asset": {"version": "2.0", "generator": "MKD character editor (tools/editor/gltf_io.py)"},
           "scene": 0, "scenes": [{"name": "fighter", "nodes": roots, "extras": {"mkd_source": source, "mkd_layout": 86}}],
           "nodes": nodes, "meshes": [{"name": "body", "primitives": prims}], "skins": [skin],
           "materials": materials, "accessors": B.accessors, "bufferViews": B.views,
           "buffers": [{"byteLength": len(B.data)}]}
    if animations:
        doc["animations"] = animations
    if images:
        doc["images"], doc["textures"] = images, textures
        doc["samplers"] = [{"magFilter": 9729, "minFilter": 9987}]
        for t in textures:
            t["sampler"] = 0
    write_glb(path, doc, bytes(B.data))


def write_glb(path, doc, binary):
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    binary += b"\0" * ((-len(binary)) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<3I", GLB_MAGIC, 2, 12 + 8 + len(js) + 8 + len(binary)))
        f.write(struct.pack("<2I", len(js), JSON_CHUNK) + js)
        f.write(struct.pack("<2I", len(binary), BIN_CHUNK) + binary)


def _uri_bytes(base, uri):
    import base64
    from urllib.parse import unquote
    if uri.startswith("data:"):
        return base64.b64decode(uri.split(",", 1)[1])
    return open(os.path.join(base, unquote(uri)), "rb").read()


def _read_gltf_text(path, d):
    """a text .gltf: every buffer (file next to it or data: URI) joined into one binary, bufferViews shifted to
    match, and pictures given by URI loaded into it as bufferViews, so the result reads like a .glb"""
    doc = json.loads(d.decode("utf-8-sig"))
    base = os.path.dirname(os.path.abspath(path))
    binary, starts = bytearray(), []
    for b in doc.get("buffers", []):
        binary += b"\0" * (-len(binary) % 4)
        starts.append(len(binary))
        if "uri" in b:
            binary += _uri_bytes(base, b["uri"])
        else:
            binary += b"\0" * b.get("byteLength", 0)
    for v in doc.get("bufferViews", []):
        v["byteOffset"] = v.get("byteOffset", 0) + starts[v.get("buffer", 0)]
        v["buffer"] = 0
    for im in doc.get("images", []):
        if "uri" in im and "bufferView" not in im:
            raw = _uri_bytes(base, im["uri"])
            binary += b"\0" * (-len(binary) % 4)
            doc.setdefault("bufferViews", []).append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(raw)})
            binary += raw
            im["bufferView"] = len(doc["bufferViews"]) - 1
            del im["uri"]
    doc["buffers"] = [{"byteLength": len(binary)}]
    return doc, bytes(binary)


def read_glb(path):
    """(json document, binary) of a .glb, or of a text .gltf with its .bin / picture files (read the same way)"""
    d = open(path, "rb").read()
    magic, ver, ln = struct.unpack_from("<3I", d, 0) if len(d) >= 12 else (0, 0, 0)
    if magic != GLB_MAGIC:
        if d.lstrip()[:1] == b"{" or d[:3] == b"\xef\xbb\xbf":
            return _read_gltf_text(path, d)
        raise ValueError("not a glTF file (.glb / .gltf)")
    o, doc, binary = 12, None, b""
    while o < ln:
        cl, ct = struct.unpack_from("<2I", d, o)
        if ct == JSON_CHUNK:
            doc = json.loads(d[o + 8:o + 8 + cl])
        elif ct == BIN_CHUNK:
            binary = d[o + 8:o + 8 + cl]
        o += 8 + cl
    return doc, binary


COMMON_FPS = (12, 15, 24, 25, 30, 48, 50, 60, 120)


def source_fps(doc, binary, clip=None):
    """frames a second the file was animated at (Blender samples every frame at the scene rate): the smallest key
    step over the clip's (or every clip's) time tracks, snapped to a common rate. None = no animation / one key.
    The game and the editor count 60 frames a second, so file frame n = game frame n * 60 / fps."""
    anims = doc.get("animations") or []
    if clip is not None:
        anims = [a for k, a in enumerate(anims) if a.get("name", "clip%d" % k) == clip or str(k) == str(clip)] or anims
    step = None
    for a in anims:
        for acc in {smp["input"] for smp in a.get("samplers", [])}:
            t = sorted(set(round(float(x), 6) for x in _read_accessor(doc, binary, acc)))
            for x0, x1 in zip(t, t[1:]):
                if x1 - x0 > 1e-4 and (step is None or x1 - x0 < step):
                    step = x1 - x0
    if step is None:
        return None
    fps = 1.0 / step
    best = min(COMMON_FPS, key=lambda c: abs(c - fps))
    return best if abs(best - fps) <= 0.03 * best else round(fps, 2)


def _read_accessor(doc, binary, i):
    a = doc["accessors"][i]
    v = doc["bufferViews"][a["bufferView"]]
    n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
    fmt = {FLOAT: "f", USHORT: "H", UINT: "I", UBYTE: "B", 5122: "h", 5120: "b"}[a["componentType"]]
    size = struct.calcsize(fmt)
    stride = v.get("byteStride", size * n)
    base = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    out = [struct.unpack_from("<%d%s" % (n, fmt), binary, base + stride * k) for k in range(a["count"])]
    if a.get("normalized") and a["componentType"] in (USHORT, UBYTE):
        scale = 65535.0 if a["componentType"] == USHORT else 255.0
        out = [tuple(x / scale for x in t) for t in out]
    return out if n > 1 else [t[0] for t in out]


def import_geo(path, body, log=print):
    """.glb -> (Geo for mkd_model.build_item, rest pose {HAnim id: (R, P)}, images {slot: (w, h, RGBA)}).
    Joints are mapped onto the fighter's HAnim nodes by bone name; the rest pose comes from the file's
    inverse bind matrices (Blender may have changed it; nodes the file lacks keep the fighter's).
    A primitive's game material: its extras (round trip), else its texture slot name."""
    import mkda_rw
    doc, binary = read_glb(path)
    skin = doc["skins"][0]
    jname = [doc["nodes"][j].get("name", "") for j in skin["joints"]]
    hindex = {bone_name(nid): k for k, (nid, idx, fl) in enumerate(body.nodes)}
    missing = [n for n in jname if n not in hindex]
    if missing:
        raise ValueError("bones the fighter's skeleton doesn't have: %s" % ", ".join(missing[:10]))
    jmap = [hindex[n] for n in jname]
    bind = dict(body.bind_world())
    if "inverseBindMatrices" in skin:
        for n, m in zip(jname, _read_accessor(doc, binary, skin["inverseBindMatrices"])):
            R = (m[0], m[1], m[2], m[4], m[5], m[6], m[8], m[9], m[10])
            bind[body.nodes[hindex[n]][0] & 0xFFFF] = _inv(R, (m[12], m[13], m[14]))
    by_tex = {}
    for k, m in enumerate(body.materials):
        by_tex.setdefault((m["tex"] or "").lower(), k)
    slots = {(m["tex"] or "").lower(): m["tex"] for m in body.materials if m["tex"]}
    images = {}

    def slot_of(mat):
        ex = mat.get("extras", {})
        name = ex.get("mkd_texture") or ""
        t = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
        img = None
        if t is not None:
            img = doc["textures"][t["index"]].get("source")
            if not name:
                name = doc["images"][img].get("name", "") if img is not None else ""
        return name, img

    g = mkda_rw.Geo()
    g.pos, g.nrm, g.uv0, g.bidx, g.bw, g.meshes = [], [], [], [], [], []
    for mesh in doc["meshes"]:
        for p in mesh["primitives"]:
            at = p["attributes"]
            base = len(g.pos)
            P = _read_accessor(doc, binary, at["POSITION"])
            g.pos += P
            g.nrm += _read_accessor(doc, binary, at["NORMAL"]) if "NORMAL" in at else [(0.0, 1.0, 0.0)] * len(P)
            g.uv0 += _read_accessor(doc, binary, at["TEXCOORD_0"]) if "TEXCOORD_0" in at else [(0.0, 0.0)] * len(P)
            J = _read_accessor(doc, binary, at["JOINTS_0"])
            W = _read_accessor(doc, binary, at["WEIGHTS_0"])
            for j, w in zip(J, W):
                order = sorted(range(4), key=lambda k: -w[k])[:3]          # the game keeps 3 weights
                s = sum(w[k] for k in order) or 1.0
                g.bidx.append(tuple(jmap[j[k]] for k in order) + (0,))
                g.bw.append(tuple(w[k] / s for k in order) + (0.0,))
            mat = doc["materials"][p["material"]] if "material" in p else {}
            name, img = slot_of(mat)
            mi = mat.get("extras", {}).get("mkd_material")
            partner = bool(mat.get("extras", {}).get("mkd_partner")) or (mat.get("name") or "").startswith("sidekick_")
            if mi is not None and mi >= len(body.materials):
                mi -= len(body.materials)
            if mi is None or mi >= len(body.materials) or (body.materials[mi]["tex"] or "").lower() != name.lower():
                mi = by_tex.get(name.lower())
                if mi is None:
                    log("material %r: no texture slot %r in this fighter, using %r" % (mat.get("name"), name, body.materials[0]["tex"]))
                    mi = 0
            if img is not None and name.lower() in slots and slots[name.lower()] not in images:
                images[slots[name.lower()]] = _image(doc, binary, img)
            if partner:
                mi += len(body.materials)
            idx = _read_accessor(doc, binary, p["indices"]) if "indices" in p else list(range(len(P)))
            for k in range(0, len(idx) - 2, 3):
                g.meshes.append((mi, [base + idx[k], base + idx[k + 1], base + idx[k + 2]]))
    g.uv = [g.uv0]
    g.nv = len(g.pos)
    g.strip = True
    tg = body.geo
    g.nbones, g.maxw, g.used = tg.nbones, 3, tg.used
    g.invmat = [struct.unpack("<16f", mkd_model_inv(*bind[n[0] & 0xFFFF])) for n in body.nodes]
    g.skin_is_node_index = g.skinned = g.keep_materials = True
    g.mats = list(body.materials) + [dict(m, partner=True) for m in body.materials]
    return g, bind, images


def mkd_model_inv(R, P):
    import mkd_model
    return mkd_model.inv_matrix(R, P)


def _image(doc, binary, i):
    from PIL import Image
    im = doc["images"][i]
    if "bufferView" in im:
        v = doc["bufferViews"][im["bufferView"]]
        raw = binary[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]
        pic = Image.open(io.BytesIO(raw)).convert("RGBA")
    else:
        pic = Image.open(im["uri"]).convert("RGBA")
    return pic.size[0], pic.size[1], pic.tobytes()


def slot_rank(body):
    """texture slot names of a body, biggest item first (the same order autorig fills them in)"""
    used = [m["tex"] for m in body.materials if m["tex"] and m["tex"] in body.textures]
    return sorted(dict.fromkeys(used), key=lambda n: -len(body.textures[n]))


def template_pose(body, bind):
    """{HAnim id: (R, P)}: the base fighter's bind rotations (its FrameList) with the model's own bone
    lengths, rooted where the model's pelvis is"""
    frs = mkd_geo.frames(body.item)
    world = [None] * len(frs)
    for i, f in enumerate(frs):                 # FrameList world rotations (row vectors: local * parent)
        world[i] = (tuple(f.R), tuple(f.P)) if f.parent < 0 else _mul(tuple(f.R), tuple(f.P), *world[f.parent])
    out = {}
    for i, f in enumerate(frs):
        if f.hid is None:
            continue
        h = f.hid & 0xFFFF
        R = world[i][0]
        pi = f.parent
        while pi >= 0 and frs[pi].hid is None:
            pi = frs[pi].parent
        ph = frs[pi].hid & 0xFFFF if pi >= 0 else None
        if ph is None or ph not in out or h not in bind or ph not in bind:
            out[h] = (R, bind[h][1] if h in bind else world[i][1])
            continue
        # direction from the FrameList (in the parent's frame), length from the model's rest pose
        PR, PP = out[ph]
        off = tuple(f.P)
        lo = sum(x * x for x in off) ** 0.5
        lb = sum((bind[h][1][k] - bind[ph][1][k]) ** 2 for k in range(3)) ** 0.5
        if lo > 1e-6:
            off = tuple(x * lb / lo for x in off)
        out[h] = (R, tuple(off[0] * PR[j] + off[1] * PR[3 + j] + off[2] * PR[6 + j] + PP[j] for j in range(3)))
    return out


def repose(g, body, bind, log=print):
    """move the mesh from the model's rest pose (bind) into template_pose() and give it those inverse
    matrices. Needed: the game takes a joint's bind position as minus the TRANSLATION of its inverse bind
    matrix and ignores the rotation (fine for Midway's bind poses, whose rotations are about identity).
    A model rigged with turned bones (autorig turns the arm chains to the model's arms) got its joints
    put elsewhere: a test model's shoulders landed on the opposite side of his chest. Returns the new bind."""
    tgt = template_pose(body, bind)
    hids = [n[0] & 0xFFFF for n in body.nodes]
    D = []
    worst = 0.0
    for h in hids:
        if h in bind and h in tgt:
            R, P = _mul(*_inv(*bind[h]), *tgt[h])          # v_bind * bind^-1 * target
            D.append((R, P))
            tr = R[0] + R[4] + R[8]
            worst = max(worst, math.degrees(math.acos(max(-1.0, min(1.0, (tr - 1) / 2)))))
        else:
            D.append(None)
    if worst < 0.5:
        return bind
    pos, nrm = [], []
    for p, n, bi, bw in zip(g.pos, g.nrm, g.bidx, g.bw):
        sp, sn = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
        tw = 0.0
        for b, w in zip(bi[:3], bw[:3]):
            if w <= 0 or b >= len(D) or D[b] is None:
                continue
            R, P = D[b]
            for j in range(3):
                sp[j] += w * (p[0] * R[j] + p[1] * R[3 + j] + p[2] * R[6 + j] + P[j])
                sn[j] += w * (n[0] * R[j] + n[1] * R[3 + j] + n[2] * R[6 + j])
            tw += w
        if tw < 1e-6:
            pos.append(tuple(p)); nrm.append(tuple(n)); continue
        pos.append(tuple(x / tw for x in sp))
        l = sum(x * x for x in sn) ** 0.5 or 1.0
        nrm.append(tuple(x / l for x in sn))
    g.pos, g.nrm = pos, nrm
    nb = dict(bind)
    nb.update(tgt)
    g.invmat = [struct.unpack("<16f", mkd_model_inv(*nb[h])) for h in hids]
    log("rest pose: mesh moved into the base fighter's bind pose (largest bone turn %.0f deg)" % worst)
    return nb


def build_ssf(template, glb, out_path, chunks=(0, 1), log=print):
    """fighter .ssf + edited .glb -> new .ssf: the body of each colour set replaced, and any texture
    whose picture changed re-encoded into its slot. Colour set 1 gets the same model; its slots are
    filled by rank (biggest first), like autorig does."""
    import ces
    import mkd_model
    import gc_tex
    ssf = open(template, "rb").read()
    out = {}
    first = mkd_geo.Body(ssf, chunks[0])
    rank0 = slot_rank(first)
    for ch in chunks:
        try:
            body = first if ch == chunks[0] else mkd_geo.Body(ssf, ch)
        except Exception as e:
            log("colour set %d kept (%s)" % (ch, e))
            continue
        g, bind, images = import_geo(glb, first, log)
        if body is not first:                    # other colour set: same mesh, its own slot names
            rank = slot_rank(body)
            ren = {a: rank[i] for i, a in enumerate(rank0) if i < len(rank)}
            g.mats = [dict(m, tex=ren.get(m["tex"], m["tex"])) for m in first.materials]
            g.mats += [dict(m, partner=True) for m in g.mats]
            g.keep_materials = False
            # only pictures that differ from colour set 0's own go over to this set's slots
            def same(k, v):
                try:
                    return mkd_geo.texture_rgba(first.textures[k]) == v
                except Exception:
                    return False
            images = {ren.get(k, k): v for k, v in images.items() if not same(k, v)}
        bind = repose(g, first, bind, log)
        new, info = mkd_model.build_item(body.item, body.item, src={"geos": [g]}, src_fw=bind, log=log)
        # bone lengths: where the rest pose moved a joint along or away from its parent, the FrameList offset
        # (what animations use) is scaled by the same ratio, so the fighter keeps the model's proportions
        orig = body.bind_world()
        par = {f.hid & 0xFFFF: (frs[f.parent].hid & 0xFFFF) for frs in [mkd_geo.frames(body.item)] for f in frs
               if f.hid is not None and 0 <= f.parent < len(frs) and frs[f.parent].hid is not None}
        ratio = {}
        for h, p in par.items():
            if h in bind and p in bind and h in orig and p in orig:
                a = sum((orig[h][1][k] - orig[p][1][k]) ** 2 for k in range(3)) ** 0.5
                b = sum((bind[h][1][k] - bind[p][1][k]) ** 2 for k in range(3)) ** 0.5
                if a > 1e-3 and abs(b / a - 1.0) > 0.01:
                    ratio[h] = max(0.5, min(2.0, b / a))
        if ratio:
            new = mkd_geo.scale_bones(new, ratio)
            log("bone lengths: %d bones longer or shorter than the template's" % len(ratio))
        # FrameList rotations = the skin's bind (the game uses them; turned bones otherwise twist in game)
        new, nfr = mkd_geo.frames_to_bind(new, bind)
        if nfr:
            log("FrameList: %d bone rotations set to the model's rest pose" % nfr)
        # pictures with cut-out pixels (alpha < 64 on more than 0.5 %): those materials are blended
        if body is first:
            cut0 = set()
            for nm, (w, h, rgba) in images.items():
                if rgba[3::4].count(0) + sum(rgba[3::4].count(a) for a in range(1, 64)) > 0.005 * w * h:
                    cut0.add(nm)
            cut = cut0
        else:
            cut = {ren.get(k, k) for k in cut0}
        new = mkd_model.set_see_through(new, cut, log)
        sec = ces.top_chunks(ssf)[ch][1]
        rep = {body.item_index: new}
        for i, (t, x, b) in enumerate(ces.nested_items(sec)[1]):
            if t != 3 or not b:
                continue
            nm = b[1:1 + b[0]].split(b"\0")[0].decode("latin1")
            if nm in images:
                w, h, rgba = images[nm]
                try:
                    if mkd_geo.texture_rgba(b) == (w, h, rgba):
                        continue
                except Exception:
                    pass
                w2 = 1 << max(3, min(9, round(math.log2(w))))
                h2 = 1 << max(3, min(9, round(math.log2(h))))
                from PIL import Image
                pic = Image.frombytes("RGBA", (w, h), rgba).resize((w2, h2), Image.LANCZOS)
                px = [[pic.getpixel((xx, yy)) for xx in range(w2)] for yy in range(h2)]
                rep[i] = gc_tex.to_xbox_item(nm, w2, h2, px, b)
                log("texture %s: new picture %dx%d" % (nm, w2, h2))
        out[ch] = mkd_model.rebuild_section(sec, rep)
    open(out_path, "wb").write(mkd_model.rebuild_ssf(ssf, out))
    log("wrote %s from %s" % (out_path, os.path.basename(glb)))


def main(a):
    if len(a) >= 3 and a[0] == "export":
        import mkd_anim
        want = [a[i + 1] for i in range(len(a) - 1) if a[i] == "--anim"]
        a = [x for i, x in enumerate(a) if x != "--anim" and (i == 0 or a[i - 1] != "--anim")]
        data = open(a[1], "rb").read()
        body = mkd_geo.Body(data, int(a[3]) if len(a) > 3 else 0)
        anims = [(an.name.replace(".mka", ""), an) for s_, i_, an in mkd_anim.anims_in(data)
                 if want and ("all" in want or any(w.lower() in an.name.lower() for w in want))]
        export_body(body, a[2], os.path.basename(a[1]), anims=anims, bones_table=mkd_anim.bones_table(data))
        if anims:
            print("animations: %s" % ", ".join(n for n, _ in anims))
        print("wrote %s: %d vertices, %d meshes, %d bones, %d textures" % (a[2], body.geo.nv, len(body.geo.meshes), len(body.nodes), len(body.textures)))
    elif len(a) >= 4 and a[0] == "build":
        build_ssf(a[1], a[2], a[3])
    elif len(a) >= 3 and a[0] == "roundtrip":
        import tempfile
        body = mkd_geo.Body(open(a[1], "rb").read())
        tmp = os.path.join(tempfile.mkdtemp(), "body.glb")
        export_body(body, tmp)
        build_ssf(a[1], tmp, a[2], chunks=(0,))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
