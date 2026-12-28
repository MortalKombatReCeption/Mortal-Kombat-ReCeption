"""Pictures tab: the select-screen portrait (HEAD), the big preview (BODY), the face under the health bar
(MINI) and the alternate-costume preview (ALT) of a fighter. Editor fighters can change them; for any
other fighter the tab only shows what the game uses."""
import os
import sys

from PySide6 import QtCore, QtGui, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import pictures      # noqa: E402
from moves_tab import is_editor_mod   # noqa: E402

FILTER = "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tga);;All files (*)"

SLOTS = [
    ("head", "HEAD - select grid square",
     "The square on the select grid (the game shows 62x46 pixels). Faces work best: the picture is cut "
     "to 4:3 with the face near the top. A darkened copy is made for the locked square.", 4),
    ("body", "BODY - big preview next to the grid",
     "Shown next to the grid while the cursor is on this fighter: 256x256. A full-body picture with a "
     "transparent background (PNG) looks like the game's own art; it is fitted, not cut.", 1),
    ("mini", "MINI - face under the health bar",
     "A slanted eye strip, 44x30 pixels inside a 128x32 texture. Made from the HEAD picture unless you "
     "load a picture of its own (the strip is cut from its middle).", 3),
    ("alt", "ALT - preview for the alternate costume",
     "Shown instead of BODY while the alternate costume is chosen (START on the select screen). "
     "Without one the normal BODY picture stays.", 1),
]


def qimage(im):
    """PIL RGBA -> QPixmap"""
    im = im.convert("RGBA")
    data = im.tobytes("raw", "RGBA")
    q = QtGui.QImage(data, im.width, im.height, 4 * im.width, QtGui.QImage.Format_RGBA8888)
    return QtGui.QPixmap.fromImage(q.copy())


def checker(w, h):
    """a dark checkerboard behind see-through pictures"""
    pm = QtGui.QPixmap(w, h)
    pm.fill(QtGui.QColor(48, 48, 54))
    p = QtGui.QPainter(pm)
    for y in range(0, h, 8):
        for x in range(0, w, 8):
            if (x // 8 + y // 8) % 2:
                p.fillRect(x, y, 8, 8, QtGui.QColor(62, 62, 70))
    p.end()
    return pm


class Slot(QtWidgets.QGroupBox):
    def __init__(self, kind, title, help_text, zoom, owner):
        super().__init__(title)
        self.kind, self.zoom, self.owner = kind, zoom, owner
        self.pic = QtWidgets.QLabel()
        self.pic.setAlignment(QtCore.Qt.AlignCenter)
        self.pic.setMinimumSize(270, 200)
        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: #aaa")
        self.load_btn = QtWidgets.QPushButton("Load picture...")
        self.load_btn.clicked.connect(self._load)
        self.clear_btn = QtWidgets.QPushButton("Make from HEAD" if kind == "mini" else "Remove")
        self.clear_btn.clicked.connect(self._clear)
        self.clear_btn.setVisible(kind in ("mini", "alt"))
        self.save_btn = QtWidgets.QPushButton("Save as PNG...")
        self.save_btn.setToolTip("Write this picture to a PNG file (works for every fighter)")
        self.save_btn.clicked.connect(self._save)
        self.save_btn.setEnabled(False)
        self.image = None
        self.setToolTip(help_text)
        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(self.load_btn)
        bar.addWidget(self.clear_btn)
        bar.addStretch(1)
        bar.addWidget(self.save_btn)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.pic, 1)
        lay.addWidget(self.note)
        lay.addLayout(bar)

    def show_image(self, im, note):
        self.image = im
        self.save_btn.setEnabled(im is not None)
        if im is None:
            self.pic.setPixmap(QtGui.QPixmap())
            self.pic.setText("(none)")
        else:
            if self.kind == "head":
                im = pictures.head_preview(im)
            pm = qimage(im)
            # zoomed up, but never taller than the box (the 256 px pictures are shown smaller)
            z = min(float(self.zoom), 220.0 / pm.height(), 420.0 / pm.width())
            pm = pm.scaled(int(pm.width() * z), int(pm.height() * z), QtCore.Qt.KeepAspectRatio,
                           QtCore.Qt.FastTransformation if z >= 2 else QtCore.Qt.SmoothTransformation)
            bg = checker(pm.width(), pm.height())
            p = QtGui.QPainter(bg)
            p.drawPixmap(0, 0, pm)
            p.end()
            self.pic.setPixmap(bg)
        self.note.setText(note)

    def set_editable(self, on):
        self.load_btn.setEnabled(on)
        self.clear_btn.setEnabled(on)

    def _load(self):
        last = QtCore.QSettings("mkdecomp", "editor").value("picture_dir", "")
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Picture for " + self.title(), last, FILTER)
        if p:
            QtCore.QSettings("mkdecomp", "editor").setValue("picture_dir", os.path.dirname(p))
            self.owner.apply(self.kind, p)

    def _clear(self):
        self.owner.apply(self.kind, None)

    def _save(self):
        if self.image is None:
            return
        st = QtCore.QSettings("mkdecomp", "editor")
        name = self.owner.file_stem() + "_" + self.kind + ".png"
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save " + self.title(),
                                                     os.path.join(st.value("export_dir", ""), name), "PNG pictures (*.png)")
        if not p:
            return
        if not p.lower().endswith(".png"):
            p += ".png"
        st.setValue("export_dir", os.path.dirname(p))
        try:
            self.image.save(p)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Pictures", "Could not save the picture:\n%s" % e)
            return
        self.owner.log.setText("Saved " + p)


