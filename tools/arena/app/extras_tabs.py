"""Arena editor tabs: Lighting, Pick-up weapons, and the Motion dialog for picked parts (tools/arena/arena_extras.py)."""
import math
import os
import shutil
import traceback

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

import arena_extras
import arena_weapons


def _row(*ws):
    h = QtWidgets.QHBoxLayout()
    for w in ws:
        if w == "stretch":
            h.addStretch(1)
        elif isinstance(w, QtWidgets.QLayout):
            h.addLayout(w)
        else:
            h.addWidget(w)
    return h


def _spin(lo, hi, step, dec=2, suffix=""):
    s = QtWidgets.QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setSingleStep(step)
    s.setDecimals(dec)
    if suffix:
        s.setSuffix(suffix)
    return s


class ColourButton(QtWidgets.QPushButton):
    changed = QtCore.Signal()

    def __init__(self, rgb=(1, 1, 1), parent=None):
        super().__init__(parent)
        self.setFixedWidth(70)
        self.clicked.connect(self._pick)
        self.set(rgb)

    def set(self, rgb):
        self.rgb = [max(0.0, min(2.0, float(v))) for v in rgb]
        c = [min(255, int(v * 255)) for v in self.rgb]
        self.setStyleSheet("background: rgb(%d,%d,%d); border: 1px solid #888" % tuple(c))

    def _pick(self):
        c = QtWidgets.QColorDialog.getColor(QtGui.QColor(*[min(255, int(v * 255)) for v in self.rgb]), self)
        if c.isValid():
            self.set([c.redF(), c.greenF(), c.blueF()])
            self.changed.emit()


# ====================================================================== Lighting
class LightingTab(QtWidgets.QWidget):
    edited = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pr, self._busy = None, False
        self.on = QtWidgets.QCheckBox("Light the arena (baked into your own parts when the arena is built)")
        self.amb = ColourButton()
        self.sun = ColourButton()
        self.elev = _spin(5, 90, 5, 0, " deg")
        self.dir = _spin(0, 359, 15, 0, " deg")
        self.dir.setWrapping(True)
        self.fighters = QtWidgets.QCheckBox("Light the fighters the same way (sun colour and direction)")
        self.lamps = QtWidgets.QTableWidget(0, 5)
        self.lamps.setHorizontalHeaderLabels(["x", "y (up)", "z", "radius", "colour"])
        self.lamps.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        add = QtWidgets.QPushButton("Add lamp")
        add.clicked.connect(self._add_lamp)
        rem = QtWidgets.QPushButton("Remove lamp")
        rem.clicked.connect(self._rem_lamp)
        for w in (self.on, self.fighters):
            w.toggled.connect(self._save)
        for w in (self.amb, self.sun):
            w.changed.connect(self._save)
        for w in (self.elev, self.dir):
            w.valueChanged.connect(self._save)
        self.lamps.cellChanged.connect(self._save)
        f = QtWidgets.QFormLayout()
        f.addRow("Shadow side (ambient)", self.amb)
        f.addRow("Sun colour", self.sun)
        f.addRow("Sun height above the horizon", self.elev)
        f.addRow("Sun shines towards (0 = +z, 90 = -x)", self.dir)
        note = QtWidgets.QLabel(
            "Surfaces facing the sun get its colour on top of the shadow colour; lamps light what is near them "
            "(the light fades out at their radius). Lighting is worked out per corner of the model, so a big flat "
            "floor needs some extra corners (cut it into tiles in Blender) to show a lamp's pool of light. Parts "
            "kept from a Deception arena keep their own lighting. The 3D view shows the result.")
        note.setWordWrap(True)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.on)
        lay.addLayout(f)
        lay.addWidget(self.fighters)
        lay.addWidget(QtWidgets.QLabel("Lamps (metres; colour: double-click to pick):"))
        lay.addWidget(self.lamps, 1)
        lay.addLayout(_row(add, rem, "stretch"))
        lay.addWidget(note)
        self.lamps.cellDoubleClicked.connect(self._lamp_colour)

    def load(self, pr):
        self._busy = True
        self.pr = pr
        L = arena_extras.lighting_of(pr.data)
        self.on.setChecked(bool(L["on"]))
        self.amb.set(L["ambient"])
        self.sun.set(L["sun"])
        self.elev.setValue(float(L["elevation"]))
        self.dir.setValue(float(L["direction"]) % 360)
        self.fighters.setChecked(bool(L.get("fighters", True)))
        self.lamps.setRowCount(0)
        for lp in L.get("lamps") or ():
            self._put_lamp(lp)
        self._busy = False

    def _put_lamp(self, lp):
        r = self.lamps.rowCount()
        self.lamps.insertRow(r)
        for c, k in enumerate(("x", "y", "z", "radius")):
            self.lamps.setItem(r, c, QtWidgets.QTableWidgetItem("%.2f" % float(lp.get(k, {"y": 2.5, "radius": 6}.get(k, 0)))))
        it = QtWidgets.QTableWidgetItem("")
        col = lp.get("colour", [1.0, 0.75, 0.45])
        it.setData(QtCore.Qt.UserRole, list(col))
        it.setBackground(QtGui.QColor(*[min(255, int(v * 255)) for v in col]))
        it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
        self.lamps.setItem(r, 4, it)

    def _add_lamp(self):
        self._busy = True
        self._put_lamp({"x": 0, "y": 2.5, "z": -5, "radius": 6, "colour": [1.0, 0.75, 0.45]})
        self._busy = False
        self._save()

    def _rem_lamp(self):
        r = self.lamps.currentRow()
        if r >= 0:
            self.lamps.removeRow(r)
            self._save()

    def _lamp_colour(self, r, c):
        if c != 4:
            return
        it = self.lamps.item(r, 4)
        col = it.data(QtCore.Qt.UserRole) or [1, 1, 1]
        q = QtWidgets.QColorDialog.getColor(QtGui.QColor(*[min(255, int(v * 255)) for v in col]), self)
        if q.isValid():
            self._busy = True
            it.setData(QtCore.Qt.UserRole, [q.redF(), q.greenF(), q.blueF()])
            it.setBackground(q)
            self._busy = False
            self._save()

    def _save(self, *_):
        if self._busy or not self.pr:
            return
        lamps = []
        for r in range(self.lamps.rowCount()):
            try:
                v = [float(self.lamps.item(r, c).text()) for c in range(4)]
            except (AttributeError, ValueError):
                continue
            lamps.append({"x": v[0], "y": v[1], "z": v[2], "radius": max(0.5, v[3]),
                          "colour": self.lamps.item(r, 4).data(QtCore.Qt.UserRole) or [1, 1, 1]})
        self.pr.data["lighting"] = {"on": self.on.isChecked(), "ambient": self.amb.rgb, "sun": self.sun.rgb,
                                    "elevation": self.elev.value(), "direction": self.dir.value(), "lamps": lamps,
                                    "fighters": self.fighters.isChecked()}
        self.pr.save()
        self.edited.emit()


