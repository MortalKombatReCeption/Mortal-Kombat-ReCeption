"""Moves tab: styles, specials, fatalities and the move list of a fighter. Only fighters made with the
editor (mods with editor.json) can be changed; for others the tab is read-only and offers a copy."""
import os
import re
import sys

from PySide6 import QtCore, QtGui, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import fighters  # noqa: E402
import fighter_mod      # noqa: E402
import input_edit as IE  # noqa: E402

BUTTONS = ["x", "y", "a", "b"]
KINDS = ["special", "air", "fatality", "harakiri"]
CATEGORY = {0: "Style 1", 1: "Style 2", 2: "Style 3", 3: "Special moves", 4: "Fatalities"}


def is_editor_mod(game, f):
    return bool(f and f.mod and os.path.exists(os.path.join(fighters.mod_path(game, f.mod), "editor.json")))


def suggest_id(name):
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return ("my_" + s)[:40] if s else ""


class CopyDialog(QtWidgets.QDialog):
    def __init__(self, game, f, parent=None):
        super().__init__(parent)
        self.game, self.f = game, f
        self.setWindowTitle("Kopy Fighter: %s" % f.name)
        self.name = QtWidgets.QLineEdit()
        self.name.setMaxLength(20)
        self.name.setPlaceholderText("name shown in the game, e.g. SHADOW %s" % f.name.upper())
        self.mid = QtWidgets.QLineEdit()
        self.mid.setPlaceholderText("folder name under mods/")
        self._auto = True
        self.name.textChanged.connect(lambda t: self._auto and self.mid.setText(suggest_id(t)))
        self.mid.textEdited.connect(lambda t: setattr(self, "_auto", False))
        form = QtWidgets.QFormLayout()
        form.addRow("New fighter name", self.name)
        form.addRow("Mod folder", self.mid)
        notes = ["This makes a NEW fighter of its own (%s stays as it is): it gets its own square on an extra page of the select screen (R3 / Tab). Use it as a template for a custom character, or just to play around." % f.name]
        if f.requires:
            notes.append("<b>It uses files, moves or sounds from: %s.</b> The game only loads your fighter "
                         "while those mods are installed and switched on." % ", ".join(f.requires))
        if not f.legacy:
            notes.append("Deception's own fighters can't be shown in the 3D preview yet (their moves and "
                         "styles can be edited).")
        lab = QtWidgets.QLabel("<br>".join(notes))
        lab.setWordWrap(True)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("Make fighter")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(lab)
        lay.addWidget(bb)
        self.result_dir = None

    def _ok(self):
        name = self.name.text().strip()
        if not name or not all(c.isalnum() or c in " -'." for c in name):
            QtWidgets.QMessageBox.warning(self, "Copy", "Use letters, digits, spaces, - ' . for the name.")
            return
        try:
            self.result_dir = fighter_mod.copy_fighter(self.game, self.f, self.mid.text().strip(), name, log=lambda s: None)
        except fighter_mod.EditorError as e:
            QtWidgets.QMessageBox.warning(self, "Copy", str(e))
            return
        self.accept()


class StyleDialog(QtWidgets.QDialog):
    """pick another fighter's style"""
    def __init__(self, game, fighters_list, me, slot, parent=None):
        super().__init__(parent)
        self.game = game
        self.setWindowTitle("Style %d: take a style from another fighter" % slot)
        self.resize(560, 420)
        self.list = QtWidgets.QListWidget()
        self.fs = [f for f in fighters_list if f.mod != me]
        for f in self.fs:
            it = QtWidgets.QListWidgetItem("%s   (%s)" % (f.name, f.source))
            self.list.addItem(it)
        self.styles = QtWidgets.QListWidget()
        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        self.list.currentRowChanged.connect(self._pick)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(self.list, 3)
        h.addWidget(self.styles, 2)
        info = QtWidgets.QLabel("Only fighters of installed, switched-on mods are listed. Weapon styles show "
                                "your fighter's own weapon model.")
        info.setWordWrap(True)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(h)
        lay.addWidget(self.note)
        lay.addWidget(info)
        lay.addWidget(bb)
        self.choice = None

    def _pick(self, row):
        self.styles.clear()
        if row < 0:
            return
        f = self.fs[row]
        try:
            mv = fighter_mod.fighter_moves(self.game, f)
            for s in mv["styles"]:
                if not s["module"]:
                    continue                 # empty slots (always the last ones)
                self.styles.addItem("%d  %s" % (s["slot"], s["name"]))
            self.styles.setCurrentRow(0)
        except Exception as e:
            self.styles.addItem("(can't read: %s)" % e)
        self.note.setText("<b>Needs the mod %s</b>: your fighter will only load while it is installed and on."
                          % ", ".join(f.requires) if f.requires else "From the game disc: always available.")

    def _ok(self):
        r, s = self.list.currentRow(), self.styles.currentRow()
        if r < 0 or s < 0 or not self.styles.item(s).text()[:1].isdigit():
            return
        self.choice = (self.fs[r], s + 1)
        self.accept()


