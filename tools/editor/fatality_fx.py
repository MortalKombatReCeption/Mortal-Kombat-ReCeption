"""Effects for custom fatalities (tools/editor/custom_fatality.py --gore, Animations tab).

They are host op native 52 0xF5 (src/recomp/roster.inc.c rs_gore) and copy what the stock fatalities do:
limb flies off (natives 1416 / 1419), body bursts apart (1457), limb ripped into the performer's hand (1420),
blood_fx.mko effects at a bone (1472; that module is in every fighter pack), blood spray (1452), puddle (1450),
the gameart gore models (natives 1460-1462), the fighter's weapon (1441-1443), own props EDPROP<n> (sh_ models
loaded like n1297 / held by the fake bone matcher 1426; src/recomp/fatprops.inc.c), and the sounds: shared fight sound groups (FUN_001B6940), the victim's / fighter's voice (natives 1432 / 1433 / 176).
"""
import os


BONES = {"head": 0x10, "neck": 0x0D, "chest": 9, "pelvis": 0, "rhand": 0x19, "lhand": 0x18}
FX = [("bdexfs", "Blood burst (fast)"), ("bdexsw", "Blood burst (slow)"), ("bdgp", "Blood glob"),
      ("bdgpck", "Blood glob with chunks"), ("bdsp_4x4", "Blood spurt"), ("bdsp_4x4lg", "Long blood spurt"),
      ("meatchunk", "Meat chunks"), ("meatchunk_explode", "Meat explosion"), ("flesh_explode", "Flesh explosion"),
      ("gusher0", "Gusher"), ("bleedfall", "Blood dripping"), ("bltrlg", "Long blood trail"),
      ("blsplat", "Blood splat on the floor"), ("blsmash", "Blood smash on the floor")]   # same order as rs_gore
FX_NAMES = [n for n, t in FX]
EFFECTS = [   # (key, what the editor shows)
    ("fly", "Limb flies off"), ("explode", "Body bursts"), ("hand", "Limb into hand"),
    ("fx", "Blood effect"), ("spray", "Blood spray"), ("puddle", "Blood puddle"),
    ("snd", "Sound"), ("scream", "Opponent screams"), ("say", "Fighter's voice"),
    ("gore", "Gore model held"), ("gorethrow", "Gore model thrown"), ("gorestick", "Gore model sticks"),
    ("goregone", "Gore model gone"), ("weapon", "Weapon"),
    ("prop", "Own prop held"), ("propthrow", "Own prop thrown"), ("propstick", "Own prop sticks"),
    ("propdrop", "Own prop falls"), ("propgone", "Own prop gone"),
    ("propanim", "Own prop plays a clip"), ("limbanim", "Limb comes off and plays a clip")]
PROP_KINDS = ("gore", "gorethrow", "gorestick", "goregone", "weapon", "prop", "propthrow", "propstick", "propdrop",
              "propgone", "propanim", "limbanim")
# how a prop with joints plays its clip (custom_fatality propanim): free = placed in the fighter's frame as in the
# Blender scene; held = stays on its bone / where it sticks, only its joints move; me / them = a prop from its own
# Blender file: its origin at that fighter's feet, front towards the other one
PROPANIM_TEXT = [("", "free"), (",loop", "free, looping"), (",held", "held"), (",held,loop", "held, looping"),
                 (",them", "at the opponent's feet"), (",them,loop", "at the opponent's feet, looping"),
                 (",me", "at the fighter's feet"), (",me,loop", "at the fighter's feet, looping")]
HOLD_TEXT = [("me@rhand", "in the right hand"), ("me@lhand", "in the left hand"), ("them@chest", "on the opponent's chest"),
             ("them@head", "on the opponent's head"), ("them@pelvis", "on the opponent's pelvis")]
