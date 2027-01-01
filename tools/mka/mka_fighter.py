#!/usr/bin/env python3
"""A fighter of MK: Armageddon (Xbox) as a new fighter for MK: Deception.

usage: mka_fighter.py <MK: Armageddon Xbox folder with art/ and sndsxbox/> <deception art dir> <out mod dir> <fighter>
       mka_fighter.py --list

Everything comes from the fighter's own files; FIGHTERS below only says which script belongs to which move.
  body, effects, animations   Armageddon's sections (mkx.py: textures repacked, animation version)
  main module                 his data procs, startup scripts, specials and throw, translated (mk7_conv.py)
  fx module                   his particle effects, translated
  styles                      both fighting styles, translated; record layouts of Baraka's Hung Gar / Tanya's Tonfa
  hit reactions               Deception's own ones where they exist, else his (rows of his own, RX_BASE)
  sounds                      his voice and effect banks, announcer
  second costume              a second pack with the other body, skeleton and cloth
No fatality (Armageddon has none of his own) except where `fatality` says so (mka_extra.py)."""
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("gc", "mkda", "ssf")]
import add_special      # noqa: E402
import gc_mko           # noqa: E402
import gc_sounds        # noqa: E402
import khameleon as kh  # noqa: E402
import voice_map        # noqa: E402
import mk7              # noqa: E402
import mk7_conv         # noqa: E402
import mkda_tex, mkd_model        # noqa: E402
import mko_write        # noqa: E402
import mkx              # noqa: E402
import style_font       # noqa: E402

rows7, proc6, add_rows = kh.rows7, kh.proc6, kh.add_rows

# name, select picture section, name-call sound, voice bank, effect bank, {move name: script}, style names for the labels
# Which script belongs to which input comes from the input tables in Armageddon's executable (0x55D000..0x55F800, one run
# per fighter: {timer id, 0x3000000 | window, function, directions}), NOT from how the names sound.
# air = moves that only work in the air; air2 = {move: its other script in the air}
FIGHTERS = {}


def fighter(key, name, pic, call, voice, bank, moves, styles, **kw):
    FIGHTERS[key] = dict(key=key, name=name, pic=pic, call=call, voice=voice, bank=bank, moves=moves, styles=styles,
                         no=len(FIGHTERS), **kw)


fighter("kai", "KAI", 38, 0x80038, "fighter_kai", "c_kai", {
    "FIRE FROM ABOVE": "kai_upward_fireball", "DOWNWARD FIRE BLAST": "kai_downward_fireball",
    "RENEGADE KICK": "kai_propel_kick", "RISING HEEL": "kai_duckkick",
    "DOWNWARD FIRE BLAST (IN AIR)": "kai_downward_fireball_air"}, ("MOI FAH", "SPIKED CLUB"),
    air=("DOWNWARD FIRE BLAST (IN AIR)",))
fighter("rain", "RAIN", 60, 0x80051, "fighter_rain", "c_rain", {
    "WATER BLAST": "rain_waterjet", "SHOCKING BOLT": "rain_lightning", "MYSTIC VAPORS": "rain_teleport",
    "WINDY FEET": "rain_propel_kick"}, ("ZI RAN MEN", "STORM SWORD"))
fighter("sektor", "SEKTOR", 64, 0x80056, "fighter_sekt", "c_sektor", {
    "UPWARD MISSILE": "sektor_upward_missile", "FLAME ON": "sektor_flame", "CHEST MISSILE": "sektor_forward_missile",
    "ROCKET PUNCH": "sektor_teleport"}, ("KENPO", "PULSEBLADES"), air2={"ROCKET PUNCH": "sektor_teleport_air"})
fighter("stryker", "STRYKER", 74, 0x80060, "fighter_stryk", "c_stryker", {
    "LOW GRENADE": "stryker_low_grenade", "HIGH GRENADE": "stryker_grenade", "UPWARD GUN BLAST": "stryker_gun_angle",
    "GROUND GUN BLAST": "stryker_gun_horizontal", "STUN GUN": "stryker_tazer"}, ("HUA CHUAN", "NIGHTSTICK"))
fighter("jarek", "JAREK", 35, 0x80034, "fighter_jarek", "c_jarek", {
    "LASSO SNATCH": "jarek_whipslam", "TRICKY SWITCH": "jarek_reversalkick", "RHINO STOMP": "jarek_backslam",
    "FLYING LEGS": "jarek_ropestretch"}, ("DRAGON", "KICK AXE"))
fighter("reiko", "REIKO", 61, 0x80052, "fighter_reiko", "c_reiko", {
    "DEVASTATING FLIP KICK": "reiko_spinkick", "ASSASSIN THROWING STARS": "reiko_ninjastar",
    "SHADOW GRAB": "reiko_teleport", "CHARGING PAIN": "reiko_charge"}, ("YING YEUNG", "CRUDE HAMMER"))
fighter("fujin", "FUJIN", 29, 0x8002E, "fighter_fujin", "c_fujin", {
    "AIR FUNNEL": "fujin_lift", "GUSTING CYCLONE": "fujin_spin", "TORNADO WIND": "fujin_projectile",
    "WIND KICK": "fujin_dive_kick"}, ("LUI HE", "DEVASTATOR"), air=("WIND KICK",))
fighter("taven", "TAVEN", 77, 0x80063, "fighter_taven", "c_taven", {
    "INNER FIRE": "hero_projectile", "RING OF HATRED": "hero_groundpound", "GODLY CHARGE": "hero_shoulder",
    "SPEED OF LIGHT": "hero_teleport_attack"}, ("GOLD DRAGON", "DRAKESWORD"))
fighter("shinnok", "SHINNOK", 69, 0x8005A, "fighter_shin", "c_shinnok", {
    "SUMMONED FIEND": "shinnok_shake", "TRICKY PORTAL": "shinnok_teleport",
    "JUDGMENT FIST": "shinnok_projectile"}, ("KUO SHOU", "AMULET STAFF"))
fighter("daegon", "DAEGON", 23, 0x80028, "fighter_daegon", "c_daegon", {
    "ROLLING HATRED": "daegon_roll_uppercut", "RUSHING SHOULDER": "daegon_power_slide",
    "CLOAK OF AVOIDANCE": "daegon_invincible_punch", "FIERY HANDS": "daegon_projectile"}, ("FU JOW PAI", "DRAKESWORDS"))
fighter("sareena", "SAREENA", 63, 0x80054, "fighter_sarena", "c_sareena", {
    "5-STAR KICK": "sareena_kicks", "GUT BUSTER": "sareena_escape_punch", "THROWING KNIFE": "sareena_projectile",
    "SKULL BASH": "sareena_charge"}, ("BA SHAN FAN", "DEMON FANG"))
fighter("meat", "MEAT", 49, 0x80043, "fighter_meat", "c_meat", {
    "HEAD ROLL": "meat_projectile", "MEAT LEG SLIDE": "meat_slide", "BODY MUTILATION": "meat_eye_stretch",
    "FLESH TELEPORT": "meat_teleport"}, ("WRESTLING", "MEAT CLEAVERS"))
fighter("reptile", "REPTILE", 62, 0x80053, "fighter_rept", "c_reptile", {
    "CHAMELEON": "reptile_inviso", "ROLLING SPIKES": "reptile_ball_roll", "ACID SPIT": "reptile_spit",
    "RUNNING SERPENT": "reptile_dash"}, ("PAO CHUI", "KIREHASHI"), swap=True)   # user: Armageddon's alternate is his usual look
fighter("noob", "NOOB", 56, 0x8004A, "fighter_noob", "c_noob", {
    "DARKNESS": "noob_solo_inviso", "TELEPORT GRAB": "noob_teleport", "DARK ASSASSIN": "noob_projectile",
    "BLACK HOLE": "noob_black_hole"}, ("MONKEY", "TROLL HAMMER"))
fighter("smoke", "SMOKE", 72, 0x8005D, "fighter_smoke", "c_smoke", {
    "STINKY CLOUD": "smoke_solo_decoy", "STINKY FINGERS": "smoke_farcloud", "PLAY DEAD": "smoke_teleport",
    "ROBO-PUNCH": "smoke_double_charge", "SMOKEY CUT": "smoke_uppercut"}, ("MI TZU", "JUDO"),
    air2={"SMOKEY CUT": "smoke_uppercut_air"})
fighter("sheeva", "SHEEVA", 68, 0x80059, "fighter_sheeva", "c_sheeva", {
    "UNTAMED FURY": "sheeva_pounds", "DEATH FROM ABOVE": "sheeva_stomp", "FURIOUS STOMP": "sheeva_quake",
    "SEARING BLAST": "sheeva_fireball"}, ("KUATAN", "SHOKAN BLADES"))
fighter("motaro", "MOTARO", 53, 0x80047, "fighter_motaro", "c_motaro", {
    "POWER CHARGE": "motaro_charge_from_standing", "DONKEY KICK": "motaro_donkey_kick", "TELEPORT": "motaro_teleport",
    "MOUNT STANCE": "motaro_crouch"}, ("HORSE",))
