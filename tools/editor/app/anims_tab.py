"""Animations tab: bring animations made in Blender (or taken from other games) into your own fighter.

Pick a glTF file (.glb / .gltf) and one of its clips, see it retargeted onto the fighter (a two-person clip shows the
opponent too), then use it as
  * a replacement for one of the fighter's animations (stance, walk, a hit, ...; roster.ini `anim =`),
  * the grab (the Black button; tools/editor/custom_grab.py, needs a two-person clip),
  * fatality 1 or 2 (tools/editor/custom_fatality.py),
  * the victory pose (tools/editor/victory_maker.py).
"Extract game animations..." writes the game's own animations (any fighter's, the shared ones, the fatalities') as
glTF to edit them in Blender (tools/editor/anim_extract.py).
The list at the bottom shows what the fighter has now and takes it off again. tools/editor/model_tools.py does the
work."""
import math
import os
import sys

from PySide6 import QtCore, QtGui, QtWidgets

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import mkd_anim     # noqa: E402
import mkd_geo      # noqa: E402
import model_tools as MT    # noqa: E402
from viewer import Viewer   # noqa: E402
from moves_tab import is_editor_mod   # noqa: E402
from model_tab import CLIPS, MUSIC, DIRS, _note   # noqa: E402

GETUPS = [("on his back", "back"), ("on his stomach", "stomach"), ("on his side", "side")]


class FrameSpin(QtWidgets.QSpinBox):
    """an effect's frame in game frames (60 a second). Shows the glTF file's own frame beside it when the file runs
    at another rate (Blender's default 24), and takes "b141" = frame 141 of the file's timeline."""

    def __init__(self, fps_fn):
        super().__init__()
        self.fps_fn = fps_fn
        self.setRange(0, 99999)
        self.setToolTip("Game frame (60 a second). Type b<number> for a frame of your Blender file, e.g. b141.")

    def textFromValue(self, v):
        fps = self.fps_fn()
        return "%d (b%d)" % (v, int(round(v * fps / 60.0))) if fps and fps != 60 else str(v)

    def valueFromText(self, text):
        t = text.strip().split(" ")[0].lower()
        fps = self.fps_fn() or 60
        try:
            return int(round(float(t[1:]) * 60.0 / fps)) if t.startswith("b") else int(float(t))
        except ValueError:
            return self.value()

    def validate(self, text, pos):
        t = text.strip().split(" ")[0].lower()
        ok = t == "" or t == "b" or t.lstrip("b").replace(".", "", 1).isdigit()
        return (QtGui.QValidator.Acceptable if ok and t not in ("", "b") else
                QtGui.QValidator.Intermediate if ok else QtGui.QValidator.Invalid, text, pos)


class MarkSlider(QtWidgets.QSlider):
    """the preview's frame slider with a tick for every fatality effect (marks = [(frame, text)])"""
    marks = ()

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.marks or self.maximum() <= self.minimum():
            return
        from PySide6 import QtGui
        p = QtGui.QPainter(self)
        o = QtWidgets.QStyleOptionSlider()
        self.initStyleOption(o)
        gr = self.style().subControlRect(QtWidgets.QStyle.CC_Slider, o, QtWidgets.QStyle.SC_SliderGroove, self)
        hw = self.style().pixelMetric(QtWidgets.QStyle.PM_SliderLength, o, self) // 2
        p.setPen(QtGui.QPen(QtGui.QColor(230, 40, 40), 3))
        for fr, txt in self.marks:
            x = gr.left() + hw + (gr.width() - 2 * hw) * (fr - self.minimum()) / float(self.maximum() - self.minimum())
            p.drawLine(int(x), 1, int(x), self.height() - 2)
        p.end()


