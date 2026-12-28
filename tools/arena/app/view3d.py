"""3D view of an arena project: the textured model, collision (see-through red walls / blue floors), trap boxes
(orange) and start points. Fixed-function OpenGL 2.1 like the character editor's viewer.
Mouse: left drag = turn, right / middle drag = move, wheel = zoom. Keys W A S D Q E move the look point.
Click = pick the part under the mouse, Ctrl + click = add it to / take it out of the picked ones, Ctrl + A = pick
everything shown, Esc = none, Delete = remove the picked ones. With parts picked: Ctrl + left drag = move them along
the floor (Ctrl + Shift = up / down), Ctrl + wheel = turn them, Shift + wheel = resize them (several turn and resize
together about their common middle). Picked parts also get a gizmo: drag the red / green / blue arrow to move them
along x / up / z, the yellow ring to turn them (Shift = 1 degree steps). The start points show stand-in fighters
(T-pose), the
sky (project setting) is drawn behind everything."""
import math

import numpy as np
from PySide6 import QtCore
from PySide6.QtOpenGLWidgets import QOpenGLWidget
import OpenGL
OpenGL.ERROR_ON_COPY = True
OpenGL.STORE_POINTERS = False
from OpenGL import GL      # noqa: E402

import arena_scene   # noqa: E402
import fighter_stand  # noqa: E402