fighter("moloch", "MOLOCH", 52, 0x80046, "fighter_moloch", "c_moloch", {
    "POWER BALL": "moloch_projectile", "SUPER CHARGE": "moloch_recharge", "RAGIN ONI": "moloch_leap_forward",
    "BEAST LORD": "moloch_taunt_1", "FURIOUS HOWL": "moloch_taunt_2", "GROUND BASH": "moloch_ground_pound",
    "SUCTION BREATH": "moloch_breathe"}, ("MOLOCH",),
    tail="; the Deadly Alliance Moloch has no pictures of his own\n[art_by_name]\nMOLOCH = HEAD_MKA_MOLOCH BODY_MKA_MOLOCH\n")
fighter("kintaro", "KINTARO", 41, 0x8003B, "fighter_kintro", "c_kintaro", {
    "BREATHE": "kintaro_breathe", "4 ARMED GRAB": "kintaro_grab", "FIERY HANDS": "kintaro_projectile",
    "SHOKAN ROAR": "kintaro_taunt"}, ("TIGER FIST", "SABER TEETH"))
fighter("dragonking", "ONAGA", 57, 0x8004C, "fighter_dking", "c_dragon_king", {
    "DRAGON'S FIRE": "dragon_king_projectile", "JUMPING STOMP": "dragon_king_ground_pound",
    "SLIDING KICK": "dragonking_slide", "DIRTY FACE": "dragon_king_escape", "FLAME BREATH": "dragon_king_fire_blast"},
    ("DRAGON",), head="DRAGONKING",
    tail="; Deception's own Onaga (Unlock NPCs) has no pictures\n[portraits]\n29 = HEAD_MKA_ONAGA\n[bodies]\n29 = BODY_MKA_ONAGA\n")
fighter("mokap", "MOKAP", 51, 0x80045, "fighter_mokap", "c_mokap", {
    "MAGIC LIFT": "mokap_vicinity_grab", "POWER HANDS": "mokap_power_punch", "SWAN KICK": "mokap_swan_kick",
    "LIGHTS, CAMERA, ACTION": "mokap_fireball"}, ("JEET KUNE DO", "WING CHUN"),
    tail="; the Deadly Alliance Mokap has no pictures of his own\n[art_by_name]\nMOKAP = HEAD_MKA_MOKAP BODY_MKA_MOKAP\n")
fighter("cyrax", "CYRAX", 22, 0x80027, "fighter_cyrax", "c_cyrax", {
    "DETONATOR FAR": "cyrax_shoot_bomb", "DETONATOR CLOSE": "cyrax_short_bomb", "FUNKY SPIN KICKS": "cyrax_spin",
    "EXPLODING TELEPORT": "cyrax_teleport", "SLICE AND DICE": "cyrax_slice_and_dice"}, ("NINJITSU", "PULSEBLADES"),
    air2={"EXPLODING TELEPORT": "cyrax_teleport_air"})


