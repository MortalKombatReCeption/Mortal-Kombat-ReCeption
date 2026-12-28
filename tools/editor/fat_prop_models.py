"""Models the fatality preview draws for prop effects (fatality_fx.PROP_KINDS; src/recomp/fatprops.inc.c):

  ("gore", k)     gameart gore model k (art/gameart.ssf section 1, fatality_fx.GORE_GAMEART)
  ("prop", n)     the fighter's own EDPROP<n> (sh_ section, model_tools.add_fat_prop)
  ("weapon", w)   the fighter's weapon (first weapon style: held model w = 0 right, 1 left)

Each model = parts [{pos (N, 3), nrm, uv, tris (M, 3), image (PIL RGBA), tex}] in the model's own space
(row vectors). Unskinned models are read with tools/arena/arena_model.py (static native meshes, any stride),
weapons with fighter_weapon.model_parts (stride-86 one-bone meshes)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf", "arena")]
import ces            # noqa: E402
import add_special    # noqa: E402


def _texture(items, name):
    import arena_model
    from PIL import Image
    want = (name or "").lower()
    for t, n, b in items:
        if t in (2, 3) and want and (ces.name_of(b) or "").lower() == want:
            try:
                w, h, px = arena_model.texture_rgba(b)
                return Image.frombytes("RGBA", (w, h), px)
            except Exception:
                return None
    return None


def static_parts(items, name):
    """unskinned model `name` of a nested section's items -> parts (frames applied)"""
    import numpy as np
    import arena_model
    from PIL import Image
    item = next(b for t, n, b in items if t == 4 and n == name)
    m = arena_model.read_model(item)
    W = arena_model.world(m.frames) if m.frames else []
    out = []
    for a in (m.atoms or [{"geo": i, "frame": -1} for i in range(len(m.geos))]):
        g = m.geos[a["geo"]]
        pos = np.array(g.pos, float)
        nrm = np.array(g.nrm, float) if len(g.nrm) == g.nv else np.tile([0.0, 1.0, 0.0], (g.nv, 1))
        uv = np.array(g.uv0, float) if len(g.uv0) == g.nv else np.zeros((g.nv, 2))
        if 0 <= a["frame"] < len(W):
            R = np.array(W[a["frame"]][0]).reshape(3, 3)
            pos = pos @ R + np.array(W[a["frame"]][1])
            nrm = nrm @ R
        for mi, tris in arena_model.triangles(g):
            if not tris:
                continue
            tex = g.mats[mi]["tex"] if mi < len(g.mats) else ""
            img = _texture(items, tex) or Image.new("RGBA", (8, 8), (180, 180, 180, 255))
            out.append({"pos": pos, "nrm": nrm, "uv": uv, "tris": np.array(tris, np.int64), "image": img,
                        "tex": tex or name})
    return out


class Loader:
    """key -> parts (cached); None when the model isn't there"""

    def __init__(self, game, f):
        self.game, self.f, self.cache = game, f, {}
        self._rigs, self._poses, self._ranim = {}, {}, {}

    def rig(self, n):
        """prop_rig.Rig of own prop n when it has joints (its kept glTF), else None"""
        if n not in self._rigs:
            self._rigs[n] = None
            try:
                import custom_fatality as CF
                import fighters
                import prop_rig
                p = CF.prop_glb(fighters.mod_path(self.game, self.f.mod), n)
                self._rigs[n] = prop_rig.Rig(p)
            except BaseException:
                pass
        return self._rigs[n]

    def posed(self, n, clip, k, held, mapping, record=None, scale=1.0):
        """parts of prop n at frame k of its clip (prop_rig: the numbers the game plays), in the fighter's space
        (free, mapping = custom_fatality.scene_map) or the prop's own space (held). Without a mapping the built
        record (the installed fatality's section slot) is played the game's way: joint 0 at the root key, the
        others at their bind offsets turned by the keys, all times the prop's scale"""
        rig = self.rig(n)
        if rig is None:
            return None
        if mapping is None and record is not None:
            import numpy as np
            import mkd_anim
            an = self._ranim.setdefault(id(record), mkd_anim.Anim(record))
            k = max(0, min(float(k), an.frames))
            jw = []
            for j in range(len(rig.nodes)):
                q = an.rotation(j, k) or (0.0, 0.0, 0.0, 1.0)
                L = np.array(mkd_anim.quat_rows(q)).reshape(3, 3).T
                p = rig.parent[j]
                if p < 0:
                    jw.append((L, np.array(an.translation(k) or (0.0, 0.0, 0.0))))
                else:
                    jw.append((jw[p][0] @ L, jw[p][1] + jw[p][0] @ (rig.Pb[j] - rig.Pb[p])))
            out = rig.parts(jw)
            for pt in out:                      # the object's scale scales the whole posed prop
                pt["pos"] = pt["pos"] * scale
            return out
        if (n, clip) not in self._poses:
            try:
                self._poses[(n, clip)] = rig.world_poses(clip)
            except BaseException as e:
                print("fatality preview: prop %d clip %s not shown (%s)" % (n, clip, e))
                self._poses[(n, clip)] = None
        poses = self._poses[(n, clip)]
        if not poses:
            return None
        return rig.parts(rig.pose_at(poses, k, None if held else mapping, held))

    def clip_frames(self, n, clip):
        rig = self.rig(n)
        try:
            return int(round(rig.duration(clip) * 60)) if rig else 0
        except BaseException:
            return 0

    def __call__(self, key):
        if key not in self.cache:
            try:
                self.cache[key] = self._load(key)
            except Exception as e:              # a model the preview can't read: not drawn
                print("fatality preview: %s not shown (%s)" % (key, e))
                self.cache[key] = None
        return self.cache[key]

    def _load(self, key):
        import fatality_fx as FX
        import fighter_weapon as FW
        kind, k = key
        if kind == "gore":
            g = open(os.path.join(self.game, "orig", "mkd", "art", "gameart.ssf"), "rb").read()
            items = add_special.sec_items(ces.top_chunks(g)[1][1])
            return static_parts(items, FX.GORE_GAMEART[k])
        if kind == "prop":
            rig = self.rig(k)
            if rig is not None:                 # a prop with joints: from its kept glTF, as built
                return rig.parts()
        d = open(self.f.main, "rb").read()
        if kind == "prop":
            items = add_special.sec_items(ces.top_chunks(d)[FW.sh_index(self.f.sections)][1])
            return static_parts(items, "EDPROP%d" % k)
        row = next((r for r in FW.weapon_slots(self.f) if r.get("weapon") and r.get("held")), None)
        if not row:
            return None
        held = row["held"]
        return FW.model_parts(d, self.f.sections, held[min(k, len(held) - 1)])
