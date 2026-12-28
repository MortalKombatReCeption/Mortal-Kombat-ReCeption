#!/usr/bin/env python3
"""Sky of an arena project: nothing (the void), a picture on a dome, or the sky of a stock arena.

project.json "sky": {"kind": "none"} | {"kind": "picture", "file": "sky.png", "turn": deg}
                  | {"kind": "stock", "pack": "skytemple.ssf", "turn": deg}
The sky is not part of scene.glb: the preview draws it on its own, and the build adds it to a copy of the scene
(SKY_<n> nodes, plain BACKGROUND parts without an id).

  parts(game, sky, project_dir) -> [{"name", "pos" Nx3, "nrm" Nx3, "col" Nx4 (0..1), "uv" Nx2, "tris" Mx3,
                                     "image" PIL RGBA, "tex" name, "blend" bool}]
  with_sky(glb_in, glb_out, parts)   copy of the scene with the sky parts appended
"""
import io
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "editor")]
import arena_model as am   # noqa: E402
from gltf_io import read_glb, write_glb   # noqa: E402

# stock arenas with a sky of their own: (shown name, pack)
TEMPLATES = [
    ("Sky Temple (blue sky, clouds below)", "skytemple.ssf"),
    ("The Pit (night, moon, witch)", "thepit.ssf"),
    ("Falling Cliffs (dusk)", "fallingcliff.ssf"),
    ("Dragon Mountain (moon)", "dragonmountain.ssf"),
    ("Kuatan Palace (layered sky)", "kuatanpalace.ssf"),
    ("Courtyard (day)", "courtyard.ssf"),
    ("Hell's Foundry (fire sky)", "hellsfoundry.ssf"),
    ("Kang's Tomb", "kangtomb.ssf"),
    ("Living Forest", "livingforest.ssf"),
    ("Lost Warriors (sun)", "lostwarriors.ssf"),
    ("Netherbelly", "netherbelly.ssf"),
    ("Portal", "portal.ssf"),
    ("Red Dragon", "reddragon.ssf"),
    ("Fortress (storm)", "fortress.ssf"),
    ("Dark Kahn's arena", "dka.ssf"),
    ("Arcade tower", "ladder.ssf"),
    ("Puzzle tower", "pz_ladder.ssf"),
    ("Krypt", "krypt.ssf"),
    ("Orderrealm (Konquest)", "kq_or1_fight.ssf"),
    ("Outworld (Konquest)", "kq_ow1_fight.ssf"),
]
DOME_RADIUS = 400.0
CLOUD_RADIUS = 360.0


def cloud_picture(cover=0.5, colour=(1, 1, 1), seed=1, w=1024, h=256):
    """clouds made from noise (wraps round left / right): alpha = cloud, `cover` 0 (clear) .. 1 (overcast);
    thinner towards the top of the picture (the dome's top) so the zenith stays open sky"""
    from PIL import Image
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w))
    amp, tot = 1.0, 0.0
    for cells in (4, 8, 16, 32, 64):
        cy = max(2, cells // 4)
        g = rng.random((cy + 1, cells))
        g = np.concatenate([g, g[:, :1]], 1)                       # wraps horizontally
        ys = np.linspace(0, cy, h, endpoint=False)
        xs = np.linspace(0, cells, w, endpoint=False)
        y0, x0 = ys.astype(int), xs.astype(int)
        fy, fx = ys - y0, xs - x0
        fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
        a = g[y0][:, x0] * (1 - fx) + g[y0][:, x0 + 1] * fx
        b = g[np.minimum(y0 + 1, cy)][:, x0] * (1 - fx) + g[np.minimum(y0 + 1, cy)][:, x0 + 1] * fx
        acc += amp * (a * (1 - fy[:, None]) + b * fy[:, None])
        tot += amp
        amp *= 0.55
    n = acc / tot
    t = 0.62 - 0.3 * float(cover)
    al = np.clip((n - t) / 0.18, 0, 1)
    al *= np.clip(np.linspace(0.2, 1.3, h)[:, None], 0, 1)    # picture top = overhead: thinner
    shade = 0.78 + 0.22 * np.clip((n - t) / 0.3, 0, 1)
    rgb = np.stack([shade * float(c) for c in colour], -1)
    img = np.concatenate([rgb, al[:, :, None]], -1)
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), "RGBA")
SKY_RADIUS = 480.0


def _is_sky(mname, mats):
    if mname.upper() == "SKY":
        return True
    texs = [m["tex"].lower() for m in mats if m["tex"]]
    return bool(texs) and all("sky" in t for t in texs)