# Dec 31 2026: the rest of Armageddon's roster (fighters Deception, Deadly Alliance or the GameCube also have; a
# separate fighter each). Specials from Deception's own tables where the fighter is there (same inputs), else by name.
fighter('ashrah', 'ASHRAH', 4, 0x80022, 'fighter_ashrah', 'c_ashrah', {'HEAVENLY LIGHT': 'ashrah_projectile_upward', 'LIGHTNING BLAST': 'ashrah_projectile_outward', 'SPIN CYCLE': 'ashrah_vertical_spin', "NATURE'S TORPEDO": 'ashrah_horizontal_spin'}, ('CHOU JIAO', 'KRISS'), pname='ASHRAH')
fighter('baraka', 'BARAKA', 5, 0x80023, 'fighter_baraka', 'c_baraka', {'FLYING SHARD': 'baraka_projectile', 'MUTANT BLADES': 'baraka_charge', 'CHOP CHOP BLADES': 'baraka_slash'}, ('SILAT', 'BLADES'), pname='BARAKA')
fighter('boraicho', "BO' RAI CHO", 7, 0x80025, 'fighter_brc', 'c_boraicho', {'PUKE PUDDLE': 'belly_vomit', 'MONKEY FLIPS': 'super_slinky', 'BELLY BASH': 'belly_bump', 'EARTHQUAKE': 'sumo_stomp'}, ('DRUNKEN FIST', 'JOJUTSU'), pname='BORAICHO')
fighter('cage', 'JOHNNY CAGE', 8, 0x80036, 'fighter_cage', 'c_johnnycage', {'SLIDING UPPERCUT': 'cage_splits_uppercut', 'PLASMIC FIREBALL': 'cage_zap', 'SHADOW KICK': 'cage_shadow_kick'}, ('SHORIN RYU', 'NUNCHAKU'), pname='CAGE')
fighter('darrius', 'DARRIUS', 24, 0x8002A, 'fighter_darrius', 'c_darrius', {'TRICKY BLAST': 'cassius_projectile', 'TWISTY KICK': 'cassius_spin', 'CHEST CRUNCHER': 'cassius_dodge_propel', 'TARGET PRACTICE': 'cassius_low_lunge'}, ('GOJU RYU', 'GAUNTLETS'), pname='DARRIUS')
fighter('dairou', 'DAIROU', 25, 0x80029, 'fighter_dairu', 'c_dairu', {'TOMBSTONE DROP': 'dairou_thump', 'STEALTHY SHADOWS': 'dairou_switch_a_roo', 'IRON LEG': 'dairou_leg_projectile'}, ('MI ZONG', 'AUTUMN DAO'), pname='DAIROU')
fighter('ermac', 'ERMAC', 26, 0x8002C, 'fighter_ermac', 'c_ermac', {'MYSTIC FLOAT': 'ermac_hover', 'TELEKINETIC THROW': 'ermac_capture_and_throw', 'HADO-ENERGY': 'ermac_projectile', 'TELE-KINETIC SLAM': 'ermac_opponent_slam'}, ('CHOY LEE FUT', 'AXE'), pname='ERMAC')
fighter('drahmin', 'DRAHMIN', 27, 0x8002B, 'fighter_drahm', 'c_drahmin', {'BALL -O- FLIES': 'drahmin_shoot_flies', 'PROPELLER CLOCK': 'drahmin_propeller', 'RISING UPPERCUT': 'drahmin_uppercut', 'GROUND SMASH': 'drahmin_ground_pound'}, ('HUNG GAR', 'IRON CLUB'), pname='DRAHMIN')
fighter('frost', 'FROST', 28, 0x8002D, 'fighter_frost', 'c_frost', {'GROUND FREEZE': 'frost_ground_zap', 'FROSTY SLIDE': 'frost_super_slide', 'TELEPORTING UPPERCUT': 'frost_teleport', 'ICE PUDDLE': 'frost_ice_puddle'}, ('TONG BEI', 'DAGGERS'), pname='FROST')
fighter('goro', 'GORO', 30, 0x8002F, 'fighter_goro', 'c_goro', {'ULTIMATE FORCE': 'goro_projectile', 'SPINNING SLAPS': 'goro_spin', 'TREMOR POUND': 'goro_groundpound', 'LEAPING STOMP': 'goro_jump'}, ('SHOKAN', 'GAUNTLETS'), pname='GORO')
fighter('havik', 'HAVIK', 31, 0x80030, 'fighter_havik', 'c_havik', {'TORSO SPIN': 'skab_twister_punches', 'DIVING CORPSE': 'skab_face_skrape', 'CRACKLING LEGS PROJECTILE': 'skab_projectile', 'HEAD SNAP': 'skab_neck_sprain', 'CORPSE TAUNT': 'skab_back_krack'}, ('TANG SOO DO', 'MORNING STAR'), pname='HAVIK')
fighter('hotaru', 'HOTARU', 32, 0x80031, 'fighter_hotaru', 'c_hutaro', {'GRASSHOPPER': 'hotaru_kickaru', 'LAVA BURST': 'hotaru_projectile', 'FURY PUNCH AND ESCAPE': 'hotaru_propel', 'QUICK TRICKS': 'hotaru_teleport'}, ('PI GUA', 'NAGINATA'), pname='HOTARU')
fighter('hsuhao', 'HSU HAO', 33, 0x80032, 'fighter_hsu', 'c_hsu_hao', {'THUNDER KLAP': 'hsuhao_klap', 'BOOT KAMP': 'hsuhao_stomp', 'CHARGE UP': 'hsuhao_supercharge', 'BOUNCHING DEATH': 'hsuhao_projectile', 'KRYSTAL LAZER': 'hsuhao_chestbeam'}, ('SUMO', 'SUN MOON'), pname='HSUHAO')
fighter('jade', 'JADE', 34, 0x80033, 'fighter_jade', 'c_jade', {'VANISHING WINDS': 'jade_vertical_spin_teleport', 'BLAZING NITRO KICK': 'shadow_kick', 'RAZOR-RANG': 'jade_projectile_front', 'DODGING SHADOWS': 'jade_ignore_projectiles'}, ('FAN ZI', 'STAFF'), pname='JADE')
fighter('jax', 'JAX', 36, 0x80035, 'fighter_jax', 'c_jax', {'PISTION PUNCHES': 'jax_piston_punch', 'GROUND POUND': 'jax_ground_pound', 'MACHINE GUN': 'jax_fire_gun'}, ('MUAY THAI', 'TONFA'), pname='JAX')
fighter('kabal', 'KABAL', 37, 0x80037, 'fighter_kabal', 'c_kabal', {'RAGING FLASH': 'kabal_dash', 'PLASMA BLAST': 'kabal_laser', "NOMAD'S TOUCH": 'kabal_collide'}, ('SUN BIN', 'HOOKSWORDS'), pname='KABAL')
fighter('kano', 'KANO', 39, 0x80039, 'fighter_kano', 'c_kano', {'INNER RAGE': 'kano_supercharge', 'FIST OF POWER': 'kano_stepback', 'CANNON BALL': 'kano_ball', 'EYE LASER': 'kano_eye_laser'}, ('XING YI', 'KNIVES'), pname='KANO')
fighter('kenshi', 'KENSHI', 40, 0x8003A, 'fighter_kenshi', 'c_kenshi', {'TELEKINETIC SLAM': 'kenshi_opponent_slam', 'TELEKINETIC TOSS': 'kenshi_esp_throw', 'TELEKINETIC PUSH': 'kenshi_esp_push', 'TELE-FLURRY': 'tele_kombo', 'MIND WARP': 'kenshi_teleport'}, ('TAI CHI', 'KATANA'), pname='KENSHI')
fighter('kira', 'KIRA', 42, 0x8003C, 'fighter_kira', 'c_kira', {'BLACK DRAGON BALL': 'kira_ball', 'KISS OF DEATH': 'kira_kiss', 'NIGHTSHADE': 'kira_projectile'}, ('YUAN YANG', 'DRAGON TEETH'), pname='KIRA')
fighter('kitana', 'KITANA', 43, 0x8003D, 'fighter_kit', 'c_kitana', {'PRETTY KICK': 'pretty_kitana_kick', 'FAN LIFT': 'kitana_fan_lift', 'GROUND FAN': 'kitana_projectile', 'PIXIE DUST TELEPORT': 'kitana_vertical_spin_teleport', 'SQUARE WAVE PUNCH': 'kitana_square_wave'}, ('BA GUA', 'STEEL FANS'), pname='KITANA')
fighter('kobra', 'KOBRA', 44, 0x8003E, 'fighter_kobra', 'c_kobra', {'WINDMILL KICK': 'kobra_flaming_axe_kick', 'BURNING FIST': 'kobra_flaming_fist', 'TELE-PUNCH': 'kobra_psych_teleport', 'CHI-BLAST': 'kobra_projectile', 'CROUCHING CHI-BLAST': 'kobra_zap'}, ('KICKBOXING', 'MACHETE'), pname='KOBRA', air2={"TELE-PUNCH": "kobra_psych_teleport_air"})
fighter('kunglao', 'KUNG LAO', 45, 0x8003F, 'fighter_kl', 'c_kunglao', {'WHIRLWIND KICKS': 'air_rotate_kick', 'HAT THROW': 'kunglao_throw_hat', 'WIND TELEPORT': 'kunglao_teleport', 'AIR DIVE KICK': 'angle_kick'}, ('SHAOLIN FIST', 'BROADSWORD'), pname='KUNGLAO', air=("AIR DIVE KICK",))
fighter('limei', 'LI MEI', 46, 0x80040, 'fighter_limei', 'c_limai', {'NOVA BLAST': 'limei_zap', 'CARNIVAL SPIN': 'limei_360_kick', 'FLYING FLURRY': 'air_piston_punches', 'FLIPPING HEEL KICK': 'flip_scissor_kick'}, ('LUI HE BA FA', 'SWORD'), pname='LIMEI')
fighter('liukang', 'LIU KANG', 47, 0x80041, 'fighter_lk', 'c_liukang', {'HIGH DRAGON FIRE': 'liukang_high_projectile', 'LOW DRAGON FIRE': 'liukang_low_projectile', 'FLYING KICK': 'liu_kang_kick', 'FLYING BICYCLE KICK': 'liukang_bike_kicks'}, ('JUN FAN', 'NUNCHAKU'), pname='LIUKANG')
fighter('mavado', 'MAVADO', 48, 0x80042, 'fighter_mav', 'c_mavado', {'GRAPPLE HOOK STRIKE': 'mavado_rope_kick', 'CHANGE SIDES HOOK': 'mavado_rubberband_throw', 'ANGER MANAGEMENT': 'mavado_supercharge', 'LOW GRAPPLE SLIDE': 'mavado_ropestretch', 'ESCAPE GRAPPLE': 'mavado_escape_back'}, ('LONG FIST', 'HOOKSWORDS'), pname='MAVADO')
fighter('mileena', 'MILEENA', 50, 0x80044, 'fighter_mlna', 'c_mileena', {'ROLLING THUNDER': 'mileena_roll', 'SOARING SAI': 'mileena_projectile', 'KICK FROM ABOVE': 'mileena_sky'}, ('MIAN CHUAN', 'SAI'), pname='MILEENA', air2={"KICK FROM ABOVE": "mileena_sky_air"})
fighter('nightwolf', 'NIGHTWOLF', 54, 0x80048, 'fighter_nwolf', 'c_nightwolf', {'SPIRIT ARROW': 'nightwolf_projectile', 'RHINO CHARGE': 'nightwolf_charge', 'LIGHTNING FROM ABOVE': 'nightwolf_summon_lightning', 'REFLECTOR': 'nightwolf_projectile_reflect'}, ('VALE TUDO', 'TOMAHAWKS'), pname='NIGHTWOLF')
fighter('nitara', 'NITARA', 55, 0x80049, 'fighter_nit', 'c_nitara', {'UNICORN KICK': 'nitara_super_leg_slam', 'BLOOD SPIT': 'nitara_spit', 'JUMPING BLOOD SPIT': 'nitara_high_spit', 'AIR BLOOD SPIT ': 'nitara_high_spit_air', 'QUICK ESCAPE': 'nitara_escape'}, ('LEOPARD', 'KAMA'), pname='NITARA', air=("AIR BLOOD SPIT ",))
fighter('quanchi', 'QUAN CHI', 58, 0x8004F, 'fighter_qc', 'c_quanchi', {'MAGNET FORCE': 'quanchi_weapon_steal', 'SKULL TOSS': 'quanchi_zap', 'BODY STOMP': 'quanchi_teleport', 'HEEL SLIDE': 'floor_kick'}, ('ESCRIMA', 'BROADSWORDS'), pname='QUANCHI')
fighter('raiden', 'RAIDEN', 59, 0x80050, 'fighter_raiden', 'c_raiden', {'STATIC TELEPORT': 'raiden_teleport', 'LIGHTNING BOLT': 'raiden_zap', 'SHOCKING TOUCH': 'raiden_reach_shocker', 'FLYING THUNDER GOD': 'raiden_superman'}, ('NAN CHUAN', 'STAFF'), pname='RAIDEN')
fighter('scorpion', 'SCORPION', 65, 0x80055, 'fighter_scorp', 'c_scorpion', {'BLOODY SPEAR': 'scorpion_throw_spear', 'HELLFIRE': 'scorpion_summon_flames', 'BACKFLIP KICK': 'backflip_swan_kick', 'HELLFIRE PUNCH': 'scorpion_teleport_2'}, ('HAPKIDO', 'MUGAI RYU'), pname='SCORPION', air2={"HELLFIRE PUNCH": "scorpion_teleport_2_air"}, spear="BLOODY SPEAR")
fighter('shaokahn', 'SHAO KAHN', 66, 0x80058, 'fighter_kahn', 'c_shao_kahn', {'EXPLOSIVE BLAST': 'shaokahn_laser', 'CHARGING SPIKES': 'shaokahn_shoulder_charge', "EMPEROR'S SHIELD": 'shaokahn_forcefield', 'MYSTIC CHOKE': 'shaokahn_spell', 'RIDICULE': 'shaokahn_taunt'}, ('TAI TZU', 'WRATH HAMMER'), pname='SHAOKAHN', head="SHAO_KAHN")
fighter('shangtsung', 'SHANG TSUNG', 67, 0x80057, 'fighter_st', 'c_shangtsung', {'CLOSE FIRE RING': 'shang_shoot_projectile_close', 'OUTTER FIRE RING': 'shang_shoot_projectile_far', 'SOUL STEAL': 'shang_steal_soul', 'FORWARD FIREBALL': 'shang_forward_fireball', 'MYSTERIOUS MAGIC': 'shang_teleport'}, ('SNAKE', 'STRAIGHT SWORD'), pname='SHANGTSUNG')
fighter('shujinko', 'SHUJINKO', 70, 0x8005B, 'fighter_shuj', 'c_shujinko', {'THROW SPEAR': 'shujinko_throw_spear', 'ICY BREEZE': 'shujinko_projectile', 'FLAMING FIST': 'shujinko_flaming_fist', 'FLYING JINKO': 'shujinko_superman', 'FLIP SCISSOR KICK': 'shujinko_flip_scissor_kick', 'SLIDE': 'shujinko_slide', 'OPPONENT SLAM': 'shujinko_opponent_slam', 'BIKE KICKS': 'shujinko_bike_kicks'}, ('MANTIS', 'KATANA'), pname='SHUJINKO', spear="THROW SPEAR")
fighter('sindel', 'SINDEL', 71, 0x8005C, 'fighter_sindel', 'c_sindel', {'BANSHEE SCREAM': 'sindel_scream', 'STAR SCREAMER': 'sindel_projectile', 'SLIDING FOOT GRAB': 'sindel_slide'}, ('ZHA CHUAN', 'KWAN DO'), pname='SINDEL')
fighter('sonya', 'SONYA', 73, 0x8005F, 'fighter_sonya', 'c_sonya', {'KISS OF DEATH': 'sonya_kiss', 'ARMED FORCES': 'sonya_projectile', 'FACE PLANTER': 'sonya_square_wave', 'FLYING BOOTS': 'sonya_liu_kang_kick'}, ('TAE KWON DO', 'KALI STICKS'), pname='SONYA')
fighter('subzero', 'SUB-ZERO', 75, 0x80061, 'fighter_sz', 'c_subzero', {'ICE CLONE': 'subzero_decoy', 'FREEZE BALL': 'subzero_projectile', 'COLD SHOULDER': 'subzero_propell', 'ICY PILLAR': 'subzero_upblast'}, ('SHOTOKAN', 'KORI BLADE'), pname='SUBZERO', air2={"ICE CLONE": "subzero_air_decoy"})
fighter('tanya', 'TANYA', 76, 0x80062, 'fighter_tanya', 'c_tanya', {'HUMAN CANNON DRILL': 'tanya_drill', 'AIR FIRE BLAST': 'tanya_high_projectile', 'SURGING BLAST': 'tanya_projectile', 'SPLIT FLIP KICK': 'super_leg_slam', 'FIND ME': 'tanya_inviso'}, ('YUE CHUAN', 'TONFA'), pname='TANYA', air2={"AIR FIRE BLAST": "tanya_high_projectile_air"})

