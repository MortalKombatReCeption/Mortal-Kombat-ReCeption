"""The arena editor's tabs: Layout, Music, Sky, Picture, Script, Build, and the panel for a picked model."""
import os

import numpy as np
import shutil
import subprocess
import sys

from PySide6 import QtCore, QtGui, QtWidgets

import arena_scene
import project
from layout_view import LayoutView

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


# ====================================================================== a picked model
class ModelPanel(QtWidgets.QGroupBox):
    """move / turn / resize / remove the picked parts of the arena (rows of the part list). One part: its own
    placement; several: one change for all of them about their common middle (values count from when they were
    picked). Changes are kept in SceneData.edits until the project is saved."""
    changed = QtCore.Signal(object)       # group key

    def __init__(self, parent=None):
        super().__init__("Picked model: none", parent)
        self.sd, self.key, self.keys, self._busy = None, None, [], False
        f = QtWidgets.QFormLayout(self)
        self.sp = []
        for label in ("Move x", "Move y (up)", "Move z"):
            s = QtWidgets.QDoubleSpinBox()
            s.setRange(-500, 500)
            s.setDecimals(2)
            s.setSingleStep(0.25)
            s.setSuffix(" m")
            s.valueChanged.connect(self._edit)
            f.addRow(label, s)
            self.sp.append(s)
        self.turn = QtWidgets.QDoubleSpinBox()
        self.turn.setRange(-360, 360)
        self.turn.setSingleStep(15)
        self.turn.setSuffix(" deg")
        self.turn.setWrapping(True)
        self.turn.valueChanged.connect(self._edit)
        f.addRow("Turn", self.turn)
        self.size = QtWidgets.QDoubleSpinBox()
        self.size.setRange(5, 2000)
        self.size.setSingleStep(5)
        self.size.setSuffix(" %")
        self.size.valueChanged.connect(self._edit)
        f.addRow("Size", self.size)
        self.rem = QtWidgets.QPushButton("Remove")
        self.rem.setToolTip("Take this part out of the arena (parts the arena's own script uses stay in the file, "
                            "but are not drawn)")
        self.rem.clicked.connect(self._remove)
        reset = QtWidgets.QPushButton("Undo changes")
        reset.setToolTip("Back to how it was when last saved")
        reset.clicked.connect(self._reset)
        f.addRow(_row(self.rem, reset))
        self.mot = QtWidgets.QPushButton("Motion...")
        self.mot.setToolTip("Make the picked parts spin, slide back and forth or swing in the game")
        self.mot.clicked.connect(lambda: self.motion_hook and self.motion_hook(list(self.keys)))
        self.motion_hook = None
        f.addRow(self.mot)
        self.set_target(None, None)

    def set_target(self, sd, key):
        """key: one group key, a list of them, or None"""
        keys = [k for k in (key if isinstance(key, (list, tuple)) else [key]) if k]
        self.sd, self.keys = sd, keys
        self.key = keys[-1] if keys else None
        self.setEnabled(bool(sd and keys))
        if len(keys) > 1:
            self.setTitle("Picked: %d models (changed together)" % len(keys))
        else:
            self.setTitle("Picked model: %s" % (self.key or "none (click one; Ctrl + click / Ctrl + A for more)"))
        self.refresh()

    def _target(self):
        return self.sd.target(self.keys) if self.sd and self.keys else None

    def refresh(self):
        self._busy = True
        if len(self.keys) > 1:
            e = self._target()
        else:
            e = self.sd.edits.get(self.key) if self.sd and self.key else None
        t = e.t if e else (0.0, 0.0, 0.0)
        for s, v in zip(self.sp, t):
            s.setValue(v)
        self.turn.setValue(((e.turn + 180) % 360 - 180) if e else 0.0)
        self.size.setValue(100.0 * (e.size if e else 1.0))
        gone = bool(self.sd and self.keys and all(self.sd.removed(k) for k in self.keys))
        self.rem.setText("Put back" if gone else "Remove")
        locked = bool(self.sd and self.keys and self.sd.locked(self.keys))
        for w in self.sp + [self.turn, self.size]:
            w.setEnabled(not locked)
        if locked:
            self.setTitle("Death trap model (stays at its place; Remove takes the whole trap out)")
            self.rem.setText("Remove the death trap")
        self._busy = False

    def _edit(self, *_):
        if self._busy or not self.sd or not self.keys or self.sd.locked(self.keys):
            return
        e = self._target()
        e.t = [s.value() for s in self.sp]
        e.turn = self.turn.value()
        e.size = self.size.value() / 100.0
        self.sd.touched(e)
        self.changed.emit(self.key)

    def _remove(self):
        if not self.sd or not self.keys:
            return
        hook = getattr(self, "remove_hook", None)
        if hook and hook(self.keys):
            return
        e = self._target()
        e.removed = not all(self.sd.removed(k) for k in self.keys)
        self.sd.touched(e)
        self.refresh()
        self.changed.emit(self.key)

    def _reset(self):
        if not self.sd or not self.keys:
            return
        for k in self.keys:
            self.sd.edits.pop(k, None)
        self.sd._group = None
        self.refresh()
        self.changed.emit(self.key)