class PicturesTab(QtWidgets.QWidget):
    changed = QtCore.Signal(str)        # message for the status bar

    def __init__(self, parent=None):
        super().__init__(parent)
        self.game, self.f = "", None
        self.head = QtWidgets.QLabel("Pick a fighter on the left.")
        self.head.setWordWrap(True)
        self.slots = {}
        grid = QtWidgets.QGridLayout()
        for i, (kind, title, help_text, zoom) in enumerate(SLOTS):
            s = Slot(kind, title, help_text, zoom, self)
            self.slots[kind] = s
            grid.addWidget(s, i // 2, i % 2)
        self.log = QtWidgets.QLabel("")
        self.log.setWordWrap(True)
        self.log.setStyleSheet("color: #8c8")
        self.export_btn = QtWidgets.QPushButton("Export all pictures...")
        self.export_btn.setToolTip("Save every picture this fighter has (HEAD, BODY, MINI, ALT) as PNG files in a folder")
        self.export_btn.clicked.connect(self.export_all)
        self.export_btn.setEnabled(False)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.head, 1)
        top.addWidget(self.export_btn, 0, QtCore.Qt.AlignTop)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(top)
        lay.addLayout(grid, 1)
        lay.addWidget(self.log)

    def load(self, game, f):
        self.game, self.f = game, f
        self.log.setText("")
        own = is_editor_mod(game, f)
        if own:
            self.head.setText("%s - your fighter (mods/%s). Load a picture into any box; it is written into the "
                              "game's files at once. Your original pictures are kept in mods/%s/pictures."
                              % (f.name, f.mod, f.mod))
        else:
            self.head.setText("%s - the pictures the game uses now. To change them, make your own fighter from "
                              "this one (Moves tab: Kopy Fighter)." % f.name)
        try:
            cur = pictures.current(game, f)
        except Exception as e:
            cur = dict.fromkeys(pictures.KINDS)
            self.head.setText(self.head.text() + "\n(could not read the pictures: %s)" % e)
        src = pictures.Pictures(game, f.mod) if own else None
        for kind, s in self.slots.items():
            note = ""
            if src and src.source(kind):
                note = "your picture: pictures/%s.png" % kind
            elif kind == "mini" and own and src.source("head"):
                note = "made from the HEAD picture"
            elif cur.get(kind) is not None:
                note = "the game's picture" if not own else "copied from the original fighter"
            elif kind == "alt" and not own and not f.mod:
                note = "the game's own alternate-costume art is not shown here"
            elif kind == "alt":
                note = "none: the BODY picture stays for the alternate costume"
            s.show_image(cur.get(kind), note)
            s.set_editable(own)
        self.export_btn.setEnabled(any(s.image is not None for s in self.slots.values()))

    def file_stem(self):
        n = (self.f.name if self.f else "fighter") or "fighter"
        return "".join(c if c.isalnum() else "_" for c in n.lower()).strip("_") or "fighter"

    def export_all(self):
        """every picture of the fighter as <name>_<kind>.png in a folder"""
        st = QtCore.QSettings("mkdecomp", "editor")
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Folder for the pictures", st.value("export_dir", ""))
        if not d:
            return
        st.setValue("export_dir", d)
        done = []
        for kind, s in self.slots.items():
            if s.image is None:
                continue
            p = os.path.join(d, "%s_%s.png" % (self.file_stem(), kind))
            try:
                s.image.save(p)
                done.append(os.path.basename(p))
            except Exception as e:
                QtWidgets.QMessageBox.warning(self, "Pictures", "Could not save %s:\n%s" % (p, e))
                return
        self.log.setText("Saved %d pictures in %s: %s" % (len(done), d, ", ".join(done)))
        self.changed.emit("%s: %d pictures exported" % (self.f.name, len(done)))

    def apply(self, kind, path):
        if not self.f:
            return
        msgs = []
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            pictures.Pictures(self.game, self.f.mod).set(kind, path, log=msgs.append)
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "Pictures", "Could not use that picture:\n%s" % e)
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        # the roster changed: read the fighter again
        import fighters
        for g in fighters.scan(self.game):
            if g.mod == self.f.mod:
                self.f = g
                break
        self.load(self.game, self.f)
        self.log.setText("\n".join(msgs))
        self.changed.emit("%s: %s picture updated" % (self.f.name, kind.upper()))
