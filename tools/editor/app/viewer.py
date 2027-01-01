"""3D previewer: a fighter body with its textures, skinned on the CPU (numpy), animated with its own
animations. Fixed-function OpenGL 2.1 (PyOpenGL), so it runs on any driver incl. software ones."""
import math
import os
import sys

import numpy as np
from PySide6 import QtCore, QtGui
from PySide6.QtOpenGLWidgets import QOpenGLWidget
import OpenGL
OpenGL.ERROR_ON_COPY = True        # arrays are passed in the right type, never copied
OpenGL.STORE_POINTERS = False      # PyOpenGL can't see Qt's context (EGL); the arrays are kept alive here
from OpenGL import GL              # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import mkd_anim     # noqa: E402
import mkd_geo      # noqa: E402


def _m4(R, P):
    """RW row-vector (R, P) -> 4x4 numpy for row vectors: [x y z 1] @ M"""
    M = np.eye(4, dtype=np.float32)
    M[:3, :3] = np.array(R, dtype=np.float32).reshape(3, 3)
    M[3, :3] = P
    return M


# sidekick fighters (two characters in one body, MK material id bit 0x400 = the second one): which one shows
PARTNER = 0


def _is_partner(mat):
    import struct
    import mkd_model
    e = mkd_model.mk_ext(mat.get("raw", b"")) if mat.get("raw") else None
    return bool(e and struct.unpack_from("<I", e[0], 4)[0] & 0x400)


class Model:
    """GPU-ready data of one fighter body"""
    def __init__(self, body):
        g = body.geo
        self.body = body
        self.pos = np.array(g.pos, dtype=np.float32)
        self.nrm = np.array(g.nrm, dtype=np.float32)
        self.uv = np.array(g.uv[0], dtype=np.float32)
        self.bidx = np.array([b[:3] for b in g.bidx], dtype=np.int32)
        self.bw = np.array([w[:3] for w in g.bw], dtype=np.float32)
        s = self.bw.sum(1, keepdims=True)
        self.bw /= np.where(s > 0, s, 1)
        self.parts = []                 # (texture name, triangle index array)
        import mkd_model
        self.cutout = {t.lower() for t in mkd_model.see_through(body.item)}   # blended in game: alpha-test here
        by = {}
        half = {mi: _is_partner(body.materials[mi]) for mi in {mi for mi, _ in g.meshes}}
        pair = any(half.values())              # no second character: everything shows
        for mi, strip in g.meshes:
            if pair and half[mi] != bool(PARTNER):
                continue
            tris = mkd_model.strip_tris(strip) if len(strip) > 3 else [tuple(strip)]
            by.setdefault(body.materials[mi]["tex"] or "", []).extend(tris)
        for tex, tris in by.items():
            if "stump" in tex.lower():        # dismemberment caps: hidden until a limb comes off
                continue
            self.parts.append((tex, np.array(tris, dtype=np.uint32).reshape(-1)))
        import mkd_model
        # per skin node (by index: GameCube stump nodes repeat ids and have no frame of their own)
        self.inv = np.stack([np.array(m, np.float32).reshape(4, 4) for m in g.invmat])
        self.inv[:, :3, 3] = 0
        self.inv[:, 3, 3] = 1
        bind = np.stack([np.linalg.inv(m) for m in self.inv])
        idx = {f.hid & 0xFFFF: i for i, f in enumerate(body.frames) if f.hid is not None}
        # 0x9nnn = a copy of bone 0x1nnn (separate leg / upper-body trees, GameCube and Deception style)
        self.node_frame = [idx.get(n[0] & 0xFFFF, idx.get(0x1000 | (n[0] & 0xFFF)) if n[0] & 0xF000 == 0x9000 else None)
                           for n in body.nodes]
        self.node_parent = mkd_model.hanim_parents_rw(body.nodes)
        # a node without a frame rides on its parent node: its bind offset from the parent
        self.node_rel = [bind[k] @ np.linalg.inv(bind[p]) if p >= 0 else bind[k]
                         for k, p in enumerate(self.node_parent)]
        lo, hi = self.pos.min(0), self.pos.max(0)
        self.center = (lo + hi) / 2
        self.radius = float(np.linalg.norm(hi - lo)) / 2
        self.textures = {}
        for name, it in body.textures.items():
            try:
                self.textures[name] = mkd_geo.texture_rgba(it)
            except Exception:
                pass

    def skin(self, world, cut=None):
        """world: [(R, P)] per frame -> (positions, normals).
        cut: body frame indices of severed pieces (fx_preview): like the game's cut mesh, a vertex goes wholly with
        the piece or wholly with the body, whichever holds more of its weight (no skin stretched between them)"""
        nw = [None] * len(self.inv)
        for k in range(len(self.inv)):            # parents come before children in the node list
            fi = self.node_frame[k]
            if fi is not None:
                nw[k] = _m4(*world[fi])
            else:
                p = self.node_parent[k]
                nw[k] = self.node_rel[k] @ nw[p] if p >= 0 else self.node_rel[k]
        mats = np.stack([self.inv[k] @ nw[k] for k in range(len(self.inv))])
        bw = self.bw
        self.cut_side = None
        if cut:
            lab = np.zeros(len(self.inv), np.int32)     # 0 = body, n = severed piece n
            for k in range(len(self.inv)):        # nodes without a frame follow their parent
                fi = self.node_frame[k]
                p = self.node_parent[k]
                lab[k] = cut.get(fi, 0) if fi is not None else (lab[p] if p >= 0 else 0)
            m = lab[self.bidx]                    # per vertex: the label holding the most weight wins
            best = np.zeros(len(bw), np.int32)
            bestw = np.full(len(bw), -1.0)
            for L in np.unique(m):
                wl = (bw * (m == L)).sum(1)
                better = wl > bestw
                best[better], bestw[better] = L, wl[better]
            self.cut_side = best
            bw = np.where(m == best[:, None], bw, 0)
            sw = bw.sum(1, keepdims=True)
            bw = bw / np.where(sw > 0, sw, 1)
        p4 = np.concatenate([self.pos, np.ones((len(self.pos), 1), np.float32)], 1)
        out = np.zeros_like(self.pos)
        nout = np.zeros_like(self.nrm)
        for j in range(3):
            M = mats[self.bidx[:, j]]
            w = bw[:, j:j + 1]
            out += w * np.einsum("ni,nij->nj", p4, M)[:, :3]
            nout += w * np.einsum("ni,nij->nj", self.nrm, M[:, :3, :3])
        n = np.linalg.norm(nout, axis=1, keepdims=True)
        return out, nout / np.where(n > 0, n, 1)


