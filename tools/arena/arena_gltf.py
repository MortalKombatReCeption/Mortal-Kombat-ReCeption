#!/usr/bin/env python3
"""Arena pack -> glTF 2.0 (.glb) for Blender, and back.

  arena_gltf.py export <arena.ssf> <out.glb>
  arena_gltf.py obj <model.obj> <out.glb>        (a new arena's model: one part per material)

Every arena part (RW atomic) becomes a node with its world matrix and extras
  {"mkd": {"model": "BACKGROUND", "part": "<MK part word, hex text: bit 31 does not fit Blender's int>", "render": <render type>, "flags": <atomic flags>,
           "matfx": bool, "keep": "<sha1 of the original native geometry>", "geo": <index>}}
Blender keeps extras as custom properties. A part whose mesh comes back unchanged (same "keep" and same vertex
data) is written back byte for byte (stride-68 reflective floors etc.).
Collision volumes become nodes "COL_<id hex>_<n>" with extras {"mkd": {"collision": id}} and a see-through
material (walls red, floors blue, special walls yellow); they are never drawn in game.
Other models of the pack (props a script loads: BRICK01, ...) are nodes "PROP_<NAME>" at the origin, hidden in
Blender by the "prop" extra.
"""
import hashlib
import io
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "editor")]
import arena_model as am   # noqa: E402
from gltf_io import FLOAT, UBYTE, UINT, _Buf, write_glb   # noqa: E402

ARRAY, ELEMENTS = 34962, 34963
ARENA_STRIDES = (20, 28, 36, 68)


def geo_hash(g):
    return hashlib.sha1(g.raw).hexdigest()[:16]


def _png(w, h, rgba):
    from PIL import Image
    b = io.BytesIO()
    Image.frombytes("RGBA", (w, h), rgba).save(b, "PNG")
    return b.getvalue()


def _mat4(R, P):
    return [R[0], R[1], R[2], 0.0, R[3], R[4], R[5], 0.0, R[6], R[7], R[8], 0.0, P[0], P[1], P[2], 1.0]