# ====================================================================== Layout
class LayoutTab(QtWidgets.QWidget):
    edited = QtCore.Signal()
    models_picked = QtCore.Signal()          # the picked models changed on the map
    save_requested = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pr = None
        self.view = LayoutView()
        self.view.changed.connect(self._changed)
        self.view.selected.connect(self._show_sel)
        self.view.models_picked.connect(self.models_picked.emit)
        self.view.tool_done.connect(self._back_to_select)
        self.dirty = False
        tools = QtWidgets.QGroupBox("Tool")
        tl = QtWidgets.QVBoxLayout(tools)
        self.tool_btns = QtWidgets.QButtonGroup(self)
        for k, (t, label, tip) in enumerate([
                ("select", "Select / move", "Click to pick (click again on the same spot = the next thing under it), "
                 "drag it or its arrows to move, drag the yellow ring to turn, drag the blue points to reshape, "
                 "Delete removes"),
                ("wall", "Wall", "Click points, double-click (or Enter) ends the wall"),
                ("ring", "Ring wall", "Click the middle, drag out the radius"),
                ("floor", "Floor area", "Drag a rectangle: where fighters stand"),
                ("trap", "Trap zone", "Drag a rectangle; pick the kind below"),
                ("spawn1", "Start point P1", "Click where player 1 starts every round (also after a death trap)"),
                ("spawn2", "Start point P2", "Click where player 2 starts every round (also after a death trap)")]):
            b = QtWidgets.QRadioButton(label)
            b.setToolTip(tip)
            b.setChecked(k == 0)
            b.toggled.connect(lambda on, t=t: on and self.view.set_tool(t))
            self.tool_btns.addButton(b)
            tl.addWidget(b)
        self.kind = QtWidgets.QComboBox()
        for k, label in (("edge", "Fall-off edge (knocked in = falls, round over)"),
                         ("hazard", "Hazard zone (hurts while inside)"),
                         ("wall", "Breakable wall (smashed through into the zone)")):
            self.kind.addItem(label, k)
        self.kind.setCurrentIndex(1)
        self.kind.currentIndexChanged.connect(lambda i: setattr(self.view, "trap_kind", self.kind.itemData(i)))
        self.view.trap_kind = "hazard"
        tl.addWidget(QtWidgets.QLabel("Trap kind:"))
        tl.addWidget(self.kind)
        self.wb, self.wt = QtWidgets.QDoubleSpinBox(), QtWidgets.QDoubleSpinBox()
        for s, v in ((self.wb, -3.0), (self.wt, 10.0)):
            s.setRange(-50, 50)
            s.setValue(v)
            s.setSuffix(" m")
            s.valueChanged.connect(lambda _v: setattr(self.view, "wall_height", (self.wb.value(), self.wt.value())))
        tl.addLayout(_row(QtWidgets.QLabel("Walls"), self.wb, QtWidgets.QLabel("to"), self.wt))

        self.props = QtWidgets.QGroupBox("Selected")
        self.pform = QtWidgets.QFormLayout(self.props)
        self.model_panel = ModelPanel()
        self.model_panel.hide()
        self.model_panel.changed.connect(lambda k: (self.view.models_changed(), self._changed()))
        self.view.model_edited.connect(lambda k: (self.model_panel.refresh(), self.edited.emit()))
        self._prop_widgets = []
        fit = QtWidgets.QPushButton("Fit view")
        fit.clicked.connect(self.view.fit)
        dele = QtWidgets.QPushButton("Delete selected")
        dele.clicked.connect(self.view.delete_selected)
        self.save_btn = QtWidgets.QPushButton("Save")
        self.save_btn.setToolTip("Saves the layout and the model changes (3D view and here) into scene.glb")
        self.save_btn.clicked.connect(lambda: self.save_requested.emit())
        self.info = QtWidgets.QLabel("")
        self.info.setWordWrap(True)
        self.items = QtWidgets.QListWidget()
        self.items.setToolTip("Every wall, ring wall, floor area, trap zone and start point. Click one to pick it "
                              "(also when it lies under another); Delete removes the picked one.")
        self.items.setMaximumHeight(150)
        self.items.itemClicked.connect(self._item_clicked)
        self._items_list = []
        side = QtWidgets.QVBoxLayout()
        side.addWidget(tools)
        side.addWidget(QtWidgets.QLabel("Layout items (click to pick):"))
        side.addWidget(self.items)
        side.addWidget(self.props)
        side.addWidget(self.model_panel)
        side.addLayout(_row(fit, dele))
        side.addWidget(self.save_btn)
        side.addWidget(self.info)
        side.addStretch(1)
        sw = QtWidgets.QWidget()
        sw.setLayout(side)
        sw.setMaximumWidth(330)
        lay = QtWidgets.QHBoxLayout(self)
        lay.addWidget(self.view, 1)
        lay.addWidget(sw)
        self._show_sel(None)

    def load(self, pr, sd):
        self.pr = pr
        self.view.set_scene(sd)
        self.dirty = False
        self._status()
        QtCore.QTimer.singleShot(0, self.view.fit)

    def _back_to_select(self):
        b = self.tool_btns.buttons()[0]
        b.blockSignals(True)
        b.setChecked(True)
        b.blockSignals(False)

    def _fill_items(self):
        sd = self.view.sd
        objs = []
        if sd:
            objs += [("spawn", k) for k in sorted(sd.spawns)]
            objs += list(sd.traps)
            objs += list(sd.volumes)
        labels = []
        nw = nf = no = 0
        for o in objs:
            if isinstance(o, tuple):
                labels.append("Start point P%d" % o[1])
            elif isinstance(o, arena_scene.Trap):
                labels.append("Trap zone: %s" % o.kind)
            else:
                ys = [p[1] for q in o.quads for p in q]
                xs = [p[0] for q in o.quads for p in q]
                zs = [p[2] for q in o.quads for p in q]
                where = "at %.1f, %.1f" % ((min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2)
                if o.id == arena_scene.WALL:
                    nw += 1
                    labels.append("Wall %d (%d sides) %s" % (nw, len(o.quads), where))
                elif o.id in (1, 2):
                    nf += 1
                    labels.append("Floor area %d, height %.2f m, %s" % (nf, min(ys), where))
                else:
                    no += 1
                    labels.append("Special 0x%X %s" % (o.id, where))
        if objs != self._items_list or self.items.count() != len(labels):
            self.items.blockSignals(True)
            self.items.clear()
            self.items.addItems(labels)
            self.items.blockSignals(False)
            self._items_list = objs
        else:
            for k, t in enumerate(labels):
                if self.items.item(k).text() != t:
                    self.items.item(k).setText(t)
        sel = self.view.sel
        self.items.blockSignals(True)
        self.items.clearSelection()
        for k, o in enumerate(objs):
            if o is sel or (isinstance(o, tuple) and o == sel):
                self.items.setCurrentRow(k)
        self.items.blockSignals(False)

    def _item_clicked(self, it):
        k = self.items.row(it)
        if 0 <= k < len(self._items_list):
            self.view.pick_object(self._items_list[k])
            self.view.setFocus()

    def _status(self):
        sd = self.view.sd
        self._fill_items()
        if not sd:
            self.info.setText("")
            return
        walls = sum(v.id == arena_scene.WALL for v in sd.volumes)
        self.info.setText("%d wall volumes, %d floor areas, %d other volumes, %d trap zones, start points: %s%s" % (
            walls, sum(v.id in (1, 2) for v in sd.volumes), len(sd.volumes) - walls - sum(v.id in (1, 2) for v in sd.volumes),
            len(sd.traps), " / ".join("P%d" % k for k in sorted(sd.spawns)) or "the game's own",
            "\nUnsaved changes." if self.dirty else ""))

    def _changed(self):
        self.dirty = True
        self._status()
        self.edited.emit()

    def save(self):
        if not self.pr or not self.view.sd:
            return
        sd = self.view.sd
        arena_scene.save_markers(self.pr.scene, sd.volumes, sd.traps, sd.spawns)
        self.dirty = False
        self._status()

    # ------------------------------------------------------------- property panel
    def _clear_props(self):
        while self.pform.rowCount():
            self.pform.removeRow(0)

    def _spin(self, v, lo=-100, hi=100, step=0.25, suffix=" m"):
        s = QtWidgets.QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(2)
        s.setSingleStep(step)
        s.setSuffix(suffix)
        s.setValue(float(v))
        return s

    def _show_sel(self, obj):
        self._fill_items()
        self._clear_props()
        is_model = isinstance(obj, tuple) and obj[0] == "model"
        self.model_panel.setVisible(is_model)
        self.props.setVisible(not is_model)
        if is_model:
            sd = self.view.sd
            self.model_panel.set_target(sd, list(sd.selection) if sd and len(sd.selection) > 1 else obj[1])
            return
        if obj is None:
            self.props.setTitle("Selected: nothing")
            return
        if isinstance(obj, arena_scene.Trap):
            self.props.setTitle("Selected: trap zone")
            kind = QtWidgets.QComboBox()
            for k in project.TRAP_KINDS:
                kind.addItem(k, k)
            kind.setCurrentIndex(max(0, kind.findData(obj.kind)))
            kind.currentIndexChanged.connect(lambda i: self._set(obj, "kind", kind.itemData(i)))
            self.pform.addRow("Kind", kind)
            for attr, label in (("x0", "Left (x)"), ("x1", "Right (x)"), ("z0", "Front (z)"), ("z1", "Back (z)"),
                                ("y0", "Bottom (y)"), ("y1", "Top (y)")):
                s = self._spin(getattr(obj, attr))
                s.valueChanged.connect(lambda v, a=attr: self._set(obj, a, v))
                self.pform.addRow(label, s)
            dmg = self._spin(obj.damage, 0, 1, 0.01, "")
            dmg.valueChanged.connect(lambda v: self._set(obj, "damage", v))
            self.pform.addRow({"hazard": "Damage per second", "edge": "Damage of the fall",
                               "wall": "Damage of the smash"}.get(obj.kind, "Damage"), dmg)
            if obj.kind == "wall":
                part = QtWidgets.QLineEdit("%X" % obj.part if obj.part else "")
                part.setPlaceholderText("part id (hex), e.g. 2B")
                part.setToolTip("This part of the model disappears when the wall breaks (3D view lists the part ids)")
                part.editingFinished.connect(lambda: self._set(obj, "part", int(part.text() or "0", 16)
                                                               if all(c in "0123456789abcdefABCDEF" for c in part.text()) else 0))
                self.pform.addRow("Part that breaks", part)
        elif isinstance(obj, arena_scene.Volume):
            self.props.setTitle("Selected: %s (%d quads)" % (obj.kind, len(obj.quads)))
            kind = QtWidgets.QComboBox()
            kind.addItem("Wall (blocks fighters)", arena_scene.WALL)
            kind.addItem("Floor area", 1)
            if obj.id not in (arena_scene.WALL, 1, 2):
                kind.addItem("Special 0x%X (the arena's script uses it)" % obj.id, obj.id)
            kind.setCurrentIndex(max(0, kind.findData(obj.id if obj.id != 2 else 1)))
            kind.currentIndexChanged.connect(lambda i: self._set(obj, "id", kind.itemData(i)))
            self.pform.addRow("Kind", kind)
            a = np.array([(p[0], p[2]) for q in obj.quads for p in q])
            lo, hi = a.min(0), a.max(0)
            base = ([list(q) for q in obj.quads], (lo + hi) / 2, hi - lo)
            cx, cz = self._spin(base[1][0]), self._spin(base[1][1])
            wx = self._spin(base[2][0], 0.1, 500)
            wz = self._spin(base[2][1], 0.1, 500)
            pc = self._spin(100, 5, 2000, 5, " %")
            vals = (cx, cz, wx, wz, pc)
            for sp in vals:
                sp.valueChanged.connect(lambda _v, o=obj, b=base, vs=vals: self._vol_box(o, b, vs))
            self.pform.addRow("Middle x", cx)
            self.pform.addRow("Middle z", cz)
            self.pform.addRow("Width (x)", wx)
            self.pform.addRow("Depth (z)", wz)
            self.pform.addRow("Size", pc)
            ys = [p[1] for q in obj.quads for p in q]
            if max(ys) - min(ys) > 0.3:
                bot, top = self._spin(min(ys)), self._spin(max(ys))
                bot.valueChanged.connect(lambda v: self._wall_height(obj, v, None))
                top.valueChanged.connect(lambda v: self._wall_height(obj, None, v))
                self.pform.addRow("Bottom", bot)
                self.pform.addRow("Top", top)
            else:
                h = self._spin(ys[0])
                h.valueChanged.connect(lambda v: self._floor_height(obj, v))
                self.pform.addRow("Height", h)
        elif isinstance(obj, tuple) and obj[0] == "prefab":
            self.props.setTitle("Selected: zone of the death trap")
            lb = QtWidgets.QLabel("%s. Its zones belong to its script and can't be moved; Delete (or the button) "
                                  "takes the whole death trap out." % obj[1])
            lb.setWordWrap(True)
            self.pform.addRow(lb)
            b = QtWidgets.QPushButton("Remove this death trap")
            b.clicked.connect(self.view.delete_selected)
            self.pform.addRow(b)
        elif isinstance(obj, tuple) and obj[0] == "pickup":
            i = obj[1]
            pu = self.view.pickups[i] if i < len(self.view.pickups) else {}
            self.props.setTitle("Selected: pick-up weapon %s" % pu.get("name", ""))
            sx, sz = self._spin(float(pu.get("x", 0))), self._spin(float(pu.get("z", 0)))
            sx.valueChanged.connect(lambda v: self._pickup(i, "x", v))
            sz.valueChanged.connect(lambda v: self._pickup(i, "z", v))
            self.pform.addRow("x", sx)
            self.pform.addRow("z", sz)
            lb = QtWidgets.QLabel("Its other settings are on the Pick-up weapons tab.")
            lb.setWordWrap(True)
            self.pform.addRow(lb)
        elif isinstance(obj, tuple):
            k = obj[1]
            x, y, z = self.view.sd.spawns[k]
            self.props.setTitle("Selected: start point P%d" % k)
            sx, sz = self._spin(x), self._spin(z)
            sx.valueChanged.connect(lambda v: self._spawn(k, 0, v))
            sz.valueChanged.connect(lambda v: self._spawn(k, 2, v))
            self.pform.addRow("x", sx)
            self.pform.addRow("z", sz)

    def _pickup(self, i, axis, v):
        if i < len(self.view.pickups):
            self.view.pickups[i][axis] = round(float(v), 3)
            self.view.pickup_moved.emit(i)
            self.view.pickup_done.emit(i)
            self.view.update()

    def _vol_box(self, obj, base, vals):
        """place / resize a wall, ring wall or floor area from the panel: middle, width, depth, size %"""
        quads, c0, ext = base
        cx, cz, wx, wz, pc = (s.value() for s in vals)
        f = pc / 100.0
        sx = wx / ext[0] if ext[0] > 1e-6 else 1.0
        sz = wz / ext[1] if ext[1] > 1e-6 else 1.0
        obj.quads = [[(cx + (x - c0[0]) * sx * f, y, cz + (z - c0[1]) * sz * f) for x, y, z in q] for q in quads]
        self.view.update()
        self._changed()

    def _set(self, obj, attr, v):
        setattr(obj, attr, v)
        self.view.update()
        self._changed()

    def _wall_height(self, obj, bot, top):
        ys = [p[1] for q in obj.quads for p in q]
        lo, hi = min(ys), max(ys)
        nb = lo if bot is None else bot
        nt = hi if top is None else top
        obj.quads = [[(x, nb if abs(y - lo) < abs(y - hi) else nt, z) for x, y, z in q] for q in obj.quads]
        self._changed()

    def _floor_height(self, obj, v):
        obj.quads = [[(x, v, z) for x, _y, z in q] for q in obj.quads]
        self._changed()

    def _spawn(self, k, i, v):
        p = list(self.view.sd.spawns[k])
        p[i] = v
        self.view.sd.spawns[k] = tuple(p)
        self.view.update()
        self._changed()


# ====================================================================== Music
class MusicTab(QtWidgets.QWidget):
    edited = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pr = None
        self.own = QtWidgets.QRadioButton("The arena's own music (from the arena it was made from)")
        self.stock = QtWidgets.QRadioButton("Music of another arena:")
        self.file = QtWidgets.QRadioButton("Your own audio file (WAV, OGG, MP3, FLAC):")
        self.stock_box = QtWidgets.QComboBox()
        for n in project.STOCK_MUSIC:
            self.stock_box.addItem(n.upper(), n)
        self.path = QtWidgets.QLineEdit()
        self.path.setReadOnly(True)
        browse = QtWidgets.QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        self.play_btn = QtWidgets.QPushButton("Play")
        self.play_btn.clicked.connect(self._play)
        self.stop_btn = QtWidgets.QPushButton("Stop")
        note = QtWidgets.QLabel(
            "Your file loops for the whole fight. The game starts it the way it starts an arena's music, so the "
            "file takes the place of one stock arena's tune while your arena is loaded.")
        note.setWordWrap(True)
        for b in (self.own, self.stock, self.file):
            b.toggled.connect(self._save)
        self.stock_box.currentIndexChanged.connect(self._save)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.own)
        lay.addLayout(_row(self.stock, self.stock_box, "stretch"))
        lay.addLayout(_row(self.file, self.path, browse, self.play_btn, self.stop_btn))
        lay.addWidget(note)
        lay.addStretch(1)
        self.player = None
        self._loading = False

    def load(self, pr):
        self._loading = True
        self.pr = pr
        mu = pr.data["music"]
        has_own = pr.data["source"]["kind"] in ("stock", "mod")
        self.own.setEnabled(has_own)
        k = mu.get("kind")
        if k == "own" and has_own:
            self.own.setChecked(True)
        elif k == "file":
            self.file.setChecked(True)
        else:
            self.stock.setChecked(True)
        if mu.get("name") in project.STOCK_MUSIC:
            self.stock_box.setCurrentIndex(project.STOCK_MUSIC.index(mu["name"]))
        self.path.setText(mu.get("original", mu.get("file", "")))
        self._loading = False

    def _browse(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Music", "", "Audio (*.wav *.ogg *.mp3 *.flac *.m4a *.opus);;All files (*)")
        if not f or not self.pr:
            return
        ext = os.path.splitext(f)[1].lower()
        for old in os.listdir(self.pr.dir):
            if old.startswith("music."):
                os.remove(self.pr.path(old))
        shutil.copyfile(f, self.pr.path("music" + ext))
        self.pr.data["music"] = {"kind": "file", "file": "music" + ext, "original": os.path.basename(f),
                                 "borrow": "courtyard"}
        self.pr.save()
        self.load(self.pr)
        self.edited.emit()

    def _save(self, *_):
        if self._loading or not self.pr:
            return
        mu = dict(self.pr.data["music"])
        if self.own.isChecked():
            mu["kind"] = "own"
        elif self.stock.isChecked():
            mu["kind"], mu["name"] = "stock", self.stock_box.currentData()
        elif self.file.isChecked():
            if not mu.get("file"):
                self.stock.setChecked(True)
                return
            mu["kind"] = "file"
        self.pr.data["music"] = mu
        self.pr.save()
        self.edited.emit()

    def _play(self):
        if not self.pr or not self.pr.data["music"].get("file"):
            return
        sys.path.insert(0, os.path.join(project.HERE, "..", "editor", "app"))
        from sound_player import Player
        if not self.player:
            self.player = Player(self)
            self.stop_btn.clicked.connect(self.player.stop)
        self.player.play(self.pr.path(self.pr.data["music"]["file"]))


# ====================================================================== Sky
class SkyTab(QtWidgets.QWidget):
    """what is seen beyond the arena: nothing, a picture on a dome, or the sky of a stock arena"""
    edited = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        import arena_sky
        self.pr, self._loading = None, False
        self.none = QtWidgets.QRadioButton("No sky (black void, or whatever the arena's own model has)")
        self.stock = QtWidgets.QRadioButton("Sky of a Deception arena:")
        self.pic = QtWidgets.QRadioButton("Your own picture, wrapped round a dome:")
        self.box = QtWidgets.QComboBox()
        for name, pack in arena_sky.TEMPLATES:
            self.box.addItem(name, pack)
        self.path = QtWidgets.QLabel("")
        browse = QtWidgets.QPushButton("Choose picture...")
        browse.clicked.connect(self._browse)
        self.turn = QtWidgets.QSpinBox()
        self.turn.setRange(0, 359)
        self.turn.setSingleStep(15)
        self.turn.setSuffix(" deg")
        self.turn.setWrapping(True)
        self.spin = QtWidgets.QDoubleSpinBox()
        self.spin.setRange(-30, 30)
        self.spin.setSingleStep(0.5)
        self.spin.setSuffix(" deg/s")
        self.spin.setToolTip("The sky turns slowly round the arena (0 = still)")
        self.cl_kind = QtWidgets.QComboBox()
        self.cl_kind.addItem("No cloud layer", "none")
        self.cl_kind.addItem("Clouds made for you", "generated")
        self.cl_kind.addItem("Your own cloud picture (see-through where there is sky)", "picture")
        self.cl_cover = QtWidgets.QSpinBox()
        self.cl_cover.setRange(0, 100)
        self.cl_cover.setSuffix(" % cloudy")
        self.cl_speed = QtWidgets.QDoubleSpinBox()
        self.cl_speed.setRange(-60, 60)
        self.cl_speed.setSingleStep(0.5)
        self.cl_speed.setSuffix(" deg/s")
        self.cl_seed = QtWidgets.QSpinBox()
        self.cl_seed.setRange(1, 999)
        self.cl_seed.setPrefix("pattern ")
        cl_browse = QtWidgets.QPushButton("Choose cloud picture...")
        cl_browse.clicked.connect(self._browse_clouds)
        self.cl_path = QtWidgets.QLabel("")
        for w in (self.cl_cover, self.cl_seed):
            w.valueChanged.connect(self._save)
        self.cl_speed.valueChanged.connect(self._save)
        self.spin.valueChanged.connect(self._save)
        self.cl_kind.currentIndexChanged.connect(self._save)
        self.prev = QtWidgets.QLabel()
        self.prev.setFixedSize(512, 128)
        self.prev.setAlignment(QtCore.Qt.AlignCenter)
        self.prev.setStyleSheet("background:#222; border:1px solid #555")
        for w in (self.none, self.stock, self.pic):
            w.toggled.connect(self._save)
        self.box.currentIndexChanged.connect(self._save)
        self.turn.valueChanged.connect(self._save)
        note = QtWidgets.QLabel("The sky is added when the arena is built; the 3D view shows it too. A panorama "
                                "(twice as wide as high) fits the dome best: its left and right edges meet behind "
                                "the arena, its top edge is overhead.")
        note.setWordWrap(True)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.none)
        lay.addLayout(_row(self.stock, self.box, "stretch"))
        lay.addLayout(_row(self.pic, browse, self.path, "stretch"))
        lay.addLayout(_row(QtWidgets.QLabel("Turn the sky"), self.turn, "stretch"))
        lay.addLayout(_row(QtWidgets.QLabel("Keep turning it slowly"), self.spin, "stretch"))
        cbox = QtWidgets.QGroupBox("Moving clouds (a see-through layer in front of the sky, drifting round)")
        cl = QtWidgets.QVBoxLayout(cbox)
        cl.addLayout(_row(self.cl_kind, "stretch"))
        cl.addLayout(_row(self.cl_cover, self.cl_seed, QtWidgets.QLabel("drift"), self.cl_speed, "stretch"))
        cl.addLayout(_row(cl_browse, self.cl_path, "stretch"))
        lay.addWidget(cbox)
        lay.addWidget(self.prev)
        lay.addWidget(note)
        lay.addStretch(1)

    def load(self, pr):
        self._loading = True
        self.pr = pr
        sk = pr.data.get("sky") or {"kind": "none"}
        {"stock": self.stock, "picture": self.pic}.get(sk.get("kind"), self.none).setChecked(True)
        i = self.box.findData(sk.get("pack"))
        if i >= 0:
            self.box.setCurrentIndex(i)
        self.turn.setValue(int(sk.get("turn", 0) or 0))
        self.spin.setValue(float(sk.get("spin", 0) or 0))
        cl = sk.get("clouds") or {}
        self.cl_kind.setCurrentIndex(max(0, self.cl_kind.findData(cl.get("kind", "none"))))
        self.cl_cover.setValue(int(round(100 * float(cl.get("cover", 0.5)))))
        self.cl_speed.setValue(float(cl.get("speed", 2.0)))
        self.cl_seed.setValue(int(cl.get("seed", 1)))
        self.cl_path.setText(cl.get("original", ""))
        self.path.setText(sk.get("original", ""))
        self._preview()
        self._loading = False

    def _preview(self):
        sk = self.pr.data.get("sky") or {} if self.pr else {}
        p = self.pr.path(sk["file"]) if self.pr and sk.get("kind") == "picture" and sk.get("file") else None
        if p and os.path.exists(p):
            self.prev.setPixmap(QtGui.QPixmap(p).scaled(512, 128, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))
        else:
            self.prev.setText("(the 3D view shows the sky)" if sk.get("kind") == "stock" else "no picture")

    def _browse(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Sky picture", "", "Pictures (*.png *.jpg *.jpeg *.bmp)")
        if not f or not self.pr:
            return
        from PIL import Image
        Image.open(f).convert("RGBA").save(self.pr.path("sky.png"))
        sk = dict(self.pr.data.get("sky") or {})
        sk.update(kind="picture", file="sky.png", original=os.path.basename(f))
        self.pr.data["sky"] = sk
        self.pr.save()
        self.load(self.pr)
        self.edited.emit()

    def _browse_clouds(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Cloud picture (see-through where there is sky)", "",
                                                     "Pictures (*.png)")
        if not f or not self.pr:
            return
        from PIL import Image
        Image.open(f).convert("RGBA").save(self.pr.path("clouds.png"))
        sk = dict(self.pr.data.get("sky") or {"kind": "none"})
        cl = dict(sk.get("clouds") or {})
        cl.update(kind="picture", file="clouds.png", original=os.path.basename(f))
        sk["clouds"] = cl
        self.pr.data["sky"] = sk
        self.pr.save()
        self.load(self.pr)
        self.edited.emit()

    def _save(self, *_):
        if self._loading or not self.pr:
            return
        sk = dict(self.pr.data.get("sky") or {})
        if self.pic.isChecked():
            if not sk.get("file"):
                self._browse()
                if not (self.pr.data.get("sky") or {}).get("file"):
                    self._loading = True
                    self.none.setChecked(True)
                    self._loading = False
                    sk["kind"] = "none"
                else:
                    return
            else:
                sk["kind"] = "picture"
        elif self.stock.isChecked():
            sk["kind"], sk["pack"] = "stock", self.box.currentData()
        else:
            sk["kind"] = "none"
        sk["turn"] = self.turn.value()
        sk["spin"] = self.spin.value()
        cl = dict(sk.get("clouds") or {})
        cl.update(kind=self.cl_kind.currentData(), cover=self.cl_cover.value() / 100.0, speed=self.cl_speed.value(),
                  seed=self.cl_seed.value())
        if cl["kind"] == "picture" and not cl.get("file"):
            cl["kind"] = "none"
        sk["clouds"] = cl
        self.pr.data["sky"] = sk
        self.pr.save()
        self._preview()
        self.edited.emit()


# ====================================================================== Death traps
class TrapsTab(QtWidgets.QWidget):
    """Deception's own death traps (the lion of the Lower Mines, ...) copied into the arena with their models"""
    about_to_change = QtCore.Signal()  # save unsaved model / layout edits first
    changed = QtCore.Signal()          # the scene changed (parts added / removed): reload it

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pr, self._cat = None, None
        self.avail = QtWidgets.QTreeWidget()
        self.avail.setHeaderLabels(["Death trap", "From arena", "Where"])
        self.avail.setRootIsDecorated(False)
        self.avail.currentItemChanged.connect(self._show)
        self.untested = QtWidgets.QCheckBox("Show untested traps (may not work, may crash the game)")
        self.untested.toggled.connect(self._fill)
        self.add = QtWidgets.QPushButton("Add to the arena")
        self.add.clicked.connect(self._add)
        self.have = QtWidgets.QListWidget()
        self.rem = QtWidgets.QPushButton("Remove")
        self.rem.clicked.connect(self._remove)
        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        rules = QtWidgets.QLabel(
            "A death trap comes with its script, its models, effects and animations, at the place it has in its "
            "own arena (the Layout tab shows its zones in red). Build your arena around it. All traps of one arena "
            "must come from the same Deception arena. Traps can be added to new arenas and imported models; an "
            "arena copied from a Deception arena already has that arena's own traps.")
        rules.setWordWrap(True)
        left = QtWidgets.QVBoxLayout()
        left.addWidget(QtWidgets.QLabel("Available"))
        left.addWidget(self.avail, 1)
        left.addWidget(self.untested)
        left.addWidget(self.note)
        left.addLayout(_row(self.add, "stretch"))
        right = QtWidgets.QVBoxLayout()
        right.addWidget(QtWidgets.QLabel("In this arena"))
        right.addWidget(self.have, 1)
        right.addLayout(_row(self.rem, "stretch"))
        h = QtWidgets.QHBoxLayout()
        h.addLayout(left, 3)
        h.addLayout(right, 2)
        fl = QtWidgets.QGroupBox("Floor height")
        self.floor = QtWidgets.QDoubleSpinBox()
        self.floor.setRange(-100, 100)
        self.floor.setDecimals(2)
        self.floor.setSingleStep(0.25)
        self.floor.setSuffix(" m")
        self.floor_apply = QtWidgets.QPushButton("Move my arena to this height")
        self.floor_apply.clicked.connect(lambda: self._set_floor(self.floor.value()))
        self.floor_trap = QtWidgets.QPushButton("Use the trap's floor height")
        self.floor_trap.clicked.connect(self._use_trap_floor)
        self.floor_note = QtWidgets.QLabel("")
        self.floor_note.setWordWrap(True)
        fv = QtWidgets.QVBoxLayout(fl)
        fv.addLayout(_row(QtWidgets.QLabel("Your arena's floor:"), self.floor, self.floor_apply, self.floor_trap,
                          "stretch"))
        fv.addWidget(self.floor_note)
        # a death trap's models can't move (its script, zones and camera only work at its own place): the
        # arena moves around it instead
        fit = QtWidgets.QGroupBox("Fit the trap into your arena")
        self.mx, self.mz = (self._mspin() for _ in range(2))
        self.mturn = QtWidgets.QComboBox()
        for d in (0, 90, 180, 270):
            self.mturn.addItem("%d deg" % d, d)
        self.move_btn = QtWidgets.QPushButton("Move my arena")
        self.move_btn.setToolTip("Moves (and turns) your models, walls, floors, trap zones and start points; the "
                                 "death traps stay where they are")
        self.move_btn.clicked.connect(self._move_arena)
        self.moved_note = QtWidgets.QLabel("")
        self.moved_note.setWordWrap(True)
        self.moved_note.setStyleSheet("color: #ff9060")
        self.fix_btn = QtWidgets.QPushButton("Put the trap back (keep its spot on your map)")
        self.fix_btn.setToolTip("Puts the trap's models back where its script needs them and moves your arena by "
                                "the same amount, so the trap stays at the spot of your map where you put it")
        self.fix_btn.clicked.connect(self._fix_trap)
        mv = QtWidgets.QVBoxLayout(fit)
        mv.addWidget(QtWidgets.QLabel(
            "A death trap's models stay where its script, zones and camera expect them. To have the trap at another "
            "spot of your map, move your arena instead: the trap keeps its place and your map moves around it."))
        mv.addLayout(_row(QtWidgets.QLabel("Move by x"), self.mx, QtWidgets.QLabel("z"), self.mz,
                          QtWidgets.QLabel("turn"), self.mturn, self.move_btn, "stretch"))
        mv.addWidget(self.moved_note)
        mv.addLayout(_row(self.fix_btn, "stretch"))
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(rules)
        lay.addLayout(h, 1)
        lay.addWidget(fit)
        lay.addWidget(fl)

    ASK = True          # tests switch the question off

    def _mspin(self):
        s = QtWidgets.QDoubleSpinBox()
        s.setRange(-500, 500)
        s.setDecimals(2)
        s.setSingleStep(0.5)
        s.setSuffix(" m")
        return s

    def _move_arena(self):
        if not self.pr:
            return
        dx, dz, turn = self.mx.value(), self.mz.value(), self.mturn.currentData()
        if not dx and not dz and not turn:
            return
        self.about_to_change.emit()
        try:
            project.move_arena(self.pr, dx, 0.0, dz, turn, log=lambda *a: None)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Move my arena", str(e))
            return
        self.mx.setValue(0)
        self.mz.setValue(0)
        self.mturn.setCurrentIndex(0)
        self._floor_status()
        self.changed.emit()

    def _fix_trap(self):
        if not self.pr:
            return
        self.about_to_change.emit()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            project.fix_prefabs(self.pr, log=lambda *a: None)
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "Death traps", str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self._fill()
        self.changed.emit()

    def _floor_status(self):
        if not self.pr:
            return
        try:
            moved = project.prefab_moved(self.pr)
        except Exception:
            moved = []
        self.fix_btn.setVisible(bool(moved))
        self.moved_note.setVisible(bool(moved))
        if moved:
            self.moved_note.setText("%d model(s) of the death trap were moved away from their place, so the trap "
                                    "can't go off. Put the trap back to fix it." % len(moved))
        has = bool((self.pr.data.get("prefabs") or {}).get("traps"))
        for wdg in (self.mx, self.mz, self.mturn, self.move_btn):
            wdg.setEnabled(has)
        cur = project.floor_height(self.pr)
        self.floor.blockSignals(True)
        self.floor.setValue(cur)
        self.floor.blockSignals(False)
        tf = project.prefab_floor(self.pr)
        self.floor_trap.setEnabled(tf is not None and abs(tf - cur) > 0.01 and self.add.isEnabled())
        if tf is None:
            self.floor_note.setText("Moves your models, walls, floors, trap zones and start points up or down "
                                    "together. Only needed for death traps whose arena has a raised floor.")
        elif abs(tf - cur) > 0.01:
            self.floor_note.setText("The trap's arena has its floor at %.2f m, yours is at %.2f m: the trap's zones "
                                    "are above or below your floor and never go off. Use \"Use the trap's floor "
                                    "height\" to move your arena there." % (tf, cur))
        else:
            self.floor_note.setText("Your floor is at the trap's floor height (%.2f m)." % tf)

    def _set_floor(self, h):
        if not self.pr:
            return
        self.about_to_change.emit()
        try:
            project.set_floor_height(self.pr, h, log=lambda *a: None)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Floor height", str(e))
            return
        self._floor_status()
        self.changed.emit()

    def _use_trap_floor(self):
        tf = project.prefab_floor(self.pr) if self.pr else None
        if tf is not None:
            self._set_floor(tf)

    def catalogue(self):
        if self._cat is None and self.pr:
            import arena_prefab
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                self._cat = arena_prefab.catalogue(project.art_dir(self.pr.game))
            except Exception:
                import traceback
                traceback.print_exc()
                self._cat = []
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
        return self._cat or []

    def load(self, pr):
        self.pr = pr
        self._fill()

    def _fill(self, *_):
        import arena_prefab
        self.avail.clear()
        self.have.clear()
        if not self.pr:
            return
        for pack, title, tid, name, c in self.catalogue():
            tested = (pack, tid) in arena_prefab.TESTED
            if not tested and not self.untested.isChecked():
                continue
            it = QtWidgets.QTreeWidgetItem([name if tested else name + " (untested)", title.title(),
                                            "%.0f, %.0f, %.0f" % c])
            it.setData(0, QtCore.Qt.UserRole, (pack, tid))
            self.avail.addTopLevelItem(it)
        for k in range(3):
            self.avail.resizeColumnToContents(k)
        pf = self.pr.data.get("prefabs") or {}
        for tid in pf.get("traps", []):
            it = QtWidgets.QListWidgetItem("%s (%s)" % (pf.get("names", {}).get(tid, tid), pf["source"]))
            it.setData(QtCore.Qt.UserRole, tid)
            self.have.addItem(it)
        ok = self.pr.data["source"]["kind"] in ("new", "model")
        self.add.setEnabled(ok)
        for wdg in (self.floor, self.floor_apply, self.floor_trap):
            wdg.setEnabled(ok)
        self._floor_status()
        if not ok:
            self.note.setText("This arena is a copy of another arena and keeps that arena's own traps.")
        elif self.note.text().startswith("This arena is a copy"):
            self.note.setText("")

    def _show(self, it, _prev=None):
        import arena_prefab
        if not it:
            return
        key = it.data(0, QtCore.Qt.UserRole)
        txt = arena_prefab.TESTED.get(key) or arena_prefab.NOT_YET.get(key, "Not tested in an editor arena yet.")
        try:
            zl = arena_prefab.describe_zones(project.art_dir(self.pr.game), *key) if self.pr else []
        except Exception:
            zl = []
        if zl:
            txt += "\n\nZones (the game's own trap areas):\n" + "\n".join("  " + z for z in zl)
        self.note.setText(txt)

    def _add(self):
        it = self.avail.currentItem()
        if not it or not self.pr:
            return
        pack, tid = it.data(0, QtCore.Qt.UserRole)
        title = it.text(1)
        self.about_to_change.emit()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            project.add_prefab(self.pr, pack, tid, log=lambda *a: None)
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "Death traps", str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self._fill()
        self.changed.emit()
        tf = project.prefab_floor(self.pr)
        cur = project.floor_height(self.pr)
        if tf is not None and abs(tf - cur) > 0.01 and (not self.ASK or QtWidgets.QMessageBox.question(
                self, "Floor height",
                "%s has its floor at %.2f m and your arena's floor is at %.2f m, so the trap would never go off.\n\n"
                "Move your arena (models, walls, floors, zones, start points) to %.2f m?" % (
                    title, tf, cur, tf)) == QtWidgets.QMessageBox.Yes):
            self._set_floor(tf)

    def _remove(self):
        it = self.have.currentItem()
        if not it or not self.pr:
            return
        self.about_to_change.emit()
        project.remove_prefab(self.pr, it.data(QtCore.Qt.UserRole))
        self._fill()
        self.changed.emit()


# ====================================================================== Picture
class PictureTab(QtWidgets.QWidget):
    edited = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pr = None
        self.img = QtWidgets.QLabel()
        self.img.setFixedSize(512, 256)
        self.img.setAlignment(QtCore.Qt.AlignCenter)
        self.img.setStyleSheet("background:#222; border:1px solid #555")
        self.src = QtWidgets.QLabel("")
        pick = QtWidgets.QPushButton("Choose picture...")
        pick.clicked.connect(self._pick)
        reset = QtWidgets.QPushButton("Use test_arena.png")
        reset.clicked.connect(self._reset)
        note = QtWidgets.QLabel("The arena select screen shows this picture (scaled to 512 x 256). Without one the "
                                "game folder's test_arena.png is used.")
        note.setWordWrap(True)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.img)
        lay.addWidget(self.src)
        lay.addLayout(_row(pick, reset, "stretch"))
        lay.addWidget(note)
        lay.addStretch(1)

    def load(self, pr):
        self.pr = pr
        p = pr.picture()
        if p:
            self.img.setPixmap(QtGui.QPixmap(p).scaled(512, 256, QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation))
            self.src.setText("Picture: %s" % ("your own" if p == pr.path("picture.png") else os.path.basename(p) + " (default)"))
        else:
            self.img.setText("no picture")
            self.src.setText("No picture, and no test_arena.png in the game folder.")

    def _pick(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Arena picture", "", "Pictures (*.png *.jpg *.jpeg *.bmp)")
        if not f or not self.pr:
            return
        from PIL import Image
        Image.open(f).convert("RGBA").save(self.pr.path("picture.png"))
        self.load(self.pr)
        self.edited.emit()

    def _reset(self):
        if self.pr and os.path.exists(self.pr.path("picture.png")):
            os.remove(self.pr.path("picture.png"))
        self.load(self.pr)
        self.edited.emit()


# ====================================================================== Script
class ScriptTab(QtWidgets.QWidget):
    edited = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pr = None
        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["When", "Value", "Do", "Values"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 260)
        self.table.setColumnWidth(2, 260)
        add = QtWidgets.QPushButton("Add event")
        add.clicked.connect(lambda: self._add_row({"when": "round_start", "do": "sound", "args": ["0x99"]}))
        rem = QtWidgets.QPushButton("Remove event")
        rem.clicked.connect(self._remove)
        self.table.itemChanged.connect(self._save)
        help_ = QtWidgets.QLabel(
            "Zones are numbered in the order of the Layout tab's trap zones (0 = first). Part ids (hex) are shown in "
            "the 3D view's part list.")
        help_.setWordWrap(True)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel("<b>Events</b>"))
        lay.addWidget(self.table, 1)
        lay.addLayout(_row(add, rem, "stretch"))
        lay.addWidget(help_)
        self._loading = False

    def load(self, pr):
        self._loading = True
        self.pr = pr
        self.table.setRowCount(0)
        for e in pr.data["events"]:
            self._add_row(e, save=False)
        self._loading = False

    def _combo(self, table, sel):
        c = QtWidgets.QComboBox()
        for k, label in table.items():
            c.addItem(label, k)
        c.setCurrentIndex(max(0, c.findData(sel)))
        c.currentIndexChanged.connect(self._save)
        return c

    def _add_row(self, e, save=True):
        r = self.table.rowCount()
        self._loading, was = True, self._loading
        self.table.insertRow(r)
        self.table.setCellWidget(r, 0, self._combo(project.EVENT_WHEN, e.get("when")))
        self.table.setItem(r, 1, QtWidgets.QTableWidgetItem(" ".join(str(a) for a in e.get("when_args", []))))
        self.table.setCellWidget(r, 2, self._combo(project.EVENT_DO, e.get("do")))
        self.table.setItem(r, 3, QtWidgets.QTableWidgetItem(" ".join(str(a) for a in e.get("args", []))))
        self._loading = was
        if save:
            self._save()

    def _remove(self):
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)
            self._save()

    def _save(self, *_):
        if self._loading or not self.pr:
            return
        ev = []
        for r in range(self.table.rowCount()):
            it1, it3 = self.table.item(r, 1), self.table.item(r, 3)
            ev.append({"when": self.table.cellWidget(r, 0).currentData(), "when_args": (it1.text() if it1 else "").split(),
                       "do": self.table.cellWidget(r, 2).currentData(), "args": (it3.text() if it3 else "").split()})
        self.pr.data["events"] = ev
        self.pr.save()
        self.edited.emit()