# rows of the host's bigger reaction table; from no 22 on above the arena rows 0xBE0.. (table 0x1800 rows)
RX_BASE = lambda f: 0x200 + 0x40 * f["no"] if f["no"] < 22 else 0xC00 + 0x40 * (f["no"] - 22)
# +0 voices, +0x60 effect bank, +0x100 single sounds; 0x3000-0x5BFF is full after no 21, then 0x8000.. (recomp takes ids
# up to 0xFFFF since Dec 31)
SND_BASE = lambda f: 0x3000 + 0x200 * f["no"] if f["no"] < 22 else 0x8000 + 0x200 * (f["no"] - 22)
CLIP_BASE = 32                                       # announcer clips da_names/<n>
GLYPH = {"/": "forward", ":": "back", "{": "down", "(": "up"}
BTN = "XYAB"
AI = {"hi_fast": "hi_fast", "high_fast": "hi_fast", "hi_reach": "hi_reach", "high_reach": "hi_reach",
      "medium": "medium_attack", "medium_attack": "medium_attack", "low": "low", "low_attack": "low",
      "knockdown": "knockdown", "knock_down": "knockdown", "popup": "popup", "pop_up": "popup", "pop_up_attack": "popup",
      "antiair": "antiair", "anti_air": "antiair", "test": "test"}


# ------------------------------------------------------------------ the disc
class Mka:
    """Armageddon's executable tables and shared files"""
    def __init__(self, root):
        self.root = root
        self.x = gc_sounds._Img(os.path.join(root, "default.xbe"), False)
        S = gc_mko.ssf_sections(os.path.join(root, "art", "misc_anims_list.ssf"))
        self.misc = mk7.parse(mkx.to_be(S[0][1]))
        self.common = add_special.sec_items(S[2][1])
        self.rx = [struct.unpack("<6I", self.x.raw(0x56242C + 24 * i, 24)) for i in range(0x1E7)]

    def bank(self, b):
        return self.x.str(self.x.u32(0x568C10 + 0x28 * b + 0x14))

    def sound(self, v):
        """sound id -> (bank name, event, gain, category)"""
        w = self.x.u32(0x56CBE0 + 4 * (v & 0xFFFF))
        return self.bank(v >> 16), w & 0x3FF, ((w >> 13) & 0x7F) / 100.0, w >> 25


class Mkd:
    """Deception's side of the same"""
    def __init__(self, art):
        self.art = art
        x = gc_sounds._Img(os.path.join(art, "..", "default.xbe"), False)
        S = gc_mko.ssf_sections(os.path.join(art, "misc_anims_list.ssf"))
        m = mko_write.Module(S[0][1])
        self.rx = [struct.unpack("<5I", x.raw(0x3A30A0 + 20 * i, 20)) for i in range(0x118)]
        self.rxname = {}
        for i, r in enumerate(self.rx):
            if r[0] == 4 and 0 < r[1] <= len(m.funcs):
                self.rxname.setdefault(m.name(m.funcs[r[1] - 1][0]), []).append(i)
        self.common = {n.split("__", 1)[-1]: i for i, (t, n, b) in enumerate(add_special.sec_items(S[2][1])) if b[:3] == b"MKA"}
        self.sounds = {}
        for i, (b, e, g, c) in enumerate(gc_sounds._table(x, 0x003FDFF0, 0x1C38, 0x003FC490, 163)[0]):
            if b is not None:
                self.sounds.setdefault((b, e), i)
        sec = lambda f, k: gc_mko.ssf_sections(os.path.join(art, f + ".ssf"))[k][1]
        self.hunggar, self.tonfa = mko_write.Module(sec("baraka", 9)), mko_write.Module(sec("tanya", 11))
        self.kitana = gc_mko.ssf_sections(os.path.join(art, "mkda_kitana.ssf"))
        self.main = mko_write.Module(self.kitana[3][1])
        sh = sec("mkda_drahmin", 2)
        self.trail = next(b for t, n, b in add_special.sec_items(sh) if n == "WEAPON_TR")
        # two-ended weapons (nunchaku, staffs: Cage, Jade, Liu Kang, Raiden) have a 28-node trail; the 15-node one
        # made the style's trail bones point past its skeleton (crash 0x1BFE20 at fight load)
        self.trail28 = next(b for t, n, b in add_special.sec_items(sec("liukang", 3)) if n == "WEAPON_TR")


# native reactions: Armageddon row -> Deception row (by their place in the two tables)
RXNAT = {0x13: 3, 0xD: 4, 0xE: 5, 0x14: 0x15, 0x15: 0x16, 0x17: 0x15, 0x16: 0x18, 0x5F: 0x8C, 0x5E: 0x8D, 0x68: 0x51,
         0x67: 0x50, 0x66: 0x55, 0x69: 0x52, 0x95: 0x96, 0x96: 0x97, 0x97: 0x99, 0x3F: 0x32, 0x56: 0x42, 0x137: 0x32,
         0x1B4: 0x32}


def anim_frames(b):
    return struct.unpack_from("<I", b, 0x18)[0]


