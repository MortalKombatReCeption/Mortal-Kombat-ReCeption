"""Model tab: 3D preview of any fighter with its animations, export to Blender (.glb with the skeleton, textures
and any animations), and for your own fighters: a new body model and an alternate costume model. (Own animations,
the grab and custom fatalities moved to the Animations tab, anims_tab.py; their handlers here are unused.) tools/editor/model_tools.py
does the work."""
import os
import sys

from PySide6 import QtCore, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import mkd_anim     # noqa: E402
import mkd_geo      # noqa: E402
import model_tools as MT    # noqa: E402
from viewer import Viewer   # noqa: E402
from moves_tab import is_editor_mod   # noqa: E402

MODELS = "glTF models (*.glb *.gltf)"
CLIPS = "glTF animations (*.glb *.gltf);;All files (*)"
MUSIC = "Audio (*.mp3 *.ogg *.wav *.flac *.m4a);;All files (*)"
DIRS = ["forward", "back", "up", "down"]


def _note(text):
    w = QtWidgets.QLabel(text)
    w.setWordWrap(True)
    w.setStyleSheet("color: #999")
    return w


class ClipDialog(QtWidgets.QDialog):
    """pick a clip (and the skins) of a glTF file; fatality=True adds slot, input, victim skin and music"""

    def __init__(self, path, title, fatality=False, preset=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.path = path
        info = MT.gltf_info(path)
        p = preset or {}
        lay = QtWidgets.QFormLayout(self)
        lay.addRow("File", QtWidgets.QLabel(os.path.basename(path)))
        self.clip = QtWidgets.QComboBox()
        self.clip.addItems(info["clips"])
        if p.get("clip") in info["clips"]:
            self.clip.setCurrentText(p["clip"])
        lay.addRow("Animation", self.clip)
        self.skin = QtWidgets.QComboBox()
        self.skin.addItems(info["skins"] or ["(the only skeleton)"])
        lay.addRow("Your fighter is", self.skin)
        self.victim = None
        if fatality:
            self.victim = QtWidgets.QComboBox()
            self.victim.addItem("nobody (one-person clip: the opponent does a stock death)", None)
            for s in info["skins"]:
                self.victim.addItem(s, s)
            lay.addRow("The opponent is", self.victim)
            if len(info["skins"]) > 1:
                self.skin.setCurrentIndex(0)
                self.victim.setCurrentIndex(2)
            if p.get("skin") in info["skins"]:
                self.skin.setCurrentText(p["skin"])
            if p.get("paired") in info["skins"]:
                self.victim.setCurrentIndex(self.victim.findData(p["paired"]))
            self.slot = QtWidgets.QComboBox()
            self.slot.addItems(["Fatality 1", "Fatality 2"])
            self.slot.setCurrentIndex(int(p.get("slot", 1)) - 1)
            lay.addRow("Slot", self.slot)
            self.button = QtWidgets.QComboBox()
            self.button.addItems(["x", "y", "a", "b"])
            self.button.setCurrentText(p.get("button") or "y")
            self.inputs = QtWidgets.QLineEdit((p.get("input") or "down,forward,forward,down").replace(",", ", "))
            r = QtWidgets.QHBoxLayout()
            r.addWidget(self.inputs, 1)
            r.addWidget(QtWidgets.QLabel("+"))
            r.addWidget(self.button)
            lay.addRow("Input", r)
            lay.addRow("", _note("Directions: forward, back, up, down (towards / away from the opponent), "
                                 "separated by commas."))
            self.music = QtWidgets.QLineEdit(p.get("music") or "")
            self.music.setPlaceholderText("none")
            mb = QtWidgets.QPushButton("Browse...")
            mb.clicked.connect(self._music)
            r2 = QtWidgets.QHBoxLayout()
            r2.addWidget(self.music, 1)
            r2.addWidget(mb)
            lay.addRow("Music", r2)
            lay.addRow("", _note("A two-person clip moves both fighters: the opponent is placed where the clip "
                                 "has them. Both skeletons should start in a T-pose or standing, like the game's."))
        if not info["clips"]:
            lay.addRow("", _note("This file has no animations."))
        sr = QtWidgets.QHBoxLayout()
        self.st = []
        for k in "123":
            c = QtWidgets.QCheckBox("Style %s" % k)
            c.setChecked(k in str(styles))
            self.st.append(c)
            sr.addWidget(c)
        sr.addStretch(1)
        lay.addRow("Second character's styles", sr)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(bool(info["clips"]))
        lay.addRow(bb)

    def _music(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Music", os.path.expanduser("~"), MUSIC)
        if p:
            self.music.setText(p)

    def styles(self):
        return "".join(k for k, c in zip("123", self.st) if c.isChecked())

    def _ok(self):
        if not self.styles() or len(self.styles()) == 3:
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), "Give each character at least one style.")
            return
        if self.victim is not None:
            bad = [d for d in self.directions() if d not in DIRS]
            if bad or not self.directions():
                QtWidgets.QMessageBox.warning(self, "Input", "Use forward, back, up and down only.")
                return
        self.accept()

    def directions(self):
        return [d.strip().lower() for d in self.inputs.text().replace(" ", ",").split(",") if d.strip()]

    def skin_value(self):
        return self.skin.currentText() if self.skin.count() and not self.skin.currentText().startswith("(") else "0"