def arrows(e):
    return IE.text(e["dirs"], e["button"])


_ALL_MOVES = {}                  # (game, fighter count) -> [(Fighter, move entry)]


def all_moves(game, fighters_list, me):
    key = (game, len(fighters_list))
    if key not in _ALL_MOVES:
        out = []
        for f in fighters_list:
            try:
                mv = fighter_mod.transplant_moves(game, f)
            except Exception:
                continue
            for e in mv:
                st, note = fighter_mod.move_status(f, e)
                out.append((f, dict(e, status=st, note=note)))
        _ALL_MOVES[key] = out
    return [(f, e) for f, e in _ALL_MOVES[key] if f.mod != me or me is None]


class MoveDialog(QtWidgets.QDialog):
    """every special move / fatality / hara-kiri of every installed fighter, to copy into yours"""
    KIND = {"special": "Special", "air": "Air special", "fatality": "Fatality", "harakiri": "Hara-kiri",
            "throw": "Throw (grab)"}

    def __init__(self, game, fighters_list, me, parent=None):
        super().__init__(parent)
        self.game = game
        self.setWindowTitle("Add a special move, fatality or hara-kiri")
        self.resize(900, 600)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("search a move or a fighter (e.g. teleport, fireball, Scorpion)")
        self.kind = QtWidgets.QComboBox()
        self.kind.addItems(["All kinds", "Special moves", "Fatalities", "Hara-kiris", "Throws / grabs (Black)"])
        self.hide_untested = QtWidgets.QCheckBox("only tested moves")
        self.list = QtWidgets.QTreeWidget()
        self.list.setHeaderLabels(["Move", "Fighter", "Kind", "Their input", "Tested"])
        self.list.setRootIsDecorated(False)
        self.list.setSortingEnabled(True)
        self.list.setColumnWidth(0, 250)
        self.list.setColumnWidth(1, 170)
        self.list.setColumnWidth(2, 90)
        self.list.setColumnWidth(3, 140)
        self.input = IE.InputEdit()
        self.slot = QtWidgets.QComboBox()
        self.slot.addItems(["Fatality 1", "Fatality 2"])
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            self.moves = all_moves(game, fighters_list, me)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.search.textChanged.connect(self._fill)
        self.kind.currentIndexChanged.connect(self._fill)
        self.hide_untested.toggled.connect(self._fill)
        self.list.currentItemChanged.connect(lambda *a: self._pick())
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(self.kind)
        top.addWidget(self.hide_untested)
        form = QtWidgets.QFormLayout()
        form.addRow("Your fighter's input", self.input)
        form.addRow("Fatality slot", self.slot)
        info = QtWidgets.QLabel("The move's script, its helper scripts, animations, effects and models are "
                                "copied into your fighter (both costumes). Sounds stay the original fighter's. "
                                "Only fighters of installed, switched-on mods are listed; [may not work] moves use "
                                "game code tied to particular fighters.")
        info.setWordWrap(True)
        info.setStyleSheet("color:#999")
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("Add move")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.list, 1)
        lay.addLayout(form)
        lay.addWidget(self.status)
        lay.addWidget(self.note)
        lay.addWidget(info)
        lay.addWidget(bb)
        self.choice = None
        self._fill()

    def _fill(self):
        q = self.search.text().lower().split()
        kinds = [None, ("special", "air"), ("fatality",), ("harakiri",), ("throw",)][self.kind.currentIndex()]
        self.list.setSortingEnabled(False)
        self.list.clear()
        for i, (f, e) in enumerate(self.moves):
            if kinds and e["kind"] not in kinds:
                continue
            if self.hide_untested.isChecked() and e["status"] != "ok":
                continue
            hay = ("%s %s %s %s" % (e["name"], e["func_name"], f.name, f.source)).lower()
            if q and not all(w in hay for w in q):
                continue
            mark = {"ok": "yes", "blocked": "not possible", "warn": "may not work"}.get(e["status"], "")
            it = QtWidgets.QTreeWidgetItem([e["name"], f.name, self.KIND.get(e["kind"], e["kind"]),
                                            arrows(e), mark])
            it.setData(0, QtCore.Qt.UserRole, i)
            it.setToolTip(0, e["func_name"] + ("  -  " + e["note"] if e.get("note") else ""))
            f3 = it.font(3)
            f3.setPointSize(f3.pointSize() + 2)
            it.setFont(3, f3)
            it.setForeground(3, QtGui.QBrush(QtGui.QColor(IE.BUTTON_COLOUR.get(e["button"], "#ddd"))))
            if e["status"] == "blocked":
                it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEnabled)
            self.list.addTopLevelItem(it)
        self.list.setSortingEnabled(True)
        self.list.sortItems(1, QtCore.Qt.AscendingOrder)
        if self.list.topLevelItemCount():
            self.list.setCurrentItem(self.list.topLevelItem(0))

    def _cur(self):
        it = self.list.currentItem()
        return self.moves[it.data(0, QtCore.Qt.UserRole)] if it is not None else (None, None)

    def _pick(self):
        f, e = self._cur()
        if not e:
            return
        self.input.set(e["dirs"], "black" if e["kind"] == "throw" else e["button"] if e["button"] in BUTTONS else "x")
        self.slot.setEnabled(e["kind"] == "fatality")
        if e["kind"] == "fatality":
            self.slot.setCurrentIndex(max(0, min(1, e.get("slot", 1) - 1)))
        self.status.setText({"ok": "Tested: works when given to another fighter.",
                             "blocked": "<b>Not possible:</b> " + e.get("note", ""),
                             "warn": "<b>Warning:</b> " + e.get("note", ""),
                             "untested": "Not tested in a transplant yet."}.get(e.get("status"), "")
                            + (" (%s)" % e["note"] if e.get("status") == "ok" and e.get("note") else ""))
        self.note.setText("<b>Needs the mod %s</b>: your fighter will only load while it is installed and on."
                          % ", ".join(f.requires) if f.requires else "%s is on the game disc: always available." % f.name)

    def _ok(self):
        f, e = self._cur()
        if not e:
            return
        if not self.input.dirs and e["kind"] != "throw":
            QtWidgets.QMessageBox.warning(self, "Move", "Give the move at least one direction.")
            return
        if e["kind"] == "throw" and QtWidgets.QMessageBox.question(
                self, "Throw", "%s's throw replaces your fighter's throw (the Black button). Go on?" % f.name) \
                != QtWidgets.QMessageBox.Yes:
            return
        if e.get("status") == "blocked":
            QtWidgets.QMessageBox.warning(self, "Move", "This move can't be given to another fighter:\n" + e.get("note", ""))
            return
        self.choice = dict(donor=f, func_name=e["func_name"], kind=e["kind"], name=e["name"],
                           button=self.input.button, dirs=list(self.input.dirs),
                           window=e.get("window"), slot=self.slot.currentIndex() + 1)
        self.accept()


