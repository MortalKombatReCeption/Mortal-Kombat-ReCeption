#!/usr/bin/env python3
"""Animation extractor: the game's own animations -> glTF (.glb) on a fighter's model, to edit them in Blender and
bring them back (Animations tab: replace an animation, the grab, a fatality, the victory pose).

  anim_extract.py list <game> <fighter.ssf>
  anim_extract.py export <game> <fighter.ssf> <out.glb> <source>:<section>:<item>[,...]
  anim_extract.py pair <game> <fighter.ssf> <out.glb> <source>:<section>:<item> <source>:<section>:<item> [--distance m]
  anim_extract.py template <game> <out.glb> [<a.ssf> <b.ssf> [<a name> <b name> [<distance>]]]
                  two fighters in their rest pose facing each other (default Scorpion + Sub-Zero, 1.3 m): a
                  starting file for two-person clips

Sources ("groups"):
  own     the fighter's pack (its main, style, fatality, puzzle ... animation sections, by section name)
  shared  orig/mkd/art/misc_anims_list.ssf: the animations every fighter shares (hit reactions, falls, get-ups,
          turns; section 2) and the Konquest / kata poses (section 1)
  fatal   orig/mkd/art/fatalityanims.ssf: the fatalities' own sections (48; slot 1 / 2 usually the performer /
          the victim, FT_R_* = the victim's, *_CAM = the camera, *_2plyr_start = the start pose)
Every animation uses the standard bone numbering (0-25 = the body), so any of them plays on any fighter's model
through its `*_bones` table; extra bones (tails, capes) only move in the fighter's own animations.

`pair` writes a two-person file: the fighter's skin plays the first animation, a second copy of the model (skin
"opponent", nodes "opponent:bone_<id>") plays the second one, its pelvis starting `distance` m in front (+z),
facing him (default: from the section's *_2plyr_start record, else 1.3 m; the victim animations' own root offset
is taken into account). That is the layout the custom grab / fatality
import reads back (`--paired opponent`).
"""
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mkd_anim     # noqa: E402  (sets up the tool paths)
import ces          # noqa: E402

SHARED = "misc_anims_list.ssf"
FATAL = "fatalityanims.ssf"
SHARED_LABEL = {1: "Konquest / kata poses", 2: "Hit reactions, falls, get-ups"}


def _art(game):
    return os.path.join(game, "orig", "mkd", "art")


def _clean(n):
    return n.split(".")[0]


class Group:
    """one animation section: key (source, section), label, [(item, Anim)]"""

    def __init__(self, source, sec, label, anims):
        self.source, self.sec, self.label, self.anims = source, sec, label, anims

    @property
    def key(self):
        return "%s:%d" % (self.source, self.sec)


def _sections(data, source, names=None, label=None):
    by = {}
    for si, ii, an in mkd_anim.anims_in(data):
        by.setdefault(si, []).append((ii, an))
    out = []
    for si in sorted(by):
        if label:
            lab = label(si, by[si])
        elif names and si < len(names):
            lab = names[si]
        else:
            lab = "section %d" % si
        out.append(Group(source, si, lab, by[si]))
    return out


def _fat_label(si, anims):
    for ii, an in anims:            # the first animation that is not the start pose names the fatality
        n = _clean(an.name)
        if "2pl" not in n.lower():
            return "%s (%d)" % (n, len(anims))
    return "fatality section %d" % si


def groups(game, fighter_ssf, section_names=None, fdata=None):
    """[Group] of everything the extractor offers for this fighter"""
    out = _sections(fdata if fdata is not None else open(fighter_ssf, "rb").read(), "own",
                    [n for n, t in section_names] if section_names else None)
    p = os.path.join(_art(game), SHARED)
    if os.path.exists(p):
        out += _sections(open(p, "rb").read(), "shared",
                         label=lambda si, a: "Shared: %s" % SHARED_LABEL.get(si, "section %d" % si))
    p = os.path.join(_art(game), FATAL)
    if os.path.exists(p):
        out += _sections(open(p, "rb").read(), "fatal", label=lambda si, a: "Fatality: " + _fat_label(si, a))
    return out


def _source_data(game, fighter_ssf, source, cache):
    if source not in cache:
        path = fighter_ssf if source == "own" else os.path.join(_art(game), SHARED if source == "shared" else FATAL)
        cache[source] = open(path, "rb").read()
    return cache[source]


