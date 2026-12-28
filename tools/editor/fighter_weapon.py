#!/usr/bin/env python3
"""Weapons of a fighter (D3KOMP editor, Weapons tab).

A weapon style holds the models its *_weapon_desc names (WEAPON, plus WEAPON_TR = the trail and WEAPON_RF =
the reflection), looked up BY NAME in the fighter's sh_ section. So a weapon only works when the style and its
models travel together (same rule as the arena editor's pick-up weapons, tools/arena/arena_weapons.py).

  weapon_slots(f)                     what each style slot of Fighter f holds
  give(game, mod, slot, donor, dslot) style slot <- donor's weapon style + its models / textures (names that
                                      clash with the fighter's own get a digit; the module is patched)
  own_model(game, mod, slot, file)    the slot's held models <- your OBJ / glb (weapon_model.make_items: grip =
                                      the model's origin, length 0 = keep its size), optional own HUD name
  export_glb(game, f, slot, out)      the slot's held models as a .glb for Blender (grip at the origin, blade
                                      along +z: load it back with axis +z)

    fighter_weapon.py <game> list <fighter>
    fighter_weapon.py <game> give <mod id> <slot> <donor fighter> <donor slot>
    fighter_weapon.py <game> model <mod id> <slot> <model.obj|glb> [--axis +z] [--length 0.9] [--label NAME]
    fighter_weapon.py <game> export <fighter> <slot> <out.glb>
"""
import json
import os
import re
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", d) for d in ("mkda", "ssf", "gc", "mka")]
import ces            # noqa: E402
import add_special    # noqa: E402
import fighter_mod as fm   # noqa: E402
import fighters       # noqa: E402
import mkd_model      # noqa: E402
import mko_write      # noqa: E402
import style_maker    # noqa: E402


class WeaponError(Exception):
    pass


def sh_index(sections):
    for i, (n, t) in enumerate(sections):
        if n.lower().startswith("sh_") or n.lower().endswith("_sh.sec"):
            return i
    return 2                         # Midway's packs: body, second colours, sh_


def _base(n):
    return n[:-3] if n.endswith(("_TR", "_RF")) else n


def style_models(pack, sections, module_bytes):
    """[(item index, type, name, bytes)] of the sh_ models a style module names (+ their _TR / _RF partners)"""
    tops = ces.top_chunks(pack)
    items = add_special.sec_items(tops[sh_index(sections)][1])
    strs = {s.decode("latin-1") for s in bytes(mko_write.Module(module_bytes).s4c).split(b"\0") if s}
    named = {n for t, n, b in items if t == 4 and n in strs}
    bases = {_base(n) for n in named}
    return [(i, t, n, b) for i, (t, n, b) in enumerate(items)
            if t == 4 and (n in named or (n.endswith(("_TR", "_RF")) and _base(n) in bases))]


def weapon_slots(f):
    """per style slot 1-3: {slot, style, weapon (bool), held [names], models [names]}"""
    d = open(f.main, "rb").read()
    _, m = fm.main_module(d, f.sections, f.module)
    tops = ces.top_chunks(d)
    out = []
    for k, st in enumerate(fm.styles_of(m), 1):
        row = {"slot": k, "style": st, "weapon": False, "held": [], "models": []}
        if st:
            try:
                idx = fm.style_files(d, f.sections, st)
                mod = tops[idx[0]][1]
                row["name"] = fm.donor_style_name(f, k) or st.replace(".mko", "").upper()
                if style_maker.module_is_weapon(mod):
                    row["weapon"] = True
                    ms = style_models(d, f.sections, mod)
                    row["models"] = [n for i, t, n, b in ms]
                    row["held"] = [n for i, t, n, b in ms if not n.endswith(("_TR", "_RF"))]
            except Exception as e:      # noqa: BLE001
                row["error"] = str(e)
        out.append(row)
    return out


