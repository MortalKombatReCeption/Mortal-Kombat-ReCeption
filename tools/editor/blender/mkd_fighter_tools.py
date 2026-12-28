"""Blender side of the MKD character editor. The conversion work is done by the editor's command line
tools (tools/editor/gltf_io.py, autorig.py) run with a normal Python 3 + Pillow, so the add-on works
with any Blender build on Windows and Linux. Set the tools folder and Python in the add-on preferences
(the character editor fills them in when it installs the add-on).

Workflow
  Import fighter     .ssf -> rigged mesh + armature (bones bone_<id>, game data in custom properties)
  Auto-rig           selected mesh -> rigged onto the chosen fighter's skeleton (arms fitted). A mesh that already
                     has its own skin (an armature with humanoid names such as Hips / LeftArm, romaji names such
                     as koshi / atama / l_ninoude, or plain words) keeps its own weights for every joint the tools can name; an
                     unrigged one gets the fighter's weights. Fine-tune with Blender's weight painting
  New fighter        selected mesh (skinned or not) -> a complete new character-editor fighter in the game folder
                     (tools/editor/new_fighter.py: plain male / female base, three fighting styles of your choice)
  Export to game     armature + mesh -> new .ssf built on the template fighter (max 3 weights per vertex,
                     only the template's bones)
  Custom fatality    the selected armature's current action (humanoid / romaji / plain-word bone names,
                     or the game's own bone_<id> skeleton from "Import fighter") becomes a fatality of a
                     character-editor fighter (mods/<id>): tools/editor/custom_fatality.py retargets it. The
                     opponent either plays another fighter's animation (default: Scorpion's hara-kiri) or, with an
                     "Opponent armature" set, its own half of a 2-person action (a wrestling move: both armatures'
                     active actions are exported together and the opponent's is placed in front of the fighter)
  Game animation     the selected armature's action -> one .mka file on the fighter's skeleton plus a roster.ini
                     line `anim = <id> anims/<file>` (tools/editor/anim_to_mka.py): his stance (0), a hit reaction
                     (100-399) or one of his own (400+) is replaced, nothing has to be compiled
Install: Edit > Preferences > Add-ons > Install from disk > this file, then set "Editor tools folder" (the
tools/ folder of the game's editors) and "Python 3" in the add-on preferences.
"""
bl_info = {
    "name": "MK Deception fighter tools",
    "author": "mkdecomp",
    "version": (0, 3, 0),
    "blender": (4, 0, 0),
    "location": "3D View > Sidebar (N) > MKD",
    "description": "Import / auto-rig / export fighters, new fighters, custom animations and fatalities",
    "category": "Import-Export",
}
import os
import subprocess
import sys
import tempfile

import bpy
from bpy.props import EnumProperty, IntProperty, PointerProperty, StringProperty
from bpy_extras.io_utils import ImportHelper, ExportHelper

TEMPLATE_PROP = "mkd_template"


def _prefs(context):
    return context.preferences.addons[__name__].preferences


def _tools(context):
    p = _prefs(context)
    d = bpy.path.abspath(p.tools_dir) if p.tools_dir else os.path.join(os.path.dirname(__file__), "..")
    return os.path.normpath(d)


def _run(context, op, script, *args):
    """run tools/editor/<script> with the configured Python; report its output"""
    py = _prefs(context).python or ("python" if sys.platform == "win32" else "python3")
    cmd = [py, os.path.join(_tools(context), script)] + [str(a) for a in args]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as e:
        op.report({"ERROR"}, "can't start %s: %s (set Python in the add-on preferences)" % (py, e))
        return False
    out = (r.stdout + r.stderr).strip().splitlines()
    for line in out[-6:]:
        print("[mkd]", line)
    if r.returncode != 0:
        op.report({"ERROR"}, (out[-1] if out else "failed") + " (see the system console)")
        for line in out:
            print("[mkd]", line)
        return False
    if out:
        op.report({"INFO"}, out[-1])
    return True


def _meshes_of(arm):
    return [o for o in bpy.data.objects if o.type == "MESH" and (o.parent == arm or any(
        m.type == "ARMATURE" and m.object == arm for m in o.modifiers))]


