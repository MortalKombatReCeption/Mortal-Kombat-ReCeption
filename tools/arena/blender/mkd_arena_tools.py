"""Blender side of the MKD Arena Editor. The conversion is done by the editor's command line tools
(tools/arena/arena_gltf.py, arena_build.py) run with a normal Python 3 + Pillow, so the add-on works with any
Blender build on Windows and Linux. Set the tools folder and Python in the add-on preferences (the arena editor
fills them in when it installs the add-on).

Workflow
  Import arena (.ssf) / Import model (.obj)   parts become objects with the game data in the custom property
                                               "mkd"; collision in the collection "Collision" (COL_<id>_n)
  Collision      Add ring wall (around the 3D cursor), Add floor area, Mark selected as collision (wall id 0x1F,
                 floor 1, lower floor 2, or a special id the arena's script handles)
  Traps          Add trap zone: a box TRAP_<kind>_n (edge = fall off, hazard = hurts while inside,
                 wall = breakable wall), settings in its "mkd" property; the arena editor turns them into traps
  Start points   Add start points SPAWN_P1 / SPAWN_P2
  Part flags     scroll u/v per tick, no depth write, turn to camera, drawing layer, hidden (new arenas)
  Export to game (.ssf)  rebuilds the pack: unchanged parts are kept byte for byte
"""
bl_info = {
    "name": "MK Deception arena tools",
    "author": "mkdecomp",
    "version": (0, 1, 0),
    "blender": (4, 0, 0),
    "location": "3D View > Sidebar (N) > MKD Arena",
    "description": "Import an arena from the game, mark collision, trap zones and part flags, export back to the game",
    "category": "Import-Export",
}

import math
import os
import subprocess
import sys
import tempfile

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

SOURCE_PROP = "mkd_arena_source"
COL_NAME = "Collision"
TRAP_KINDS = [("edge", "Fall-off edge", "A fighter knocked into it falls off the arena (round over)"),
              ("hazard", "Hazard zone", "Hurts a fighter standing inside (spikes, acid, fire)"),
              ("wall", "Breakable wall", "Breaks when a fighter is thrown into it hard; the fight goes on behind")]


def _prefs(context):
    return context.preferences.addons[__name__].preferences


def _tools(context):
    p = _prefs(context)
    d = bpy.path.abspath(p.tools_dir) if p.tools_dir else os.path.join(os.path.dirname(__file__), "..", "..")
    return os.path.normpath(d)


def _run(context, op, script, *args):
    """run tools/<script> with the configured Python; report its output"""
    py = _prefs(context).python or ("python" if sys.platform == "win32" else "python3")
    cmd = [py, os.path.join(_tools(context), script)] + [str(a) for a in args]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as e:
        op.report({"ERROR"}, "can't start %s: %s (set Python in the add-on preferences)" % (py, e))
        return False
    out = (r.stdout + r.stderr).strip().splitlines()
    for line in out:
        print("[mkd]", line)
    if r.returncode != 0:
        op.report({"ERROR"}, (out[-1] if out else "failed") + " (see the system console)")
        return False
    if out:
        op.report({"INFO"}, out[-1])
    return True


def _collection(name, hide=False):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    c.hide_render = hide
    return c


def _move_to(obj, coll):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)