# ------------------------------------------------------------------------------------------------ export
def model_parts(pack, sections, name):
    """the sh_ model `name` as parts [{pos, nrm, uv, tris, image, tex}] (game space: grip 0, blade +z)"""
    import numpy as np
    import mkd_geo
    from PIL import Image
    shi = sh_index(sections)
    items = add_special.sec_items(ces.top_chunks(pack)[shi][1])
    wi = next(i for i, (t, n, b) in enumerate(items) if t == 4 and n == name)
    B = mkd_geo.Body(pack, shi, wi)
    g = B.geo
    pos, nrm, uv = np.array(g.pos, float), np.array(g.nrm, float), np.array(g.uv[0], float)
    by_mat = {}
    for mat, strip in g.meshes:
        t = by_mat.setdefault(mat, [])
        for k in range(len(strip) - 2):
            a, b, c = strip[k], strip[k + 1], strip[k + 2]
            if a == b or b == c or a == c:
                continue
            t.append((a, b, c) if k % 2 == 0 else (b, a, c))
    out = []
    for mat, tris in by_mat.items():
        tex = B.materials[mat]["tex"] if mat < len(B.materials) else ""
        img = None
        if tex in B.textures:
            w, h, px = mkd_geo.texture_rgba(B.textures[tex])
            img = Image.frombytes("RGBA", (w, h), px)
            img.putalpha(255)                  # a weapon's alpha is its gloss mask, not see-through
        out.append({"pos": pos, "nrm": nrm, "uv": uv, "tris": np.array(tris, np.int64),
                    "image": img or Image.new("RGBA", (8, 8), (180, 180, 180, 255)), "tex": tex or "weapon"})
    return out


def write_glb(out, nodes):
    """nodes = [(name, parts)]: one node per model at the origin, a material + embedded PNG per part"""
    import io
    import numpy as np
    doc = {"asset": {"version": "2.0", "generator": "D3KOMP editor"}, "scene": 0, "scenes": [{"nodes": []}],
           "nodes": [], "meshes": [], "materials": [], "textures": [], "images": [], "accessors": [],
           "bufferViews": [], "buffers": [], "samplers": [{"wrapS": 10497, "wrapT": 10497}]}
    blob = bytearray()

    def view(data, target=None):
        while len(blob) % 4:
            blob.append(0)
        v = {"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)}
        if target:
            v["target"] = target
        blob.extend(data)
        doc["bufferViews"].append(v)
        return len(doc["bufferViews"]) - 1

    def acc(a, ctype, typ, target=34962):
        a = np.ascontiguousarray(a, np.uint32 if ctype == 5125 else np.float32)
        x = {"bufferView": view(a.tobytes(), target), "componentType": ctype, "count": int(len(a)), "type": typ}
        if typ == "VEC3":
            x["min"], x["max"] = a.min(0).tolist(), a.max(0).tolist()
        doc["accessors"].append(x)
        return len(doc["accessors"]) - 1

    for name, parts in nodes:
        prims = []
        for p in parts:
            bio = io.BytesIO()
            p["image"].convert("RGBA").save(bio, "PNG")
            doc["images"].append({"bufferView": view(bio.getvalue()), "mimeType": "image/png", "name": p["tex"]})
            doc["textures"].append({"source": len(doc["images"]) - 1, "sampler": 0})
            doc["materials"].append({"name": p["tex"], "doubleSided": True,
                                     "pbrMetallicRoughness": {"baseColorTexture": {"index": len(doc["textures"]) - 1},
                                                              "metallicFactor": 0.0, "roughnessFactor": 0.6}})
            attr = {"POSITION": acc(p["pos"], 5126, "VEC3"), "NORMAL": acc(p["nrm"], 5126, "VEC3"),
                    "TEXCOORD_0": acc(p["uv"], 5126, "VEC2")}
            prims.append({"attributes": attr, "mode": 4, "material": len(doc["materials"]) - 1,
                          "indices": acc(np.asarray(p["tris"]).reshape(-1), 5125, "SCALAR", 34963)})
        doc["meshes"].append({"name": name, "primitives": prims})
        doc["nodes"].append({"name": name, "mesh": len(doc["meshes"]) - 1,
                             "extras": {"mkd_weapon": name, "grip": "origin", "blade": "+z"}})
        doc["scenes"][0]["nodes"].append(len(doc["nodes"]) - 1)
    while len(blob) % 4:
        blob.append(0)
    doc["buffers"].append({"byteLength": len(blob)})
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    with open(out, "wb") as fo:
        fo.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob)))
        fo.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        fo.write(struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))


def export_glb(game, f, slot, out, log=print):
    """the models slot `slot` holds in the hand(s) -> .glb (a pair = two nodes at the origin)"""
    d = open(f.main, "rb").read()
    row = weapon_slots(f)[slot - 1]
    if not row["weapon"] or not row["held"]:
        raise WeaponError("style %d of %s holds no weapon" % (slot, f.name))
    seen, nodes = set(), []
    for n in row["held"]:
        parts = model_parts(d, f.sections, n)
        key = tuple(len(p["pos"]) for p in parts)
        if key in seen:                         # the same blade in both hands: once is enough
            continue
        seen.add(key)
        nodes.append((n, parts))
    write_glb(out, nodes)
    log("wrote %s (%s)" % (out, ", ".join(n for n, p in nodes)))
    return out


