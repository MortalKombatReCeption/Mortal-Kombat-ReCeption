"""Audio tab: the announcer's name and win calls and the 92 voice lines of a fighter. Every sound can be
played; editor fighters can replace any of them with a file of their own (wav, ogg, mp3, flac ...),
which can be listened to before it is used."""
import os
import sys
import tempfile

from PySide6 import QtCore, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import audio            # noqa: E402
from moves_tab import is_editor_mod   # noqa: E402
from sound_player import Player       # noqa: E402

FILTER = "Sound files (*.wav *.ogg *.mp3 *.flac *.opus *.m4a *.aac *.wma);;All files (*)"


class PickDialog(QtWidgets.QDialog):
    """choose a sound file and listen to it before using it"""
    def __init__(self, parent, title, player, original=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.player, self.path = player, None
        self.original = original
        self.name = QtWidgets.QLineEdit()
        self.name.setReadOnly(True)
        self.name.setPlaceholderText("no file chosen")
        browse = QtWidgets.QPushButton("Choose file...")
        browse.clicked.connect(self._browse)
        self.play_btn = QtWidgets.QPushButton("Play this file")
        self.play_btn.clicked.connect(lambda: self.player.play(self.path))
        self.play_btn.setEnabled(False)
        orig = QtWidgets.QPushButton("Play the current sound")
        orig.clicked.connect(lambda: self.player.play(self.original))
        orig.setEnabled(bool(original))
        stop = QtWidgets.QPushButton("Stop")
        stop.clicked.connect(self.player.stop)
        self.buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        self.buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("Use this file")
        self.buttons.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.name, 1)
        row.addWidget(browse)
        play = QtWidgets.QHBoxLayout()
        play.addWidget(self.play_btn)
        play.addWidget(orig)
        play.addWidget(stop)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel("Pick a sound file, listen to it, then use it. Any common format works; "
                                       "the game decodes it as it is."))
        lay.addLayout(row)
        lay.addLayout(play)
        lay.addWidget(self.buttons)
        self.resize(560, 150)

    def _browse(self):
        last = QtCore.QSettings("mkdecomp", "editor").value("sound_dir", "")
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Sound file", last, FILTER)
        if p:
            QtCore.QSettings("mkdecomp", "editor").setValue("sound_dir", os.path.dirname(p))
            self.path = p
            self.name.setText(p)
            self.play_btn.setEnabled(True)
            self.buttons.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(True)
            self.player.play(p)

    def done(self, r):
        self.player.stop()
        super().done(r)


class VoiceDialog(QtWidgets.QDialog):
    """pick the fighter whose voice an editor fighter takes (stock + installed mods' fighters)"""
    def __init__(self, parent, game, fs, player, tmp):
        super().__init__(parent)
        self.setWindowTitle("Use another fighter's voice")
        self.resize(560, 560)
        self.game, self.player, self.tmp, self.fs = game, player, tmp, fs
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("search fighters")
        self.list = QtWidgets.QListWidget()
        for f in fs:
            need = [q for q in f.requires if q != "da_select"]
            it = QtWidgets.QListWidgetItem("%s   [%s]%s" % (f.name, f.source, ("   (needs %s)" % ", ".join(need)) if need else ""))
            it.setData(QtCore.Qt.UserRole, f)
            self.list.addItem(it)
        self.search.textChanged.connect(self._filter)
        self.list.itemDoubleClicked.connect(lambda *a: self._listen())
        listen = QtWidgets.QPushButton("Listen (a random line)")
        listen.clicked.connect(self._listen)
        stop = QtWidgets.QPushButton("Stop")
        stop.clicked.connect(player.stop)
        self.note = QtWidgets.QLabel("Every voice line (grunts, hits, screams, falls...) then plays the chosen "
                                     "fighter's recording. Lines you replaced with your own files stay. A fighter "
                                     "from a mod makes your fighter need that mod.")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#999")
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("Use this voice")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(listen)
        row.addWidget(stop)
        row.addStretch(1)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.search)
        lay.addWidget(self.list, 1)
        lay.addLayout(row)
        lay.addWidget(self.note)
        lay.addWidget(bb)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _filter(self, t):
        t = t.lower()
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(bool(t) and t not in it.text().lower())

    def choice(self):
        it = self.list.currentItem()
        return it.data(QtCore.Qt.UserRole) if it else None

    def _listen(self):
        f = self.choice()
        if not f:
            return
        import random
        try:
            snd = [s for s in audio.fighter_sounds(self.game, f, audio.Game(self.game))[2:] if s.ref]
            if not snd:
                return
            s = random.choice(snd)
            path = audio.sound_wav(audio.Game(self.game), s, os.path.join(self.tmp, "voice_%s_%s.wav" % (f.mod or "disc", s.key)))
            self.player.play(path)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Voice", "Can't play %s's voice: %s" % (f.name, e))