def stock_parts(game, pack):
    path = os.path.join(game, "orig", "mkd", "art", pack)
    A = am.Arena(path)
    out = []
    for mname, m in A.models.items():
        if isinstance(m, Exception):
            continue
        W = am.world(m.frames)
        for at in m.atoms:
            g = m.geos[at["geo"]]
            if not _is_sky(mname, g.mats):
                continue
            R, P = W[at["frame"]]
            pos = np.array(g.pos, float) @ np.array(R, float).reshape(3, 3) + np.array(P)
            nrm = np.array(g.nrm, float) if g.nrm else np.tile([0.0, 1.0, 0.0], (len(pos), 1))
            col = np.array(g.col, float) / 255.0 if g.col else np.ones((len(pos), 4))
            uv = np.array(g.uv0, float) if g.uv0 else np.zeros((len(pos), 2))
            for mi, tris in am.triangles(g):
                if not tris or mi >= len(g.mats):
                    continue
                tex = g.mats[mi]["tex"]
                img = None
                if tex in A.textures:
                    try:
                        from PIL import Image
                        w, h, px = am.texture_rgba(A.textures[tex])
                        img = Image.frombytes("RGBA", (w, h), px)
                    except Exception:
                        img = None
                if img is None:
                    continue
                a = np.array(img)
                # see-through only where the picture is (clouds, moon); the dome's own vertex alpha fades it into
                # its arena's clear colour, which would hide it here
                blend = bool((a[:, :, 3] < 128).mean() > 0.02)
                col = col.copy()
                col[:, 3] = 1.0
                out.append({"name": "%s_%s" % (os.path.splitext(pack)[0], tex), "pos": pos, "nrm": nrm, "col": col,
                            "uv": uv, "tris": np.array(tris, np.int64), "image": img, "tex": tex, "blend": blend})
    return out


def dome(img, radius=DOME_RADIUS, rows=12, cols=32, low=-20.0):
    """picture wrapped once around a dome from `low` degrees below the horizon to the top"""
    pos, uv, tris = [], [], []
    for r in range(rows + 1):
        el = math.radians(low + (90.0 - low) * r / rows)
        for c in range(cols + 1):
            az = 2 * math.pi * c / cols
            pos.append((radius * math.cos(el) * math.sin(az), radius * math.sin(el), -radius * math.cos(el) * math.cos(az)))
            uv.append((c / cols, 1.0 - r / rows))
    for r in range(rows):
        for c in range(cols):
            a, b = r * (cols + 1) + c, (r + 1) * (cols + 1) + c
            tris += [(a, a + 1, b), (a + 1, b + 1, b)]     # seen from inside
    pos = np.array(pos)
    return {"name": "sky_dome", "pos": pos, "nrm": -pos / radius, "col": np.ones((len(pos), 4)),
            "uv": np.array(uv), "tris": np.array(tris, np.int64), "image": img, "tex": "sky_dome", "blend": False}