class ModelTab(QtWidgets.QWidget):
    changed = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.game = None
        self.f = None
        self.own = False
        self.viewer = Viewer(self)
        self.items = []                 # [(label, Anim, (section, item) or None, own entry or None)]
        self.shown = []
        self.ids = {}
        self.anim_list = QtWidgets.QListWidget()
        self.anim_filter = QtWidgets.QLineEdit()
        self.anim_filter.setPlaceholderText("filter animations")
        self.anim_filter.textChanged.connect(self._fill_anims)
        self.anim_list.currentRowChanged.connect(self._pick_anim)
        self.play = QtWidgets.QPushButton("Pause")
        self.play.clicked.connect(self._toggle)
        self.slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.slider.valueChanged.connect(self._scrub)
        self.viewer.frameChanged.connect(self._frame_changed)
        self.speed = QtWidgets.QComboBox()
        self.speed.addItems(["0.25x", "0.5x", "1x", "2x"])
        self.speed.setCurrentIndex(2)
        self.speed.currentIndexChanged.connect(lambda i: setattr(self.viewer, "speed", (0.25, 0.5, 1.0, 2.0)[i]))
        self.label = QtWidgets.QLabel("")
        self.info = QtWidgets.QLabel("Pick a fighter on the left.")
        self.info.setWordWrap(True)

        # export (any fighter)
        self.exp_box = QtWidgets.QGroupBox("Export for Blender")
        self.exp_anims = QtWidgets.QComboBox()
        self.exp_anims.addItems(["model only", "with the selected animation", "with all animations"])
        exp = QtWidgets.QPushButton("Export model (.glb)...")
        exp.clicked.connect(self._export)
        el = QtWidgets.QVBoxLayout(self.exp_box)
        el.addWidget(self.exp_anims)
        el.addWidget(exp)
        # own fighters
        self.own_box = QtWidgets.QGroupBox("Your fighter")
        self.rep_btn = QtWidgets.QPushButton("Replace model...")
        self.rep_btn.clicked.connect(self._replace_model)
        self.orig_btn = QtWidgets.QPushButton("Original model")
        self.orig_btn.clicked.connect(self._reset_model)
        self.anim_btn = QtWidgets.QPushButton("Replace animation...")
        self.anim_btn.clicked.connect(self._replace_anim)
        self.rm_anim_btn = QtWidgets.QPushButton("Remove own anim")
        self.rm_anim_btn.clicked.connect(self._remove_anim)
        self.fat_btn = QtWidgets.QPushButton("Custom fatality...")
        self.fat_btn.clicked.connect(self._fatality)
        self.fat_rm = QtWidgets.QPushButton("Remove fatality...")
        self.fat_rm.clicked.connect(self._remove_fatality)
        self.alt_btn = QtWidgets.QPushButton("Alt costume model...")
        self.alt_btn.setToolTip("Import a model (.glb / .gltf) as the alternate costume (START on the select screen).\n"
                                "A fighter without an alternate costume gets one.")
        self.alt_btn.clicked.connect(self._alt_model)
        self.alt_rm = QtWidgets.QPushButton("Remove alt costume")
        self.alt_rm.setToolTip("Remove an alternate costume made here (the main body is used for it again)")
        self.alt_rm.clicked.connect(self._remove_alt)
        self.sk_btn = QtWidgets.QPushButton("Sidekick (2 characters)...")
        self.sk_btn.setToolTip("Two characters in one fighter, like Noob-Smoke: pick two models (.glb / .gltf).\n"
                               "The style button swaps them; the second character gets its own special moves,\n"
                               "fatalities and hara-kiri (Moves tab, column Character).")
        self.sk_btn.clicked.connect(self._sidekick)
        self.sk_rm = QtWidgets.QPushButton("Remove sidekick")
        self.sk_rm.setToolTip("Back to one character (the first model)")
        self.sk_rm.clicked.connect(self._remove_sidekick)
        self.own_info = _note("")
        ol = QtWidgets.QVBoxLayout(self.own_box)
        for a, b in ((self.rep_btn, self.orig_btn), (self.alt_btn, self.alt_rm), (self.sk_btn, self.sk_rm)):
            r = QtWidgets.QHBoxLayout()
            r.addWidget(a)
            r.addWidget(b)
            ol.addLayout(r)
        ol.addWidget(self.own_info)
        ol.addWidget(_note("Own animations, the grab and custom fatalities: Animations tab."))

        side = QtWidgets.QVBoxLayout()
        side.addWidget(QtWidgets.QLabel("Animations"))
        side.addWidget(self.anim_filter)
        side.addWidget(self.anim_list, 1)
        side.addWidget(self.exp_box)
        side.addWidget(self.own_box)
        sidew = QtWidgets.QWidget()
        sidew.setLayout(side)
        sidew.setMaximumWidth(360)
        sidew.setMinimumWidth(320)
        self.costume = QtWidgets.QComboBox()
        self.costume.addItems(["Main costume", "Alternate costume"])
        self.costume.setToolTip("Which costume the preview shows")
        self.costume.currentIndexChanged.connect(lambda i: self.f and self.load(self.f))
        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(self.costume)
        self.who = QtWidgets.QComboBox()
        self.who.addItems(["First character", "Second character"])
        self.who.setToolTip("Sidekick fighters: which of the two characters the preview shows")
        self.who.currentIndexChanged.connect(self._who_changed)
        self.who.hide()
        bar.addWidget(self.who)
        bar.addWidget(self.play)
        bar.addWidget(self.slider, 1)
        bar.addWidget(self.label)
        bar.addWidget(self.speed)
        mid = QtWidgets.QVBoxLayout()
        mid.addWidget(self.info)
        mid.addWidget(self.viewer, 1)
        mid.addLayout(bar)
        lay = QtWidgets.QHBoxLayout(self)
        lay.addLayout(mid, 1)
        lay.addWidget(sidew)
        self._buttons()

    # ------------------------------------------------------------------------------------------------
    def load(self, fighter, game=None):
        if game:
            self.game = game
        self.f = fighter
        self.own = bool(self.game and is_editor_mod(self.game, fighter))
        self.items, self.ids = [], {}
        self.anim_list.clear()
        path, alt = fighter.path, fighter.alt
        if self.own:
            try:
                alt = dict(MT.packs(self.game, fighter.mod)).get("alt")
            except Exception:
                pass
        self.costume.blockSignals(True)
        self.costume.model().item(1).setEnabled(bool(alt))
        if not alt:
            self.costume.setCurrentIndex(0)
        self.costume.blockSignals(False)
        if alt and self.costume.currentIndex() == 1:
            path = alt
        self.path = path
        try:
            data = open(path, "rb").read()
            body = mkd_geo.Body(data)
            self.viewer.set_body(body, mkd_anim.bones_table(data))
        except Exception as e:
            try:
                self.viewer.set_body(None)
            except Exception:
                pass
            self.info.setText("%s: can't show this body (%s)" % (fighter.name, e))
            self._buttons()
            return False
        pack = mkd_anim.anims_in(data)
        own = []
        if self.own:
            try:
                import anim_to_mka
                self.ids = anim_to_mka.anim_ids(data, fighter.sections, fighter.module)
            except Exception:
                self.ids = {}
            try:
                own = MT.own_anims(self.game, fighter.mod)
            except Exception:
                own = []
        mine = {(aid, st): e for e in own for aid, st in [(e[0], e[2])]}
        for e in own:
            aid, p, st, an = e
            if an is not None:
                self.items.append(("\u2605 own %d%s: %s" % (aid, " (style %d)" % st if st else "", os.path.basename(p)), an, None, e))
        for s_, i_, an in pack:
            idst = self.ids.get((s_, i_))
            tag = "  \u2192 own" if idst and idst in mine else ""
            self.items.append(("%s  (%d)%s" % (an.name.replace(".mka", ""), an.frames, tag), an, (s_, i_), None))
        self.info.setText("%s%s  -  %s  -  %d vertices, %d bones, %d textures, %d animations"
                          % (fighter.name, " (alternate costume)" if path != fighter.path else "", fighter.source, body.geo.nv, len(body.nodes), len(body.textures), len(pack)))
        self._fill_anims()
        self._buttons()
        return True

    @property
    def anims(self):
        return [it[1] for it in self.items]

    def _fill_anims(self):
        f = self.anim_filter.text().lower()
        self.anim_list.blockSignals(True)
        self.anim_list.clear()
        self.shown = [it for it in self.items if f in it[0].lower()]
        for it in self.shown:
            self.anim_list.addItem(it[0])
        self.anim_list.blockSignals(False)
        self._buttons()

    def _cur(self):
        r = self.anim_list.currentRow()
        return self.shown[r] if 0 <= r < len(self.shown) else None

    def _pick_anim(self, row):
        if 0 <= row < len(self.shown):
            a = self.shown[row][1]
            self.viewer.set_anim(a)
            self.slider.setRange(0, max(0, a.frames - 1))
        self._buttons()

    def _buttons(self):
        it = self._cur()
        self.own_box.setEnabled(self.own)
        self.anim_btn.setEnabled(bool(it and (it[3] is not None or (it[2] and it[2] in self.ids))))
        self.rm_anim_btn.setEnabled(bool(it and it[3] is not None))
        fats = MT.fatalities(self.game, self.f.mod) if self.own and self.f else {}
        self.fat_rm.setEnabled(bool(fats))
        if not self.own:
            self.own_info.setText("Only your own fighters (File > Kopy Fighter).")
            return
        ci = MT.costume_info(self.game, self.f.mod) if self.f else {"models": {}}
        self.orig_btn.setEnabled(bool(ci["models"]))
        self.alt_rm.setEnabled(bool(ci.get("alt_made")))
        import sidekick
        try:
            sk = sidekick.info(self.game, self.f.mod) if self.f else None
        except Exception:
            sk = None
        self.sk_rm.setEnabled(bool(sk))
        self.who.setVisible(bool(sk))
        if not sk and self.who.currentIndex():
            self.who.setCurrentIndex(0)
        t = []
        if sk:
            t.append("Sidekick fighter: %s + %s" % (os.path.basename(sk.get("first", "?")), os.path.basename(sk.get("second", "?"))))
        for c, lab in (("main", "Model"), ("alt", "Alternate costume model")):
            if ci["models"].get(c):
                t.append("%s: %s" % (lab, os.path.basename(ci["models"][c])))
        if ci.get("has_alt") and not ci["models"].get("alt"):
            t.append("Alternate costume: %s" % ("a copy of the main costume" if ci.get("alt_made") else "the base fighter's"))
        for k in sorted(fats):
            e = fats[k]
            t.append("Fatality %s: %s%s" % (k, e.get("clip") or os.path.basename(e.get("anim") or "?"),
                                            " (two people)" if e.get("paired") else ""))
        if it and it[2] and it[2] not in self.ids and it[3] is None:
            t.append("This animation can't be replaced (fatality / shared sections).")
        self.own_info.setText("\n".join(t))

    def select_anim(self, name):
        for i, it in enumerate(self.shown):
            if name.lower() in it[0].lower():
                self.anim_list.setCurrentRow(i)
                return True
        return False

    def _toggle(self):
        self.viewer.playing = not self.viewer.playing
        self.play.setText("Pause" if self.viewer.playing else "Play")

    def _scrub(self, v):
        if not self.viewer.playing:
            self.viewer.set_frame(v)
        self.label.setText("frame %d" % v)

    def _frame_changed(self, f):
        self.slider.blockSignals(True)
        self.slider.setValue(f)
        self.slider.blockSignals(False)
        self.label.setText("frame %d" % f)

    # ------------------------------------------------------------------------------------------------
    def _run(self, title, job, done):
        lines = []
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        import editor_log
        try:
            job(lambda m: lines.append(str(m)))
        except BaseException as e:      # the tools raise SystemExit for user errors
            QtWidgets.QApplication.restoreOverrideCursor()
            lp = editor_log.write(self.game, title, lines, e)
            QtWidgets.QMessageBox.warning(self, title, "%s\n\n%s%s" % (e, "\n".join(lines[-10:]),
                                          ("\n\nWhole log: %s" % lp) if lp else ""))
            return False
        QtWidgets.QApplication.restoreOverrideCursor()
        editor_log.write(self.game, title, lines)
        if done:
            self.load(self.f)
            self.changed.emit(done)
        return True

    def _status(self, msg):
        w = self.window()
        if hasattr(w, "status"):
            w.status.showMessage(msg, 8000)

    def _export(self):
        if not self.f:
            return
        mode = self.exp_anims.currentIndex()
        it = self._cur()
        if mode == 1 and not it:
            QtWidgets.QMessageBox.information(self, "Export", "Pick an animation in the list first.")
            return
        stem = self.f.name.lower().replace(" ", "_")
        out, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export the model", os.path.join(os.path.expanduser("~"), stem + ".glb"),
                                                       "glTF binary (*.glb)")
        if not out:
            return
        if not out.lower().endswith(".glb"):
            out += ".glb"
        anims = None if mode == 0 else "all" if mode == 2 else None
        if mode == 1:
            if it[3] is not None:        # an own animation: export it under its file name
                import gltf_io
                data = open(self.path, "rb").read()
                ok = self._run("Export", lambda log: gltf_io.export_body(
                    mkd_geo.Body(data), out, os.path.basename(self.path),
                    anims=[(os.path.splitext(os.path.basename(it[3][1]))[0], it[1])],
                    bones_table=mkd_anim.bones_table(data)), None)
                if ok:
                    self._status("Saved %s" % out)
                return
            anims = [it[1].name]
        if self._run("Export", lambda log: MT.export_glb(self.f, out, anims, log=log), None):
            self._status("Saved %s (skeleton bone_<id>, textures%s)" % (out, "" if mode == 0 else ", animations at 60 fps"))

    def _replace_model(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Your model", os.path.expanduser("~"), MODELS)
        if not p:
            return
        game_rig = p.lower().endswith((".glb", ".gltf")) and MT.gltf_info(p)["game_rig"]
        cos = [c for c, _ in MT.packs(self.game, self.f.mod)]
        which = cos
        if len(cos) > 1:
            b = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Question, "Replace model",
                                      "Use %s for which costume?%s" % (os.path.basename(p),
                                      "" if game_rig else "\n\nIt is auto-rigged onto the fighter's skeleton."), parent=self)
            both = b.addButton("Both", QtWidgets.QMessageBox.AcceptRole)
            main = b.addButton("Main costume", QtWidgets.QMessageBox.AcceptRole)
            alt = b.addButton("Alternate costume", QtWidgets.QMessageBox.AcceptRole)
            b.addButton(QtWidgets.QMessageBox.Cancel)
            b.exec()
            which = {both: cos, main: ["main"], alt: ["alt"]}.get(b.clickedButton())
            if not which:
                return
        char = 1
        sk = MT._editor_json(self.game, self.f.mod)[1].get("sidekick")
        if sk:                                  # two characters in one body: which one is this model?
            b = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Question, "Replace model",
                                      "This fighter is two characters. Which one is %s?" % os.path.basename(p), parent=self)
            c1 = b.addButton("First (%s)" % os.path.splitext(os.path.basename(sk.get("first", "")))[0], QtWidgets.QMessageBox.AcceptRole)
            c2 = b.addButton("Second (%s)" % os.path.splitext(os.path.basename(sk.get("second", "")))[0], QtWidgets.QMessageBox.AcceptRole)
            b.addButton(QtWidgets.QMessageBox.Cancel)
            b.exec()
            char = {c1: 1, c2: 2}.get(b.clickedButton())
            if not char:
                return
        self._run("Replace model", lambda log: MT.replace_model(self.game, self.f.mod, p, which, log=log, character=char),
                  "New model: %s" % os.path.basename(p))

    def _reset_model(self):
        ci = MT.costume_info(self.game, self.f.mod)
        cos = sorted(ci["models"])
        which = cos
        if len(cos) > 1:
            b = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Question, "Original model",
                                      "Put %s's original body back on which costume?" % self.f.name, parent=self)
            both = b.addButton("Both", QtWidgets.QMessageBox.AcceptRole)
            main = b.addButton("Main costume", QtWidgets.QMessageBox.AcceptRole)
            alt = b.addButton("Alternate costume", QtWidgets.QMessageBox.AcceptRole)
            b.addButton(QtWidgets.QMessageBox.Cancel)
            b.exec()
            which = {both: cos, main: ["main"], alt: ["alt"]}.get(b.clickedButton())
            if not which:
                return
        elif QtWidgets.QMessageBox.question(self, "Original model", "Put %s's original body back?" % self.f.name) \
                != QtWidgets.QMessageBox.Yes:
            return
        self._run("Original model", lambda log: MT.reset_model(self.game, self.f.mod, log=log, costumes=which),
                  "Original model back")

    def _alt_model(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Model for the alternate costume", os.path.expanduser("~"), MODELS)
        if not p:
            return
        ci = MT.costume_info(self.game, self.f.mod)
        if not ci["has_alt"] and QtWidgets.QMessageBox.question(
                self, "Alternate costume",
                "%s has no alternate costume yet. Make one with %s?\n\nIt starts as a copy of the main costume "
                "(same moves, styles and sounds; later changes in the other tabs go into both). Pick it with START "
                "on the select screen." % (self.f.name, os.path.basename(p))) != QtWidgets.QMessageBox.Yes:
            return
        if self._run("Alternate costume model", lambda log: MT.replace_model(self.game, self.f.mod, p, ["alt"], log=log),
                     "Alternate costume: %s" % os.path.basename(p)):
            self.costume.setCurrentIndex(1)

    def _who_changed(self, i):
        import viewer
        viewer.PARTNER = i
        if self.f:
            self.load(self.f)

    def _sidekick(self):
        import sidekick
        ci = MT.costume_info(self.game, self.f.mod)
        try:
            sk = sidekick.info(self.game, self.f.mod) or {}
        except Exception:
            sk = {}
        d = SidekickDialog(self, sk.get("first") or ci["models"].get("main") or "", sk.get("second") or "", sk.get("styles", "2"))
        if d.exec() != QtWidgets.QDialog.Accepted:
            return
        first, second, styles = d.first.text().strip(), d.second.text().strip(), d.styles()
        self._run("Sidekick", lambda log: sidekick.make(self.game, self.f.mod, first, second, styles, log=log),
                  "Sidekick fighter: %s + %s (style %s = the second character)"
                  % (os.path.basename(first), os.path.basename(second), ", ".join(styles)))

    def _remove_sidekick(self):
        import sidekick
        if QtWidgets.QMessageBox.question(self, "Remove sidekick",
                                          "Make %s one character again (the first model)? The second character's "
                                          "own moves are removed." % self.f.name) != QtWidgets.QMessageBox.Yes:
            return
        self._run("Remove sidekick", lambda log: sidekick.remove(self.game, self.f.mod, log=log), "One character again")

    def _remove_alt(self):
        if QtWidgets.QMessageBox.question(self, "Remove alt costume",
                                          "Remove %s's alternate costume? Its pack is kept in editor_models." % self.f.name) \
                != QtWidgets.QMessageBox.Yes:
            return
        self.costume.setCurrentIndex(0)
        self._run("Remove alt costume", lambda log: MT.remove_alt_costume(self.game, self.f.mod, log=log),
                  "Alternate costume removed")

    def _replace_anim(self):
        it = self._cur()
        if not it:
            return
        if it[3] is not None:
            aid, st = it[3][0], it[3][2]
        else:
            aid, st = self.ids[it[2]]
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Animation (glTF)", os.path.expanduser("~"), CLIPS)
        if not p:
            return
        try:
            d = ClipDialog(p, "Replace animation %d%s" % (aid, " (style %d)" % st if st else ""), parent=self)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Animation", "Can't read %s: %s" % (p, e))
            return
        if not d.exec():
            return
        clip, skin = d.clip.currentText(), d.skin_value()
        self._run("Animation", lambda log: MT.add_anim(self.game, self.f.mod, self.f, aid, st, p, clip, skin, log=log),
                  "Animation %d is %s now" % (aid, clip))

    def _remove_anim(self):
        it = self._cur()
        if not it or it[3] is None:
            return
        aid, path, st, an = it[3]
        self._run("Animation", lambda log: MT.remove_anim(self.game, self.f.mod, aid, st, log=log),
                  "Own animation %d removed" % aid)

    def _fatality(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Fatality animation (glTF)", os.path.expanduser("~"), CLIPS)
        if not p:
            return
        fats = MT.fatalities(self.game, self.f.mod)
        preset = next((e for e in fats.values() if e.get("anim") == os.path.abspath(p)), None)
        try:
            d = ClipDialog(p, "Custom fatality", fatality=True, preset=preset, parent=self)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Fatality", "Can't read %s: %s" % (p, e))
            return
        if not d.exec():
            return
        slot = d.slot.currentIndex() + 1
        clip, skin, paired = d.clip.currentText(), d.skin_value(), d.victim.currentData()
        name = "".join(c for c in clip.lower() if c.isalnum())[:12] or None
        self._run("Fatality", lambda log: MT.set_fatality(
            self.game, self.f.mod, slot, p, clip, skin, paired, d.button.currentText(), ",".join(d.directions()),
            d.music.text().strip() or None, name, log=log), "Fatality %d is %s now" % (slot, clip))

    def _remove_fatality(self):
        fats = MT.fatalities(self.game, self.f.mod)
        if not fats:
            return
        keys = sorted(fats)
        if len(keys) == 1:
            k = keys[0]
            if QtWidgets.QMessageBox.question(self, "Fatality", "Remove custom fatality %s?" % k) != QtWidgets.QMessageBox.Yes:
                return
        else:
            k, ok = QtWidgets.QInputDialog.getItem(self, "Fatality", "Remove which custom fatality?",
                                                   ["%s" % x for x in keys], 0, False)
            if not ok:
                return
        self._run("Fatality", lambda log: MT.remove_fatality(self.game, self.f.mod, int(k), log=log),
                  "Fatality %s is back to what it was" % k)


class SidekickDialog(QtWidgets.QDialog):
    """two models for a sidekick fighter (the first one starts the fight)"""
    def __init__(self, parent, first, second, styles="2"):
        super().__init__(parent)
        self.setWindowTitle("Sidekick: two characters in one fighter")
        lay = QtWidgets.QFormLayout(self)
        lay.addRow(_note("Like Noob-Smoke: both characters fight as one fighter. Each fighting style belongs to one of "
                         "them, and the style button swaps to the other character when it changes onto one of its "
                         "styles. Both models are rigged onto this fighter's skeleton and share its animations. Give "
                         "the second character its own special moves, fatalities and hara-kiri in the Moves tab "
                         "(column Character)."))
        self.first, self.second = QtWidgets.QLineEdit(first), QtWidgets.QLineEdit(second)
        for lab, ed in (("First character (starts the fight)", self.first), ("Second character", self.second)):
            b = QtWidgets.QPushButton("Browse...")
            b.clicked.connect(lambda _=False, e=ed: self._browse(e))
            r = QtWidgets.QHBoxLayout()
            r.addWidget(ed, 1)
            r.addWidget(b)
            lay.addRow(lab, r)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)
        self.resize(640, 0)

    def _browse(self, ed):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Model", os.path.dirname(ed.text()) or os.path.expanduser("~"), MODELS)
        if p:
            ed.setText(p)

    def _ok(self):
        for ed in (self.first, self.second):
            p = ed.text().strip()
            if not p.lower().endswith((".glb", ".gltf")) or not os.path.isfile(p):
                QtWidgets.QMessageBox.warning(self, self.windowTitle(), "Pick two .glb / .gltf models that exist.")
                return
        self.accept()
