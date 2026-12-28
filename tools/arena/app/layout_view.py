"""Top-down editor for an arena's collision, trap zones and start points (seen from above: right = +x, down = +z).

Tools: Select (click: pick a marker or a model of the arena, Ctrl + click: add / take out a model, Ctrl + A: all
models, Esc: none; drag: move, Delete: remove; the square handle at a corner resizes, the round handle turns (several
models: all together about their common middle); trap zones only resize, the game's trap boxes don't turn), Wall (click points, double-click or Enter ends the wall),
Ring wall (click the centre, drag the radius), Floor (drag a rectangle), Trap (drag a rectangle; kind from the panel),
Start P1 / P2 (click). Mouse wheel = zoom, right / middle drag = move the view.
The map under it is drawn from the arena's own triangles below 6 m, so roofs and skies don't hide the floor."""
import math

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

import arena_scene

TOOLS = ("select", "wall", "ring", "floor", "trap", "spawn1", "spawn2")


def _seg_dist(p, a, b):
    ab = b - a
    t = 0.0 if not ab.any() else max(0.0, min(1.0, float(np.dot(p - a, ab) / np.dot(ab, ab))))
    return float(np.linalg.norm(p - (a + t * ab)))


GIZ_ARROW = 52      # move arrows, pixels
GIZ_RING = 70       # turn ring radius, pixels