class MovesTab(QtWidgets.QWidget):
    copied = QtCore.Signal(str)          # new mod id
    edited = QtCore.Signal()             # the fighter's files changed

    def __init__(self, parent=None):
        super().__init__(parent)
        self.game, self.f, self.all = "", None, []
        self.edit = None
        self.head = QtWidgets.QLabel("Pick a fighter on the left.")
        self.head.setWordWrap(True)
        self.copy_btn = QtWidgets.QPushButton("Kopy Fighter...")
        self.copy_btn.clicked.connect(self._copy)

        self.styles = QtWidgets.QTableWidget(3, 4)
        self.styles.setHorizontalHeaderLabels(["Style", "Module", "", ""])
        self.styles.verticalHeader().setVisible(True)
        self.styles.horizontalHeader().setStretchLastSection(False)
        self.styles.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        self.styles.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        self.styles.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.styles.setMaximumHeight(130)

        self.sp = QtWidgets.QTableWidget(0, 7)
        self.sp.setHorizontalHeaderLabels(["Type", "Move (script)", "Name in the move list", "Input (click to change)", "Window", "",
                                           "Character"])
        self.sp.setColumnHidden(6, True)          # only sidekick fighters (two characters, tools/editor/sidekick.py)
        self.sp.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        self.sp.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        self.sp.setColumnWidth(3, 190)
        self.add_btn = QtWidgets.QPushButton("Add special")
        self.add_btn.clicked.connect(lambda: self._add_row({"kind": "special", "button": "x", "func": 1, "dirs": ["down", "back"],
                                                            "window": None, "id": None, "extra": []}))
        self.take_btn = QtWidgets.QPushButton("Add any special move / fatality...")
        self.take_btn.clicked.connect(self._take)
        self.save_btn = QtWidgets.QPushButton("Save moves")
        self.save_btn.clicked.connect(self._save)
        self.revert_btn = QtWidgets.QPushButton("Revert")
        self.revert_btn.clicked.connect(lambda: self.load(self.game, self.f, self.all))

        self.throw_lab = QtWidgets.QLabel("")
        self.throw_btn = QtWidgets.QPushButton("Change throw...")
        self.throw_btn.setToolTip("Give your fighter another fighter's throw / grab (the Black button)")
        self.throw_btn.clicked.connect(lambda: self._take(throws=True))

        self.ml = QtWidgets.QTreeWidget()
        self.ml.setHeaderLabels(["Move list (pause menu)", "Input"])
        self.ml.setColumnWidth(0, 260)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.head, 1)
        self.scratch_btn = QtWidgets.QPushButton("Kreate New Fighter...")
        self.scratch_btn.clicked.connect(lambda: self.window().new_from_scratch())
        top.addWidget(self.scratch_btn)
        top.addWidget(self.copy_btn)
        btns = QtWidgets.QHBoxLayout()
        btns.addWidget(self.add_btn)
        btns.addWidget(self.take_btn)
        btns.addStretch(1)
        btns.addWidget(self.revert_btn)
        btns.addWidget(self.save_btn)
        left = QtWidgets.QVBoxLayout()
        left.addWidget(QtWidgets.QLabel("<b>Fighting styles</b>"))
        left.addWidget(self.styles)
        left.addWidget(QtWidgets.QLabel("<b>Special moves and fatalities</b>  (inputs as if facing right: "
                                        "\u2192 towards the opponent; click an input to change it; Save moves "
                                        "also updates the pause menu's move list)"))
        left.addWidget(self.sp, 1)
        left.addLayout(btns)
        trow = QtWidgets.QHBoxLayout()
        trow.addWidget(self.throw_lab, 1)
        trow.addWidget(self.throw_btn)
        left.addLayout(trow)
        split = QtWidgets.QSplitter()
        lw = QtWidgets.QWidget()
        lw.setLayout(left)
        split.addWidget(lw)
        split.addWidget(self.ml)
        split.setSizes([700, 330])
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(split, 1)

    # ------------------------------------------------------------------ load
    def reload(self, game, f, all_fighters):
        """the fighter was changed in another tab: read it again, keep edits not saved yet"""
        try:
            rows = self._rows() if self.edit else None
        except fighter_mod.EditorError:
            rows = None
        self.load(game, f, all_fighters)
        if rows is not None and self.edit:
            self.sp.setRowCount(0)
            for e in rows:
                self._add_row(e)

    def load(self, game, f, all_fighters):
        self.game, self.f, self.all = game, f, all_fighters
        self.edit = None
        editable = is_editor_mod(game, f)
        try:
            if editable:
                self.edit = fighter_mod.EditMod(game, f.mod)
                self.mv = self.edit.moves()
            else:
                self.mv = fighter_mod.fighter_moves(game, f)
        except Exception as e:
            self.head.setText("%s: can't read the moves (%s)" % (f.name, e))
            self.sp.setRowCount(0)
            return
        req = [m for m in f.requires if m != f.mod]
        needs = ("  Needs the mod(s): <b>%s</b>." % ", ".join(req)) if req else ""
        if editable:
            self.head.setText("<b>%s</b> (your fighter, mods/%s).%s" % (f.name, f.mod, needs))
        else:
            self.head.setText("<b>%s</b> (%s) is read-only here: use Kopy Fighter to edit a copy of it%s.%s"
                              % (f.name, f.source, "" if f.mod is None and not needs else
                                 " (the Styles tab can change a mod's fighter itself)", needs))
        self.copy_btn.setVisible(True)
        for w in (self.add_btn, self.take_btn, self.save_btn, self.revert_btn, self.throw_btn):
            w.setEnabled(editable)
        try:
            tf = fighter_mod.throw_func(f) if f.main else None
        except Exception:
            tf = None
        self.throw_lab.setText("<b>Throw / grab</b> (%s button): %s" % (IE.html([], "black", 10),
                               tf or '<span style="color:#e88">none (the Black button does nothing)</span>'))
        self.styles.setRowCount(len(self.mv["styles"]))
        filled = sum(1 for s in self.mv["styles"] if s["module"])
        for r, s in enumerate(self.mv["styles"]):
            empty = not s["module"]
            self.styles.setItem(r, 0, QtWidgets.QTableWidgetItem("(no style)" if empty else s["name"]))
            self.styles.setItem(r, 1, QtWidgets.QTableWidgetItem(s["module"]))
            b = QtWidgets.QPushButton("Add..." if empty else "Replace...")
            b.setEnabled(editable and r <= filled)           # the slots fill up in order
            b.clicked.connect(lambda _=False, slot=r + 1: self._replace_style(slot))
            self.styles.setCellWidget(r, 2, b)
            b = QtWidgets.QPushButton("Remove")
            b.setEnabled(editable and not empty and s.get("attacks") != 0)
            b.clicked.connect(lambda _=False, slot=r + 1: self._remove_style(slot))
            self.styles.setCellWidget(r, 3, b)
        self.sp.setRowCount(0)
        for e in self.mv["specials"]:
            self._add_row(e)
        self.sp.setColumnHidden(6, not (self.edit is not None and self.edit.is_sidekick()))
        self.sp.setEditTriggers(QtWidgets.QAbstractItemView.AllEditTriggers if editable else QtWidgets.QAbstractItemView.NoEditTriggers)
        self.ml.clear()
        groups = {}
        for c, n, i in self.mv["movelist"]:
            if c not in groups:
                label = CATEGORY.get(c, "Category %d" % c)
                if c < 3 and c < len(self.mv["styles"]):
                    label += ": " + self.mv["styles"][c]["name"]
                groups[c] = QtWidgets.QTreeWidgetItem([label])
                self.ml.addTopLevelItem(groups[c])
            groups[c].addChild(QtWidgets.QTreeWidgetItem([n, IE.game_input(i)]))
        for c, g in groups.items():
            g.setExpanded(c >= 3)

    def _add_row(self, e):
        editable = self.edit is not None
        r = self.sp.rowCount()
        self.sp.insertRow(r)
        kind = QtWidgets.QComboBox()
        kind.addItems(KINDS)
        kind.setCurrentText(e["kind"])
        move = QtWidgets.QComboBox()
        self._fill_moves(move, e["kind"], e["func"])
        kind.currentTextChanged.connect(lambda k, mv=move: self._fill_moves(mv, k, 1))
        name = QtWidgets.QLineEdit(e.get("name") or "")
        name.setMaxLength(30)
        name.setPlaceholderText("(not in the move list)")
        name.setProperty("orig", e.get("name") or "")
        name.setEnabled(e["kind"] in ("special", "air"))
        kind.currentTextChanged.connect(lambda k, w=name: w.setEnabled(k in ("special", "air")))
        inputs = IE.InputCell(e["dirs"], e["button"] if e["button"] in BUTTONS else "x")
        win = QtWidgets.QSpinBox()
        win.setRange(0, 120)
        win.setSpecialValueText("default")
        win.setValue(e.get("window") or 0)
        rm = QtWidgets.QPushButton("Remove")
        rm.clicked.connect(lambda _=False, w=rm: self._remove(w))
        who = QtWidgets.QComboBox()
        who.addItems(["First", "Second"])
        who.setCurrentIndex(1 if e.get("partner") else 0)
        who.setToolTip("Sidekick fighters: whose move this is (the second character's moves only work while it is out)")
        for c, w in enumerate((kind, move, name, inputs, win, rm, who)):
            if not editable:
                w.setEnabled(False)
            self.sp.setCellWidget(r, c, w)
        self.sp.setRowHeight(r, 34)
        kind.setProperty("extra", e)

    def _fill_moves(self, combo, kind, cur):
        combo.clear()
        if kind == "fatality":
            combo.addItems(["Fatality 1", "Fatality 2"])
            combo.setCurrentIndex(max(0, min(1, cur - 1)))
            return
        if kind == "harakiri":            # record 3 of the fatality table, done by the loser while dizzy
            combo.addItem("Hara-kiri")
            return
        funcs = self.mv.get("functions", [])
        names = {}
        for e in self.mv["specials"]:
            if e["kind"] not in ("fatality", "harakiri"):
                names[e["func"]] = e["name"]
        for i, fn in enumerate(funcs):
            combo.addItem(("%s  -  %s" % (names[i + 1], fn)) if i + 1 in names else fn, i + 1)
        combo.setCurrentIndex(max(0, cur - 1))

    def _remove(self, w):
        for r in range(self.sp.rowCount()):
            if self.sp.cellWidget(r, 5) is w:
                self.sp.removeRow(r)
                return

    # ------------------------------------------------------------------ actions
    def _rows(self):
        out = []
        for r in range(self.sp.rowCount()):
            kind = self.sp.cellWidget(r, 0)
            e0 = kind.property("extra") or {}
            k = kind.currentText()
            cell = self.sp.cellWidget(r, 3)
            dirs = list(cell.dirs)
            if not dirs:
                raise fighter_mod.EditorError("row %d: the input has no direction" % (r + 1))
            mv = self.sp.cellWidget(r, 1)
            func = mv.currentIndex() + 1 if k == "fatality" else 3 if k == "harakiri" else mv.currentData()
            out.append({"kind": k, "button": cell.button, "func": func, "partner": self.sp.cellWidget(r, 6).currentIndex() == 1,
                        "dirs": dirs, "window": self.sp.cellWidget(r, 4).value() or None,
                        "id": e0.get("id") if e0.get("kind") == k and e0.get("func") == func else None,
                        "extra": e0.get("extra", []) if e0.get("kind") == k and e0.get("func") == func else []})
        return out

    def _save(self):
        try:
            rows = self._rows()
        except fighter_mod.EditorError as e:
            QtWidgets.QMessageBox.warning(self, "Moves", str(e))
            return
        names = {}
        for r in range(self.sp.rowCount()):
            w = self.sp.cellWidget(r, 2)
            if w.isEnabled() and w.text().strip() and w.text().strip().upper() != (w.property("orig") or "").upper():
                names[rows[r]["func"]] = w.text().strip()
        clash = {}
        for e in rows:
            key = (e["button"], tuple(e["dirs"]), e["kind"] in ("fatality", "harakiri"), e["kind"] == "air", e.get("partner", False))
            clash.setdefault(key, []).append(e)
        dup = [v for v in clash.values() if len(v) > 1]
        if dup and QtWidgets.QMessageBox.question(
                self, "Moves", "%d inputs are used by more than one move (%s); only one of them will work.\n\nSave anyway?"
                % (len(dup), ", ".join(arrows(v[0]) for v in dup))) != QtWidgets.QMessageBox.Yes:
            return
        self.edit.set_specials(rows, names)
        self.load(self.game, self.f, self.all)
        self.edited.emit()
        self.window().statusBar().showMessage("Saved mods/%s/roster.ini" % self.f.mod, 5000)

    def _replace_style(self, slot):
        d = StyleDialog(self.game, self.all, self.f.mod, slot, self)
        if not d.exec() or not d.choice:
            return
        donor, dslot = d.choice
        new_req = [m for m in donor.requires if m not in self.edit.requires()]
        if new_req and QtWidgets.QMessageBox.question(
                self, "Style", "This style comes from %s.\nYour fighter will then need the mod(s) %s installed "
                "and switched on, or the game won't load it.\n\nTake the style?" % (donor.name, ", ".join(new_req))) \
                != QtWidgets.QMessageBox.Yes:
            return
        log = []
        try:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            self.edit.replace_style(slot, donor, dslot, log=log.append)
        except fighter_mod.EditorError as e:
            QtWidgets.QMessageBox.warning(self, "Style", str(e))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.window().statusBar().showMessage("; ".join(log), 8000)
        self.load(self.game, self.f, self.all)
        self.edited.emit()

    def _remove_style(self, slot):
        st = self.mv["styles"]
        name = st[slot - 1]["name"]
        if sum(1 for s in st if s["module"]) > 1:
            text = "Remove %s from %s?" % (name, self.f.name)
            if slot < 3 and st[slot]["module"]:
                text += "\nThe styles after it move up a slot."
        else:
            text = ("%s is the last style. Take its attacks away?\n\n%s will still stand, walk, jump, block and use "
                    "special moves (the game needs a style for that), but the X, Y, A and B buttons do nothing on "
                    "their own." % (name, self.f.name))
        if str(slot) in self.edit.info.get("styles", {}):
            text += "\n\nYou made this style in the Styles tab. It is deleted and can't be brought back."
        else:
            text += "\n\nYou can add a style again at any time."
        if QtWidgets.QMessageBox.question(self, "Remove style", text) != QtWidgets.QMessageBox.Yes:
            return
        if self.save_btn.isEnabled():
            try:
                self.edit.set_specials(self._rows())     # keep unsaved edits of the table
            except fighter_mod.EditorError as e:
                QtWidgets.QMessageBox.warning(self, "Moves", str(e))
                return
        log = []
        try:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            self.edit.remove_style(slot, log=log.append)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Remove style", str(e))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.window().statusBar().showMessage("; ".join(log), 8000)
        self.load(self.game, self.f, self.all)
        self.edited.emit()

    def _take(self, throws=False):
        d = MoveDialog(self.game, self.all, self.f.mod, self)
        if throws:
            d.kind.setCurrentIndex(4)
        if not d.exec() or not d.choice:
            return
        c = d.choice
        partner = False
        if self.edit.is_sidekick():
            who, ok = QtWidgets.QInputDialog.getItem(self, "Move", "Whose move is it?", ["First character", "Second character"], 0, False)
            if not ok:
                return
            partner = who.startswith("Second")
        new_req = [m for m in c["donor"].requires if m not in self.edit.requires()]
        if new_req and QtWidgets.QMessageBox.question(
                self, "Move", "This move comes from %s.\nYour fighter will then need the mod(s) %s installed "
                "and switched on, or the game won't load it.\n\nAdd the move?" % (c["donor"].name, ", ".join(new_req))) \
                != QtWidgets.QMessageBox.Yes:
            return
        clash = [e for e in self.mv["specials"] if e["button"] == c["button"] and e["dirs"] == c["dirs"]
                 and (e["kind"] in ("fatality", "harakiri")) == (c["kind"] in ("fatality", "harakiri"))
                 and bool(e.get("partner")) == partner]
        if clash and QtWidgets.QMessageBox.question(
                self, "Move", "%s already uses that button and input; only one of the two will work.\n\n"
                "Add the move anyway (change the input later)?" % clash[0]["name"]) != QtWidgets.QMessageBox.Yes:
            return
        if self.save_btn.isEnabled():
            try:
                self.edit.set_specials(self._rows())     # keep unsaved edits of the table
            except fighter_mod.EditorError as e:
                QtWidgets.QMessageBox.warning(self, "Moves", str(e))
                return
        log = []
        try:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            self.edit.add_move(c["donor"], c["func_name"], c["kind"], c["button"], c["dirs"],
                               window=c["window"] if c["kind"] not in ("fatality", "harakiri") else None, slot=c["slot"], name=c["name"], log=log.append,
                               partner=partner)
        except fighter_mod.EditorError as e:
            QtWidgets.QMessageBox.warning(self, "Move", str(e))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.window().statusBar().showMessage(log[-1] if log else "", 10000)
        self.load(self.game, self.f, self.all)
        self.edited.emit()

    def _copy(self):
        if not self.f:
            return
        d = CopyDialog(self.game, self.f, self)
        if d.exec() and d.result_dir:
            self.copied.emit(os.path.basename(d.result_dir))
