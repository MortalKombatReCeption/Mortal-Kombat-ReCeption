"""Build tab: check an editor fighter against the game's limits, its name and mod details, switch it on
or off in the game, start the game, export a package to share and install packages from others."""
import os
import sys

from PySide6 import QtCore, QtGui, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import fighters  # noqa: E402
import build            # noqa: E402
from moves_tab import is_editor_mod   # noqa: E402

COLORS = {"ok": "#6c6", "info": "#9ab", "warn": "#db5", "error": "#e66"}
MARK = {"ok": "OK", "info": "i", "warn": "!", "error": "X"}


class BuildTab(QtWidgets.QWidget):
    changed = QtCore.Signal(str)
    installed = QtCore.Signal(str)        # mod id: the window rescans the fighters and selects it

    def __init__(self, parent=None):
        super().__init__(parent)
        self.game, self.f, self.own = "", None, False
        self.head = QtWidgets.QLabel("Pick a fighter on the left.")
        self.head.setWordWrap(True)
        install = QtWidgets.QPushButton("Install a package...")
        install.setToolTip("Install a fighter someone shared (.zip made with Export package)")
        install.clicked.connect(self._install)
        self.start_btn = QtWidgets.QPushButton("Start the game")
        self.start_btn.clicked.connect(self._start)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.head, 1)
        top.addWidget(install)
        top.addWidget(self.start_btn)

        # details
        self.fname = QtWidgets.QLineEdit()
        self.fname.setMaxLength(20)
        self.fname.setToolTip("Shown on the select screen and the health bar (capitals)")
        self.mname = QtWidgets.QLineEdit()
        self.version = QtWidgets.QLineEdit()
        self.author = QtWidgets.QLineEdit()
        self.desc = QtWidgets.QPlainTextEdit()
        self.desc.setFixedHeight(70)
        self.save_btn = QtWidgets.QPushButton("Save details")
        self.save_btn.clicked.connect(self._save)
        form = QtWidgets.QFormLayout()
        form.addRow("Fighter name", self.fname)
        form.addRow("Mod name (launcher)", self.mname)
        form.addRow("Version", self.version)
        form.addRow("Author", self.author)
        form.addRow("Description", self.desc)
        form.addRow("", self.save_btn)
        self.details = QtWidgets.QGroupBox("Details")
        self.details.setLayout(form)

        # in the game / share
        self.on = QtWidgets.QCheckBox("On in the game")
        self.on.toggled.connect(self._toggle)
        self.pics_btn = QtWidgets.QPushButton("Write pictures again")
        self.pics_btn.setToolTip("Put the HEAD / BODY pictures into the select-screen file again "
                                 "(needed after a fighter import rebuilt it without them)")
        self.pics_btn.clicked.connect(self._pictures)
        self.export_btn = QtWidgets.QPushButton("Export package...")
        self.export_btn.setToolTip("A .zip with everything of this fighter, to share or keep")
        self.export_btn.clicked.connect(self._export)
        self.folder_btn = QtWidgets.QPushButton("Open the mod folder")
        self.folder_btn.clicked.connect(self._folder)
        g = QtWidgets.QVBoxLayout()
        g.addWidget(self.on)
        g.addWidget(self.pics_btn)
        g.addWidget(self.export_btn)
        g.addWidget(self.folder_btn)
        g.addStretch(1)
        self.game_box = QtWidgets.QGroupBox("Game and sharing")
        self.game_box.setLayout(g)

        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.details, 3)
        row.addWidget(self.game_box, 1)

        # check
        self.check_btn = QtWidgets.QPushButton("Check again")
        self.check_btn.clicked.connect(self._check)
        self.summary = QtWidgets.QLabel("")
        self.results = QtWidgets.QListWidget()
        self.results.setWordWrap(True)
        ch = QtWidgets.QHBoxLayout()
        ch.addWidget(QtWidgets.QLabel("<b>Check</b> - will the game load this fighter?"))
        ch.addWidget(self.summary, 1)
        ch.addWidget(self.check_btn)

        self.log = QtWidgets.QLabel("")
        self.log.setWordWrap(True)
        self.log.setStyleSheet("color: #8c8")
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(top)
        lay.addLayout(row)
        lay.addLayout(ch)
        lay.addWidget(self.results, 1)
        lay.addWidget(self.log)
        self._enable(False)

    def _enable(self, on):
        for w in (self.details, self.on, self.pics_btn, self.export_btn, self.folder_btn, self.check_btn):
            w.setEnabled(on)

    # ---------------------------------------------------------------- loading
    def load(self, game, f):
        self.game, self.f = game, f
        self.own = is_editor_mod(game, f)
        self.log.setText("")
        self.results.clear()
        self.summary.setText("")
        self._enable(self.own)
        if not self.own:
            self.head.setText("%s - the Build tab is for your own fighters (Moves tab: Kopy Fighter). "
                              "Install a package and Start the game work for any." % f.name)
            for w in (self.fname, self.mname, self.version, self.author):
                w.setText("")
            self.desc.setPlainText("")
            return
        self.head.setText("%s - mods/%s. Everything you change in the editor is saved there at once; check it here, "
                          "then start the game or export a package." % (f.name, f.mod))
        ini = build.read_mod_ini(game, f.mod)
        import fighter_mod
        self.fname.setText(fighter_mod.EditMod(game, f.mod).roster.get("name", f.name))
        self.mname.setText(ini.get("name", ""))
        self.version.setText(ini.get("version", ""))
        self.author.setText(ini.get("author", ""))
        self.desc.setPlainText(ini.get("description", ""))
        self.on.blockSignals(True)
        self.on.setChecked(build.is_switched_on(game, f.mod))
        self.on.blockSignals(False)
        self._check()

    def _check(self):
        if not self.own:
            return
        self.results.clear()
        try:
            res = build.check(self.game, self.f.mod)
        except Exception as e:
            res = [("error", "the check failed: %s" % e)]
        n = {k: 0 for k in COLORS}
        for lv, t in res:
            n[lv] += 1
            it = QtWidgets.QListWidgetItem("[%s]  %s" % (MARK[lv], t))
            it.setForeground(QtGui.QColor(COLORS[lv]))
            self.results.addItem(it)
        if n["error"]:
            self.summary.setText("<span style='color:%s'>%d problem(s) to fix</span>" % (COLORS["error"], n["error"]))
        elif n["warn"]:
            self.summary.setText("<span style='color:%s'>ready, %d warning(s)</span>" % (COLORS["warn"], n["warn"]))
        else:
            self.summary.setText("<span style='color:%s'>ready to play</span>" % COLORS["ok"])

    # ---------------------------------------------------------------- actions
    def _save(self):
        msgs = []
        try:
            if self.fname.text().strip().upper() != self.f.name.upper():
                build.set_fighter_name(self.game, self.f.mod, self.fname.text())
                msgs.append("fighter name: %s" % self.fname.text().strip().upper())
            build.write_mod_details(self.game, self.f.mod, self.mname.text(), self.version.text(),
                                    self.author.text(), self.desc.toPlainText())
            msgs.append("mod.ini saved")
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Build", str(e))
            return
        self.installed.emit(self.f.mod)          # rescan: the name shows in the list
        self.changed.emit("; ".join(msgs))

    def _toggle(self, on):
        try:
            build.set_enabled(self.game, self.f.mod, on)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Build", str(e))
            return
        self.log.setText("%s is %s in the game (mods/load_order.txt)" % (self.f.name, "on" if on else "off"))
        self._check()

    def _pictures(self):
        msgs = []
        try:
            build.rewrite_pictures(self.game, self.f.mod, msgs.append)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Build", str(e))
            return
        self.log.setText("\n".join(msgs) or "no pictures of its own to write")
        self._check()

    def _export(self):
        last = QtCore.QSettings("mkdecomp", "editor").value("package_dir", os.path.expanduser("~"))
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export package", os.path.join(last, self.f.mod + ".zip"),
                                                     "Fighter package (*.zip)")
        if not p:
            return
        if not p.lower().endswith(".zip"):
            p += ".zip"
        QtCore.QSettings("mkdecomp", "editor").setValue("package_dir", os.path.dirname(p))
        msgs = []
        try:
            build.export(self.game, self.f.mod, p, msgs.append)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Build", str(e))
            return
        self.log.setText("\n".join(msgs))

    def _install(self):
        if not self.game:
            return
        last = QtCore.QSettings("mkdecomp", "editor").value("package_dir", os.path.expanduser("~"))
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Install a fighter package", last, "Fighter package (*.zip)")
        if not p:
            return
        try:
            mid, ini = build.package_info(p)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Install", "%s\n\n%s" % (os.path.basename(p), e))
            return
        replace = False
        if os.path.exists(fighters.mod_path(self.game, mid)):
            q = QtWidgets.QMessageBox.question(
                self, "Install", "mods/%s is installed already.\n\nReplace it? The old one is moved to "
                "backups/mods in the game folder." % mid)
            if q != QtWidgets.QMessageBox.Yes:
                return
            replace = True
        msgs = []
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            build.install(self.game, p, replace=replace, log=msgs.append)
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "Install", str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        QtWidgets.QMessageBox.information(self, "Install", "\n".join(msgs))
        self.installed.emit(mid)

    def _start(self):
        if not self.game:
            return
        try:
            build.start_game(self.game)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Start the game", str(e))
            return
        self.changed.emit("Starting the game (new fighters: extra select pages, R3 / Tab)")

    def _folder(self):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(fighters.mod_path(self.game, self.f.mod)))
