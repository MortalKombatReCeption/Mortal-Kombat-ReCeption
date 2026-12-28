"""Styles tab: the three fighting styles of a fighter. Editor fighters and the fighters of installed mods
(imported ones too) can get a style of their own in any slot: a name, a HUD label, and every button / direction filled with an attack taken from any style
of any installed fighter (combo follow-ups and animations come along). A made style is kept as a recipe
(editor.json) and a saved copy of its base, so it can be changed and made again any time."""
import os
import sys

from PySide6 import QtCore, QtGui, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import fighters          # noqa: E402
import style_maker as sm   # noqa: E402
from moves_tab import is_editor_mod   # noqa: E402
from new_fighter_dialog import style_choices   # noqa: E402
from pictures_tab import qimage, checker      # noqa: E402

FILTER = "Pictures (*.png *.jpg *.jpeg *.bmp *.webp *.tga);;All files (*)"


def label_pixmap(im, scale=2):
    pm = checker(im.width * scale, im.height * scale)
    p = QtGui.QPainter(pm)
    p.drawPixmap(0, 0, qimage(im).scaled(im.width * scale, im.height * scale))
    p.end()
    return pm


class AttackDialog(QtWidgets.QDialog):
    """pick an attack from any style of any installed fighter"""
    def __init__(self, parent, choices, slot_text, weapon, cache):
        super().__init__(parent)
        self.setWindowTitle("Attack for %s" % slot_text)
        self.choices, self.cache, self.result = choices, cache, None
        self.style = QtWidgets.QComboBox()
        self.style.setEditable(True)
        self.style.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.style.completer().setFilterMode(QtCore.Qt.MatchContains)
        self.style.completer().setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        for label, v in choices:
            self.style.addItem(label, v)
        self.list = QtWidgets.QTreeWidget()
        self.list.setHeaderLabels(["Input in that style", "Move", "Script function"])
        self.list.setColumnWidth(0, 130)
        self.list.setColumnWidth(1, 220)
        self.list.itemDoubleClicked.connect(lambda *a: self.accept())
        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: #d98")
        self.weapon = weapon
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("Use this attack")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel("Style to take it from (type to search):"))
        lay.addWidget(self.style)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.note)
        lay.addWidget(bb)
        self.style.currentIndexChanged.connect(self._fill)
        self.resize(640, 520)
        self._fill()

    def _fill(self):
        self.list.clear()
        v = self.style.currentData()
        if not v:
            return
        f, slot = v
        try:
            st = self.cache.get((sm.fighter_key(f), slot)) or sm.Style.of(f, slot)
        except Exception as e:
            self.note.setText("can't read that style: %s" % e)
            return
        self.cache[(sm.fighter_key(f), slot)] = st
        if st.weapon != self.weapon:
            self.note.setText("%s is a %s style and this one is %s: its attacks can't be used here." % (
                st.name, "weapon" if st.weapon else "hand-to-hand", "a weapon style" if self.weapon else "hand-to-hand"))
        else:
            self.note.setText("")
        seen = set()
        for i, lab, fi, fn, mn in st.attacks():
            if fi in seen:
                continue
            seen.add(fi)
            it = QtWidgets.QTreeWidgetItem([lab, mn, fn])
            it.setData(0, QtCore.Qt.UserRole, (st, fn))
            it.setDisabled(st.weapon != self.weapon)
            self.list.addTopLevelItem(it)

    def accept(self):
        it = self.list.currentItem()
        if not it or it.isDisabled():
            return
        st, fn = it.data(0, QtCore.Qt.UserRole)
        self.result = (st, fn)
        super().accept()


class NewStyleDialog(QtWidgets.QDialog):
    def __init__(self, parent, choices, current_text):
        super().__init__(parent)
        self.setWindowTitle("Make a fighting style")
        self.name = QtWidgets.QLineEdit()
        self.name.setMaxLength(24)
        self.name.setPlaceholderText("e.g. PANKRATION")
        self.base = QtWidgets.QComboBox()
        self.base.setEditable(True)
        self.base.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.base.completer().setFilterMode(QtCore.Qt.MatchContains)
        self.base.completer().setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        if current_text is not None:                  # None: an empty slot
            self.base.addItem("(this slot's current style: %s)" % current_text, None)
        for label, v in choices:
            self.base.addItem(label, v)
        form = QtWidgets.QFormLayout()
        form.addRow("Style name", self.name)
        form.addRow("Start from", self.base)
        help_ = QtWidgets.QLabel(
            "The new style starts as a copy of this style: its stance, walk, blocks, jumps and the "
            "computer opponent's tactics come from it, and so does the weapon of a weapon style. Then "
            "change any attack in the table. Pick a weapon style here if the style should use a weapon.")
        help_.setWordWrap(True)
        help_.setStyleSheet("color: #aaa")
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("Make style")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(help_)
        lay.addWidget(bb)
        self.resize(560, 200)

    def _ok(self):
        try:
            sm.file_stem(self.name.text())
        except sm.StyleError as e:
            QtWidgets.QMessageBox.warning(self, "Style", str(e))
            return
        self.accept()