class Exporter:
    def __init__(self, arena):
        self.a = arena
        self.buf = _Buf()
        self.doc = {"asset": {"version": "2.0", "generator": "MKD Arena Editor"},
                    "scene": 0, "scenes": [{"name": "arena", "nodes": []}], "nodes": [], "meshes": [],
                    "materials": [], "textures": [], "images": [], "samplers": [{"magFilter": 9729, "minFilter": 9987}]}
        self.tex_index, self.mat_index = {}, {}

    def texture(self, name):
        if name in self.tex_index:
            return self.tex_index[name]
        item = self.a.textures.get(name) or next((b for n, b in self.a.textures.items() if n.lower() == name.lower()), None)
        if item is None:
            self.tex_index[name] = None
            return None
        w, h, rgba = am.texture_rgba(item)
        alpha = sorted(set(rgba[3::4]))
        img = {"name": name, "mimeType": "image/png", "bufferView": self.buf.view(_png(w, h, rgba))}
        self.doc["images"].append(img)
        self.doc["textures"].append({"source": len(self.doc["images"]) - 1, "sampler": 0, "name": name})
        mode = "OPAQUE" if alpha[0] >= 250 else ("MASK" if all(x < 8 or x > 247 for x in alpha) else "BLEND")
        self.tex_index[name] = (len(self.doc["textures"]) - 1, mode)
        return self.tex_index[name]

    def material(self, m):
        key = (m["tex"], m["mask"], m["color"])
        if key in self.mat_index:
            return self.mat_index[key]
        c = m["color"]
        pbr = {"baseColorFactor": [c[0] / 255, c[1] / 255, c[2] / 255, c[3] / 255], "metallicFactor": 0.0,
               "roughnessFactor": 1.0}
        mat = {"name": m["tex"] or "untextured", "pbrMetallicRoughness": pbr, "doubleSided": True,
               "extras": {"mkd": {"texture": m["tex"], "mask": m["mask"]}}}
        t = self.texture(m["tex"]) if m["tex"] else None
        if t:
            pbr["baseColorTexture"] = {"index": t[0]}
            if t[1] != "OPAQUE":
                mat["alphaMode"] = t[1]
                if t[1] == "MASK":
                    mat["alphaCutoff"] = 0.5
        self.doc["materials"].append(mat)
        self.mat_index[key] = len(self.doc["materials"]) - 1
        return self.mat_index[key]

    def mesh(self, g, name):
        b = self.buf
        attr = {"POSITION": b.accessor(g.pos, FLOAT, "VEC3", ARRAY, minmax=True)}
        if g.nrm:
            attr["NORMAL"] = b.accessor([_unit(n) for n in g.nrm], FLOAT, "VEC3", ARRAY)
        if g.col:
            acc = b.accessor(g.col, UBYTE, "VEC4", ARRAY)
            b.accessors[acc]["normalized"] = True
            attr["COLOR_0"] = acc
        if g.uv0:
            attr["TEXCOORD_0"] = b.accessor(g.uv0, FLOAT, "VEC2", ARRAY)
        if g.uv1:
            attr["TEXCOORD_1"] = b.accessor(g.uv1, FLOAT, "VEC2", ARRAY)
        prims = []
        for mi, tris in am.triangles(g):
            if not tris:
                continue
            p = {"attributes": attr, "indices": b.accessor([i for t in tris for i in t], UINT, "SCALAR", ELEMENTS),
                 "mode": 4}
            if mi < len(g.mats):
                p["material"] = self.material(g.mats[mi])
            prims.append(p)
        self.doc["meshes"].append({"name": name, "primitives": prims})
        return len(self.doc["meshes"]) - 1

    def model(self, mname, m, root_children, prop=False):
        W = am.world(m.frames)
        meshes = {}
        kids = []
        for k, at in enumerate(m.atoms):
            g = m.geos[at["geo"]]
            if at["geo"] not in meshes:
                meshes[at["geo"]] = self.mesh(g, "%s_geo%d" % (mname, at["geo"]))
            R, P = W[at["frame"]]
            ex = {"model": mname, "part": "0x%X" % at["part"], "render": at["render"], "flags": at["flags"],
                  "matfx": at["matfx"], "keep": geo_hash(g), "geo": at["geo"], "stride": g.stride}
            node = {"name": "%s_part%03x_%d" % (mname, at["part"] & 0xFFF, k), "mesh": meshes[at["geo"]],
                    "matrix": _mat4(R, P), "extras": {"mkd": ex}}
            self.doc["nodes"].append(node)
            kids.append(len(self.doc["nodes"]) - 1)
        if prop:
            self.doc["nodes"].append({"name": "PROP_" + mname, "children": kids, "extras": {"mkd": {"prop": mname}}})
            root_children.append(len(self.doc["nodes"]) - 1)
        else:
            root_children.extend(kids)

    def collision(self, root_children):
        for n, (vid, quads) in enumerate(self.a.collision):
            if not quads:
                continue
            pts, idx = [], []
            for q in quads:
                base = len(pts)
                pts += [tuple(p) for p in q]
                idx += [base + i for k in range(1, len(q) - 1) for i in (0, k, k + 1)]
            col = (1.0, 0.2, 0.2, 0.35) if vid == 0x1F else (0.2, 0.4, 1.0, 0.35) if vid in (1, 2) else (1.0, 0.9, 0.2, 0.35)
            self.doc["materials"].append({"name": "collision_%x" % vid, "alphaMode": "BLEND", "doubleSided": True,
                                          "pbrMetallicRoughness": {"baseColorFactor": list(col), "metallicFactor": 0.0}})
            prim = {"attributes": {"POSITION": self.buf.accessor(pts, FLOAT, "VEC3", ARRAY, minmax=True)},
                    "indices": self.buf.accessor(idx, UINT, "SCALAR", ELEMENTS), "mode": 4,
                    "material": len(self.doc["materials"]) - 1}
            self.doc["meshes"].append({"name": "COL_%X_%d" % (vid, n), "primitives": [prim]})
            self.doc["nodes"].append({"name": "COL_%X_%d" % (vid, n), "mesh": len(self.doc["meshes"]) - 1,
                                      "extras": {"mkd": {"collision": vid, "order": n}}})
            root_children.append(len(self.doc["nodes"]) - 1)

    def run(self, path):
        kids = self.doc["scenes"][0]["nodes"]
        for name, m in self.a.models.items():
            # weapons (skinned, stride 86 / 24 / 22) and models that could not be read stay in the pack as they are
            if isinstance(m, Exception) or any(g.stride not in ARENA_STRIDES for g in m.geos):
                continue
            self.model(name, m, kids, prop=name != "BACKGROUND")
        self.collision(kids)
        self.doc["scenes"][0]["extras"] = {"mkd": {"source": os.path.basename(self.a.path), "collision_name": self.a.col_name}}
        for k in ("textures", "images"):
            if not self.doc[k]:
                del self.doc[k]
        self.doc["buffers"] = [{"byteLength": len(self.buf.data)}]
        self.doc["bufferViews"], self.doc["accessors"] = self.buf.views, self.buf.accessors
        write_glb(path, self.doc, bytes(self.buf.data))


