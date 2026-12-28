"""Weapons tab: what each style slot holds in the hand. Your own fighters can take any fighter's weapon style
(the weapon comes along), hold your own glb / glTF model in a weapon style, and any fighter's weapon can be
saved as a .glb for Blender (tools/editor/fighter_weapon.py)."""
import os
import sys

from PySide6 import QtCore, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import fighter_weapon as fw     # noqa: E402
from moves_tab import is_editor_mod   # noqa: E402

MODELS = "glTF models (*.glb *.gltf)"
_DONORS = {}                    # game folder -> [(label, (Fighter, slot))]


def donor_choices(game, fs):
    """every installed fighter's weapon styles"""
    key = (game, len(fs))
    if key not in _DONORS:
        out = []
        for f in fs:
            try:
                rows = fw.weapon_slots(f)
            except Exception:
                continue
            for r in rows:
                if r["weapon"] and r["held"]:
                    need = [q for q in f.requires if q != "da_select"]
                    out.append(("%s - %s%s" % (f.name, r.get("name") or r["style"],
                                               ("   (needs %s)" % ", ".join(need)) if need else ""), (f, r["slot"])))
        _DONORS[key] = sorted(out, key=lambda x: x[0].lower())
    return _DONORS[key]


class WeaponsTab(QtWidgets.QWidget):
    changed = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.game = self.f = None
        self.fs = []
        self.rows = []
        self.list = QtWidgets.QTreeWidget()
        self.list.setHeaderLabels(["Slot", "Style", "In the hand"])
        self.list.setColumnWidth(0, 60)
        self.list.setColumnWidth(1, 200)
        self.list.setRootIsDecorated(False)
        self.list.setMaximumHeight(110)
        self.list.currentItemChanged.connect(lambda *a: self._show())
        self.export_btn = QtWidgets.QPushButton("Export this weapon for Blender (.glb)...")
        self.export_btn.clicked.connect(self._export)

        self.give_box = QtWidgets.QGroupBox("Give this slot a weapon style")
        self.donor = QtWidgets.QComboBox()
        self.donor.setEditable(True)
        self.donor.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.donor.completer().setFilterMode(QtCore.Qt.MatchContains)
        self.donor.completer().setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        self.give_btn = QtWidgets.QPushButton("Give this weapon style")
        self.give_btn.clicked.connect(self._give)
        g = QtWidgets.QVBoxLayout(self.give_box)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.donor, 1)
        row.addWidget(self.give_btn)
        g.addLayout(row)
        g.addWidget(_note("The slot's style is replaced by that fighter's weapon style: its attacks, animations, "
                          "name and the weapon itself (with its trail and reflection) come along. Pick the style "
                          "your own model should fight like."))

        self.own_box = QtWidgets.QGroupBox("Your own weapon model in this slot")
        self.file = QtWidgets.QLineEdit()
        self.file.setPlaceholderText("a .glb or .gltf file (a .glb exported here and changed in Blender works)")
        browse = QtWidgets.QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        self.axis = QtWidgets.QComboBox()
        self.axis.addItems(["+z", "-z", "+y", "-y", "+x", "-x"])
        self.length = QtWidgets.QDoubleSpinBox()
        self.length.setRange(0.0, 3.0)
        self.length.setSpecialValueText("keep its size")
        self.length.setSingleStep(0.05)
        self.length.setDecimals(2)
        self.length.setSuffix(" m")
        self.length.setValue(0.9)
        self.label = QtWidgets.QLineEdit()
        self.label.setMaxLength(18)
        self.label.setPlaceholderText("keep the style's name")
        self.own_btn = QtWidgets.QPushButton("Use this model")
        self.own_btn.clicked.connect(self._own)
        fl = QtWidgets.QFormLayout(self.own_box)
        r2 = QtWidgets.QHBoxLayout()
        r2.addWidget(self.file, 1)
        r2.addWidget(browse)
        fl.addRow("Model", r2)
        fl.addRow("Blade points along", self.axis)
        fl.addRow("Length", self.length)
        fl.addRow("Name on the screen", self.label)
        fl.addRow("", self.own_btn)
        fl.addRow(_note("The grip (where the hand holds it) is the model's origin, 0 0 0. The model is turned so "
                        "the blade points forward and scaled to the length (\"keep its size\" for one exported "
                        "here), held in both hands if the style holds two; its first picture is used. A model "
                        "exported here has its grip at the origin and its blade along +z."))
        self.info = QtWidgets.QLabel("")
        self.info.setWordWrap(True)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel("Style slots"))
        lay.addWidget(self.list)
        er = QtWidgets.QHBoxLayout()
        er.addWidget(self.export_btn)
        er.addStretch(1)
        lay.addLayout(er)
        lay.addWidget(self.info)
        lay.addWidget(self.give_box)
        lay.addWidget(self.own_box)
        lay.addStretch(1)

    # ------------------------------------------------------------------------------------------------
    def load(self, game, f, fs=None):
        self.game, self.f = game, f
        if fs:
            self.fs = fs
        self.own = is_editor_mod(game, f)
        try:
            self.rows = fw.weapon_slots(f)
        except Exception as e:
            self.rows = []
            self.info.setText("can't read %s's styles: %s" % (f.name, e))
        cur = self.list.currentIndex().row() if self.list.currentItem() else 0
        self.list.clear()
        for r in self.rows:
            held = ", ".join(r["held"]) if r["weapon"] else ("hand to hand" if r["style"] else "(no style)")
            it = QtWidgets.QTreeWidgetItem([str(r["slot"]), r.get("name") or r["style"] or "", held])
            self.list.addTopLevelItem(it)
        if self.rows:
            self.list.setCurrentItem(self.list.topLevelItem(max(0, min(cur, len(self.rows) - 1))))
        self.give_box.setEnabled(self.own)
        self._show()

    def _row(self):
        it = self.list.currentItem()
        return self.rows[self.list.indexOfTopLevelItem(it)] if it is not None and self.rows else None

    def _show(self):
        r = self._row()
        self.export_btn.setEnabled(bool(r and r["weapon"] and r["held"]))
        self.own_box.setEnabled(bool(self.own and r and r["weapon"]))
        if not self.own:
            self.info.setText("Only your own fighters can be changed here (File > Kopy Fighter makes one). "
                              "Any fighter's weapon can be exported.")
        elif r and not r["weapon"]:
            self.info.setText("Style %d is %s: give it a weapon style first, then your own model if you like."
                              % (r["slot"], "hand to hand" if r["style"] else "empty"))
        else:
            self.info.setText("")
        if self.own and r:
            import json
            import fighters
            p = os.path.join(fighters.mod_path(self.game, self.f.mod), "editor.json")
            try:
                w = json.load(open(p)).get("weapons", {}).get(str(r["slot"]), {})
            except Exception:
                w = {}
            self.label.clear()
            if w.get("model"):
                self.info.setText(self.info.text() + ("Holds your model %s (from %s's style)."
                                                      % (os.path.basename(w["model"]), w.get("from", "?").split(":")[0])))
                self.axis.setCurrentText(w.get("axis", "+z"))
                self.length.setValue(float(w.get("length", 0.9)))
                self.label.setText(w.get("label", ""))
        if self.own and self.donor.count() == 0 and self.fs:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                for label, v in donor_choices(self.game, self.fs):
                    self.donor.addItem(label, v)
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()

    # ------------------------------------------------------------------------------------------------
    def _export(self):
        r = self._row()
        if not r:
            return
        name = "%s_%s.glb" % (self.f.name.lower().replace(" ", "_"), (r.get("name") or "weapon").lower().replace(" ", "_"))
        out, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export the weapon", os.path.join(os.path.expanduser("~"), name),
                                                       "glTF binary (*.glb)")
        if not out:
            return
        if not out.lower().endswith(".glb"):
            out += ".glb"
        try:
            fw.export_glb(self.game, self.f, r["slot"], out, log=lambda m: None)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Export", str(e))
            return
        self.changed_quiet("Saved %s (grip at the origin, blade along +z)" % out)

    def changed_quiet(self, msg):
        w = self.window()
        if hasattr(w, "status"):
            w.status.showMessage(msg, 8000)

    def _give(self):
        r, v = self._row(), self.donor.currentData()
        if not r or not v:
            return
        donor, dslot = v
        if QtWidgets.QMessageBox.question(self, "Weapon style", "Replace style %d (%s) of %s with %s?" % (
                r["slot"], r.get("name") or "empty", self.f.name, self.donor.currentText().split("   (")[0])) \
                != QtWidgets.QMessageBox.Yes:
            return
        self._run(lambda log: fw.give(self.game, self.f.mod, r["slot"], donor, dslot, log=log),
                  "Style %d is %s now" % (r["slot"], self.donor.currentText().split("   (")[0]))

    def _browse(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Weapon model", self.file.text() or os.path.expanduser("~"), MODELS)
        if p:
            self.file.setText(p)

    def _own(self):
        r = self._row()
        p = self.file.text().strip()
        if not r or not p:
            return
        if not p.lower().endswith((".glb", ".gltf")):
            QtWidgets.QMessageBox.warning(self, "Weapon", "Use a .glb or .gltf model (Blender: File > Export > glTF 2.0).")
            return
        if not os.path.exists(p):
            QtWidgets.QMessageBox.warning(self, "Weapon", "No such file: %s" % p)
            return
        self._run(lambda log: fw.own_model(self.game, self.f.mod, r["slot"], p, self.axis.currentText(),
                                           self.length.value(), self.label.text().strip() or None, log=log),
                  "Style %d holds %s now" % (r["slot"], os.path.basename(p)))

    def _run(self, job, done):
        lines = []
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            job(lines.append)
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "Weapon", "%s\n\n%s" % (e, "\n".join(lines[-8:])))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        _DONORS.clear()
        self.load(self.game, self.f, self.fs)
        self.changed.emit(done)


def _note(text):
    w = QtWidgets.QLabel(text)
    w.setWordWrap(True)
    w.setStyleSheet("color: #999")
    return w
