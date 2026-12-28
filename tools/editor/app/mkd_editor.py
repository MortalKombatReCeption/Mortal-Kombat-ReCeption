#!/usr/bin/env python3
"""MKD character editor (Windows and Linux). Python 3 + PySide6 + numpy + PyOpenGL + Pillow.

usage: mkd_editor.py [--game <folder with orig/mkd>] [--screenshot <out.png> [fighter] [anim|moves|anims|styles|weapons|audio|pictures|build] [frame|slot]]
"""
import os
import sys
import traceback

from PySide6 import QtCore, QtGui, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import fighters     # noqa: E402
import mkd_anim     # noqa: E402
import mkd_geo      # noqa: E402
from viewer import Viewer   # noqa: E402
from moves_tab import MovesTab, is_editor_mod   # noqa: E402
from pictures_tab import PicturesTab   # noqa: E402
from audio_tab import AudioTab   # noqa: E402
from build_tab import BuildTab   # noqa: E402
from styles_tab import StylesTab   # noqa: E402
from weapons_tab import WeaponsTab   # noqa: E402
from model_tab import ModelTab   # noqa: E402
from anims_tab import AnimsTab   # noqa: E402

APP = "MKD Character Editor"


def guess_game_dir():
    """MKD_DATA_DIR, the folder the editor sits in (or its parents), the last one used"""
    cands = [os.environ.get("MKD_DATA_DIR", "")]
    d = HERE
    for _ in range(5):
        cands.append(d)
        d = os.path.dirname(d)
    cands.append(QtCore.QSettings("mkdecomp", "editor").value("game_dir", ""))
    for c in cands:
        if c and os.path.isdir(os.path.join(c, "orig", "mkd")):
            return c
    return ""