# ------------------------------------------------------------------------------------------------ give
def _free(name, used, prefer=2):
    """same length, last letter a digit, not in used (upper case)"""
    for dgt in [str(prefer)] + [str(x) for x in range(2, 10)]:
        new = name[:-1] + dgt
        if new.upper() not in used:
            return new
    raise WeaponError("no free name for %s" % name)


def give(game, mod_id, slot, donor, donor_slot, log=print):
    """style slot `slot` (1-3) of editor fighter mod_id <- the donor Fighter's weapon style donor_slot, with
    the models it names and their textures copied into both costumes' sh_ sections"""
    dd = open(donor.main, "rb").read()
    _, dm = fm.main_module(dd, donor.sections, donor.module)
    dstyle = fm.styles_of(dm)[donor_slot - 1]
    didx = fm.style_files(dd, donor.sections, dstyle)
    dtops = ces.top_chunks(dd)
    dmod = bytes(dtops[didx[0]][1])
    if not style_maker.module_is_weapon(dmod):
        raise WeaponError("%s's style %d is not a weapon style" % (donor.name, donor_slot))
    dsh = add_special.sec_items(dtops[sh_index(donor.sections)][1])
    models = [(t, n, b) for i, t, n, b in style_models(dd, donor.sections, dmod)]
    ids = set(re.findall(rb"[A-Za-z_0-9]{4,}", b"".join(b for t, n, b in models)))
    texs = [it for it in dsh if it[0] in (2, 3) and it[2][1:1 + it[2][0]] in ids]
    dtex = [ces.name_of(b) for t, n, b in dsh if t == 3]
    refl = next((b for t, n, b in dsh if n == "WEAPREFL"), None)
    em = fm.EditMod(game, mod_id)
    packs = [(p, s) for p, s in ((em.main, em.sections), (em.alt, em.alt_sections)) if p]
    # names in use in either costume: models clash by item name, textures by internal name
    used, tused = set(), set()
    for path, secs in packs:
        for t, n, b in add_special.sec_items(ces.top_chunks(open(path, "rb").read())[sh_index(secs)][1]):
            used.add(n.upper())
            if t in (2, 3):
                tused.add(ces.name_of(b).upper())
    rename = {}                                         # bytes -> bytes, for the module and the models
    for base in sorted({_base(n) for t, n, b in models}):
        if any((base + s).upper() in used for s in ("", "_TR", "_RF")):
            nb = base
            for dgt in [str(slot + 1)] + [str(x) for x in range(2, 10)]:
                nb = base[:-1] + dgt
                if not any((nb + s).upper() in used for s in ("", "_TR", "_RF")):
                    break
            for s in ("", "_TR", "_RF"):
                rename[b"\0" + (base + s).encode() + b"\0"] = b"\0" + (nb + s).encode() + b"\0"
                used.add((nb + s).upper())
    trename = {}
    for t, n, b in texs:
        tn = ces.name_of(b)
        if tn.upper() in tused and t == 3:
            nn = _free(tn, tused, slot + 1)
            tused.add(nn.upper())
            trename[tn.encode()] = nn.encode()

    def ren(nm):
        k = b"\0" + nm.encode() + b"\0"
        return rename[k][1:-1].decode() if k in rename else nm

    new_models = []
    for t, n, b in models:
        for o, w in trename.items():
            b = b.replace(o, w)
        new_models.append((t, ren(n), b))
    new_texs = []
    for t, n, b in texs:
        tn = ces.name_of(b)
        if tn.encode() in trename:
            b = b.replace(tn.encode(), trename[tn.encode()], 1)
            n = _free(n, used, slot + 1) if n.upper() in used else n
        elif n.upper() in used:
            continue                                    # the same picture is there already (effects, sparks)
        used.add(n.upper())
        new_texs.append((t, n, b))
    for path, secs in packs:
        data = open(path, "rb").read()
        k = sh_index(secs)
        cur = ces.top_chunks(data)[k][1]
        if refl is not None and not any(n == "WEAPREFL" for t, n, b in add_special.sec_items(cur)):
            new_texs.append((3 if any(n == "WEAPREFL" and t == 3 for t, n, b in dsh) else 2, "WEAPREFL", refl))
        new = add_special.sec_append(cur, new_texs + new_models)
        ntex = [ces.name_of(b) for t, n, b in add_special.sec_items(new) if t == 3]
        fixed = []
        for t, n, b in new_texs + new_models:
            if t == 4:                                  # first / last words = the model's textures' range
                f0, l0 = struct.unpack_from("<2I", b, 0)
                if f0 < len(dtex):
                    nm = dtex[f0]
                    nm = trename.get(nm.encode(), nm.encode()).decode()
                    if nm in ntex:
                        b = struct.pack("<2I", ntex.index(nm), l0 + ntex.index(nm) - f0) + b[8:]
            fixed.append((t, n, b))
        open(path, "wb").write(mkd_model.rebuild_ssf(data, {k: add_special.sec_append(cur, fixed)}))
    mod = dmod
    for o, w in rename.items():
        mod = mod.replace(o, w)
    dn = struct.unpack_from("<I", dd, 0x10)[0]
    kinds = [struct.unpack_from("<4I", dd, 0x20 + 16 * i)[3] for i in range(dn)]
    new = [(donor.sections[i], kinds[i], mod if j == 0 else dtops[i][1]) for j, i in enumerate(didx)]
    _, dml = fm.movelist(dm)
    ml = [(n, i) for c, n, i in dml if c == donor_slot - 1]
    name = fm.donor_style_name(donor, donor_slot) or dstyle.replace(".mko", "").upper()
    fm.EditMod(game, mod_id).install_style(slot, new, name, ml, donor.requires, log)
    _note(game, mod_id, slot, {"from": "%s:%d" % (donor.name, donor_slot)})
    log("style %d <- %s's %s with %s" % (slot, donor.name, name, ", ".join(n for t, n, b in new_models)))