HIT_TEXT = [("chest", "Chest"), ("head", "Head"), ("neck", "Neck"), ("pelvis", "Pelvis")]
WEAPON_TEXT = [("out", "Out (weapon style)"), ("out,left", "Left one out"), ("hide", "Hidden"), ("show", "Shown again"),
               ("stick@chest", "Sticks in the opponent's chest"), ("stick@head", "Sticks in the opponent's head"),
               ("stick@pelvis", "Sticks in the opponent's pelvis"), ("stick@chest,left", "Left one sticks in the chest")]
# shared fight sound groups (table 0x3FC1C0, bank fightfx1, so every fighter has them); named by where the engine
# plays them (0xB neck blood + severed limb bounce, 0xC puddles / bodies hitting the floor, 5 the body-slam reaction,
# 0xD the bloody reaction with its blood spray, 3 knockdown, 7 / 8 / 0xE / 0xF hit impacts)
SND_GROUPS = [(0xB, "Blood squirt"), (0xC, "Blood splat"), (0xD, "Flesh tear"), (5, "Body slam"), (3, "Knockdown"),
              (8, "Heavy hit"), (7, "Hit"), (0xF, "Heavy hit 2"), (0xE, "Hit 2")]
# voice groups (table 0x3FC010: group -> voice numbers; a random one is played); how often the stock fatalities
# make the victim use them: 14 x34, 20 x17, 22 x13, 21 x13, 13 x10; 3 = the engine's pain-when-hit group
VOICE_GROUPS = [(14, "Death scream", (71, 72)), (20, "Agony scream", (34, 35)), (22, "Long scream", (82, 83)),
                (21, "Scream 4", (73, 74)), (13, "Painful groan", (51, 52)), (3, "Pain when hit", (18, 19, 20, 21)),
                (0, "Attack grunt", (1, 2, 3, 4, 5))]
VOICE_ONE = [(70, "Falling scream")]
# game limb numbers = body segments (table 0x3F5A6C: limb -> root bone): 0 head 0x1010, 1 / 2 / 3 right hand /
# forearm / upper arm 0x1019 / 0x1015 / 0x1011, 4 / 5 / 6 the left ones 0x1018 / 0x1014 / 0x100F, 7 / 8 / 9 right
# foot / shin / thigh 0x1008 / 0x1005 / 0x1002, 10 / 11 / 12 the left ones 0x1007 / 0x1004 / 0x1001, 13 pelvis 0x1000,
# 14 upper body 0x1003. A segment comes off with everything below it that is still on.
LIMB_ROOT = [0x1010, 0x1019, 0x1015, 0x1011, 0x1018, 0x1014, 0x100F, 0x1008, 0x1005, 0x1002, 0x1007, 0x1004,
             0x1001, 0x1000, 0x1003]
LIMBS = {"head": 0, "rhand": 1, "rforearm": 2, "rarm": 3, "lhand": 4, "lforearm": 5, "larm": 6, "rfoot": 7,
         "rshin": 8, "rleg": 9, "lfoot": 10, "lshin": 11, "lleg": 12, "torso": 14}
LIMB_TEXT = [("head", "Head"), ("rarm", "Right arm"), ("larm", "Left arm"), ("rforearm", "Right forearm"),
             ("lforearm", "Left forearm"), ("rhand", "Right hand"), ("lhand", "Left hand"), ("rleg", "Right leg"),
             ("lleg", "Left leg"), ("rshin", "Right shin"), ("lshin", "Left shin"), ("rfoot", "Right foot"),
             ("lfoot", "Left foot"), ("torso", "Upper body")]
PART_TEXT = [("neck", "Neck"), ("head", "Head"), ("chest", "Chest"), ("pelvis", "Pelvis"), ("rhand", "Right hand"),
             ("lhand", "Left hand")]
SPRAY_TEXT = [("0x18", "Gush"), ("7", "Spurts"), ("1", "Drops"), ("2", "Splash")]