def placeholder(text):
    w = QtWidgets.QLabel(text)
    w.setAlignment(QtCore.Qt.AlignCenter)
    w.setWordWrap(True)
    return w


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, game):
        super().__init__()
        self.setWindowTitle(APP)
        self.setWindowIcon(QtGui.QIcon(os.path.join(HERE, "logo.png")))
        self.resize(1280, 800)
        self.game = game
        self.list = QtWidgets.QTreeWidget()
        self.list.setHeaderLabels(["Fighter", "From"])
        self.list.setColumnWidth(0, 190)
        self.list.currentItemChanged.connect(self._pick)
        self.model_tab = ModelTab()
        self.model_tab.changed.connect(lambda m: self.status.showMessage(m, 8000))
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self.model_tab, "Model")
        self.anims_tab = AnimsTab()
        self.tabs.addTab(self.anims_tab, "Animations")
        self.moves_tab = MovesTab()
        self.moves_tab.copied.connect(self._copied)
        self.tabs.addTab(self.moves_tab, "Moves")
        self.styles_tab = StylesTab()
        self.styles_tab.changed.connect(lambda m: self.status.showMessage(m, 8000))
        self.styles_tab.copy_wanted.connect(lambda: self.moves_tab._copy())
        self.tabs.addTab(self.styles_tab, "Styles")
        self.weapons_tab = WeaponsTab()
        self.tabs.addTab(self.weapons_tab, "Weapons")
        self.audio_tab = AudioTab()
        self.audio_tab.changed.connect(lambda m: self.status.showMessage(m))
        self.tabs.addTab(self.audio_tab, "Audio")
        self.pictures_tab = PicturesTab()
        self.pictures_tab.changed.connect(lambda m: self.status.showMessage(m))
        self.tabs.addTab(self.pictures_tab, "Pictures")
        self.build_tab = BuildTab()
        self.build_tab.changed.connect(lambda m: self.status.showMessage(m, 8000))
        self.build_tab.installed.connect(self._copied_quiet)
        self.tabs.addTab(self.build_tab, "Build")
        # every tab keeps the fighter's files and roster lines it read: after a change in one, the others
        # read them again before they are used (else a later save would write old values back)
        self._stale, self._rescan = set(), False
        self.moves_tab.edited.connect(lambda: self._edited(self.moves_tab))
        self.weapons_tab.changed.connect(lambda m: self.status.showMessage(m, 8000))
        for t in (self.model_tab, self.anims_tab, self.styles_tab, self.weapons_tab, self.audio_tab, self.pictures_tab):
            t.changed.connect(lambda m, t=t: self._edited(t))
        self.tabs.currentChanged.connect(lambda i: self._freshen(self.tabs.widget(i)))
        split = QtWidgets.QSplitter()
        split.addWidget(self.list)
        split.addWidget(self.tabs)
        split.setSizes([280, 1000])
        self.setCentralWidget(split)
        m = self.menuBar().addMenu("&File")
        m.addAction("Kreate New Fighter...", self.new_from_scratch)
        m.addAction("Kopy Fighter...", lambda: self.moves_tab._copy())
        m.addAction("Game folder...", self.choose_game)
        m.addAction("Quit", self.close)
        self.status = self.statusBar()
        self.refresh()

    def choose_game(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Game folder (the one with orig/mkd)", self.game)
        if d:
            if not os.path.isdir(os.path.join(d, "orig", "mkd")):
                QtWidgets.QMessageBox.warning(self, APP, "That folder has no orig/mkd (the extracted game).")
                return
            self.game = d
            QtCore.QSettings("mkdecomp", "editor").setValue("game_dir", d)
            self.refresh()

    def _scan(self):
        # skeleton profiles for the auto-rig (import_skinned.py): the game folder's skeletons/ is read, and a
        # skeleton guessed by its shape is saved there for the user to correct
        sk = os.path.join(self.game, "skeletons")
        os.environ["MKD_SKELETON_DIRS"] = sk
        os.environ["MKD_SKELETON_SAVE"] = sk
        fs = fighters.scan(self.game)
        # editor fighters switched off in the Build tab stay listed, so they can be switched on again
        have = {f.mod for f in fs}
        try:
            for f in fighters.scan(self.game, include_disabled=True):
                if f.mod and f.mod not in have and is_editor_mod(self.game, f):
                    f.off = True
                    fs.append(f)
        except Exception:
            pass
        return fs

    def refresh(self):
        self.list.clear()
        if not self.game:
            self.status.showMessage("No game folder: File > Game folder...")
            return
        groups = {}
        self.fighters = self._scan()
        self._rescan = False
        for f in self.fighters:
            key = ("Your fighters" if is_editor_mod(self.game, f) else
                   "Deception" if f.mod is None and f.id is not None and f.id < 30 else
                   "Deadly Alliance fighters on the disc" if f.mod is None or (f.id is not None and f.id <= 40) else "Mods")
            if key not in groups:
                groups[key] = QtWidgets.QTreeWidgetItem([key])
                self.list.addTopLevelItem(groups[key])
            it = QtWidgets.QTreeWidgetItem([f.name, f.source + (" (off)" if getattr(f, "off", False) else "")])
            it.setData(0, QtCore.Qt.UserRole, f)
            groups[key].addChild(it)
        for g in groups.values():
            g.setExpanded(True)
        self.status.showMessage("%s - %d fighters" % (self.game, len(self.fighters)))

    def _pick(self, item, prev=None):
        f = item.data(0, QtCore.Qt.UserRole) if item else None
        if f:
            if self._rescan:                        # changes were made: the list holds old data
                self._stale = {self.moves_tab}
                self._freshen(self.moves_tab)
                f = item.data(0, QtCore.Qt.UserRole)
            self._stale = set()
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                self.model_tab.load(f, self.game)
            except Exception as e:
                self.status.showMessage("%s: preview failed (%s)" % (f.name, e))
            try:
                self.moves_tab.load(self.game, f, self.fighters)
                try:
                    self.styles_tab.load(self.game, f, self.fighters)
                except Exception as e:
                    self.status.showMessage("%s: styles failed (%s)" % (f.name, e))
                try:
                    self.weapons_tab.load(self.game, f, self.fighters)
                except Exception as e:
                    self.status.showMessage("%s: weapons failed (%s)" % (f.name, e))
                try:
                    self.audio_tab.load(self.game, f, self.fighters)
                except Exception as e:
                    self.status.showMessage("%s: audio failed (%s)" % (f.name, e))
                try:
                    self.pictures_tab.load(self.game, f)
                except Exception as e:
                    self.status.showMessage("%s: pictures failed (%s)" % (f.name, e))
                try:
                    self.anims_tab.load(self.game, f)
                except Exception as e:
                    self.status.showMessage("%s: animations tab failed (%s)" % (f.name, e))
                try:
                    self.build_tab.load(self.game, f)
                except Exception as e:
                    self.status.showMessage("%s: build tab failed (%s)" % (f.name, e))
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()

    def _edited(self, source):
        self._stale = {t for t in (self.model_tab, self.anims_tab, self.moves_tab, self.styles_tab, self.weapons_tab, self.audio_tab, self.pictures_tab,
                                   self.build_tab) if t is not source} | (self._stale - {source})
        self._rescan = True

    def _freshen(self, tab):
        """read the fighter again for a tab opened after a change made in another one"""
        it = self.list.currentItem()
        f = it.data(0, QtCore.Qt.UserRole) if it else None
        if tab not in self._stale or not f:
            return
        self._stale.discard(tab)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            if self._rescan:
                import style_maker
                new = {(x.mod, style_maker.fighter_key(x)): x for x in self._scan()}
                self.fighters = [new.get((x.mod, style_maker.fighter_key(x)), x) for x in self.fighters]
                for i in range(self.list.topLevelItemCount()):
                    g = self.list.topLevelItem(i)
                    for k in range(g.childCount()):
                        x = g.child(k).data(0, QtCore.Qt.UserRole)
                        n = new.get((x.mod, style_maker.fighter_key(x)))
                        if n:
                            g.child(k).setData(0, QtCore.Qt.UserRole, n)
                f = it.data(0, QtCore.Qt.UserRole)
                self._rescan = False
            if tab is self.model_tab:
                tab.load(f, self.game)
            elif tab is self.moves_tab:
                tab.reload(self.game, f, self.fighters)
            elif tab is self.styles_tab:
                tab.choices = None
                tab.cache = {}
                tab.load(self.game, f, self.fighters)
            else:
                tab.load(self.game, f)
        except Exception as e:
            self.status.showMessage("%s: %s" % (f.name, e))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    def _copied(self, mod_id):
        self.refresh()
        for f in self.fighters:
            if f.mod == mod_id:
                self.select(f.name)
                break
        self.status.showMessage("Made mods/%s: a new fighter of its own (extra select page, R3 / Tab)" % mod_id, 8000)

    def new_from_scratch(self):
        if not self.game:
            return
        from new_fighter_dialog import NewFighterDialog
        d = NewFighterDialog(self.game, self)
        if d.exec() and d.result_dir:
            self._copied(os.path.basename(d.result_dir))

    def _copied_quiet(self, mod_id):
        """after Save details / Install: rescan and keep the fighter selected"""
        tab = self.tabs.currentIndex()
        self.refresh()
        for f in self.fighters:
            if f.mod == mod_id:
                self.select(f.name)
                break
        self.tabs.setCurrentIndex(tab)

    def select(self, name):
        for i in range(self.list.topLevelItemCount()):
            g = self.list.topLevelItem(i)
            for k in range(g.childCount()):
                if g.child(k).text(0).lower() == name.lower():
                    self.list.setCurrentItem(g.child(k))
                    return True
        return False


def main(argv):
    fmt = QtGui.QSurfaceFormat()
    fmt.setVersion(2, 1)
    fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(4)
    QtGui.QSurfaceFormat.setDefaultFormat(fmt)
    app = QtWidgets.QApplication(argv[:1])
    import dark_theme
    dark_theme.apply(app)                        # Windows: dark look (Linux keeps the desktop's theme)
    app.setApplicationName(APP)
    app.setWindowIcon(QtGui.QIcon(os.path.join(HERE, "logo.png")))
    game = argv[argv.index("--game") + 1] if "--game" in argv else guess_game_dir()
    w = MainWindow(game)
    if "--screenshot" in argv:
        i = argv.index("--screenshot")
        out, rest = argv[i + 1], argv[i + 2:]
        w.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)     # render without a window on the desktop
        w.show()

        def shot():
            nonlocal rest
            try:
                if rest:
                    w.select(rest[0])
                if os.environ.get("MKD_EDITOR_COSTUME") == "alt":    # test aid: preview the alternate costume
                    w.model_tab.costume.setCurrentIndex(1)
                if len(rest) > 1 and rest[1] == "moves":
                    w.tabs.setCurrentWidget(w.moves_tab)
                elif len(rest) > 1 and rest[1] == "styles":
                    w.tabs.setCurrentWidget(w.styles_tab)
                    if len(rest) > 2:
                        w.styles_tab.slot.setCurrentIndex(int(rest[2]) - 1)
                    rest = rest[:2]
                elif len(rest) > 1 and rest[1] == "weapons":
                    w.tabs.setCurrentWidget(w.weapons_tab)
                    if len(rest) > 2:
                        w.weapons_tab.list.setCurrentItem(w.weapons_tab.list.topLevelItem(int(rest[2]) - 1))
                    rest = rest[:2]
                elif len(rest) > 1 and rest[1] == "anims":
                    w.tabs.setCurrentWidget(w.anims_tab)
                    clip = os.environ.get("MKD_EDITOR_CLIP")     # test aid: "file|clip|skin|opponent" previewed
                    if clip:
                        c = clip.split("|")
                        at = w.anims_tab
                        at.file.setText(c[0])
                        at._read(c[0])
                        if len(c) > 1:
                            at.clip.setCurrentText(c[1])
                        if len(c) > 2:
                            at.skin.setCurrentText(c[2])
                        if len(c) > 3:
                            at.opp.setCurrentIndex(max(0, at.opp.findData(c[3] or None)))
                        at._preview()
                        if len(rest) > 2:
                            at.viewer.playing = False
                            at.viewer.set_frame(int(rest[2]))
                    rest = rest[:2]
                    hv = os.environ.get("MKD_EDITOR_HAVE")     # test aid: pick that row of the fighter's own list
                    if hv:
                        w.anims_tab.have.setCurrentRow(int(hv))
                        for sa in w.anims_tab.findChildren(QtWidgets.QScrollArea):
                            sa.verticalScrollBar().setValue(sa.verticalScrollBar().maximum())
                    fr = os.environ.get("MKD_EDITOR_FRAME")     # test aid: stop the preview on that frame
                    if fr:
                        v = w.anims_tab.viewer                   # playing at speed 0: keeps repainting
                        v.speed = 1.0 if os.environ.get("MKD_EDITOR_PLAY") else 0.0
                        v.set_frame(int(fr))
                    if os.environ.get("MKD_EDITOR_CAMVIEW"):     # test aid: preview through the fatality camera
                        w.anims_tab.cam_through.setChecked(True)
                elif len(rest) > 1 and rest[1] == "build":
                    w.tabs.setCurrentWidget(w.build_tab)
                elif len(rest) > 1 and rest[1] == "audio":
                    w.tabs.setCurrentWidget(w.audio_tab)
                elif len(rest) > 1 and rest[1] == "pictures":
                    w.tabs.setCurrentWidget(w.pictures_tab)
                elif len(rest) > 1:
                    w.model_tab.select_anim(rest[1])
                if len(rest) > 2:
                    w.model_tab.viewer.playing = False
                    w.model_tab.viewer.set_frame(int(rest[2]))
                if len(rest) > 3:
                    w.model_tab.viewer.yaw = float(rest[3])
                cam = os.environ.get("MKD_EDITOR_CAM")     # test aid: "dist,height,pitch[,yaw]", 3D view only
                v = w.model_tab.viewer
                if cam:
                    c = [float(x) for x in cam.split(",")]
                    v.dist, v.pan[1], v.pitch = c[0], -c[1], c[2]
                    if len(c) > 3:
                        v.yaw = c[3]
                    if os.environ.get("MKD_EDITOR_KEY"):    # with it: no floor, pure green background
                        v.key_bg = (0.0, 1.0, 0.0)
                grab = (lambda: w.grab(QtCore.QRect(v.mapTo(w, QtCore.QPoint(0, 0)), v.size()))) if cam \
                    else (lambda: w.grab())
                QtCore.QTimer.singleShot(400, lambda: (grab().save(out), app.quit()))
            except Exception:
                traceback.print_exc()
                app.exit(1)
        QtCore.QTimer.singleShot(300, shot)
    else:
        w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