def parts(game, sky, project_dir):
    sky = sky or {}
    kind = sky.get("kind", "none")
    out = []
    if kind == "picture" and sky.get("file"):
        from PIL import Image
        p = os.path.join(project_dir, sky["file"])
        if os.path.exists(p):
            img = Image.open(p).convert("RGBA")
            w, h = img.size
            s = min(1.0, 1024.0 / max(w, h))
            if s < 1:
                img = img.resize((max(1, int(w * s)), max(1, int(h * s))))
            out = [dome(img)]
    elif kind == "stock" and sky.get("pack"):
        out = stock_parts(game, sky["pack"])
    if out and kind == "stock":
        # stock skies reach 950 m; the camera of an editor arena (Katakombs' module for new ones) clips at
        # 500-900 m (a 500 m sky showed, Sky Temple's 927 m one didn't): scaled down, same shape
        r = max(float(np.linalg.norm(p["pos"], axis=1).max()) for p in out)
        if r > SKY_RADIUS:
            for p in out:
                p["pos"] = p["pos"] * (SKY_RADIUS / r)
    cl = sky.get("clouds") or {}
    if cl.get("kind") in ("generated", "picture"):
        img = None
        if cl["kind"] == "picture" and cl.get("file") and os.path.exists(os.path.join(project_dir, cl["file"])):
            from PIL import Image
            img = Image.open(os.path.join(project_dir, cl["file"])).convert("RGBA")
            if img.size[0] > 1024:
                img = img.resize((1024, max(1, img.size[1] * 1024 // img.size[0])))
        elif cl["kind"] == "generated":
            img = cloud_picture(float(cl.get("cover", 0.5)), cl.get("colour", [1, 1, 1]), int(cl.get("seed", 1)))
        if img is not None:
            c = dome(img, radius=CLOUD_RADIUS if out else DOME_RADIUS * 0.9, rows=10, cols=32, low=4.0)
            c.update(name="sky_clouds", tex="sky_clouds", blend=True)
            c["extras"] = {"nozwrite": True}
            c["uv"] = c["uv"] * np.array([float(cl.get("repeat", 2)), 1.0])
            sp = float(cl.get("speed", 1.0))
            if sp:
                c["extras"]["motion"] = {"spin": [0, sp, 0], "pivot": "origin", "group": "sky_clouds"}
            out.append(c)
    spin = float(sky.get("spin", 0) or 0)
    if spin:
        for p in out:
            if p.get("name") != "sky_clouds":
                p["extras"] = {"motion": {"spin": [0, spin, 0], "pivot": "origin", "group": "sky"}}
    turn = math.radians(float(sky.get("turn", 0) or 0))
    if turn:
        c, s = math.cos(turn), math.sin(turn)
        R = np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
        for p in out:
            p["pos"] = p["pos"] @ R
            p["nrm"] = p["nrm"] @ R
    return out


def with_sky(glb_in, glb_out, sky_parts):
    """copy of the scene with the sky parts appended as SKY_<n> nodes"""
    doc, binary = read_glb(glb_in)
    out = bytearray(binary)
    for k in ("meshes", "materials", "textures", "images", "accessors", "bufferViews", "nodes", "samplers"):
        doc.setdefault(k, [])

    def view(data, target=None):
        out.extend(b"\0" * ((-len(out)) % 4))
        v = {"buffer": 0, "byteOffset": len(out), "byteLength": len(data)}
        if target:
            v["target"] = target
        doc["bufferViews"].append(v)
        out.extend(data)
        return len(doc["bufferViews"]) - 1

    def acc(arr, ctype, typ, target):
        a = np.ascontiguousarray(arr, np.float32 if ctype == 5126 else np.uint32)
        d = {"bufferView": view(a.tobytes(), target), "componentType": ctype, "count": int(a.shape[0]), "type": typ}
        if typ == "VEC3":
            d["min"], d["max"] = a.min(0).tolist(), a.max(0).tolist()
        doc["accessors"].append(d)
        return len(doc["accessors"]) - 1
    if not doc["samplers"]:
        doc["samplers"].append({"wrapS": 10497, "wrapT": 10497})
    root = doc["scenes"][doc.get("scene", 0)].setdefault("nodes", [])
    for k, p in enumerate(sky_parts):
        bio = io.BytesIO()
        p["image"].save(bio, "PNG")
        doc["images"].append({"bufferView": view(bio.getvalue()), "mimeType": "image/png", "name": p["tex"]})
        doc["textures"].append({"source": len(doc["images"]) - 1, "sampler": 0, "name": p["tex"]})
        doc["materials"].append({"name": p["tex"], "doubleSided": True, "alphaMode": "BLEND" if p["blend"] else "OPAQUE",
                                 "pbrMetallicRoughness": {"baseColorTexture": {"index": len(doc["textures"]) - 1},
                                                          "metallicFactor": 0.0}})
        attr = {"POSITION": acc(p["pos"], 5126, "VEC3", 34962), "NORMAL": acc(p["nrm"], 5126, "VEC3", 34962),
                "COLOR_0": acc(p["col"], 5126, "VEC4", 34962), "TEXCOORD_0": acc(p["uv"], 5126, "VEC2", 34962)}
        idx = acc(np.asarray(p["tris"]).reshape(-1), 5125, "SCALAR", 34963)
        doc["meshes"].append({"name": "SKY_%d" % k, "primitives": [{"attributes": attr, "indices": idx, "mode": 4,
                                                                   "material": len(doc["materials"]) - 1}]})
        ex = {"sky": True}
        ex.update(p.get("extras") or {})
        doc["nodes"].append({"name": "SKY_%d" % k, "mesh": len(doc["meshes"]) - 1, "extras": {"mkd": ex}})
        root.append(len(doc["nodes"]) - 1)
    doc["buffers"] = [{"byteLength": len(out)}]
    write_glb(glb_out, doc, bytes(out))


if __name__ == "__main__":
    game = sys.argv[1]
    for name, pack in TEMPLATES:
        try:
            ps = stock_parts(game, pack)
            print("%-40s %-22s %d parts, %d triangles" % (name, pack, len(ps), sum(len(p["tris"]) for p in ps)))
        except Exception as e:
            print("%-40s %-22s ERROR %s" % (name, pack, e))
