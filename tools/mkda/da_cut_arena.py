#!/usr/bin/env python3
"""Deadly Alliance's two cut arenas (Senate of Elder Gods, Forest Retreat) -> arena-editor scene (.glb).

  da_cut_arena.py glb <senateofeldergods.ssf|forestretreat.ssf> <out.glb>
  da_cut_arena.py view <ssf> <out.png>          top view (for placing walls)
  da_cut_arena.py mod <game dir> <ssf> [picture.png]   arena-editor project arena_projects/<id> + mods/arena_<id>

Both have a flat floor at y 0 out to ~10 m (measured along both axes): the mod gets a 10 m ring wall and the
game's own start points. Names / music: CUT below.

Both files are on the DA disc but DA's XBE never names them: one RenderWare clump each, a greybox blockout
(flat material colours, normals, no uv and no prelit colours; Senate has one textured sky sphere, soe_sky2).
The glb gets per-vertex colours = material colour x a baked sun + sky light (the game draws the parts unlit
with a white texture, so the shading must be in the vertices) and one 8x8 white picture as texture.
"""
import io, math, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "ssf"), os.path.join(HERE, "..", "editor"), os.path.join(HERE, "..", "arena")]
import da_arena, mkda_rw, mkda_tex
from gltf_io import FLOAT, UINT, _Buf, write_glb

SUN = (0.35, 0.8, 0.45)


def items_of(path):
    d = open(path, "rb").read()
    k, o, s = struct.unpack_from("<3I", d, 0x18)
    return da_arena.da_items(d[o:o + s])


def frame_world(frames):
    W = []
    for fr in frames:
        R = struct.unpack_from("<9f", fr, 0)
        P = struct.unpack_from("<3f", fr, 36)
        par = struct.unpack_from("<i", fr, 48)[0]
        if 0 <= par < len(W):
            pR, pP = W[par]
            R = [sum(R[3 * i + k] * pR[3 * k + j] for k in range(3)) for i in range(3) for j in range(3)]
            P = [sum(P[k] * pR[3 * k + j] for k in range(3)) + pP[j] for j in range(3)]
        W.append((list(R), list(P)))
    return W


def parts(item):
    """[(geo, world R, world P, [material rgba], [texture name])]"""
    frames, src, atoms = da_arena.read_clump(item)
    W = frame_world(frames)
    out = []
    for a, w1 in atoms:
        fi, gi = a[0], a[1]
        g = src[gi]
        cols, texs = [], []
        for m in g.mats:
            st = mkda_rw.chunks(m, 12, len(m))[0]
            cols.append(tuple(m[st[1] + 4:st[1] + 8]))
            texs.append(next((t for t in sorted(da_arena.tex_names([m])) if t), ""))   # texture, not its empty mask
        R, P = W[fi]
        out.append((g, R, P, cols, texs))
    return out


def xf(v, R, P):
    return tuple(v[0] * R[j] + v[1] * R[3 + j] + v[2] * R[6 + j] + P[j] for j in range(3))


def unit(n):
    s = math.sqrt(sum(c * c for c in n)) or 1.0
    return tuple(c / s for c in n)


def view(path, out):
    from PIL import Image, ImageDraw
    it = items_of(path)[0]
    S, img = 4, Image.new("RGB", (1200, 1200), (40, 40, 40))
    dr = ImageDraw.Draw(img)
    tris = []
    for g, R, P, cols, texs in parts(it):
        pos = [xf(v, R, P) for v in g.pos]
        for mi, idx in g.meshes:
            for t in idx if False else [idx[i:i + 3] for i in range(len(idx) - 2)]:
                if len(set(t)) == 3:
                    tris.append(([pos[k] for k in t], cols[mi] if mi < len(cols) else (255, 0, 255, 255), texs[mi] if mi < len(texs) else ""))
    tris.sort(key=lambda t: max(p[1] for p in t[0]))
    for p, c, tx in tris:
        if tx:
            continue
        if max(q[1] for q in p) > 30:
            continue
        dr.polygon([(600 + q[0] * S, 600 + q[2] * S) for q in p], fill=c[:3])
    for r in range(0, 150, 10):
        dr.ellipse((600 - r * S, 600 - r * S, 600 + r * S, 600 + r * S), outline=(90, 90, 90))
    dr.line((600, 0, 600, 1200), fill=(255, 0, 0))
    dr.line((0, 600, 1200, 600), fill=(255, 0, 0))
    img.save(out)


