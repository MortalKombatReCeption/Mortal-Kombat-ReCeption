"""Ctrl+Z / Ctrl+Y for the arena editor.

Every 0.4 s (not while a mouse button is held, so a drag is one step) the editor's state is compared with the last
one kept; a difference becomes a new step. A state holds the unsaved model edits (move / turn / size / remove),
the layout (walls, floors, trap zones, start points), the project's settings (project.json: pick-up weapons, sky,
lighting, music...) and which version of scene.glb they belong to. Each time scene.glb changes on disk (Save, a
death trap added, motion...) a copy of it is kept in a temporary folder, so undo can go back past a save. At most
STEPS steps and FILES copies of scene.glb are kept; the folder is removed when the editor closes.
"""
import atexit
import copy
import json
import os
import shutil
import tempfile

import arena_scene

STEPS = 200
FILES = 16


def _plain(x):
    if hasattr(x, "tolist"):
        return x.tolist()
    if isinstance(x, (set, tuple)):
        return list(x)
    return float(x)


class History:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="mkd_arena_undo_")
        atexit.register(shutil.rmtree, self.dir, True)
        self.pid = None
        self.steps, self.pos = [], -1
        self.fver, self.stat, self.next_ver = 0, None, 0

    # ------------------------------------------------------------- files
    def _file(self, v):
        return os.path.join(self.dir, "%d.glb" % v)

    @staticmethod
    def _stat(path):
        try:
            st = os.stat(path)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def _keep_file(self, scene):
        v = self.next_ver
        self.next_ver += 1
        if os.path.exists(scene):
            shutil.copyfile(scene, self._file(v))
        self.fver, self.stat = v, self._stat(scene)
        old = sorted(int(f[:-4]) for f in os.listdir(self.dir) if f.endswith(".glb"))
        for x in old[:-FILES]:
            os.remove(self._file(x))
        gone = set(old[:-FILES])
        if gone:                         # steps whose scene.glb copy is gone can't be restored
            keep = [s for s in self.steps if s["fver"] not in gone]
            self.pos -= len(self.steps) - len(keep)
            self.steps = keep
            self.pos = max(-1, min(self.pos, len(self.steps) - 1))

    def loaded(self, pr):
        """after the window (re)loaded a project from disk"""
        if pr is None:
            self.pid, self.steps, self.pos = None, [], -1
            return
        if pr.id != self.pid:
            for f in os.listdir(self.dir):
                os.remove(os.path.join(self.dir, f))
            self.pid, self.steps, self.pos, self.next_ver = pr.id, [], -1, 0
            self._keep_file(pr.scene)
        elif self._stat(pr.scene) != self.stat:
            self._keep_file(pr.scene)

    # ------------------------------------------------------------- states
    def state(self, pr, sd, dirty):
        edits = {}
        if sd:
            for k, e in sd.edits.items():
                if not e.identity() or e.removed is not None:
                    edits[k] = [list(map(float, e.t)), float(e.turn), float(e.size), e.removed]
        st = {"fver": self.fver, "edits": edits,
              "vols": [[v.id, [[list(map(float, p)) for p in q] for q in v.quads], v.order] for v in sd.volumes]
              if sd else [],
              "traps": [[t.kind, [float(t.x0), float(t.z0), float(t.x1), float(t.z1), float(t.y0), float(t.y1)],
                         t.damage, t.name, t.part] for t in sd.traps] if sd else [],
              "spawns": {str(k): list(map(float, v)) for k, v in sd.spawns.items()} if sd else {},
              "data": json.loads(json.dumps(pr.data, default=_plain))}
        st["sig"] = json.dumps({k: v for k, v in st.items()}, sort_keys=True, default=_plain)
        st["dirty"] = dirty
        return st

    def record(self, st):
        """-> True if st is a new step"""
        if self.pos >= 0 and self.steps[self.pos]["sig"] == st["sig"]:
            self.steps[self.pos]["dirty"] = st["dirty"]
            return False
        del self.steps[self.pos + 1:]
        self.steps.append(st)
        if len(self.steps) > STEPS:
            del self.steps[0]
        self.pos = len(self.steps) - 1
        return True

    def can_undo(self):
        return self.pos > 0

    def can_redo(self):
        return self.pos < len(self.steps) - 1

    def go(self, delta):
        """the state to restore (undo = -1, redo = +1) or None"""
        p = self.pos + delta
        if not (0 <= p < len(self.steps)):
            return None
        self.pos = p
        return self.steps[p]

    # ------------------------------------------------------------- restore
    def restore_files(self, pr, st):
        """put scene.glb and project.json back as they were in st -> True if the scene must be reloaded"""
        reload = False
        if st["fver"] != self.fver:
            shutil.copyfile(self._file(st["fver"]), pr.scene)
            reload = True
        if json.dumps(pr.data, sort_keys=True, default=_plain) != json.dumps(st["data"], sort_keys=True):
            pr.data.clear()
            pr.data.update(copy.deepcopy(st["data"]))
            pr.save()
            reload = True
        return reload

    def after_reload(self, pr, st):
        self.fver, self.stat = st["fver"], self._stat(pr.scene)

    @staticmethod
    def apply_scene(sd, st):
        """the unsaved model edits and the layout of st into a freshly loaded / current SceneData"""
        sd.edits = {}
        for k, (t, turn, size, removed) in st["edits"].items():
            if k in sd.groups:
                e = arena_scene.Edit()
                e.t, e.turn, e.size, e.removed = list(t), turn, size, removed
                sd.edits[k] = e
        sd._group = None
        sd.selection = [k for k in sd.selection if k in sd.groups]
        sd.volumes = [arena_scene.Volume(vid, quads, order) for vid, quads, order in st["vols"]]
        sd.traps = [arena_scene.Trap(kind, box, dmg, name, part) for kind, box, dmg, name, part in st["traps"]]
        sd.spawns = {int(k): tuple(v) for k, v in st["spawns"].items()}