def pick(game, fighter_ssf, ref, cache=None):
    """'<source>:<section>:<item>' -> Anim"""
    cache = {} if cache is None else cache
    src, si, ii = ref.split(":")
    si, ii = int(si), int(ii)
    d = _source_data(game, fighter_ssf, src, cache)
    n = ces.nested_items(ces.top_chunks(d)[si][1])
    b = n[1][ii][2]
    if b[:4] != b"MKA\x03":
        raise SystemExit("%s is not an animation" % ref)
    return mkd_anim.Anim(b)


def start_distance(game, sec):
    """metres between the fighters at the start of fatality section `sec` (its *_2plyr_start record: type-7 key
    {u16 frame, s16 x, y, z mm, ...}), or None"""
    p = os.path.join(_art(game), FATAL)
    try:
        d = open(p, "rb").read()
        items = ces.nested_items(ces.top_chunks(d)[sec][1])[1]
    except Exception:
        return None
    for t, x, b in items:
        if b[:4] != b"MKA\x03" or b"2pl" not in b[4:24].lower():
            continue
        an_n = struct.unpack_from("<I", b, 0x1C)[0]
        tab = [struct.unpack_from("<3I", b, 0x3C + 12 * i) for i in range(an_n + 1)]
        for i, (ty, bone, o) in enumerate(tab[:-1]):
            if ty == 7 and tab[i + 1][2] - o >= 8:
                fr, x_, y_, z_ = struct.unpack_from("<H3h", b, o)
                dist = math.hypot(x_, z_) / 1000.0
                if 0.3 < dist < 5.0:
                    return dist
    return None


def _unique(names):
    seen, out = {}, []
    for n in names:
        k = n
        i = 2
        while k in seen:
            k = "%s_%d" % (n, i)
            i += 1
        seen[k] = 1
        out.append(k)
    return out


def export(game, fighter_ssf, out, refs, log=print):
    """one .glb: the fighter's model with every animation in refs as a clip"""
    import gltf_io
    import mkd_geo
    data = open(fighter_ssf, "rb").read()
    body = mkd_geo.Body(data)
    cache = {"own": data}
    anims = [pick(game, fighter_ssf, r, cache) for r in refs]
    names = _unique([_clean(a.name) for a in anims])
    gltf_io.export_body(body, out, os.path.basename(fighter_ssf), anims=list(zip(names, anims)),
                        bones_table=mkd_anim.bones_table(data))
    log("wrote %s: %d animations (%s)" % (out, len(anims), ", ".join(names[:6]) + (" ..." if len(names) > 6 else "")))
    return out