class Env:
    """what the script converter asks about this fighter"""
    def __init__(self, f, A, D, anims, log):
        self.f, self.A, self.D, self.anims, self.log = f, A, D, anims, log
        self.attr_desc = proc6(D.hunggar, "hunggar_1_attributes")[0]
        self.slot, self.recs = {}, {}              # (kind, item) -> main slot, slot -> record
        self.next_own, self.next_vic = 0, 20
        self.victim = 0                            # converting a script that runs on the opponent
        self.rows, self.rxlines = {}, []
        self.snd, self.sndlines = {}, []
        self.main = None                           # Conv of the main module
        self.misc = None                           # Conv of the shared reaction scripts into the same module
        self.dropped = set()

    # -------------------------------------------- animations
    def record(self, kind, i):
        src = self.anims if kind == "own" else self.A.common
        return mkx.anim(src[i][2])

    def alloc(self, kind, i, vic):
        k = (kind, i, vic)
        if k not in self.slot:
            b = self.record(kind, i)
            if b[:3] != b"MKA":
                self.log("  [anim] item %s %d is empty" % (kind, i))
                return None
            s = None
            if not vic and self.next_own < 20:
                s, self.next_own = self.next_own, self.next_own + 1
            elif self.next_vic < 33:
                s, self.next_vic = self.next_vic, self.next_vic + 1
            elif self.next_own < 20 and not vic:
                s, self.next_own = self.next_own, self.next_own + 1
            if s is None:
                self.log("  [anim] no free slot for %s %d" % (kind, i))
                return None
            self.slot[k] = s
            self.recs[s] = b
        return self.slot[k]

    def own_id(self, kind, i, vic):
        s = self.alloc(kind, i, vic)
        return 0x190 if s is None else 600 + s - 20 if vic else 0x190 + s

    def anim(self, c, v):
        if v >= 0x10000 or v < 300:
            return v
        if v < 600:
            n = self.A.common[v - 300][1].split("__", 1)[-1]
            if n in self.D.common:
                return 100 + self.D.common[n]
            return self.own_id("common", v - 300, bool(self.victim))
        if v < 1000:
            if v - 600 in (58, 59):                # victory
                return 0x190 + v - 600 - 25
            if self.victim:
                self.log("  [anim] %s plays main item %d of the opponent" % (c.where, v - 600))
            return self.own_id("own", v - 600, False)
        if v < 1100:
            return 500 + min(99, v - 1000)        # 1000+k = REACT(k+1) = slot 57+k of the opponent's style; Deception 500+n starts at that slot
        if v < 1700:
            return self.own_id("own", v - 1100, True)
        if v >= 8000:
            return self.own_id("own", v - 8000, bool(self.victim))
        self.log("  [anim] %s: id %d" % (c.where, v))
        return 0x190

    def frames(self, c, v):
        i = v - 600 if 600 <= v < 1000 else v - 1100 if 1100 <= v < 1700 else v - 8000 if v >= 8000 else None
        b = self.record("own", i) if i is not None else self.record("common", v - 300) if 300 <= v < 600 else b""
        return anim_frames(b) if b[:3] == b"MKA" else 20

    # -------------------------------------------- hit reactions
    def new_row(self, fk, height, cls, flags, name):
        """reaction row for a script of our own"""
        row = RX_BASE(self.f) + len(self.rxlines)
        self.rxlines.append("reaction = 0x%X %d %d %d 0x%X    ; %s" % (row, fk, height, cls, flags, name))
        return row

    def rx(self, c, v):
        if v >= len(self.A.rx):
            return v
        if v in self.rows:
            return self.rows[v]
        kind, fn, height, cls, flags, snd = self.A.rx[v]
        name = None
        if kind == 6:
            name = self.A.misc["funcs"][fn - 1]["name"]
            have = self.D.rxname.get(name)
            if have:
                self.rows[v] = min(have, key=lambda j: (bin((self.D.rx[j][4] ^ flags) & 0xFFF).count("1"), abs(j - v)))
                return self.rows[v]
        elif kind != 4:
            r = RXNAT.get(v)
            if r is None:
                r = v if v < 0x100 and self.D.rx[v][:2] != (1, 0x10F870) else 0x1A
                self.log("  [rx] row 0x%x (native %x): Deception row 0x%x" % (v, fn, r))
            self.rows[v] = r
            return r
        row = RX_BASE(self.f) + len(self.rxlines)
        self.rows[v] = row
        self.rxlines.append(None)
        was, self.victim = self.victim, 1
        conv = self.misc if name else self.main
        fk = conv.func(fn)
        self.victim = was
        nm = name or self.main.a["funcs"][fn - 1]["name"]
        self.log("  [rx] row 0x%x -> own script %s" % (v, nm))
        self.rxlines[row - RX_BASE(self.f)] = "reaction = 0x%X %d %d %d 0x%X    ; %s" % (row, fk, height if height < 6 else 0, cls, flags & 0xFFF, nm)
        return row

    # -------------------------------------------- sounds
    def sound(self, c, v):
        if v in (0, 0xFFFFFFFF) or v >= 0xDEAD0000:
            return v
        if v in self.snd:
            return self.snd[v]
        b = v >> 16
        if b >= 0x158 or (v & 0xFFFF) >= 0x25B8:
            return v
        bank, ev, gain, cat = self.A.sound(v)
        if bank == self.f["voice"]:
            r = SND_BASE(self.f) + voice_map.slot(ev)      # voice lines are keyed by Deception's voice index
        elif bank == self.f["bank"]:
            r = SND_BASE(self.f) + 0x60 + ev
        elif (bank, ev) in self.D.sounds:
            r = self.D.sounds[bank, ev]
        else:
            r = SND_BASE(self.f) + 0x100 + len(self.sndlines)
            self.sndlines.append((r, bank, ev, gain, 2))
        self.snd[v] = r
        return r

    # -------------------------------------------- data
    def proc(self, c, k, p, ty, rows):
        if p["name"] == "g_game_info":             # Armageddon's game state: all zero
            z = [0] * 32
            return add_rows(c.m, "ma_game_info", bytes([3, 0, 0, 1, 0, 0, 0, 0]), [[x] for x in z])
        return None

    def load(self, c, i, n, a):
        return None


# ------------------------------------------------------------------ modules
def blank(tmpl):
    m = mko_write.Module(tmpl.build())
    m.funcs, m.code, m.procs = [], bytearray(), []
    m.data, m.names, m.s4c = bytearray(), bytearray(), bytearray(b"\0\0\0\0")
    return m


def deref(a, r):
    """data reference -> proc name"""
    return a["procs"][(r & 0x7FFFFFFF) - 1]["name"]


def find(a, end):
    return next((p["name"] for p in a["procs"] if p["name"].endswith(end) and p["count"]), None)


def names_of(k):
    """section names; the second costume has its own body and animation sections"""
    return lambda s, alt=False: "ma_%s%s%s" % (k, "_alt" if alt else "", s)


