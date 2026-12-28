#!/usr/bin/env python3
"""Turn an arena of MK: Armageddon (Xbox) into a Deception arena mod.

  mka_arena.py <MK: Armageddon Xbox folder with art/> <orig/mkd/art> <x | all> <mod folder> [picture.png]

Armageddon's models are already in Deception's format (textures carry one extra u32, mkx.py). The arena's
script module is Armageddon's own engine code (danger zones, level-of-detail zones, cut scenes) and is not
converted: like the Deadly Alliance arenas (da_arena.py) the module of Deception's unused Katakombs is the
template, with Armageddon's lights, camera and sizes. Ring: our own wall (ARENAS[x]['ring']).
Death traps are host code (src/recomp/arena.inc.c), set up by the `trap =` lines of the arena .ini.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import da_arena    # noqa: E402
import gc_sec      # noqa: E402
import mk7         # noqa: E402
import mkx         # noqa: E402

F = lambda v: struct.unpack("<I", struct.pack("<f", v))[0]
# name in the menu, music, ring (x, z corners), extra .ini lines
ARENAS = {
    # platform x -34..34, edges z +-10 over the tracks (floor y -1.5); trains run on z +-12.6
    'subway': dict(name="SUBWAY", music="nexus", ring=[(-33.5, -9.9), (33.5, -9.9), (33.5, 9.9), (-33.5, 9.9)],
                   trap=lambda a, b: abs(a[1] - b[1]) < 0.01, reflect=False, dim={"sub_floor": 0.45, "SB_sewer": 0.45}, hide=["SB_Overhead_DRK"],
                   # the floor under the three overhead lights exists twice in the same place: parts 61-63 lit,
                   # 64-66 dark (shown by Armageddon's script once a light is broken); only the lit copy is drawn
                   hide_parts=(64, 65, 66),
                   ini="trap    = 77 -1.5 12.6 9.9 SB_TRAIN 15.9\ntrap_anim = 13.69 subway_trap1.mka subway_trap2.mka\n"
                       # layers lying exactly on the floor / track bed: drawn after it, pulled forward (no flicker)
                       # (found by a scan for overlapping triangles in one plane, any direction)
                       "decal   = SB_gate_shadow SB_runner SB_zone_red SB_track_bed SB_Grime_01 SB_Grime_02 "
                       "SB_ceiling_grime SB_wall_vent SB_wall_light\n"
                       # the train as Armageddon's own pass-by script (body |z| 10.04..14.01, origin 1.34 up) but 0.4 m clear of the platform lip (z 10.0)
                       # (track floor -1.5), headlights at the model's -x end 11.82 from its origin
                       "trap_train = 12.4 2.84 11.82 -1.245 1\n"
                       # bg_subway_station: 36 wall impact, 48 landing, 44 train going by (6.8 s), 58 crash,
                       # 32 horn; no scream when he goes over (trap_voice has Armageddon's own)
                       "trap_sound = bg_subway_station 36 48 44 58 32 -1\n"
                       # the victim's voice like subway_level_fatality: Armageddon plyr_snd_req 31 at take frame 7
                       # (the wall), 70 at 69 and 71 at 236 (Armageddon-only clips, our 103 / 104), stopped at 293
                       "trap_voice = 7:38 69:103 236:104 293:stop\n"
                       # the train takes his head off (Armageddon: headless body after the hit, blood from the neck)
                       "trap_head = 1\n"
                       # Armageddon's intro (section 3 SUBWAY_INTRO_NSB, swy_intro_cam_begin): the camera rides in on a
                       # train that stops at the platform and leaves through its opening doors; SUBWAY_INTRO_SND =
                       # sound ids 0xD01C6 / 0xD01CE = bg_subway_station 32 (horn) / 58 (train)
                       "intro = subway_intro.cam NIS_TRAIN NIS_TRAINDOOR_L NIS_TRAINDOOR_R\n"
                       "intro_sound = bg_subway_station 32 58\n",
                   intro=("subway_intro.cam", 3),
                   banks=["bg_subway_station"],
                   # MKA's own victim anims of the trap (whole take: wall, fall, get up, train), sections 11 / 15
                   trap_anims={"subway_trap1.mka": 11, "subway_trap2.mka": 15}),
}

# the other Versus arenas (stage table in Armageddon's XBE, va 0x548A48; names from gameart.ssf). Walls, floor
# height, start spots, music and ambience come from each arena's own data. Deception has its own Sky Temple,
# Hell's Foundry, Falling Cliffs and Nethership interior (Netherbelly): not ported.
for _k, _n, _f in (("prison", "TEKUNIN PRISON", "prison_arena"), ("armory", "ARMORY", None),
                   ("belltower", "BELL TOWER", None), ("goros_lair", "GORO'S LAIR", "goros_lair_arena"),
                   ("battlearena", "BATTLE ARENA", None), ("wastelands", "WASTELANDS", None),
                   ("reptiles_lair", "REPTILE'S LAIR", None), ("hell", "HELL", None),
                   ("lumbermill", "LUMBER MILL", None), ("pyramidtop", "PYRAMID OF ARGUS", None),
                   ("meteorstorm", "METEOR STORM", None), ("firewell", "FIRE WELL", None),
                   ("soulchamber", "SOUL CHAMBER", None), ("evil_tower", "EVIL TOWER", None),
                   ("outworldspire", "OUTWORLD SPIRE", None)):
    ARENAS[_k] = dict(name=_n, **({"file": _f} if _f else {}))
# Konquest arenas Armageddon also offers in Versus (pselart has a BGS_ picture for each)
for _k, _n in (("kon_jungle4_fa", "BOTAN JUNGLE"), ("kon_icepath_arena", "ARCTIKA"), ("kon_icepalace_arena", "LIN KUEI PALACE"),
               ("kon_firemountain_arena", "FIRE MOUNTAIN"), ("kon_innerspire_arena1", "INNER SPIRE"),
               ("kon_throneroom_fa", "THRONE ROOM"), ("kon_maproom_fa", "MAP ROOM"), ("kon_sk_throneroom_fa", "SHAO KAHN'S THRONE ROOM"),
               ("kon_sk_balcony_fa", "SHAO KAHN'S BALCONY"), ("kon_scorpion_lair_fa", "SCORPION'S LAIR"),
               ("kon_final_battle_fa", "FINAL BATTLE"), ("kon_forest_fa", "FOREST"), ("kon_cave_fa", "CAVE"),
               ("kon_red_cave_fa", "RED CAVE")):
    ARENAS[_k] = dict(name=_n)
# model items the arena's script loads beside BACKGROUND that already sit at their world place (the small breakable
# props need positions from the scripts: not placed yet)
for _k, _m in (("belltower", ["BTW_EXTRAS"]), ("battlearena", ["SKY"]), ("lumbermill", ["SKY"]), ("soulchamber", ["SKY"]),
               ("outworldspire", ["SKY"]), ("hell", ["HEL_HELL_RING"]), ("goros_lair", ["GLR_OUTSIDECELL"])):
    ARENAS[_k]["models"] = _m
# parts parked at the arena's middle that Armageddon's script moves into place (carts, a rock, a table): hidden
ARENAS["wastelands"]["hide_parts"] = (275,)
# Wastelands' lower catapults: parked at the origin, placed by init_lower_catapults (all 4 parts of catapult i at
# lower_catapult_placement_orientations[i] word 4..6, yaw = word 0); fires from wstl_start_level_0/1 (torch_k_pos,
# catapult_locations, bigfire_locations) and skull_fire_locations (y stored + 1000)
_WL_CATS = (((0x130, 0x72, 0x14E, 0x3F), 0.1388, (55.99, -13.61, -9.856)),
            ((0x12F, 0x70, 0x14D, 0x3E), 0.2422, (63.8, -13.61, -5.587)),
            ((0x12E, 0x6F, 0x14C, 0x4F), -0.4377, (62.92, -13.61, 12.29)),
            ((0x12D, 0x6E, 0x14B, 0x4E), -0.3548, (54.0, -13.61, 14.35)))
_pts = lambda ps: " ".join("%g,%g,%g" % p for p in ps)
_WL_TORCH = ((-12.9, 1.605, -11.15), (11.72, 2.279, -9.992), (13.75, 2.023, 9.888), (39.56, -11.59, 11.25), (14.1, 2, -6.9), (14.1, 2, 10))
_WL_CATFIRE = ((-1.495, 1.432, 14.1), (49.47, -12.93, -9.132), (57.61, -12.6, -4.023), (57.28, -13.61, 9.164), (48.89, -12.91, 11.52))
_WL_BIG = ((-29.19, 9.427, 24.89), (-26.4, 6.427, 27.7), (-23.49, 9.427, 20.71))
ARENAS["wastelands"]["ini"] = ARENAS["wastelands"].get("ini", "") + "".join(
    "place   = %x %g %g %g %g\n" % (ids[1], x, y, z, a) for ids, a, (x, y, z) in _WL_CATS) + (   # the base; the rest hangs on it
    "emit    = fire WSTL_BLAST 4 4 16 0.55 0.45 32 %s\n" % _pts(_WL_TORCH) +
    "emit    = ember WSTL_EMBER 4 4 16 0.08 0.08 50 %s\n" % _pts(_WL_TORCH + _WL_CATFIRE) +
    "emit    = fire WSTL_BLAST 4 4 16 0.9 0.35 36 %s\n" % _pts(_WL_CATFIRE) +
    "emit    = smoke WSTL_SMOKE 4 2 8 1.2 0.06 110 %s\n" % _pts(_WL_CATFIRE) +
    "emit    = fire WSTL_BLAST 4 4 16 2.6 0.3 45 %s\n" % _pts(_WL_BIG) +
    "emit    = smoke WSTL_SMOKE 4 2 8 3.0 0.05 140 %s\n" % _pts(_WL_BIG))
ARENAS["lumbermill"]["hide_parts"] = (250,)
ARENAS["battlearena"]["intro_nsb"] = "BATTLEARENA_INTRO_MAIN_NSB"      # the others show its four pits


# Danger zones (the yellow lines): Armageddon's own zone tables (*_deathtrap_info etc.: centre, width, depth, y
# angle; width runs along (cos a, -sin a)) -> arenazone.inc.c trap_zone lines. A death trap kills (edge: he falls;
# hide: crushed in the machine, blood); a level transition (drop) throws him to the other floor and the fight goes
# on there. Armageddon's own cut-scenes for them are not ported.
def zone(kind, cx, cy, cz, w, d, a=0.0, h=6.0, dmg=0.0, name="zone", opts=""):
    return ("trap_zone = %s %.3f %.3f %.3f %.3f %.3f %.3f %.3f %s 0 turn=%.4f %s\n"
            % (kind, cx - w / 2, cz - d / 2, cx + w / 2, cz + d / 2, cy - 0.5, cy + h, dmg, name, -a, opts))


# trap takes (arenazone.inc.c take= / at= / cue= / cam=): MK: Armageddon's own anims of the arena (BGND_ANI_<k>__<name>),
# written as arenas/<file>; sounds = the arena's bank (shipped by TAKE_BANKS), voices = Deception voice numbers
# (voice_map.A2D of the script's plyr_snd_req). Frames and locators come from the arena scripts / NIS (see the notes).
TAKES = {
    "wastelands": {"wl_stairs.mka": "GN_WASTELAND_STAIRTUMBLE_1", "wl_getup.mka": "R_GETUPF_3",
                   "wl_cat_in.mka": "BF_WASTELAND_CATAPULT_1_IN", "wl_cat_loop.mka": "BF_WASTELAND_CATAPULT_1_LOOP",
                   "wl_cat_out.mka": "BF_WASTELAND_CATAPULT_1_OUT"},
}
TAKES.update({
    "battlearena": {"ba_rot.mka": "R_AIR_ROTATE_LOOP_2", "ba_float.mka": "GN_FLOAT_LOOP", "ba_crush.mka": "BF_SLIDE_CRUSH_1",
                    "ba_sland.mka": "BF_DRAGON_SPIKE_LAND_1", "ba_sin.mka": "BF_DRAGON_SPIKE_STRUGGLE_IN",
                    "ba_sloop.mka": "BF_DRAGON_SPIKE_STRUGGLE_LOOP", "ba_sdie.mka": "BF_DRAGON_SPIKE_STRUGGLE_DIE"},
    "lumbermill": {"lm_rot.mka": "R_AIR_ROTATE_LOOP_2", "lm_crush.mka": "BF_SLIDE_CRUSH_1"},
    "outworldspire": {"os_aer.mka": "GN_AERIAL_2B_LOOP", "os_sland.mka": "GN_SPIKE_LAND_1",
                      "os_sloop.mka": "BF_SPIKELAND_CHESS_1_LOOP", "os_sdie.mka": "BF_SPIKELAND_CHESS_1_DIE"},
    "firewell": {"fw_blast.mka": "R_BLASTBACK_2_LOOP", "fw_smash.mka": "GN_SMASHER_1", "fw_lie.mka": "GP_2_1",
                 "fw_aer.mka": "GN_AERIAL_3_LOOP", "fw_ender.mka": "AC_R_ENDER_1"},
    "belltower": {"bt_blast.mka": "R_BLASTBACK_2_LOOP", "bt_fall.mka": "GN_FALL2NEXTLEVEL", "bt_getup.mka": "R_GETUPB_6"},
    "armory": {"ar_rot.mka": "R_AIR_ROTATE_LOOP_2"},
})
TAKE_BANKS = {"wastelands": ["bg_wasteland", "mka_fightfx1=fightfx1"],
              "battlearena": ["bg_battle_arena", "mka_fightfx1=fightfx1"],
              "lumbermill": ["bg_lumber_mill"], "outworldspire": ["bg_outworld", "mka_fightfx1=fightfx1"],
              "firewell": ["bg_fire_well", "mka_fightfx1=fightfx1", "mka_fs_concrete=fs_concrete"],
              "belltower": ["bg_bell_tower"], "armory": ["bg_armory"]}
# frames of the take anims (frame count n: an anim lasts n + 1 ticks), for the cue frames below
TAKE_LEN = {"ba_rot": 32, "ba_float": 40, "ba_crush": 78, "ba_sland": 43, "ba_sin": 71, "ba_sloop": 155, "ba_sdie": 168,
            "lm_rot": 32, "lm_crush": 78, "os_aer": 104, "os_sland": 44, "os_sloop": 155, "os_sdie": 140,
            "fw_blast": 72, "fw_smash": 178, "fw_lie": 214, "fw_aer": 132, "fw_ender": 110,
            "bt_blast": 72, "bt_fall": 49, "bt_getup": 31, "ar_rot": 32}


def take(anims, fly=None, cue=(), extra=""):
    """take=... [fly=ticks,height] cue=...: anims = ["a", "b*3", ...] (stems; with fly the first one loops during the
    flight), cue = [(anim index in the expanded list, frame in it, bank | voice | shake | blood, event)]"""
    seq = []
    for a in anims:
        n, _, r = a.partition("*")
        seq += [n] * int(r or 1)
    start, t = [], 0
    for k, n in enumerate(seq):
        start.append(t)
        t += fly[0] if fly and k == 0 else TAKE_LEN[n] + 1
    out = "take=" + "+".join("%s.mka%s" % (a.partition("*")[0], "*" + a.partition("*")[2] if "*" in a else "") for a in anims)
    if fly:
        out += " fly=%g,%g" % fly
    return (out + " " + extra + " " + " ".join("cue=%d:%s:%d" % (start[k] + f, b, e) for k, f, b, e in cue)).strip()


# Battle Arena (ba_*_deathtrap_sequence): knocked spinning (R_AIR_ROTATE_LOOP_2) over the rim into the corner pit:
# acid / lava = floats (GN_FLOAT_LOOP) and sinks, grinder = BF_SLIDE_CRUSH_1 down between the rollers, spikes = lands
# on the dragon spikes, struggles, dies (left there). Voices 0x31 0x45 0x37 0x1B 0x1C 0x30 0x39 0x3A = 70 102 82 34
# 35 69 88 92; pit surfaces y 2.89 (acid, lava), spike pit floor 2.25
def _ba_pool(x, z, ev):
    return take(["ba_rot", "ba_float*5"], fly=(26, 2.5), extra="at=%g,1.1,%g,0 face sink=1.8 cam=%.2f,3,%.2f" % (x, z, (-x + z) * 0.2033 , (-z - x) * 0.2033),
                cue=[(0, 0, "voice", 70), (1, 0, "bg_battle_arena", ev), (1, 0, "voice", 102), (1, 0, "shake", 2),
                     (3, 0, "bg_battle_arena", 47)])
BA_ACID, BA_LAVA = _ba_pool(12.3, -12.3, 16), _ba_pool(-12.3, 12.3, 24)
BA_GRIND = take(["ba_rot", "ba_crush"], fly=(22, 2.0), extra="at=-9.2,3.5,-9.2,0 face cam=0,3.2,4.9",
                cue=[(0, 0, "voice", 70), (1, 0, "voice", 82), (1, 0, "bg_battle_arena", 38), (1, 20, "voice", 34),
                     (1, 30, "blood", 7), (1, 40, "bg_battle_arena", 38), (1, 40, "bg_battle_arena", 43),
                     (1, 40, "voice", 35), (1, 50, "blood", 0x18), (1, 50, "shake", 3)])
BA_SPIKES = take(["ba_rot", "ba_sland", "ba_sin", "ba_sloop", "ba_sdie"], fly=(26, 3.0), extra="at=12.3,2.25,12.3,0 face",
                 cue=[(0, 0, "voice", 69), (1, 0, "voice", 88), (1, 0, "mka_fightfx1", 55), (1, 0, "blood", 7),
                      (1, 0, "shake", 3), (2, 0, "voice", 92), (4, 0, "mka_fightfx1", 136), (4, 12, "mka_fightfx1", 120)])
# Lumber Mill (lm_chipper_deathtrap_sequence): spun into the chipper, BF_SLIDE_CRUSH_1 into it; voices 70 / 34, sound 30
LM_CHIP = take(["lm_rot", "lm_crush"], fly=(20, 1.5), extra="at=0,0,6.2,0 face",
               cue=[(0, 0, "voice", 70), (1, 0, "voice", 34), (1, 0, "bg_lumber_mill", 30), (1, 30, "blood", 7),
                    (1, 45, "blood", 0x18), (1, 45, "shake", 3)])
# Outworld Spire (os_deathtrap_sequence): GN_AERIAL_2B_LOOP onto the spikes that come up out of the floor, lands,
# struggles (CHESS_1_LOOP), dies; voices 0x31 0x39 0x3E 0x37 = 70 88 96 82, sounds bg_outworld 16, fightfx1 245
OS_SPIKES = take(["os_aer", "os_sland", "os_sloop", "os_sdie"], fly=(22, 2.0), extra="at=0,36,-21,0 face cam=3.5,2.5,3.5",
                 cue=[(0, 0, "voice", 70), (0, 0, "bg_outworld", 16), (1, 0, "voice", 88), (1, 0, "mka_fightfx1", 245),
                      (1, 0, "blood", 7), (1, 0, "shake", 3), (2, 10, "voice", 96), (3, 0, "voice", 82)])
# Fire Well fence (fw_level_transition_sequence): GN_AERIAL_3_LOOP down to the lower floor, lands (AC_R_ENDER_1);
# rollers (fw_roller_fatality_sequence): R_BLASTBACK_2_LOOP into the roller, GN_SMASHER_1 through it, lies (GP_2_1)
FW_FENCE = take(["fw_aer", "fw_ender"], fly=(40, 2.0),
                cue=[(0, 0, "voice", 70), (0, 0, "bg_fire_well", 15), (1, 0, "mka_fightfx1", 250), (1, 0, "shake", 2),
                     (1, 52, "mka_fs_concrete", 6), (1, 52, "shake", 2)])
def _fw_roller(x):
    return take(["fw_blast", "fw_smash", "fw_lie"], fly=(18, 1.5), extra="at=%g,0,20,0 face back" % x,
                cue=[(0, 0, "voice", 69), (1, 0, "bg_fire_well", 44), (1, 60, "bg_fire_well", 48), (1, 60, "voice", 34),
                     (1, 60, "mka_fightfx1", 135), (1, 60, "mka_fightfx1", 235), (1, 60, "blood", 7),
                     (1, 64, "mka_fightfx1", 130), (1, 64, "shake", 4), (1, 70, "blood", 0x18)])
# Bell Tower floors (btw_level_transition / btw_big_bell_transition): blasted back (R_BLASTBACK_2_LOOP) down the
# shaft, GN_FALL2NEXTLEVEL on the floor below, R_GETUPB_6; voices 0x40 / 0x3F = 98 / 97, sounds 20, 33 / 4
def _bt(big):
    return take(["bt_blast", "bt_fall", "bt_getup"], fly=(55 if big else 45, 2.0),
                cue=[(0, 0, "voice", 97 if big else 98), (0, 0, "bg_bell_tower", 20),
                     (1, 0, "bg_bell_tower", 4 if big else 33), (1, 0, "shake", 3)])
# Armory (armory_do_ring_out): spun into the lava (R_AIR_ROTATE_LOOP_2), sinks; voices 0x44 / 0x45 = 101 / 102, sound 12
def _ar(x, z):
    return take(["ar_rot", "ar_rot*3"], fly=(20, 1.5), extra="at=%g,-0.7,%g,0 face sink=1.5" % (x, z),
                cue=[(0, 0, "voice", 101), (1, 0, "bg_armory", 12), (1, 0, "voice", 102), (1, 0, "shake", 2)])


def cues(*c):
    """cues((frame, bank, event), ...) -> 'cue=f:bank:ev ...'"""
    return " ".join("cue=%d:%s:%d" % t for t in c)


# Wastelands gate (wstl_gate_trans): the stair tumble from WASTELAND_STAIRS_80_NSB's locator (21.04, 0, 1.33, -91.97
# deg), then R_GETUPF_3; sounds in the script's order on the tumble's bounces (root height), voices 0x11 / 0x1F /
# 0x20 / 0x23 (Armageddon) = 21 / 38 / 39 / 43
# Wastelands catapults (catapult_fatality): thrown into the bucket (CATAPULT_1_IN), sits (LOOP), flung away (OUT, its
# path replaced by a throw); voices 0x1C 0x0B 0x1D 0x3B 0x3C 0x23 0x39 = 35 13 36 93 94 43 88, sounds 53 (fire), 20 (crash)
WL_CAT = ("take=wl_cat_in.mka+wl_cat_loop.mka*2+wl_cat_out.mka fling=34,9,30 " +
          cues((0, "voice", 35), (20, "voice", 13), (70, "voice", 36), (150, "voice", 93), (157, "bg_wasteland", 53),
               (160, "voice", 94), (200, "shake", 3), (330, "bg_wasteland", 20), (330, "voice", 88)))
WL_GATE = ("take=wl_stairs.mka+wl_getup.mka at=21.04,0,1.33,-91.97 cam=1.2,2.4,4.6 " +
           cues((0, "voice", 21), (0, "bg_wasteland", 5), (17, "bg_wasteland", 6), (27, "mka_fightfx1", 100),
                (42, "bg_wasteland", 57), (55, "bg_wasteland", 60), (82, "bg_wasteland", 59), (99, "bg_wasteland", 58),
                (99, "voice", 38), (114, "bg_wasteland", 60), (125, "mka_fightfx1", 101), (137, "bg_wasteland", 59),
                (137, "voice", 39), (155, "bg_wasteland", 57), (178, "bg_wasteland", 58), (190, "voice", 43)))

ZONES = {
    "battlearena": [zone("edge", 8.75, 3.5, -8.75, 10, 5, 0.7854, name="acid", opts="open blood hide " + BA_ACID),
                    zone("edge", -8.75, 3.5, -8.75, 10, 5, 2.356, name="grinder", opts="open blood hide " + BA_GRIND),
                    zone("edge", -8.75, 3.5, 8.75, 10, 5, 3.927, name="lava", opts="open blood hide " + BA_LAVA),
                    zone("edge", 8.75, 3.5, 8.75, 10, 5, 5.498, name="spikes", opts="open stay " + BA_SPIKES)],
    "lumbermill": [zone("edge", 0, 0, 7.25, 10, 7, name="chipper", opts="open blood hide " + LM_CHIP)],
    "outworldspire": [zone("edge", 0, 36, -19.5, 10, 8, 1.571, name="spikes", opts="open stay " + OS_SPIKES)],
    "firewell": [zone("drop", 0, 7, 10.9, 5, 4.7, h=5, dmg=0.15, name="fence", opts="reach=0.6 to=0,0,16 start=-1.5,18,1.5,18 " + FW_FENCE),
                 zone("edge", -5.5, 0, 21, 5, 3, h=5, name="roller_n", opts="open blood hide " + _fw_roller(-5.5)),
                 zone("edge", 5.5, 0, 21, 5, 3, h=5, name="roller_s", opts="open blood hide " + _fw_roller(5.5))],
    "belltower": [zone("drop", 0, 30, 0, 15, 11, h=8, dmg=0.15, name="bell_shaft", opts="to=0,15,-3 start=-1.5,0,1.5,0 " + _bt(1))] +
                 [zone("drop", cx, 15, cz, 10, 6, h=8, dmg=0.15, name="floor_%d" % i,
                       opts="to=%.2f,0,%.2f start=-1.5,0,1.5,0 %s" % (tx * 0.5, tz * 0.5, _bt(0)))
                  for i, (cx, cz, tx, tz) in enumerate(((-7, -9, -5.8, -7.8), (7, 9, 5.8, 7.8), (0, -11, 0, -10),
                                                        (0, 11, 0, 10), (7, -9, 5.8, -7.8), (-7, 9, -5.8, 7.8)))],
    "armory": [zone("edge", 0, 0, 9, 10.5, 2, h=5, name="lava", opts="open blood hide reach=0.6 " + _ar(0, 10.6)),
               zone("edge", 6.9375, 0, 6.9375, 7.5, 2, 0.7854, h=5, name="lava_e", opts="open blood hide reach=0.6 " + _ar(8.3, 8.3)),
               zone("edge", -6.9375, 0, 6.9375, 7.5, 2, -0.7854, h=5, name="lava_w", opts="open blood hide reach=0.6 " + _ar(-8.3, 8.3))],
    "wastelands": [zone("drop", 12, 0, 1.8, 5, 10, 1.571, h=6, dmg=0.15, name="gate",
                        opts="to=47.5,-14.5,3 start=47.5,4.5,47.5,1.5 " + WL_GATE)] +
                  [zone("edge", cx, cy, cz, 2 * r, 2 * r, h=5, name="catapult",
                        opts="round open hide at=%g,%g,%g,0 face %s" % (cx, cy, cz, WL_CAT))
                   for cx, cy, cz, r in ((-1.7, 0, 12.35, 3.75), (48.75, -14.5, -7.5, 3), (56, -14.5, -3.5, 3),
                                         (56, -14.5, 6, 3), (48.15, -14.5, 10.2, 3))],
}
# floors whose walls are kept (multi-floor arenas): the drop targets
FLOORS = {"firewell": (7, 0), "belltower": (30, 15, 0), "wastelands": (0, -14.5)}


TRAP_ID = 0x77                 # wall volume of a death-trap edge (the other walls are 0x1F)


def collision(pts, trap, y0=-3.0, y1=10.0):
    """Deception collision item: u32 volumes, then per volume {u32 polygons, u32 id, {u32 4, 4 corners}}"""
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    if area > 0:
        pts = pts[::-1]
    vols = {0x1F: [], TRAP_ID: []}
    for i, (x, z) in enumerate(pts):
        u, w = pts[(i + 1) % len(pts)]
        vols[TRAP_ID if trap and trap((x, z), (u, w)) else 0x1F].append(
            struct.pack("<I12f", 4, x, y0, z, x, y1, z, u, y1, w, u, y0, w))
    vols = [(k, v) for k, v in vols.items() if v]
    return struct.pack("<I", len(vols)) + b"".join(struct.pack("<2I", len(v), k) + b"".join(v) for k, v in vols)


def dim_prelit(b, dim):
    """Scale the prelit vertex colours (BGRA after position + packed normal) of every vertex of model item b
    that a mesh with a texture in dim {texture: factor} uses. Armageddon draws the Subway floor much darker than
    its baked colours give in Deception (white pools under every lamp, pale grey elsewhere).
    Geometries are walked with arena_model (the old byte search found only 18 of the floor's 100)."""
    sys.path.insert(0, os.path.join(HERE, "..", "arena"))
    import arena_model
    import mkda_rw
    b = bytearray(b)
    ct, cs, cv = arena_model._hdr(b, 8)
    done = 0
    for t, o, sz, v in mkda_rw.chunks(bytes(b), 20, 20 + cs):
        if t != 0x1A:
            continue
        for gt, go, gs, gv in mkda_rw.chunks(bytes(b), o, o + sz):
            if gt != 0x0F:
                continue
            try:
                g = arena_model.read_geometry(bytes(b), go, gs)
            except ValueError:
                continue
            if g.stride == 68 or not (g.fmt & 8):
                continue
            used = {}
            for mi, strip in g.meshes:
                f = dim.get(g.mats[mi]["tex"]) if mi < len(g.mats) else None
                if f is not None:
                    for k in strip:
                        used[k] = min(f, used.get(k, f))
            if not used:
                continue
            head_end = go - 12 + len(g.head)
            vb = head_end + (-head_end) % 0x80
            co = 12 + (4 if g.fmt & 0x10 else 0)
            for k, f in used.items():
                q = vb + g.stride * k + co
                b[q:q + 3] = bytes(min(255, int(round(c * f))) for c in b[q:q + 3])
            done += 1
    return bytes(b), done


def hide_parts(b, texs, parts=()):
    """Clear the render flag (rpATOMICRENDER 4) of every atomic of model item b whose geometry only uses
    textures in texs, or whose part id (MK atomic extension word 1) is in parts. Armageddon's Subway overhead lights are two copies of one mesh, SB_Overhead_LIT and the
    'off' copy SB_Overhead_DRK that its flicker script shows now and then; we don't run that script, so both
    were drawn in the same place and fought (flickering panels)."""
    sys.path.insert(0, os.path.join(HERE, "..", "arena"))
    import arena_model
    import mkda_rw
    b = bytearray(b)
    ct, cs, cv = arena_model._hdr(b, 8)
    geos, n = [], 0
    for t, o, sz, v in mkda_rw.chunks(bytes(b), 20, 20 + cs):
        if t == 0x1A:
            for gt, go, gs, gv in mkda_rw.chunks(bytes(b), o, o + sz):
                if gt == 0x0F:
                    try:
                        g = arena_model.read_geometry(bytes(b), go, gs)
                        geos.append(set(m["tex"] for m in g.mats))
                    except ValueError:
                        geos.append(set())
        elif t == 0x14:
            sub = mkda_rw.chunks(bytes(b), o, o + sz)
            st = sub[0][1]
            gi = struct.unpack_from("<I", b, st + 4)[0]
            part = None
            if sub[-1][0] == 3:
                for et, eo, es, ev in mkda_rw.chunks(bytes(b), sub[-1][1], o + sz):
                    if et == 0x895302:
                        part = struct.unpack_from("<I", b, eo + 4)[0]
            if (gi < len(geos) and geos[gi] and geos[gi] <= set(texs)) or part in parts:
                struct.pack_into("<I", b, st + 8, struct.unpack_from("<I", b, st + 8)[0] & ~4)
                n += 1
    return bytes(b), n


def sections(d):
    n = struct.unpack_from("<I", d, 0x10)[0]
    return [struct.unpack_from("<4I", d, 0x20 + 16 * i) for i in range(n)]


def proc_words(m, name):
    p = [q for q in m["procs"] if q["name"] == name][0]
    at = p["desc"]
    nf = m["desc"][at + 3]
    return list(struct.unpack_from(">%dI" % (nf * max(1, p["count"])), m["data"], 4 * p["idx"]))


def lights(a, x, name=None):
    """Armageddon light procs -> da_arena light tuples (kind, flag, ?, r, g, b, a | angles...)"""
    out = []
    name = name or x + "_char_lights"
    lst = proc_words(a, name)
    refs = [q for q in a["procs"] if q["name"] == name][0]["refs"]
    for w in lst:
        if not w & 0x80000000:
            continue
        nm = a["procs"][(refs[w & 0x7FFFFFFF] & 0x7FFFFFFF) - 1]["name"]
        v = proc_words(a, nm)
        if v[0] == 1:
            out.append((1, 0, 3, v[3], v[4], v[5], F(1.0)))
        else:
            out.append((3, 1, 1, *v[3:10]))
    return out


def mka_walls(b, floor, keep=None, floors=None):
    """Armageddon collision item -> Deception's: header (0x10 = wall count), then 0x90-byte walls, the first
    0x40 bytes = 4 corners (x, y, z, 1) in the order Deception wants (bottom, top, top, bottom, facing the middle).
    Multi-floor arenas list every floor's walls: only walls reaching the fight floor are kept (keep(i, corners)
    can drop more)."""
    n = struct.unpack_from("<I", b, 0x10)[0]
    quads = []
    fl = sorted(floors or (floor,))
    for i in range(n):
        c = [struct.unpack_from("<3f", b, 0x20 + 0x90 * i + 16 * k) for k in range(4)]
        ys = [q[1] for q in c]
        on = [f for f in fl if min(ys) - 0.5 <= f + 1.0 and max(ys) >= f + 1.0]
        if not on:
            continue
        if keep and not keep(i, c):
            continue
        f = on[0]
        up = [g for g in fl if g > f]                 # not up into the next floor's fight space
        top = min(f + 10.0, up[0] - 0.5) if up else f + 10.0
        dn = [g for g in fl if g < f]
        y0, y1 = max(min(min(ys), f) - 3.0, dn[-1] + 2.5) if dn else min(min(ys), f) - 3.0, max(max(ys) if not up else min(max(ys), up[0] - 0.5), top)
        (x0, _, z0), (x1, _, z1) = c[0], c[3]
        quads.append(struct.pack("<I12f", 4, x0, y0, z0, x0, y1, z0, x1, y1, z1, x1, y0, z1))
    return struct.pack("<I2I", 1, len(quads), 0x1F) + b"".join(quads), len(quads), n


def find_module(d, S):
    """model = the biggest kind-2 section; the arena script = any other section that parses with a *_levels proc"""
    big = max(range(len(S)), key=lambda i: S[i][1] if S[i][3] == 2 else 0)
    for i, s in enumerate(S):                     # the section holding BACKGROUND (Inner Spire's is kind 1)
        try:
            if any(nm == "BACKGROUND" for t, nm, b in gc_sec.items(d[s[0]:s[0] + s[1]])):
                big = i
                break
        except Exception:
            pass
    for i, s in enumerate(S):
        if i == big:
            continue
        try:
            a = mk7.parse(mkx.to_be(d[s[0]:s[0] + s[1]]))
        except Exception:
            continue
        lv = [p["name"] for p in a["procs"] if p["name"].endswith("_levels")]
        if lv:
            a["prefix"] = min(lv, key=len)[:-len("_levels")]
            return big, a
    raise ValueError("no arena script found")


def proc_named(a, suffix):
    names = [p["name"] for p in a["procs"]]
    for n in (a["prefix"] + suffix, a["prefix"] + suffix + "1"):
        if n in names:
            return n
    return min([n for n in names if n.endswith(suffix)], key=len)


def main(mka, art, x, mod, picture=None, log=print):
    cfg = ARENAS.get(x, {})
    fn = cfg.get("file", x)
    d = open(os.path.join(mka, "art", fn + ".ssf"), "rb").read()
    S = sections(d)
    try:
        big, a = find_module(d, S)
    except ValueError:                   # no script of its own (newtown_demo): Katakombs' defaults
        big = max(range(len(S)), key=lambda i: S[i][1] if S[i][3] == 2 else 0)
        a = None
        log("%s: no arena script, default floor / start / lights" % x)
    sec = d[S[big][0]:S[big][0] + S[big][1]]
    stem = "mka_" + x
    col = stem.upper() + "_COL"
    F_ = lambda v: struct.unpack("<I", struct.pack("<f", v))[0]
    lv0 = proc_words(a, proc_named(a, "_levels")) if a else (
        [0, 0, 0, F_(-1.5), F_(1.0), 0, 0, F_(1.5708), 0, F_(1.5), F_(1.0), 0, 0, F_(4.7124)] + [0] * 7 + [F_(0.7), F_(0.7854), F_(1.5708), 0, 0, 0])
    floor = cfg.get("floor", struct.unpack("<f", struct.pack("<I", lv0[0]))[0])
    ents = []
    for t, nm, b in gc_sec.items(sec):
        if t == 6 and "ring" in cfg:     # our own ring (with death-trap edges)
            ents.append((6, col, collision(cfg["ring"], cfg.get("trap"))))
        elif t == 6:                     # Armageddon's own walls
            cb, nk, nall = mka_walls(b, floor, cfg.get("keep_wall"), FLOORS.get(x))
            log("%s: %d of %d walls at floor %.2f" % (x, nk, nall, floor))
            if not nk:                   # none at the fight floor: a plain square ring
                cb = collision(cfg.get("default_ring", [(-9, -9), (9, -9), (9, 9), (-9, 9)]), None)
            ents.append((6, col, cb))
        elif t in (2, 3):
            ents.append((t, nm, mkx.texture(b)))
        elif t == 4 and nm == "BACKGROUND" and (cfg.get("dim") or cfg.get("hide") or cfg.get("hide_parts")):
            if cfg.get("dim"):
                b, n = dim_prelit(b, cfg["dim"])
                log("%s: %d geometries of %s darkened" % (nm, n, ", ".join(cfg["dim"])))
            if cfg.get("hide") or cfg.get("hide_parts"):
                b, n = hide_parts(b, cfg.get("hide", []), cfg.get("hide_parts", ()))
                if n:
                    log("%s: %d parts switched off" % (nm, n))
            ents.append((t, nm, b))
        else:
            ents.append((t, nm, b))
    if not any(e[0] == 6 for e in ents):    # no collision item at all (nis_bgnd)
        ents.insert(0, (6, col, collision(cfg.get("default_ring", [(-9, -9), (9, -9), (9, 9), (-9, 9)]), None)))
    dat = proc_words(a, proc_named(a, "_data")) if a else [0, F_(0.2), F_(400.0)] + [0xFFFFFFFF] * 44
    lv = lv0
    f = lambda w: struct.unpack("<f", struct.pack("<I", w))[0]
    row = {"scroll": [], "thin": [], "near": f(dat[1]), "far": max(f(dat[2]), 600.0), "cam": [f(v) for v in lv[21:24]]}
    ch = lights(a, a["prefix"], proc_named(a, "_char_lights")) if a else []
    log("%s: near %.2f far %.0f cam %s, %d char lights, %d items" % (x, row["near"], f(dat[2]), row["cam"], len(ch), len(ents)))
    tmpl = open(os.path.join(art, "katakombs.ssf"), "rb").read()
    to, ts = struct.unpack_from("<2I", tmpl, 0x30)
    # music (data words 18, 19, 21, 22 = jukebox events, as Deception's words 14..22) and ambience (word 20)
    snd_dir = os.path.join(mka, "sndsxbox")
    music_line = "music   = %s\n" % cfg.get("music", "courtyard")
    if cfg.get("own_music", True) and os.path.isdir(snd_dir):
        import mka_fighter
        import mka_music
        X = mka_fighter.Mka(mka)
        evs = []
        for w in (dat[18], dat[19], dat[21], dat[22]):
            bk, ev = (X.sound(w)[:2] if w not in (0, 0xFFFFFFFF) else (None, -1))
            evs.append((bk, ev))
        bks = {b for b, e in evs if b}
        if len(bks) == 1:
            out_snd = os.path.join(mod, "files", "sndsxbox")
            mname = "mka_music_%d" % evs[0][1]        # Konquest arenas reuse Versus tracks: one bank per track
            if not os.path.exists(os.path.join(out_snd, mname + ".msx")):
                mka_music.cut(snd_dir, bks.pop(), out_snd, mname, [e for b, e in evs])
            music_line = "music   = courtyard\nbank    = 26 %s\n" % mname
            if dat[20] not in (0, 0xFFFFFFFF):
                bk, ev = X.sound(dat[20])[:2]
                try:
                    mka_music.cut(snd_dir, bk, out_snd, stem + "_amb", [ev])
                    music_line += "bank    = 30 %s_amb\n" % stem
                    row["ambient"] = 1
                except ValueError as e:
                    log("%s: ambience %s/%d skipped (%s)" % (x, bk, ev, e))
            log("%s: music %s" % (x, evs))
    mko = da_arena.module(tmpl[to:to + ts], stem + ".sec", col, row, [], ch, x, [])
    import mko_write
    m = mko_write.Module(mko)                       # Armageddon's floor height and start spots (levels record 0)
    lp = [q for q in m.procs if m.name(q[0]).endswith("_levels")][0][2] * 4
    struct.pack_into("<f", m.data, lp, floor)
    for k in range(3, 15):
        struct.pack_into("<I", m.data, lp + 4 * k, lv0[k])
    mko = m.build()
    if not cfg.get("reflect", True):        # data word 28 = background flags (0x620F2C + 0x70); bit 3 = floor reflections
        m = mko_write.Module(mko)
        d = [q for q in m.procs if m.name(q[0]).endswith("_data")][0][2] * 4
        struct.pack_into("<I", m.data, d + 4 * 28, struct.unpack_from("<I", m.data, d + 4 * 28)[0] & ~8)
        mko = m.build()
    if os.environ.get("MKA_TEST_START"):           # test aid: "x1 z1 yaw1 x2 z2 yaw2" start positions
        m = mko_write.Module(mko)
        lv = [q for q in m.procs if m.name(q[0]).endswith("_levels")][0][2] * 4
        v = [float(t) for t in os.environ["MKA_TEST_START"].split()]
        for i, k in enumerate((3, 5, 7, 9, 11, 13)):
            struct.pack_into("<f", m.data, lv + 4 * k, v[i])
        mko = m.build()
    out = da_arena.ssf(tmpl, [(2, da_arena.section(ents)), (2, mko)])
    os.makedirs(os.path.join(mod, "files", "art"), exist_ok=True)
    open(os.path.join(mod, "files", "art", stem + ".ssf"), "wb").write(out)
    os.makedirs(os.path.join(mod, "arenas"), exist_ok=True)
    open(os.path.join(mod, "arenas", x + ".ini"), "w").write(
        "[arena]\nname    = %s\nfile    = art/%s.ssf\nmodule  = %s.mko\nimage   = %s.png\n%s%s"
        % (cfg.get("name", x.replace("_", " ").upper()), stem, stem, x, music_line, cfg.get("ini", "") + "".join(ZONES.get(x, []))))
    models = list(cfg.get("models", []))
    if "SKY" in [nm for t, nm, b in ents if t == 4] and "SKY" not in models:
        models.append("SKY")             # a separate sky dome the script loads (it sits at its world place)
    if models:
        with open(os.path.join(mod, "arenas", x + ".ini"), "a") as fo:
            fo.write("".join("model   = %s\n" % n for n in models))
    for bank in cfg.get("banks", []) + TAKE_BANKS.get(x, []):   # Armageddon's banks are already Deception's format
        dst, src = bank.split("=") if "=" in bank else (bank, bank)       # "mka_fightfx1=fightfx1": shipped renamed
        if not all(os.path.isfile(os.path.join(mka, "sndsxbox", src + e)) for e in (".mbx", ".msx")):
            log("%s: no sound bank %s, the trap stays silent" % (x, src))
            continue
        os.makedirs(os.path.join(mod, "files", "sndsxbox"), exist_ok=True)
        for e in (".mbx", ".msx"):
            open(os.path.join(mod, "files", "sndsxbox", dst + e), "wb").write(
                open(os.path.join(mka, "sndsxbox", src + e), "rb").read())
    if TAKES.get(x):                                        # the arena's own trap anims (BGND_ANI_* items), by name
        raw = open(os.path.join(mka, "art", fn + ".ssf"), "rb").read()
        have = {}
        for o, n, *_ in sections(raw):
            if n > 0x400000:
                continue
            try:
                for t, nm, b in gc_sec.items(raw[o:o + n]):
                    if b and nm.startswith(("BGND_ANI_", "NIS_ANI_")):
                        have.setdefault(nm.split("__", 1)[-1], b)
            except Exception:
                pass
        for afn, nm in TAKES[x].items():
            if nm not in have:
                log("%s: no anim %s" % (x, nm))
                continue
            open(os.path.join(mod, "arenas", afn), "wb").write(mkx.anim(have[nm]))
    for afn, si in cfg.get("trap_anims", {}).items():      # one MKA record each, version byte -> Deception's
        raw = open(os.path.join(mka, "art", fn + ".ssf"), "rb").read()
        S0 = sections(raw)
        z = [b for t, nm, b in gc_sec.items(raw[S0[si][0]:S0[si][0] + S0[si][1]]) if b][0]
        open(os.path.join(mod, "arenas", afn), "wb").write(mkx.anim(z))
    if cfg.get("intro"):                                   # NIS camera shot -> baked per-frame table (mka_nis.py)
        import mka_nis
        cfn, si = cfg["intro"]
        raw = open(os.path.join(mka, "art", fn + ".ssf"), "rb").read()
        S0 = sections(raw)
        z = [b for t, nm, b in gc_sec.items(raw[S0[si][0]:S0[si][0] + S0[si][1]]) if nm.endswith("_NSB")][0]
        open(os.path.join(mod, "arenas", cfn), "wb").write(mka_nis.bake_intro(z))
    if not cfg.get("intro"):                               # camera-only intro shot (*_INTRO_*_NSB)
        import mka_nis
        want = cfg.get("intro_nsb")
        for s0 in S:
            try:
                its = gc_sec.items(d[s0[0]:s0[0] + s0[1]])
            except Exception:
                continue
            hit = [b for t, nm, b in its if nm == want or (not want and nm.endswith("_NSB") and ("INTRO" in nm or nm.endswith("_INTO_NSB")))]
            if hit and mka_nis.camera_block(hit[0]):
                open(os.path.join(mod, "arenas", x + "_intro.cam"), "wb").write(mka_nis.bake_camera(hit[0]))
                with open(os.path.join(mod, "arenas", x + ".ini"), "a") as fo:
                    fo.write("intro   = %s_intro.cam\n" % x)
                log("%s: intro shot" % x)
                break
    if not os.path.exists(os.path.join(mod, "mod.ini")):
        open(os.path.join(mod, "mod.ini"), "w").write(
            "[mod]\nname = Arenas from Armageddon\nversion = 0.2\nauthor = \n"
            "description = Arenas of Mortal Kombat: Armageddon (Xbox), made from your own disc. "
            "To switch off a single one, put a - in front of its .ini file's name in the arenas folder.\n")
    picture = picture or os.path.join(os.path.dirname(os.path.abspath(__file__)), "arena_pics", x + ".png")
    if picture and os.path.exists(picture):
        open(os.path.join(mod, "arenas", x + ".png"), "wb").write(open(picture, "rb").read())
    elif bgs_picture(mka, x, os.path.join(mod, "arenas", x + ".png")):
        log("%s: menu picture from pselart.ssf" % x)


# Armageddon's own arena-select pictures (art/pselart.ssf section 0, 256x128): arena key -> item name
BGS = {"prison": "BGS_PRISON", "goros_lair": "BGS_GOROS_LAIR", "reptiles_lair": "BGS_REPTILESLAIR",
       "evil_tower": "BGS_EVILTOWER", "kon_jungle4_fa": "BGS_KON_JUNGLE4_ARENA", "kon_icepath_arena": "BGS_KON_ICEPATH_ARENA",
       "kon_icepalace_arena": "BGS_KON_ICEPALACE_ARENA", "kon_firemountain_arena": "BGS_KON_FIREMOUNTAIN_ARENA",
       "kon_innerspire_arena1": "BGS_KON_INNERSPIRE_ARENA1", "kon_throneroom_fa": "BGS_KON_THRONEROOM",
       "kon_maproom_fa": "BGS_KON_MAPROOM", "kon_sk_throneroom_fa": "BGS_KON_SK_THRONEROOM",
       "kon_sk_balcony_fa": "BGS_KON_SK_BALCONY", "kon_scorpion_lair_fa": "BGS_KON_SCORPION_LAIR",
       "kon_final_battle_fa": "BGS_KON_FINAL_BATTLE", "kon_forest_fa": "BGS_KON_FOREST", "kon_cave_fa": "BGS_KON_CAVE_ARENA",
       "kon_red_cave_fa": "BGS_KON_RED_CAVE_ARENA"}


def bgs_picture(mka, x, out):
    try:
        import add_special
        import gc_mko
        X = gc_mko.ssf_sections(os.path.join(mka, "art", "pselart.ssf"))
        want = BGS.get(x, "BGS_" + x.upper())
        b = next(b for t, n, b in add_special.sec_items(X[0][1]) if n == want)
        mkx.image(b).convert("RGB").save(out)
        return True
    except Exception:
        return False


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) > 2 and a[2] == "all":     # every arena whose file is there (Deception's own ones are not in ARENAS)
        for k in ARENAS:
            if os.path.exists(os.path.join(a[0], "art", ARENAS[k].get("file", k) + ".ssf")):
                main(a[0], a[1], k, *a[3:])
            else:
                print("%s: no art/%s.ssf, skipped" % (k, ARENAS[k].get("file", k)))
    else:
        main(*a)
