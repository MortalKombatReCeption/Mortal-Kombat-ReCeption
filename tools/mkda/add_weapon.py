#!/usr/bin/env python3
"""Replace a fighter's weapon model (the WEAPON item of its sh_ section, top chunk 2) with an MKDA
weapon, converted like the body (mkd_model.build_item: MKD WEAPON items are stride-86 skinned
native geometry with one bone), and add its texture(s) to the sh_ section.

usage: add_weapon.py <fighter.ssf> <mkda.ssf> <mkda weapon item #> <out.ssf> [name] [mkda chunk]
  e.g. add_weapon.py mkda_reptile.ssf reptile.ssf 2 out.ssf    (MKDA chunk 2 item 2 = Reptile's blade)
The weapon is shown by a style whose *_data field 1 points at a *_weapon_desc naming "WEAPON"
(e.g. Quan Chi's broadsword.mko, used as the template for Kirehashi). The swing trail (WEAPON_TR) is the
same mesh in both games: only its texture is replaced by the MKDA one. WEAPON_RF is left as it is.
"""
import os
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mkd_model    # noqa: E402
import mkda_tex     # noqa: E402
import mkda_rw      # noqa: E402
import add_special  # noqa: E402


def solid_first(parsed, textures):
    """see-through weapon: draw the solid triangles (hilt, then the bright core) before the see-through shell,
    which would otherwise hide what is drawn after it"""
    for g in parsed["geos"]:
        meshes = []
        for mi, strip in g.meshes:
            tx = textures.get(g.mats[mi]["tex"])
            tris = mkd_model.strip_tris(strip)
            if tx:
                def alpha(t):
                    u, v = [sum(g.uv[0][i][k] for i in t) / 3 % 1 for k in (0, 1)]
                    p = tx["pixels"][int(v * tx["h"]) * tx["w"] + int(u * tx["w"])]
                    return tx["palette"][4 * p + 3]
                tris.sort(key=lambda t: alpha(t) < 200)
            out = []
            for t in tris:                       # one strip, every triangle starting at an even place
                if out:
                    out += [out[-1], t[0]]
                    if len(out) % 2:
                        out.append(t[0])
                out += t
            meshes.append((mi, out))
        g.meshes = meshes
    return parsed


def main():
    fp, sp, item, outp = sys.argv[1:5]
    want = sys.argv[5] if len(sys.argv) > 5 else "WEAPON"          # Frost: SAI, MKDA chunk 1
    chunk = int(sys.argv[6]) if len(sys.argv) > 6 else 2
    d = open(fp, "rb").read()
    T = ces.top_chunks(d)
    sh = T[2][1]
    items = add_special.sec_items(sh)
    wi = [i for i, (t, n, b) in enumerate(items) if n == want][0]
    S = ces.top_chunks(open(sp, "rb").read())
    sitems = ces.nested_items(S[chunk][1])[1]
    if item == "auto":
        item = mkd_model.body_item(sitems)
    src = sitems[int(item)][2]
    texs = [m["tex"] for g in mkda_rw.parse_clump(src)["geos"] for m in g.mats if m["tex"]]
    # The game does not find textures added to sh_ by new names for the weapon (the material's
    # texture stays unbound -> black blade), so the MKDA texture goes INTO the template weapon's
    # own texture item under that item's internal name, and the material keeps that name.
    tmpl_tex = [m["tex"] for m in mkd_model.Template(items[wi][2]).mats if m["tex"]][0]
    ti = [i for i, (t, n, b) in enumerate(items) if t == 3 and ces.name_of(b) == tmpl_tex][0]
    parsed = mkda_rw.parse_clump(src)
    if mkd_model.copy_translucent(items[wi][2], src)[1]:
        parsed = solid_first(parsed, {ces.name_of(b): mkda_tex.decode_mkda(b) for t, x, b in sitems if mkda_tex.is_texture(b)})
    body, info = mkd_model.build_item(items[wi][2], src, {texs[0]: tmpl_tex}, src=parsed)
    body, glow = mkd_model.copy_translucent(body, src)

    def named(b, name):
        """MKDA texture item -> MKD item with the template's internal name"""
        tex = mkda_tex.decode_mkda(b)
        h, nm = tex["hdr"], name.encode("latin1")
        tex["hdr"] = bytes([len(nm)]) + nm + h[1 + h[0]:]
        return mkda_tex.encode_mkd(tex)
    stex = {ces.name_of(b): b for t, x, b in sitems if mkda_tex.is_texture(b) and ces.name_of(b)}
    rep = {wi: body, ti: named(stex[texs[0]], tmpl_tex)}
    trail = [n for n in stex if "trail" in n.lower()]
    tri = [i for i, (t, n, b) in enumerate(items) if t == 3 and "trail" in ces.name_of(b).lower()]
    if trail and tri:
        rep[tri[0]] = named(stex[trail[0]], ces.name_of(items[tri[0]][2]))
        print("  trail %s -> item %s" % (trail[0], items[tri[0]][1]))
    if glow:
        print("  see-through weapon")
    sec = mkd_model.rebuild_section(sh, rep)
    print("  texture %s -> item %s (internal name %s)" % (texs[0], items[ti][1], tmpl_tex))
    open(outp, "wb").write(mkd_model.rebuild_ssf(d, {2: sec}))
    print("WEAPON <- MKDA item %s (%d verts, textures %s); wrote %s" % (item, info["nv"], texs, outp))


if __name__ == "__main__":
    main()