# ====================================================================== Pick-up weapons
class WeaponsTab(QtWidgets.QWidget):
    edited = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pr, self._busy = None, False
        self.list = QtWidgets.QListWidget()
        self.list.currentRowChanged.connect(self._show)
        self.stock = QtWidgets.QComboBox()
        for row in arena_extras.STOCK_WEAPONS:
            self.stock.addItem(row[0])
        add = QtWidgets.QPushButton("Add this weapon")
        add.clicked.connect(self._add_stock)
        self.arena = QtWidgets.QComboBox()
        for label, pack in arena_weapons.ARENA_WEAPONS:
            self.arena.addItem(label, pack)
        adda = QtWidgets.QPushButton("Add this weapon")
        adda.clicked.connect(self._add_arena)
        addf = QtWidgets.QPushButton("Add your own model (OBJ / glb)...")
        addf.clicked.connect(self._add_file)
        rem = QtWidgets.QPushButton("Remove")
        rem.clicked.connect(self._remove)
        self.box = QtWidgets.QGroupBox("Weapon")
        f = QtWidgets.QFormLayout(self.box)
        self.x, self.z = _spin(-100, 100, 0.25, 2, " m"), _spin(-100, 100, 0.25, 2, " m")
        self.y = _spin(-50, 50, 0.05, 2, " m")
        self.turn = [_spin(-180, 180, 15, 0, " deg") for _ in range(3)]
        for t in self.turn:
            t.setWrapping(True)
        self.style = QtWidgets.QComboBox()
        for row in arena_extras.STOCK_WEAPONS:
            self.style.addItem(row[0])
        self.label = QtWidgets.QLineEdit()
        self.label.setPlaceholderText("the model's file name")
        self.label.setMaxLength(18)
        self.axis = QtWidgets.QComboBox()
        self.axis.addItems(["+z", "-z", "+y", "-y", "+x", "-x"])
        self.length = _spin(0.2, 3.0, 0.05, 2, " m")
        f.addRow("Lies at x", self.x)
        f.addRow("Lies at z", self.z)
        f.addRow("Height of its lowest point", self.y)
        f.addRow("Turn (x, y, z)", _row(*self.turn))
        f.addRow("Your model: fights like", self.style)
        f.addRow("Your model: name on the screen", self.label)
        f.addRow("Your model: blade points along", self.axis)
        f.addRow("Your model: length", self.length)
        for w in [self.x, self.z, self.y, self.length] + self.turn:
            w.valueChanged.connect(self._save)
        self.axis.currentIndexChanged.connect(self._save)
        self.style.currentIndexChanged.connect(self._save)
        self.label.editingFinished.connect(self._save)
        note = QtWidgets.QLabel(
            "Two weapons at most (the game has room for two). They work like Sky Temple's War Hammer: a fighter "
            "standing at one (within about 1.7 m, and no more than 1.5 m below or above it) takes it with the White "
            "button (keyboard: see the game's controls) and fights in that weapon's own style, with its name on the "
            "screen, until he presses the style button, which puts it back where it was. Place them like props: "
            "anywhere, at any height (its lowest point) and turned any way; a fighter's weapon lies flat when not "
            "turned. Only Deception's arena weapons keep their green floor square. A fighter's weapon brings that "
            "fighter's whole weapon style. Your own model is held in the weapon style you pick under \"fights "
            "like\": the grip is the model's origin (0 0 0), the blade turned to point forward and scaled to "
            "the length. Move them here, on the Layout tab or with their arrows and turn ring in the 3D view.")
        note.setWordWrap(True)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(_row(QtWidgets.QLabel("Arena weapons:"), self.arena, adda, "stretch"))
        lay.addLayout(_row(QtWidgets.QLabel("Fighters' weapons:"), self.stock, add, "stretch"))
        lay.addLayout(_row(addf, rem, "stretch"))
        lay.addWidget(self.list, 1)
        lay.addWidget(self.box)
        lay.addWidget(note)

    def load(self, pr):
        self.pr = pr
        self._fill()

    def select_row(self, i):
        if i is not None and 0 <= i < self.list.count():
            self.list.setCurrentRow(i)

    def refresh_row(self, i):
        """x / y / z / turn changed elsewhere (map, 3D view)"""
        if self.list.currentRow() == i:
            self._show(i)
        pu = self._items()[i] if 0 <= i < len(self._items()) else None
        if pu:
            self._busy = True
            self.list.item(i).setText("%s: %s at %.1f, %.1f" % (pu["name"], _wlabel(pu["weapon"]), pu["x"], pu["z"]))
            self._busy = False

    def _items(self):
        return self.pr.data.setdefault("pickups", []) if self.pr else []

    def _fill(self, sel=0):
        self._busy = True
        self.list.clear()
        for pu in self._items():
            w = pu.get("weapon", "")
            self.list.addItem("%s: %s at %.1f, %.1f" % (pu["name"], _wlabel(w), pu.get("x", 0), pu.get("z", 0)))
        self._busy = False
        if self.list.count():
            self.list.setCurrentRow(min(sel, self.list.count() - 1))
        self._show(self.list.currentRow())

    def _cur(self):
        i = self.list.currentRow()
        return self._items()[i] if 0 <= i < len(self._items()) else None

    def _show(self, i):
        pu = self._cur()
        self.box.setEnabled(pu is not None)
        if not pu:
            return
        self._busy = True
        self.x.setValue(float(pu.get("x", 0)))
        self.z.setValue(float(pu.get("z", 0)))
        self.y.setValue(float(pu.get("y", 0)))
        for sp, v in zip(self.turn, list(pu.get("turn") or [0, 0, 0]) + [0, 0, 0]):
            sp.setValue(float(v))
        own = pu.get("weapon", "").startswith("file:")
        self.axis.setCurrentText(pu.get("axis", "+z"))
        self.length.setValue(float(pu.get("length", 0.9)))
        self.style.setCurrentText(pu.get("style") or arena_weapons.DEFAULT_STYLE)
        self.label.setText(pu.get("label", ""))
        for wdg in (self.axis, self.length, self.style, self.label):
            wdg.setEnabled(own)
        self._busy = False

    def _name(self):
        used = {p["name"] for p in self._items()}
        k = 1
        while "PU_%d" % k in used:
            k += 1
        return "PU_%d" % k

    def _add(self, weapon, **kw):
        n = len(self._items())
        pu = {"name": self._name(), "weapon": weapon, "x": 2.0 * (n % 3) - 2.0, "z": 0.0}
        pu.update(kw)
        self._items().append(pu)
        self.pr.save()
        self._fill(len(self._items()) - 1)
        self.edited.emit()

    def _add_stock(self):
        if self.pr and not self._full():
            self._add("stock:" + self.stock.currentText())

    def _full(self):
        if len(self._items()) >= 2:
            QtWidgets.QMessageBox.information(self, "Weapon", "An arena can have two pick-up weapons at most "
                                              "(the game has room for two). Remove one first.")
            return True
        return False

    def _add_arena(self):
        if self.pr and not self._full():
            self._add("arena:" + self.arena.currentData())

    def _add_file(self):
        if not self.pr or self._full():
            return
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Weapon model", "", "Models (*.obj *.glb)")
        if not f:
            return
        name = self._name()
        dst = "%s%s" % (name.lower(), os.path.splitext(f)[1].lower())
        shutil.copyfile(f, self.pr.path(dst))
        if f.lower().endswith(".obj"):          # its .mtl and pictures
            d = os.path.dirname(f)
            for ln in open(f, errors="replace"):
                if ln.startswith("mtllib"):
                    m = os.path.join(d, ln.split(None, 1)[1].strip())
                    if os.path.exists(m):
                        shutil.copyfile(m, self.pr.path(os.path.basename(m)))
                        for l2 in open(m, errors="replace"):
                            if l2.strip().lower().startswith("map_kd"):
                                pic = os.path.join(d, l2.split(None, 1)[1].strip())
                                if os.path.exists(pic):
                                    shutil.copyfile(pic, self.pr.path(os.path.basename(pic)))
        try:
            arena_extras.weapon_parts(self.pr.game, self.pr.dir, {"name": name, "weapon": "file:" + dst})
        except Exception as e:
            traceback.print_exc()
            QtWidgets.QMessageBox.warning(self, "Weapon", "That model can't be read:\n%s" % e)
            return
        self._add("file:" + dst, axis="+z", length=0.9, style=arena_weapons.DEFAULT_STYLE)

    def _remove(self):
        i = self.list.currentRow()
        if 0 <= i < len(self._items()):
            del self._items()[i]
            self.pr.save()
            self._fill(i)
            self.edited.emit()

    def _save(self, *_):
        pu = self._cur()
        if self._busy or not pu:
            return
        pu.update(x=self.x.value(), z=self.z.value(), y=self.y.value(), turn=[sp.value() for sp in self.turn])
        if pu.get("weapon", "").startswith("file:"):
            pu.update(axis=self.axis.currentText(), length=self.length.value(), style=self.style.currentText(),
                      label=self.label.text().strip())
        self.pr.save()
        i = self.list.currentRow()
        self._busy = True
        self.list.item(i).setText("%s: %s at %.1f, %.1f" % (pu["name"], _wlabel(pu["weapon"]), pu["x"], pu["z"]))
        self._busy = False
        self.edited.emit()


