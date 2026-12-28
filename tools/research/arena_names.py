"""Names for Deception's arena script natives, from the Xbox game only (no other version's names).

NAMES[xbox native #] = (name, category, how we know, what it does / arguments)
  how: "code" = read in the decompiled Xbox code (ghidra/out/arena/*_raw.c),
       "use"  = from how the stage scripts call it (function names + arguments, tools/arena/data/arena_survey.json),
       "xbe"  = the Xbox game's own error message names the function.
ENGINE[xbox address] = name for engine functions the natives call (used to rename FUN_ in docs/arena_engine/).
Natives not listed here are named n<#> and get a category from the stage functions that call them.
"""

C_ZONE = "Hazard zones & collision callbacks"
C_TRAP = "Death traps, falls & stage fatalities"
C_LEVEL = "Level transitions & floors"
C_BREAK = "Breakables, debris & pebbles"
C_PICK = "Pick-ups (Kamidogu artifacts)"
C_WX = "Weather, lightning, wind & lights"
C_CAM = "Arena cameras"
C_NPC = "NPCs, crowds & props with brains"
C_OBJ = "Arena objects (sobj): show, move, materials"
C_FX = "Effects on arena parts (scroll, fire, billboard, draw order)"
C_WALL = "Wall hider (see-through walls)"
C_RX = "Reaction overrides (arena hit reactions)"
C_SETUP = "Setup, timers & script control"
C_OTHER = "Other natives used by arena scripts"

ORDER = [C_ZONE, C_TRAP, C_LEVEL, C_BREAK, C_PICK, C_WX, C_CAM, C_NPC, C_RX, C_OBJ, C_FX, C_WALL, C_SETUP, C_OTHER]