# ====================================================================== Build
class BuildTab(QtWidgets.QWidget):
    edited = QtCore.Signal()
    built = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pr = None
        self.name = QtWidgets.QLineEdit()
        self.name.setMaxLength(31)
        self.version, self.author = QtWidgets.QLineEdit(), QtWidgets.QLineEdit()
        self.desc = QtWidgets.QLineEdit()
        for w in (self.name, self.version, self.author, self.desc):
            w.editingFinished.connect(self._save)
        form = QtWidgets.QFormLayout()
        form.addRow("Arena name (select screen)", self.name)
        form.addRow("Version", self.version)
        form.addRow("Author", self.author)
        form.addRow("Description", self.desc)
        self.checks = QtWidgets.QListWidget()
        check = QtWidgets.QPushButton("Check")
        check.clicked.connect(self.run_check)
        self.build_btn = QtWidgets.QPushButton("Build and install")
        self.build_btn.clicked.connect(self.run_build)
        self.enabled = QtWidgets.QCheckBox("Arena switched on in the game")
        self.enabled.toggled.connect(self._toggle)
        zipb = QtWidgets.QPushButton("Export .zip...")
        zipb.clicked.connect(self._zip)
        play = QtWidgets.QPushButton("Start the game")
        play.clicked.connect(self._play)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(QtWidgets.QLabel("Checks"))
        lay.addWidget(self.checks, 1)
        lay.addLayout(_row(check, self.build_btn, self.enabled, "stretch", zipb, play))
        lay.addWidget(self.log, 1)

    def load(self, pr):
        self.pr = pr
        m = pr.data["mod"]
        self.name.setText(pr.data["name"])
        self.version.setText(m.get("version", "1.0"))
        self.author.setText(m.get("author", ""))
        self.desc.setText(m.get("description", ""))
        inst = os.path.isdir(os.path.join(project.mods_dir(pr.game), pr.mod_id))
        self.enabled.blockSignals(True)
        self.enabled.setEnabled(inst)
        self.enabled.setChecked(inst and project.is_enabled(pr.game, pr.mod_id))
        self.enabled.blockSignals(False)
        self.run_check()

    def _save(self):
        if not self.pr:
            return
        self.pr.data["name"] = self.name.text().strip().upper()
        self.pr.data["mod"] = {"version": self.version.text().strip() or "1.0", "author": self.author.text().strip(),
                               "description": self.desc.text().strip()}
        self.pr.save()
        self.edited.emit()

    def run_check(self):
        self.checks.clear()
        if not self.pr:
            return
        probs = project.check(self.pr)
        for lv, t in probs:
            it = QtWidgets.QListWidgetItem(("Error: " if lv == "error" else "Note: ") + t)
            it.setForeground(QtGui.QColor(255, 110, 110) if lv == "error" else QtGui.QColor(240, 200, 90))
            self.checks.addItem(it)
        if not probs:
            self.checks.addItem("Everything looks fine.")
        return probs

    def run_build(self):
        if not self.pr:
            return
        self._save()
        self.window().save_all()
        self.log.clear()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            mod = project.build(self.pr, log=self.log.appendPlainText)
            project.set_enabled(self.pr.game, self.pr.mod_id, True)
            self.log.appendPlainText("Installed as mods/%s. Start the game, Versus or Practice: the arena is at the end "
                                     "of the arena list." % os.path.basename(mod))
        except Exception as e:
            import traceback
            self.log.appendPlainText("Build failed: %s\n%s" % (e, traceback.format_exc()))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.load(self.pr)
        self.built.emit()

    def _toggle(self, on):
        if self.pr:
            project.set_enabled(self.pr.game, self.pr.mod_id, on)

    def _zip(self):
        if not self.pr:
            return
        f, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export arena", self.pr.mod_id + ".zip", "Zip (*.zip)")
        if f:
            try:
                self.log.appendPlainText("Wrote " + project.export_zip(self.pr, f))
            except Exception as e:
                self.log.appendPlainText("Export failed: %s" % e)

    def _play(self):
        if not self.pr:
            return
        sys.path.insert(0, os.path.join(project.HERE, "..", "editor"))
        import build as char_build
        try:
            char_build.start_game(self.pr.game)
            self.log.appendPlainText("Game started.")
        except Exception as e:
            self.log.appendPlainText("Can't start the game: %s" % e)