class Viewer(QOpenGLWidget):
    frameChanged = QtCore.Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model = None
        self.anim = None
        self.frame = 0.0
        self.speed = 1.0
        self.playing = True
        self.yaw, self.pitch, self.dist = 25.0, 8.0, 3.2
        self.pan = np.zeros(3, np.float32)
        self._tex_ids = {}
        self._dirty_tex = False
        self._last = None
        self.cache = None
        self.partner = None             # (Anim, distance): the opponent of a 2-person clip, same body, in front
        self.fx = None                  # fx_preview.FxSim: fatality effects on the opponent
        self.pcache = None
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000 // 60)
        self.setMinimumSize(320, 320)

    # ---------------------------------------------------------------- data
    def set_body(self, body, bones=None):
        try:
            self._set_body(body, bones)
        except Exception:
            self.model, self.anim, self.cache = None, None, None     # an empty view, never the last fighter's
            self._dirty_tex = True
            self.update()
            raise

    def _set_body(self, body, bones=None):
        self.bones = bones
        self.partner = self.pcache = None
        self.fx = None
        self.model = Model(body) if body else None
        self.anim = None
        self.frame = 0.0
        self._dirty_tex = True
        if self.model:
            h = float(self.model.pos[:, 1].max() - self.model.pos[:, 1].min())
            self.pan = np.array([0, -h * 0.5, 0], np.float32)      # animations stand on y = 0
            self.dist = h * 2.0
        self._update_pose()
        self.update()

    def set_anim(self, anim, partner=None):
        """partner = (Anim, metres in front): the opponent's half of a 2-person clip, drawn with the same body
        facing the fighter (where the game puts him)"""
        self.anim = anim
        self.partner = partner
        self.fx = None
        self.frame = 0.0
        self._update_pose()
        self.update()

    def set_frame(self, f):
        self.frame = float(f)
        self._update_pose()
        self.update()

    def _update_pose(self):
        m = self.model
        if not m:
            self.cache = None
            return
        if self.anim:
            world = mkd_anim.pose(m.body, self.anim, int(self.frame), self.bones)
        else:
            world = mkd_anim.pose(m.body, _NoAnim(), 0)
        self.cache = m.skin(world)
        self.pcache = None
        if self.partner and self.anim:
            pa = self.partner[0]
            pw = mkd_anim.pose(m.body, pa, min(int(self.frame), pa.frames - 1), self.bones)
            if getattr(self, "fx", None):           # fatality effects: severed limbs move like in the game
                try:
                    pw = self.fx.apply(int(self.frame), pw)
                    cut = self.fx.cut(int(self.frame))
                except Exception:
                    import traceback
                    traceback.print_exc()
                    cut = None
            else:
                cut = None
            self.pcache = m.skin(pw, cut)
            self.pside = m.cut_side

    def _tick(self):
        if self.playing and self.anim and self.anim.frames > 1:
            self.frame = (self.frame + self.speed) % self.anim.frames
            self._update_pose()
            self.frameChanged.emit(int(self.frame))
            self.update()

    # ---------------------------------------------------------------- GL
    def initializeGL(self):
        GL.glClearColor(0.16, 0.16, 0.18, 1)
        GL.glEnable(GL.GL_DEPTH_TEST)

    def _upload_textures(self):
        if self._tex_ids:
            # numpy, not a list: ERROR_ON_COPY rejects lists (it made every paint fail after a switch)
            GL.glDeleteTextures(np.array(list(self._tex_ids.values()), np.uint32))
        self._tex_ids = {}
        self._dirty_tex = False
        if not self.model:
            return
        for name, (w, h, rgba) in self.model.textures.items():
            t = GL.glGenTextures(1)
            GL.glBindTexture(GL.GL_TEXTURE_2D, t)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, w, h, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, rgba)
            self._tex_ids[name.lower()] = t
        self._dirty_tex = False

    def resizeGL(self, w, h):
        GL.glViewport(0, 0, w, h)

    def paintGL(self):
        try:
            self._paint()
        except Exception:                       # never leave a black view: log it, keep the next frame alive
            import traceback
            traceback.print_exc()
            self._dirty_tex = False

    def _paint(self):
        if self._dirty_tex:
            self._upload_textures()
        if getattr(self, "key_bg", None):         # picture renders: plain key colour, no floor
            GL.glClearColor(*self.key_bg, 1)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        w, h = max(1, self.width()), max(1, self.height())
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadIdentity()
        f = 1.0 / math.tan(math.radians(20))
        if getattr(self, "cam_path", None) is not None and self.anim:
            f = w / float(h)                         # the game's lens: 90 degrees across (16:9 -> tan 0.5625 up)
        n_, f_ = 0.05, 100.0
        GL.glLoadMatrixf(np.array([[f * h / w, 0, 0, 0], [0, f, 0, 0], [0, 0, (f_ + n_) / (n_ - f_), -1],
                                   [0, 0, 2 * f_ * n_ / (n_ - f_), 0]], np.float32))
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()
        GL.glTranslatef(0, 0, -self.dist)
        GL.glRotatef(self.pitch, 1, 0, 0)
        GL.glRotatef(self.yaw, 0, 1, 0)
        GL.glTranslatef(*[float(x) for x in self.pan])
        self.orbit_mv = np.array(GL.glGetFloatv(GL.GL_MODELVIEW_MATRIX), np.float64).reshape(4, 4)
        cp = getattr(self, "cam_path", None)
        if cp is not None and self.anim:           # fatality camera (fat_camera.py): its frame = this fighter space
            p, r, u, a = (np.array(x, np.float64) for x in cp(self.frame))
            X, Y, Z = -r, u, -a                      # RW camera "right" points left; GL looks down -z
            M = np.eye(4)
            M[:3, 0], M[:3, 1], M[:3, 2] = X, Y, Z
            M[3, :3] = -p @ M[:3, :3]
            GL.glLoadMatrixf(np.ascontiguousarray(M, np.float32))
        if not getattr(self, "key_bg", None):
            self._floor()
        if self.model and not self.anim:        # bind pose: pelvis at 0, put the feet on the floor
            GL.glTranslatef(0, -float(self.model.pos[:, 1].min()), 0)
        if not self.cache:
            return
        self._draw(self.cache, 1.0)
        if self.pcache is not None:             # the opponent: in front, facing the fighter, a little darker
            GL.glPushMatrix()
            GL.glTranslatef(0, 0, float(self.partner[1]))
            GL.glRotatef(180, 0, 1, 0)
            self._draw(self.pcache, 0.7, getattr(self, "pside", None))
            GL.glPopMatrix()
        if getattr(self, "fx", None) is not None and getattr(self, "prop_loader", None) is not None:
            try:
                self._draw_props(self.fx.props(int(self.frame)))
            except Exception:
                import traceback
                traceback.print_exc()
        if getattr(self, "fx", None) is not None and getattr(self.fx, "blood", None) is not None:
            try:
                self._draw_blood(self.fx.particles(int(self.frame)), self.fx.blood.lib)
            except Exception:
                import traceback
                traceback.print_exc()

    def _draw(self, cache, tint, side=None):
        pos, nrm = cache
        L = np.array([0.4, 0.8, 0.45], np.float32)
        L /= np.linalg.norm(L)
        shade = (0.4 + 0.6 * np.clip(nrm @ L, 0, 1)) * tint
        col = np.repeat(shade[:, None], 3, 1).astype(np.float32)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        self._keep = (np.ascontiguousarray(pos, np.float32), col, self.model.uv)
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._keep[0])
        GL.glColorPointer(3, GL.GL_FLOAT, 0, self._keep[1])
        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, self._keep[2])
        for tex, idx in self.model.parts:
            if side is not None:                     # severed piece: drop the triangles across the cut
                tri = side[idx.reshape(-1, 3)]
                same = (tri[:, 0] == tri[:, 1]) & (tri[:, 1] == tri[:, 2])
                idx = np.ascontiguousarray(idx.reshape(-1, 3)[same].reshape(-1))
                if not len(idx):
                    continue
            t = self._tex_ids.get(tex.lower())
            if t:
                GL.glEnable(GL.GL_TEXTURE_2D)
                GL.glBindTexture(GL.GL_TEXTURE_2D, t)
            else:
                GL.glDisable(GL.GL_TEXTURE_2D)
            cut = t and tex.lower() in getattr(self.model, "cutout", ())
            if cut:                                  # see-through material (a kilt hem): drop the cut-out pixels
                GL.glEnable(GL.GL_ALPHA_TEST)
                GL.glAlphaFunc(GL.GL_GREATER, 0.25)
            GL.glDrawElements(GL.GL_TRIANGLES, len(idx), GL.GL_UNSIGNED_INT, idx)
            if cut:
                GL.glDisable(GL.GL_ALPHA_TEST)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)

    def _draw_props(self, live):
        """fatality props (fx_preview.FxSim.props, models from fat_prop_models.Loader) on their bones"""
        if not live:
            return
        tc = self.__dict__.setdefault("_ptex", {})
        L = np.array([0.4, 0.8, 0.45])
        L /= np.linalg.norm(L)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        for key, M in live:
            if key[0] == "propclip":             # an own prop with joints playing a clip (fat_prop_models.posed)
                _, pn, clip, k, held, loop, start, slot, scale = key
                if loop:
                    nf = self.prop_loader.clip_frames(pn, clip)
                    k = k % nf if nf > 0 else k
                mp = self.fx.mapping(start, slot) if self.fx and not held else None
                parts = self.prop_loader.posed(pn, clip, k, held, mp, None if mp else (self.fx.record(slot) if self.fx else None),
                                               1.0 if held else scale)
                tkey = ("propclip", pn, clip)
            else:
                parts, tkey = self.prop_loader(key), key
            for n, p in enumerate(parts or ()):
                tk = (tkey, n, id(p["image"]))
                if tk not in tc:
                    im = p["image"].convert("RGBA")
                    t = int(GL.glGenTextures(1))
                    GL.glBindTexture(GL.GL_TEXTURE_2D, t)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, im.size[0], im.size[1], 0, GL.GL_RGBA,
                                    GL.GL_UNSIGNED_BYTE, im.tobytes())
                    tc[tk] = t
                pos = np.asarray(p["pos"], np.float64) @ M[:3, :3] + M[3, :3]
                nrm = np.asarray(p["nrm"], np.float64) @ M[:3, :3]
                ln = np.linalg.norm(nrm, axis=1, keepdims=True)
                nrm = nrm / np.where(ln > 0, ln, 1)
                shade = 0.45 + 0.55 * np.abs(nrm @ L)
                keep = (np.ascontiguousarray(pos, np.float32),
                        np.ascontiguousarray(np.repeat(shade[:, None], 3, 1), np.float32),
                        np.ascontiguousarray(p["uv"], np.float32),
                        np.ascontiguousarray(np.asarray(p["tris"]).reshape(-1), np.uint32))
                self._pkeep = keep
                GL.glEnable(GL.GL_TEXTURE_2D)
                GL.glBindTexture(GL.GL_TEXTURE_2D, tc[tk])
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, keep[0])
                GL.glColorPointer(3, GL.GL_FLOAT, 0, keep[1])
                GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, keep[2])
                GL.glDrawElements(GL.GL_TRIANGLES, len(keep[3]), GL.GL_UNSIGNED_INT, keep[3])
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)

    def _blood_tex(self, lib, name):
        """GL texture of a blood sprite (blood_fx.Library), uploaded once per context"""
        cache = self.__dict__.setdefault("_btex", {})
        key = (id(lib), name)
        if key not in cache:
            r = lib.rgba(name)
            t = 0
            if r:
                t = int(GL.glGenTextures(1))
                GL.glBindTexture(GL.GL_TEXTURE_2D, t)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, r[0], r[1], 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE,
                                bytes(r[2]))
            cache[key] = t
        return cache[key]

    def _draw_blood(self, live, lib):
        """the game's blood particles (fx_preview / blood_fx): camera-facing sprites, decals flat on the floor"""
        if not live:
            return
        mv = np.array(GL.glGetFloatv(GL.GL_MODELVIEW_MATRIX), np.float64).reshape(4, 4)
        right, up = mv[:3, 0].copy(), mv[:3, 1].copy()
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthMask(GL.GL_FALSE)
        GL.glEnable(GL.GL_TEXTURE_2D)
        GL.glDisable(GL.GL_CULL_FACE)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        corner = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]], np.float64)
        for inst in live:
            n = len(inst.age)
            if not n:
                continue
            e = inst.e
            t = self._blood_tex(lib, e.tex)
            if not t:
                continue
            GL.glBindTexture(GL.GL_TEXTURE_2D, t)
            side = max(1, int(round(math.sqrt(e.cells))))
            h = (np.asarray(inst.size, np.float64) * 0.5)[:, None]
            c, sn = np.cos(inst.rot)[:, None], np.sin(inst.rot)[:, None]
            if e.flat:                                   # decal: flat on the floor
                ax = np.concatenate([c, np.zeros_like(c), sn], 1) * h
                ay = np.concatenate([-sn, np.zeros_like(c), c], 1) * h
            else:                                        # facing the camera
                ax = (right[None] * c + up[None] * sn) * h
                ay = (up[None] * c - right[None] * sn) * h
            pos = np.asarray(inst.pos, np.float64)
            v = pos[:, None, :] + ax[:, None, :] * corner[None, :, 0:1] + ay[:, None, :] * corner[None, :, 1:2]
            cell = inst.cell.astype(np.int64) % (side * side)
            u0, v0 = (cell % side) / side, (cell // side) / side
            d = 1.0 / side
            uv = np.stack([np.stack([u0, v0 + d], 1), np.stack([u0 + d, v0 + d], 1),
                           np.stack([u0 + d, v0], 1), np.stack([u0, v0], 1)], 1)
            col = np.repeat(np.clip(inst.col / 255.0, 0, 1)[:, None, :], 4, 1)
            self._bkeep = (np.ascontiguousarray(v.reshape(-1, 3), np.float32),
                           np.ascontiguousarray(col.reshape(-1, 4), np.float32),
                           np.ascontiguousarray(uv.reshape(-1, 2), np.float32))
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._bkeep[0])
            GL.glColorPointer(4, GL.GL_FLOAT, 0, self._bkeep[1])
            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, self._bkeep[2])
            GL.glDrawArrays(GL.GL_QUADS, 0, 4 * n)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        GL.glDepthMask(GL.GL_TRUE)
        GL.glDisable(GL.GL_BLEND)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glColor4f(1, 1, 1, 1)

    def _floor(self):
        y = 0.0
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glColor3f(0.3, 0.3, 0.33)
        GL.glBegin(GL.GL_LINES)
        for k in range(-10, 11):
            GL.glVertex3f(k * 0.25, y, -2.5)
            GL.glVertex3f(k * 0.25, y, 2.5)
            GL.glVertex3f(-2.5, y, k * 0.25)
            GL.glVertex3f(2.5, y, k * 0.25)
        GL.glEnd()

    # ---------------------------------------------------------------- mouse
    def mousePressEvent(self, e):
        self._last = e.position()

    def mouseMoveEvent(self, e):
        if self._last is None:
            return
        d = e.position() - self._last
        self._last = e.position()
        if e.buttons() & QtCore.Qt.LeftButton:
            self.yaw += d.x() * 0.5
            self.pitch = max(-89, min(89, self.pitch + d.y() * 0.5))
        elif e.buttons() & (QtCore.Qt.RightButton | QtCore.Qt.MiddleButton):
            self.pan[1] -= d.y() * 0.005 * self.dist
        self.update()

    def wheelEvent(self, e):
        self.dist *= 0.9 if e.angleDelta().y() > 0 else 1.1
        self.update()


class _NoAnim:
    frames = 1

    def rotation(self, b, f):
        return None

    def translation(self, f):
        return None