class View3D(QOpenGLWidget):
    picked = QtCore.Signal(object)        # group key or None
    edited = QtCore.Signal(object)        # group key whose edit changed
    marker_picked = QtCore.Signal(object)  # a trap zone / wall / floor area (layout object) or None
    marker_deleted = QtCore.Signal(object)
    delete_requested = QtCore.Signal()     # Delete with models picked (the window decides: parts or a death trap)
    weapon_picked = QtCore.Signal(object)  # index in the project's "pickups" or None
    weapon_moved = QtCore.Signal(int, float, float, float)   # pick-up weapon dragged to x, y, z (live)
    weapon_turned = QtCore.Signal(int, float)                # its turn about y (degrees, live)
    weapon_done = QtCore.Signal(int)       # its drag ended

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene = None
        self.yaw, self.pitch, self.dist = 0.0, 15.0, 7.0
        self.target = np.array([0.0, 1.0, 0.0])
        self.show_model, self.show_col, self.show_traps = True, True, True
        self.hidden, self.highlight, self.groups = set(), None, {}
        self._lit, self._dragged = set(), False
        self._tex, self._dirty = {}, False
        self._last = None
        self._press = None
        self.marker = None              # picked trap zone / collision volume
        self._giz = None                # gizmo drag: (kind, press point, start t, start turn, start angle)
        self.game = None
        self.sky = []                   # arena_sky parts
        self.props = []                 # extra parts drawn in place (the pick-up weapons; "pickup" = its index)
        self.weapon_spots = []          # (x, y, z) of each pick-up weapon (the gizmo's place)
        self.weapon_turns = []          # its turn about y (degrees)
        self.weapon = None              # picked pick-up weapon (index) or None
        self.lighting = None            # arena_extras lighting (preview: the build bakes it into the parts)
        self._litcol = {}
        self._sky_dirty = False
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setMinimumSize(360, 300)

    def group_of(self, nm):
        return self.groups.get(nm, nm) if self.groups else nm

    def relight(self):
        self._litcol = {}
        self.update()

    def _lit_colours(self, sd, nm, pos, col):
        """vertex colours with the project's lighting (the project's own parts only, as the build does)"""
        L = self.lighting
        if not L or not L.get("on") or sd.part_info.get(nm, ("", "new"))[1] != "new":
            return col
        k = id(pos)
        if k not in self._litcol:
            import arena_extras
            p = np.asarray(pos, np.float64)
            # normals of the triangles, spread to their corners
            n = np.zeros_like(p)
            idx = None
            for part in sd.parts:
                if part[1] is pos:
                    idx = part[4].reshape(-1, 3)
            if idx is not None and len(idx):
                fn = np.cross(p[idx[:, 1]] - p[idx[:, 0]], p[idx[:, 2]] - p[idx[:, 0]])
                for j in range(3):
                    np.add.at(n, idx[:, j], fn)
            n /= np.linalg.norm(n, axis=1)[:, None] + 1e-9
            f = arena_extras.light_at(L, p, n)
            c = np.array(col, np.float32).copy()
            c[:, :3] = np.clip(c[:, :3] * f, 0, 1)
            self._litcol[k] = c
        return self._litcol[k]

    def set_props(self, parts):
        self.props = parts or []
        self._sky_dirty = True
        self.update()

    def _props(self):
        if not self.props or not self.show_model:
            return
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        for k, p in enumerate(self.props):
            if "_gl" not in p:
                p["_gl"] = (np.ascontiguousarray(p["pos"], np.float32), np.ascontiguousarray(p["col"], np.float32),
                            np.ascontiguousarray(p["uv"], np.float32),
                            np.ascontiguousarray(np.asarray(p["tris"]).reshape(-1), np.uint32))
            pos, col, uv, idx = p["_gl"]
            t = self._tex.get("prop%d" % k)
            if t:
                GL.glEnable(GL.GL_TEXTURE_2D)
                GL.glBindTexture(GL.GL_TEXTURE_2D, t)
            else:
                GL.glDisable(GL.GL_TEXTURE_2D)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, pos)
            GL.glColorPointer(4, GL.GL_FLOAT, 0, col)
            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uv)
            GL.glDrawElements(GL.GL_TRIANGLES, len(idx), GL.GL_UNSIGNED_INT, idx)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        GL.glDisable(GL.GL_TEXTURE_2D)

    def set_sky(self, parts):
        self.sky = parts or []
        self._sky_dirty = True
        self.update()

    def set_scene(self, sd, reset_camera=True):
        self.scene = sd
        if self.marker is not None:
            self.marker = None
            self.marker_picked.emit(None)
        self._dirty = True
        if sd and reset_camera:
            self.target = np.array([0.0, 1.0, 0.0])
            self.dist, self.yaw, self.pitch = 7.0, 0.0, 15.0        # inside a 9 m ring wall
        self.update()

    # ------------------------------------------------------------- GL
    def initializeGL(self):
        GL.glClearColor(0.12, 0.12, 0.14, 1)
        GL.glEnable(GL.GL_DEPTH_TEST)

    def resizeGL(self, w, h):
        GL.glViewport(0, 0, w, h)

    def _upload(self):
        if self._tex:
            GL.glDeleteTextures(np.array(list(self._tex.values()), np.uint32))
        self._tex = {}
        self._dirty = self._sky_dirty = False
        imgs = dict(self.scene.images) if self.scene else {}
        for k, p in enumerate(self.sky):
            imgs["sky%d" % k] = p["image"]
        for k, p in enumerate(self.props):
            imgs["prop%d" % k] = p["image"]
        for f in (1, 2):
            st = fighter_stand.load(self.game, f) if self.game else None
            for key, img in (st or {}).get("images", {}).items():
                a = np.array(img.convert("RGBA"))
                a[:, :, 3] = 255                    # fighter alpha = gloss mask, not see-through
                from PIL import Image
                imgs[key] = Image.fromarray(a, "RGBA")
        for key, img in imgs.items():
            if img is None:
                continue
            w, h = img.size
            t = GL.glGenTextures(1)
            GL.glBindTexture(GL.GL_TEXTURE_2D, t)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_REPEAT)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_REPEAT)
            GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, w, h, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE,
                            np.frombuffer(img.tobytes(), np.uint8))
            self._tex[key] = t

    def paintGL(self):
        try:
            self._paint()
        except Exception:
            import traceback
            traceback.print_exc()
        # blended draws leave alpha < 1 in the frame buffer; Qt composites the widget with it (the sky came out
        # cyan in the window): make the picture opaque
        GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_TRUE)
        GL.glClearColor(0, 0, 0, 1)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
        GL.glClearColor(0.12, 0.12, 0.14, 1)

    def _camera(self):
        cy, sy = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        cp, sp = math.cos(math.radians(self.pitch)), math.sin(math.radians(self.pitch))
        return self.target + self.dist * np.array([sy * cp, sp, cy * cp])

    def _paint(self):
        if self._dirty or self._sky_dirty:
            self._upload()
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        w, h = max(1, self.width()), max(1, self.height())
        f = 1.0 / math.tan(math.radians(30))
        n_, f_ = 0.2, 4000.0
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadMatrixf(np.array([[f * h / w, 0, 0, 0], [0, f, 0, 0], [0, 0, (f_ + n_) / (n_ - f_), -1],
                                   [0, 0, 2 * f_ * n_ / (n_ - f_), 0]], np.float32))
        GL.glMatrixMode(GL.GL_MODELVIEW)
        eye = self._camera()
        fw = self.target - eye
        fw /= np.linalg.norm(fw)
        rt = np.cross(fw, [0, 1, 0])
        rt /= max(1e-6, np.linalg.norm(rt))
        up = np.cross(rt, fw)
        M = np.eye(4, dtype=np.float32)
        M[0, :3], M[1, :3], M[2, :3] = rt, up, -fw
        M[:3, 3] = -M[:3, :3] @ eye
        GL.glLoadMatrixf(np.ascontiguousarray(M.T))
        self._sky()
        self._grid()
        sd = self.scene
        if not sd:
            return
        if self.show_model:
            self._model(sd)
        self._props()
        if self.show_col:
            self._volumes(sd)
        if self.show_traps:
            self._traps(sd)
        self._spawns(sd)
        self._marker_outline()
        self._gizmo()

    def _sky(self):
        if not self.sky:
            return
        GL.glDepthMask(GL.GL_FALSE)
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glPushMatrix()
        eye = self._camera()
        GL.glTranslatef(float(eye[0]) * 0.98, float(eye[1]) * 0.98, float(eye[2]) * 0.98)   # far away: barely moves
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        for k, p in enumerate(self.sky):
            if "_gl" not in p:
                p["_gl"] = (np.ascontiguousarray(p["pos"], np.float32), np.ascontiguousarray(p["col"], np.float32),
                            np.ascontiguousarray(p["uv"], np.float32),
                            np.ascontiguousarray(np.asarray(p["tris"]).reshape(-1), np.uint32))
            pos, col, uv, idx = p["_gl"]
            t = self._tex.get("sky%d" % k)
            if t:
                GL.glEnable(GL.GL_TEXTURE_2D)
                GL.glBindTexture(GL.GL_TEXTURE_2D, t)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, pos)
            GL.glColorPointer(4, GL.GL_FLOAT, 0, col)
            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uv)
            GL.glDrawElements(GL.GL_TRIANGLES, len(idx), GL.GL_UNSIGNED_INT, idx)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glPopMatrix()
        GL.glDisable(GL.GL_BLEND)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthMask(GL.GL_TRUE)

    def _grid(self):
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glColor3f(0.25, 0.25, 0.28)
        GL.glBegin(GL.GL_LINES)
        for k in range(-20, 21):
            GL.glVertex3f(k, -0.03, -20)         # just under a floor at 0, so the floor hides it
            GL.glVertex3f(k, -0.03, 20)
            GL.glVertex3f(-20, -0.03, k)
            GL.glVertex3f(20, -0.03, k)
        GL.glEnd()

    def _model(self, sd):
        self._lit = set(sd.selection) if sd.selection else ({self.highlight} if self.highlight is not None else set())
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        for blend in (False, True):
            for key, pos, uv, col, idx, alpha, nm in sd.parts:
                g = sd.group_of.get(nm, nm)
                gone = sd.removed(g)
                lit = self.group_of(nm) in self._lit
                col = self._lit_colours(sd, nm, pos, col)
                if ((alpha == "BLEND" or (gone and lit)) != blend) or self.group_of(nm) in self.hidden or (gone and not lit):
                    continue
                if lit:
                    col = col * np.array([1.0, 0.45, 0.45, 1.0], np.float32) + np.array([0.6, 0, 0, 0], np.float32)
                    if gone:
                        col = col * np.array([1, 1, 1, 0.3], np.float32)
                M = sd.matrix(g)
                if M is not None:
                    GL.glPushMatrix()
                    GL.glMultMatrixf(np.ascontiguousarray(M.T, np.float32))
                t = self._tex.get(key)
                if t:
                    GL.glEnable(GL.GL_TEXTURE_2D)
                    GL.glBindTexture(GL.GL_TEXTURE_2D, t)
                else:
                    GL.glDisable(GL.GL_TEXTURE_2D)
                if alpha == "MASK":
                    GL.glEnable(GL.GL_ALPHA_TEST)
                    GL.glAlphaFunc(GL.GL_GREATER, 0.3)
                if blend:
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                    GL.glDepthMask(GL.GL_FALSE)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, pos)
                GL.glColorPointer(4, GL.GL_FLOAT, 0, col)
                GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uv)
                GL.glDrawElements(GL.GL_TRIANGLES, len(idx), GL.GL_UNSIGNED_INT, idx)
                if M is not None:
                    GL.glPopMatrix()
                GL.glDisable(GL.GL_ALPHA_TEST)
                GL.glDisable(GL.GL_BLEND)
                GL.glDepthMask(GL.GL_TRUE)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)

    def _volumes(self, sd):
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthMask(GL.GL_FALSE)
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)      # lies on the model's own floor: draw it in front
        GL.glPolygonOffset(-2, -8)
        for v in sd.volumes:
            c = arena_scene.COL_COLOURS.get(v.id, arena_scene.OTHER_COLOUR)
            GL.glColor4f(*c)
            for q in v.quads:
                GL.glBegin(GL.GL_POLYGON)
                for p in q:
                    GL.glVertex3f(*p)
                GL.glEnd()
            GL.glColor4f(c[0], c[1], c[2], 0.9)
            for q in v.quads:
                GL.glBegin(GL.GL_LINE_LOOP)
                for p in q:
                    GL.glVertex3f(*p)
                GL.glEnd()
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glDepthMask(GL.GL_TRUE)
        GL.glDisable(GL.GL_BLEND)

    def _traps(self, sd):
        GL.glLineWidth(2)
        for t in sd.traps:
            x0, z0, x1, z1, y0, y1 = t.box()
            GL.glColor3f(1.0, 0.55, 0.0) if t.kind != "wall" else GL.glColor3f(0.7, 0.4, 1.0)
            for y in (y0, y1):
                GL.glBegin(GL.GL_LINE_LOOP)
                for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1)):
                    GL.glVertex3f(x, y, z)
                GL.glEnd()
            GL.glBegin(GL.GL_LINES)
            for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1)):
                GL.glVertex3f(x, y0, z)
                GL.glVertex3f(x, y1, z)
            GL.glEnd()
        GL.glLineWidth(1)

    def _spawns(self, sd):
        sp = sd.spawns
        for k, (x, y, z) in sp.items():
            st = fighter_stand.load(self.game, k) if self.game else None
            if not st:
                continue
            o = sp.get(3 - k)
            yaw = math.degrees(math.atan2(-(o[2] - z), o[0] - x)) if o else (0.0 if k == 1 else 180.0)
            GL.glPushMatrix()
            GL.glTranslatef(float(x), float(y), float(z))
            GL.glRotatef(yaw, 0, 1, 0)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glColor4f(1, 1, 1, 1)
            for key, pos, uv, idx in st["parts"]:
                t = self._tex.get(key)
                if t:
                    GL.glEnable(GL.GL_TEXTURE_2D)
                    GL.glBindTexture(GL.GL_TEXTURE_2D, t)
                else:
                    GL.glDisable(GL.GL_TEXTURE_2D)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, pos)
                GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uv)
                GL.glDrawElements(GL.GL_TRIANGLES, len(idx), GL.GL_UNSIGNED_INT, idx)
            GL.glDisable(GL.GL_TEXTURE_2D)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glPopMatrix()
        GL.glPointSize(9)
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glBegin(GL.GL_POINTS)
        for k, (x, y, z) in sd.spawns.items():
            GL.glColor3f(0.2, 1.0, 0.3) if k == 1 else GL.glColor3f(0.2, 0.8, 1.0)
            GL.glVertex3f(x, y + 0.05, z)
        GL.glEnd()
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glPointSize(1)

    # ------------------------------------------------------------- trap zones / walls / floors
    def _marker_outline(self):
        m, sd = self.marker, self.scene
        if m is None or sd is None or (m not in sd.traps and m not in sd.volumes):
            return
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glLineWidth(3)
        GL.glColor3f(1, 1, 1)
        if isinstance(m, arena_scene.Trap):
            x0, z0, x1, z1, y0, y1 = m.box()
            for y in (y0, y1):
                GL.glBegin(GL.GL_LINE_LOOP)
                for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1)):
                    GL.glVertex3f(x, y, z)
                GL.glEnd()
            GL.glBegin(GL.GL_LINES)
            for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1)):
                GL.glVertex3f(x, y0, z)
                GL.glVertex3f(x, y1, z)
            GL.glEnd()
        else:
            for q in m.quads:
                GL.glBegin(GL.GL_LINE_LOOP)
                for p in q:
                    GL.glVertex3f(*p)
                GL.glEnd()
        GL.glLineWidth(1)
        GL.glEnable(GL.GL_DEPTH_TEST)

    def _pick_marker(self, pt):
        """(distance, object) of the nearest trap zone box / collision volume quad under the mouse, or None"""
        sd = self.scene
        if not sd:
            return None
        o, d = self._ray(pt)
        best = None
        if self.show_traps:
            for t in sd.traps:
                x0, z0, x1, z1, y0, y1 = t.box()
                lo, hi = np.array([x0, y0, z0]), np.array([x1, y1, z1])
                with np.errstate(divide="ignore", invalid="ignore"):
                    t1, t2 = (lo - o) / d, (hi - o) / d
                tn = np.nanmax(np.minimum(t1, t2))
                tf = np.nanmin(np.maximum(t1, t2))
                if tf >= max(tn, 0.05):
                    tt = tn if tn > 0.05 else tf
                    if best is None or tt < best[0]:
                        best = (float(tt), t)
        if self.show_col:
            for v in sd.volumes:
                for q in v.quads:
                    for a, b, c in ((q[0], q[1], q[2]), (q[0], q[2], q[3])) if len(q) == 4 else ((q[0], q[1], q[2]),):
                        a, b, c = np.array(a), np.array(b), np.array(c)
                        e1, e2 = b - a, c - a
                        pv = np.cross(d, e2)
                        det = e1 @ pv
                        if abs(det) < 1e-9:
                            continue
                        tv = o - a
                        u = (tv @ pv) / det
                        qv = np.cross(tv, e1)
                        w = (d @ qv) / det
                        tt = (e2 @ qv) / det
                        if u >= 0 and w >= 0 and u + w <= 1 and tt > 0.05 and (best is None or tt < best[0]):
                            best = (float(tt), v)
        return best

    def _model_t(self, pt):
        """distance to the nearest model part under the mouse (inf if none)"""
        g = self.pick(pt)
        return (g, self._last_pick_t) if g is not None else (None, float("inf"))

    def set_marker(self, m):
        self.marker = m
        self.marker_picked.emit(m)
        self.update()

    def delete_marker(self):
        m, sd = self.marker, self.scene
        if m is None or sd is None:
            return False
        if m in sd.traps:
            sd.traps.remove(m)
        elif m in sd.volumes:
            sd.volumes.remove(m)
        else:
            return False
        self.marker = None
        self.marker_deleted.emit(m)
        self.marker_picked.emit(None)
        self.update()
        return True

    # ------------------------------------------------------------- gizmo
    AXES = ((0, (1.0, 0.25, 0.25)), (1, (0.3, 1.0, 0.3)), (2, (0.35, 0.55, 1.0)))

    def _giz_pivot(self):
        """(world point, arrow length, ring radius) of the picked parts' gizmo, or None"""
        sel = self.selection()
        sd = self.scene
        if self.weapon is not None and self.weapon < len(self.weapon_spots) and self.show_model:
            P = np.array(self.weapon_spots[self.weapon], float)
            L = max(0.3, 0.16 * float(np.linalg.norm(self._camera() - P)))
            return P, L, L * 1.25
        if not sel or sd is None or not self.show_model or sd.locked(sel):
            return None
        if len(sel) == 1:
            if sd.removed(sel[0]):
                return None
            P = sd.pivot(sel[0]) + np.array(sd.edit(sel[0]).t)
        else:
            g = sd.target(sel)
            P = g.centre + np.array(g.t)
        L = max(0.3, 0.16 * float(np.linalg.norm(self._camera() - P)))
        return P, L, L * 1.25

    def _proj(self, p):
        """screen point of a world point (None behind the camera)"""
        w, h = max(1, self.width()), max(1, self.height())
        eye = self._camera()
        fw = self.target - eye
        fw /= np.linalg.norm(fw)
        rt = np.cross(fw, [0, 1, 0])
        rt /= max(1e-6, np.linalg.norm(rt))
        up = np.cross(rt, fw)
        v = np.asarray(p, float) - eye
        z = float(v @ fw)
        if z < 0.05:
            return None
        f = 1.0 / math.tan(math.radians(30))
        x = float(v @ rt) / z * f / (w / h)
        y = float(v @ up) / z * f
        return np.array([(x + 1) / 2 * w, (1 - y) / 2 * h])

    def _ring_pts(self, P, R, n=48):
        return [P + R * np.array([math.cos(a), 0.0, math.sin(a)]) for a in np.linspace(0, 2 * math.pi, n + 1)]

    def _gizmo(self):
        gp = self._giz_pivot()
        if not gp:
            return
        P, L, R = gp
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_TEXTURE_2D)
        active = self._giz[0] if self._giz else None
        GL.glLineWidth(4)
        GL.glColor3f(1.0, 0.85, 0.2) if active != "turn" else GL.glColor3f(1, 1, 1)
        GL.glBegin(GL.GL_LINE_STRIP)
        for q in self._ring_pts(P, R):
            GL.glVertex3f(*q)
        GL.glEnd()
        for ax, col in self._axes():
            d = np.zeros(3)
            d[ax] = 1.0
            GL.glColor3f(1, 1, 1) if active == ax else GL.glColor3f(*col)
            GL.glBegin(GL.GL_LINES)
            GL.glVertex3f(*P)
            GL.glVertex3f(*(P + d * L))
            GL.glEnd()
            # arrow head: a small cone of lines
            o1 = np.roll(d, 1) * L * 0.08
            o2 = np.roll(d, 2) * L * 0.08
            tip, base = P + d * L * 1.12, P + d * L * 0.92
            GL.glBegin(GL.GL_TRIANGLE_FAN)
            GL.glVertex3f(*tip)
            for a in np.linspace(0, 2 * math.pi, 9):
                GL.glVertex3f(*(base + o1 * math.cos(a) + o2 * math.sin(a)))
            GL.glEnd()
        GL.glPointSize(10)
        GL.glColor3f(1, 1, 1)
        GL.glBegin(GL.GL_POINTS)
        GL.glVertex3f(*P)
        GL.glEnd()
        GL.glPointSize(1)
        GL.glLineWidth(1)
        GL.glEnable(GL.GL_DEPTH_TEST)

    def _giz_hit(self, pt):
        """0 / 1 / 2 = arrow of that axis, "turn" = the ring, None"""
        gp = self._giz_pivot()
        if not gp:
            return None
        P, L, R = gp
        m = np.array([pt.x(), pt.y()])
        c = self._proj(P)
        if c is None:
            return None
        best, bd = None, 9.0
        for ax, _col in self._axes():
            d = np.zeros(3)
            d[ax] = 1.0
            e = self._proj(P + d * L * 1.12)
            if e is None:
                continue
            u = e - c
            t = max(0.0, min(1.0, float((m - c) @ u / max(1e-9, u @ u))))
            dist = float(np.linalg.norm(c + u * t - m))
            if dist < bd and t > 0.15:
                best, bd = ax, dist
        if best is not None:
            return best
        pts = [self._proj(q) for q in self._ring_pts(P, R)]
        for a, b in zip(pts, pts[1:]):
            if a is None or b is None:
                continue
            u = b - a
            t = max(0.0, min(1.0, float((m - a) @ u / max(1e-9, u @ u))))
            if np.linalg.norm(a + u * t - m) < 8:
                return "turn"
        return None

    def _axes(self):
        return list(self.AXES)

    def _giz_drag(self, pt, shift):
        kind, p0, t0, turn0, a0 = self._giz
        P, L, R = self._giz_pivot()
        if self.weapon is not None and kind == "turn":
            q = self._floor_point(pt, P[1])
            if q is None:
                return
            a1 = math.degrees(math.atan2(q[2] - P[2], q[0] - P[0]))
            step = 1 if shift else 5
            deg = round((a1 - a0) / step) * step
            self._turn_weapon(self.weapon, ((turn0 - deg + 180) % 360) - 180)
            return
        if self.weapon is not None:
            d = np.zeros(3)
            d[kind] = 1.0
            c, e = self._proj(P), self._proj(P + d * L)
            if c is None or e is None:
                return
            u = e - c
            m = np.array([pt.x() - p0.x(), pt.y() - p0.y()])
            new = list(t0)
            new[kind] = round(t0[kind] + float(m @ u / max(1e-9, u @ u)) * L, 2)
            self._move_weapon(self.weapon, new[0], new[2], new[1])
            return
        ed = self._target()
        if kind == "turn":
            q = self._floor_point(pt, P[1])
            if q is None:
                return
            a1 = math.degrees(math.atan2(q[2] - P[2], q[0] - P[0]))
            step = 1 if shift else 5
            deg = round((a1 - a0) / step) * step
            ed.turn = (turn0 - deg) % 360
        else:
            d = np.zeros(3)
            d[kind] = 1.0
            c, e = self._proj(P), self._proj(P + d * L)
            if c is None or e is None:
                return
            u = e - c
            m = np.array([pt.x() - p0.x(), pt.y() - p0.y()])
            amount = float(m @ u / max(1e-9, u @ u)) * L
            ed.t[kind] = round(t0[kind] + amount, 2)
        self._changed(ed)

    # ------------------------------------------------------------- input
    def _ray(self, pt):
        w, h = max(1, self.width()), max(1, self.height())
        eye = self._camera()
        fw = self.target - eye
        fw /= np.linalg.norm(fw)
        rt = np.cross(fw, [0, 1, 0])
        rt /= max(1e-6, np.linalg.norm(rt))
        up = np.cross(rt, fw)
        f = 1.0 / math.tan(math.radians(30))
        x, y = 2 * pt.x() / w - 1, 1 - 2 * pt.y() / h
        d = fw + rt * x * (w / h) / f + up * y / f
        return eye, d / np.linalg.norm(d)

    def pick(self, pt):
        """group key of the nearest visible part under the mouse"""
        sd = self.scene
        if not sd or not self.show_model:
            return None
        o, d = self._ray(pt)
        best, bt = None, 1e9
        for key, pos, uv, col, idx, alpha, nm in sd.parts:
            g = sd.group_of.get(nm, nm)
            if self.group_of(nm) in self.hidden or sd.removed(g):
                continue
            M = sd.matrix(g)
            P = pos if M is None else (pos @ M[:3, :3].T + M[:3, 3])
            T = P[idx.reshape(-1, 3)]
            e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
            pv = np.cross(d, e2)
            det = (e1 * pv).sum(1)
            ok = np.abs(det) > 1e-9
            inv = np.where(ok, 1.0 / np.where(ok, det, 1), 0)
            tv = o - T[:, 0]
            u = (tv * pv).sum(1) * inv
            qv = np.cross(tv, e1)
            v = (d * qv).sum(1) * inv
            t = (e2 * qv).sum(1) * inv
            hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0.05)
            if hit.any():
                tm = t[hit].min()
                if tm < bt:
                    best, bt = g, tm
        self._last_pick_t = bt
        return best

    def _pick_weapon(self, pt):
        """(index, distance) of the nearest pick-up weapon under the mouse, (None, inf) if none"""
        if not self.props or not self.show_model:
            return None, float("inf")
        o, d = self._ray(pt)
        best, bt = None, float("inf")
        for p in self.props:
            if p.get("pickup") is None:
                continue
            T = np.asarray(p["pos"], float)[np.asarray(p["tris"]).reshape(-1, 3)]
            e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
            pv = np.cross(d, e2)
            det = (e1 * pv).sum(1)
            ok = np.abs(det) > 1e-9
            inv = np.where(ok, 1.0 / np.where(ok, det, 1), 0)
            tv = o - T[:, 0]
            u = (tv * pv).sum(1) * inv
            qv = np.cross(tv, e1)
            v = (d * qv).sum(1) * inv
            t = (e2 * qv).sum(1) * inv
            hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0.05)
            if hit.any() and t[hit].min() < bt:
                best, bt = p["pickup"], float(t[hit].min())
        return best, bt

    def set_weapon(self, i, emit=True):
        if i == self.weapon:
            return
        self.weapon = i
        if emit:
            self.weapon_picked.emit(i)
        self.update()

    def _move_weapon(self, i, x, z, y=None):
        """drag: the weapon's parts move here at once; the window saves and rebuilds them when the drag ends.
        An arena weapon's marker (blended) stays on the floor"""
        ox, oy, oz = self.weapon_spots[i]
        y = oy if y is None else y
        dx, dy, dz = x - ox, y - oy, z - oz
        if not dx and not dz and not dy:
            return
        for p in self.props:
            if p.get("pickup") == i:
                p["pos"] = np.asarray(p["pos"], float) + np.array([dx, 0.0 if p.get("blend") else dy, dz])
                p.pop("_gl", None)
        self.weapon_spots[i] = (x, y, z)
        self.weapon_moved.emit(i, float(x), float(y), float(z))
        self.update()

    def _turn_weapon(self, i, yaw):
        """turn ring: the weapon's parts turn about its spot at once (the window rebuilds them when it ends)"""
        old = self.weapon_turns[i] if i < len(self.weapon_turns) else 0.0
        d = math.radians(yaw - old)
        if not d:
            return
        c, s = math.cos(d), math.sin(d)
        R = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        P = np.array(self.weapon_spots[i], float)
        for p in self.props:
            if p.get("pickup") == i and not p.get("blend"):
                p["pos"] = (np.asarray(p["pos"], float) - P) @ R.T + P
                p.pop("_gl", None)
        while len(self.weapon_turns) <= i:
            self.weapon_turns.append(0.0)
        self.weapon_turns[i] = yaw
        self.weapon_turned.emit(i, float(yaw))
        self.update()

    def _floor_point(self, pt, y):
        o, d = self._ray(pt)
        if abs(d[1]) < 1e-6:
            return None
        t = (y - o[1]) / d[1]
        return o + d * t if t > 0 else None

    # ------------------------------------------------------------- selection
    def set_selection(self, keys, emit=True):
        """keys = the picked models (the last one is the main one)"""
        keys = list(dict.fromkeys(k for k in keys if k is not None))
        if self.scene is not None:
            self.scene.selection = keys
        self.highlight = keys[-1] if keys else None
        if emit:
            self.picked.emit(self.highlight)
        self.update()

    def selection(self):
        if self.scene is not None and self.scene.selection:
            return list(self.scene.selection)
        return [self.highlight] if self.highlight is not None else []

    def select_all(self):
        """every model shown (not hidden, not removed)"""
        if self.scene is None:
            return
        keys = [g for g in dict.fromkeys(self.group_of(p[6]) for p in self.scene.parts)
                if g not in self.hidden and not self.scene.removed(g) and not self.scene.locked(g)]
        self.set_selection(keys)

    def _target(self):
        sel = self.selection()
        if not sel or self.scene is None or self.scene.locked(sel):
            return None                     # a death trap's models stay where its script needs them
        return self.scene.target(sel)

    def _target_y(self):
        sel = self.selection()
        if len(sel) == 1:
            return float(self.scene.pivot(sel[0])[1] + self.scene.edit(sel[0]).t[1])
        g = self.scene.target(sel)
        return float(g.centre[1] + g.t[1])

    def _changed(self, tgt):
        self.scene.touched(tgt)
        for k in self.selection():
            self.edited.emit(k)
        self.update()

    def mousePressEvent(self, e):
        self.setFocus()
        self._last = e.position()
        self._press = e.position()
        self._drag_y = None
        self._dragged = False
        self._giz = None
        if e.button() == QtCore.Qt.LeftButton and not (e.modifiers() & QtCore.Qt.ControlModifier):
            h = self._giz_hit(e.position())
            if h is not None and self.weapon is not None:
                P = self._giz_pivot()[0]
                q = self._floor_point(e.position(), P[1])
                a0 = math.degrees(math.atan2(q[2] - P[2], q[0] - P[0])) if q is not None else 0.0
                yaw = self.weapon_turns[self.weapon] if self.weapon < len(self.weapon_turns) else 0.0
                self._giz = (h, e.position(), list(self.weapon_spots[self.weapon]), yaw, a0)
                self._press = None
                self.update()
                return
            if h is not None:
                ed = self._target()
                P = self._giz_pivot()[0]
                q = self._floor_point(e.position(), P[1])
                a0 = math.degrees(math.atan2(q[2] - P[2], q[0] - P[0])) if q is not None else 0.0
                self._giz = (h, e.position(), list(ed.t), ed.turn, a0)
                self._press = None
                self.update()
                return
        if e.modifiers() & QtCore.Qt.ControlModifier and self.selection() and self.scene:
            self._drag_y = self._target_y()

    def mouseReleaseEvent(self, e):
        if self._giz is not None:
            self._giz = None
            if self.weapon is not None:
                self.weapon_done.emit(self.weapon)
            self.update()
            return
        if self._press is not None and (e.position() - self._press).manhattanLength() < 4 \
                and e.button() == QtCore.Qt.LeftButton and not (e.modifiers() & QtCore.Qt.ShiftModifier):
            g, gt = self._model_t(e.position())
            wi, wt = self._pick_weapon(e.position())
            if wi is not None and wt < gt and not (e.modifiers() & QtCore.Qt.ControlModifier):
                self.set_selection([])
                if self.marker is not None:
                    self.set_marker(None)
                self.set_weapon(wi)
                self._press = None
                return
            self.set_weapon(None)
            mk = self._pick_marker(e.position())
            pos = e.position()
            lc = getattr(self, "_last_click", None)        # (point, model) of the last plain click that picked one
            again = lc is not None and (pos - lc[0]).manhattanLength() < 4 and lc[1] == g and self.selection() == [g]
            self._last_click = None
            # a model under the mouse wins over the see-through collision walls / floors; a trap zone in front of
            # it wins; clicking the same spot again picks the wall / floor / zone there
            take = mk is not None and not (e.modifiers() & QtCore.Qt.ControlModifier) and (
                g is None or (isinstance(mk[1], arena_scene.Trap) and mk[0] < gt - 0.05) or
                (again and self.marker is None))
            if take:
                self.set_selection([])
                self.set_marker(mk[1])
                self._press = None
                return
            if self.marker is not None:
                self.set_marker(None)
            if e.modifiers() & QtCore.Qt.ControlModifier:      # Ctrl + click: add / take out
                sel = self.selection()
                if g is not None:
                    sel = [k for k in sel if k != g] if g in sel else sel + [g]
                self.set_selection(sel)
            else:
                self.set_selection([g] if g is not None else [])
                self._last_click = (pos, g) if g is not None else None
        self._press = None

    def mouseMoveEvent(self, e):
        if self._giz is not None:
            self._giz_drag(e.position(), bool(e.modifiers() & QtCore.Qt.ShiftModifier))
            return
        if self._last is None:
            return
        d = e.position() - self._last
        if (e.buttons() & QtCore.Qt.LeftButton) and self._drag_y is not None and self.selection():
            if self._press is not None and (e.position() - self._press).manhattanLength() < 4:
                return                          # not a drag yet (Ctrl + click picks)
            ed = self._target()
            if ed is None:
                return
            if e.modifiers() & QtCore.Qt.ShiftModifier:
                ed.t[1] -= d.y() * self.dist * 0.003
            else:
                a, b = self._floor_point(self._last, self._drag_y), self._floor_point(e.position(), self._drag_y)
                if a is not None and b is not None and np.linalg.norm(b - a) < 50:
                    ed.t[0] += float(b[0] - a[0])
                    ed.t[2] += float(b[2] - a[2])
            self._last = e.position()
            self._press = None
            self._changed(ed)
            return
        self._last = e.position()
        if e.buttons() & QtCore.Qt.LeftButton:
            self.yaw -= d.x() * 0.4
            self.pitch = max(-89, min(89, self.pitch + d.y() * 0.4))
        elif e.buttons() & (QtCore.Qt.RightButton | QtCore.Qt.MiddleButton):
            eye = self._camera()
            fw = self.target - eye
            fw /= np.linalg.norm(fw)
            rt = np.cross(fw, [0, 1, 0])
            rt /= max(1e-6, np.linalg.norm(rt))
            up = np.cross(rt, fw)
            s = self.dist * 0.002
            self.target += -rt * d.x() * s + up * d.y() * s
        self.update()

    def wheelEvent(self, e):
        m = e.modifiers()
        if self.selection() and self.scene and m & (QtCore.Qt.ControlModifier | QtCore.Qt.ShiftModifier):
            ed = self._target()
            if ed is None:
                return
            up = e.angleDelta().y() > 0
            if m & QtCore.Qt.ControlModifier:
                ed.turn = (ed.turn + (15 if up else -15)) % 360
            else:
                ed.size = max(0.05, round(ed.size * (1.05 if up else 1 / 1.05), 3))
            self._changed(ed)
            return
        self.dist = max(0.5, self.dist * (0.88 if e.angleDelta().y() > 0 else 1.13))
        self.update()

    def keyPressEvent(self, e):
        k = e.key()
        if k == QtCore.Qt.Key_A and e.modifiers() & QtCore.Qt.ControlModifier:
            self.select_all()
            return
        if k == QtCore.Qt.Key_Escape:
            self.set_weapon(None)
            self.set_selection([])
            self.set_marker(None)
            return
        if k in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            if self.marker is not None:
                self.delete_marker()
            elif self.selection():
                self.delete_requested.emit()
            return
        cy, sy = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        step = max(0.25, self.dist * 0.05)
        fwd, right = np.array([-sy, 0, -cy]), np.array([cy, 0, -sy])
        mv = {QtCore.Qt.Key_W: fwd, QtCore.Qt.Key_S: -fwd, QtCore.Qt.Key_A: -right, QtCore.Qt.Key_D: right,
              QtCore.Qt.Key_E: np.array([0, 1.0, 0]), QtCore.Qt.Key_Q: np.array([0, -1.0, 0])}.get(k)
        if mv is None:
            return super().keyPressEvent(e)
        self.target = self.target + mv * step
        self.update()