NAMES = {
    # hazard zones: table 0x622280, 24 slots x 0x2C (see docs/ARENA_ENGINE.md)
    735: ("zone_create", C_ZONE, "code", "(shape 0 box / 1 cylinder / 2 cylinder+flag 8, slot 0-23, collision id "
          "(a type-7 id, ranges table 0x3E9538), size, callback function # or 0): makes the slot's collision volume, "
          "registers the callback as a type-7 stage collision callback, selects the slot for 737-742"),
    736: ("zone_enable", C_ZONE, "code", "(slot, on): volume active + callback on / off"),
    737: ("zone_center", C_ZONE, "code", "(x, y, z) of the selected slot; rebuilds its volume"),
    738: ("zone_width", C_ZONE, "code", "(width) of the selected slot (+0x0C)"),
    739: ("zone_depth", C_ZONE, "code", "(depth) of the selected box slot (+0x10)"),
    740: ("zone_y_angle", C_ZONE, "code", "(angle) of the selected box slot (+0x14)"),
    742: ("zone_radius", C_ZONE, "code", "(radius) of the selected cylinder slot"),
    744: ("zone_delete", C_ZONE, "code", "(slot): removes its collision volume"),
    923: ("collision_volume_active", C_ZONE, "code", "(collision id, on): volume list 0x621628, flag bit 0 = off"),
    924: ("collision_volume_flag2", C_ZONE, "code", "(collision id, on): volume flag bit 1 (used with 923 by the stage "
          "fatality setups)"),
    962: ("collision_callback_off", C_ZONE, "code", "(type, collision id): callback list 0x6226A0[type], flag 8 set"),
    963: ("collision_callback_on", C_ZONE, "code", "(type, collision id): clears flag 8"),
    982: ("collision_callback_register", C_ZONE, "code", "(type, collision id, function #, mode 0/2/3/4/5): runs the "
          "arena function when a fighter touches that volume (0x2D770 -> 0x2D6C0)"),
    1358: ("death_traps_allowed", C_ZONE, "code", "(): 1 when this match allows death traps (option 0x5FC9B8, Konquest "
           "rules 0x621240 / 0x621248)"),
    # reactions
    912: ("rx_override_handler", C_RX, "code", "(function #): arena reaction handler (0x6221D0, flag 0x6221D4)"),
    914: ("rx_play", C_RX, "use", "(row, value): runs a hit-reaction row from the arena handler (row | 0x8000 = arena "
          "slot)"),
    925: ("rx_row_override", C_RX, "use", "(row): the reaction row the victim gets instead (arena handler)"),
    926: ("rx_load_slot", C_RX, "use", "(slot, function #): arena reaction slot k = reaction 230 + k"),
    866: ("rx_current_info", C_RX, "use", "(what): info about the reaction being handled"),
    867: ("rx_current_set", C_RX, "use", "(what): sets reaction info"),
    # death traps / stage fatalities
    1336: ("level_transition_start", C_TRAP, "code", "(): locks both fighters (+0x29C = 1), 0x620F20 |= 8, stops "
           "their style controllers"),
    1337: ("level_transition_end", C_TRAP, "code", "(): frees both fighters, clears 0x620F20 bits 8 / 0x10"),
    1338: ("stage_fatality_start", C_TRAP, "code", "(fatality id): like 1336, 0x620F20 |= 0x10, id in 0x621158"),
    1339: ("stage_fatality_end", C_TRAP, "code", "(): ends it (0x1BE880(1), 0x488B0)"),
    843: ("fighter_launch_setup", C_TRAP, "code", "(ground, +0x30 value, speed, push, ...): current fighter "
          "object: ground height +0x70, flags 4 | 0x80, then 0x71230 push"),
    846: ("fighter_launch_end", C_TRAP, "use", "(): after 843"),
    897: ("run_arena_function", C_TRAP, "code", "(function #): runs that arena function on the current fighter's task"),
    893: ("fx_at_fighter_height", C_TRAP, "code", "(effect name, height): starts an effect at the current fighter "
          "with the given height"),
    31: ("load_anim_into_register", C_TRAP, "code", "(anim id, ..., register): anim record into a task register"),
    37: ("load_anim_into_register_short", C_TRAP, "code", "(anim id, register, ...)"),
    862: ("arena_cmd", C_TRAP, "code", "(mode, a, b, c, ...): one native, many jobs; victim = *0x620F6C, attacker = "
          "*0x620F70 (the trap's two fighters). Modes read in the code: 0 scale the launch vector 0x620F58 to length a, "
          "3 launch vector into a script vector slot, 4 camera move (0x54DE0), 5/7/8 reaction helpers, 9 victim back to "
          "its reaction process, 0x0A height between attacker and victim (lerp a), 0x0D distance to camera, 0x0E victim "
          "y, 0x0F attacker y, 0x16 vector length, 0x18 victim x, 0x20 victim z, 0x1F/0x23 victim anim controller "
          "values, 0x21/0x22 reset reaction anims, 0x24 set victim position (a, b, c), 0x25 set victim angles, 0x26 stop "
          "the victim (velocities 0)"),
    # floors
    823: ("set_floor_everything", C_LEVEL, "code", "(height): level floor 0x620F54, camera floor, both fighters' "
          "grounds"),
    883: ("set_level_floor", C_LEVEL, "code", "(height): 0x620F54 only"),
    905: ("set_fighter_ground", C_LEVEL, "code", "(player 0/1, height): fighter object +0x70"),
    1112: ("set_camera_floor", C_LEVEL, "use", "(height)"),
    879: ("set_script_vector", C_LEVEL, "code", "(slot, x, y, z): vector table 0x622140 (12 bytes each)"),
    # objects
    773: ("create_arena_objects", C_OBJ, "use", "(): first call of every startup script; makes the sobjs"),
    792: ("sobj_hide", C_OBJ, "code", "(sobj id)"),
    793: ("sobj_show", C_OBJ, "code", "(sobj id)"),
    794: ("sobj_hide_b", C_OBJ, "use", "(sobj id): hide, other variant"),
    795: ("sobj_show_b", C_OBJ, "use", "(sobj id): show, other variant"),
    799: ("sobj_set_offset", C_OBJ, "code", "(sobj, x, y, z): sobj +0x30..0x38, flag 2"),
    804: ("sobj_set_alpha", C_OBJ, "code", "(sobj, alpha): material alpha (0x801D0)"),
    805: ("sobj_material_texture", C_OBJ, "code", "(sobj, material id, index): picks a material's texture"),
    1262: ("swap_textures", C_OBJ, "xbe", "(sobj, material id, index 0/1): bgnd_swap_textures"),
    1260: ("append_texture_to_material", C_OBJ, "xbe", "(sobj, material, texture, ...): "
           "bgnd_append_texture_to_material"),
    810: ("preload_model", C_OBJ, "use", "(block, slot): loads an extra model (CLAUDE.md: n810 blocks)"),
    811: ("get_preload_model", C_OBJ, "use", "(slot)"),
    825: ("sobj_turn", C_OBJ, "use", "(sobj, x, y, z speeds): spins a part"),
    # effects on parts
    774: ("uv_scroll", C_FX, "use", "(sobj, du, dv, du2, dv2, ?): MatFX UV scroll (0x1BC480)"),
    776: ("billboard_y", C_FX, "use", "(sobj): part always faces the camera round y"),
    780: ("no_depth_write", C_FX, "use", "(sobj)"),
    782: ("pulsate", C_FX, "use", "(sobj, ticks, ?, scale, ?): pulsing glow"),
    785: ("animated_fire", C_FX, "code", "(sobj, ...): replaces the texture with the animated SINGLEFIRE flames"),
    987: ("draw_layer", C_FX, "use", "(sobj, layer)"),
    # walls
    824: ("wall_hide_distance", C_WALL, "use", "(distance)"),
    830: ("wall_hider_start", C_WALL, "use", "(0)"),
    831: ("wall_hider_add_unhide", C_WALL, "use", "(sobj)"),
    832: ("wall_hider_add_hide", C_WALL, "use", "(sobj)"),
    833: ("wall_hider_remove", C_WALL, "use", "(sobj)"),
    834: ("wall_hider_add_normal_check", C_WALL, "use", "(nx, ny, nz, threshold)"),
    # cameras
    881: ("camera_script", C_CAM, "code", "(function #, arg): runs a camera function of the arena module (0x620F40)"),
    704: ("camera_default", C_CAM, "code", "(): back to the normal fight camera process (0x1A07B0)"),
    632: ("camera_y_angle", C_CAM, "use", "(): read by Slaughterhouse / Hell's Foundry hiding scripts"),
    633: ("camera_z", C_CAM, "code", "(): camera object 0x6217F8 +0xA8"),
    # weather / lights
    533: ("konquest_weather", C_WX, "code", "(type 1 rain / 2 snow / -1 end, start function #, end function #): "
          "0x61E810 +0x420/+0x428/+0x424, run by process 0x8237 (0xB4010)"),
    532: ("konquest_weather_b", C_WX, "use", "(value): Konquest missions / hotaru_trail"),
    1259: ("light_colour", C_WX, "code", "(light id, r, g, b): RpLightSetColor on an arena light"),
    1289: ("chance", C_WX, "code", "(p): 1 with probability p (Sky Temple lightning timing)"),
    168: ("sound_3d", C_WX, "code", "(sound id, ?, volume): plays a sound (thunder)"),
    # pick-ups
    681: ("fighter_object", C_PICK, "code", "(player 0/1): fighter record"),
    696: ("fighter_flag4", C_PICK, "code", "(fighter): player data word 0 bit 2"),
    703: ("artifact_taken", C_PICK, "code", "(fighter): bumps the opponent AI's counter (0x622720 / 0x622880 + 0x100), "
          "gives the OTHER fighter flags +0x1C4/+0x1C8"),
    1473: ("fx_on_sobj", C_PICK, "code", "(effect name, sobj): starts a named effect on an arena part"),
    1555: ("fighter_state", C_PICK, "code", "(fighter): +0x214"),
}