def main_module(f, A, D, a, env, log):
    """his main script module"""
    nm = names_of(f["key"])
    m = blank(D.main)
    c = env.main = mk7_conv.Conv(a, m, env, log)
    env.misc = mk7_conv.Conv(A.misc, m, env, log)
    s = lambda x: add_special.add_string(m, x.encode())
    ty7, r7, refs = rows7(a, find(a, "_player_data"))
    r7 = r7[0]
    P = {}
    ml = add_rows(m, nm("_movelist"), proc6(D.main, "mkda_kitana_movelist")[0], [[0] * 6])

    def ref(i):
        if i in P:
            return P[i]
        v = r7[i]
        P[i] = c.proc(refs[v & 0xFFFF] & 0x7FFFFFFF) if v & 0x80000000 else 0
        return P[i]
    for i in (4, 5, 6, 13, 14, 15, 40, 41):
        ref(i)
    styles = add_rows(m, nm("_styles"), proc6(D.main, "mkda_kitana_styles")[0],
                      [[s(nm("_a.mko"))], [s(nm("_b.mko"))], [0]] if len(f["styles"]) > 1 else [[s(nm("_a.mko"))]] * 3)
    art = add_rows(m, nm("_required_art"), proc6(D.main, "mkda_kitana_required_art")[0], [[s("REFLECT")], [0]])
    pfx = add_rows(m, nm("_particles"), proc6(D.main, "mkda_kitana_particles")[0],
                   [[s("fight_fx.mko")], [s("blood_fx.mko")], [s(nm("_fx.mko"))], [0]])
    desc, ty, old = proc6(D.main, "mkda_kitana_player_data")
    d = list(old[0])
    string7 = lambda i: a["s4c"][refs[r7[i] - 1]:].split(b"\0")[0].decode("latin1") if r7[i] else ""
    alt = f["alt"]
    d[1], d[10] = s(nm(".sec")), s(nm(".sec", alt))
    d[3], d[12] = s(nm("_anims.sec")), s(nm("_anims.sec", alt))
    d[19], d[21] = s(nm("_ap.sec")), s(nm("_ap.sec", alt))
    for i in (2, 11, 20, 22):
        d[i] = s(string7(i if alt else {11: 2, 22: 20}.get(i, i))) if string7(i) or not alt else 0
    for i in (4, 5, 6, 13, 14, 15):
        d[i] = ref(i)
    d[7], d[16] = r7[7], r7[16] if alt else r7[7]
    if alt and f.get("swap"):        # costumes exchanged: per-costume fields of main <-> alternate
        for i, j in ((2, 11), (4, 13), (5, 14), (6, 15), (7, 16), (20, 22)):
            d[i], d[j] = d[j], d[i]
    d[0] = (d[0] & ~1) | (r7[0] & 1)    # bit 0 = male, the same in both games (FINISH HIM / HER, 0x1BB900); Kitana's is 0
    d[23] = s(nm("_sh.sec"))
    d[32], d[33], d[39], d[40], d[41] = styles, 0, art, pfx, pfx
    d[43], d[44], d[46] = ref(40), ref(41), ml
    pd = add_rows(m, nm("_player_data"), desc, [d])
    m.s58 = len(m.procs)
    fn = {}
    start = [c.func(r7[i]) if r7[i] else 0 for i in (8, 9, 17, 18)]
    if not alt:
        start[2:] = start[:2]
    for mv, name in f["moves"].items():
        fn[mv] = c.func(name)
    for mv, name in f.get("air2", {}).items():
        fn[mv + " AIR"] = c.func(name)
    throw = c.func(r7[79]) if r7[79] else 0

    def patch(i, v):
        struct.pack_into("<I", m.data, 4 * m.procs[pd - 1][2] + 4 * i, v)
    for i, v in zip((8, 9, 17, 18), start):
        patch(i, v)
    patch(79, throw)
    if f.get("spear"):          # spear fighters: add_spear.py gives him young Shujinko's spear (descs, anims, throw);
        nat = 0                 # Armageddon's own n789 (hang the spear on the hip) would make a second one: no-op 5
        for i in (8, 9, 17, 18):
            fno = struct.unpack_from("<I", m.data, 4 * m.procs[pd - 1][2] + 4 * i)[0]
            if not fno:
                continue
            w = struct.unpack_from("<%dI" % (len(m.code) // 4), m.code)
            p = m.funcs[fno - 1][1]
            while p < len(w) and w[p]:
                if w[p] == 789:
                    struct.pack_into("<I", m.code, 4 * p, 5); nat += 1
                p += 2 + (w[p + 1] & 0xFFFF)
        log("  spear: %d startup n789 calls -> native 5 (add_spear.py adds the spear)" % nat)
    return m, fn, ml


def fx_module(c7, env, log):
    a = mk7.parse(c7)
    m = blank(env.D.main)
    c = mk7_conv.Conv(a, m, env, log)
    main, env.main = env.main, c
    for i, p in enumerate(a["procs"]):
        if p["count"]:
            c.proc(i + 1)
        else:
            log("  [fx] import %s" % p["name"])
    for i in range(len(a["funcs"])):
        c.func(i + 1)
    env.main = main
    m.s58 = len(m.procs)
    return m.build()


def kept(a):
    """script numbers of a style's own attacks (after the shared wake-up and air combat scripts)"""
    last = max([i for i, g in enumerate(a["funcs"]) if g["name"].startswith(("wakeup", "air_", "get_my"))] + [-1])
    return [i + 1 for i in range(last + 1, len(a["funcs"]))]


def style_module(f, A, D, a, other, letter, label_w, tga, env, log):
    """one fighting style -> Deception module <x>_a.mko / <x>_b.mko"""
    nm = names_of(f["key"])
    base = nm("_" + letter)
    cand = [p["name"] for p in a["procs"] if p["name"].endswith("_data") and p["count"] and "cloth" not in p["name"]]
    # the style data has the typedesc 0, 133, 133, 4 (Sub-Zero's Kori Blade also has koriblade_impale_data)
    data = next((n for n in cand if rows7(a, n)[0][:4] == [0, 133, 133, 4]), cand[0])
    ty7, r7, refs = rows7(a, data)
    w7 = r7[0]
    weapon = bool(w7[1] or w7[2])
    t, tp = (D.tonfa, "tonfa_") if weapon else (D.hunggar, "hunggar_")
    m = blank(t)
    c = mk7_conv.Conv(a, m, env, log)
    s = lambda x: add_special.add_string(m, x.encode())
    descs = [0, 0]
    for k in (0, 1):
        if not w7[1 + k]:
            continue
        nd = deref(a, refs[w7[1 + k] & 0xFFFF])
        tyd, rd, rf = rows7(a, nd)
        desc, ty, old = proc6(t, "tonfa_right_desc")
        wd = rd[0][:28]
        for i in (0, 12, 17):
            wd[i] = c.string(rf[rd[0][i] - 1]) if rd[0][i] else 0
        for i in (1, 13, 15, 16):
            wd[i] = c.proc(rf[rd[0][i] & 0xFFFF] & 0x7FFFFFFF) if rd[0][i] & 0x80000000 else 0
        wd[18] = 0
        wd[23] = old[0][23]
        descs[k] = add_rows(m, base + "_%s_desc" % ("right", "left")[k], desc, [wd])
    rowd = proc6(t, tp + "hi_fast")[0]
    P = {}

    def ai(name):
        key = next((v for k, v in sorted(AI.items(), key=lambda q: -len(q[0])) if name.endswith("_" + k)), None)
        if not key:
            return 0
        if key not in P:
            ok = []
            for r in rows7(a, name)[1]:
                e = r.index(0xFFFFFFFF) if 0xFFFFFFFF in r else 0
                if e and all(x < 25 for x in r[:e]):
                    ok.append(r)
            P[key] = add_rows(m, base + "_" + key, rowd, ok + [[0xFFFFFFFF] + [0] * 15])
        return P[key]
    desc, ty, old = proc6(t, tp + "data")
    dw = list(old[0])
    dw[0:7] = [w7[0], descs[0], descs[1], s(tga), label_w, s("%s_label.sec" % base), s(base + "_anims.sec")]
    if not weapon:
        dw[1:3] = old[0][1:3]
    slots = [i for i, x in enumerate(ty) if x == 3][:25]
    slots7 = [i for i, x in enumerate(ty7) if x == 3][:25]
    for i in range(7, slots[0]):
        if ty[i] == 2 and ty7[i - 1] == 2:
            dw[i] = w7[i - 1]
        elif ty[i] == 0x85:
            r = w7[i - 1] if ty7[i - 1] == 0x85 else 0
            dw[i] = ai(deref(a, refs[r & 0xFFFF])) if r & 0x80000000 else 0
    for i in range(slots[-1] + 1, len(ty)):
        if ty[i] in (3, 0x85, 4):
            dw[i] = 0
    K = kept(a)
    num = {k: i + 1 for i, k in enumerate(K)}
    for i, j in zip(slots, slots7):
        if w7[j] not in num:
            log("  [style] %s: button function %s is not one of his own" % (data, a["funcs"][w7[j] - 1]["name"]))
        dw[i] = num.get(w7[j], num[w7[slots7[0]]])
    # data the attacks use goes in front of the attributes (the loader takes the first s58 procs as such)
    data_procs = []
    for k in K:
        for r in a["funcs"][k - 1]["refs"]:
            if r & 0x80000000 and "attributes" not in deref(a, r) and a["procs"][(r & 0x7FFFFFFF) - 1]["count"]:
                data_procs.append(r & 0x7FFFFFFF)
    for k in data_procs:
        c.proc(k)
    add_rows(m, base + "_data", desc, [dw])
    m.s58 = len(m.procs)
    for k in K:                                    # numbers first, so that the buttons and style changes match
        m.funcs.append([m.add_name(a["funcs"][k - 1]["name"]), 0, 0])
        c.F[k] = len(m.funcs)
    okept = {k: i + 1 for i, k in enumerate(kept(other))} if other else {}
    arg = c.arg

    def arg2(nat, i, v):
        if nat == 49:                              # style change inside a combo: function of the other style
            if v not in okept:
                log("  [style] %s: style change to function %d" % (c.where, v))
            return okept.get(v, 1)
        return arg(nat, i, v)
    c.arg = arg2
    for k in K:
        g = a["funcs"][k - 1]
        c.where = g["name"]
        words = c.code(g)
        if g["attr"]:
            m.funcs[c.F[k] - 1][2] = c.proc(g["attr"])
        m.funcs[c.F[k] - 1][1] = len(m.code) // 4
        m.code += struct.pack("<%dI" % len(words), *words)
    if len(m.funcs) != len(K):
        log("  [style] %s: %d extra scripts" % (data, len(m.funcs) - len(K)))
    return m.build()


def style_moves(a, cat):
    """(category, NAME, input) of every attack with a name"""
    out = []
    for k in kept(a):
        g = a["funcs"][k - 1]
        if not g["attr"]:
            continue
        ty, r, refs = rows7(a, a["procs"][g["attr"] - 1]["name"])
        if len(r[0]) < 16 or not r[0][14]:
            continue
        name = a["s4c"][refs[r[0][14] - 1]:].split(b"\0")[0].decode("latin1")
        q = re.search(r"_(\d\w*)$", g["name"])
        if not q or "entry" in g["name"] or "CSC" in g["name"]:
            continue
        inp = []
        for p in re.split(r"to(?=_?[1-4])", q.group(1)):     # "1to2" = combo; not the "to" of "towards"
            z = re.fullmatch(r"_?([1-4])_?(away|towards|toward|up|down|back)?_?", p)
            if not z:
                break
            d = {"away": ":+", "back": ":+", "towards": "/+", "toward": "/+", "up": "(+", "down": "{+"}.get(z.group(2), "")
            inp.append(d + BTN[int(z.group(1)) - 1])
        else:
            if name:
                out.append((cat, name.upper(), ",".join(inp)))
    return out


def special_list(a):
    ty, r, refs = rows7(a, find(a, "_special_movelist"))
    st = lambda v: a["s4c"][refs[v - 1]:].split(b"\0")[0].decode("latin1") if v else ""
    return [(q[0], st(q[1]), st(q[3])) for q in r if q[1]]


def set_movelist(m, idx, moves):
    words = []
    s = lambda t: add_special.add_string(m, t.encode("latin1"))
    for cat, name, inp in moves:
        buf = s(inp)
        if "/" in inp or ":" in inp:               # the game mirrors the arrows there in place (movelist.py)
            buf = len(m.s4c) + 1
            m.s4c += inp.encode("latin1") + b"\0"
            m.s4c += bytes(-len(m.s4c) % 4)
        words += [cat, s(name), 0, s(inp), buf, 0]
    m.set_proc_words(idx, words, len(words) // 6)


# ------------------------------------------------------------------ art
TEXNAME = rb"\x02\x00\x00\x00(.)\x00\x00\x00\xff\xff..([ -~]{3,40})\0"


def trail_nodes(b):
    """frame count of a model item's FrameList"""
    i = b.find(struct.pack("<I", 0x0E))
    while i >= 0:
        if struct.unpack_from("<I", b, i + 12)[0] == 1:
            return struct.unpack_from("<I", b, i + 24)[0]
        i = b.find(struct.pack("<I", 0x0E), i + 4)
    return 0


def trails(sec, tmpl, log, tmpl28=None):
    """Armageddon's weapon trails have no MK material data, and drawing them crashed (0x1EEA89): Deception's
    generic trail mesh with their texture name instead"""
    rep = {}
    for i, (t, n, b) in enumerate(add_special.sec_items(sec)):
        if t != 4 or not n.endswith("_TR"):
            continue
        q = re.search(TEXNAME, b, re.S)
        t2 = tmpl if trail_nodes(b) != 28 else tmpl28
        out = bytearray(t2)
        o = out.find(re.search(TEXNAME, t2, re.S).group(2))
        size = struct.unpack_from("<I", out, o - 8)[0]
        name = q.group(2) if q else b""
        if not name or len(name) >= size:
            log("  trail %s: texture name %r does not fit" % (n, name))
            name = name[:size - 1]
        out[o:o + size] = name + bytes(size - len(name))
        out[0:8] = b[0:8]
        rep[i] = bytes(out)
    for i, (t, n, b) in enumerate(add_special.sec_items(sec)):
        if t in (2, 3) and "TRAIL" in n.upper() and mkda_tex.is_texture(b):
            rep[i] = fade_trail(b)
    return mkd_model.rebuild_section(sec, rep) if rep else sec


def fade_trail(b):
    """Deception adds a trail's colour without looking at its alpha, so its textures fade to black; Armageddon's keep
    the full colour and only fade the alpha, which gave the trail a hard end"""
    q = mkda_tex.decode_mkd(b)
    o, pal = q["pal_off"], bytearray(q["palette"])
    top = max(pal[4 * x + 3] for x in set(q["pixels"])) or 1
    for k in range(256):
        for j in range(3):
            pal[4 * k + j] = min(255, pal[4 * k + j] * pal[4 * k + 3] // top)
    return b[:o] + bytes(pal) + b[o + 1024:]


def split(X):
    """roles of the sections of an Armageddon fighter file"""
    R = dict(body=[], mods=[], anims=[])
    for k, (t, x) in enumerate(X):
        if gc_mko.is_module(x, "<"):
            a = mk7.parse(mkx.to_be(x))
            first = a["procs"][0]["name"]
            if find(a, "_player_data"):
                R["main"] = a
            elif first == "bleedfall_texture" or (first == "blade_flash_emitter" and len(x) == 13312):
                pass                # the shared blood / fight effects (Baraka's own effects also start with
                                    # blade_flash_emitter, so the shared one is told by its size)
            elif any(p["name"].endswith("_data") and p["name"][:-5] + "_data" == p["name"] and rows7(a, p["name"])[0][:4] == [0, 133, 133, 4]
                     for p in a["procs"] if p["count"]):
                R["mods"].append(a)
            else:
                R.setdefault("fx", x)
        else:
            it = add_special.sec_items(x)
            if len(it) > 300:
                R["anims"].append(it)
            elif len(it) > 100:
                R.setdefault("style_anims", []).append(it)
            elif any(n == "COSTUME" for tt, n, b in it):
                R["body"].append(x)
            elif any(n in ("BLOODPATH", "WEAPON_TR") for tt, n, b in it):
                R["sh"] = x         # Sub-Zero / Tanya keep BLOODPATH in the body section
    return R


def put(sec, recs):
    """animation section: shell `sec` with exactly the records `recs` (slot -> MKA)"""
    n = len(add_special.sec_items(sec))
    return mkd_model.rebuild_section(sec, {i: recs.get(i, b"") for i in range(n - 1)})


def build(mka, art, mod, key, log=print):
    f = FIGHTERS[key]
    A, D = Mka(mka), Mkd(art)
    path = lambda s: os.path.join(mka, "art", key + s + ".ssf")
    R = split(gc_mko.ssf_sections(path("")))
    f["alt"] = os.path.isfile(path("_alt"))
    ty, r, refs = rows7(R["main"], find(R["main"], "_styles"))
    order = [R["main"]["s4c"][refs[q[0] - 1]:].split(b"\0")[0].decode("latin1") for q in r if q[0]]
    log("%s: styles %s" % (f["name"], order))
    stem = lambda a: next(rows7(a, p["name"]) for p in a["procs"] if p["name"].endswith("_data") and p["count"]
                          and rows7(a, p["name"])[0][:4] == [0, 133, 133, 4])

    def anims_name(a):
        ty, r, refs = stem(a)
        return a["s4c"][refs[r[0][5] - 1]:].split(b"\0")[0].decode("latin1")
    mods = []
    for o in order:
        k = next((k for k, a in enumerate(R["mods"]) if anims_name(a).split("_anims")[0] == o[:-4]), None)
        if k is None:
            k = next(k for k in range(len(R["mods"])) if k not in [q for q, x in mods])
            log("  style %s: taken by position" % o)
        mods.append((k, R["mods"][k]))
    n_st = len(f["styles"])
    assert len(mods) >= n_st
    env = Env(f, A, D, R["anims"][0], log)
    nm = names_of(key)
    m, fn, ml = main_module(f, A, D, R["main"], env, log)
    fx = fx_module(mkx.to_be(R["fx"]), env, log)
    K = D.kitana
    secs, names = [], []

    def add(name, kind, c):
        names.append("%s %d" % (name, kind))
        secs.append([None, c])
    body = lambda R: [mkx.envmap(mkx.section(x)) for x in R["body"][:2]]
    b = body(R)
    b_alt = body(split(gc_mko.ssf_sections(path("_alt")))) if f["alt"] else None
    if b_alt and f.get("swap"):
        b, b_alt = b_alt, b
    add(nm(".sec"), 1, b[0])
    add(nm("_ap.sec"), 1, b[-1])
    sh = mkx.envmap(mkx.section(R["sh"]))
    if not any(n == "BLOODPATH" for t, n, x in add_special.sec_items(sh)):
        # Sub-Zero / Tanya keep BLOODPATH (+ ALT_) in the body section; the game looks it up in sh_ (crash 0x4BCB3)
        bp = [(t, n, x) for t, n, x in add_special.sec_items(mkx.section(R["body"][0])) if n in ("BLOODPATH", "ALT_BLOODPATH")]
        if bp and not any(n == "BLOODPATH" for t, n, x in bp):
            bp.append((bp[0][0], "BLOODPATH", bp[0][2]))     # Sub-Zero has only an ALT_BLOODPATH
        sh = add_special.sec_append(sh, bp)
        log("  %s copied into the weapon section" % ", ".join(n for t, n, x in bp))
    add(nm("_sh.sec"), 1, trails(sh, D.trail, log, D.trail28))
    at_main = len(secs)
    add(nm(".mko"), 3, None)
    add("blood_fx.mko", 3, K[4][1])
    add("fight_fx.mko", 3, K[5][1])
    add(nm("_fx.mko"), 3, fx)
    moves = []
    labels = []
    for i in range(n_st):
        a = mods[i][1]
        w = stem(a)[1][0]
        tga = "TGA_STYLE_%02d%s" % (f["no"], "AB"[i])
        lab, lw = style_font.write(art, K[9][1], f["styles"][i], tga, bool(w[1] or w[2]))
        labels.append(lab)
        other = mods[1 - i][1] if n_st > 1 else None
        add(nm("_%s.mko" % "ab"[i]), 3, style_module(f, A, D, a, other, "ab"[i], lw, tga, env, log))
        add(nm("_%s_label.sec" % "ab"[i]), 1, lab)
        moves += style_moves(a, i)
    env.main = None
    own = R["main"]
    sp = special_list(own)
    combos = [(c, n, inp) for c, n, inp in sp if c in (0, 1)]   # 0 / 1 = moves of style 1 / 2 (Sareena's STRIKE MASTER)
    specials = [(3, n, inp) for c, n, inp in sp if c not in (0, 1) and (n in fn or inp == "L")]
    for c, n, inp in sp:
        if c not in (0, 1) and n not in fn and inp != "L":
            log("  special %s (%s) left out" % (n, inp))
    set_movelist(m, ml, moves + [x for x in combos if x[1] not in {y[1] for y in moves}] + specials)
    secs[at_main][1] = m.build()
    rec = {33: mkx.anim(env.anims[58][2]), 34: mkx.anim(env.anims[59][2])}
    rec.update(env.recs)
    add(nm("_anims.sec"), 2, put(K[12][1], {i: b for i, b in rec.items() if b[:3] == b"MKA"}))
    add("pz_jax_anims.sec", 2, K[13][1])
    tm = add_special.sec_items(K[15][1])
    for i in range(n_st):
        its = R["style_anims"][mods[i][0]]
        n = min(len(tm) - 1, 78)
        r = {q: mkx.anim(its[q][2]) for q in range(n) if its[q][2][:3] == b"MKA"}
        # slots Deception plays but Armageddon leaves empty (an empty one crashed in 0xFE99D, see bossblaze.py)
        for q, src in ((12, 9), (16, 13)):
            if q not in r and src in r:
                r[q] = r[src]
        for q in range(n):
            if q not in r and tm[q][2][:3] == b"MKA":
                r[q] = tm[q][2]
        add(nm("_%s_anims.sec" % "ab"[i]), 2, put(K[15][1], r))
    sizes = sum(len(c) for (t, c), n in zip(secs, names) if n.endswith(" 3"))
    log("  %d sections, scripts %d bytes, main slots own %d / opponent %d, %d own reactions, %d single sounds" %
        (len(secs), sizes, env.next_own, env.next_vic - 20, len(env.rxlines), len(env.sndlines)))
    assert len(secs) <= 22
    top = kh.top_ssf([[k_of(n), c] for (t, c), n in zip(secs, names)])
    out = os.path.join(mod, "files", "art")
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "mka_%s.ssf" % key), "wb").write(top)
    alt_lines = ""
    if f["alt"]:
        b = b_alt
        s2 = [list(x) for x in secs]
        s2[0][1], s2[1][1] = b[0], b[-1]
        n2 = list(names)
        n2[0], n2[1] = nm(".sec", True) + " 1", nm("_ap.sec", True) + " 1"
        k = names.index(nm("_anims.sec") + " 2")
        n2[k] = nm("_anims.sec", True) + " 2"
        open(os.path.join(out, "mka_%s_alt.ssf" % key), "wb").write(kh.top_ssf([[k_of(n), c] for (t, c), n in zip(s2, n2)]))
        alt_lines = "alt_file = art/mka_%s_alt.ssf\nalt_pack = %s\n" % (key, ", ".join(n2))
    roster(f, A, mod, names, alt_lines, m, fn, specials, env, log)
    if f.get("spear"):          # "GET OVER HERE": the engine picks spear descs / anims by fighter id (add_spear.py)
        sys.path.insert(0, os.path.join(HERE, "..", "editor"))
        import add_spear
        inp = next(i for c, n, i in specials if n == f["spear"])
        q = re.fullmatch(r"((?:[/:{(],?)+)\+([XYAB])", inp)
        ro = os.path.join(mod, "roster.ini")
        keep = "".join(l for l in open(ro).read().splitlines(True) if not l.rstrip().endswith("; " + f["spear"]))
        open(ro, "w").write(keep)
        add_spear.install(os.path.dirname(os.path.dirname(os.path.abspath(mod))), os.path.basename(os.path.abspath(mod)),
                          q.group(2).lower(), ",".join(GLYPH[g] for g in q.group(1) if g in GLYPH), log=log,
                          mdir=os.path.abspath(mod), art=os.path.abspath(art))


def k_of(n):
    return {"1": 1, "2": 2, "3": 3}[n[-1]]


def own_bank(bank):
    """name of a converted bank: never one of Deception's own (the mod's file would replace it for everybody)"""
    d = os.path.join(HERE, "..", "..", "orig", "mkd", "sndsxbox")
    return "ma_" + bank if os.path.isfile(os.path.join(d, bank + ".mbx")) else bank


def one_sound(A, bank, ev, out, k):
    """the first sample of one event -> <out>/<k>_<bank>_<event>.wav"""
    import mkda_audio
    p = os.path.join(A.root, "sndsxbox", bank)
    if not os.path.isfile(p + ".mbx"):
        return False
    d = open(p + ".mbx", "rb").read()
    trk, cmd, emap = struct.unpack_from("<3I", d, 0x18)
    if emap + 2 * ev + 2 > len(d):
        return False
    tr = struct.unpack_from("<h", d, emap + 2 * ev)[0] - 1
    n = [struct.unpack_from("<I", d, trk + 16 * i + 8)[0] for i in range(max(0, tr) + 1)]
    o = cmd + 48 * sum(n[:-1])
    sid = next((struct.unpack_from("<I", d, o + 48 * c)[0] for c in range(n[-1]) if d[o + 48 * c + 8] == 1), None) if tr >= 0 else None
    e = next((e for e in mkda_audio.entries(open(p + ".msx", "rb").read()) if e[0] == sid), None)
    if not e:
        return False
    os.makedirs(out, exist_ok=True)
    mkda_audio.write_wav(os.path.join(out, "%d_%s_%d.wav" % (k, bank, ev)), *mkda_audio.pcm(e))
    return True


def timer_id(m, k):
    """the AI / repeat timer a special sets (native 197): the move is refused while it runs"""
    w = mko_write.function_words(m, k)
    i = 0
    while i < len(w) - 1 and w[i]:
        if w[i] == 197:
            return w[i + 2]
        i += 2 + (w[i + 1] & 0xFFFF)
    return 0


def roster(f, A, mod, names, alt_lines, m, fn, specials, env, log):
    import mkda_audio
    key, base = f["key"], SND_BASE(f)
    clip = CLIP_BASE + f["no"] if f["no"] < 32 else 200 + f["no"] - 32   # 64-199 = editor fighters' calls
    t = """; %s (MK: Armageddon, Xbox), converted by tools/mka/mka_fighter.py from the user's own disc
[fighter]
name = %s
base = 39
file = art/mka_%s.ssf
module = ma_%s.mko
portrait = HEAD_MKA_%s
body = BODY_MKA_%s
styles = %s
voice = %d
win = %d
voice_base = 0x%X
pack = %s
%s""" % (f["name"], f["name"], key, key, f.get("pname", f["name"]), f.get("pname", f["name"]), ", ".join((list(f["styles"]) * 3)[:3] if len(f["styles"]) < 2
                                                                         else f["styles"]), clip, clip, base, ", ".join(names), alt_lines)
    for cat, name, inp in specials:
        if name not in fn:
            continue
        q = re.fullmatch(r"((?:[/:{(],?)+)\+([XYAB])", inp)
        dirs = [GLYPH[g] for g in q.group(1) if g in GLYPH]
        tid = timer_id(m, fn[name])
        if name in f.get("air2", {}):
            t += "air = %s %d %s%s    ; %s\n" % (q.group(2).lower(), fn[name + " AIR"], " ".join(dirs), f.get("window", ""), name)
        t += "%s = %s %d %s%s%s    ; %s\n" % ("air" if name in f.get("air", ()) else "special", q.group(2).lower(), fn[name], " ".join(dirs), f.get("window", ""),
                                                  " id=0x%X" % tid if tid else "", name)
    t += "\n".join(x for x in env.rxlines if x) + "\n"
    t += f.get("extra_lines", "")
    snd = os.path.join(mod, "files", "sndsxbox")
    os.makedirs(snd, exist_ok=True)
    t += "\n; sounds\n[sounds]\n"
    lines = {}
    need = {}
    for bank, at, cat in ((f["voice"], 0, 6), (f["bank"], 0x60, 5)):   # 5 = Deception's fighter-move sounds (2 is MUSIC: it fades the arena music out)
        d = open(os.path.join(A.root, "sndsxbox", bank + ".mbx"), "rb").read()
        need[bank] = 1
        nev = struct.unpack_from("<H", d, 0xC)[0]
        if at == 0:     # voice: Deception's engine asks by ITS index (Sky Temple scream = 70 = Armageddon 49)
            for sid, (_, e) in voice_map.roster_lines(base, bank, nev).items():
                lines[sid] = "%s %d 1.000 %d" % (own_bank(bank), e, cat)
            continue
        for e in range(nev):
            if at + e < 0x100:
                lines[base + at + e] = "%s %d 1.000 %d" % (own_bank(bank), e, cat)
    for k, (r, bank, ev, gain, cat) in enumerate(env.sndlines):     # single sounds of shared banks: as WAV (a bank of the
        if one_sound(A, bank, ev, os.path.join(mod, "audio", "ma_" + key), k):      # same name would replace Deception's)
            lines[r] = "mod:ma_%s %d %.3f %d" % (key, k, gain or 1.0, 5 if cat in (2, 7) else cat)
            log("  sound 0x%X = %s event %d" % (r, bank, ev))
        else:
            log("  sound 0x%X: %s event %d has no sample" % (r, bank, ev))
    for k in sorted(lines):
        t += "0x%X = %s\n" % (k, lines[k])
    t += "\n" + f["tail"] if "tail" in f else ""
    for bank in need:
        for e in (".mbx", ".msx"):
            open(os.path.join(snd, own_bank(bank) + e), "wb").write(open(os.path.join(A.root, "sndsxbox", bank + e), "rb").read())
    ann = os.path.join(mod, "audio", "da_names")
    os.makedirs(ann, exist_ok=True)
    sid = 0x20000000 + (f["call"] & 0xFFF) + 1
    e = next((e for e in mkda_audio.entries(open(os.path.join(A.root, "sndsxbox", "announcr.msx"), "rb").read()) if e[0] == sid), None)
    if e:
        mkda_audio.write_wav(os.path.join(ann, "%d_%s.wav" % (clip, key)), *mkda_audio.pcm(e))
    win_call(A.root, f.get("file", key), f["call"], os.path.join(mod, "audio", "da_wins", "%d_%s.wav" % (clip, key)))
    open(os.path.join(mod, "roster.ini"), "w").write(t)
    open(os.path.join(mod, "mod.ini"), "w").write("""[mod]
name = %s (MK: Armageddon)
author = imported from your own Xbox disc
version = 0.1
description = %s from MK: Armageddon with both costumes, own fighting styles, special moves, throw and voice.
""" % (f["name"].title(), f["name"].title()))
    import mka_select
    mka_select.pictures_x(os.path.join(A.root, "art", "pselart.ssf"), os.path.join(mod, "import"), f.get("head", f.get("pname", f["name"])), f["pic"])


def win_call(root, art, call, out):
    """"<name> wins": in every Armageddon fighter file the player data holds the name-call id and right
    after it the win-call id (Baraka 0x80023, 0x80066); sample = announcr.msx 0x20000001 + (id & 0xFFF)."""
    import mkda_audio
    d = open(os.path.join(root, "art", art + ".ssf"), "rb").read()
    wins = set()
    for m in re.finditer(re.escape(struct.pack("<I", call)), d):
        v = struct.unpack_from("<I", d, m.start() + 4)[0]
        if v >> 12 == 0x80 and v != call:
            wins.add(v)
    if len(wins) != 1:
        print("  no win call found next to 0x%X (%s)" % (call, sorted(wins)))
        return False
    sid = 0x20000001 + (wins.pop() & 0xFFF)
    e = next((e for e in mkda_audio.entries(open(os.path.join(root, "sndsxbox", "announcr.msx"), "rb").read()) if e[0] == sid), None)
    if not e:
        return False
    os.makedirs(os.path.dirname(out), exist_ok=True)
    mkda_audio.write_wav(out, *mkda_audio.pcm(e))
    return True


if __name__ == "__main__":
    if sys.argv[1:] == ["--list"]:
        print("\n".join(FIGHTERS))
    else:
        build(*sys.argv[1:5])