class LayoutView(QtWidgets.QWidget):
    changed = QtCore.Signal()
    selected = QtCore.Signal(object)       # Volume / Trap / ("spawn", k) / ("model", group key) / None
    model_edited = QtCore.Signal(object)   # group key
    models_picked = QtCore.Signal()        # SceneData.selection changed here
    tool_done = QtCore.Signal()            # a shape was drawn: back to Select / move, so the next click edits it
    pickup_moved = QtCore.Signal(int)      # a pick-up weapon dragged on the map (its x / z in .pickups changed)
    pickup_done = QtCore.Signal(int)       # its drag ended

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sd = None
        self.tool = "select"
        self.trap_kind = "hazard"
        self.pickups = []               # project "pickups": drawn, edited on the Pick-up weapons tab
        self.prefab_zones = []          # [(trap name, slot, cx, cy, cz, width, depth, angle, radius, kind)]: drawn, not edited
        self.wall_height = (-3.0, 10.0)
        self.scale, self.center = 14.0, np.array([0.0, 0.0])
        self.sel = None
        self._map = None
        self._drag = None
        self._path = []
        self._rubber = None
        self._mouse = None
        self._map_stale = False
        self._tri2d = None
        self._cycle = None              # (press point, things under it): a second click there picks the next one
        self._moved = False
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setMinimumSize(420, 360)

    # ------------------------------------------------------------- data
    def set_scene(self, sd):
        self.sd = sd
        self.sel = None
        self._map = self._make_map(sd) if sd else None
        self.update()

    def _make_map(self, sd, ppm=10.0, half=45.0):
        """(QImage, metres per pixel, origin): the arena's low triangles from above, highest on top"""
        size = int(2 * half * ppm)
        img = QtGui.QImage(size, size, QtGui.QImage.Format_RGB32)
        img.fill(QtGui.QColor(28, 28, 32))
        tris = []
        pick = []
        for key, pos, uv, col, idx, alpha, _nm in sd.parts:
            g = sd.group_of.get(_nm, _nm)
            if sd.removed(g):
                continue
            M = sd.matrix(g)
            if M is not None:
                pos = pos @ M[:3, :3].T.astype(np.float32) + M[:3, 3].astype(np.float32)
            t = idx.reshape(-1, 3)
            P = pos[t]                              # (n, 3, 3)
            ok = (P[:, :, 1].max(1) < 6.0) & (np.abs(P[:, :, 0]).max(1) < half) & (np.abs(P[:, :, 2]).max(1) < half)
            if not ok.any():
                continue
            img_ = sd.images.get(key)
            base = np.array(img_.resize((1, 1)).getpixel((0, 0))[:3], float) if img_ is not None else np.array([150.0] * 3)
            c = col[t][ok].mean(1)[:, :3] * base
            tris.append((P[ok], c))
            pick.append((P[ok][:, :, [0, 2]], P[ok][:, :, 1].max(1), g))
        self._tri2d = None
        if pick:
            self._tri2d = (np.concatenate([a for a, _t, _g in pick]), np.concatenate([t for _a, t, _g in pick]),
                           sum([[g] * len(a) for a, _t, g in pick], []))
        if not tris:
            return img, ppm, half
        P = np.concatenate([t[0] for t in tris])
        C = np.concatenate([t[1] for t in tris])
        top = P[:, :, 1].max(1)
        order = np.argsort(top)
        lo, hi = top.min(), max(top.max(), top.min() + 0.01)
        p = QtGui.QPainter(img)
        p.setPen(QtCore.Qt.NoPen)
        p.setRenderHint(QtGui.QPainter.Antialiasing, False)
        for k in order:
            shade = 0.55 + 0.45 * (top[k] - lo) / (hi - lo)
            r, g, b = (np.clip(C[k] * shade, 0, 255)).astype(int)
            p.setBrush(QtGui.QColor(int(r), int(g), int(b)))
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF((x + half) * ppm, (z + half) * ppm) for x, _y, z in P[k]]))
        p.end()
        return img, ppm, half

    # ------------------------------------------------------------- coordinates
    def to_screen(self, x, z):
        return QtCore.QPointF(self.width() / 2 + (x - self.center[0]) * self.scale,
                              self.height() / 2 + (z - self.center[1]) * self.scale)

    def to_world(self, pt):
        return np.array([(pt.x() - self.width() / 2) / self.scale + self.center[0],
                         (pt.y() - self.height() / 2) / self.scale + self.center[1]])

    @staticmethod
    def snap(w, step=0.25):
        return np.round(w / step) * step

    # ------------------------------------------------------------- painting
    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor(20, 20, 24))
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        if self._map_stale and self.sd and not self._drag:
            self._map_stale = False
            self._map = self._make_map(self.sd)
        if self._map:
            img, ppm, half = self._map
            tl = self.to_screen(-half, -half)
            br = self.to_screen(half, half)
            p.drawImage(QtCore.QRectF(tl, br), img)
        # metre grid
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 25), 1))
        for k in range(-40, 41, 2):
            p.drawLine(self.to_screen(k, -40), self.to_screen(k, 40))
            p.drawLine(self.to_screen(-40, k), self.to_screen(40, k))
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 70), 1))
        p.drawLine(self.to_screen(-40, 0), self.to_screen(40, 0))
        p.drawLine(self.to_screen(0, -40), self.to_screen(0, 40))
        if not self.sd:
            p.drawText(self.rect(), QtCore.Qt.AlignCenter, "Pick or make an arena project on the left.")
            return
        for v in self.sd.volumes:
            c = arena_scene.COL_COLOURS.get(v.id, arena_scene.OTHER_COLOUR)
            col = QtGui.QColor.fromRgbF(c[0], c[1], c[2], 1.0)
            sel = v is self.sel
            for q in v.quads:
                ys = [pt[1] for pt in q]
                flat = max(ys) - min(ys) < 0.3
                poly = QtGui.QPolygonF([self.to_screen(pt[0], pt[2]) for pt in q])
                if flat:
                    fill = QtGui.QColor(col)
                    fill.setAlpha(90 if sel else 45)
                    p.setBrush(fill)
                    p.setPen(QtGui.QPen(col, 2 if sel else 1, QtCore.Qt.DashLine))
                    p.drawPolygon(poly)
                else:
                    p.setBrush(QtCore.Qt.NoBrush)
                    p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255) if sel else col, 4 if sel else 2.5))
                    p.drawPolyline(poly)
        for t in self.sd.traps:
            x0, z0, x1, z1, _y0, _y1 = t.box()
            col = QtGui.QColor(255, 140, 0) if t.kind != "wall" else QtGui.QColor(180, 100, 255)
            fill = QtGui.QColor(col)
            fill.setAlpha(110 if t is self.sel else 60)
            p.setBrush(fill)
            p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255) if t is self.sel else col, 2))
            r = QtCore.QRectF(self.to_screen(x0, z0), self.to_screen(x1, z1))
            p.drawRect(r)
            p.drawText(r.adjusted(3, 2, 0, 0), QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop,
                       {"edge": "fall-off edge", "hazard": "hazard", "wall": "breakable wall"}.get(t.kind, t.kind))
        for zt in self.prefab_zones:
            name, _slot, cx, cy, cz, w, d, ang, rad = zt[:9]
            kind = zt[9] if len(zt) > 9 else ("circle" if rad else "box")
            col = QtGui.QColor(255, 60, 60)
            fill = QtGui.QColor(col)
            fill.setAlpha(50)
            p.setBrush(fill)
            p.setPen(QtGui.QPen(col, 2, QtCore.Qt.DotLine))
            if kind == "ring_out":          # safe inside: shade a band outside the circle, label the edge
                c0 = self.to_screen(cx, cz)
                rr = rad * self.scale
                band = QtGui.QPainterPath()
                band.addEllipse(c0, rr + 40, rr + 40)
                band.addEllipse(c0, rr, rr)
                p.drawPath(band)
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawEllipse(c0, rr, rr)
                at = c0 + QtCore.QPointF(-90, -rr + 14)       # just inside the ring (outside is often off the view)
                name = "%s: safe inside %.1f m, sets off outside" % (name, rad)
            elif rad:
                c0 = self.to_screen(cx, cz)
                rr = rad * self.scale
                p.drawEllipse(c0, rr, rr)
                at = c0
            else:
                ca, sa = math.cos(ang), math.sin(ang)
                pts = [(cx + ca * u - sa * v, cz + sa * u + ca * v) for u, v in
                       ((-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2))]
                p.drawPolygon(QtGui.QPolygonF([self.to_screen(x, z) for x, z in pts]))
                at = self.to_screen(cx, cz)
            p.setPen(QtGui.QColor(255, 200, 200))
            p.drawText(at + QtCore.QPointF(4, 4), "%s%s" % (name, "" if abs(cy) < 1 else " (y %.1f)" % cy))
        for i, pu in enumerate(self.pickups):
            s = self.to_screen(float(pu.get("x", 0)), float(pu.get("z", 0)))
            p.setBrush(QtGui.QColor(230, 200, 60))
            p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255) if self.sel == ("pickup", i) else QtGui.QColor(0, 0, 0),
                                2.5 if self.sel == ("pickup", i) else 1.5))
            p.drawPolygon(QtGui.QPolygonF([s + QtCore.QPointF(0, -7), s + QtCore.QPointF(7, 0), s + QtCore.QPointF(0, 7),
                                           s + QtCore.QPointF(-7, 0)]))
            p.setPen(QtGui.QColor(255, 235, 150))
            p.drawText(s + QtCore.QPointF(9, 4), "%s (weapon)" % pu.get("name", ""))
        for k, (x, _y, z) in self.sd.spawns.items():
            c = QtGui.QColor(60, 255, 90) if k == 1 else QtGui.QColor(60, 200, 255)
            s = self.to_screen(x, z)
            p.setBrush(c)
            p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255) if self.sel == ("spawn", k) else QtGui.QColor(0, 0, 0), 2))
            p.drawEllipse(s, 7, 7)
            p.setPen(QtGui.QColor(255, 255, 255))
            p.drawText(s + QtCore.QPointF(9, 4), "P%d" % k)
        if self.sd.selection and len(self.sd.selection) > 1:
            p.setBrush(QtCore.Qt.NoBrush)
            p.setPen(QtGui.QPen(QtGui.QColor(255, 220, 60), 1.5, QtCore.Qt.DashLine))
            for k in self.sd.selection:
                c = self.sd.corners(k)
                if len(c) == 8:
                    p.drawPolygon(QtGui.QPolygonF([self.to_screen(c[i][0], c[i][2]) for i in (0, 1, 5, 4)]))
        hb = self.handles()
        if hb:
            corners, piv, can_turn = hb
            if isinstance(self.sel, tuple) and self.sel[0] == "model":
                p.setBrush(QtCore.Qt.NoBrush)
                p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255), 2, QtCore.Qt.DashLine))
                p.drawPolygon(QtGui.QPolygonF([self.to_screen(*c) for c in corners]))
                n = len(self.sd.selection)
                p.drawText(self.to_screen(*corners[0]) + QtCore.QPointF(4, -6),
                           "%d models" % n if n > 1 else self.sel[1])
            p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0), 1))
            p.setBrush(QtGui.QColor(255, 255, 255))
            p.drawRect(QtCore.QRectF(self.to_screen(*corners[2]) - QtCore.QPointF(5, 5), QtCore.QSizeF(10, 10)))
        for v in self._vertices():                      # points of the picked wall / floor: drag to reshape
            p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0), 1))
            p.setBrush(QtGui.QColor(80, 230, 255))
            p.drawRect(QtCore.QRectF(self.to_screen(*v) - QtCore.QPointF(4, 4), QtCore.QSizeF(8, 8)))
        gz = self.gizmo()
        if gz:
            P = self.to_screen(*gz[0])
            if gz[1]:
                p.setBrush(QtCore.Qt.NoBrush)
                p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 150), 6))
                p.drawEllipse(P, GIZ_RING, GIZ_RING)
                p.setPen(QtGui.QPen(QtGui.QColor(255, 220, 60), 3))
                p.drawEllipse(P, GIZ_RING, GIZ_RING)
            for d, col in (((1, 0), QtGui.QColor(255, 70, 70)), ((0, 1), QtGui.QColor(80, 140, 255))):
                tip = P + QtCore.QPointF(d[0] * GIZ_ARROW, d[1] * GIZ_ARROW)
                p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 150), 7))
                p.drawLine(P, tip)
                p.setPen(QtGui.QPen(col, 4))
                p.drawLine(P, tip)
                n = QtCore.QPointF(-d[1], d[0])
                back = tip - QtCore.QPointF(d[0] * 12, d[1] * 12)
                p.setBrush(col)
                p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0), 1))
                p.drawPolygon(QtGui.QPolygonF([tip + QtCore.QPointF(d[0] * 4, d[1] * 4), back + n * 7, back - n * 7]))
            p.setBrush(QtGui.QColor(240, 240, 240))
            p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0), 1))
            p.drawRect(QtCore.QRectF(P - QtCore.QPointF(6, 6), QtCore.QSizeF(12, 12)))
        # drawing in progress
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 0), 2, QtCore.Qt.DashLine))
        p.setBrush(QtCore.Qt.NoBrush)
        if self._path:
            pts = [self.to_screen(*w) for w in self._path]
            if self._mouse is not None:
                pts.append(self.to_screen(*self.snap(self.to_world(self._mouse))))
            p.drawPolyline(QtGui.QPolygonF(pts))
        if self._rubber:
            a, b = self._rubber
            if self.tool == "ring":
                r = float(np.linalg.norm(b - a))
                p.drawEllipse(self.to_screen(*a), r * self.scale, r * self.scale)
                p.drawText(self.to_screen(*b) + QtCore.QPointF(8, -8), "radius %.2f m" % r)
            else:
                p.drawRect(QtCore.QRectF(self.to_screen(*a), self.to_screen(*b)))
        if self._mouse is not None:
            w = self.to_world(self._mouse)
            p.setPen(QtGui.QColor(220, 220, 220))
            p.drawText(8, self.height() - 8, "x %.2f   z %.2f" % (w[0], w[1]))

    # ------------------------------------------------------------- picking
    def pick(self, w):
        hits = self.pick_all(w)
        return hits[0] if hits else None

    def pick_all(self, w):
        """everything under a map point, the most likely first: start points, trap zones, walls (nearest edge
        first), floor areas, the top model"""
        out = []
        tol = 8.0 / self.scale
        for i, pu in enumerate(self.pickups):
            if math.hypot(w[0] - float(pu.get("x", 0)), w[1] - float(pu.get("z", 0))) < tol * 1.5:
                out.append(("pickup", i))
        for k, (x, _y, z) in self.sd.spawns.items():
            if math.hypot(w[0] - x, w[1] - z) < tol * 1.5:
                out.append(("spawn", k))
        for t in reversed(self.sd.traps):
            x0, z0, x1, z1, _a, _b = t.box()
            if x0 <= w[0] <= x1 and z0 <= w[1] <= z1:
                out.append(t)
        walls = []
        for v in self.sd.volumes:
            bd = tol
            for q in v.quads:
                pts = [np.array([pt[0], pt[2]]) for pt in q]
                ys = [pt[1] for pt in q]
                if max(ys) - min(ys) < 0.3:
                    continue
                for a, b in zip(pts, pts[1:] + pts[:1]):
                    bd = min(bd, _seg_dist(w, a, b))
            if bd < tol:
                walls.append((bd, v.order, v))
        out += [v for _d, _o, v in sorted(walls, key=lambda x: (x[0], x[1]))]
        for v in self.sd.volumes:        # floors: inside a quad
            if v in out:
                continue
            for q in v.quads:
                ys = [pt[1] for pt in q]
                if max(ys) - min(ys) >= 0.3:
                    continue
                poly = QtGui.QPolygonF([QtCore.QPointF(pt[0], pt[2]) for pt in q])
                if poly.containsPoint(QtCore.QPointF(*w), QtCore.Qt.OddEvenFill):
                    out.append(v)
                    break
        for zt in self.prefab_zones:   # a death trap's zones (red)
            name, _slot, cx, cy, cz, zw, zd, ang, rad = zt[:9]
            if len(zt) > 9 and zt[9] == "ring_out":   # pick on the circle's edge only (the inside is the arena)
                inside = abs(math.hypot(w[0] - cx, w[1] - cz) - rad) <= 12 / self.scale
            elif rad:
                inside = math.hypot(w[0] - cx, w[1] - cz) <= rad
            else:
                ca, sa = math.cos(-ang), math.sin(-ang)
                u = ca * (w[0] - cx) - sa * (w[1] - cz)
                vv = sa * (w[0] - cx) + ca * (w[1] - cz)
                inside = abs(u) <= zw / 2 and abs(vv) <= zd / 2
            if inside and ("prefab", name) not in out:
                out.append(("prefab", name))
        m = self._pick_model(w)
        if m:
            out.append(m)
        return out

    def _pick_model(self, w):
        if self._tri2d is not None:     # a model of the arena: the highest triangle under the point
            A, top, gs = self._tri2d
            a, b, c = A[:, 0], A[:, 1], A[:, 2]

            def cr(u, v, q):
                return (v[:, 0] - u[:, 0]) * (q[1] - u[:, 1]) - (v[:, 1] - u[:, 1]) * (q[0] - u[:, 0])
            d1, d2, d3 = cr(a, b, w), cr(b, c, w), cr(c, a, w)
            inside = ~(((d1 < 0) | (d2 < 0) | (d3 < 0)) & ((d1 > 0) | (d2 > 0) | (d3 > 0)))
            if inside.any():
                k = np.flatnonzero(inside)[np.argmax(top[inside])]
                return ("model", gs[k])
        return None

    # ------------------------------------------------------------- handles
    def handles(self):
        """(4 corners in xz [x0z0, x1z0, x1z1, x0z1], pivot, can turn) of the selection, or None"""
        s, sd = self.sel, self.sd
        if s is None or sd is None:
            return None
        if isinstance(s, tuple) and s[0] == "model" and sd.locked(list(sd.selection) or [s[1]]):
            return None                     # a death trap's models stay where its script needs them
        if isinstance(s, tuple) and s[0] == "model" and len(sd.selection) > 1:
            g = sd.target()
            a = np.concatenate([sd.corners(k) for k in g.keys])
            x0, z0, x1, z1 = a[:, 0].min(), a[:, 2].min(), a[:, 0].max(), a[:, 2].max()
            c = np.array([[x0, z0], [x1, z0], [x1, z1], [x0, z1]], float)
            return c, np.array([g.centre[0] + g.t[0], g.centre[2] + g.t[2]]), True
        if isinstance(s, tuple) and s[0] == "model":
            x0, z0, x1, z1 = sd.footprint(s[1])
            M = sd.matrix(s[1])
            c = np.array([[x0, z0], [x1, z0], [x1, z1], [x0, z1]], float)
            if M is not None:
                y = sd.pivot(s[1])[1]
                c = np.array([(M @ [x, y, z, 1])[[0, 2]] for x, z in c])
            piv = sd.pivot(s[1]) + np.array(sd.edit(s[1]).t)
            return c, np.array([piv[0], piv[2]]), True
        if isinstance(s, arena_scene.Volume) and s.quads:
            a = np.array([(pt[0], pt[2]) for q in s.quads for pt in q])
            lo, hi = a.min(0), a.max(0)
            return np.array([lo, [hi[0], lo[1]], hi, [lo[0], hi[1]]]), (lo + hi) / 2, True
        if isinstance(s, arena_scene.Trap):
            x0, z0, x1, z1, _a, _b = s.box()
            return np.array([[x0, z0], [x1, z0], [x1, z1], [x0, z1]]), np.array([(x0 + x1) / 2, (z0 + z1) / 2]), False
        return None

    def gizmo(self):
        """(pivot in xz, can turn) of what is picked: move arrows (x red, z blue), centre square = free move,
        yellow ring = turn"""
        s, sd = self.sel, self.sd
        if s is None or sd is None:
            return None
        if isinstance(s, tuple) and s[0] == "spawn":
            if s[1] not in sd.spawns:
                return None
            x, _y, z = sd.spawns[s[1]]
            return np.array([x, z]), False
        if isinstance(s, tuple) and s[0] == "pickup":
            if s[1] >= len(self.pickups):
                return None
            pu = self.pickups[s[1]]
            return np.array([float(pu.get("x", 0)), float(pu.get("z", 0))]), False
        hb = self.handles()
        return (hb[1], hb[2]) if hb else None

    def _vertices(self):
        """the corner points of the picked wall / ring wall / floor area (seen from above)"""
        s = self.sel
        if not isinstance(s, arena_scene.Volume):
            return []
        seen = {}
        for q in s.quads:
            for x, _y, z in q:
                seen.setdefault((round(x, 3), round(z, 3)), np.array([x, z]))
        return list(seen.values()) if len(seen) <= 96 else []

    def _drag_vertex(self, old, new, quads):
        """move a corner point of a volume; a one-piece rectangular floor stays a rectangle"""
        ox, oz = old
        nx, nz = float(new[0]), float(new[1])
        rect = len(quads) == 1 and len({round(p[0], 3) for p in quads[0]}) == 2 \
            and len({round(p[2], 3) for p in quads[0]}) == 2
        out = []
        for q in quads:
            nq = []
            for x, y, z in q:
                if rect:
                    nq.append((nx if abs(x - ox) < 1e-3 else x, y, nz if abs(z - oz) < 1e-3 else z))
                elif abs(x - ox) < 1e-3 and abs(z - oz) < 1e-3:
                    nq.append((nx, y, nz))
                else:
                    nq.append((x, y, z))
            out.append(nq)
        return out

    def _turn_handle(self, corners):
        a, b = self.to_screen(*corners[0]), self.to_screen(*corners[1])
        m = (a + b) / 2
        c = self.to_screen(*corners.mean(0))
        d = m - c
        n = math.hypot(d.x(), d.y()) or 1.0
        return m + d * (28.0 / n)

    def _hit_handle(self, pt):
        for k, v in enumerate(self._vertices()):
            q = self.to_screen(*v)
            if abs(pt.x() - q.x()) <= 6 and abs(pt.y() - q.y()) <= 6:
                return ("vertex", k)
        gz = self.gizmo()
        if gz:
            P = self.to_screen(*gz[0])
            if abs(pt.x() - P.x()) <= 7 and abs(pt.y() - P.y()) <= 7:
                return "movefree"
            a = np.array([pt.x(), pt.y()])
            c = np.array([P.x(), P.y()])
            if _seg_dist(a, c, c + [GIZ_ARROW, 0]) <= 7:
                return "movex"
            if _seg_dist(a, c, c + [0, GIZ_ARROW]) <= 7:
                return "movez"
        hb = self.handles()
        if hb:
            corners, piv, can_turn = hb
            q = self.to_screen(*corners[2])
            if abs(pt.x() - q.x()) <= 7 and abs(pt.y() - q.y()) <= 7:
                return "resize"
        if gz and gz[1]:
            P = self.to_screen(*gz[0])
            if abs(math.hypot(pt.x() - P.x(), pt.y() - P.y()) - GIZ_RING) <= 7:
                return "turn"
        return None

    # ------------------------------------------------------------- mouse
    def mousePressEvent(self, e):
        self.setFocus()
        if e.button() in (QtCore.Qt.RightButton, QtCore.Qt.MiddleButton):
            self._drag = ("pan", e.position())
            return
        if e.button() != QtCore.Qt.LeftButton or not self.sd:
            return
        w = self.to_world(e.position())
        sw = self.snap(w)
        if self.tool != "select" and self.sel is not None and not self._path and self._hit_handle(e.position()):
            self.set_tool("select")
            self.tool_done.emit()
        if self.tool == "select":
            h = self._hit_handle(e.position())
            self._moved = False
            if isinstance(h, tuple):                      # a corner point of a wall / floor
                self._drag = ("vertex", self._vertices()[h[1]].copy(), [list(q) for q in self.sel.quads])
                return
            if h in ("movefree", "movex", "movez"):
                self._drag = ("move", w, h)
                return
            if h:
                corners, piv, _t = self.handles()
                s = self.sel
                snap = None
                if isinstance(s, tuple):
                    ed = self.sd.target() if s[0] == "model" and self.sd.selection else self.sd.edit(s[1])
                    snap = (ed.size, ed.turn)
                elif isinstance(s, arena_scene.Volume):
                    snap = [list(q) for q in s.quads]
                self._drag = (h, w, piv, snap)
                return
            hits = self.pick_all(w)
            obj = hits[0] if hits else None
            if self.sel is not None and self.sel in hits:      # keep the picked one (drag it); a click cycles
                obj = self.sel
                self._cycle = (e.position(), hits)
            else:
                self._cycle = None
            sd = self.sd
            if isinstance(obj, tuple) and obj[0] == "model":
                k = obj[1]
                if e.modifiers() & QtCore.Qt.ControlModifier:      # Ctrl + click: add / take out
                    sel = [x for x in sd.selection if x != k] if k in sd.selection else list(sd.selection) + [k]
                    sd.selection = sel
                    self.sel = ("model", sel[-1]) if sel else None
                    self.models_picked.emit()
                    self.selected.emit(self.sel)
                    self.update()
                    return
                if k in sd.selection:                               # keep the group: dragging moves all of them
                    sd.selection = [x for x in sd.selection if x != k] + [k]
                else:
                    sd.selection = [k]
                self.models_picked.emit()
            elif sd.selection:
                sd.selection = []
                self.models_picked.emit()
            self.sel = obj
            self.selected.emit(self.sel)
            if self.sel is not None:
                self._drag = ("move", w, "movefree")
        elif self.tool == "wall":
            self._path.append(sw)
        elif self.tool in ("ring", "floor", "trap"):
            self._rubber = [sw, sw]
        elif self.tool in ("spawn1", "spawn2"):
            k = 1 if self.tool == "spawn1" else 2
            self.sd.spawns[k] = (float(sw[0]), 0.0, float(sw[1]))
            other = 3 - k
            if other not in self.sd.spawns:
                self.sd.spawns[other] = (float(-sw[0]), 0.0, float(sw[1]))
            self.sel = ("spawn", k)
            self.selected.emit(self.sel)
            self.changed.emit()
            self.set_tool("select")
            self.tool_done.emit()
        self.update()

    def mouseMoveEvent(self, e):
        self._mouse = e.position()
        if self._drag and self._drag[0] == "pan":
            d = e.position() - self._drag[1]
            self.center -= np.array([d.x(), d.y()]) / self.scale
            self._drag = ("pan", e.position())
        elif self._drag and self._drag[0] == "move":
            w = self.to_world(e.position())
            d = self.snap(w - self._drag[1])
            if self._drag[2] == "movex":
                d[1] = 0.0
            elif self._drag[2] == "movez":
                d[0] = 0.0
            if d.any():
                self._moved = True
                self._move(self.sel, d)
                self._drag = ("move", self._drag[1] + d, self._drag[2])
                if not (isinstance(self.sel, tuple) and self.sel[0] == "pickup"):   # saved with the project data
                    self.changed.emit()
                self.selected.emit(self.sel)
        elif self._drag and self._drag[0] == "vertex":
            nw = self.snap(self.to_world(e.position()))
            self.sel.quads = self._drag_vertex(self._drag[1], nw, self._drag[2])
            self._moved = True
            self.changed.emit()
        elif self._drag and self._drag[0] in ("resize", "turn"):
            self._handle_drag(self.to_world(e.position()), e.modifiers())
        elif self._rubber:
            self._rubber[1] = self.snap(self.to_world(e.position()))
        self.update()

    def _handle_drag(self, w, mods):
        kind, start, piv, snap = self._drag
        s = self.sel
        if kind == "resize":
            if isinstance(s, arena_scene.Trap):
                x, z = self.snap(w)
                if x > min(s.x0, s.x1) + 0.25:
                    s.x0, s.x1 = min(s.x0, s.x1), float(x)
                if z > min(s.z0, s.z1) + 0.25:
                    s.z0, s.z1 = min(s.z0, s.z1), float(z)
                self.changed.emit()
                self.selected.emit(s)
                return
            d0 = np.linalg.norm(start - piv)
            f = max(0.05, float(np.linalg.norm(w - piv) / d0)) if d0 > 1e-6 else 1.0
            f = round(f, 2)
            if isinstance(s, tuple):
                tgt = self.sd.target() if self.sd.selection else self.sd.edit(s[1])
                tgt.size = round(max(0.05, snap[0] * f), 3)
                self._models_changed(tgt)
            elif isinstance(s, arena_scene.Volume):
                s.quads = [[(piv[0] + (x - piv[0]) * f, y, piv[1] + (z - piv[1]) * f) for x, y, z in q] for q in snap]
                self.changed.emit()
            return
        a0 = math.atan2(start[1] - piv[1], start[0] - piv[0])
        a1 = math.atan2(w[1] - piv[1], w[0] - piv[0])
        deg = math.degrees(a1 - a0)
        step = 1 if mods & QtCore.Qt.ShiftModifier else 5
        deg = round(deg / step) * step
        if isinstance(s, tuple):
            tgt = self.sd.target() if self.sd.selection else self.sd.edit(s[1])
            tgt.turn = (snap[1] - deg) % 360
            self._models_changed(tgt)
        elif isinstance(s, arena_scene.Volume):
            c, si = math.cos(math.radians(deg)), math.sin(math.radians(deg))
            s.quads = [[(piv[0] + (x - piv[0]) * c - (z - piv[1]) * si, y, piv[1] + (x - piv[0]) * si + (z - piv[1]) * c)
                        for x, y, z in q] for q in snap]
            self.changed.emit()

    def mouseReleaseEvent(self, e):
        if self._drag and self._drag[0] == "move" and self._moved and isinstance(self.sel, tuple) \
                and self.sel[0] == "pickup":
            self.pickup_done.emit(self.sel[1])
        if self._drag and self._drag[0] in ("resize", "turn", "move") and isinstance(self.sel, tuple) \
                and self.sel[0] == "model":
            self._map_stale = True
        if self._cycle and not self._moved and self._drag and self._drag[0] == "move" and len(self._cycle[1]) > 1 \
                and (e.position() - self._cycle[0]).manhattanLength() < 4:
            hits = self._cycle[1]
            nxt = hits[(hits.index(self.sel) + 1) % len(hits)] if self.sel in hits else hits[0]
            self._cycle = None
            self._drag = None
            self.pick_object(nxt)
            return
        if self._rubber:
            a, b = self._rubber
            self._rubber = None
            lo, hi = np.minimum(a, b), np.maximum(a, b)
            if self.tool == "ring":
                r = float(np.linalg.norm(b - a))
                if r > 0.5:
                    v = arena_scene.Volume(arena_scene.WALL, arena_scene.ring_quads(r, 24, *self.wall_height, cx=a[0], cz=a[1]))
                    self._add_volume(v)
            elif (hi - lo).min() >= 0.25:
                if self.tool == "floor":
                    self._add_volume(arena_scene.Volume(1, arena_scene.floor_quad(lo[0], lo[1], hi[0], hi[1])))
                else:
                    t = arena_scene.Trap(self.trap_kind, (lo[0], lo[1], hi[0], hi[1], -1.0, 4.0), 0.1)
                    self.sd.traps.append(t)
                    self._select(t)
                    self.set_tool("select")
                    self.tool_done.emit()
        self._drag = None
        self.update()

    def mouseDoubleClickEvent(self, e):
        if self.tool == "wall":
            self._finish_wall()

    def keyPressEvent(self, e):
        if e.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter) and self.tool == "wall":
            self._finish_wall()
        elif e.key() == QtCore.Qt.Key_A and e.modifiers() & QtCore.Qt.ControlModifier:
            self.select_all_models()
        elif e.key() == QtCore.Qt.Key_Escape:
            self._path, self._rubber = [], None
            if self.sd and self.sd.selection:
                self.sd.selection = []
                self.sel = None
                self.models_picked.emit()
                self.selected.emit(None)
            self.update()
        elif e.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            self.delete_selected()
        else:
            super().keyPressEvent(e)

    def wheelEvent(self, e):
        before = self.to_world(e.position())
        self.scale = max(2.0, min(200.0, self.scale * (1.15 if e.angleDelta().y() > 0 else 1 / 1.15)))
        self.center += before - self.to_world(e.position())
        self.update()

    # ------------------------------------------------------------- edits
    def _finish_wall(self):
        path = []
        for w in self._path:            # a double click adds the last point twice
            if not path or np.linalg.norm(path[-1] - w) > 1e-6:
                path.append(w)
        self._path = []
        if len(path) >= 2:
            self._add_volume(arena_scene.Volume(arena_scene.WALL,
                                                arena_scene.wall_quads([tuple(p) for p in path], *self.wall_height)))
        self.update()

    def _add_volume(self, v):
        v.order = len(self.sd.volumes)
        self.sd.volumes.append(v)
        self._select(v)
        self.set_tool("select")
        self.tool_done.emit()

    def pick_object(self, obj):
        """make obj the picked thing (part list, cycling clicks)"""
        sd = self.sd
        if isinstance(obj, tuple) and obj[0] == "model":
            sd.selection = [obj[1]]
        elif sd.selection:
            sd.selection = []
        self.models_picked.emit()
        self.sel = obj
        self.selected.emit(obj)
        self.update()

    def _select(self, obj):
        self.sel = obj
        self.selected.emit(obj)
        self.changed.emit()
        self.update()

    def _move(self, obj, d):
        dx, dz = float(d[0]), float(d[1])
        if isinstance(obj, arena_scene.Trap):
            obj.x0 += dx; obj.x1 += dx; obj.z0 += dz; obj.z1 += dz
        elif isinstance(obj, arena_scene.Volume):
            obj.quads = [[(x + dx, y, z + dz) for x, y, z in q] for q in obj.quads]
        elif isinstance(obj, tuple) and obj[0] == "model":
            if self.sd.locked(list(self.sd.selection) or [obj[1]]):
                return
            ed = self.sd.target() if self.sd.selection else self.sd.edit(obj[1])
            ed.t[0] += dx
            ed.t[2] += dz
            self._models_changed(ed)
            return
        elif isinstance(obj, tuple) and obj[0] == "spawn":
            x, y, z = self.sd.spawns[obj[1]]
            self.sd.spawns[obj[1]] = (x + dx, y, z + dz)
        elif isinstance(obj, tuple) and obj[0] == "pickup" and obj[1] < len(self.pickups):
            pu = self.pickups[obj[1]]
            pu["x"] = round(float(pu.get("x", 0)) + dx, 3)
            pu["z"] = round(float(pu.get("z", 0)) + dz, 3)
            self.pickup_moved.emit(obj[1])

    def delete_selected(self):
        s = self.sel
        if s is None or not self.sd:
            return
        if isinstance(s, arena_scene.Trap):
            self.sd.traps.remove(s)
        elif isinstance(s, arena_scene.Volume):
            self.sd.volumes.remove(s)
        elif isinstance(s, tuple) and s[0] == "prefab":
            hook = getattr(self, "remove_trap_hook", None)
            if hook:
                hook(s[1])
            return
        elif isinstance(s, tuple) and s[0] == "model":
            hook = getattr(self, "remove_hook", None)
            if hook and hook(list(self.sd.selection) or [s[1]]):
                return
            tgt = self.sd.target() if self.sd.selection else self.sd.edit(s[1])
            tgt.removed = True
            self._models_changed(tgt)
            self.sd.selection = []
            self.models_picked.emit()
        elif isinstance(s, tuple) and s[0] == "pickup":
            return                              # removed on the Pick-up weapons tab
        elif isinstance(s, tuple):
            self.sd.spawns.pop(s[1], None)
        self._select(None)

    def _models_changed(self, tgt):
        self.sd.touched(tgt)
        self._map_stale = True
        for k in (self.sd.selection or ([self.sel[1]] if isinstance(self.sel, tuple) else [])):
            self.model_edited.emit(k)

    def select_all_models(self):
        """Ctrl + A: every model on the map that isn't removed"""
        if not self.sd:
            return
        self.sd.selection = [k for k in self.sd.groups if not self.sd.removed(k) and not self.sd.locked(k)]
        self.sel = ("model", self.sd.selection[-1]) if self.sd.selection else None
        self.models_picked.emit()
        self.selected.emit(self.sel)
        self.update()

    def models_changed(self):
        """a model edit from elsewhere (3D view, panel): redraw the map when next painted"""
        self._map_stale = True
        self.update()

    def set_tool(self, t):
        self.tool = t
        self._path, self._rubber = [], None
        self.setCursor(QtCore.Qt.ArrowCursor if t == "select" else QtCore.Qt.CrossCursor)
        self.update()

    def fit(self):
        if not self.sd:
            return
        pts = [(pt[0], pt[2]) for v in self.sd.volumes for q in v.quads for pt in q]
        pts += [(t.x0, t.z0) for t in self.sd.traps] + [(t.x1, t.z1) for t in self.sd.traps]
        pts += [(x, z) for x, _y, z in self.sd.spawns.values()]
        if not pts:
            pts = [(-10, -10), (10, 10)]
        a = np.array(pts)
        lo, hi = a.min(0), a.max(0)
        self.center = (lo + hi) / 2
        span = max(4.0, float((hi - lo).max()) * 1.15)
        self.scale = min(self.width(), self.height()) / span
        self.update()
