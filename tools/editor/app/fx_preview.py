"""Fatality effects in the editor's preview: the opponent's severed limbs move the way the game moves them.

Game behaviour copied (src/recomp/roster.inc.c rs_gore, docs/EDITOR.md "Fatality effects"):
  * a piece is a body segment (fatality_fx.LIMB_ROOT) with every bone below it that is still on the body;
  * motion process FUN_0015C780, one step per game tick (= one animation frame): in the air the sideways speed is
    multiplied by the drag; the object adds its gravity (+0x30) to vy every tick; at the floor the code bounces
    (vy = -vy * 0.3 * bounces left), but in game (MKD_DBG_GORE log of a head: floor at tick 55, at rest by 60)
    the piece stops where it touches, so the preview stops it there;
  * limb flies off (op 0xF5 0): speed `up` and `out` m per tick, 45 degrees between "away from the fighter" and the
    camera's side, gravity -0.003, 2 bounces * 0.3, drag 0.985, floor + 0.01;
  * body bursts (native 1457, FUN_0015D670): every segment with its own speed (victim's frame, below), gravity
    -0.006, 3 bounces * 0.3, no drag, the hands / forearms / upper arms spinning 0.1 rad per tick about their x;
    the head straight up 0.1, floor + 0.1, no bounce;
  * limb into the fighter's hand (native 1420): the piece's root takes the hand bone's turn and place (+ offset).
Matrices are row-vector 4x4 (p' = p @ M), the same as mkd_anim.pose / viewer.Model.skin.
"""
import math

import numpy as np

import fatality_fx as FX

TICK_MAX = 2000
# body burst: limb -> (speed in the victim's frame (x = its left, y up, z forward), spins)
BURST = [(4, (0.05, 0.07, 0.02), True), (5, (0.05, 0.07, 0.02), True), (6, (0.0, 0.05, 0.02), True),
         (1, (-0.01, 0.1, 0.01), True), (2, (-0.095, 0.012, -0.03), True), (3, (0.0, 0.05, -0.03), True),
         (10, (0.05, -0.02, 0.0), False), (11, (0.035, 0.02, 0.0), False), (12, (0.065, -0.02, 0.02), False),
         (7, (-0.05, 0.08, -0.04), False), (8, (-0.08, 0.1, 0.0), False), (9, (-0.03, 0.03, 0.05), False)]


def m4(R, P):
    m = np.eye(4, dtype=np.float64)
    m[:3, :3] = np.array(R, np.float64).reshape(3, 3)
    m[3, :3] = P
    return m


def rx(a):
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4)
    m[1, 1], m[1, 2], m[2, 1], m[2, 2] = c, s, -s, c
    return m


def flip(place):
    """victim-local -> fighter space (the viewer draws the opponent `place` m ahead, turned 180 degrees)"""
    m = np.diag([-1.0, 1.0, -1.0, 1.0])
    m[3, 2] = place
    return m


class Piece:
    def __init__(self, frames, root, W):
        self.frames = frames                 # body frame indices that move with the piece
        self.root = root
        Wr = W[root]
        self.rel = {i: W[i] @ np.linalg.inv(Wr) for i in frames}   # bone = rel @ root
        self.R0 = Wr.copy()
        self.R0[3, :3] = 0

    def flight(self, p0, v, grav, drag, bounces, bounce, floor, spin):
        """root world matrix per tick from the cut on (list); the game's motion process, step by step"""
        out = []
        p, v = np.array(p0, float), np.array(v, float)
        moving, ang = True, 0.0
        for t in range(TICK_MAX):
            m = (rx(ang) @ self.R0) if spin else self.R0.copy()
            m[3, :3] = p
            out.append(m)
            if not moving:
                break
            if p[1] > floor:
                v[0] *= drag
                v[2] *= drag
            else:                            # the game's log of a head (MKD_DBG_GORE): it comes to rest within a
                p[1] = floor                 # few ticks of touching the floor, the bounce never shows
                moving = False
                continue
            p += v
            v[1] += grav
            ang += spin
        return out