class AudioTab(QtWidgets.QWidget):
    changed = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.game, self.f, self.sounds, self.G = "", None, [], None
        self.player = Player(self)
        self.tmp = tempfile.mkdtemp(prefix="mkd_editor_audio_")
        self.head = QtWidgets.QLabel("Pick a fighter on the left.")
        self.head.setWordWrap(True)
        self.preview_btn = QtWidgets.QPushButton("Listen to a file...")
        self.preview_btn.setToolTip("Play any sound file from your computer (nothing is changed)")
        self.preview_btn.clicked.connect(self._preview_file)
        self.stop_btn = QtWidgets.QPushButton("Stop")
        self.stop_btn.clicked.connect(self.player.stop)
        self.voice_btn = QtWidgets.QPushButton("Use another fighter's voice...")
        self.voice_btn.setToolTip("Every voice line plays the recordings of a fighter you pick (game or imported)")
        self.voice_btn.clicked.connect(self._take_voice)
        self.all = []
        self.filter = QtWidgets.QLineEdit()
        self.filter.setPlaceholderText("filter")
        self.filter.textChanged.connect(self._filter)
        self.table = QtWidgets.QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Sound", "Now plays", "", "", "", "Note"])
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        h.setSectionResizeMode(5, QtWidgets.QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.cellDoubleClicked.connect(lambda r, c: self._play(r))
        self.log = QtWidgets.QLabel("")
        self.log.setStyleSheet("color: #8c8")
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.head, 1)
        top.addWidget(self.voice_btn)
        top.addWidget(self.preview_btn)
        top.addWidget(self.stop_btn)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.filter)
        lay.addWidget(self.table, 1)
        lay.addWidget(QtWidgets.QLabel("Double-click a row to play it. Move sounds (whooshes, impacts, specials) "
                                       "are not listed: they belong to the moves."))
        lay.addWidget(self.log)

    # ---------------------------------------------------------------- loading
    def load(self, game, f, all_fighters=None):
        self.player.stop()
        self.game, self.f = game, f
        if all_fighters is not None:
            self.all = all_fighters
        self.own = is_editor_mod(game, f)
        self.voice_btn.setEnabled(self.own)
        self.log.setText("")
        self.G = audio.Game(game)
        try:
            self.sounds = audio.fighter_sounds(game, f, self.G)
        except Exception as e:
            self.sounds = []
            self.head.setText("%s: could not read the sounds (%s)" % (f.name, e))
            self.table.setRowCount(0)
            return
        self.mine = audio.EditAudio(game, f.mod).replaced() if self.own else {}
        if self.own:
            self.head.setText("%s - your fighter. Replace any sound with a file of your own; Reset puts the "
                              "original back. Files are kept in mods/%s/audio." % (f.name, f.mod))
        else:
            self.head.setText("%s - the sounds the game uses now (play them with the play buttons). To change "
                              "them, use Kopy Fighter (Moves tab)." % f.name)
        self.table.setRowCount(len(self.sounds))
        for r, s in enumerate(self.sounds):
            self.table.setItem(r, 0, QtWidgets.QTableWidgetItem(s.label))
            mine = self.mine.get(s.key)
            what = ("your file: " + os.path.basename(mine)) if mine else s.describe()
            self.table.setItem(r, 1, QtWidgets.QTableWidgetItem(what))
            play = QtWidgets.QPushButton("Play")
            play.setEnabled(bool(s.ref))
            play.clicked.connect(lambda _=False, r=r: self._play(r))
            self.table.setCellWidget(r, 2, play)
            rep = QtWidgets.QPushButton("Replace...")
            rep.setEnabled(self.own)
            rep.clicked.connect(lambda _=False, r=r: self._replace(r))
            self.table.setCellWidget(r, 3, rep)
            reset = QtWidgets.QPushButton("Reset")
            reset.setEnabled(self.own and bool(mine))
            reset.clicked.connect(lambda _=False, r=r: self._reset(r))
            self.table.setCellWidget(r, 4, reset)
            self.table.setItem(r, 5, QtWidgets.QTableWidgetItem(s.note))
        self._filter(self.filter.text())

    def _take_voice(self):
        if not self.own:
            return
        fs = [x for x in self.all if x.main and x.mod != self.f.mod]
        d = VoiceDialog(self, self.game, fs, self.player, self.tmp)
        if not d.exec() or not d.choice():
            return
        src = d.choice()
        log = []
        try:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            ea = audio.EditAudio(self.game, self.f.mod)
            ea.take_voices(src, log=log.append, save=True)
            import fighter_mod
            em = fighter_mod.EditMod(self.game, self.f.mod)
            reqs = em.requires()
            new = [q for q in src.requires if q != self.f.mod and q not in reqs]
            if new:
                em.set_requires(reqs + new)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Voice", "Could not take %s's voice: %s" % (src.name, e))
            return
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.changed.emit("%s now speaks with %s's voice. %s" % (self.f.name, src.name, log[-1] if log else ""))
        self.load(self.game, self.f)

    def _filter(self, t):
        t = t.lower()
        for r in range(self.table.rowCount()):
            txt = " ".join(self.table.item(r, c).text() for c in (0, 1, 5) if self.table.item(r, c))
            self.table.setRowHidden(r, bool(t) and t not in txt.lower())

    # ---------------------------------------------------------------- actions
    def _file_of(self, r):
        s = self.sounds[r]
        mine = self.mine.get(s.key)
        if mine:
            return mine
        try:
            return audio.sound_wav(self.G, s, os.path.join(self.tmp, "s%s.wav" % s.key))
        except Exception as e:
            self.log.setText("could not decode %s: %s" % (s.label, e))
            return None

    def _play(self, r):
        p = self._file_of(r)
        if not p or not self.player.play(p):
            self.log.setText("%s: nothing to play" % self.sounds[r].label)

    def _preview_file(self):
        PickDialog(self, "Listen to a sound file", self.player).exec()

    def _replace(self, r):
        s = self.sounds[r]
        d = PickDialog(self, "Replace: " + s.label, self.player, self._file_of(r))
        if d.exec() != QtWidgets.QDialog.Accepted or not d.path:
            return
        self._apply(s, d.path)

    def _reset(self, r):
        self._apply(self.sounds[r], None)

    def _apply(self, s, path):
        msgs = []
        try:
            audio.EditAudio(self.game, self.f.mod).set(s.key, path, log=msgs.append)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Audio", str(e))
            return
        import fighters
        for g in fighters.scan(self.game):
            if g.mod == self.f.mod:
                self.f = g
                break
        row = self.table.verticalScrollBar().value()
        self.load(self.game, self.f)
        self.table.verticalScrollBar().setValue(row)
        self.log.setText("\n".join(msgs) or ("%s: original sound back" % s.label))
        self.changed.emit("%s: %s updated" % (self.f.name, s.label))
