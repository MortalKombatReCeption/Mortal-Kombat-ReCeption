"""New fighter from scratch: name, body type, your own model (optional), three fighting styles from any
fighter and a voice. Specials, fatalities, pictures and sounds are then added in the other tabs."""
import os
import sys

from PySide6 import QtCore, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import fighter_mod      # noqa: E402
import fighters         # noqa: E402
import new_fighter      # noqa: E402
from moves_tab import suggest_id   # noqa: E402

MODEL_FILTER = "glTF models (*.glb *.gltf)"
DEFAULT_VOICE = {"male": "Scorpion", "female": "Tanya"}


def style_choices(game, fs):
    """[(label, (Fighter, slot))] of every fighter's styles"""
    out = []
    for f in fs:
        try:
            d = open(f.main, "rb").read()
            _, m = fighter_mod.main_module(d, f.sections, f.module)
            mods = fighter_mod.styles_of(m)
        except Exception:
            continue
        names = []
        for k, v in f.roster:
            if k == "styles":
                names = [x.strip() for x in v.split(",")]
        for i, mod in enumerate(mods):
            if not mod:
                continue                     # empty slot
            nm = names[i] if i < len(names) and names[i] else mod.replace(".mko", "").upper()
            need = [q for q in f.requires if q != "da_select"]
            out.append(("%s - %s%s" % (f.name, nm, ("   (needs %s)" % ", ".join(need)) if need else ""), (f, i + 1)))
    return out


