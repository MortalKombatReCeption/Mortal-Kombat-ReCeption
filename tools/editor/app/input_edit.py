"""Special-move inputs shown and edited as Xbox controller glyphs: arrows for the d-pad (as if facing right:
forward = →, back = ←) and coloured A B X Y buttons. Stored as the editor's words (forward back up down + x y a b)."""
from PySide6 import QtCore, QtGui, QtWidgets

ARROW = {"forward": "\u2192", "back": "\u2190", "up": "\u2191", "down": "\u2193"}
FROM_ARROW = {v: k for k, v in ARROW.items()}
BUTTON_ORDER = ["a", "b", "x", "y"]
BUTTON_COLOUR = {"a": "#3cb043", "b": "#e0312b", "x": "#2a6fdb", "y": "#e8b400", "black": "#9a9a9a"}
BUTTON_LABEL = {"black": "BLACK"}          # the throw button (grabs): never with directions
# the game's move-list glyphs (pause menu): / forward, : back, ( up, { down, + together, , then
GAME_GLYPH = {"/": "\u2192", ":": "\u2190", "(": "\u2191", "{": "\u2193"}


def text(dirs, button):
    """plain text: '↓ → + X'"""
    return " ".join(ARROW.get(d, d) for d in dirs) + (" + " if dirs else "") + BUTTON_LABEL.get(button, (button or "?").upper())


def html(dirs, button, size=None):
    """rich text with the button in its controller colour"""
    b = (button or "?").lower()
    st = "font-size:%dpt;" % size if size else ""
    arrows = " ".join(ARROW.get(d, d) for d in dirs)
    return ('<span style="%s">%s%s<b><span style="color:%s">%s</span></b></span>'
            % (st, arrows, " + " if dirs else "", BUTTON_COLOUR.get(b, "#ccc"), BUTTON_LABEL.get(b, b.upper())))


def game_input(t):
    """a move-list input string of the game ('{,/+X', '/,/+A+B') -> arrows"""
    out = ""
    for ch in t:
        if ch in GAME_GLYPH:
            out += GAME_GLYPH[ch] + " "
        elif ch == ",":
            continue
        elif ch == "+":
            out = out.rstrip() + " + "
        else:
            out += ch
    return out.strip()


def _button_style(b, checked=False):
    c = BUTTON_COLOUR[b]
    return ("QToolButton{border-radius:15px; min-width:30px; min-height:30px; max-width:30px; max-height:30px;"
            "font-weight:bold; font-size:13pt; color:white; background:%s; border:2px solid %s;}"
            "QToolButton:checked{border:3px solid white;}" % (c, "#fff" if checked else c))