class FxSim:
    """effects = [(frame, words after op 0xF5)] (custom_fatality.gore_events' 3rd item), the opponent's Anim,
    the fighter's Anim, the body (mkd_geo Body) both share, its pose function, the place distance."""

    def __init__(self, body, pose, fighter_anim, victim_anim, place, effects, bones=None, cam_side=1.0, blood=None,
                 clip_slots=None, limb_anim=None):
        """clip_slots = custom_fatality.gore_events' clips dict (key -> section slot) for the prop / limb clips;
        limb_anim(clip, skin) -> the whole-body Anim a cut limb follows (custom_fatality.limb_whole)"""
        self.body, self.pose, self.fa, self.va, self.place, self.bones = body, pose, fighter_anim, victim_anim, place, bones
        self.clip_of = {v: k for k, v in (clip_slots or {}).items()}
        self.limb_anim = limb_anim
        self._maps = {}
        fr = body.frames
        self.kids = {i: [] for i in range(len(fr))}
        for i, f in enumerate(fr):
            if f.parent >= 0:
                self.kids[f.parent].append(i)
        self.by_id = {}
        for i, f in enumerate(fr):
            if f.hid is not None:
                self.by_id.setdefault(f.hid & 0xFFFF, i)
        self.ginv = np.linalg.inv(flip(place))
        self.events = []                     # (frame, piece, per-tick root matrices | ("hand", bone, offset))
        taken = set()
        for frame, w in sorted(effects, key=lambda e: e[0]):
            op = w[0]
            if op == 0:
                self._cut(frame, w[1], taken, "fly", cam_side, w)
            elif op == 2:
                for limb, vel, spin in BURST:
                    self._cut(frame, limb, taken, "burst", cam_side, (vel, spin))
                self._cut(frame, 0, taken, "burst_head", cam_side, None)
            elif op == 3:
                self._cut(frame, w[1], taken, "hand", cam_side, w)
            elif op == 26:
                self._cut(frame, w[1], taken, "clip", cam_side, w)
        self.prop_ev = sorted([(fr, list(w)) for fr, w in effects if 13 <= w[0] <= 25], key=lambda e: e[0])
        self._pcache = {}
        self.blood = None
        if blood is not None:
            try:
                self._blood(blood, effects)
            except Exception:
                import traceback
                traceback.print_exc()
                self.blood = None

    def _vpose(self, f):
        return [m4(R, P) for R, P in self.pose(self.body, self.va, min(int(f), self.va.frames - 1), self.bones)]

    def _fpose(self, f):
        return [m4(R, P) for R, P in self.pose(self.body, self.fa, min(int(f), self.fa.frames - 1), self.bones)]

    def _cut(self, frame, limb, taken, kind, cam_side, arg):
        if not (0 <= limb < len(FX.LIMB_ROOT)):
            return
        root = self.by_id.get(FX.LIMB_ROOT[limb])
        if root is None or root in taken:
            return
        frames, stack = [], [root]
        while stack:
            i = stack.pop()
            if i in taken:
                continue
            frames.append(i)
            stack += self.kids[i]
        taken.update(frames)
        W = self._vpose(frame)
        pc = Piece(frames, root, W)
        pc.kind = kind
        p0 = W[root][3, :3]
        if kind == "fly":
            up, out = _f(arg[2]), _f(arg[3])
            d = np.array([cam_side, 0.0, -1.0]) * 0.707        # 45 deg: away from the fighter (-z) + camera side
            path = pc.flight(p0, (d[0] * out, up, d[2] * out), -0.003, 0.985, 2, 0.3, 0.01,
                             -0.003 if limb == 0 else 0.0)        # rs_gore passes spin -0.003 for a head
        elif kind == "burst":
            vel, spin = arg
            path = pc.flight(p0, vel, -0.006, 1.0, 3, 0.3, 0.01, 0.1 if spin else 0.0)
        elif kind == "burst_head":
            path = pc.flight(p0, (0.0, 0.1, 0.0), -0.006, 1.0, 2, 0.0001, 0.1, 0.0)
        elif kind == "clip":
            key = self.clip_of.get(int(arg[2]))
            path = ("clip", key, int(arg[3]), _f(arg[4]), int(arg[2]))
        else:
            path = ("hand", arg[2], (_f(arg[3]), _f(arg[4]), _f(arg[5])))
        self.events.append((frame, pc, path))

    # ------------------------------------------------------------------ blood (blood_fx.py), as rs_gore starts it
    def _world(self, t):
        """the opponent's frame matrices at tick t in the fighter's space (pieces moved), cached"""
        c = self.__dict__.setdefault("_wc", {})
        if t not in c:
            if len(c) > 64:
                c.clear()
            w = self.apply(t, self.pose(self.body, self.va, min(int(t), self.va.frames - 1), self.bones))
            F = flip(self.place)
            c[t] = [m4(R, P) @ F for R, P in w]
        return c[t]

    def _bone(self, slot):
        i = self.by_id.get(slot if slot >= 0x1000 else 0x1000 | slot)
        return (lambda t: self._world(t)[i]) if i is not None else None

    def _blood(self, lib, effects):
        import blood_fx as BF
        starts = []

        def spray(fr, bits, anchor):
            for b, name in BF.SPRAY_BITS:
                if bits & b and anchor:
                    starts.append((fr, name, anchor, 0.0))
        for frame, w in effects:
            op = w[0]
            if op == 4:
                names = ["bdexfs", "bdexsw", "bdgp", "bdgpck", "bdsp_4x4", "bdsp_4x4lg", "meatchunk",
                         "meatchunk_explode", "flesh_explode", "gusher0", "bleedfall", "bltrlg", "blsplat", "blsmash"]
                if 0 <= w[1] < len(names) and self._bone(w[2]):
                    starts.append((frame, names[w[1]], self._bone(w[2]), 0.0))
            elif op == 5:
                spray(frame, w[1], self._bone(w[2]))
            elif op == 6 and self._bone(w[1]):
                starts.append((frame, "blpuddle", self._bone(w[1]), 0.0))
            elif op == 1:
                m = np.eye(4)
                m[3, :3] = (_f(w[1]), 0.0, _f(w[2]))
                starts.append((frame, "blpuddle2", (lambda t, m=m: m), 0.0))
        for frame, pc, path in self.events:         # the cuts: neck spray + pump, landing puddle, burst gore
            head = pc.root == self.by_id.get(0x1010)
            neck = self._bone(0x0D if head else 9)
            root = (lambda t, r=pc.root: self._world(t)[r])
            if not isinstance(path, tuple) and len(path) and getattr(pc, "kind", "") == "burst":
                spray(frame, 0x18 | 2, root)
                continue
            spray(frame, 7 | 0x18, neck)
            pump = 120
            for k in range(9, pump + 1, 9):
                spray(frame + k, 0x18 if k < 60 else 0x10, neck)
            if not isinstance(path, tuple):
                land = frame + len(path) - 1
                m = path[-1] @ flip(self.place)
                fixed = (lambda t, m=m: m)
                starts.append((land, "blpuddle2", fixed, 0.0))
                spray(land, 1, fixed)
        for frame, w in effects:
            if w[0] == 2 and self._bone(0x0D):
                starts.append((frame, "meatchunk", self._bone(0x0D), 0.0))
        self.blood = BF.Timeline(lib, starts)

    # ------------------------------------------------------------------ props (src/recomp/fatprops.inc.c)
    def _bonem(self, who, slot, t):
        """bone matrix (fighter space) of the fighter (who 0) or the opponent (1) at tick t"""
        i = self.by_id.get(slot if slot >= 0x1000 else 0x1000 | slot)
        if i is None:
            return None
        return self._world(t)[i] if who else self._fpose(t)[i]

    def _limb_anim(self, key):
        """whole-body Anim of a limb clip (cached; None when it can't be made)"""
        c = self.__dict__.setdefault("_lanim", {})
        if key not in c:
            c[key] = None
            if key and self.limb_anim:
                try:
                    c[key] = self.limb_anim(key[2], key[3])
                except BaseException as e:
                    print("fatality preview: limb clip %s not shown (%s)" % (key[2], e))
        return c[key]

    def record(self, slot):
        """the installed fatality's record in a section slot (model_tools.built_anims), or None"""
        return getattr(self.fa, "fat_records", {}).get(int(slot))

    def mapping(self, start, slot=None):
        """custom_fatality.scene_map of the previewed clip (free prop clips), cached per start frame; a clip played
        at a fighter's feet (propanim me / them) maps the prop's own file space there instead (the opponent stands
        `place` m ahead)"""
        key = self.clip_of.get(int(slot)) if slot is not None else None
        if key and key[0] != "limb" and len(key) > 4:
            import custom_fatality as CF
            P, R, s = CF.anchor_map(key[4])
            o = np.array([0.0, 0.0, float(self.place or 0.0)]) if key[4][0] == "them" else np.zeros(3)
            return (lambda p, k=0: P(p, k) + o), R, s
        if start not in self._maps:
            sk = getattr(self.fa, "cf_skel", None)
            try:
                import custom_fatality as CF
                self._maps[start] = CF.scene_map(sk, start) if sk is not None and getattr(sk, "fitmap", None) else None
            except BaseException:
                self._maps[start] = None
        return self._maps[start]

    def _clip(self, key, f):
        """the clip a prop plays at frame f: (start, clip, held, loop, speed) or None"""
        clip = None
        for fr, w in self.prop_ev:
            if fr > f:
                break
            if self._key(w) != key:
                continue
            op = w[0]
            if op == 25:
                ck = self.clip_of.get(int(w[2]))
                if ck and ck[0] != "limb":
                    clip = (fr, ck[1], bool(w[3] & 1), bool(w[3] & 2), _f(w[4]), int(w[2]), _f(w[5]))
            elif op in (20, 21) or (clip and not clip[2] and op in (22, 23, 24)):
                clip = None
        return clip

    def _key(self, w):
        op = w[0]
        if op == 25:
            return ("prop", int(w[1]) & 7)
        if op <= 16:
            return ("gore", int(w[1]))
        if op <= 19:
            return ("weapon", int(w[1]) & 1)
        return ("prop", int(w[1]) & 7)

    def _rest(self, M0, v, t, grav=-0.004, bounces=2):
        """a thrown / dropped thing after t ticks: the pool updater's free mode (velocity, gravity, bounce * 0.3
        at the floor, then still)"""
        p, v = M0[3, :3].copy(), np.array(v, float)
        for _ in range(int(t)):
            v[1] += grav
            p = p + v
            if p[1] <= 0.03:
                p[1] = 0.03
                if bounces <= 0:
                    break
                bounces -= 1
                v[1] = -0.3 * v[1]
                v[0] *= 0.5
                v[2] *= 0.5
        m = M0.copy()
        m[3, :3] = p
        return m

    def _state(self, key, f):
        """(matrix or None) of a prop at frame f, walking its effect rows like the game runs them"""
        ck = (key, int(f))
        if ck in self._pcache:
            return self._pcache[ck]
        st, vis = None, True
        for fr, w in self.prop_ev:
            if fr > f:
                break
            if self._key(w) != key:
                continue
            op = w[0]
            if op in (13, 20):                       # held on a bone (+ offset, own props also a turn)
                o = np.eye(4)
                if op == 20 and len(w) >= 11:
                    a = [_f(x) for x in w[7:10]]
                    for ax, ang in enumerate(a):
                        c, sn = math.cos(ang), math.sin(ang)
                        r = np.eye(4)
                        i, j = [(1, 2), (2, 0), (0, 1)][ax]
                        r[i, i], r[i, j], r[j, i], r[j, j] = c, sn, -sn, c
                        o = o @ r
                o[3, :3] = [_f(x) for x in w[4:7]]
                st = ("hold", int(w[2]), int(w[3]), o)
            elif op == 25:
                if not (w[3] & 1):                     # free clip: posed in the fighter's space
                    st = ("ident",)
                elif st is None:
                    st = None
            elif op == 17:
                st = ("hold", 0, 0x18 if w[1] else 0x19, np.eye(4))
            elif op == 18:
                vis = not w[2]
            elif op in (14, 21):
                st = None
            elif st is not None and op in (16, 19, 23):      # sticks in the opponent's bone where it is
                M = self._mat(st, fr)
                B = self._bonem(1, int(w[2]), fr)
                if M is not None and B is not None:
                    l = (M[3, :3] - B[3, :3]) @ np.linalg.inv(B[:3, :3])
                    o = np.eye(4)
                    o[3, :3] = l
                    st = ("hold", 1, int(w[2]), o)
            elif st is not None and op in (15, 24):          # thrown (gore) / falls (own prop)
                M = self._mat(st, fr)
                if M is not None:
                    v = (0.0, _f(w[2]), _f(w[3])) if op == 15 else (0.0, 0.0, 0.0)
                    st = ("free", M, v, fr)
            elif st is not None and op == 22:                 # flies at the opponent's bone, then sticks
                M = self._mat(st, fr)
                if M is not None:
                    st = self._homing(M, fr, _f(w[2]), int(w[3]))
        m = self._mat(st, f) if (st is not None and vis) else None
        if len(self._pcache) > 512:
            self._pcache.clear()
        self._pcache[ck] = m
        return m

    def _homing(self, M0, fr, speed, bone):
        speed = speed if speed > 0.005 else 0.2
        p, path = M0[3, :3].copy(), []
        for t in range(fr, fr + 240):
            B = self._bonem(1, bone, t)
            if B is None:
                return ("free", M0, (0, 0, 0), fr)
            d = B[3, :3] - p
            n = float(np.linalg.norm(d))
            if n <= speed:
                o = np.eye(4)
                o[3, :3] = (B[3, :3] - B[3, :3]) @ np.linalg.inv(B[:3, :3])
                return ("fly", M0, path, t, ("hold", 1, bone, o))
            p = p + d / n * speed
            path.append(p.copy())
        return ("free", M0, (0, 0, 0), fr)

    def _mat(self, st, f):
        kind = st[0]
        if kind == "ident":
            return np.eye(4)
        if kind == "hold":
            B = self._bonem(st[1], st[2], f)
            return None if B is None else st[3] @ B
        if kind == "free":
            return self._rest(st[1], st[2], f - st[3])
        if kind == "fly":
            M0, path, hit, after = st[1:]
            if f >= hit:
                return self._mat(after, f)
            m = M0.copy()
            k = int(f) - (hit - len(path))
            if path:
                m[3, :3] = path[max(0, min(k, len(path) - 1))]
            return m
        return None

    def props(self, f):
        """[(model key, 4x4 matrix in the fighter's space)] of the props shown at frame f"""
        keys = []
        for fr, w in self.prop_ev:
            k = self._key(w)
            if k not in keys:
                keys.append(k)
        out = []
        for k in keys:
            m = self._state(k, int(f))
            if m is None:
                continue
            c = self._clip(k, int(f)) if k[0] == "prop" else None
            if c:                # ("propclip", prop, clip, frame of the clip, held, loop, start, slot, scale)
                start, clip, held, loop, speed, slot, scale = c
                out.append((("propclip", k[1], clip, (int(f) - start) * speed, held, loop, start, slot, scale), m))
            else:
                out.append((k, m))
        return out

    def particles(self, f):
        """running blood effects at frame f (blood_fx.Instance list)"""
        return self.blood.at(int(f)) if self.blood else []

    def cut(self, f):
        """{body frame index: piece number (1..)} of what is severed at frame f, for Model.skin"""
        out = {}
        for n, (frame, pc, path) in enumerate(self.events):
            if f >= frame:
                out.update((i, n + 1) for i in pc.frames)
        return out

    def apply(self, f, world):
        """the opponent's frame matrices at frame f (list of (R, P)) with the pieces moved"""
        if not self.events or f < self.events[0][0]:
            return world
        W = [m4(R, P) for R, P in world]
        fw = None
        for frame, pc, path in self.events:
            if f < frame:
                continue
            if isinstance(path, tuple) and path[0] == "clip":
                key, flags, speed, slot = path[1:]
                an = self._limb_anim(key)
                rec = None if an is not None else self.record(slot)
                if an is None and rec is None:
                    continue
                if an is None:
                    an = self.__dict__.setdefault("_ranim", {}).setdefault(slot, __import__("mkd_anim").Anim(rec))
                k = (f - frame) * speed
                n = max(1, an.frames - 1)
                k = int((k % n) if flags & 2 else min(k, n))
                cw = [m4(R, P) for R, P in self.pose(self.body, an, k, self.bones)]
                if rec is not None:              # the built limb clip: its root bone has its own place and turn
                    rb = (self.body.frames[pc.root].hid or 0) & 0xFFFF
                    rb = rb - 0x1000 if 0x1000 <= rb < 0x1100 else None
                    q, p = (an.rotation(rb, k), an.position(rb, k)) if rb is not None else (None, None)
                    if q is None or p is None:
                        continue
                    import mkd_anim
                    nr = np.eye(4)
                    nr[:3, :3] = np.array(mkd_anim.quat_rows(q)).reshape(3, 3)
                    nr[3, :3] = p
                    inv = np.linalg.inv(cw[pc.root])
                    cw = {i: (cw[i] @ inv) @ nr for i in pc.frames}
                for i in pc.frames:
                    W[i] = cw[i]
                continue
            if isinstance(path, tuple):
                if fw is None:
                    fw = self._fpose(f)
                b = int(path[1])
                hb = self.by_id.get(b if b >= 0x1000 else 0x1000 | b)     # a game bone slot: 25 = 0x1019
                if hb is None:
                    continue
                root = fw[hb] @ self.ginv                      # the hand, in the opponent's space
                root[3, :3] = np.array(path[2]) @ root[:3, :3] + root[3, :3]
            else:
                root = path[min(f - frame, len(path) - 1)]
            for i in pc.frames:
                W[i] = pc.rel[i] @ root
        return [(tuple(m[:3, :3].reshape(-1)), tuple(m[3, :3])) for m in W]


def _f(w):
    import struct
    return struct.unpack("<f", struct.pack("<I", int(w) & 0xFFFFFFFF))[0] if isinstance(w, int) else float(w)


def floor_hit(body, pose, anim, bones=None, lead=3):
    """first frame (minus lead) where the opponent's head goes below 0.35 x its standing height after being above
    0.6 x; the editor's 'Floor hit' (custom_fatality.floor_frame does the same on the source clip)"""
    hid = None
    for i, fr in enumerate(body.frames):
        if fr.hid is not None and fr.hid & 0xFFFF == 0x1010:
            hid = i
    if hid is None:
        return None
    hs = [pose(body, anim, f, bones)[hid][1][1] for f in range(anim.frames)]
    h0, up = max(hs[0], 0.5), False
    for f, h in enumerate(hs):
        if h > 0.6 * h0:
            up = True
        elif up and h < 0.35 * h0:
            return max(0, f - lead)
    return None