# ------------------------------------------------------------------ two-person files
def _merge(a, ab, b, bb, dist, a_name="fighter", b_name="opponent", a_prefix=None):
    """glTF document a + document b (b's nodes renamed <b_name>:<name>, under a node `dist` m along +z, turned
    to face -z), animations with the same name joined; -> (doc, binary). a_prefix renames a's nodes too."""
    pad = (-len(ab)) % 4
    base = len(ab) + pad
    binary = ab + b"\0" * pad + bb
    off = {k: len(a.get(k, [])) for k in ("nodes", "meshes", "skins", "accessors", "bufferViews", "materials",
                                           "images", "textures", "samplers")}
    doc = {k: v for k, v in a.items()}
    for k in ("nodes", "meshes", "skins", "accessors", "bufferViews", "materials", "images", "textures", "samplers"):
        doc[k] = list(a.get(k, []))
    for v in b.get("bufferViews", []):
        v = dict(v)
        v["byteOffset"] = v.get("byteOffset", 0) + base
        v["buffer"] = 0
        doc["bufferViews"].append(v)
    for x in b.get("accessors", []):
        x = dict(x)
        if "bufferView" in x:
            x["bufferView"] += off["bufferViews"]
        doc["accessors"].append(x)
    for im in b.get("images", []):
        im = dict(im)
        if "bufferView" in im:
            im["bufferView"] += off["bufferViews"]
        doc["images"].append(im)
    for t in b.get("textures", []):
        t = dict(t)
        if "source" in t:
            t["source"] += off["images"]
        if "sampler" in t:
            t["sampler"] += off["samplers"]
        doc["textures"].append(t)
    doc["samplers"] += list(b.get("samplers", []))
    for m in b.get("materials", []):
        m = json_copy(m)
        for k in ("baseColorTexture", "metallicRoughnessTexture"):
            t = m.get("pbrMetallicRoughness", {}).get(k)
            if t:
                t["index"] += off["textures"]
        for k in ("normalTexture", "occlusionTexture", "emissiveTexture"):
            if k in m:
                m[k]["index"] += off["textures"]
        doc["materials"].append(m)
    for me in b.get("meshes", []):
        me = json_copy(me)
        me["name"] = b_name.lower().replace("-", "") + "_" + me.get("name", "body")
        for p in me.get("primitives", []):
            p["attributes"] = {k: v + off["accessors"] for k, v in p["attributes"].items()}
            if "indices" in p:
                p["indices"] += off["accessors"]
            if "material" in p:
                p["material"] += off["materials"]
        doc["meshes"].append(me)
    for n in b.get("nodes", []):
        n = json_copy(n)
        n["name"] = b_name.lower().replace("-", "") + ":" + n.get("name", "node")
        if "children" in n:
            n["children"] = [c + off["nodes"] for c in n["children"]]
        if "mesh" in n:
            n["mesh"] += off["meshes"]
        if "skin" in n:
            n["skin"] += off["skins"]
        doc["nodes"].append(n)
    for s in b.get("skins", []):
        s = json_copy(s)
        s["joints"] = [j + off["nodes"] for j in s["joints"]]
        if "skeleton" in s:
            s["skeleton"] += off["nodes"]
        if "inverseBindMatrices" in s:
            s["inverseBindMatrices"] += off["accessors"]
        s["name"] = b_name
        doc["skins"].append(s)
    for s in doc["skins"][:off["skins"]]:
        s["name"] = a_name if a_prefix else s.get("name", a_name)
    if a_prefix:
        for n in doc["nodes"][:off["nodes"]]:
            n["name"] = a_prefix + ":" + n.get("name", "node")
        for me in doc["meshes"][:off["meshes"]]:
            me["name"] = a_prefix + "_" + me.get("name", "body")
    holder = {"name": b_name, "translation": [0.0, 0.0, float(dist)], "rotation": [0.0, 1.0, 0.0, 0.0],
              "children": [r + off["nodes"] for r in b["scenes"][b.get("scene", 0)]["nodes"]]}
    doc["nodes"].append(holder)
    sc = json_copy(a["scenes"][a.get("scene", 0)])
    sc["nodes"] = list(sc["nodes"]) + [len(doc["nodes"]) - 1]
    sc.setdefault("extras", {})["mkd_opponent_distance"] = float(dist)
    doc["scenes"] = [sc]
    doc["scene"] = 0
    anims = [json_copy(x) for x in a.get("animations", [])]
    by = {x.get("name"): x for x in anims}
    for x in b.get("animations", []):
        x = json_copy(x)
        for s in x["samplers"]:
            s["input"] += off["accessors"]
            s["output"] += off["accessors"]
        for c in x["channels"]:
            c["target"]["node"] += off["nodes"]
        tgt = by.get(x.get("name"))
        if tgt is None:
            anims.append(x)
            continue
        n0 = len(tgt["samplers"])
        tgt["samplers"] += x["samplers"]
        for c in x["channels"]:
            c["sampler"] += n0
            tgt["channels"].append(c)
    if anims:
        doc["animations"] = anims
    doc["buffers"] = [{"byteLength": len(binary)}]
    return doc, binary


def json_copy(x):
    import json
    return json.loads(json.dumps(x))