ENGINE = {
    0x34320: "zone_create", 0x346B0: "zone_enable", 0x347E0: "zone_center", 0x34870: "zone_width",
    0x348E0: "zone_radius", 0x34920: "zone_depth", 0x349B0: "zone_y_angle", 0x347A0: "zone_free_volume",
    0x34480: "zone_build_volume", 0x2D770: "collision_callback_register", 0x2D550: "collision_callback_off",
    0x2D5F0: "collision_callback_on", 0x6A0B0: "collision_volume_active", 0x6A160: "collision_volume_flag2",
    0x6A010: "collision_volume_destroy", 0x69FA0: "collision_id_type", 0x28E40: "rx_override_handler",
    0x40800: "level_transition_start", 0x40880: "level_transition_end", 0x409A0: "stage_fatality_start",
    0x40A40: "stage_fatality_end", 0x1BF070: "death_traps_allowed", 0x26A50: "fighter_launch_setup",
    0x2D020: "set_floor_everything", 0x26B90: "set_level_floor", 0x26BA0: "set_fighter_ground",
    0x2B0B0: "set_script_vector", 0x2B160: "camera_script", 0x2A6E0: "run_arena_function",
    0x2E320: "fx_at_fighter_height", 0x26710: "sobj_hide", 0x26880: "sobj_show", 0x264D0: "sobj_set_offset",
    0x261C0: "sobj_set_alpha", 0x26200: "sobj_material_texture", 0x275B0: "swap_textures",
    0x27700: "append_texture_to_material", 0x262E0: "light_colour", 0x1BC2F0: "chance",
    0xB4570: "konquest_weather_set", 0xB4010: "konquest_weather_process", 0xB45B0: "weather_effects_on",
    0xB4670: "weather_effects_off", 0xB4290: "weather_fade_in", 0xB4400: "weather_fade_out",
    0x16FDA0: "fighter_object", 0x1BB960: "fighter_flag4", 0x13D80: "artifact_taken", 0x7A930: "fx_on_sobj",
    0x16FE70: "fighter_state", 0x1A0B80: "load_anim_into_register", 0x4ECD0: "camera_default",
    0x4A4A0: "camera_z", 0x29B50: "arena_cmd", 0x133FD0: "arena_find_sobj", 0x134220: "arena_find_sobj_b", 0x130540: "obj_hide",
    0x130560: "obj_show", 0x168D40: "fx_find_by_name", 0x12C5A0: "script_arg",
}