def _select(objs, active=None):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    if active:
        bpy.context.view_layer.objects.active = active


def _export_model(context, glb):
    """the selected meshes with their armatures (skins kept) -> .glb; False if nothing is selected"""
    meshes = [o for o in context.selected_objects if o.type == "MESH"]
    arms = {_armature_of([o]) for o in meshes} - {None}
    if not meshes:
        return False
    _select(meshes + list(arms))
    bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=True, export_skins=True,
                              export_animations=False, export_apply=not arms, export_yup=True)
    return meshes


def _import_glb(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    return [o for o in bpy.data.objects if o not in before]


def _armature_of(objs):
    for o in objs:
        if o.type == "ARMATURE":
            return o
        if o.type == "MESH" and o.parent and o.parent.type == "ARMATURE":
            return o.parent
        for m in o.modifiers if o.type == "MESH" else ():
            if m.type == "ARMATURE" and m.object:
                return m.object
    return None


class MKD_Prefs(bpy.types.AddonPreferences):
    bl_idname = __name__
    tools_dir: StringProperty(name="Editor tools folder", subtype="DIR_PATH",
                              description="Folder holding editor/, mkda/, ssf/, gc/ (default: next to this add-on)")
    python: StringProperty(name="Python 3", subtype="FILE_PATH",
                           description="Python 3 with Pillow used to run the tools (default: python3 / python)")

    def draw(self, context):
        self.layout.prop(self, "tools_dir")
        self.layout.prop(self, "python")


class MKD_OT_import_fighter(bpy.types.Operator, ImportHelper):
    """Import a fighter's body from a game .ssf file"""
    bl_idname = "mkd.import_fighter"
    bl_label = "Import fighter (.ssf)"
    filename_ext = ".ssf"
    filter_glob: StringProperty(default="*.ssf", options={"HIDDEN"})

    def execute(self, context):
        tmp = os.path.join(tempfile.mkdtemp(), "fighter.glb")
        if not _run(context, self, "editor/gltf_io.py", "export", self.filepath, tmp):
            return {"CANCELLED"}
        arm = _armature_of(_import_glb(tmp))
        if arm:
            arm[TEMPLATE_PROP] = self.filepath
            arm.name = os.path.splitext(os.path.basename(self.filepath))[0]
        return {"FINISHED"}


class MKD_OT_autorig(bpy.types.Operator):
    """Rig the selected mesh(es) onto the template fighter's skeleton (fits the arms to the mesh and copies the
    fighter's skin weights). The mesh should stand upright, either facing direction, arms out or down"""
    bl_idname = "mkd.autorig"
    bl_label = "Auto-rig selected meshes"

    @classmethod
    def poll(cls, context):
        return any(o.type == "MESH" for o in context.selected_objects) and context.scene.mkd_template

    def execute(self, context):
        tpl = bpy.path.abspath(context.scene.mkd_template)
        d = tempfile.mkdtemp()
        mesh_glb = os.path.join(d, "mesh.glb")
        rigged = os.path.join(d, "rigged.glb")
        srcs = _export_model(context, mesh_glb)
        if not _run(context, self, "editor/autorig.py", mesh_glb, tpl, rigged):
            return {"CANCELLED"}
        new = _import_glb(rigged)
        arm = _armature_of(new)
        if arm:
            arm[TEMPLATE_PROP] = tpl
            arm.name = srcs[0].name + "_rig"
        for o in srcs:
            o.hide_set(True)
        self.report({"INFO"}, "rigged: %s (the original meshes are hidden)" % (arm.name if arm else "?"))
        return {"FINISHED"}


class MKD_OT_export_fighter(bpy.types.Operator, ExportHelper):
    """Build a game .ssf from the selected armature and its mesh, on the fighter it was imported from"""
    bl_idname = "mkd.export_fighter"
    bl_label = "Export to game (.ssf)"
    filename_ext = ".ssf"
    filter_glob: StringProperty(default="*.ssf", options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return _armature_of(context.selected_objects or [context.active_object] if context.active_object else []) is not None

    def execute(self, context):
        arm = _armature_of(context.selected_objects or [context.active_object])
        tpl = arm.get(TEMPLATE_PROP) or bpy.path.abspath(context.scene.mkd_template)
        if not tpl or not os.path.exists(tpl):
            self.report({"ERROR"}, "no template fighter: set one in the MKD panel")
            return {"CANCELLED"}
        meshes = [o for o in bpy.data.objects if o.type == "MESH" and (o.parent == arm or any(
            m.type == "ARMATURE" and m.object == arm for m in o.modifiers)) and o.visible_get()]
        bad = [b.name for b in arm.data.bones if not b.name.startswith("bone_") and not b.name.startswith("frame_")]
        if bad:
            self.report({"WARNING"}, "bones the game doesn't know are ignored: %s" % ", ".join(bad[:6]))
        bpy.ops.object.select_all(action="DESELECT")
        arm.select_set(True)
        for m in meshes:
            m.select_set(True)
        glb = os.path.join(tempfile.mkdtemp(), "edited.glb")
        bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=True, export_extras=True,
                                  export_animations=False, export_yup=True)
        if not _run(context, self, "editor/gltf_io.py", "build", tpl, glb, self.filepath):
            return {"CANCELLED"}
        return {"FINISHED"}


class MKD_OT_custom_fatality(bpy.types.Operator):
    """Make the selected armature's current action a fatality of the character-editor fighter set below"""
    bl_idname = "mkd.custom_fatality"
    bl_label = "Make fatality from action"

    @classmethod
    def poll(cls, context):
        arm = _armature_of(context.selected_objects or ([context.active_object] if context.active_object else []))
        return arm is not None and arm.animation_data is not None and arm.animation_data.action is not None

    def execute(self, context):
        sc = context.scene
        game, mod = bpy.path.abspath(sc.mkd_game), sc.mkd_fat_mod.strip()
        if not game or not os.path.isdir(os.path.join(game, "mods")):
            self.report({"ERROR"}, "set the game folder (the one with mods/ and orig/)")
            return {"CANCELLED"}
        if not mod:
            self.report({"ERROR"}, "set the fighter's mod id (a character-editor fighter, e.g. ed_myfighter)")
            return {"CANCELLED"}
        arm = _armature_of(context.selected_objects or [context.active_object])
        opp = sc.mkd_fat_opponent if sc.mkd_fat_opponent and sc.mkd_fat_opponent != arm else None
        objs = [arm] + _meshes_of(arm) + ([opp] + _meshes_of(opp) if opp else [])
        _select(objs, arm)
        glb = os.path.join(tempfile.mkdtemp(), "fatality.glb")
        # ACTIVE_ACTIONS = every selected object's active action merged into one animation (both people of a
        # 2-person move in one clip)
        bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=True, export_animations=True,
                                  export_animation_mode="ACTIVE_ACTIONS", export_yup=True)
        args = [game, mod, glb, "--slot", sc.mkd_fat_slot, "--skin", arm.name]
        if opp:
            args += ["--paired", opp.name]
        if sc.mkd_fat_name.strip():
            args += ["--name", bpy.path.clean_name(sc.mkd_fat_name.strip()).lower()]
        if sc.mkd_fat_input.strip():
            args += ["--button", sc.mkd_fat_button, "--input", sc.mkd_fat_input.strip()]
        if sc.mkd_fat_victim.strip() and not opp:
            args += ["--victim", sc.mkd_fat_victim.strip()]
        if sc.mkd_fat_music and os.path.exists(bpy.path.abspath(sc.mkd_fat_music)):
            args += ["--music", bpy.path.abspath(sc.mkd_fat_music)]
        if not _run(context, self, "editor/custom_fatality.py", *args):
            return {"CANCELLED"}
        return {"FINISHED"}