def _note(game, mod_id, slot, info):
    p = os.path.join(fighters.mod_path(game, mod_id), "editor.json")
    ej = json.load(open(p)) if os.path.exists(p) else {}
    ej["had_weapon"] = True
    w = ej.setdefault("weapons", {})
    if "from" in info:
        w[str(slot)] = info
    else:
        w.setdefault(str(slot), {}).update(info)
    json.dump(ej, open(p, "w"), indent=1)


# ------------------------------------------------------------------------------------------------ own model
def _copy_model(src, dest_dir):
    """the model file and, for an OBJ, its .mtl and pictures -> dest_dir; returns the copied model's path"""
    os.makedirs(dest_dir, exist_ok=True)
    if src.lower().endswith(".gltf"):         # a text glTF has its .bin / pictures beside it: kept as one .glb
        import gltf_io
        out = os.path.join(dest_dir, os.path.splitext(os.path.basename(src))[0] + ".glb")
        doc, b = gltf_io.read_glb(src)
        gltf_io.write_glb(out, doc, b)
        return out
    out = os.path.join(dest_dir, os.path.basename(src))
    if os.path.abspath(src) != os.path.abspath(out):
        shutil.copy(src, out)
    if src.lower().endswith(".obj"):
        sd = os.path.dirname(os.path.abspath(src))
        for line in open(src, errors="replace"):
            if line.startswith("mtllib"):
                mtl = os.path.join(sd, line.split(None, 1)[1].strip())
                if os.path.exists(mtl):
                    shutil.copy(mtl, dest_dir)
                    for ml in open(mtl, errors="replace"):
                        if ml.strip().lower().startswith("map_"):
                            pic = os.path.join(sd, ml.split()[-1])
                            if os.path.exists(pic):
                                shutil.copy(pic, dest_dir)
    return out