def details(effect, props=None, prop_clips=None, scene_clips=None):
    """the second choice box of an effect row: [(spec text, shown text)]; props = the fighter's own prop numbers
    (model_tools.fat_props; None = all); prop_clips = {prop: [clip names]} of the props with joints;
    scene_clips = clip names of the fatality's glTF (limb clips)"""
    if effect == "propanim":
        out = [("%d,%s%s" % (n, c, k), "Prop %d plays %s (%s)" % (n, c, t)) for n in sorted(prop_clips or {})
               for c in prop_clips[n] for k, t in PROPANIM_TEXT]
        return out or [("", "No prop with joints yet (Own prop model... with a rigged .glb)")]
    if effect == "limbanim":
        out = [("%s,%s%s" % (k, c, lp), "%s plays %s%s" % (t, c, ", looping" if lp else "")) for k, t in LIMB_TEXT
               for c in (scene_clips or []) for lp in ("", ",loop")]
        return out or [("", "The fatality's glTF has no clips")]
    gm = [(k, t) for k, t in GORE_MODELS]
    pn = [(str(n), "Prop %d" % n) for n in (sorted(props) if props is not None else range(PROP_MAX))] or \
        [("0", "Prop 0 (no model yet: Own prop model...)")]
    if effect == "gore":
        return [("%s,%s" % (k, h), "%s %s" % (t, ht)) for k, t in gm for h, ht in HOLD_TEXT]
    if effect in ("gorethrow", "goregone"):
        return gm
    if effect == "gorestick":
        return [("%s@%s" % (k, h), "%s into the opponent's %s" % (t, ht.lower())) for k, t in gm for h, ht in HIT_TEXT]
    if effect == "weapon":
        return WEAPON_TEXT
    if effect == "prop":
        return [("%s,%s" % (k, h), "%s %s" % (t, ht)) for k, t in pn for h, ht in HOLD_TEXT]
    if effect in ("propthrow", "propstick"):
        return [("%s@%s" % (k, h), "%s %s the opponent's %s" % (t, "at" if effect == "propthrow" else "into", ht.lower()))
                for k, t in pn for h, ht in HIT_TEXT]
    if effect in ("propdrop", "propgone"):
        return pn
    if effect == "fly":
        return LIMB_TEXT
    if effect == "hand":
        return [("%s,%s" % (k, side), "%s into the %s hand" % (t, side)) for k, t in LIMB_TEXT
                for side in ("right", "left")]
    if effect == "fx":
        return [("%s@%s" % (n, p), "%s at the %s" % (t, pt.lower())) for n, t in FX for p, pt in PART_TEXT]
    if effect == "spray":
        return [("%s@%s" % (b, p), "%s at the %s" % (t, pt.lower())) for b, t in SPRAY_TEXT for p, pt in PART_TEXT]
    if effect == "puddle":
        return PART_TEXT
    if effect == "snd":
        return [("%d" % g, t) for g, t in SND_GROUPS]
    if effect in ("scream", "say"):
        return [("g%d" % g, t) for g, t, v in VOICE_GROUPS] + [("%d" % k, t) for k, t in VOICE_ONE] + \
            [("%d" % k, "Voice %d" % k) for k in range(92) if k not in dict(VOICE_ONE)]
    return [("", "-")]


# gameart gore models (pool 0x20007 + k, always loaded; docs/FATALITY_PROPS.md)
GORE_MODELS = [("drumstick", "Thigh"), ("heart", "Heart"), ("kidney", "Kidney"), ("liver", "Liver"),
               ("meat_large", "Big meat chunk"), ("meat_medium", "Meat chunk"), ("meat_small", "Small meat chunk"),
               ("ribcage", "Ribcage"), ("stomach", "Stomach"), ("tstar", "Throwing star")]
GORE_GAMEART = ["DRUMSTICK", "HEART2", "KIDNEY", "LIVER", "MEAT_LARGE", "MEAT_MEDIUM", "MEAT_SMALL", "RIBCAGE2",
                "STOMACH", "TSTAR"]
GORE_IDX = {k: i for i, (k, t) in enumerate(GORE_MODELS)}
PROP_MAX = 8            # own props EDPROP0..7 in the fighter's sh_ section