def _wlabel(w):
    if w.startswith("arena:"):
        return arena_weapons.label_of(w[6:])
    return w.split(":", 1)[-1]


def pickup_spots(pr):
    """(x, y, z) of each pick-up weapon: where its move arrows sit"""
    import project
    fh = project.floor_height(pr) if pr else 0.0
    return [(float(pu.get("x", 0)), fh + float(pu.get("y", 0)), float(pu.get("z", 0)))
            for pu in (pr.data.get("pickups") or [])] if pr else []


def pickup_preview(game, pr):
    """the weapons as they lie on the floor, for the 3D view (parts like arena_sky's)"""
    out = []
    import project
    fh = project.floor_height(pr) if pr else 0.0
    for i, pu in enumerate((pr.data.get("pickups") or []) if pr else []):
        try:
            out += [dict(p, pickup=i) for p in arena_weapons.preview_parts(game, pu, i, fh, pr.dir)]
        except Exception:
            traceback.print_exc()
        continue
        try:
            ps = arena_extras.weapon_parts(game, pr.dir, pu)
        except Exception:
            traceback.print_exc()
            continue
        for p in ps:
            q = p["pos"].copy()
            # lying flat (turned a quarter about its blade), at its place
            q = np.stack([q[:, 1], -q[:, 0], q[:, 2]], 1) + np.array([pu.get("x", 0), fh + 0.08, pu.get("z", 0)])
            out.append(dict(p, pos=q, name="pickup_" + p["name"], pickup=i))
    return out