def own_model(game, mod_id, slot, model_path, axis="+z", length=0.9, label=None, log=print):
    """the models style `slot` holds <- your model (grip = its origin, blade along `axis`, scaled to `length` m,
    0 = keep its size); the
    trail stays, the reflection follows the shape. label = the weapon style's own name on the HUD"""
    import weapon_model
    em = fm.EditMod(game, mod_id)
    f = fighters.Fighter(name=mod_id, main=em.main, sections=em.sections, module=em.module, mod=mod_id)
    row = weapon_slots(f)[slot - 1]
    if not row["weapon"]:
        raise WeaponError("style %d is not a weapon style: give it one first" % slot)
    keep = _copy_model(model_path, os.path.join(em.dir, "weapons", "slot%d" % slot))
    ax = axis.lstrip("+")
    for path, secs in ((em.main, em.sections), (em.alt, em.alt_sections)):
        if not path:
            continue
        data = open(path, "rb").read()
        k = sh_index(secs)
        sec = ces.top_chunks(data)[k][1]
        items = add_special.sec_items(sec)
        mi = fm.main_module(data, secs, em.module)[1]
        st = fm.styles_of(mi)[slot - 1]
        mod = ces.top_chunks(data)[fm.style_files(data, secs, st)[0]][1]
        mine = style_models(data, secs, mod)
        mine_idx = {i for i, t, n, b in mine}
        s3 = [i for i, (t, n, b) in enumerate(items) if t == 3]
        rep, add3 = {}, []
        for i, t, n, b in mine:
            if n.endswith("_TR"):
                continue
            if n.endswith("_RF"):
                new, _ = weapon_model.make_items(game, keep, b, None, "weapon", length, ax, log)
                rep[i] = new
                continue
            tex_name = next((m["tex"] for m in mkd_model.Template(b).mats if m["tex"]), None)
            ti = next((j for j in s3 if ces.name_of(items[j][2]) == tex_name), None)
            # a picture other models use too (the body's) is not overwritten: the weapon gets its own
            shared = any(t2 == 4 and j not in mine_idx and tex_name and tex_name.encode() in b2
                         for j, (t2, n2, b2) in enumerate(items))
            if ti is not None and not shared:
                new, tex = weapon_model.make_items(game, keep, b, items[ti][2], tex_name, length, ax, log)
                rep[i] = new
                if tex is not None:
                    rep[ti] = tex
            else:
                tnames = {ces.name_of(items[j][2]).upper() for j in s3}
                nt = _free((tex_name or "weapon_pic0")[:15], tnames, slot + 1)
                tmpl = items[ti][2] if ti is not None else items[s3[0]][2]
                new, tex = weapon_model.make_items(game, keep, b, tmpl, nt, length, ax, log)
                if tex is not None:
                    idx = len(s3) + len(add3)
                    add3.append((3, ("%s_TEX" % n)[:23], tex))
                    new = struct.pack("<2I", idx, idx) + new[8:]
                rep[i] = new
        sec = mkd_model.rebuild_section(sec, rep)
        if add3:
            sec = add_special.sec_append(sec, add3)
        out = {k: sec}
        if label:
            idx = fm.style_files(data, secs, st)
            done = [[None, 3, None, ces.top_chunks(data)[idx[0]][1]], [None, 1, None, ces.top_chunks(data)[idx[1]][1]]]
            _relabel(game, done, label)
            out[idx[0]], out[idx[1]] = done[0][3], done[1][3]
        open(path, "wb").write(mkd_model.rebuild_ssf(data, out))
    if label:
        _roster_style_name(em, slot, label.upper())
    _note(game, mod_id, slot, {"model": os.path.relpath(keep, em.dir), "axis": axis, "length": length,
                                **({"label": label} if label else {})})
    log("style %d holds %s now" % (slot, os.path.basename(model_path)))


def _relabel(game, secs, name):
    """[module, label section] -> HUD name `name` in Deception's lettering (as the arena editor's weapons)"""
    import label_font
    mod, lab = secs[0], secs[1]
    m = mko_write.Module(mod[3])
    pi = next(k for k, p in enumerate(m.procs) if m.name(p[0]).endswith("_data")) + 1
    nf = m.proc_desc(pi)[1]
    data = list(struct.unpack_from("<%dI" % nf, m.data, 4 * m.procs[pi - 1][2]))
    tga = ("TGA_STYLE_" + re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_"))[:23]
    art = os.path.join(game, "orig", "mkd", "art")
    lab[3], data[4] = style_maker.label_section(lab[3], tga, label_font.draw(art, name.upper(), True))
    data[3] = fm.add_string(m, tga)
    m.set_proc_words(pi, data, 1)
    mod[3] = m.build()


def _roster_style_name(em, slot, name):
    """roster `styles =` (select screen) -> name in that slot"""
    r = em.roster
    cur = [x.strip() for x in (r.get("styles") or "").split(",")]
    while len(cur) < 3:
        cur.append("")
    cur[slot - 1] = name
    r.set("styles", ", ".join(cur[:3]))
    r.save()


def main(a):
    if len(a) < 3:
        print(__doc__)
        return 1
    game, cmd = a[0], a[1]
    if cmd == "list":
        for row in weapon_slots(fm.find_fighter(game, a[2])):
            print(row)
    elif cmd == "give":
        give(game, a[2], int(a[3]), fm.find_fighter(game, a[4]), int(a[5]))
    elif cmd == "model":
        opt = {"--axis": "+z", "--length": "0.9", "--label": None}
        rest = a[5:]
        for i in range(0, len(rest) - 1, 2):
            opt[rest[i]] = rest[i + 1]
        own_model(game, a[2], int(a[3]), a[4], opt["--axis"], float(opt["--length"]), opt["--label"])
    elif cmd == "export":
        export_glb(game, fm.find_fighter(game, a[2]), int(a[3]), a[4])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