class StylesTab(QtWidgets.QWidget):
    changed = QtCore.Signal(str)
    copy_wanted = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.game = self.f = self.cur = None
        self.cache = {}
        self.choices = None
        self.slot = QtWidgets.QComboBox()
        self.slot.currentIndexChanged.connect(self._show)
        self.make_btn = QtWidgets.QPushButton("Make a new style in this slot...")
        self.make_btn.clicked.connect(self._make)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("Style slot:"))
        top.addWidget(self.slot, 1)
        top.addWidget(self.make_btn)
        self.orig_btn = QtWidgets.QPushButton("Put the original style back")
        self.orig_btn.clicked.connect(self._restore)
        top.addWidget(self.orig_btn)

        self.title = QtWidgets.QLabel("")
        self.title.setStyleSheet("font-weight: bold")
        self.label = QtWidgets.QLabel()
        self.label.setFixedHeight(70)
        self.name = QtWidgets.QLineEdit()
        self.name.setMaxLength(24)
        self.name.editingFinished.connect(self._renamed)
        self.pic_btn = QtWidgets.QPushButton("Label picture...")
        self.pic_btn.clicked.connect(self._pick_label)
        self.text_btn = QtWidgets.QPushButton("Label from the name")
        self.text_btn.clicked.connect(self._text_label)
        nrow = QtWidgets.QHBoxLayout()
        nrow.addWidget(QtWidgets.QLabel("Name"))
        nrow.addWidget(self.name, 1)
        nrow.addWidget(self.pic_btn)
        nrow.addWidget(self.text_btn)

        self.table = QtWidgets.QTreeWidget()
        self.table.setHeaderLabels(["Input", "Move", "Taken from", "Script function"])
        self.table.setColumnWidth(0, 120)
        self.table.setColumnWidth(1, 230)
        self.table.setColumnWidth(2, 260)
        self.table.itemDoubleClicked.connect(lambda *a: self._change())
        self.change_btn = QtWidgets.QPushButton("Change attack...")
        self.change_btn.clicked.connect(self._change)
        self.clear_btn = QtWidgets.QPushButton("No attack")
        self.clear_btn.clicked.connect(self._clear)
        self.reset_btn = QtWidgets.QPushButton("Back to the base style's")
        self.reset_btn.clicked.connect(self._reset)
        self.apply_btn = QtWidgets.QPushButton("Build style into the fighter")
        self.apply_btn.setStyleSheet("font-weight: bold")
        self.apply_btn.clicked.connect(self._apply)
        bar = QtWidgets.QHBoxLayout()
        for b in (self.change_btn, self.clear_btn, self.reset_btn):
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(self.apply_btn)
        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: #aaa")

        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.title)
        lay.addWidget(self.label)
        lay.addLayout(nrow)
        lay.addWidget(self.table, 1)
        lay.addLayout(bar)
        lay.addWidget(self.note)
        self.pending = {}          # table index -> (fighter key, slot, function) | None, not built yet
        self.label_png = None

    # ------------------------------------------------------------------ loading
    def load(self, game, f, fs=None):
        self.game, self.f = game, f
        self.fs = fs or fighters.scan(game)
        self.own = is_editor_mod(game, f)
        self.mod = sm.mod_of(game, f)            # None = the game disc's own file: only a copy can be changed
        self.editable = self.mod is not None
        self.pending, self.label_png = {}, None
        self.slot.blockSignals(True)
        self.slot.clear()
        seen = {}
        names = sm.slot_modules(f)
        for k in range(3):
            if not names[k]:                     # no style here; an own fighter can get one in the first such slot
                if self.own:
                    self.slot.addItem("%d: (no style)" % (k + 1), k + 1)
                    break
                continue
            try:
                st = sm.Style.of(f, k + 1)
                if not self.own and st.module_name in seen:
                    continue                     # one style in several slots (Motaro): listed once
                seen[st.module_name] = k
                self.slot.addItem("%d: %s" % (k + 1, st.name), k + 1)
            except Exception as e:
                if k and not self.own:
                    continue                     # Armageddon's fighters have two styles
                self.slot.addItem("%d: (can't read: %s)" % (k + 1, e), k + 1)
        self.slot.blockSignals(False)
        self.make_btn.setText("Make a new style in this slot..." if self.editable else "Kopy this fighter to make styles...")
        self._show()

    def _recipe(self):
        return sm.recipes(self.game, self.mod, self.f).get(str(self.slot.currentData())) if self.editable else None

    def _show(self):
        self.table.clear()
        slot = self.slot.currentData()
        if not slot:
            return
        if not sm.slot_modules(self.f)[slot - 1]:
            self.cur = None
            self.title.setText("No style in this slot")
            self.label.setPixmap(QtGui.QPixmap())
            self.name.setText("")
            self.orig_btn.setVisible(False)
            for w in (self.name, self.pic_btn, self.text_btn, self.change_btn, self.clear_btn, self.reset_btn, self.apply_btn):
                w.setEnabled(False)
            self.note.setText("\"Make a new style in this slot\" gives the fighter one more style. The Moves tab "
                              "adds a whole style of another fighter, and removes styles.")
            return
        try:
            st = sm.Style.of(self.f, slot)
        except Exception as e:
            self.title.setText("can't read style %d: %s" % (slot, e))
            return
        self.cur = st
        rec = self._recipe()
        made = rec is not None
        self.orig_btn.setVisible(self.editable and not self.own)
        self.orig_btn.setEnabled(made)
        self.title.setText("%s  -  %s%s" % (st.name, "weapon style" if st.weapon else "hand-to-hand",
                                             ("  -  made here from %s" % rec["base"]) if made else ""))
        try:
            self.label.setPixmap(label_pixmap(sm.label_preview(st.label_sec)))
        except Exception:
            self.label.setPixmap(QtGui.QPixmap())
        self.name.setText(rec["name"] if made else st.name)
        for w in (self.name, self.pic_btn, self.text_btn, self.change_btn, self.clear_btn, self.reset_btn, self.apply_btn):
            w.setEnabled(made)
        assign = dict(rec["assign"]) if made else {}
        assign.update({str(k): v for k, v in self.pending.items()})
        tab = st.table()
        for i in range(25):
            fi = tab[i]
            key = str(i)
            if key in assign:
                v = assign[key]
                src = "(no attack)" if v is None else self._sname(v[0], v[1])
            else:
                src = "base style"
            mv = st.move_name(i) if fi else ""
            fn = st.func_name(fi) if fi else "-"
            if i in self.pending:
                v = self.pending[i]
                fn = "-" if v is None else v[2]
                mv = "(not built yet)"
            it = QtWidgets.QTreeWidgetItem([sm.slot_label(i), mv, src, fn])
            it.setData(0, QtCore.Qt.UserRole, i)
            if i in self.pending:
                for c in range(4):
                    it.setForeground(c, QtGui.QBrush(QtGui.QColor(230, 200, 90)))
            self.table.addTopLevelItem(it)
        if not self.editable:
            self.note.setText("This is one of the game's own fighters. They are never changed: Kopy makes a new "
                              "fighter from this one, which you can then give any style.")
        elif not made and not self.own:
            self.note.setText("This fighter belongs to the mod \"%s\". \"Make a new style in this slot\" changes the "
                              "fighter inside that mod, in both costumes. The original style is kept, and your "
                              "styles are built again when you import the mod again." % self.mod)
        elif not made:
            self.note.setText("This slot holds a style taken whole from another fighter. \"Make a new style in "
                              "this slot\" turns it into a style of your own (name, label, attacks).")
        else:
            self.note.setText("Double-click a row to put another attack on that button. Changes are built into "
                              "the fighter with \"Build style into the fighter\". The 'extra' rows are a fifth "
                              "row of the game's table; some styles put an attack there, most repeat B.")

    def _sname(self, key, slot):
        st = self.cache.get((key, slot))
        if st is None:
            try:
                st = self.cache[(key, slot)] = sm.Style.of(sm.find_key(self.fs, key), slot)
            except Exception:
                return "%s style %d" % (self._fname(key), slot)
        return st.source

    def _fname(self, key):
        try:
            return sm.find_key(self.fs, key).name
        except sm.StyleError:
            return key + " (not installed)"

    # ------------------------------------------------------------------ actions
    def _choices(self):
        if self.choices is None:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                self.choices = style_choices(self.game, self.fs)
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
        return self.choices

    def _confirm_needs(self, fs_):
        """attacks or styles of other mods: the changed fighter's mod then needs those mods"""
        have = set(fighters.mod_requires(self.game, self.mod)) | {self.mod}
        new = [r for r in dict.fromkeys(r for f in fs_ for r in f.requires) if r not in have]
        return not new or QtWidgets.QMessageBox.question(
            self, "Style", "This comes from the mod(s) %s.\nThe mod \"%s\" will then need them installed and switched "
            "on, or the game won't load it.\n\nUse it?" % (", ".join(new), self.mod)) == QtWidgets.QMessageBox.Yes

    def _restore(self):
        slot = self.slot.currentData()
        if QtWidgets.QMessageBox.question(self, "Style", "Put %s's original style back into slot %d?\nThe style you made "
                                          "there is removed." % (self.f.name, slot)) != QtWidgets.QMessageBox.Yes:
            return
        self._run(lambda log: sm.restore(self.game, self.f, slot, log), "Original style is back in slot %d" % slot)

    def _make(self):
        if not self.editable:
            self.copy_wanted.emit()
            return
        slot = self.slot.currentData()
        d = NewStyleDialog(self, self._choices(), self.cur.name if self.cur else None)
        if not d.exec():
            return
        v = d.base.currentData()
        if v is not None and not self._confirm_needs([v[0]]):
            return
        base = sm.Style.of(self.f, slot) if v is None else sm.Style.of(v[0], v[1])
        self._run(lambda log: sm.make(self.game, self.mod, slot, d.name.text().strip(), base, {}, None, log, self.f),
                  "Made style %s in slot %d" % (d.name.text().strip().upper(), slot))

    def _row(self):
        it = self.table.currentItem()
        return it.data(0, QtCore.Qt.UserRole) if it else None

    def _change(self):
        i = self._row()
        if i is None or not self.apply_btn.isEnabled():
            return
        d = AttackDialog(self, self._choices(), sm.slot_label(i), self.cur.weapon, self.cache)
        if d.exec() and d.result:
            st, fn = d.result
            if not self._confirm_needs([sm.find_key(self.fs, st.key)]):
                return
            self.pending[i] = (st.key, st.slot, fn)
            self._show()

    def _clear(self):
        i = self._row()
        if i is not None:
            self.pending[i] = None
            self._show()

    def _reset(self):
        i = self._row()
        if i is None:
            return
        rec = self._recipe()
        assign = {int(k): v for k, v in rec["assign"].items()}
        assign.update(self.pending)
        assign.pop(i, None)
        self.pending = {}
        self._build(assign)

    def _renamed(self):
        rec = self._recipe()
        if rec and self.name.text().strip() and self.name.text().strip() != rec["name"]:
            self._apply()

    def _pick_label(self):
        last = QtCore.QSettings("mkdecomp", "editor").value("picture_dir", "")
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Picture for the style label (256x32 shown)", last, FILTER)
        if p:
            QtCore.QSettings("mkdecomp", "editor").setValue("picture_dir", os.path.dirname(p))
            self.label_png = p
            self._apply()

    def _text_label(self):
        rec = self._recipe()
        if rec:
            rec["label"] = None
            self.label_png = ""
            self._apply()

    def _apply(self):
        rec = self._recipe()
        if not rec:
            return
        assign = {int(k): v for k, v in rec["assign"].items()}
        assign.update(self.pending)
        self.pending = {}
        self._build(assign)

    def _build(self, assign):
        rec = self._recipe()
        slot = self.slot.currentData()
        name = self.name.text().strip() or rec["name"]
        if self.label_png == "":
            label = None
        elif self.label_png:
            label = self.label_png
        else:
            label = os.path.join(fighters.mod_path(self.game, self.mod), rec["label"]) if rec.get("label") else None
        self.label_png = None
        self._run(lambda log: sm.make(self.game, self.mod, slot, name, None, assign, label, log, self.f),
                  "Built style %s into slot %d" % (name.upper(), slot))

    def _run(self, fn, done):
        lines = []
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            fn(lines.append)
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "Style", "%s\n\n%s" % (e, "\n".join(lines[-12:])))
            self._show()
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.cache = {}
        self.choices = None                  # the style lists show the new names
        self.f = next((x for x in fighters.scan(self.game) if sm.fighter_key(x) == sm.fighter_key(self.f)), self.f)
        keep = self.slot.currentIndex()
        self.load(self.game, self.f)
        self.slot.setCurrentIndex(keep)
        self.changed.emit(done + " - " + (lines[-1] if lines else ""))