class AnimsTab(QtWidgets.QWidget):
    changed = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.game = self.f = self.data = None
        self.own = False
        self.have_items = []
        self.info_ = {"clips": [], "skins": []}
        self.preview = None             # (src, clip, skin, paired) the viewer shows
        self.targets = []               # [(label, anim id, style)]
        self.viewer = Viewer(self)
        self.head = QtWidgets.QLabel("Pick one of your fighters on the left.")
        self.head.setWordWrap(True)

        # the clip
        clip_box = QtWidgets.QGroupBox("1. The animation")
        self.file = QtWidgets.QLineEdit()
        self.file.setPlaceholderText("a .glb / .gltf file with an animation")
        self.file.editingFinished.connect(lambda: self._read(self.file.text().strip()))
        br = QtWidgets.QPushButton("Browse...")
        br.clicked.connect(self._browse)
        self.clip = QtWidgets.QComboBox()
        self.skin = QtWidgets.QComboBox()
        self.opp = QtWidgets.QComboBox()
        for w in (self.clip, self.skin, self.opp):
            w.currentIndexChanged.connect(self._buttons)
        self.prev_btn = QtWidgets.QPushButton("Preview")
        self.prev_btn.clicked.connect(self._preview)
        cl = QtWidgets.QFormLayout(clip_box)
        r = QtWidgets.QHBoxLayout()
        r.addWidget(self.file, 1)
        r.addWidget(br)
        cl.addRow("File", r)
        cl.addRow("Clip", self.clip)
        cl.addRow("Your fighter is", self.skin)
        cl.addRow("The opponent is", self.opp)
        cl.addRow("", self.prev_btn)
        self.ext_btn = QtWidgets.QPushButton("Extract game animations...")
        self.ext_btn.setToolTip("Save any of the game's animations (this fighter's, the shared hit reactions and "
                                "get-ups, every fatality's) on this fighter's model as a glTF file to edit in Blender")
        self.ext_btn.clicked.connect(self._extract)
        cl.addRow("", self.ext_btn)
        self.tmpl_btn = QtWidgets.QPushButton("Save a two-fighter template...")
        self.tmpl_btn.setToolTip("Scorpion and Sub-Zero in their rest pose (T-pose), 1.3 m apart and facing each "
                                 "other, with the game's bone names: open it in Blender, animate both, export it "
                                 "and pick it here as a grab, special move or fatality (skins Scorpion / Sub-Zero)")
        self.tmpl_btn.clicked.connect(self._template)
        cl.addRow("", self.tmpl_btn)

        # what to do with it
        use_box = QtWidgets.QGroupBox("2. Use it as")
        ul = QtWidgets.QVBoxLayout(use_box)
        self.target = QtWidgets.QComboBox()
        self.target.setToolTip("The fighter's animation this clip replaces. Style animations are only replaced "
                               "while that style is the active one.")
        self.rep_btn = QtWidgets.QPushButton("Replace this animation")
        self.rep_btn.clicked.connect(self._replace)
        ul.addWidget(QtWidgets.QLabel("<b>An animation</b> (one-person clip)"))
        ul.addWidget(self.target)
        ul.addWidget(self.rep_btn)
        ul.addSpacing(6)
        ul.addWidget(QtWidgets.QLabel("<b>The grab</b> (Black button; two-person clip)"))
        g = QtWidgets.QFormLayout()
        self.damage = QtWidgets.QSpinBox()
        self.damage.setRange(0, 60)
        self.damage.setValue(15)
        self.damage.setSuffix(" %")
        self.getup = QtWidgets.QComboBox()
        for lab, v in GETUPS:
            self.getup.addItem(lab, v)
        g.addRow("Damage", self.damage)
        g.addRow("The opponent ends", self.getup)
        ul.addLayout(g)
        self.grab_name = QtWidgets.QLineEdit()
        self.grab_name.setPlaceholderText("not in the move list")
        self.grab_name.setMaxLength(30)
        self.grab_name.setToolTip("The grab's line in the pause menu's moves list (first special move, Black button)")
        gn_btn = QtWidgets.QPushButton("Set name")
        gn_btn.setToolTip("Only changes the name in the moves list")
        gn_btn.clicked.connect(self._grab_name)
        rgn = QtWidgets.QHBoxLayout()
        rgn.addWidget(self.grab_name, 1)
        rgn.addWidget(gn_btn)
        g.addRow("Name in the move list", rgn)
        self.grab_btn = QtWidgets.QPushButton("Make it the grab")
        self.grab_btn.clicked.connect(self._grab)
        ul.addWidget(self.grab_btn)
        ul.addWidget(_note("The fighter's grab attempt stays (reach, miss, blocked); when it connects, the clip "
                           "plays on both fighters and the opponent gets up after it."))
        ul.addSpacing(6)
        ul.addWidget(QtWidgets.QLabel("<b>A special move</b> (one- or two-person clip)"))
        sf = QtWidgets.QFormLayout()
        self.sp_name = QtWidgets.QLineEdit()
        self.sp_name.setMaxLength(30)
        self.sp_name.setPlaceholderText("e.g. BLOODY SPEAR")
        self.sp_inputs = QtWidgets.QLineEdit("forward, forward")
        self.sp_button = QtWidgets.QComboBox()
        self.sp_button.addItems(["x", "y", "a", "b"])
        self.sp_button.setCurrentText("y")
        r9 = QtWidgets.QHBoxLayout()
        r9.addWidget(self.sp_inputs, 1)
        r9.addWidget(QtWidgets.QLabel("+"))
        r9.addWidget(self.sp_button)
        sf.addRow("Name in the move list", self.sp_name)
        sf.addRow("Input", r9)
        ul.addLayout(sf)
        self.sp_btn = QtWidgets.QPushButton("Make it a special move")
        self.sp_btn.clicked.connect(self._special)
        ul.addWidget(self.sp_btn)
        ul.addWidget(_note("A two-person clip works like the grab: the fighter's grab attempt (reach, miss), then "
                           "the clip on both fighters (damage and how the opponent ends: as for the grab above). A "
                           "one-person clip just plays. The same name again replaces that move. Effects (sounds, blood): select the "
                           "move in the list under the preview, edit the effects table, then Save changes."))
        ul.addSpacing(6)
        ul.addWidget(QtWidgets.QLabel("<b>The victory pose</b> (one-person clip)"))
        vf = QtWidgets.QFormLayout()
        self.vloop = QtWidgets.QComboBox()
        self.vloop.setToolTip("A second clip of the same file that loops after the first one; without it the first "
                              "clip's last frame is held")
        self.vfloat = QtWidgets.QComboBox()
        for lab, v in (("find out from the clip", "auto"), ("stays on the floor", "no"), ("leaves the floor", "yes")):
            self.vfloat.addItem(lab, v)
        self.vcam = QtWidgets.QComboBox()
        for lab, v in (("the round-end camera", None), ("close-up", "close"), ("side view", "side")):
            self.vcam.addItem(lab, v)
        self.vvoice = QtWidgets.QSpinBox()
        self.vvoice.setRange(-1, 91)
        self.vvoice.setValue(-1)
        self.vvoice.setSpecialValueText("none")
        self.vvoice.setToolTip("One of the fighter's own voices (Audio tab numbers), said at the frame on the right")
        self.vvframe = QtWidgets.QSpinBox()
        self.vvframe.setRange(0, 9999)
        self.vvframe.setValue(10)
        self.vvframe.setPrefix("at frame ")
        r7 = QtWidgets.QHBoxLayout()
        r7.addWidget(self.vvoice)
        r7.addWidget(self.vvframe)
        vf.addRow("Then", self.vloop)
        vf.addRow("The pose", self.vfloat)
        vf.addRow("Camera", self.vcam)
        vf.addRow("Voice", r7)
        ul.addLayout(vf)
        self.vic_btn = QtWidgets.QPushButton("Make it the victory pose")
        self.vic_btn.clicked.connect(self._victory)
        ul.addWidget(self.vic_btn)
        self.vbuilt = QtWidgets.QComboBox()
        self.vbuilt.setToolTip("Another fighter's own victory animations, copied onto this one (camera and voice "
                               "above still apply). A clip made the victory pose later takes its place.")
        self.vbuilt_btn = QtWidgets.QPushButton("Use this built-in victory")
        self.vbuilt_btn.clicked.connect(self._victory_builtin)
        r8 = QtWidgets.QHBoxLayout()
        r8.addWidget(self.vbuilt, 1)
        r8.addWidget(self.vbuilt_btn)
        ul.addWidget(QtWidgets.QLabel("Or, until you have a clip of your own:"))
        ul.addLayout(r8)
        ul.addWidget(_note("Plays when the fighter wins the match (\"<name> WINS\"), in both costumes."))
        ul.addSpacing(6)
        ul.addWidget(QtWidgets.QLabel("<b>A fatality</b> (one- or two-person clip)"))
        fl = QtWidgets.QFormLayout()
        self.slot = QtWidgets.QComboBox()
        self._fill_slots(False)
        self.inputs = QtWidgets.QLineEdit("down, forward, forward, down")
        self.button = QtWidgets.QComboBox()
        self.button.addItems(["x", "y", "a", "b"])
        self.button.setCurrentText("y")
        r2 = QtWidgets.QHBoxLayout()
        r2.addWidget(self.inputs, 1)
        r2.addWidget(QtWidgets.QLabel("+"))
        r2.addWidget(self.button)
        self.music = QtWidgets.QLineEdit()
        self.music.setPlaceholderText("no music")
        mb = QtWidgets.QPushButton("Browse...")
        mb.clicked.connect(self._music)
        r3 = QtWidgets.QHBoxLayout()
        r3.addWidget(self.music, 1)
        r3.addWidget(mb)
        fl.addRow("Slot", self.slot)
        fl.addRow("Input", r2)
        fl.addRow("Music", r3)
        ul.addLayout(fl)
        # effects (fatality_fx.py; host op 0xF5): limb off, body bursts, limb into the hand, blood, puddles
        ul.addWidget(_note("Effects (gore, sounds) of the fatality or special move selected under the preview, at clip frames. Move the slider to find a frame; Add effect "
                           "puts the new row there."))
        self.fx_table = QtWidgets.QTableWidget(0, 4)
        self.fx_table.setHorizontalHeaderLabels(["Frame", "Effect", "Detail", ""])
        self.fx_table.verticalHeader().setVisible(False)
        hh = self.fx_table.horizontalHeader()
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.Fixed)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.Fixed)
        hh.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QtWidgets.QHeaderView.Fixed)
        self.fx_table.setColumnWidth(3, 44)
        self.fx_table.setColumnWidth(0, 84)
        self.fx_table.setColumnWidth(1, 118)
        self.fx_table.setMinimumHeight(130)
        ul.addWidget(self.fx_table)
        r5 = QtWidgets.QHBoxLayout()
        fa = QtWidgets.QPushButton("Add effect")
        fa.clicked.connect(lambda: self._fx_row(str(self.slider.value()), "fly", "head"))
        fr_ = QtWidgets.QPushButton("Remove effect")
        fr_.clicked.connect(lambda: (self.fx_table.removeRow(self.fx_table.currentRow()), self._fx_refresh())
                            if self.fx_table.currentRow() >= 0 else None)
        fp_ = QtWidgets.QPushButton("Own prop model...")
        fp_.setToolTip("Put a model (.glb / .gltf / .obj) into this fighter as prop 0-7 for the Own prop effects.\n"
                       "Its origin is the point that sits on the bone (hand or body part).")
        fp_.clicked.connect(self._add_prop)
        r5.addWidget(fa)
        r5.addWidget(fr_)
        r5.addWidget(fp_)
        r5.addStretch(1)
        ul.addLayout(r5)
        # camera (fat_camera.py; the game's own fatality camera = slot 12 of the fatality section)
        cr = QtWidgets.QHBoxLayout()
        cr.addWidget(QtWidgets.QLabel("Camera"))
        self.cam_mode = QtWidgets.QComboBox()
        self.cam_mode.addItem("Automatic shots", "")
        self.cam_mode.addItem("Own camera keys", "keys")
        self.cam_mode.setToolTip("Automatic shots: fixed shots around the fighters.\nOwn camera keys: the camera glides "
                                 "from key to key (frames of the clip).\nStock: the camera path of one of the game's "
                                 "fatalities (made for that fatality's distances).")
        cr.addWidget(self.cam_mode, 1)
        ul.addLayout(cr)
        ul.addWidget(_note("Camera keys are metres from the fighter's feet: z towards the opponent, x towards "
                           "the viewer when negative, y up. Turn the preview to a view you like and press Add key "
                           "from the view."))
        self.cam_table = QtWidgets.QTableWidget(0, 3)
        self.cam_table.setHorizontalHeaderLabels(["Frame", "Camera at (x, y, z)", "Looks at (x, y, z)"])
        self.cam_table.verticalHeader().setVisible(False)
        ch = self.cam_table.horizontalHeader()
        ch.setSectionResizeMode(0, QtWidgets.QHeaderView.Fixed)
        ch.setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        ch.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        self.cam_table.setColumnWidth(0, 84)
        self.cam_table.setMinimumHeight(100)
        ul.addWidget(self.cam_table)
        r6 = QtWidgets.QHBoxLayout()
        ck = QtWidgets.QPushButton("Add key from the view")
        ck.setToolTip("A key at the slider's frame from the preview's current view")
        ck.clicked.connect(self._cam_from_view)
        cx = QtWidgets.QPushButton("Remove key")
        cx.clicked.connect(lambda: (self.cam_table.removeRow(self.cam_table.currentRow()), self._cam_refresh())
                           if self.cam_table.currentRow() >= 0 else None)
        self.cam_through = QtWidgets.QCheckBox("View through it")
        self.cam_through.setToolTip("The preview shows what the fatality camera sees")
        self.cam_through.toggled.connect(lambda *_: self._cam_refresh())
        r6.addWidget(ck)
        r6.addWidget(cx)
        r6.addWidget(self.cam_through)
        r6.addStretch(1)
        ul.addLayout(r6)
        self.cam_mode.currentIndexChanged.connect(lambda *_: self._cam_refresh())
        self.fat_btn = QtWidgets.QPushButton("Make it the fatality")
        self.fat_btn.clicked.connect(self._fatality)
        self.save_btn = QtWidgets.QPushButton("Save changes to this fatality")
        self.save_btn.setToolTip("Keeps the fatality's animation; saves its effects, input and music")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self._save_fat)
        ul.addWidget(self.fat_btn)
        ul.addWidget(self.save_btn)
        ul.addStretch(1)

        # what the fighter has now
        have_box = QtWidgets.QGroupBox("3. Your fighter's own animations")
        hl = QtWidgets.QVBoxLayout(have_box)
        self.have = QtWidgets.QListWidget()
        self.have.currentRowChanged.connect(self._show_have)
        self.rm_btn = QtWidgets.QPushButton("Take it off")
        self.rm_btn.clicked.connect(self._remove)
        hl.addWidget(self.have, 1)
        hl.addWidget(self.rm_btn)

        # preview bar
        self.play = QtWidgets.QPushButton("Pause")
        self.play.clicked.connect(self._toggle)
        self.slider = MarkSlider(QtCore.Qt.Horizontal)
        self.slider.valueChanged.connect(self._scrub)
        self.viewer.frameChanged.connect(self._frame)
        self.label = QtWidgets.QLabel("")
        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(self.play)
        bar.addWidget(self.slider, 1)
        bar.addWidget(self.label)
        mid = QtWidgets.QVBoxLayout()
        mid.addWidget(self.head)
        mid.addWidget(self.viewer, 1)
        mid.addLayout(bar)
        mid.addWidget(have_box)
        side = QtWidgets.QVBoxLayout()
        side.addWidget(clip_box)
        side.addWidget(use_box, 1)
        sidew = QtWidgets.QWidget()
        sidew.setLayout(side)
        sidew.setMinimumWidth(340)
        sidew.setMaximumWidth(400)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidget(sidew)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(360)
        scroll.setMaximumWidth(420)
        lay = QtWidgets.QHBoxLayout(self)
        lay.addLayout(mid, 1)
        lay.addWidget(scroll)
        self._buttons()

    # ------------------------------------------------------------------------------------------------ fighter
    def _fill_slots(self, sidekick):
        """fatality slots: 1 / 2, and 4 / 5 = the second character's on sidekick fighters (sidekick.py)"""
        self.slot.clear()
        for n in (1, 2) + ((4, 5) if sidekick else ()):
            self.slot.addItem(("Second character: fatality %d" % (n - 3)) if n > 3 else
                              ("First character: fatality %d" % n) if sidekick else "Fatality %d" % n, n)

    def _slot_index(self, n):
        i = self.slot.findData(n)
        return i if i >= 0 else 0

    def load(self, game, fighter):
        self.game, self.f = game, fighter
        self.own = bool(game and is_editor_mod(game, fighter))
        sk = False
        if self.own:
            try:
                import fighter_mod
                sk = fighter_mod.EditMod(game, fighter.mod).is_sidekick()
            except Exception:
                sk = False
        if sk != (self.slot.count() > 2):
            self._fill_slots(sk)
        if game:
            self._cam_fill_stock()
        self.preview = None
        try:
            data = open(fighter.path, "rb").read()
            self.viewer.set_body(mkd_geo.Body(data), mkd_anim.bones_table(data))
        except Exception as e:
            self.head.setText("%s: can't show this body (%s)" % (fighter.name, e))
            self.data = None
        else:
            self.data = data
            self.head.setText("%s - %s" % (fighter.name, "your fighter" if self.own else
                                           "only your own fighters get animations (File > Kopy Fighter)"))
        self._targets()
        self._fill_vbuilt()
        self._fill_have()
        self._buttons()

    def _fill_vbuilt(self):
        """fighters with a victory pose of their own (victory_maker.builtin_sources), once per game folder"""
        self.vbuilt.clear()
        if not (self.own and self.game):
            return
        if getattr(self, "_vb_game", None) != self.game:
            try:
                import victory_maker
                self._vb_list = victory_maker.builtin_sources(self.game)
            except BaseException:
                self._vb_list = []
            self._vb_game = self.game
        for lab, p in self._vb_list:
            if os.path.abspath(p) != os.path.abspath(self.f.path):
                self.vbuilt.addItem(lab, p)

    def _targets(self):
        self.target.clear()
        self.targets = []
        if not (self.own and self.data):
            return
        try:
            import anim_to_mka
            ids = anim_to_mka.anim_ids(self.data, self.f.sections, self.f.module)
            names = {(s_, i_): an.name.replace(".mka", "") for s_, i_, an in mkd_anim.anims_in(self.data)}
        except Exception:
            return
        for k, (aid, st) in sorted(ids.items(), key=lambda kv: (kv[1][1] or 0, kv[1][0])):
            lab = "%s  (%s%d)" % (names.get(k, "?"), "style %d, id " % st if st else "id ", aid)
            self.targets.append((lab, aid, st))
            self.target.addItem(lab)

    def _built(self, kind, key=None):
        """(Anim, partner) of an installed grab / fatality, read from the pack, or None"""
        try:
            return MT.built_anims(self.game, self.f, kind, key)
        except Exception:
            return None

    def _fill_have(self):
        """the installed list; the item that was selected stays selected (after a save the list is read again and
        "Save changes to this fatality" must stay usable)"""
        r = self.have.currentRow()
        old = getattr(self, "have_items", [])
        keep = old[r][:2] if 0 <= r < len(old) else None
        self.have.blockSignals(True)
        try:
            self._fill_have_list()
        finally:
            self.have.blockSignals(False)
        i = next((k for k, it in enumerate(self.have_items) if keep and it[:2] == keep), -1)
        if i >= 0:
            self.have.setCurrentRow(i)
        self._show_have(self.have.currentRow())

    def _fill_have_list(self):
        self.have.clear()
        self.have_items = []
        if not self.own:
            return
        try:
            for aid, p, st, an in MT.own_anims(self.game, self.f.mod):
                self.have_items.append(("anim", (aid, st), an))
                self.have.addItem("Animation %d%s: %s" % (aid, " (style %d)" % st if st else "", os.path.basename(p)))
            g = MT.grab_info(self.game, self.f.mod)
            if g:
                s = g.get("settings", {})
                self.have_items.append(("grab", None, self._built("grab")))
                self.have.addItem("Grab: %s (%s)" % (s.get("clip"), os.path.basename(s.get("anim") or "?")))
            v = MT.victory_info(self.game, self.f.mod)
            if v:
                s = v.get("settings", {})
                try:
                    built = MT.victory_anims(self.game, self.f)
                except Exception:
                    built = None
                self.have_items.append(("victory", None, built))
                if s.get("builtin"):
                    self.have.addItem("Victory pose: built-in, from %s" % os.path.basename(s["builtin"]))
                else:
                    self.have.addItem("Victory pose: %s%s" % (s.get("clip"), " then %s" % s["loop"] if s.get("loop") else ""))
            for k, e in sorted(MT.specials_info(self.game, self.f.mod).items()):
                st = e.get("settings", {})
                self.have_items.append(("special", e.get("name") or k, self._built("special", e.get("name") or k)))
                self.have.addItem("Special: %s (%s + %s)" % (e.get("name") or k, st.get("input", "").replace(",", ", "),
                                                              str(st.get("button", "")).upper()))
            self.grab_name.setText(MT.throw_name(self.game, self.f.mod) or "")
            self.have_fat = {}
            for k, e in sorted(MT.fatalities(self.game, self.f.mod).items()):
                self.have_fat[int(k)] = e
                self.have_items.append(("fatality", int(k), self._built("fatality", k)))
                self.have.addItem("Fatality %s: %s%s" % (k, e.get("clip") or os.path.basename(e.get("anim") or "?"),
                                                         " (two people)" if e.get("paired") else ""))
        except Exception as e:
            self.have.addItem("(can't read: %s)" % e)

    def _floor_frame(self, built=None):
        """frame where the previewed opponent's head reaches the floor (0 if none / one-person clip)"""
        v = self.viewer
        an, partner = built if built else (v.anim, v.partner)
        if not partner or v.model is None:
            return 0
        try:
            import fx_preview
            f = fx_preview.floor_hit(v.model.body, mkd_anim.pose, partner[0], v.bones)
            return int(f) if f is not None else 0
        except Exception:
            return 0

    def _fx_load(self, spec):
        """the effects table = these rows only (the selected fatality's / special's; empty for anything else)"""
        import fatality_fx as FXT
        self._fx_quiet = True
        self.fx_table.setRowCount(0)
        for when, eff, det in FXT.parse_spec(spec):
            self._fx_row(when, eff, det)
        self._fx_quiet = False
        self._fx_refresh()

    def _special_entry(self, name):
        return next((e for k, e in MT.specials_info(self.game, self.f.mod).items() if (e.get("name") or k) == name), {})

    def _show_have(self, row):
        kind = self.have_items[row][0] if 0 <= row < len(self.have_items) else None
        fat = kind == "fatality"
        self.save_btn.setEnabled(kind in ("fatality", "special"))
        self.save_btn.setText("Save changes to fatality %d" % self.have_items[row][1] if fat else
                              "Save changes to %s" % self.have_items[row][1] if kind == "special"
                              else "Save changes to this fatality")
        if 0 <= row < len(self.have_items) and self.have_items[row][2] is not None:
            an, partner = self.have_items[row][2] if isinstance(self.have_items[row][2], tuple) \
                else (self.have_items[row][2], None)
            self.viewer.set_anim(an, partner)
            self.viewer.playing = True
            self.play.setText("Pause")
            self.slider.setRange(0, max(0, an.frames - 1))
            self._status("%s: %d frames%s" % (self.have.item(row).text(), an.frames,
                                              ", opponent %.2f m in front" % partner[1] if partner else ""))
        if fat:
            import fatality_fx as FXT    # show that fatality's slot, input, music and effects, ready to change
            e = getattr(self, "have_fat", {}).get(self.have_items[row][1], {})
            import custom_fatality as CF
            self._set_view_fps(CF.find_source(self.game, self.f.mod, e.get("anim"), e.get("anim_kept")))
            self.slot.setCurrentIndex(self._slot_index(self.have_items[row][1]))
            if e.get("input"):
                self.inputs.setText(", ".join(e["input"].split(",")))
            if e.get("button"):
                self.button.setCurrentText(e["button"])
            self.music.setText(e.get("music") or "")
            self._fx_quiet = True
            self.fx_table.setRowCount(0)
            for when, eff, det in FXT.parse_spec(e.get("gore")):
                self._fx_row(when, eff, det)
            self._fx_quiet = False
            self._fx_refresh()
            self._fx_refresh()
            self._cam_set(e.get("camera_anim"))
        elif kind == "special":         # its name, input and effects, ready to change
            e = self._special_entry(self.have_items[row][1])
            st = e.get("settings", {})
            import custom_fatality as CF
            self._set_view_fps(CF.find_source(self.game, self.f.mod, st.get("anim"), e.get("anim_kept")))
            self.sp_name.setText(e.get("name") or "")
            self.sp_inputs.setText(", ".join((st.get("input") or "").split(",")))
            if st.get("button"):
                self.sp_button.setCurrentText(st["button"])
            self._fx_load(st.get("gore"))
        elif kind is not None:          # an animation / the grab / the victory pose: no effects of their own
            self._fx_load(None)
        self._buttons()

    # ------------------------------------------------------------------------------------------------ clip
    def _browse(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Animation (glTF)", os.path.dirname(self.file.text()) or
                                                     os.path.expanduser("~"), CLIPS)
        if p:
            self.file.setText(p)
            self._read(p)

    def _read(self, p):
        self.clip.clear()
        self.skin.clear()
        self.opp.clear()
        self.info_ = {"clips": [], "skins": []}
        if p and os.path.exists(p):
            try:
                self.info_ = MT.gltf_info(p)
            except Exception as e:
                QtWidgets.QMessageBox.warning(self, "Animation", "Can't read %s: %s" % (p, e))
        self.clip.addItems(self.info_["clips"])
        self.vloop.clear()
        self.vloop.addItem("hold the last frame", None)
        for c in self.info_["clips"]:
            self.vloop.addItem("loop %s" % c, c)
        # skins go to the tools by index ("skin 0" is only a label when the file names none)
        for k, s in enumerate(self.info_["skins"] or ["(the only skeleton)"]):
            self.skin.addItem(s, str(k))
        self.opp.addItem("nobody (one-person clip)", None)
        for k, s in enumerate(self.info_["skins"]):
            self.opp.addItem(s, str(k))
        if len(self.info_["skins"]) > 1:
            self.opp.setCurrentIndex(2)
        self._buttons()

    def _clip_args(self):
        return (self.file.text().strip(), self.clip.currentText(), self.skin.currentData() or "0",
                self.opp.currentData())

    def _music(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Music", os.path.expanduser("~"), MUSIC)
        if p:
            self.music.setText(p)

    def _buttons(self):
        has_clip = bool(self.info_["clips"]) and self.own and self.data is not None
        src, clip, skin, opp = self._clip_args() if has_clip else (None, None, None, None)
        paired = bool(has_clip and opp and opp != skin)
        self.prev_btn.setEnabled(has_clip and not (opp and opp == skin))
        self.rep_btn.setEnabled(has_clip and not opp and bool(self.targets))
        self.grab_btn.setEnabled(paired)
        self.sp_btn.setEnabled(has_clip and not (opp and opp == skin))
        self.fat_btn.setEnabled(has_clip and not (opp and opp == skin))
        self.vic_btn.setEnabled(has_clip and not opp)
        self.vbuilt_btn.setEnabled(self.own and self.vbuilt.count() > 0)
        self.ext_btn.setEnabled(self.data is not None and bool(self.game))
        self.tmpl_btn.setEnabled(bool(self.game))
        r = self.have.currentRow()
        self.rm_btn.setEnabled(self.own and 0 <= r < len(getattr(self, "have_items", [])))

    # ------------------------------------------------------------------------------------------------ preview
    def _preview(self):
        src, clip, skin, opp = self._clip_args()
        lines = []
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            an, partner = MT.preview_clip(self.game, self.f, src, clip, skin, opp, log=lines.append)
        except BaseException as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "Preview", "%s\n\n%s" % (e, "\n".join(str(x) for x in lines[-8:])))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.preview = (src, clip, skin, opp)
        self._set_view_fps(src)
        self.viewer.set_anim(an, partner)
        self.slider.setRange(0, max(0, an.frames - 1))
        self._fx_refresh()
        self._status("%s: %d frames%s" % (clip, an.frames, ", opponent %.2f m in front" % partner[1] if partner else ""))

    def _toggle(self):
        self.viewer.playing = not self.viewer.playing
        self.play.setText("Pause" if self.viewer.playing else "Play")

    def _view_fps(self):
        """frame rate of the glTF the preview shows (the file box's, or an installed fatality's own file)"""
        return getattr(self, "view_fps", None)

    def _set_view_fps(self, path):
        fps = None
        if path and str(path).lower().endswith((".glb", ".gltf")) and os.path.exists(path):
            try:
                fps = MT.gltf_info(path).get("fps")
            except Exception:
                fps = None
        self.view_fps = fps
        for r in range(self.fx_table.rowCount()):        # redraw the frame cells with the new rate
            w = self.fx_table.cellWidget(r, 0)
            if isinstance(w, FrameSpin):
                v = w.value()
                w.setValue(v + 1 if v < w.maximum() else v - 1)
                w.setValue(v)

    def _frame_text(self, f):
        """game frame + the frame of the glTF file's own timeline (Blender: 24 fps by default, the game 60)"""
        fps = self._view_fps()
        if fps and fps != 60:
            return "frame %d  (file frame %d at %s fps)" % (f, int(round(f * fps / 60.0)), fps)
        return "frame %d" % f

    def _scrub(self, v):
        if not self.viewer.playing:
            self.viewer.set_frame(v)
        self.label.setText(self._frame_text(v))

    def _frame(self, f):
        self.slider.blockSignals(True)
        self.slider.setValue(f)
        self.slider.blockSignals(False)
        self.label.setText(self._frame_text(f))

    # ------------------------------------------------------------------------------------------------ actions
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
        self._fill_have()
        self._buttons()
        self.changed.emit(done)
        self._status(done)
        return True

    def _status(self, msg):
        w = self.window()
        if hasattr(w, "status"):
            w.status.showMessage(msg, 8000)

    def _replace(self):
        i = self.target.currentIndex()
        if not (0 <= i < len(self.targets)):
            return
        lab, aid, st = self.targets[i]
        src, clip, skin, _ = self._clip_args()
        self._run("Animation", lambda log: MT.add_anim(self.game, self.f.mod, self.f, aid, st, src, clip, skin, log=log),
                  "%s is %s now" % (lab.split("  (")[0], clip))

    def _grab(self):
        src, clip, skin, opp = self._clip_args()
        name = self.grab_name.text().strip()

        def job(log):
            MT.set_grab(self.game, self.f.mod, src, clip, skin, opp, self.damage.value() / 100.0,
                        self.getup.currentData(), log=log)
            if name:
                MT.set_throw_name(self.game, self.f.mod, name)
        self._run("Grab", job, "The grab is %s now (Black button)" % clip)

    def _template(self):
        if not self.game:
            return
        out, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Two-fighter template", os.path.join(
            self.game, "scorpion_subzero_template.glb"), "glTF (*.glb)")
        if not out:
            return
        if not out.lower().endswith(".glb"):
            out += ".glb"
        import anim_extract
        if self._run("Template", lambda log: anim_extract.template(self.game, out, log=log),
                     "Template saved: %s" % out):
            self.file.setText(out)
            self._read(out)

    def _grab_name(self):
        if not (self.own and getattr(self.f, "mod", None)):
            return
        name = self.grab_name.text().strip()
        self._run("Grab", lambda log: MT.set_throw_name(self.game, self.f.mod, name),
                  "The grab is %s in the move list" % name.upper() if name else "The grab is not in the move list now")

    def _special(self):
        name = self.sp_name.text().strip()
        if not name:
            QtWidgets.QMessageBox.warning(self, "Special move", "Give the move a name (it shows in the moves list).")
            return
        dirs = [d.strip().lower() for d in self.sp_inputs.text().replace(" ", ",").split(",") if d.strip()]
        if not dirs or any(d not in DIRS for d in dirs):
            QtWidgets.QMessageBox.warning(self, "Input", "Use forward, back, up and down only, separated by commas.")
            return
        src, clip, skin, opp = self._clip_args()
        paired = opp if (opp and opp != skin) else None
        gore = self._special_entry(name.upper()[:30]).get("settings", {}).get("gore")   # remade: keeps its effects
        self._run("Special move", lambda log: MT.set_special(
            self.game, self.f.mod, src, name, self.sp_button.currentText(), ",".join(dirs), clip, skin, paired,
            damage=self.damage.value() / 100.0, getup=self.getup.currentData(), gore=gore, log=log),
            "%s is a special move now (%s + %s)" % (name.upper(), ", ".join(dirs), self.sp_button.currentText().upper()))

    def _save_special(self, name):
        """remake the selected special from its own clip with the input and effects shown"""
        import custom_fatality as CF
        e = self._special_entry(name)
        st = e.get("settings", {})
        src = CF.find_source(self.game, self.f.mod, st.get("anim"), e.get("anim_kept"))
        if not src:
            QtWidgets.QMessageBox.warning(self, "Special move", "The animation file this move was made from is "
                                          "gone:\n%s" % st.get("anim"))
            return
        dirs = [d.strip().lower() for d in self.sp_inputs.text().replace(" ", ",").split(",") if d.strip()]
        if not dirs or any(d not in DIRS for d in dirs):
            QtWidgets.QMessageBox.warning(self, "Input", "Use forward, back, up and down only, separated by commas.")
            return
        gore = self._fx_spec()
        if gore and any(r.split(":", 2)[1:2] and r.split(":", 2)[1].startswith("prop") for r in gore.split(";") if ":" in r):
            QtWidgets.QMessageBox.information(self, "Special move", "Own props only work in fatalities; those rows "
                                              "are left out of the special move.")
        self._run("Special move", lambda log: MT.set_special(
            self.game, self.f.mod, src, name, self.sp_button.currentText(), ",".join(dirs), st.get("clip") or "0",
            st.get("skin") or "0", st.get("paired"), st.get("window") or 25, st.get("damage", 0.15),
            st.get("getup") or "back", gore=gore, log=log), "%s saved" % name)

    def _victory(self):
        src, clip, skin, _ = self._clip_args()
        loop = self.vloop.currentData()
        sounds = ["%d:voice:%d" % (self.vvframe.value(), self.vvoice.value())] if self.vvoice.value() >= 0 else []
        cam = self.vcam.currentData()
        shots = ["0:%s" % MT.VICTORY_SHOTS[cam]] if cam else []
        self._run("Victory", lambda log: MT.set_victory(self.game, self.f.mod, src, clip, skin, loop,
                                                        self.vfloat.currentData(), sounds, shots, log=log),
                  "The victory pose is %s now" % clip)

    def _victory_builtin(self):
        p = self.vbuilt.currentData()
        if not p:
            return
        lab = self.vbuilt.currentText()
        sounds = ["%d:voice:%d" % (self.vvframe.value(), self.vvoice.value())] if self.vvoice.value() >= 0 else []
        cam = self.vcam.currentData()
        shots = ["0:%s" % MT.VICTORY_SHOTS[cam]] if cam else []
        self._run("Victory", lambda log: MT.set_victory_builtin(self.game, self.f.mod, p, self.vfloat.currentData(),
                                                                sounds, shots, log=log),
                  "The victory pose is %s's now" % lab.rsplit(" (", 1)[0])

    def _extract(self):
        from anim_extract_dialog import AnimExtractDialog

        def show(an):
            self.viewer.set_anim(an, None)
            self.viewer.playing = True
            self.play.setText("Pause")
            self.slider.setRange(0, max(0, an.frames - 1))

        def opened(path):
            self.file.setText(path)
            self._read(path)
        AnimExtractDialog(self, self.game, self.f, show, opened if self.own else None).exec()

    def _fx_row(self, when, effect, detail):
        import fatality_fx as FXT
        r = self.fx_table.rowCount()
        self.fx_table.insertRow(r)
        w = FrameSpin(self._view_fps)
        if when == "floor":                      # old rows: the frame the opponent's head reaches the floor
            when = self._floor_frame()
        elif str(when).strip().lower().startswith("b"):
            import custom_fatality as CF
            when = CF.file_frame(when, self._view_fps() or 60)
        w.setValue(int(when))
        e = QtWidgets.QComboBox()
        for k, t in FXT.EFFECTS:
            e.addItem(t, k)
        d = QtWidgets.QComboBox()

        def fill(_=None, keep=None):
            d.clear()
            for k, t in FXT.details(e.currentData(), self._own_props(), self._own_prop_clips(),
                                    list(self.info_.get("clips") or []) if getattr(self, "info_", None) else []):
                d.addItem(t, k)
            if keep is not None:
                i = d.findData(keep)
                if i < 0 and keep:           # a detail written by hand (offsets etc.): keep it as it is
                    d.addItem(keep, keep)
                    i = d.count() - 1
                d.setCurrentIndex(max(0, i))
        pb = QtWidgets.QPushButton("Play")
        pb.setToolTip("Hear it (a scream plays this fighter's voice here; in the game it is the opponent's)")

        def sound_row(_=None):
            pb.setEnabled(e.currentData() in ("snd", "say", "scream"))
        d.currentIndexChanged.connect(lambda *_: d.setToolTip(d.currentText()))
        e.currentIndexChanged.connect(fill)
        e.currentIndexChanged.connect(sound_row)
        e.setCurrentIndex(max(0, e.findData(effect)))
        fill(keep=detail)
        sound_row()
        pb.clicked.connect(lambda: self._fx_play(e.currentData(), d.currentData()))
        self.fx_table.setCellWidget(r, 0, w)
        self.fx_table.setCellWidget(r, 1, e)
        self.fx_table.setCellWidget(r, 2, d)
        self.fx_table.setCellWidget(r, 3, pb)
        for sig in (w.valueChanged, e.currentIndexChanged, d.currentIndexChanged):
            sig.connect(lambda *_: self._fx_refresh())
        self._fx_refresh()

    # ------------------------------------------------------------------------------------------------ camera
    def _cam_fill_stock(self):
        if getattr(self, "_cam_stock", None) is not None:
            return
        import fat_camera
        try:
            self._cam_stock = dict(fat_camera.stock_cameras(os.path.join(self.game, "orig", "mkd", "art")))
        except Exception as e:
            self._cam_stock = {}
            self._status("stock cameras not read: %s" % e)
        for lab in sorted(self._cam_stock, key=str.lower):
            self.cam_mode.addItem("Stock: %s" % lab, "stock:" + lab)

    def _cam_row(self, frame, pos, look):
        r = self.cam_table.rowCount()
        self.cam_table.insertRow(r)
        w = QtWidgets.QSpinBox()
        w.setRange(0, 99999)
        w.setValue(int(frame))
        self.cam_table.setCellWidget(r, 0, w)
        for c, v in ((1, pos), (2, look)):
            e = QtWidgets.QLineEdit(", ".join("%.2f" % x for x in v))
            e.editingFinished.connect(self._cam_refresh)
            self.cam_table.setCellWidget(r, c, e)
        w.valueChanged.connect(lambda *_: self._cam_refresh())

    def _cam_keys(self):
        """camera keys of the table -> fat_camera spec text (None when none / unreadable rows skipped)"""
        out = []
        for r in range(self.cam_table.rowCount()):
            w, p, l = (self.cam_table.cellWidget(r, c) for c in range(3))
            try:
                pv = [float(x) for x in p.text().replace(" ", "").split(",")]
                lv = [float(x) for x in l.text().replace(" ", "").split(",")]
            except ValueError:
                continue
            if len(pv) == 3 and len(lv) == 3:
                out.append("%d:%s" % (w.value(), ",".join("%.3f" % x for x in pv + lv)))
        return ";".join(out) or None

    def _cam_spec(self):
        """--camera-anim text of the camera box (None = automatic shots)"""
        mode = self.cam_mode.currentData() or ""
        if mode == "keys":
            return self._cam_keys()
        return mode or None

    def _cam_set(self, spec):
        """show a saved --camera-anim text in the camera box"""
        import fat_camera
        self._cam_fill_stock()
        self.cam_table.setRowCount(0)
        if not spec:
            self.cam_mode.setCurrentIndex(0)
        elif spec.startswith("stock:"):
            i = self.cam_mode.findData(spec)
            self.cam_mode.setCurrentIndex(max(0, i))
        else:
            self.cam_mode.setCurrentIndex(self.cam_mode.findData("keys"))
            for fr, pos, look, roll in fat_camera.parse_keys(spec):
                self._cam_row(fr, pos, look)
        self._cam_refresh()

    def _cam_from_view(self):
        """a key at the slider's frame from the preview's current (orbit) view"""
        v = self.viewer
        mv = getattr(v, "orbit_mv", None)
        if mv is None:
            return
        import numpy as np
        R, t = mv[:3, :3], mv[3, :3]
        pos = -t @ R.T                              # row vectors: v_cam = v R + t
        fwd = -R[:, 2]
        look = pos + fwd * max(1.0, float(v.dist))
        if self.cam_mode.currentData() != "keys":
            self.cam_mode.setCurrentIndex(self.cam_mode.findData("keys"))
        self._cam_row(self.slider.value(), pos, look)
        self._cam_refresh()

    def _cam_refresh(self):
        """the camera path the preview can look through (fat_camera.Camera / sample)"""
        import fat_camera
        v = self.viewer
        path = None
        mode = self.cam_mode.currentData() or ""
        try:
            if mode == "keys" and self._cam_keys():
                keys = fat_camera.parse_keys(self._cam_keys())
                path = lambda f, k=keys: fat_camera.sample(k, f)
            elif mode.startswith("stock:") and getattr(self, "_cam_stock", None):
                cam = fat_camera.Camera(self._cam_stock[mode[6:]])
                path = cam.at
        except Exception as e:
            self._status("camera not shown: %s" % e)
        v.cam_path = path if self.cam_through.isChecked() else None
        v.update()

    def _own_props(self):
        """numbers of the fighter's own fatality props (model_tools.fat_props)"""
        try:
            return sorted(MT.fat_props(self.game, self.f.mod)) if getattr(self.f, "mod", None) else []
        except Exception:
            return []

    def _limb_anim(self, clip, skin):
        """whole-body Anim a cut limb follows in the preview (custom_fatality.limb_whole, cached per clip)"""
        import custom_fatality as CF
        import mkd_anim
        an = self.viewer.anim
        if not hasattr(an, "cf_src"):     # an installed fatality: the preview plays its built limb clip instead
            return None
        c = self.__dict__.setdefault("_limb_cache", {})
        key = (id(an), clip, skin)
        if key not in c:
            rec = CF.limb_whole(an.cf_src, clip, skin or an.cf_skin, an.cf_names, self.f.path, an.cf_tmpl,
                                an.cf_vskel)
            c[key] = mkd_anim.Anim(rec, clip)
        return c[key]

    def _own_prop_clips(self):
        """{prop: [clip names]} of the fighter's own props with joints (they can play their clips)"""
        try:
            fp = MT.fat_props(self.game, self.f.mod) if getattr(self.f, "mod", None) else {}
            return {n: list(v.get("clips") or []) for n, v in fp.items() if v.get("joints")}
        except Exception:
            return {}

    def _add_prop(self):
        """own model -> EDPROP<n> in the fighter's packs (model_tools.add_fat_prop)"""
        if not getattr(self.f, "mod", None):
            QtWidgets.QMessageBox.information(self, "Own prop", "Props go into your own fighters only.")
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Prop model", "", "Models (*.glb *.gltf *.obj)")
        if not path:
            return
        have = self._own_props()
        items = ["Prop %d%s" % (n, " (replace)" if n in have else "") for n in range(8)]
        free = next((n for n in range(8) if n not in have), 0)
        it, ok = QtWidgets.QInputDialog.getItem(self, "Own prop", "Put it in:", items, free, False)
        if not ok:
            return
        n = items.index(it)
        length, ok = QtWidgets.QInputDialog.getDouble(self, "Own prop", "Length along its +z axis in metres "
                                                      "(0 = keep the model's size):", 0.0, 0.0, 5.0, 2)
        if not ok:
            return
        if self._run("Prop", lambda log: MT.add_fat_prop(self.game, self.f.mod, n, path, "z", length, log=log),
                     "Prop %d is %s now: use it in the Own prop effects, then save the fatality" % (n, os.path.basename(path))):
            self._ploader_f = None               # the preview reads the new model
            self._fx_refresh()

    def _fx_play(self, effect, detail):
        """play a sound row (fatality_fx.sound_file) with the Audio tab's player"""
        import tempfile
        import fatality_fx as FXT
        try:
            p = FXT.sound_file(self.game, self.f, effect, detail or "", os.path.join(tempfile.gettempdir(), "mkd_editor_fx"))
        except Exception as ex:
            self._status("can't play it: %s" % ex)
            return
        if not p:
            self._status("this fighter has no such sound")
            return
        if not hasattr(self, "_player"):
            from sound_player import Player
            self._player = Player(self)
        self._player.play(p)

    def _blood_lib(self):
        """the game's blood effects + sprites from the fighter's pack (blood_fx.Library), loaded once"""
        path = getattr(self.f, "path", None) if getattr(self, "f", None) else None
        if getattr(self, "_blib_path", None) != path:
            self._blib_path, self._blib = path, None
            try:
                import blood_fx
                self._blib = blood_fx.Library(open(path, "rb").read()) if path else None
            except Exception as e:
                self._status("blood effects not shown: %s" % e)
        return self._blib

    def _fx_refresh(self):
        """the effects in the table on the preview: ticks on the slider, and on a two-person clip the opponent's
        severed limbs moving the way the game moves them (fx_preview.py)"""
        if getattr(self, "_fx_quiet", False):
            return
        v = self.viewer
        v.fx = None
        self.slider.marks = ()
        spec = self._fx_spec()
        if spec and v.anim is not None:
            try:
                import custom_fatality as CF
                import fx_preview
                floor_at = None
                if v.partner and "floor:" in spec:
                    key = id(v.partner[0])
                    if getattr(self, "_floor_key", None) != key:
                        self._floor_key = key
                        self._floor_at = fx_preview.floor_hit(v.model.body, mkd_anim.pose, v.partner[0], v.bones)
                    floor_at = self._floor_at
                cslots = {}
                fps = self._view_fps()
                ev = CF.gore_events(spec, floor_at, cslots, fps) if (floor_at is not None or "floor:" not in spec) else \
                    CF.gore_events(";".join(x for x in spec.split(";") if not x.startswith("floor:")), None, cslots, fps)
                ev = [(min(fr, v.anim.frames - 1), t, w) for fr, t, w in ev]
                self.slider.marks = [(fr, t) for fr, t, w in ev]
                self.slider.setToolTip("\n".join("frame %d: %s" % (fr, t) for fr, t, w in ev))
                if v.partner and v.model:
                    side = 1.0 if math.sin(math.radians(v.yaw)) >= 0 else -1.0
                    v.fx = fx_preview.FxSim(v.model.body, mkd_anim.pose, v.anim, v.partner[0], v.partner[1],
                                            [(fr, w) for fr, t, w in ev], v.bones, side, self._blood_lib(),
                                            cslots, self._limb_anim)
                    if getattr(self, "_ploader_f", None) is not self.f:     # prop / weapon / gore models
                        import fat_prop_models
                        self._ploader_f, v.prop_loader = self.f, fat_prop_models.Loader(self.game, self.f)
            except BaseException as e:       # a bad row: no effects shown, never a broken preview
                self._status("effects not shown: %s" % e)
        self.slider.update()
        v._update_pose()
        v.update()

    def _fx_spec(self):
        import fatality_fx as FXT
        rows = []
        for r in range(self.fx_table.rowCount()):
            w, e, d = (self.fx_table.cellWidget(r, c) for c in range(3))
            rows.append(FXT.row_spec(str(w.value()), e.currentData(), d.currentData()))
        return ";".join(rows) or None

    def _fatality(self):
        dirs = [d.strip().lower() for d in self.inputs.text().replace(" ", ",").split(",") if d.strip()]
        if not dirs or any(d not in DIRS for d in dirs):
            QtWidgets.QMessageBox.warning(self, "Input", "Use forward, back, up and down only, separated by commas.")
            return
        src, clip, skin, opp = self._clip_args()
        slot = self.slot.currentData() or 1
        gore = self._fx_spec()
        if gore and "floor:" in gore and not opp:
            QtWidgets.QMessageBox.warning(self, "Effects",
                                          "'Floor hit' needs a two-person clip (pick the opponent's skin). "
                                          "Give a clip frame instead for a one-person clip.")
            return
        name = "".join(c for c in clip.lower() if c.isalnum())[:12] or None
        self._run("Fatality", lambda log: MT.set_fatality(
            self.game, self.f.mod, slot, src, clip, skin, opp, self.button.currentText(), ",".join(dirs),
            self.music.text().strip() or None, name, gore, camera_anim=self._cam_spec(), log=log),
            "Fatality %d is %s now" % (slot, clip))

    def _save_fat(self):
        """remake the selected installed fatality from its own clip with the effects / input / music shown"""
        r = self.have.currentRow()
        if 0 <= r < len(self.have_items) and self.have_items[r][0] == "special":
            return self._save_special(self.have_items[r][1])
        if not (0 <= r < len(self.have_items)) or self.have_items[r][0] != "fatality":
            return
        slot = self.have_items[r][1]
        e = getattr(self, "have_fat", {}).get(slot, {})
        import custom_fatality as CF
        src = CF.find_source(self.game, self.f.mod, e.get("anim"), e.get("anim_kept"))
        if not src:
            src = e.get("anim")
            QtWidgets.QMessageBox.warning(self, "Fatality", "The animation file this fatality was made from is "
                                          "gone:\n%s\n\nPick it again under 1. and use Make it the fatality." % src)
            return
        dirs = [d.strip().lower() for d in self.inputs.text().replace(" ", ",").split(",") if d.strip()]
        if not dirs or any(d not in DIRS for d in dirs):
            QtWidgets.QMessageBox.warning(self, "Input", "Use forward, back, up and down only, separated by commas.")
            return
        gore = self._fx_spec()
        self._run("Fatality", lambda log: MT.set_fatality(
            self.game, self.f.mod, slot, src, e.get("clip") or "0", e.get("skin") or "0", e.get("paired"),
            self.button.currentText(), ",".join(dirs), self.music.text().strip() or None, e.get("name"), gore,
            camera_anim=self._cam_spec(), log=log), "Fatality %d saved" % slot)

    def _remove(self):
        r = self.have.currentRow()
        if not (0 <= r < len(self.have_items)):
            return
        kind, key, _ = self.have_items[r]
        if QtWidgets.QMessageBox.question(self, "Take it off", "Take off %s?" % self.have.item(r).text()) \
                != QtWidgets.QMessageBox.Yes:
            return
        if kind == "anim":
            self._run("Animation", lambda log: MT.remove_anim(self.game, self.f.mod, key[0], key[1], log=log),
                      "Own animation %d removed" % key[0])
        elif kind == "victory":
            self._run("Victory", lambda log: MT.remove_victory(self.game, self.f.mod, log=log),
                      "The victory pose is the old one again")
        elif kind == "grab":
            self._run("Grab", lambda log: MT.remove_grab(self.game, self.f.mod, log=log), "The grab is the old one again")
        elif kind == "special":
            self._run("Special move", lambda log: MT.remove_special(self.game, self.f.mod, key, log=log),
                      "%s taken off" % key)
        else:
            self._run("Fatality", lambda log: MT.remove_fatality(self.game, self.f.mod, key, log=log),
                      "Fatality %d is back to what it was" % key)