def pair(game, fighter_ssf, out, ref_a, ref_b, distance=None, name=None, opponent_ssf=None, log=print):
    """two-person .glb: the fighter plays ref_a, the opponent (this model, or opponent_ssf's) plays ref_b"""
    import tempfile
    import gltf_io
    import mkd_geo
    cache = {}
    an_a = pick(game, fighter_ssf, ref_a, cache)
    an_b = pick(game, fighter_ssf, ref_b, cache)
    if distance is None:
        src, si, _ = ref_a.split(":")
        distance = (start_distance(game, int(si)) if src == "fatal" else None) or 1.3
    # the game keeps a fatality victim's root offset in its animation (FT_R_spinerip_1_in starts at z -1.47 m: its
    # object stands on the performer's, turned round), so the opponent's model goes where its pelvis then ends up
    # `distance` m in front
    holder = max(0.0, distance + (an_b.root[0][3] / 1000.0 if an_b.root else 0.0))
    clip = name or _clean(an_a.name)
    tmp = tempfile.mkdtemp(prefix="mkd_pair_")
    pa, pb = os.path.join(tmp, "a.glb"), os.path.join(tmp, "b.glb")
    for path, ssf, an in ((pa, fighter_ssf, an_a), (pb, opponent_ssf or fighter_ssf, an_b)):
        d = open(ssf, "rb").read()
        gltf_io.export_body(mkd_geo.Body(d), path, os.path.basename(ssf), anims=[(clip, an)],
                            bones_table=mkd_anim.bones_table(d))
    a, ab = gltf_io.read_glb(pa)
    b, bb = gltf_io.read_glb(pb)
    doc, binary = _merge(a, ab, b, bb, holder)
    gltf_io.write_glb(out, doc, binary)
    for p in (pa, pb):
        os.remove(p)
    os.rmdir(tmp)
    log("wrote %s: clip %s, fighter %s (%d frames) + opponent %s (%d frames), %.2f m apart"
        % (out, clip, _clean(an_a.name), an_a.frames, _clean(an_b.name), an_b.frames, distance))
    return out


def _mat_quat(R):
    """rotation matrix (rows) -> glTF quaternion x, y, z, w"""
    import math
    t = R[0][0] + R[1][1] + R[2][2]
    if t > 0:
        w = math.sqrt(1.0 + t) * 2
        return ((R[2][1] - R[1][2]) / w, (R[0][2] - R[2][0]) / w, (R[1][0] - R[0][1]) / w, 0.25 * w)
    if R[0][0] > R[1][1] and R[0][0] > R[2][2]:
        w = math.sqrt(1.0 + R[0][0] - R[1][1] - R[2][2]) * 2
        return (0.25 * w, (R[0][1] + R[1][0]) / w, (R[0][2] + R[2][0]) / w, (R[2][1] - R[1][2]) / w)
    if R[1][1] > R[2][2]:
        w = math.sqrt(1.0 + R[1][1] - R[0][0] - R[2][2]) * 2
        return ((R[0][1] + R[1][0]) / w, 0.25 * w, (R[1][2] + R[2][1]) / w, (R[0][2] - R[2][0]) / w)
    w = math.sqrt(1.0 + R[2][2] - R[0][0] - R[1][1]) * 2
    return ((R[0][2] + R[2][0]) / w, (R[1][2] + R[2][1]) / w, 0.25 * w, (R[1][0] - R[0][1]) / w)


def _feet_lift(doc, binary):
    """how far below the origin the first skinned mesh's lowest vertex sits (bind pose = mesh positions)"""
    import gltf_io
    for n in doc["nodes"]:
        if "mesh" in n and "skin" in n:
            ys = [p[1] for pr in doc["meshes"][n["mesh"]]["primitives"]
                  for p in gltf_io._read_accessor(doc, binary, pr["attributes"]["POSITION"])]
            return -min(ys) if ys else 0.0
    return 0.0


