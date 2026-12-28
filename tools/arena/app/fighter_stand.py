"""Stand-in fighters for the start points: a disc fighter's body in its bind pose (a T-pose), feet on y 0, facing +x.
Player 1 = Scorpion, player 2 = Sub-Zero (from the game's own orig/mkd/art)."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "..", "editor")]

FIGHTERS = {1: "scorpion.ssf", 2: "subzero.ssf"}
_cache = {}


def load(game, k):
    """{"parts": [(texture key, pos Nx3 f32, uv Nx2 f32, idx M u32)], "images": {key: PIL RGBA}} or None"""
    key = (game, k)
    if key in _cache:
        return _cache[key]
    out = None
    try:
        import mkd_geo
        import mkd_model
        from PIL import Image
        path = os.path.join(game, "orig", "mkd", "art", FIGHTERS[k])
        body = mkd_geo.Body(open(path, "rb").read())
        g = body.geo
        pos = np.array(g.pos, np.float32)
        uv = np.array(g.uv[0], np.float32)
        # bind pose: y up, arms along x, facing +z  ->  feet on 0, facing +x
        pos[:, 1] -= pos[:, 1].min()
        pos = np.stack([pos[:, 2], pos[:, 1], -pos[:, 0]], 1).astype(np.float32)
        by = {}
        for mi, strip in g.meshes:
            tex = body.materials[mi]["tex"] or ""
            if "stump" in tex.lower():
                continue
            tris = mkd_model.strip_tris(strip) if len(strip) > 3 else [tuple(strip)]
            by.setdefault(tex, []).extend(tris)
        images = {}
        for name, it in body.textures.items():
            try:
                w, h, px = mkd_geo.texture_rgba(it)
                images["f%d_%s" % (k, name)] = Image.frombytes("RGBA", (w, h), px)
            except Exception:
                pass
        parts = [("f%d_%s" % (k, t) if "f%d_%s" % (k, t) in images else None, pos, uv, np.array(tris, np.uint32).reshape(-1))
                 for t, tris in by.items()]
        out = {"parts": parts, "images": images}
    except Exception as e:      # noqa: BLE001
        print("[arena editor] stand-in fighter %d: %s" % (k, e))
    _cache[key] = out
    return out
