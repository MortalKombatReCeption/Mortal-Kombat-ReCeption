"""Small 3D preview of one prop (Props tab): textured, with its own prelighting, on a 0.5 m grid for scale. It turns slowly by itself; left drag = turn / tilt, wheel = zoom, double click = back to the start view."""
import math
import traceback

import numpy as np
from PySide6 import QtCore, QtGui
from PySide6.QtOpenGLWidgets import QOpenGLWidget
import OpenGL
OpenGL.ERROR_ON_COPY = True
OpenGL.STORE_POINTERS = False
from OpenGL import GL      # noqa: E402


class PropPreview(QOpenGLWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        fmt = QtGui.QSurfaceFormat()
        fmt.setDepthBufferSize(24)          # (the default has none: back faces showed through, props looked see-through)
        fmt.setSamples(4)
        self.setFormat(fmt)
        self.parts, self.lo, self.hi = [], np.zeros(3), np.ones(3)
        self.message = "pick a prop"
        self._tex, self._dirty = [], False
        self.yaw, self.pitch, self.zoom = 35.0, 20.0, 1.0
        self.spin = True
        self.fx, self.ticks = {}, 0.0         # the prop's own animation (scroll / spin), played at game speed
        self._last = None
        self.setMinimumSize(220, 200)
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)

    # ------------------------------------------------------------- content
    def show_prop(self, game, key):
        """the prop of catalogue key "<pack>:<model>:<part>" (geometry in its own arena's space)"""
        import arena_props
        self.parts = []
        e = arena_props.entry(key) if key else None
        self.fx = dict((e or {}).get("fx") or {})
        if not key or not game:
            self.message = "pick a prop"
        else:
            try:
                parts, lo, hi = arena_props.stock_geometry(game, key)
                c = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
                self.parts = [dict(p, pos=np.asarray(p["pos"], float) - c) for p in parts]
                self.lo, self.hi = np.asarray(lo, float) - c, np.asarray(hi, float) - c
                self.message = ""
            except Exception as e:          # noqa: BLE001
                traceback.print_exc()
                self.message = "can't show it: %s" % e
        self.yaw, self.pitch, self.zoom = 35.0, 20.0, 1.0
        self._dirty = True
        self.update()

    def _tick(self):
        if not (self.parts and self.isVisible()):
            return
        self.ticks += 2.0                   # 33 ms = 2 game ticks
        if self.spin:
            self.yaw = (self.yaw + 0.6) % 360
        if self.spin or self.fx.get("scroll") or self.fx.get("spin"):
            self.update()

    # ------------------------------------------------------------- mouse
    def mousePressEvent(self, e):
        self._last = e.position()
        self.spin = False

    def mouseMoveEvent(self, e):
        if self._last is None:
            return
        d = e.position() - self._last
        self._last = e.position()
        self.yaw = (self.yaw - d.x() * 0.6) % 360
        self.pitch = max(-80.0, min(85.0, self.pitch + d.y() * 0.4))
        self.update()

    def mouseReleaseEvent(self, e):
        self._last = None

    def mouseDoubleClickEvent(self, e):
        self.yaw, self.pitch, self.zoom, self.spin = 35.0, 20.0, 1.0, True
        self.update()

    def wheelEvent(self, e):
        self.zoom = max(0.2, min(5.0, self.zoom * (0.9 if e.angleDelta().y() > 0 else 1.1)))
        self.update()

    # ------------------------------------------------------------- drawing
    def initializeGL(self):
        GL.glClearColor(0.16, 0.17, 0.19, 1.0)

    def _upload(self):
        if self._tex:
            GL.glDeleteTextures(np.array(self._tex, np.uint32))
        self._tex = []
        for p in self.parts:
            img = p["image"].convert("RGBA")
            w, h = img.size
            t = int(GL.glGenTextures(1))
            GL.glBindTexture(GL.GL_TEXTURE_2D, t)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_REPEAT)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_REPEAT)
            GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, w, h, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE,
                            np.frombuffer(img.tobytes(), np.uint8))
            self._tex.append(t)
        self._dirty = False

    def paintGL(self):
        try:
            self._paint()
        except Exception:
            traceback.print_exc()

    def _paint(self):
        if self._dirty:
            self._upload()
        w, h = max(1, self.width()), max(1, self.height())
        dpr = self.devicePixelRatioF()
        GL.glViewport(0, 0, int(w * dpr), int(h * dpr))
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        size = float(max(self.hi - self.lo)) if self.parts else 2.0
        size = max(size, 0.5)
        dist = size * 1.9 * self.zoom
        mid = np.array([0.0, (self.hi[1] if self.parts else 1.0) * 0.45, 0.0])
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadIdentity()
        f, near, far = 1.0 / math.tan(math.radians(20)), dist * 0.02, dist * 20
        a = w / h
        GL.glLoadMatrixf(np.array([[f / a, 0, 0, 0], [0, f, 0, 0], [0, 0, (far + near) / (near - far), -1],
                                   [0, 0, 2 * far * near / (near - far), 0]], np.float32))
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()
        GL.glTranslatef(0, 0, -dist)
        GL.glRotatef(self.pitch, 1, 0, 0)
        GL.glRotatef(self.yaw, 0, 1, 0)
        GL.glTranslatef(*(-mid))
        GL.glEnable(GL.GL_DEPTH_TEST)
        self._grid(size)
        sp = self.fx.get("spin")
        if sp:                              # spins about its middle (radians per tick about x, y, z)
            c = (self.lo + self.hi) / 2
            GL.glTranslatef(*c)
            for k, ax in enumerate(((1, 0, 0), (0, 1, 0), (0, 0, 1))):
                if sp[k]:
                    GL.glRotatef(math.degrees(sp[k] * self.ticks) % 360, *ax)
            GL.glTranslatef(*(-c))
        sc = self.fx.get("scroll")
        GL.glMatrixMode(GL.GL_TEXTURE)
        GL.glLoadIdentity()
        if sc:
            GL.glTranslatef((sc[0] * self.ticks) % 1.0, (sc[1] * self.ticks) % 1.0, 0)
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glDepthMask(GL.GL_TRUE)
        GL.glDepthFunc(GL.GL_LEQUAL)
        GL.glDisable(GL.GL_BLEND)
        GL.glAlphaFunc(GL.GL_GREATER, 0.3)
        GL.glDisable(GL.GL_CULL_FACE)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        for k, p in enumerate(self.parts):
            if "_gl" not in p:
                p["_gl"] = (np.ascontiguousarray(p["pos"], np.float32), np.ascontiguousarray(p["col"], np.float32),
                            np.ascontiguousarray(p["uv"], np.float32),
                            np.ascontiguousarray(np.asarray(p["tris"]).reshape(-1), np.uint32))
            pos, col, uv, idx = p["_gl"]
            # only cut-out textures (leaves, grates) drop their clear texels; for the rest the alpha is a gloss mask
            if p.get("blend"):
                GL.glEnable(GL.GL_ALPHA_TEST)
            else:
                GL.glDisable(GL.GL_ALPHA_TEST)
            if k < len(self._tex):
                GL.glEnable(GL.GL_TEXTURE_2D)
                GL.glBindTexture(GL.GL_TEXTURE_2D, self._tex[k])
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, pos)
            GL.glColorPointer(4, GL.GL_FLOAT, 0, col)
            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uv)
            GL.glDrawElements(GL.GL_TRIANGLES, len(idx), GL.GL_UNSIGNED_INT, idx)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glDisable(GL.GL_ALPHA_TEST)
        GL.glMatrixMode(GL.GL_TEXTURE)
        GL.glLoadIdentity()
        GL.glMatrixMode(GL.GL_MODELVIEW)
        self._text()

    def _grid(self, size):
        """floor grid, 0.5 m squares"""
        n = int(math.ceil(size * 0.9 / 0.5)) + 1
        e = n * 0.5
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glLineWidth(1.0)
        GL.glBegin(GL.GL_LINES)
        for i in range(-n, n + 1):
            c = 0.42 if i == 0 else 0.28
            GL.glColor3f(c, c, c + 0.03)
            GL.glVertex3f(i * 0.5, 0, -e)
            GL.glVertex3f(i * 0.5, 0, e)
            GL.glVertex3f(-e, 0, i * 0.5)
            GL.glVertex3f(e, 0, i * 0.5)
        GL.glEnd()

    def _text(self):
        if not self.message:
            return
        p = QtGui.QPainter(self)
        p.setPen(QtGui.QColor(200, 200, 200))
        p.drawText(self.rect(), QtCore.Qt.AlignCenter, self.message)
        p.end()