def template(game, out, a_ssf="scorpion.ssf", b_ssf="subzero.ssf", a_name="Scorpion", b_name="Sub-Zero",
             distance=1.3, log=print):
    """two-fighter template for custom grabs / fatalities / special moves: both models in their rest pose (the
    T-pose the game binds them in), b `distance` m in front of a, facing him; skins named a_name / b_name, bones
    <name>:bone_<id> (the game's numbering, so the editor needs no name guessing); one short clip "rest_pose"
    holding that pose (animate over it, or make your own actions)"""
    import tempfile
    import gltf_io
    import mkd_geo
    art = _art(game)
    paths = [p if os.path.isabs(p) else os.path.join(art, p) for p in (a_ssf, b_ssf)]
    tmp = tempfile.mkdtemp(prefix="mkd_tmpl_")
    outs = []
    for k, path in enumerate(paths):
        o = os.path.join(tmp, "%d.glb" % k)
        gltf_io.export_body(mkd_geo.Body(open(path, "rb").read()), o, os.path.basename(path))
        outs.append(o)
    a, ab = gltf_io.read_glb(outs[0])
    b, bb = gltf_io.read_glb(outs[1])
    pre = lambda n: n.lower().replace("-", "").replace(" ", "")
    doc, binary = _merge(a, ab, b, bb, distance, a_name, b_name, a_prefix=pre(a_name))
    for o in outs:
        os.remove(o)
    os.rmdir(tmp)
    # glTF can't animate a node given as a matrix: every node gets translation / rotation (rigid matrices)
    import numpy as np
    for n in doc["nodes"]:
        if "matrix" in n:
            M = np.array(n.pop("matrix"), float).reshape(4, 4).T
            n["translation"] = [float(x) for x in M[:3, 3]]
            n["rotation"] = [float(x) for x in _mat_quat(M[:3, :3])]
    # feet on the floor: the bodies are stored with the pelvis at the origin; both roots go up by the lowest
    # vertex of the first skin's mesh in its bind pose
    lift = _feet_lift(doc, binary)
    for r in doc["scenes"][0]["nodes"]:
        n = doc["nodes"][r]
        t = n.get("translation", [0.0, 0.0, 0.0])
        n["translation"] = [t[0], t[1] + lift, t[2]]
    # readable armature names in Blender (it names an armature after its root node)
    for n in doc["nodes"]:
        nm = n.get("name", "")
        if nm.endswith(":frame_0"):
            n["name"] = a_name if nm.startswith(pre(a_name) + ":") else b_name
        elif nm == b_name and "children" in n and "mesh" not in n:
            n["name"] = b_name + " place"
    # the rest-pose clip: two keys (frames 0 and 1 at 60 fps) on every joint of both skins
    binary = bytearray(binary)

    def acc(vals, typ, n_comp, minmax=False):
        raw = struct.pack("<%df" % len(vals), *vals)
        binary.extend(b"\0" * ((-len(binary)) % 4))
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(raw)})
        binary.extend(raw)
        x = {"bufferView": len(doc["bufferViews"]) - 1, "componentType": 5126, "count": len(vals) // n_comp,
             "type": typ}
        if minmax:
            x["min"], x["max"] = [min(vals)], [max(vals)]
        doc["accessors"].append(x)
        return len(doc["accessors"]) - 1
    t = acc([0.0, 1.0 / 60.0], "SCALAR", 1, True)
    sm, ch = [], []
    for sk in doc["skins"]:
        for j in sk["joints"]:
            n = doc["nodes"][j]
            r = list(n.get("rotation", [0.0, 0.0, 0.0, 1.0]))
            tr = list(n.get("translation", [0.0, 0.0, 0.0]))
            sm.append({"input": t, "output": acc(r + r, "VEC4", 4), "interpolation": "LINEAR"})
            ch.append({"sampler": len(sm) - 1, "target": {"node": j, "path": "rotation"}})
            sm.append({"input": t, "output": acc(tr + tr, "VEC3", 3), "interpolation": "LINEAR"})
            ch.append({"sampler": len(sm) - 1, "target": {"node": j, "path": "translation"}})
    doc["animations"] = [{"name": "rest_pose", "samplers": sm, "channels": ch}]
    doc["buffers"] = [{"byteLength": len(binary)}]
    gltf_io.write_glb(out, doc, bytes(binary))
    log("wrote %s: %s + %s in their rest pose, %.2f m apart, clip rest_pose" % (out, a_name, b_name, distance))
    return out


def main(a):
    if not a or a[0] not in ("list", "export", "pair", "template"):
        raise SystemExit(__doc__)
    if a[0] == "list":
        for g in groups(a[1], a[2]):
            print("%-10s %s" % (g.key, g.label))
            for ii, an in g.anims:
                print("    %s:%d  %-22s %4d frames" % (g.key, ii, _clean(an.name), an.frames))
    elif a[0] == "export":
        export(a[1], a[2], a[3], a[4].split(","))
    elif a[0] == "template":
        x = a[3:]
        template(a[1], a[2], *(x[:2] or ["scorpion.ssf", "subzero.ssf"]), *(x[2:4] or ["Scorpion", "Sub-Zero"]),
                 float(x[4]) if len(x) > 4 else 1.3)
    else:
        dist = float(a[a.index("--distance") + 1]) if "--distance" in a else None
        pair(a[1], a[2], a[3], a[4], a[5], dist)


if __name__ == "__main__":
    main(sys.argv[1:])