def _import_glb(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    col = _collection(COL_NAME, hide=True)
    props = _collection("Props (loaded by script)")
    for o in new:
        if o.name.startswith("COL_"):
            _move_to(o, col)
            o.display_type = "WIRE"
        elif o.name.startswith("PROP_") or (o.parent and o.parent.name.startswith("PROP_")):
            _move_to(o, props)
    props.hide_viewport = True
    return new


def _next_name(prefix):
    n = 0
    while "%s%d" % (prefix, n) in bpy.data.objects:
        n += 1
    return "%s%d" % (prefix, n)


def _mesh_object(name, verts, faces, coll):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


class MKD_ArenaPrefs(bpy.types.AddonPreferences):
    bl_idname = __name__
    tools_dir: StringProperty(name="Editor tools folder", subtype="DIR_PATH",
                              description="Folder holding arena/, editor/, mkda/, ssf/, gc/ (default: next to this add-on)")
    python: StringProperty(name="Python 3", subtype="FILE_PATH",
                           description="Python 3 with Pillow used to run the tools (default: python3 / python)")

    def draw(self, context):
        self.layout.prop(self, "tools_dir")
        self.layout.prop(self, "python")


class MKD_OT_import_arena(bpy.types.Operator, ImportHelper):
    """Import an arena from a game .ssf file (stock or a mod's)"""
    bl_idname = "mkd_arena.import_arena"
    bl_label = "Import arena (.ssf)"
    filename_ext = ".ssf"
    filter_glob: StringProperty(default="*.ssf", options={"HIDDEN"})

    def execute(self, context):
        tmp = os.path.join(tempfile.mkdtemp(), "arena.glb")
        if not _run(context, self, "arena/arena_gltf.py", "export", self.filepath, tmp):
            return {"CANCELLED"}
        _import_glb(tmp)
        context.scene[SOURCE_PROP] = self.filepath
        return {"FINISHED"}


class MKD_OT_import_obj(bpy.types.Operator, ImportHelper):
    """Import any OBJ model as a new arena's parts (one part per material)"""
    bl_idname = "mkd_arena.import_obj"
    bl_label = "Import model for a new arena (.obj)"
    filename_ext = ".obj"
    filter_glob: StringProperty(default="*.obj", options={"HIDDEN"})

    def execute(self, context):
        tmp = os.path.join(tempfile.mkdtemp(), "model.glb")
        if not _run(context, self, "arena/arena_gltf.py", "obj", self.filepath, tmp):
            return {"CANCELLED"}
        _import_glb(tmp)
        return {"FINISHED"}


class MKD_OT_add_ring(bpy.types.Operator):
    """Add a ring wall (collision id 0x1F) around the 3D cursor: fighters can't walk out of it"""
    bl_idname = "mkd_arena.add_ring"
    bl_label = "Add ring wall"
    bl_options = {"REGISTER", "UNDO"}
    radius: FloatProperty(name="Radius", default=9.0, min=1.0)
    sides: IntProperty(name="Sides", default=24, min=3, max=128)
    bottom: FloatProperty(name="Bottom", default=-3.0)
    top: FloatProperty(name="Top", default=10.0)

    def execute(self, context):
        c = context.scene.cursor.location
        r = self.radius / math.cos(math.pi / self.sides)
        pts = [(c.x + r * math.cos(2 * math.pi * i / self.sides), c.y + r * math.sin(2 * math.pi * i / self.sides))
               for i in range(self.sides)]
        verts, faces = [], []
        for i, (x, y) in enumerate(pts):
            verts += [(x, y, self.bottom), (x, y, self.top)]
            j = (i + 1) % self.sides
            faces.append((2 * i, 2 * i + 1, 2 * j + 1, 2 * j))
        ob = _mesh_object(_next_name("COL_1F_"), verts, faces, _collection(COL_NAME, hide=True))
        ob["mkd"] = {"collision": 0x1F}
        ob.display_type = "WIRE"
        return {"FINISHED"}


class MKD_OT_add_floor(bpy.types.Operator):
    """Add a floor area (collision id 1, or 2 for a lower floor) at the 3D cursor"""
    bl_idname = "mkd_arena.add_floor"
    bl_label = "Add floor area"
    bl_options = {"REGISTER", "UNDO"}
    size: FloatProperty(name="Size", default=20.0, min=0.5)
    vid: IntProperty(name="Id", default=1, min=1, max=2)

    def execute(self, context):
        c = context.scene.cursor.location
        h = self.size / 2
        verts = [(c.x - h, c.y - h, c.z), (c.x + h, c.y - h, c.z), (c.x + h, c.y + h, c.z), (c.x - h, c.y + h, c.z)]
        ob = _mesh_object(_next_name("COL_%X_" % self.vid), verts, [(0, 1, 2, 3)], _collection(COL_NAME, hide=True))
        ob["mkd"] = {"collision": self.vid}
        ob.display_type = "WIRE"
        return {"FINISHED"}


class MKD_OT_mark_collision(bpy.types.Operator):
    """Turn the selected meshes into collision (they are no longer drawn in game)"""
    bl_idname = "mkd_arena.mark_collision"
    bl_label = "Mark selected as collision"
    bl_options = {"REGISTER", "UNDO"}
    vid: IntProperty(name="Id (31 = wall, 1 / 2 = floor)", default=0x1F, min=0)

    @classmethod
    def poll(cls, context):
        return any(o.type == "MESH" for o in context.selected_objects)

    def execute(self, context):
        col = _collection(COL_NAME, hide=True)
        for o in [o for o in context.selected_objects if o.type == "MESH"]:
            o.name = _next_name("COL_%X_" % self.vid)
            o["mkd"] = {"collision": self.vid}
            o.display_type = "WIRE"
            _move_to(o, col)
        return {"FINISHED"}


class MKD_OT_add_trap(bpy.types.Operator):
    """Add a trap zone at the 3D cursor"""
    bl_idname = "mkd_arena.add_trap"
    bl_label = "Add trap zone"
    bl_options = {"REGISTER", "UNDO"}
    kind: EnumProperty(name="Kind", items=TRAP_KINDS)
    size: FloatProperty(name="Size", default=2.0, min=0.1)
    damage: FloatProperty(name="Damage (hazard: per second)", default=0.1, min=0.0, max=1.0)

    def execute(self, context):
        c = context.scene.cursor.location
        h = self.size / 2
        verts = [(c.x + x * h, c.y + y * h, c.z + z * self.size) for z in (0, 1) for y in (-1, 1) for x in (-1, 1)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        ob = _mesh_object(_next_name("TRAP_%s_" % self.kind), verts, faces, _collection("Traps", hide=True))
        ob["mkd"] = {"trap": self.kind, "damage": self.damage}
        ob.display_type = "WIRE"
        return {"FINISHED"}


class MKD_OT_add_spawns(bpy.types.Operator):
    """Add the two fighters' start points (3 m either side of the 3D cursor)"""
    bl_idname = "mkd_arena.add_spawns"
    bl_label = "Add start points"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        c = context.scene.cursor.location
        coll = _collection("Start points", hide=True)
        for k, dx in ((1, -1.5), (2, 1.5)):
            name = "SPAWN_P%d" % k
            if name in bpy.data.objects:
                continue
            ob = bpy.data.objects.new(name, None)
            ob.empty_display_type = "SINGLE_ARROW"
            ob.location = (c.x + dx, c.y, c.z)
            ob["mkd"] = {"spawn": k}
            coll.objects.link(ob)
        return {"FINISHED"}


class MKD_OT_part_flags(bpy.types.Operator):
    """Set game flags on the selected parts"""
    bl_idname = "mkd_arena.part_flags"
    bl_label = "Set part flags"
    bl_options = {"REGISTER", "UNDO"}
    scroll_u: FloatProperty(name="Scroll u per tick", default=0.0, step=0.1, precision=4)
    scroll_v: FloatProperty(name="Scroll v per tick", default=0.0, step=0.1, precision=4)
    nozwrite: BoolProperty(name="No depth write (glows, light beams, glass)")
    billboard: BoolProperty(name="Turn to the camera (flat sprites)")
    layer: IntProperty(name="Drawing layer (-1 = by distance)", default=-1, min=-1, max=15)
    hidden: BoolProperty(name="Hidden at start (a script shows it)")

    @classmethod
    def poll(cls, context):
        return any(o.type == "MESH" and not o.name.startswith(("COL_", "TRAP_")) for o in context.selected_objects)

    def invoke(self, context, event):
        o = context.active_object
        e = dict(o.get("mkd", {})) if o and hasattr(o.get("mkd", {}), "keys") else {}
        sc = list(e.get("scroll", [0, 0]))
        self.scroll_u, self.scroll_v = float(sc[0]), float(sc[1])
        self.nozwrite, self.billboard = bool(e.get("nozwrite")), bool(e.get("billboard"))
        self.layer, self.hidden = int(e.get("layer", -1)), bool(e.get("hidden"))
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        for o in context.selected_objects:
            if o.type != "MESH" or o.name.startswith(("COL_", "TRAP_")):
                continue
            e = dict(o.get("mkd", {})) if hasattr(o.get("mkd", {}), "keys") else {}
            e.update({"scroll": [self.scroll_u, self.scroll_v, 0.0, 0.0], "nozwrite": self.nozwrite,
                      "billboard": self.billboard, "layer": self.layer, "hidden": self.hidden})
            o["mkd"] = e
        return {"FINISHED"}


class MKD_OT_export_arena(bpy.types.Operator, ExportHelper):
    """Build a game .ssf from the scene (on the arena it was imported from, or as a new arena)"""
    bl_idname = "mkd_arena.export_arena"
    bl_label = "Export to game (.ssf)"
    filename_ext = ".ssf"
    filter_glob: StringProperty(default="*.ssf", options={"HIDDEN"})

    def execute(self, context):
        glb = os.path.join(tempfile.mkdtemp(), "arena.glb")
        hidden = [c for c in bpy.data.collections if c.hide_viewport]
        for c in hidden:                    # the glTF exporter leaves hidden objects out
            c.hide_viewport = False
        try:
            bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", export_extras=True, export_yup=True,
                                      export_animations=False, use_visible=False)
        finally:
            for c in hidden:
                c.hide_viewport = True
        args = [glb, self.filepath]
        src = context.scene.get(SOURCE_PROP)
        if src:
            args += ["--source", src]
        return {"FINISHED"} if _run(context, self, "arena/arena_build.py", *args) else {"CANCELLED"}


class MKD_PT_arena(bpy.types.Panel):
    bl_label = "MK Deception arena"
    bl_idname = "MKD_PT_arena"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MKD Arena"

    def draw(self, context):
        col = self.layout.column()
        col.operator(MKD_OT_import_arena.bl_idname, icon="IMPORT")
        col.operator(MKD_OT_import_obj.bl_idname, icon="IMPORT")
        src = context.scene.get(SOURCE_PROP)
        col.label(text="Based on: %s" % (os.path.basename(src) if src else "new arena"))
        col.separator()
        col.label(text="Collision")
        col.operator(MKD_OT_add_ring.bl_idname, icon="MESH_CYLINDER")
        col.operator(MKD_OT_add_floor.bl_idname, icon="MESH_PLANE")
        col.operator(MKD_OT_mark_collision.bl_idname, icon="MOD_PHYSICS")
        col.separator()
        col.label(text="Traps and start points")
        col.operator(MKD_OT_add_trap.bl_idname, icon="ERROR")
        col.operator(MKD_OT_add_spawns.bl_idname, icon="EMPTY_SINGLE_ARROW")
        col.separator()
        col.operator(MKD_OT_part_flags.bl_idname, icon="PROPERTIES")
        col.separator()
        col.operator(MKD_OT_export_arena.bl_idname, icon="EXPORT")


CLASSES = (MKD_ArenaPrefs, MKD_OT_import_arena, MKD_OT_import_obj, MKD_OT_add_ring, MKD_OT_add_floor,
           MKD_OT_mark_collision, MKD_OT_add_trap, MKD_OT_add_spawns, MKD_OT_part_flags, MKD_OT_export_arena,
           MKD_PT_arena)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