def _unit(n):
    s = (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]) ** 0.5
    return (n[0] / s, n[1] / s, n[2] / s) if s > 1e-6 else (0.0, 1.0, 0.0)


def obj_to_glb(obj, out, name="BACKGROUND"):
    """an OBJ model (with its .mtl pictures) -> a scene with one part node per material"""
    import autorig
    m = autorig.load_obj(obj)
    buf = _Buf()
    doc = {"asset": {"version": "2.0", "generator": "MKD Arena Editor"}, "scene": 0,
           "scenes": [{"name": "arena", "nodes": []}], "nodes": [], "meshes": [], "materials": [],
           "textures": [], "images": [], "samplers": [{"magFilter": 9729, "minFilter": 9987}]}
    mats = sorted({t[3] for t in m.tris})
    for mat in mats:
        tris = [t[:3] for t in m.tris if t[3] == mat]
        used = sorted({i for t in tris for i in t})
        remap = {v: k for k, v in enumerate(used)}
        pos = [m.pos[i] for i in used]
        attr = {"POSITION": buf.accessor(pos, FLOAT, "VEC3", ARRAY, minmax=True),
                "NORMAL": buf.accessor([_unit(m.nrm[i]) for i in used], FLOAT, "VEC3", ARRAY),
                "TEXCOORD_0": buf.accessor([m.uv[i] for i in used], FLOAT, "VEC2", ARRAY)}
        mat_doc = {"name": mat, "doubleSided": True, "extras": {"mkd": {"texture": mat[:31], "mask": ""}},
                   "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0}}
        img = m.textures.get(mat)
        if img is not None:
            b = io.BytesIO()
            img.save(b, "PNG")
            doc["images"].append({"name": mat[:31], "mimeType": "image/png", "bufferView": buf.view(b.getvalue())})
            doc["textures"].append({"source": len(doc["images"]) - 1, "sampler": 0})
            mat_doc["pbrMetallicRoughness"]["baseColorTexture"] = {"index": len(doc["textures"]) - 1}
            if min(img.getchannel("A").getdata()) < 250:
                mat_doc["alphaMode"] = "BLEND"
        else:
            mat_doc["extras"]["mkd"]["texture"] = ""
        doc["materials"].append(mat_doc)
        prim = {"attributes": attr, "mode": 4, "material": len(doc["materials"]) - 1,
                "indices": buf.accessor([remap[i] for t in tris for i in t], UINT, "SCALAR", ELEMENTS)}
        doc["meshes"].append({"name": mat, "primitives": [prim]})
        doc["nodes"].append({"name": "%s_%s" % (name, mat), "mesh": len(doc["meshes"]) - 1})
        doc["scenes"][0]["nodes"].append(len(doc["nodes"]) - 1)
    for k in ("textures", "images"):
        if not doc[k]:
            del doc[k]
    doc["buffers"] = [{"byteLength": len(buf.data)}]
    doc["bufferViews"], doc["accessors"] = buf.views, buf.accessors
    write_glb(out, doc, bytes(buf.data))
    return len(doc["nodes"])


def export(ssf, out):
    a = am.Arena(ssf)
    Exporter(a).run(out)
    return a


if __name__ == "__main__":
    if sys.argv[1] == "obj":
        print("wrote %s: %d parts" % (sys.argv[3], obj_to_glb(sys.argv[2], sys.argv[3])))
    elif sys.argv[1] == "export":
        a = export(sys.argv[2], sys.argv[3])
        print("wrote %s (%d bytes)" % (sys.argv[3], os.path.getsize(sys.argv[3])))
    else:
        sys.exit(__doc__)