class MKD_OT_new_fighter(bpy.types.Operator):
    """Make a new character-editor fighter from the selected mesh (with its armature, if it has one)"""
    bl_idname = "mkd.new_fighter"
    bl_label = "Make new fighter"

    @classmethod
    def poll(cls, context):
        return any(o.type == "MESH" for o in context.selected_objects)

    def execute(self, context):
        sc = context.scene
        game = bpy.path.abspath(sc.mkd_game)
        if not game or not os.path.isdir(os.path.join(game, "orig")):
            self.report({"ERROR"}, "set the game folder (the one with mods/ and orig/)")
            return {"CANCELLED"}
        mod, name = sc.mkd_new_mod.strip(), sc.mkd_new_name.strip()
        if not mod or not name:
            self.report({"ERROR"}, "set the new fighter's mod id and name")
            return {"CANCELLED"}
        glb = os.path.join(tempfile.mkdtemp(), "model.glb")
        _export_model(context, glb)
        args = [game, mod, name.upper(), sc.mkd_new_body, "--model", glb]
        for st in (sc.mkd_new_style1, sc.mkd_new_style2, sc.mkd_new_style3):
            if st.strip():
                args += ["--style", st.strip()]
        if sc.mkd_new_voice.strip():
            args += ["--voice", sc.mkd_new_voice.strip()]
        if not _run(context, self, "editor/new_fighter.py", *args):
            return {"CANCELLED"}
        sc.mkd_fat_mod = mod
        return {"FINISHED"}