# ====================================================================== Motion of picked parts
class MotionDialog(QtWidgets.QDialog):
    """spin / slide / swing of the picked parts (node extras "motion", arena_extras)"""

    def __init__(self, motion, n, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Motion of %d part%s" % (n, "" if n == 1 else "s"))
        m = motion or {}
        self.spin = [_spin(-720, 720, 5, 1, " deg/s") for _ in range(3)]
        for s, v in zip(self.spin, m.get("spin", [0, 0, 0])):
            s.setValue(float(v))
        self.move = [_spin(-100, 100, 0.25, 2, " m") for _ in range(3)]
        for s, v in zip(self.move, m.get("move", [0, 0, 0])):
            s.setValue(float(v))
        self.move_s = _spin(0, 120, 0.5, 1, " s")
        self.move_s.setValue(float(m.get("move_s", 0)))
        self.swing = _spin(0, 180, 5, 1, " deg")
        self.swing.setValue(float(m.get("swing", 0)))
        self.swing_s = _spin(0, 120, 0.5, 1, " s")
        self.swing_s.setValue(float(m.get("swing_s", 0)))
        self.axis = QtWidgets.QComboBox()
        self.axis.addItems(["x (sideways)", "y (up)", "z (front-back)"])
        self.axis.setCurrentIndex(int(m.get("swing_axis", 0)))
        self.pivot = QtWidgets.QComboBox()
        for k, t in (("middle", "its middle"), ("bottom", "its bottom middle"), ("top", "its top middle (hanging)"),
                     ("origin", "the arena's middle (0, 0, 0)")):
            self.pivot.addItem(t, k)
        i = self.pivot.findData(m.get("pivot", "middle"))
        self.pivot.setCurrentIndex(max(0, i))
        f = QtWidgets.QFormLayout()
        f.addRow("Spin (about x, y, z)", _row(*self.spin))
        f.addRow("Slide back and forth by (x, y, z)", _row(*self.move))
        f.addRow("  one slide there and back takes", self.move_s)
        f.addRow("Swing by +-", self.swing)
        f.addRow("  about the axis", self.axis)
        f.addRow("  one swing takes", self.swing_s)
        f.addRow("Turns / swings about", self.pivot)
        note = QtWidgets.QLabel("Picked together, the parts move as one (about their common middle). All zero = no "
                                "motion. The parts move in the game, not in this view. Fighters walk through moving "
                                "parts: keep collision walls (Layout tab) where nothing moves.")
        note.setWordWrap(True)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(f)
        lay.addWidget(note)
        lay.addWidget(bb)

    def motion(self):
        m = {"spin": [s.value() for s in self.spin], "move": [s.value() for s in self.move], "move_s": self.move_s.value(),
             "swing": self.swing.value(), "swing_s": self.swing_s.value(), "swing_axis": self.axis.currentIndex(),
             "pivot": self.pivot.currentData()}
        return m if arena_extras.motion_active(m) else None


# ====================================================================== Props (pieces of Deception's arenas)
def props_preview(game, pr, base=0):
    """the placed props for the 3D view; "pickup" = base + index (they share the weapons' move arrows)"""
    import arena_props
    import project
    out = []
    fh = project.floor_height(pr) if pr else 0.0
    for i, p in enumerate((pr.data.get("props") or []) if pr else []):
        try:
            out += [dict(q, pickup=base + i) for q in arena_props.preview_parts(game, p, i, fh)]
        except Exception:
            traceback.print_exc()
    return out


def props_spots(pr):
    import project
    fh = project.floor_height(pr) if pr else 0.0
    return [(float(p.get("x", 0)), fh + float(p.get("y", 0)), float(p.get("z", 0)))
            for p in ((pr.data.get("props") or []) if pr else [])]


class PropsTab(QtWidgets.QWidget):
    edited = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        import arena_props
        self.ap = arena_props
        self.pr, self._busy = None, False
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("search: torch, pillar, skull, rail, gem, rock ...")
        self.search.textChanged.connect(self._filter)
        self.only_breaks = QtWidgets.QCheckBox("only props that break in their own arena")
        self.only_breaks.toggled.connect(self._filter)
        self.only_anim = QtWidgets.QCheckBox("only animated props (fire, scrolling, spinning, glowing)")
        self.only_anim.toggled.connect(self._filter)
        self.cat = QtWidgets.QTreeWidget()
        self.cat.setHeaderLabels(["Prop", "Size (m)", ""])
        self.cat.setColumnWidth(0, 220)
        self.cat.setColumnWidth(1, 120)
        self.cat.itemDoubleClicked.connect(lambda *a: self._add())
        from prop_preview import PropPreview
        self.preview = PropPreview()
        self.pv_info = QtWidgets.QLabel("")
        self.pv_info.setWordWrap(True)
        self.cat.currentItemChanged.connect(lambda it, *_: self._preview(it.data(0, QtCore.Qt.UserRole) if it else None))
        add = QtWidgets.QPushButton("Add to the arena")
        add.clicked.connect(self._add)
        groups = {}
        for r in arena_props.catalogue():
            g = groups.get(r["arena"])
            if g is None:
                g = groups[r["arena"]] = QtWidgets.QTreeWidgetItem([r["arena"]])
                self.cat.addTopLevelItem(g)
            it = QtWidgets.QTreeWidgetItem([r["label"], "%.1f x %.1f x %.1f" % tuple(r["size"]),
                                            ", ".join((["breaks"] if r["breaks"] else []) + list(r.get("anim") or []))])
            it.setData(0, QtCore.Qt.UserRole, r["key"])
            it.setToolTip(0, "%s\ntextures: %s" % (r["key"], ", ".join(r["textures"])))
            g.addChild(it)
        left = QtWidgets.QVBoxLayout()
        left.addWidget(QtWidgets.QLabel("Props from Deception's arenas (%d)" % len(arena_props.catalogue())))
        left.addWidget(self.search)
        left.addWidget(self.only_breaks)
        left.addWidget(self.only_anim)
        split = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        split.addWidget(self.cat)
        pw = QtWidgets.QWidget()
        pl = QtWidgets.QVBoxLayout(pw)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(self.preview, 1)
        pl.addWidget(self.pv_info)
        split.addWidget(pw)
        split.setSizes([300, 320])
        left.addWidget(split, 1)
        left.addLayout(_row(add, QtWidgets.QLabel("Drag the preview to turn it, wheel to zoom, double click to reset. "
                                                  "Grid squares are 0.5 m."), "stretch"))

        self.list = QtWidgets.QListWidget()
        self.list.currentRowChanged.connect(self._show)
        rem = QtWidgets.QPushButton("Remove")
        rem.clicked.connect(self._remove)
        dup = QtWidgets.QPushButton("Duplicate")
        dup.clicked.connect(self._dup)
        self.box = QtWidgets.QGroupBox("Prop")
        f = QtWidgets.QFormLayout(self.box)
        self.x, self.z = _spin(-100, 100, 0.25, 2, " m"), _spin(-100, 100, 0.25, 2, " m")
        self.y = _spin(-50, 50, 0.05, 2, " m")
        self.turn = _spin(-180, 180, 15, 0, " deg")
        self.turn.setWrapping(True)
        self.scale = _spin(10, 500, 10, 0, " %")
        self.solid = QtWidgets.QCheckBox("fighters can't walk through it")
        self.brk = QtWidgets.QCheckBox("breaks when a fighter is knocked into it (back each round)")
        self.debris = QtWidgets.QComboBox()
        self.debris.addItems(list(arena_props.DEBRIS))
        self.pieces = QtWidgets.QSpinBox()
        self.pieces.setRange(0, 24)
        self.damage = _spin(0, 0.5, 0.01, 2, "")
        self.anim = QtWidgets.QCheckBox("as in its arena")
        self.anim.setToolTip("The prop's own animation from its arena: animated fire, scrolling texture, spinning, glow")
        self.broken = QtWidgets.QComboBox()
        self.broken.setToolTip("What is left standing in its place once it breaks (hidden again each round)")
        self.use_cat = QtWidgets.QPushButton("Use the catalogue's selection")
        self.use_cat.setToolTip("The prop selected in the catalogue on the left becomes the broken look")
        self.use_cat.clicked.connect(self._broken_from_cat)
        self.see_broken = QtWidgets.QPushButton("Preview")
        self.see_broken.clicked.connect(lambda: self._preview(self.broken.currentData() or None))
        f.addRow("x", self.x)
        f.addRow("z", self.z)
        f.addRow("Height above the floor", self.y)
        f.addRow("Turn", self.turn)
        f.addRow("Size", self.scale)
        f.addRow("Animated", self.anim)
        f.addRow("Solid", self.solid)
        f.addRow("Breakable", self.brk)
        f.addRow("Debris", self.debris)
        f.addRow("Pieces", self.pieces)
        f.addRow("Broken look", self.broken)
        f.addRow("", _row(self.use_cat, self.see_broken, "stretch"))
        f.addRow("Damage to the fighter", self.damage)
        for w in (self.x, self.z, self.y, self.turn, self.scale, self.damage):
            w.valueChanged.connect(self._save)
        self.pieces.valueChanged.connect(self._save)
        self.solid.toggled.connect(self._save)
        self.brk.toggled.connect(self._save)
        self.anim.toggled.connect(self._save)
        self.debris.currentIndexChanged.connect(self._save)
        self.broken.currentIndexChanged.connect(self._save)
        note = QtWidgets.QLabel(
            "A prop is a copy of a piece of one of Deception's arenas, with its own look and lighting. Place it here or "
            "pick it in the 3D view and use its arrows and turn ring. Solid props keep fighters out (a box round the "
            "prop). A breakable prop is solid until a fighter is knocked into it: it disappears, pieces of the debris "
            "you pick fly out, bounce and sink away, and the fighter takes the damage (health is 0 to 1). Its broken "
            "look (a stump, the broken roof, a hole in the floor...) then stands in its place. It is all back at the "
            "start of the next round. Props marked \"breaks\" break in their own arena too, and get that arena's "
            "broken look when it has one.")
        note.setWordWrap(True)
        right = QtWidgets.QVBoxLayout()
        right.addWidget(QtWidgets.QLabel("Props in this arena"))
        right.addWidget(self.list, 1)
        right.addLayout(_row(dup, rem, "stretch"))
        right.addWidget(self.box)
        right.addWidget(note)
        lay = QtWidgets.QHBoxLayout(self)
        lw, rw = QtWidgets.QWidget(), QtWidgets.QWidget()
        lw.setLayout(left)
        rw.setLayout(right)
        lay.addWidget(lw, 1)
        lay.addWidget(rw, 1)

    def load(self, pr):
        self.pr = pr
        self._fill()

    def _items(self):
        return self.pr.data.setdefault("props", []) if self.pr else []

    def _filter(self, *_):
        t = self.search.text().strip().lower()
        ob = self.only_breaks.isChecked()
        oa = self.only_anim.isChecked()
        for i in range(self.cat.topLevelItemCount()):
            g = self.cat.topLevelItem(i)
            vis = 0
            for k in range(g.childCount()):
                c = g.child(k)
                key = c.data(0, QtCore.Qt.UserRole)
                kind = c.text(2)
                show = bool((not t or t in (g.text(0) + " " + c.text(0) + " " + kind + " " + c.toolTip(0)).lower())
                        and (not ob or "breaks" in kind) and (not oa or kind.replace("breaks", "").strip(", ")))
                c.setHidden(not show)
                vis += show
            g.setHidden(vis == 0)
            g.setExpanded(bool(t or ob or oa) and vis > 0)

    def _label(self, p):
        e = self.ap.entry(p["prop"])
        what = "%s (%s)" % (e["label"], e["arena"]) if e else p["prop"]
        flags = "breakable" if p.get("breakable") else "solid" if p.get("solid") else ""
        return "%s: %s at %.1f, %.1f%s" % (p["name"], what, p.get("x", 0), p.get("z", 0), "  [%s]" % flags if flags else "")

    def _fill(self, sel=0):
        self._busy = True
        self.list.clear()
        for p in self._items():
            self.list.addItem(self._label(p))
        self._busy = False
        if self.list.count():
            self.list.setCurrentRow(min(sel, self.list.count() - 1))
        self._show(self.list.currentRow())

    def select_row(self, i):
        if i is not None and 0 <= i < self.list.count():
            self.list.setCurrentRow(i)

    def refresh_row(self, i):
        items = self._items()
        if not (0 <= i < len(items)):
            return
        if self.list.currentRow() == i:
            self._show(i)
        self._busy = True
        self.list.item(i).setText(self._label(items[i]))
        self._busy = False

    def _cur(self):
        i = self.list.currentRow()
        return self._items()[i] if 0 <= i < len(self._items()) else None

    def _preview(self, key):
        self.preview.show_prop(self.pr.game if self.pr else None, key)
        e = self.ap.entry(key) if key else None
        self.pv_info.setText("%s, %s: %.1f x %.1f x %.1f m%s%s\ntextures: %s" % (
            e["label"], e["arena"], *e["size"], ", breaks there" if e["breaks"] else "",
            (", " + ", ".join(e.get("anim"))) if e.get("anim") else "",
            ", ".join(e["textures"])) if e else "")

    def _show(self, i):
        p = self._cur()
        self.box.setEnabled(p is not None)
        if not p:
            return
        if self.isVisible() or not self.preview.parts:
            self._preview(p["prop"])
        self._busy = True
        self.x.setValue(float(p.get("x", 0)))
        self.z.setValue(float(p.get("z", 0)))
        self.y.setValue(float(p.get("y", 0)))
        self.turn.setValue(float(p.get("turn", 0)))
        self.scale.setValue(100.0 * float(p.get("scale", 1.0) or 1.0))
        self.solid.setChecked(bool(p.get("solid")) or bool(p.get("breakable")))
        self.solid.setEnabled(not p.get("breakable"))
        self.brk.setChecked(bool(p.get("breakable")))
        self.debris.setCurrentText(p.get("debris") or "Stone chunks")
        self.pieces.setValue(int(p.get("pieces", 8)))
        self.damage.setValue(float(p.get("damage", 0.08)))
        e = self.ap.entry(p["prop"]) or {}
        words = e.get("anim") or []
        self.anim.setText(("as in its arena: " + ", ".join(words)) if words else "(it has no animation)")
        self.anim.setEnabled(bool(words))
        self.anim.setChecked(bool(words) and p.get("animated", True))
        self._fill_broken(p)
        for w in (self.debris, self.pieces, self.damage, self.broken, self.use_cat, self.see_broken):
            w.setEnabled(bool(p.get("breakable")))
        self._busy = False

    def _fill_broken(self, p):
        """(nothing), the stock broken look, the same arena's props, and the prop's own choice"""
        self.broken.blockSignals(True)
        self.broken.clear()
        self.broken.addItem("(nothing left)", "")
        e = self.ap.entry(p["prop"]) or {}
        keys = []
        for k in (e.get("broken"), p.get("broken")):
            if k and k not in keys:
                keys.append(k)
        pack = p["prop"].split(":")[0]
        keys += [r["key"] for r in self.ap.catalogue() if r["pack"] == pack and r["key"] not in keys and r["key"] != p["prop"]]
        for k in keys:
            c = self.ap.entry(k)
            name = ("%s (%s)" % (c["label"], c["arena"])) if c else k
            if k == e.get("broken"):
                name += "  - what its arena leaves"
            self.broken.addItem(name, k)
        i = self.broken.findData(p.get("broken") or "")
        self.broken.setCurrentIndex(max(0, i))
        self.broken.blockSignals(False)

    def _broken_from_cat(self):
        p = self._cur()
        it = self.cat.currentItem()
        key = it.data(0, QtCore.Qt.UserRole) if it else None
        if not p or not key:
            return
        p["broken"] = key
        self._busy = True
        self._fill_broken(p)
        self._busy = False
        self._save()

    def _save(self, *_):
        p = self._cur()
        if self._busy or not p:
            return
        p.update(x=self.x.value(), z=self.z.value(), y=self.y.value(), turn=self.turn.value(),
                 scale=self.scale.value() / 100.0, solid=self.solid.isChecked() or self.brk.isChecked(),
                 breakable=self.brk.isChecked(), debris=self.debris.currentText(), pieces=self.pieces.value(),
                 damage=self.damage.value(), broken=self.broken.currentData() or "",
                 animated=self.anim.isChecked() or not self.anim.isEnabled())
        self.pr.save()
        self.refresh_row(self.list.currentRow())
        self.edited.emit()

    def _name(self):
        have = {p.get("name") for p in self._items()}
        n = 1
        while "PROP_%d" % n in have:
            n += 1
        return "PROP_%d" % n

    def _add(self):
        it = self.cat.currentItem()
        key = it.data(0, QtCore.Qt.UserRole) if it else None
        if not self.pr or not key:
            return
        e = self.ap.entry(key)
        n = len(self._items())
        big = max(e["size"]) > 0.5 and min(e["size"][0], e["size"][2]) > 0.05 if e else True
        self._items().append({"name": self._name(), "prop": key, "x": 1.5 * (n % 5) - 3.0, "z": 3.0 + 1.5 * (n // 5),
                              "y": 0.0, "turn": 0.0, "scale": 1.0, "solid": big, "breakable": bool(e and e["breaks"]),
                              "debris": (e or {}).get("debris", "Stone chunks"), "pieces": 8, "damage": 0.08,
                              "broken": (e or {}).get("broken", "")})
        self.pr.save()
        self._fill(len(self._items()) - 1)
        self.edited.emit()

    def _dup(self):
        p = self._cur()
        if not p:
            return
        q = dict(p, name=self._name(), x=float(p.get("x", 0)) + 1.0)
        self._items().append(q)
        self.pr.save()
        self._fill(len(self._items()) - 1)
        self.edited.emit()

    def _remove(self):
        i = self.list.currentRow()
        if 0 <= i < len(self._items()):
            del self._items()[i]
            self.pr.save()
            self._fill(i)
            self.edited.emit()