class NewFighterDialog(QtWidgets.QDialog):
    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game, self.result_dir = game, None
        self.setWindowTitle("Kreate New Fighter")
        self.fs = [f for f in fighters.scan(game)]
        self.choices = style_choices(game, self.fs)

        self.name = QtWidgets.QLineEdit()
        self.name.setMaxLength(20)
        self.name.setPlaceholderText("name shown in the game")
        self.mid = QtWidgets.QLineEdit()
        self.mid.setPlaceholderText("folder name under mods/")
        self._auto = True
        self.name.textChanged.connect(lambda t: self._auto and self.mid.setText(suggest_id(t)))
        self.mid.textEdited.connect(lambda t: setattr(self, "_auto", False))

        self.male = QtWidgets.QRadioButton("Male")
        self.female = QtWidgets.QRadioButton("Female")
        self.male.setChecked(True)
        self.male.toggled.connect(self._body_changed)
        bt = QtWidgets.QHBoxLayout()
        bt.addWidget(self.male)
        bt.addWidget(self.female)
        bt.addStretch(1)

        self.model = QtWidgets.QLineEdit()
        self.model.setPlaceholderText("none: a plain stand-in body")
        mb = QtWidgets.QPushButton("Browse...")
        mb.clicked.connect(self._browse)
        mr = QtWidgets.QHBoxLayout()
        mr.addWidget(self.model, 1)
        mr.addWidget(mb)

        self.neutral = fighters.neutral_fighter(self.game, "male") is not None
        self.style_boxes = []
        for i in range(3):
            c = QtWidgets.QComboBox()
            c.setMaxVisibleItems(25)
            c.addItem("(the base body's own style)" if i == 0 or not self.neutral else "(none)", None)
            for label, data in self.choices:
                c.addItem(label, data)
            self.style_boxes.append(c)
        self.voice = QtWidgets.QComboBox()
        self.voice.setMaxVisibleItems(25)
        for f in self.fs:
            need = [q for q in f.requires if q != "da_select"]
            self.voice.addItem(f.name + (("   (needs %s)" % ", ".join(need)) if need else ""), f)
        self._body_changed()

        form = QtWidgets.QFormLayout()
        form.addRow("Fighter name", self.name)
        form.addRow("Mod folder", self.mid)
        form.addRow("Body type", bt)
        form.addRow("Model (.glb / .gltf)", mr)
        self.side = QtWidgets.QLineEdit()
        self.side.setPlaceholderText("none: one character (a second model = two characters in one, like Noob-Smoke)")
        sb = QtWidgets.QPushButton("Browse...")
        sb.clicked.connect(lambda: self._browse(self.side))
        sr = QtWidgets.QHBoxLayout()
        sr.addWidget(self.side, 1)
        sr.addWidget(sb)
        form.addRow("Sidekick model (optional)", sr)
        for i, c in enumerate(self.style_boxes):
            form.addRow("Style %d" % (i + 1), c)
        form.addRow("Voice of", self.voice)
        note = QtWidgets.QLabel(
            ("Built on the neutral fighter from Armageddon's Kreate-a-Fighter: its own body, stance and one "
             "style with 20 attacks. " if self.neutral else
             "Tip: import MK: Armageddon (Xbox) in the launcher and new fighters start from a neutral body "
             "instead of a Deadly Alliance one. ") +
            "The new fighter starts with no special moves, no fatality, a \"?\" portrait and no announcer "
            "name: add them in the Moves, Pictures and Audio tabs. Body type picks the skeleton and "
            "animations the model is rigged onto. Styles or voices marked \"needs\" come from installed "
            "mods; the new fighter then needs those mods too.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #aaa")
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(90)
        self.log.hide()
        self.buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        self.buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("Create fighter")
        self.buttons.accepted.connect(self._create)
        self.buttons.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(note)
        lay.addWidget(self.log)
        lay.addWidget(self.buttons)
        self.resize(640, 0)

    def _body_changed(self):
        body = "male" if self.male.isChecked() else "female"
        want = DEFAULT_VOICE[body]
        for i in range(self.voice.count()):
            f = self.voice.itemData(i)
            if f.name == want and f.mod is None:
                self.voice.setCurrentIndex(i)
                break

    def _browse(self, edit=None):
        last = QtCore.QSettings("mkdecomp", "editor").value("model_dir", os.path.expanduser("~"))
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Model", last, MODEL_FILTER)
        if p:
            QtCore.QSettings("mkdecomp", "editor").setValue("model_dir", os.path.dirname(p))
            (edit if isinstance(edit, QtWidgets.QLineEdit) else self.model).setText(p)

    def _create(self):
        name = self.name.text().strip()
        mid = self.mid.text().strip()
        if not name:
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), "Give the fighter a name.")
            return
        if not fighter_mod.valid_mod_id(mid):
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), "Mod folder: letters, digits, - and _ only.")
            return
        if os.path.exists(fighters.mod_path(self.game, mid)):
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), "mods/%s exists already: pick another folder name." % mid)
            return
        model = self.model.text().strip() or None
        if model and not model.lower().endswith((".glb", ".gltf")):
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), "Use a .glb or .gltf model (Blender: File > Export > glTF 2.0).")
            return
        if model and not os.path.isfile(model):
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), "The model file was not found.")
            return
        side = self.side.text().strip() or None
        if side and (not model or not side.lower().endswith((".glb", ".gltf")) or not os.path.isfile(side)):
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), "A sidekick needs both models (.glb / .gltf files that exist).")
            return
        self.log.show()
        self.log.clear()
        self.buttons.setEnabled(False)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)

        import editor_log
        lines = []

        def log(t):
            lines.append(str(t))
            self.log.appendPlainText(str(t))
            QtWidgets.QApplication.processEvents()
        try:
            self.result_dir = new_fighter.create(
                self.game, mid, name, "male" if self.male.isChecked() else "female", model,
                [c.currentData() for c in self.style_boxes], self.voice.currentData(), log=log,
                sidekick_model=side)
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.buttons.setEnabled(True)
            lp = editor_log.write(self.game, "New fighter " + name, lines, e)
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), "Could not make the fighter:\n%s%s"
                                          % (e, ("\n\nWhole log: %s" % lp) if lp else ""))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        editor_log.write(self.game, "New fighter " + name, lines)
        self.accept()
