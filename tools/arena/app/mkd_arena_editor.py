#!/usr/bin/env python3
"""MKD Arena Editor (Windows and Linux). Python 3 + PySide6 + numpy + PyOpenGL + Pillow.

usage: mkd_arena_editor.py [--game <folder with orig/mkd>] [--screenshot <out.png> [project] [view|layout|music|sky|picture|script|build] [part key]]

Projects live in <game>/arena_projects/<id>/ (tools/arena/project.py); "Build and install" makes mods/arena_ed_<id>.
"""
import os
import subprocess
import sys
import traceback

from PySide6 import QtCore, QtGui, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]
import arena_scene   # noqa: E402
import project       # noqa: E402
from tabs import BuildTab, LayoutTab, ModelPanel, MusicTab, PictureTab, ScriptTab, SkyTab, TrapsTab   # noqa: E402
from view3d import View3D   # noqa: E402
from extras_tabs import (LightingTab, MotionDialog, PropsTab, WeaponsTab, pickup_preview, pickup_spots,   # noqa: E402
                         props_preview, props_spots)
from undo_history import History   # noqa: E402

APP = "MKD Arena Editor"


def guess_game_dir():
    cands = [os.environ.get("MKD_DATA_DIR", "")]
    d = HERE
    for _ in range(6):
        cands.append(d)
        d = os.path.dirname(d)
    cands.append(QtCore.QSettings("mkdecomp", "arena_editor").value("game_dir", ""))
    for c in cands:
        if c and os.path.isdir(os.path.join(c, "orig", "mkd")):
            return c
    return ""