SFX_GROUPS = 0x003FC1C0      # sound group g = {u32 list, u32 count}: game sound ids (FUN_001B6940 picks one)


def sound_file(game, f, effect, detail, tmp, pick=None):
    """a playable file for a sound row: snd = one sound of the game's group, say / scream = that voice of
    fighter f (in the game a scream is the opponent's own voice). Returns the path or None."""
    import random
    import audio
    G = audio.Game(game)
    if effect == "snd":
        g = int(detail)
        lst, n = G.xbe.u32(SFX_GROUPS + 8 * g), G.xbe.u32(SFX_GROUPS + 8 * g + 4)
        ids = [G.xbe.u32(lst + 4 * i) for i in range(n)]
        if not ids:
            return None
        sid = ids[pick % len(ids)] if pick is not None else random.choice(ids)
        s = audio.Sound("g%d_%x" % (g, sid), "", G.resolve(sid))
    elif effect in ("say", "scream"):
        vs = voices_of(detail)
        if not vs or f is None:
            return None
        k = vs[pick % len(vs)] if pick is not None else random.choice(vs)
        s = next((x for x in audio.fighter_sounds(game, f, G) if x.key == k), None)
        if s is None:
            return None
    else:
        return None
    os.makedirs(tmp, exist_ok=True)
    return audio.sound_wav(G, s, os.path.join(tmp, "fx_%s.wav" % s.key))


def voices_of(detail):
    """the voice numbers a scream / say detail may play"""
    if detail.startswith("g"):
        return next((list(v) for g, t, v in VOICE_GROUPS if "g%d" % g == detail), [])
    return [int(detail)] if detail.isdigit() else []


def row_spec(when, effect, detail):
    """one effect row -> custom_fatality --gore text ("floor" or a frame number for when)"""
    if effect in PROP_KINDS:
        what = "%s:%s" % (effect, detail or details(effect)[0][0])
    elif effect == "fly":
        what = detail or "head"
    elif effect == "explode":
        what = "explode"
    elif effect == "hand":
        what = "hand:" + (detail or "head,right")
    elif effect == "fx":
        what = "fx:" + (detail or FX_NAMES[0] + "@neck")
    elif effect == "spray":
        bits, _, part = (detail or "0x18@neck").partition("@")
        what = "spray@%s,%s" % (part, bits)
    elif effect in ("snd", "scream", "say"):
        what = "%s:%s" % (effect, detail or ("11" if effect == "snd" else "g14"))
    else:
        what = "puddle@" + (detail or "chest")
    return "%s:%s" % (when, what)


def parse_spec(spec):
    """--gore text -> [(when, effect, detail)] for the editor's rows (rows it can't show are skipped)"""
    rows = []
    for part in [x.strip() for x in (spec or "").split(";") if x.strip()]:
        when, _, what = part.partition(":")
        kind = what.split(":")[0].split("@")[0].split(",")[0].strip().lower()
        if kind in PROP_KINDS:
            rows.append((when, kind, what.split(":", 1)[1] if ":" in what else ""))
        elif kind == "explode":
            rows.append((when, "explode", ""))
        elif kind == "hand":
            v = what.split(":", 1)[1].split(",")
            rows.append((when, "hand", "%s,%s" % (v[0], v[1] if len(v) > 1 and v[1] in ("left", "right") else "right")))
        elif kind == "fx":
            d = what.split(":", 1)[1]
            rows.append((when, "fx", d if "@" in d else d + "@neck"))
        elif kind == "spray":
            p = what.split("@", 1)[1] if "@" in what else "neck"
            part_, _, bits = p.partition(",")
            rows.append((when, "spray", "%s@%s" % (bits or "0x18", part_ or "neck")))
        elif kind in ("snd", "scream", "say"):
            rows.append((when, kind, what.split(":", 1)[1] if ":" in what else ""))
        elif kind == "puddle":
            rows.append((when, "puddle", what.split("@", 1)[1] if "@" in what else "chest"))
        elif kind in LIMBS:
            rows.append((when, "fly", kind))
    return rows