class MKD_OT_game_anim(bpy.types.Operator):
    """Make the selected armature's current action one of the fighter's animations (anim = <id> in roster.ini)"""
    bl_idname = "mkd.game_anim"
    bl_label = "Use action as game animation"

    @classmethod
    def poll(cls, context):
        arm = _armature_of(context.selected_objects or ([context.active_object] if context.active_object else []))
        return arm is not None and arm.animation_data is not None and arm.animation_data.action is not None

    def execute(self, context):
        sc = context.scene
        game, mod = bpy.path.abspath(sc.mkd_game), sc.mkd_fat_mod.strip()
        if not game or not mod:
            self.report({"ERROR"}, "set the game folder and the fighter's mod id")
            return {"CANCELLED"}
        arm = _armature_of(context.selected_objects or [context.active_object])
        _select([arm] + _meshes_of(arm), arm)
        d = tempfile.mkdtemp()
        glb = os.path.join(d, "anim.glb")
        bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=True, export_animations=True,
                                  export_animation_mode="ACTIVE_ACTIONS", export_yup=True)
        out = os.path.join(d, bpy.path.clean_name(arm.animation_data.action.name).lower() + ".mka")
        if not _run(context, self, "editor/anim_to_mka.py", glb, "-", out, "--install", game, mod, sc.mkd_anim_id):
            return {"CANCELLED"}
        return {"FINISHED"}


class MKD_PT_panel(bpy.types.Panel):
    bl_label = "MK Deception"
    bl_idname = "MKD_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MKD"

    def draw(self, context):
        col = self.layout.column()
        col.operator(MKD_OT_import_fighter.bl_idname, icon="IMPORT")
        col.separator()
        col.label(text="Template fighter (skeleton):")
        col.prop(context.scene, "mkd_template", text="")
        col.operator(MKD_OT_autorig.bl_idname, icon="ARMATURE_DATA")
        col.separator()
        col.operator(MKD_OT_export_fighter.bl_idname, icon="EXPORT")
        col.separator()
        sc = context.scene
        col.prop(sc, "mkd_game")
        box = col.box()
        box.label(text="New fighter from the selected mesh", icon="OUTLINER_OB_ARMATURE")
        box.prop(sc, "mkd_new_mod")
        box.prop(sc, "mkd_new_name")
        box.prop(sc, "mkd_new_body", expand=True)
        box.prop(sc, "mkd_new_style1")
        box.prop(sc, "mkd_new_style2")
        box.prop(sc, "mkd_new_style3")
        box.prop(sc, "mkd_new_voice")
        box.operator(MKD_OT_new_fighter.bl_idname, icon="ADD")
        box = col.box()
        box.label(text="Fighter animations", icon="ACTION")
        box.prop(sc, "mkd_fat_mod")
        row = box.row()
        row.prop(sc, "mkd_anim_id")
        row.operator(MKD_OT_game_anim.bl_idname, icon="EXPORT")
        box = col.box()
        box.label(text="Custom fatality", icon="ARMATURE_DATA")
        box.prop(sc, "mkd_fat_name")
        row = box.row()
        row.prop(sc, "mkd_fat_slot", expand=True)
        row = box.row()
        row.prop(sc, "mkd_fat_button", text="")
        row.prop(sc, "mkd_fat_input", text="")
        box.prop(sc, "mkd_fat_opponent")
        if not sc.mkd_fat_opponent:
            box.prop(sc, "mkd_fat_victim")
        box.prop(sc, "mkd_fat_music")
        box.operator(MKD_OT_custom_fatality.bl_idname, icon="EXPORT")