class NewDialog(QtWidgets.QDialog):
    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New arena")
        self.game = game
        self.src = QtWidgets.QComboBox()
        self.src.addItem("Empty floor (build it in Blender or import a model later)", "new")
        self.src.addItem("A 3D model (OBJ or glTF .glb)...", "model")
        for title, ssf, mko in project.stock_arenas(game):
            self.src.addItem("Copy of %s (Deception)" % title, "stock:" + ssf)
        for title, mod, ini, _k in project.mod_arenas(game):
            self.src.addItem("Copy of %s (mod %s)" % (title, mod), "mod:" + ini)
        self.name = QtWidgets.QLineEdit()
        self.name.setPlaceholderText("e.g. MY ARENA")
        self.model = ""
        form = QtWidgets.QFormLayout(self)
        form.addRow("Start from", self.src)
        form.addRow("Arena name", self.name)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.resize(560, 120)

    def _ok(self):
        if not self.name.text().strip():
            QtWidgets.QMessageBox.warning(self, APP, "Give the arena a name.")
            return
        if self.src.currentData() == "model":
            f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "3D model", "", "Models (*.obj *.glb)")
            if not f:
                return
            self.model = f
        self.accept()

    def source(self):
        return self.model if self.src.currentData() == "model" else self.src.currentData()


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, game):
        super().__init__()
        self.setWindowTitle(APP)
        self.resize(1360, 860)
        self.game = game
        self.pr, self.sd = None, None
        self.list = QtWidgets.QListWidget()
        self.list.currentItemChanged.connect(self._pick)
        new = QtWidgets.QPushButton("New arena...")
        new.clicked.connect(self.new_project)
        rem = QtWidgets.QPushButton("Delete...")
        rem.clicked.connect(self.delete_project)
        folder = QtWidgets.QPushButton("Open folder")
        folder.clicked.connect(self.open_folder)
        reload_ = QtWidgets.QPushButton("Reload model")
        reload_.setToolTip("After editing scene.glb in Blender")
        reload_.clicked.connect(self.reload_scene)
        blender = QtWidgets.QPushButton("Edit in Blender")
        blender.clicked.connect(self.open_blender)
        imp = QtWidgets.QPushButton("Replace model...")
        imp.setToolTip("Make the arena's model from an OBJ / glTF file (collision and traps are kept)")
        imp.clicked.connect(self.replace_model)
        left = QtWidgets.QVBoxLayout()
        left.addWidget(QtWidgets.QLabel("Arena projects"))
        left.addWidget(self.list, 1)
        for row in ((new, rem), (folder, reload_), (blender, imp)):
            h = QtWidgets.QHBoxLayout()
            for b in row:
                h.addWidget(b)
            left.addLayout(h)
        self.game_lbl = QtWidgets.QLabel()
        self.game_lbl.setWordWrap(True)
        gbtn = QtWidgets.QPushButton("Game folder...")
        gbtn.clicked.connect(self.choose_game)
        left.addWidget(self.game_lbl)
        left.addWidget(gbtn)
        lw = QtWidgets.QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(300)

        self.view = View3D()
        vtab = QtWidgets.QWidget()
        vl = QtWidgets.QVBoxLayout(vtab)
        self.cb_model, self.cb_col, self.cb_trap = (QtWidgets.QCheckBox(t) for t in ("Model", "Collision", "Traps"))
        for cb, attr in ((self.cb_model, "show_model"), (self.cb_col, "show_col"), (self.cb_trap, "show_traps")):
            cb.setChecked(True)
            cb.toggled.connect(lambda on, a=attr: (setattr(self.view, a, on), self.view.update()))
        h = QtWidgets.QHBoxLayout()
        for w in (self.cb_model, self.cb_col, self.cb_trap):
            h.addWidget(w)
        self.view_info = QtWidgets.QLabel("")
        h.addStretch(1)
        h.addWidget(self.view_info)
        vl.addLayout(h)
        self.parts = QtWidgets.QListWidget()
        self.parts.setMaximumWidth(260)
        self.parts.itemChanged.connect(self._part_toggled)
        self.parts.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.parts.itemSelectionChanged.connect(self._parts_selected)
        self.model_panel = ModelPanel()
        self.model_panel.changed.connect(self._model_edited)
        self.view.picked.connect(self._view_picked)
        self.view.edited.connect(self._model_edited)
        self.view.delete_requested.connect(lambda: self._delete_models() or self._remove_parts())
        self.view.marker_picked.connect(self._marker_picked)
        self.view.marker_deleted.connect(self._marker_deleted)
        self.model_panel.remove_hook = self._delete_models
        self.marker_box = QtWidgets.QGroupBox("Picked: nothing")
        mb = QtWidgets.QHBoxLayout(self.marker_box)
        self.marker_del = QtWidgets.QPushButton("Delete")
        self.marker_del.clicked.connect(self.view.delete_marker)
        self.marker_edit = QtWidgets.QPushButton("Edit on the Layout tab")
        self.marker_edit.clicked.connect(self._marker_to_layout)
        mb.addWidget(self.marker_del)
        mb.addWidget(self.marker_edit)
        self.marker_box.hide()
        self.view.game = self.game
        save3d = QtWidgets.QPushButton("Save changes")
        save3d.setToolTip("Writes moved / turned / resized / removed models (and the layout) into scene.glb")
        save3d.clicked.connect(self.save_all)
        pv = QtWidgets.QVBoxLayout()
        pv.addWidget(QtWidgets.QLabel("Parts (untick = hide here;\nclick = pick, shown in red)"))
        pv.addWidget(self.parts, 1)
        pv.addWidget(self.model_panel)
        pv.addWidget(self.marker_box)
        pv.addWidget(save3d)
        hv = QtWidgets.QHBoxLayout()
        hv.addWidget(self.view, 1)
        hv.addLayout(pv)
        vl.addLayout(hv, 1)
        vl.addWidget(QtWidgets.QLabel("Left drag: turn   Right drag: move   Wheel: zoom   W A S D Q E: move around   "
                                      "Click: pick a model   Ctrl+drag: move it (Ctrl+Shift: up/down)   "
                                      "Ctrl+wheel: turn it   Shift+wheel: resize it   Click a pick-up weapon or prop: arrows move it   "
                                      "Ctrl+Z / Ctrl+Y: undo / redo"))
        self.layout_tab = LayoutTab()
        self.music_tab = MusicTab()
        self.sky_tab = SkyTab()
        self.sky_tab.edited.connect(self._sky_changed)
        self.picture_tab = PictureTab()
        self.traps_tab = TrapsTab()
        self.traps_tab.about_to_change.connect(self.save_all)
        self.traps_tab.changed.connect(lambda: self.pr and self._load(self.pr.id, keep_view=True))
        self.script_tab = ScriptTab()
        self.light_tab = LightingTab()
        self.light_tab.edited.connect(self._extras_changed)
        self.weapons_tab = WeaponsTab()
        self.weapons_tab.edited.connect(self._extras_changed)
        self.props_tab = PropsTab()
        self.props_tab.edited.connect(self._extras_changed)
        self.view.weapon_moved.connect(self._weapon_moved)
        self.view.weapon_done.connect(self._weapon_done)
        self.view.weapon_turned.connect(self._weapon_turned)
        self.view.weapon_picked.connect(self._movable_picked)
        self.layout_tab.view.pickup_moved.connect(lambda i: self._weapon_moved(i, None, None, None))
        self.layout_tab.view.pickup_done.connect(self._weapon_done)
        self.model_panel.motion_hook = self._motion
        self.build_tab = BuildTab()
        self.layout_tab.edited.connect(lambda: (self.view.update(), self.model_panel.refresh()))
        self.layout_tab.save_requested.connect(self.save_all)
        self.layout_tab.models_picked.connect(lambda: self._sync_selection())
        self.layout_tab.model_panel.remove_hook = self._delete_models
        self.layout_tab.view.remove_hook = self._delete_models
        self.layout_tab.view.remove_trap_hook = self._remove_trap_named
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(vtab, "3D view")
        self.tabs.addTab(self.layout_tab, "Layout")
        self.tabs.addTab(self.traps_tab, "Death traps")
        self.tabs.addTab(self.music_tab, "Music")
        self.tabs.addTab(self.sky_tab, "Sky")
        self.tabs.addTab(self.light_tab, "Lighting")
        self.tabs.addTab(self.weapons_tab, "Pick-up weapons")
        self.tabs.addTab(self.props_tab, "Props")
        self.tabs.addTab(self.picture_tab, "Picture")
        self.tabs.addTab(self.script_tab, "Script")
        self.tabs.addTab(self.build_tab, "Build")
        self.tabs.currentChanged.connect(self._tab_changed)
        split = QtWidgets.QSplitter()
        split.addWidget(lw)
        split.addWidget(self.tabs)
        split.setStretchFactor(1, 1)
        self.setCentralWidget(split)
        # Ctrl+Z / Ctrl+Y (also Ctrl+Shift+Z): undo_history.py
        self.history, self._restoring = History(), False
        for keys, fn in (((QtGui.QKeySequence.Undo,), lambda: self.undo(-1)),
                         ((QtGui.QKeySequence.Redo, "Ctrl+Y", "Ctrl+Shift+Z"), lambda: self.undo(1))):
            for k in keys:
                sc = QtGui.QShortcut(QtGui.QKeySequence(k), self)
                sc.setContext(QtCore.Qt.WindowShortcut)
                sc.activated.connect(fn)
        QtWidgets.QApplication.instance().installEventFilter(self)
        self._hist_timer = QtCore.QTimer(self)
        self._hist_timer.timeout.connect(self._hist_tick)
        self._hist_timer.start(400)
        self.refresh()

    # ------------------------------------------------------------- undo / redo
    def eventFilter(self, obj, ev):
        """Ctrl+Z / Ctrl+Y in a number box (move x, turn...) is the editor's undo, not the box's own text undo"""
        if ev.type() == QtCore.QEvent.ShortcutOverride and ev.modifiers() & QtCore.Qt.ControlModifier and \
                ev.key() in (QtCore.Qt.Key_Z, QtCore.Qt.Key_Y):
            w = obj if isinstance(obj, QtWidgets.QWidget) else None
            while w is not None and not isinstance(w, QtWidgets.QAbstractSpinBox):
                w = w.parentWidget()
            if isinstance(w, QtWidgets.QAbstractSpinBox):
                ev.ignore()
                return True
        return super().eventFilter(obj, ev)

    def _hist_state(self):
        return self.history.state(self.pr, self.sd, self.layout_tab.dirty)

    def _hist_tick(self):
        if self._restoring or not self.pr or QtWidgets.QApplication.mouseButtons() != QtCore.Qt.NoButton:
            return
        try:
            self.history.record(self._hist_state())
        except Exception:
            traceback.print_exc()

    def undo(self, delta):
        """delta -1 = Ctrl+Z, +1 = Ctrl+Y"""
        if not self.pr or self._restoring:
            return
        self._hist_tick()                   # a change made in the last 0.4 s counts first
        st = self.history.go(delta)
        if st is None:
            self.statusBar().showMessage("Nothing to %s." % ("undo" if delta < 0 else "redo"), 2500)
            return
        self._restoring = True
        try:
            reload = self.history.restore_files(self.pr, st)
            if reload:
                self._load(self.pr.id, keep_view=True)
            self.history.after_reload(self.pr, st)
            if self.sd:
                History.apply_scene(self.sd, st)
            self.layout_tab.dirty = st["dirty"]
            self.view.set_weapon(None, emit=False)
            if self.view.marker is not None:
                self.view.set_marker(None)
            lv = self.layout_tab.view
            lv.sel = None
            lv.pickups = list(self.pr.data.get("pickups") or [])
            self.layout_tab._show_sel(None)
            lv.models_changed()
            self.layout_tab._status()
            self._sync_selection()
            self._model_edited(None)
            if not reload:
                for t in (self.light_tab, self.weapons_tab, self.props_tab, self.sky_tab, self.music_tab):
                    t.load(self.pr)
                self._extras_changed()
            self.view.update()
            self.statusBar().showMessage("%s (%d of %d)" % ("Undone" if delta < 0 else "Redone",
                                                             self.history.pos + 1, len(self.history.steps)), 2500)
        except Exception as e:
            traceback.print_exc()
            QtWidgets.QMessageBox.warning(self, APP, "Undo failed:\n%s" % e)
        finally:
            self._restoring = False

    # ------------------------------------------------------------- pick-up weapons moved in a view
    def _n_weapons(self):
        return len((self.pr.data.get("pickups") or []) if self.pr else [])

    def _movable_picked(self, i):
        """a weapon or a prop picked in the 3D view (props come after the weapons in its list)"""
        if i is None:
            return
        nw = self._n_weapons()
        if i < nw:
            self.weapons_tab.select_row(i)
        else:
            self.props_tab.select_row(i - nw)

    def _prop_moved(self, j, x, y, z):
        ps = (self.pr.data.get("props") or []) if self.pr else []
        if 0 <= j < len(ps) and x is not None:
            fh = project.floor_height(self.pr)
            ps[j]["x"], ps[j]["z"], ps[j]["y"] = round(x, 3), round(z, 3), round(y - fh, 3)
            self.props_tab.refresh_row(j)

    def _weapon_moved(self, i, x, y, z):
        """x None = moved on the layout map / the tab (its dict already changed): the 3D view follows"""
        pus = (self.pr.data.get("pickups") or []) if self.pr else []
        if i >= len(pus):
            return self._prop_moved(i - len(pus), x, y, z)
        if not (0 <= i < len(pus)):
            return
        fh = project.floor_height(self.pr)
        if x is None:
            if i < len(self.view.weapon_spots):
                self.view._move_weapon(i, float(pus[i].get("x", 0)), float(pus[i].get("z", 0)),
                                       fh + float(pus[i].get("y", 0)))
        else:
            pus[i]["x"], pus[i]["z"], pus[i]["y"] = round(x, 3), round(z, 3), round(y - fh, 3)
            self.layout_tab.view.update()
        self.weapons_tab.refresh_row(i)

    def _weapon_turned(self, i, yaw):
        pus = (self.pr.data.get("pickups") or []) if self.pr else []
        if i >= len(pus):
            ps = (self.pr.data.get("props") or []) if self.pr else []
            j = i - len(pus)
            if 0 <= j < len(ps):
                ps[j]["turn"] = round(yaw, 1)          # the view turned the parts about the spot: exact
                self.props_tab.refresh_row(j)
            return
        if 0 <= i < len(pus):
            t = list(pus[i].get("turn") or [0, 0, 0]) + [0, 0, 0]
            pus[i]["turn"] = [t[0], round(yaw, 1), t[2]]
            self._weapon_rebuild = True
            self.weapons_tab.refresh_row(i)

    def _weapon_done(self, i):
        if self.pr:
            self.pr.save()
            if i >= self._n_weapons():
                self.props_tab.refresh_row(i - self._n_weapons())
                return
            self.weapons_tab.refresh_row(i)
            if getattr(self, "_weapon_rebuild", False):     # a turn: the exact shape (lowest point on its height)
                self._weapon_rebuild = False
                keep = self.view.weapon
                self._extras_changed()
                self.view.set_weapon(keep, emit=False)

    # ------------------------------------------------------------- projects
    def refresh(self, select=None):
        self.game_lbl.setText("Game: %s" % (self.game or "(none: pick the folder with orig/mkd)"))
        self.list.blockSignals(True)
        self.list.clear()
        if self.game:
            for pid in project.list_projects(self.game):
                pr = project.Project(self.game, pid)
                it = QtWidgets.QListWidgetItem("%s  (%s)" % (pr.data["name"], pid))
                it.setData(QtCore.Qt.UserRole, pid)
                self.list.addItem(it)
        self.list.blockSignals(False)
        if select:
            self.select(select)
        elif self.list.count():
            self.list.setCurrentRow(0)
        else:
            self._load(None)

    def select(self, pid):
        for i in range(self.list.count()):
            if self.list.item(i).data(QtCore.Qt.UserRole) == pid:
                self.list.setCurrentRow(i)
                return True
        return False

    def _pick(self, it, _prev=None):
        if self.unsaved() and self.pr:
            if QtWidgets.QMessageBox.question(self, APP, "Save the changes to %s first?" % self.pr.data["name"]) == \
                    QtWidgets.QMessageBox.Yes:
                self.save_all()
        self._load(it.data(QtCore.Qt.UserRole) if it else None)

    def unsaved(self):
        return self.layout_tab.dirty or bool(self.sd and self.sd.edited())

    def _load(self, pid, keep_view=False):
        cam = (self.view.yaw, self.view.pitch, self.view.dist, self.view.target.copy(), self.view.highlight)
        keep_sel = list(self.sd.selection) if keep_view and self.sd else []
        self.pr = project.Project(self.game, pid) if pid else None
        self.sd = None
        if self.pr and os.path.exists(self.pr.scene):
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                self.sd = arena_scene.SceneData(self.pr.scene)
            except Exception as e:
                traceback.print_exc()
                QtWidgets.QMessageBox.warning(self, APP, "scene.glb can't be read:\n%s" % e)
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
        self.view.set_scene(self.sd, reset_camera=not keep_view)
        self.view.hidden, self.view.highlight, self.view.groups = set(), None, {}
        if keep_view:
            self.view.yaw, self.view.pitch, self.view.dist, self.view.target, hl = cam
            self.view.highlight = hl if self.sd and hl in self.sd.groups else None
            if self.sd:
                self.sd.selection = [k for k in keep_sel if k in self.sd.groups] or \
                    ([self.view.highlight] if self.view.highlight else [])
        self.parts.blockSignals(True)
        self.parts.clear()
        if self.sd:
            groups = self.sd.groups          # key -> [node names]: one row per part id (pieces without an id: one row)
            self.view.groups = dict(self.sd.group_of)
            for key in sorted(groups, key=lambda k: (k.endswith("(no id)"), len(k), k)):
                it = QtWidgets.QListWidgetItem(key + ("  x%d" % len(groups[key]) if len(groups[key]) > 1 else ""))
                it.setToolTip("\n".join(groups[key][:30]))
                it.setData(QtCore.Qt.UserRole, key)
                it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
                it.setCheckState(QtCore.Qt.Checked)
                self.parts.addItem(it)
        self.parts.blockSignals(False)
        self._sync_selection()
        self._sky_changed(update_view=False)
        self.view_info.setText("%d parts, %d textures" % (len(self.sd.part_names()), len(self.sd.images)) if self.sd else "")
        try:
            self.layout_tab.view.prefab_zones = project.prefab_zones(self.pr) if self.pr else []
        except Exception:
            traceback.print_exc()
            self.layout_tab.view.prefab_zones = []
        self.layout_tab.load(self.pr, self.sd)
        self._extras_changed()
        for t in (self.music_tab, self.sky_tab, self.picture_tab, self.traps_tab, self.script_tab, self.build_tab,
                  self.light_tab, self.weapons_tab, self.props_tab):
            t.setEnabled(self.pr is not None)
            if self.pr:
                t.load(self.pr)
        if not self._restoring:
            self.history.loaded(self.pr)

    def _part_toggled(self, it):
        nm = it.data(QtCore.Qt.UserRole)
        if it.checkState() == QtCore.Qt.Checked:
            self.view.hidden.discard(nm)
        else:
            self.view.hidden.add(nm)
        self.view.update()

    def _select_part_row(self, key):
        for i in range(self.parts.count()):
            if self.parts.item(i).data(QtCore.Qt.UserRole) == key:
                self.parts.blockSignals(True)
                self.parts.setCurrentRow(i)
                self.parts.blockSignals(False)
                return

    def _part_current(self, it, _p=None):
        key = it.data(QtCore.Qt.UserRole) if it else None
        self.view.set_selection([key] if key else [], emit=False)
        self._sync_selection()

    def _parts_selected(self):
        """rows picked in the part list (Ctrl / Shift + click for several)"""
        items = self.parts.selectedItems()
        cur = self.parts.currentItem()
        keys = [i.data(QtCore.Qt.UserRole) for i in items if i is not cur]
        if cur is not None and cur in items:
            keys.append(cur.data(QtCore.Qt.UserRole))
        self.view.set_selection(keys, emit=False)
        self._sync_selection(list_too=False)

    def _view_picked(self, key):
        self._sync_selection()

    def _sync_selection(self, list_too=True):
        """show the picked models (SceneData.selection) in the part list, the panels and the layout map"""
        sel = list(self.sd.selection) if self.sd else []
        if list_too:
            self.parts.blockSignals(True)
            self.parts.clearSelection()
            cur = None
            for i in range(self.parts.count()):
                it = self.parts.item(i)
                if it.data(QtCore.Qt.UserRole) in sel:
                    it.setSelected(True)
                    if it.data(QtCore.Qt.UserRole) == sel[-1]:
                        cur = i
            if cur is not None:
                self.parts.setCurrentRow(cur, QtCore.QItemSelectionModel.NoUpdate)
                self.parts.scrollToItem(self.parts.item(cur))
            self.parts.blockSignals(False)
        self.model_panel.set_target(self.sd, sel)
        lv = self.layout_tab.view
        if sel:
            lv.sel = ("model", sel[-1])
            self.layout_tab._show_sel(lv.sel)
        elif isinstance(lv.sel, tuple) and lv.sel[0] == "model":
            lv.sel = None
            self.layout_tab._show_sel(None)
        lv.update()
        self.view.update()

    ASK = True          # tests switch the questions off

    def _delete_models(self, keys=None):
        """Remove / Delete on picked models: when they belong to a death trap, the whole trap goes (its models,
        zones and script). -> True when handled here"""
        if not self.sd or not self.pr:
            return False
        keys = list(keys if keys else self.sd.selection)
        tags = sorted({t for t in (self.sd.prefab_of(k) for k in keys) if t})
        if not tags:
            return False
        names = (self.pr.data.get("prefabs") or {}).get("names", {})
        txt = ", ".join(names.get(t, t) for t in tags)
        if self.ASK and QtWidgets.QMessageBox.question(
                self, APP, "This belongs to the death trap %s. A trap's models only work together with its "
                "script.\n\nRemove the whole death trap (its models, zones and script)?" % txt) \
                != QtWidgets.QMessageBox.Yes:
            return True
        self.save_all()
        for t in tags:
            project.remove_prefab(self.pr, t)
        self._load(self.pr.id, keep_view=True)
        self.traps_tab.load(self.pr)
        return True

    def _remove_trap_named(self, name):
        """the layout map's red zone of a death trap: Delete removes that trap"""
        pf = (self.pr.data.get("prefabs") or {}) if self.pr else {}
        tid = next((t for t, n in pf.get("names", {}).items() if n == name), None)
        if tid is None:
            return
        if self.ASK and QtWidgets.QMessageBox.question(
                self, APP, "Remove the death trap %s (its models, zones and script)?" % name) \
                != QtWidgets.QMessageBox.Yes:
            return
        self.save_all()
        project.remove_prefab(self.pr, tid)
        self._load(self.pr.id, keep_view=True)
        self.traps_tab.load(self.pr)

    def _remove_parts(self):
        e = self.view._target()
        if e is not None:
            e.removed = True
            self.view._changed(e)

    def _marker_picked(self, m):
        import arena_scene
        if m is None:
            self.marker_box.hide()
            return
        if isinstance(m, arena_scene.Trap):
            t = "trap zone (%s)" % m.kind
        else:
            t = "wall" if m.id == arena_scene.WALL else "floor area" if m.id in (1, 2) else "special 0x%X" % m.id
        self.marker_box.setTitle("Picked: %s" % t)
        self.marker_box.show()

    def _marker_deleted(self, m):
        lv = self.layout_tab.view
        if lv.sel is m:
            lv.sel = None
            self.layout_tab._show_sel(None)
        self.layout_tab._changed()
        lv.update()

    def _marker_to_layout(self):
        m = self.view.marker
        self.tabs.setCurrentWidget(self.layout_tab)
        if m is not None:
            self.layout_tab.view.pick_object(m)

    def _model_edited(self, key):
        self.model_panel.refresh()
        self.view.update()
        self.layout_tab.view.models_changed()
        self.layout_tab.model_panel.refresh()

    def _sky_changed(self, update_view=True):
        parts = []
        if self.pr:
            import arena_sky
            try:
                parts = arena_sky.parts(self.game, self.pr.data.get("sky"), self.pr.dir)
            except Exception:
                traceback.print_exc()
        self.view.set_sky(parts)

    def _extras_changed(self):
        """lighting / pick-up weapons changed: the 3D view's preview and the layout map's markers"""
        import arena_extras
        self.view.lighting = arena_extras.lighting_of(self.pr.data) if self.pr else None
        self.view.relight()
        nw = self._n_weapons()
        self.view.set_props((pickup_preview(self.game, self.pr) + props_preview(self.game, self.pr, nw)) if self.pr else [])
        self.view.weapon_spots = pickup_spots(self.pr) + props_spots(self.pr)
        self.view.weapon_turns = [float((list(pu.get("turn") or [0, 0, 0]) + [0, 0, 0])[1])
                                  for pu in ((self.pr.data.get("pickups") or []) if self.pr else [])] + \
                                 [float(p.get("turn", 0)) for p in ((self.pr.data.get("props") or []) if self.pr else [])]
        if self.view.weapon is not None and self.view.weapon >= len(self.view.weapon_spots):
            self.view.set_weapon(None, emit=False)
        self.layout_tab.view.pickups = list((self.pr.data.get("pickups") or []) if self.pr else [])
        self.layout_tab.view.update()
        self._sky_changed()

    def _motion(self, keys):
        """Motion... of the model panel: node extras "motion" of the picked parts"""
        if not self.pr or not self.sd or not keys:
            return
        import arena_extras
        names = [n for k in keys for n in self.sd.groups.get(k, [])]
        idx = {n.get("name"): i for i, n in enumerate(self.sd.sc.doc.get("nodes", []))}
        cur = next((self.sd.sc.extras(idx[n]).get("motion") for n in names if n in idx and
                    self.sd.sc.extras(idx[n]).get("motion")), None)
        dlg = MotionDialog(cur, len(keys), self)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        m = dlg.motion()
        if m:
            m["group"] = "motion_" + "_".join(sorted(keys))[:60] if len(keys) > 1 else keys[0]
        self.save_all()
        arena_extras.set_node_extras(self.pr.scene, names, {"motion": m})
        self._load(self.pr.id, keep_view=True)

    def _tab_changed(self, i):
        if self.tabs.widget(i) is self.build_tab and self.pr:
            self.save_all()
            self.build_tab.run_check()

    def save_all(self):
        if not self.pr or not self.sd:
            return
        models = self.sd.edited()
        if not models and not self.layout_tab.dirty:
            return
        if models:
            arena_scene.save_models(self.pr.scene, self.sd)
        self.layout_tab.save()          # the markers (rewrites the file, keeping the models)
        self._load(self.pr.id, keep_view=True)

    def new_project(self):
        if not self.game:
            return self.choose_game()
        d = NewDialog(self.game, self)
        if d.exec() != QtWidgets.QDialog.Accepted:
            return
        name = d.name.text().strip().upper()
        pid = project.slug(name)
        k = 2
        while os.path.exists(os.path.join(project.projects_dir(self.game), pid)):
            pid = "%s_%d" % (project.slug(name)[:21], k)
            k += 1
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            project.new_project(self.game, pid, d.source(), name)
        except Exception as e:
            traceback.print_exc()
            QtWidgets.QMessageBox.warning(self, APP, "Can't make the arena:\n%s" % e)
            return
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.refresh(pid)

    def delete_project(self):
        if not self.pr:
            return
        if QtWidgets.QMessageBox.question(
                self, APP, "Delete the project %s? It is moved to arena_projects/_deleted; an installed "
                "mods/%s stays." % (self.pr.data["name"], self.pr.mod_id)) != QtWidgets.QMessageBox.Yes:
            return
        trash = os.path.join(project.projects_dir(self.game), "_deleted")
        os.makedirs(trash, exist_ok=True)
        dst = os.path.join(trash, self.pr.id)
        k = 2
        while os.path.exists(dst):
            dst = os.path.join(trash, "%s_%d" % (self.pr.id, k))
            k += 1
        os.rename(self.pr.dir, dst)
        self.pr = None
        self.layout_tab.dirty = False
        self.refresh()

    def reload_scene(self):
        if self.pr:
            self.layout_tab.dirty = False
            self._load(self.pr.id)

    def replace_model(self):
        if not self.pr:
            return
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "3D model", "", "Models (*.obj *.glb)")
        if not f:
            return
        self.save_all()
        old = arena_scene.SceneData(self.pr.scene) if os.path.exists(self.pr.scene) else None
        import arena_gltf
        import shutil
        tmp = self.pr.path("scene_new.glb")
        if f.lower().endswith(".obj"):
            arena_gltf.obj_to_glb(f, tmp)
        else:
            shutil.copyfile(f, tmp)
        if old:
            arena_scene.save_markers(tmp, old.volumes, old.traps, old.spawns)
        os.replace(tmp, self.pr.scene)
        if self.pr.data["source"]["kind"] in ("stock", "mod"):
            self.pr.data["source"] = {"kind": "model", "file": os.path.basename(f)}
            if self.pr.data["music"].get("kind") == "own":
                self.pr.data["music"] = {"kind": "stock", "name": "courtyard"}
            self.pr.save()
        self.reload_scene()

    def open_folder(self):
        if self.pr:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.pr.dir))

    def open_blender(self):
        if not self.pr:
            return
        self.save_all()
        import shutil
        exe = shutil.which("blender") or (r"C:\Program Files\Blender Foundation\Blender\blender.exe"
                                           if sys.platform == "win32" else None)
        if not exe or not (shutil.which(exe) or os.path.exists(exe)):
            QtWidgets.QMessageBox.information(
                self, APP, "Blender wasn't found. Open %s in Blender yourself (File > Import > glTF), with the add-on "
                "tools/arena/blender/mkd_arena_tools.py installed, then export over the same file and press "
                "Reload model." % self.pr.scene)
            return
        code = ("import bpy\nbpy.ops.wm.read_homefile(use_empty=True)\n"
                "bpy.ops.import_scene.gltf(filepath=%r)\nbpy.context.scene['mkd_arena_glb']=%r\n" % (self.pr.scene, self.pr.scene))
        subprocess.Popen([exe, "--python-expr", code], start_new_session=(sys.platform != "win32"))

    def choose_game(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Game folder (the one with orig/mkd)", self.game or "")
        if d and os.path.isdir(os.path.join(d, "orig", "mkd")):
            self.game = d
            QtCore.QSettings("mkdecomp", "arena_editor").setValue("game_dir", d)
            self.view.game = d
            self.refresh()
        elif d:
            QtWidgets.QMessageBox.warning(self, APP, "That folder has no orig/mkd.")

    def closeEvent(self, e):
        if self.unsaved() and self.pr:
            r = QtWidgets.QMessageBox.question(self, APP, "Save the changes to %s?" % self.pr.data["name"],
                                               QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No |
                                               QtWidgets.QMessageBox.Cancel)
            if r == QtWidgets.QMessageBox.Cancel:
                e.ignore()
                return
            if r == QtWidgets.QMessageBox.Yes:
                self.save_all()
        e.accept()


def main(argv):
    fmt = QtGui.QSurfaceFormat()
    fmt.setVersion(2, 1)
    fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(4)
    QtGui.QSurfaceFormat.setDefaultFormat(fmt)
    app = QtWidgets.QApplication(argv[:1])
    sys.path.append(os.path.join(HERE, "..", "..", "editor", "app"))
    import dark_theme
    dark_theme.apply(app)                        # Windows: dark look (Linux keeps the desktop's theme)
    app.setApplicationName(APP)
    logo = os.path.join(HERE, "..", "..", "editor", "app", "logo.png")
    if os.path.exists(logo):
        app.setWindowIcon(QtGui.QIcon(logo))
    game = argv[argv.index("--game") + 1] if "--game" in argv else guess_game_dir()
    w = MainWindow(game)
    if "--screenshot" in argv:
        i = argv.index("--screenshot")
        out, rest = argv[i + 1], argv[i + 2:]
        w.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
        w.show()

        def shot():
            try:
                if rest:
                    w.select(rest[0])
                tab = {"view": w.tabs.widget(0), "layout": w.layout_tab, "traps": w.traps_tab, "music": w.music_tab,
                       "sky": w.sky_tab, "picture": w.picture_tab, "script": w.script_tab, "build": w.build_tab,
                       "lighting": w.light_tab, "weapons": w.weapons_tab}
                if len(rest) > 1:
                    w.tabs.setCurrentWidget(tab[rest[1]])
                    if rest[1] == "layout":
                        w.layout_tab.view.fit()
                if len(rest) > 2:
                    w._select_part_row(rest[2])
                    w._part_current(w.parts.currentItem())
                    if rest[1] == "layout":
                        w.layout_tab.view.sel = ("model", rest[2])
                        w.layout_tab._show_sel(w.layout_tab.view.sel)
                QtCore.QTimer.singleShot(700, lambda: (w.grab().save(out), app.quit()))
            except Exception:
                traceback.print_exc()
                app.exit(1)
        QtCore.QTimer.singleShot(400, shot)
    else:
        w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