def glb(path, out):
    its = items_of(path)
    buf = _Buf()
    doc = {"asset": {"version": "2.0", "generator": "da_cut_arena"}, "scene": 0,
           "scenes": [{"name": "arena", "nodes": []}], "nodes": [], "meshes": [], "materials": [],
           "textures": [], "images": [], "samplers": [{"magFilter": 9729, "minFilter": 9987}]}
    from PIL import Image

    def image(name, im):
        b = io.BytesIO()
        im.save(b, "PNG")
        doc["images"].append({"name": name, "mimeType": "image/png", "bufferView": buf.view(b.getvalue())})
        doc["textures"].append({"source": len(doc["images"]) - 1, "sampler": 0})
        return len(doc["textures"]) - 1
    white = image("da_white", Image.new("RGBA", (8, 8), (255, 255, 255, 255)))
    # textures of the file (Senate: the sky)
    tex_img = {}
    for x in its:
        if 2 < x[0] < 40 and mkda_tex.is_texture(x):
            t = mkda_tex.decode_mkda(x)
            nm = x[1:1 + x[0]].split(b"\0")[0].decode("latin1").lower()
            w, h = t["w"], t["h"]
            pal = t["palette"]
            px = bytes(b for p in t["pixels"] for b in (pal[4 * p + 2], pal[4 * p + 1], pal[4 * p], 255))
            tex_img[nm] = image(nm, Image.frombytes("RGBA", (w, h), px))
    L = unit(SUN)
    n = 0
    for g, R, P, cols, texs in parts(its[0]):
        pos = [xf(v, R, P) for v in g.pos]
        nrm = [unit(xf(v, R, (0, 0, 0))) for v in g.nrm]
        for mi, idx in g.meshes:
            tris = [tuple(idx[i:i + 3]) if i % 2 == 0 else (idx[i + 1], idx[i], idx[i + 2]) for i in range(len(idx) - 2)]
            tris = [t for t in tris if len(set(t)) == 3]
            used = sorted({k for t in tris for k in t})
            rm = {v: k for k, v in enumerate(used)}
            c = cols[mi]
            tx = texs[mi].lower()
            if tx:              # the sky sphere: textured, full bright, uv from the direction
                uvs = []
                for k in used:
                    d = unit(g.pos[k])
                    uvs.append((0.5 + math.atan2(d[0], d[2]) / (2 * math.pi), 0.5 - math.asin(max(-1, min(1, d[1]))) / math.pi))
                vc = [(1.0, 1.0, 1.0, 1.0)] * len(used)
            else:
                uvs = [(0.0, 0.0)] * len(used)
                vc = []
                for k in used:
                    nn = nrm[k]
                    lit = 0.45 + 0.15 * max(0.0, nn[1]) + 0.55 * max(0.0, sum(nn[j] * L[j] for j in range(3)))
                    vc.append(tuple(min(1.0, c[j] / 255 * lit) for j in range(3)) + (c[3] / 255,))
            attr = {"POSITION": buf.accessor([pos[k] for k in used], FLOAT, "VEC3", 34962, minmax=True),
                    "NORMAL": buf.accessor([nrm[k] for k in used], FLOAT, "VEC3", 34962),
                    "COLOR_0": buf.accessor(vc, FLOAT, "VEC4", 34962),
                    "TEXCOORD_0": buf.accessor(uvs, FLOAT, "VEC2", 34962)}
            mname = tx or "da_white"
            md = {"name": mname, "doubleSided": True, "extras": {"mkd": {"texture": mname, "mask": ""}},
                  "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0,
                                           "baseColorTexture": {"index": tex_img.get(tx, white)}}}
            if c[3] < 255 and not tx:
                md["alphaMode"] = "BLEND"
            doc["materials"].append(md)
            doc["meshes"].append({"name": "m%d" % n, "primitives": [{"attributes": attr, "mode": 4, "material": len(doc["materials"]) - 1,
                                  "indices": buf.accessor([rm[k] for t in tris for k in t], UINT, "SCALAR", 34963)}]})
            doc["nodes"].append({"name": "BACKGROUND_%d" % n, "mesh": len(doc["meshes"]) - 1})
            doc["scenes"][0]["nodes"].append(len(doc["nodes"]) - 1)
            n += 1
    doc["buffers"] = [{"byteLength": len(buf.data)}]
    doc["bufferViews"], doc["accessors"] = buf.views, buf.accessors
    write_glb(out, doc, bytes(buf.data))
    print("%s: %d parts" % (out, n))


CUT = {"senateofeldergods": ("da_senate", "Senate of Elder Gods", "nexus", None),     # has its own sky sphere
       "forestretreat": ("da_forest", "Forest Retreat", "livingforest", "livingforest.ssf")}


def mod(game, path, picture=None):
    import arena_scene, project, shutil
    x = os.path.splitext(os.path.basename(path))[0].lower()
    pid, name, music, sky = CUT[x]
    pr = project.Project(game, pid)
    if os.path.isdir(pr.dir):
        shutil.rmtree(pr.dir)
    tmp = os.path.join(game, "_%s.glb" % pid)
    glb(path, tmp)
    pr = project.new_project(game, pid, tmp, name)
    os.remove(tmp)
    arena_scene.save_markers(pr.scene, [arena_scene.Volume(arena_scene.WALL, arena_scene.ring_quads(10.0))], [], {})
    pr.data["music"] = {"kind": "stock", "name": music}
    if sky:
        pr.data["sky"] = {"kind": "stock", "pack": sky, "turn": 0}
    pr.data["mod"] = {"version": "0.1", "author": "",
                      "description": "Cut arena from Mortal Kombat: Deadly Alliance (%s.ssf, never loaded by DA): "
                                     "Midway's untextured greybox blockout, made from your own disc. Test version." % x}
    if picture:
        shutil.copyfile(picture, pr.path("picture.png"))
    pr.save()
    return project.build(pr)


if __name__ == "__main__":
    if sys.argv[1] == "mod":
        mod(*sys.argv[2:])
    else:
        {"glb": glb, "view": view}[sys.argv[1]](sys.argv[2], sys.argv[3])
