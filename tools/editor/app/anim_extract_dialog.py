"""Extract game animations: the game's own animations (the fighter's, the shared hit reactions / falls / get-ups,
every fatality's) on the fighter's model as a glTF file for Blender. tools/editor/anim_extract.py does the work;
an edited file comes back through the Animations tab (replace an animation, the grab, a fatality, the victory)."""
import os
import sys

from PySide6 import QtCore, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import anim_extract as AE   # noqa: E402

GLB = "glTF binary (*.glb)"


class AnimExtractDialog(QtWidgets.QDialog):
    def __init__(self, parent, game, fighter, show=None, opened=None):
        """show(anim) previews an animation on the fighter; opened(path) is called after an export the user
        wants to work on in the Animations tab (None = no such offer)"""
        super().__init__(parent)
        self.game, self.f, self.show, self.opened = game, fighter, show, opened
        self.setWindowTitle("Extract game animations - %s" % fighter.name)
        self.resize(620, 640)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            self.groups = AE.groups(game, fighter.path, fighter.sections)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        intro = QtWidgets.QLabel(
            "The game's animations on <b>%s</b>'s model, as a glTF file to open in Blender. Edit them there and bring "
            "them back in the Animations tab (as a replacement, the grab, a fatality or the victory pose)." % fighter.name)
        intro.setWordWrap(True)
        self.group = QtWidgets.QComboBox()
        for g in self.groups:
            self.group.addItem(("%s  (%s)" % (g.label, "this fighter" if g.source == "own" else "every fighter"))
                               if g.source == "own" else g.label)
        self.group.currentIndexChanged.connect(self._fill)
        self.list = QtWidgets.QListWidget()
        self.list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.list.currentRowChanged.connect(self._preview)
        sa = QtWidgets.QPushButton("Select all")
        sa.clicked.connect(self.list.selectAll)
        ex = QtWidgets.QPushButton("Export selected...")
        ex.clicked.connect(self._export)
        r = QtWidgets.QHBoxLayout()
        r.addWidget(sa)
        r.addStretch(1)
        r.addWidget(ex)

        pair = QtWidgets.QGroupBox("Two people (to edit a grab or a fatality with its opponent)")
        self.pa = QtWidgets.QComboBox()
        self.pb = QtWidgets.QComboBox()
        self.dist = QtWidgets.QDoubleSpinBox()
        self.dist.setRange(0.0, 5.0)
        self.dist.setSingleStep(0.05)
        self.dist.setSuffix(" m")
        self.dist.setSpecialValueText("automatic")
        self.dist.setToolTip("How far in front the opponent starts. Automatic = the fatality's own start distance "
                             "(1.3 m for other animations)")
        pe = QtWidgets.QPushButton("Export the pair...")
        pe.clicked.connect(self._export_pair)
        pl = QtWidgets.QFormLayout(pair)
        pl.addRow("The fighter plays", self.pa)
        pl.addRow("The opponent plays", self.pb)
        pl.addRow("Opponent in front", self.dist)
        pl.addRow("", pe)
        note = QtWidgets.QLabel("The opponent is a second copy of this model (skin \"opponent\"); pick it as the "
                                "opponent when you bring the file back. Every animation uses the game's standard "
                                "bones, so shared and fatality animations fit any fighter (tails, capes and other "
                                "extra bones only move in the fighter's own animations).")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray")
        close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(intro)
        lay.addWidget(self.group)
        lay.addWidget(self.list, 1)
        lay.addLayout(r)
        lay.addWidget(pair)
        lay.addWidget(note)
        lay.addWidget(close)
        self._fill()

    def _g(self):
        i = self.group.currentIndex()
        return self.groups[i] if 0 <= i < len(self.groups) else None

    def _fill(self, *_):
        g = self._g()
        self.list.clear()
        self.pa.clear()
        self.pb.clear()
        if not g:
            return
        for ii, an in g.anims:
            lab = "%s  (%d frames)" % (AE._clean(an.name), an.frames)
            it = QtWidgets.QListWidgetItem(lab)
            it.setData(QtCore.Qt.UserRole, "%s:%d" % (g.key, ii))
            self.list.addItem(it)
            self.pa.addItem(lab, "%s:%d" % (g.key, ii))
            self.pb.addItem(lab, "%s:%d" % (g.key, ii))
        # a fatality section: the performer's first animation and the victim's (FT_R_*)
        names = [AE._clean(an.name).lower() for ii, an in g.anims]
        perf = next((k for k, n in enumerate(names) if "2pl" not in n and "_r_" not in n and "cam" not in n), 0)
        vict = next((k for k, n in enumerate(names) if "_r_" in n), min(perf + 1, len(names) - 1))
        self.pa.setCurrentIndex(perf)
        self.pb.setCurrentIndex(vict)

    def _preview(self, row):
        g = self._g()
        if self.show and g and 0 <= row < len(g.anims):
            try:
                self.show(g.anims[row][1])
            except Exception:
                pass

    def _save_path(self, name):
        start = os.path.join(os.path.expanduser("~"), "".join(c if c.isalnum() or c in "_-" else "_" for c in name)
                             + ".glb")
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save animations", start, GLB)
        if p and not p.lower().endswith((".glb", ".gltf")):
            p += ".glb"
        return p

    def _done(self, path, what):
        if self.opened and QtWidgets.QMessageBox.question(
                self, "Extract", "%s\n\nSaved to %s.\n\nOpen it in the Animations tab now?" % (what, path)) \
                == QtWidgets.QMessageBox.Yes:
            self.opened(path)
            self.accept()
        elif not self.opened:
            QtWidgets.QMessageBox.information(self, "Extract", "%s\n\nSaved to %s." % (what, path))

    def _run(self, job):
        lines = []
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            job(lambda m: lines.append(str(m)))
        except BaseException as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "Extract", "%s\n\n%s" % (e, "\n".join(lines[-8:])))
            return None
        QtWidgets.QApplication.restoreOverrideCursor()
        return lines

    def _export(self):
        refs = [it.data(QtCore.Qt.UserRole) for it in self.list.selectedItems()]
        if not refs:
            QtWidgets.QMessageBox.information(self, "Extract", "Select one or more animations first.")
            return
        first = self.list.selectedItems()[0].text().split("  (")[0]
        p = self._save_path("%s_%s" % (self.f.name, first if len(refs) == 1 else "animations"))
        if p and self._run(lambda log: AE.export(self.game, self.f.path, p, refs, log=log)) is not None:
            self._done(p, "%d animation%s on %s's model." % (len(refs), "s" if len(refs) > 1 else "", self.f.name))

    def _export_pair(self):
        a, b = self.pa.currentData(), self.pb.currentData()
        if not a or not b:
            return
        p = self._save_path("%s_%s_pair" % (self.f.name, self.pa.currentText().split("  (")[0]))
        d = self.dist.value() or None
        if p and self._run(lambda log: AE.pair(self.game, self.f.path, p, a, b, d, log=log)) is not None:
            self._done(p, "Two-person clip: the fighter plays %s, the opponent %s."
                       % (self.pa.currentText().split("  (")[0], self.pb.currentText().split("  (")[0]))