class InputEdit(QtWidgets.QWidget):
    """display + d-pad + A B X Y; .dirs / .button; changed signal"""
    changed = QtCore.Signal()
    MAX = 8

    def __init__(self, dirs=(), button="x", parent=None):
        super().__init__(parent)
        self.dirs = list(dirs)
        self.button = button or "x"
        self.show_lab = QtWidgets.QLabel()
        self.show_lab.setMinimumWidth(190)
        self.show_lab.setMaximumHeight(96)
        self.show_lab.setAlignment(QtCore.Qt.AlignCenter)
        self.show_lab.setStyleSheet("QLabel{background:#1d1d1d; border:1px solid #555; border-radius:4px; padding:4px;}")
        pad = QtWidgets.QGridLayout()
        pad.setSpacing(2)
        for d, (r, c) in (("up", (0, 1)), ("back", (1, 0)), ("forward", (1, 2)), ("down", (2, 1))):
            t = QtWidgets.QToolButton()
            t.setText(ARROW[d])
            t.setToolTip({"forward": "forward (towards the opponent)", "back": "back (away from the opponent)",
                          "up": "up", "down": "down"}[d])
            t.setFixedSize(30, 30)
            f = t.font()
            f.setPointSize(13)
            t.setFont(f)
            t.clicked.connect(lambda _=False, d=d: self._add(d))
            pad.addWidget(t, r, c)
        undo = QtWidgets.QToolButton()
        undo.setText("\u232b")
        undo.setToolTip("remove the last direction")
        undo.setFixedSize(30, 30)
        undo.clicked.connect(self._back)
        pad.addWidget(undo, 0, 2)
        clr = QtWidgets.QToolButton()
        clr.setText("\u2715")
        clr.setToolTip("clear the directions")
        clr.setFixedSize(30, 30)
        clr.clicked.connect(self._clear)
        pad.addWidget(clr, 0, 0)
        self.bgroup = QtWidgets.QButtonGroup(self)
        bl = QtWidgets.QGridLayout()
        bl.setSpacing(2)
        for b, (r, c) in (("y", (0, 1)), ("x", (1, 0)), ("b", (1, 2)), ("a", (2, 1))):     # controller layout
            t = QtWidgets.QToolButton()
            t.setText(b.upper())
            t.setCheckable(True)
            t.setStyleSheet(_button_style(b))
            t.setToolTip("%s button" % b.upper())
            self.bgroup.addButton(t)
            t.clicked.connect(lambda _=False, b=b: self._set_button(b))
            bl.addWidget(t, r, c)
            setattr(self, "btn_" + b, t)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.show_lab, 1)
        lay.addLayout(pad)
        lay.addSpacing(10)
        lay.addLayout(bl)
        self._refresh()

    def set(self, dirs, button):
        self.dirs, self.button = list(dirs), (button or "x")
        self.setEnabled(self.button != "black")     # a throw is the Black button alone
        self._refresh()

    def _add(self, d):
        if len(self.dirs) < self.MAX:
            self.dirs.append(d)
            self._refresh(True)

    def _back(self):
        if self.dirs:
            self.dirs.pop()
            self._refresh(True)

    def _clear(self):
        self.dirs = []
        self._refresh(True)

    def _set_button(self, b):
        self.button = b
        self._refresh(True)

    def _refresh(self, emit=False):
        if self.button == "black":
            self.show_lab.setText(html([], "black", 15) + '<br><span style="color:#888;font-size:9pt">grab: the throw '
                                  'button alone (forward or back with it is the game\'s own choice)</span>')
        else:
            self.show_lab.setText(html(self.dirs, self.button, 15) if self.dirs else
                                  '<span style="color:#888">press the arrows</span> + ' + html([], self.button, 15))
        for b in BUTTON_ORDER:
            getattr(self, "btn_" + b).setChecked(b == self.button)
        if emit:
            self.changed.emit()


class InputDialog(QtWidgets.QDialog):
    def __init__(self, dirs, button, title="Input", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.edit = InputEdit(dirs, button)
        note = QtWidgets.QLabel("As if facing right: \u2192 = towards the opponent, \u2190 = away. "
                                "Press the directions in order, then pick the button.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#999")
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.edit)
        lay.addWidget(note)
        lay.addWidget(bb)

    def _ok(self):
        if not self.edit.dirs:
            QtWidgets.QMessageBox.warning(self, "Input", "Give the move at least one direction.")
            return
        self.accept()


class InputCell(QtWidgets.QPushButton):
    """table cell: shows the input as glyphs, click = InputDialog"""
    changed = QtCore.Signal()

    def __init__(self, dirs, button, parent=None):
        super().__init__(parent)
        self.dirs, self.button = list(dirs), button or "x"
        self.lab = QtWidgets.QLabel(self)
        self.lab.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 6, 0)
        lay.addWidget(self.lab)
        lay.addStretch(1)
        self.clicked.connect(self._edit)
        self.setToolTip("click to change the input")
        self._refresh()

    def _refresh(self):
        self.lab.setText(html(self.dirs, self.button, 12) + '  <span style="color:#888">\u270e</span>')

    def _edit(self):
        d = InputDialog(self.dirs, self.button, "Input", self)
        if d.exec():
            self.dirs, self.button = d.edit.dirs, d.edit.button
            self._refresh()
            self.changed.emit()