CLASSES = (MKD_Prefs, MKD_OT_import_fighter, MKD_OT_autorig, MKD_OT_export_fighter, MKD_OT_custom_fatality,
           MKD_OT_new_fighter, MKD_OT_game_anim, MKD_PT_panel)
FAT_PROPS = ("mkd_game", "mkd_fat_mod", "mkd_fat_name", "mkd_fat_slot", "mkd_fat_button", "mkd_fat_input",
             "mkd_fat_victim", "mkd_fat_music", "mkd_fat_opponent", "mkd_new_mod", "mkd_new_name", "mkd_new_body",
             "mkd_new_style1", "mkd_new_style2", "mkd_new_style3", "mkd_new_voice", "mkd_anim_id")


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.mkd_template = StringProperty(name="Template", subtype="FILE_PATH",
                                                  description="Fighter .ssf whose skeleton and moves the model gets")
    S = bpy.types.Scene
    S.mkd_game = StringProperty(name="Game folder", subtype="DIR_PATH",
                                description="The game folder (with mods/ and orig/mkd)")
    S.mkd_fat_mod = StringProperty(name="Fighter mod id", description="A character-editor fighter: mods/<id> (e.g. ed_myfighter)")
    S.mkd_fat_name = StringProperty(name="Name", description="Short name: section fat_anims_<name>.sec (default: the mod id)")
    S.mkd_fat_slot = EnumProperty(name="Slot", items=[("1", "Fatality 1", ""), ("2", "Fatality 2", "")], default="2")
    S.mkd_fat_button = EnumProperty(name="Button", items=[(b, b.upper(), "") for b in "xyab"], default="x")
    S.mkd_fat_input = StringProperty(name="Input", description="Directions, e.g. forward,back,forward,back "
                                     "(empty: keep the slot's input)")
    S.mkd_fat_victim = StringProperty(name="Opponent anim", default="scorpion.ssf:HK_neckbreak_1@55",
                                      description="<fighter .ssf in orig/mkd/art>:<animation name>[@start frame]")
    S.mkd_fat_music = StringProperty(name="Music", subtype="FILE_PATH", description="Optional: mp3 / ogg / wav "
                                     "played when the fatality starts")
    S.mkd_fat_opponent = PointerProperty(name="Opponent armature", type=bpy.types.Object,
                                         poll=lambda self, o: o.type == "ARMATURE",
                                         description="2-person move: the armature playing the opponent's half (its "
                                         "active action is exported with the fighter's)")
    S.mkd_new_mod = StringProperty(name="Mod id", description="Folder name of the new fighter, e.g. ed_myfighter")
    S.mkd_new_name = StringProperty(name="Name", description="Name shown in the game")
    S.mkd_new_body = EnumProperty(name="Body", items=[("male", "Male", ""), ("female", "Female", "")], default="male")
    S.mkd_new_style1 = StringProperty(name="Style 1", description="<fighter>:<slot 0-2>, e.g. baraka:1 (empty: the base's)")
    S.mkd_new_style2 = StringProperty(name="Style 2", description="<fighter>:<slot 0-2> (empty: the base's)")
    S.mkd_new_style3 = StringProperty(name="Style 3", description="<fighter>:<slot 0-2> (empty: the base's)")
    S.mkd_new_voice = StringProperty(name="Voice", description="Fighter whose voice lines he gets, e.g. hotaru")
    S.mkd_anim_id = IntProperty(name="Anim id", default=0, min=0, max=699,
                                description="0-99 his style's slots (0 = stance), 100-399 shared (hit reactions), "
                                "400+ his own")


def unregister():
    del bpy.types.Scene.mkd_template
    for p in FAT_PROPS:
        delattr(bpy.types.Scene, p)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
