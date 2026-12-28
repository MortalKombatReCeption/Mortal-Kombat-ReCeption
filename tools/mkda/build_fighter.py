#!/usr/bin/env python3
"""Build an MKD fighter .ssf from an MKDA fighter .ssf, using an MKD fighter file as the template.

usage: build_fighter.py <mkd_template.ssf> <mkda_source.ssf> <out.ssf> [tex_map.txt] [--own-skeleton] [--body-parts]
  - top chunks [0] and [1] (two colour sets): item 1 (body model) rebuilt with mkd_model, named
    texture items replaced by converted MKDA textures (mkda_tex), unmatched template textures kept.
  - everything else (helper mesh, weapon, anims, moves) comes from the template.
tex_map.txt: lines "mkda_name = other_mkda_name" fold a material onto another texture of the same
fighter (needed when the source has more textures than the template has named slots);
"1:name = x" applies only to top chunk 1 (the second colour set, whose names often differ).
"""
import os
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mkd_model    # noqa: E402
import mkda_tex     # noqa: E402
import add_special  # noqa: E402


def body_chunks(top):
    """MKDA top chunks -> the two body sections (normal, second colours). Frost's files have the weapon section
    (first item type 10) among them; alternates may have the second colours ("ap_" textures) first."""
    b = [c for k, c in top[:3] if c[:4] == b" CES" and ces.nested_items(c)[1][0][0] != 10][:2]
    if len(b) < 2 or mkd_model.body_item(ces.nested_items(b[1])[1]) is None:
        return [b[0], b[0]]              # Moloch, Blaze: one colour set
    ap = [sum((ces.name_of(x) or "").lower().startswith("ap_") for t, y, x in ces.nested_items(c)[1] if mkda_tex.is_texture(x))
          for c in b]
    return b[::-1] if ap[0] > ap[1] else b


SRC_SKELETON = False
BODY_PARTS = False


def main():
    global SRC_SKELETON, BODY_PARTS
    if "--body-parts" in sys.argv:
        sys.argv.remove("--body-parts")
        BODY_PARTS = True     # limb numbers in the hierarchy so other fighters' fatalities can dismember it
    if "--own-skeleton" in sys.argv:
        sys.argv.remove("--own-skeleton")
        SRC_SKELETON = True   # keep the MKDA fighter's own bones (tail etc. swing as physics bones)
    tmpl_p, src_p, out_p = sys.argv[1:4]
    tex_map = {}
    if len(sys.argv) > 4:
        for ln in open(sys.argv[4]):
            if "=" in ln and not ln.strip().startswith("#"):
                a, b = [x.strip() for x in ln.split("=", 1)]
                tex_map[a] = b
    d = open(tmpl_p, "rb").read()
    s = open(src_p, "rb").read()
    tops = ces.top_chunks(d)
    stops = ces.top_chunks(s)
    stops = body_chunks(stops)
    repl = {}
    for ci in (0, 1):
        sec = tops[ci][1]
        items = ces.nested_items(sec)[1]
        named = add_special.sec_items(sec)
        cost = [i for i, (t, n, b) in enumerate(named) if n == "COSTUME"][0]
        more = []
        sitems = ces.nested_items(stops[ci])[1]
        # "name = x" applies to both colour sets, "1:name = x" only to top chunk 1
        cmap = {k: v for k, v in tex_map.items() if ":" not in k}
        cmap.update({k.split(":", 1)[1]: v for k, v in tex_map.items() if k.startswith("%d:" % ci)})
        bi = mkd_model.body_item(sitems)
        if bi is None:
            # second colour set with no model of its own (Blaze): same body as set 0, own textures
            s0 = ces.nested_items(stops[0])[1]
            sbody = s0[mkd_model.body_item(s0)][2]
        else:
            sbody = sitems[bi][2]
        body, info = mkd_model.build_item(items[cost][2], sbody, cmap, src_skeleton=SRC_SKELETON, body_parts=BODY_PARTS)
        rep = {cost: body}
        # textures: template slots by name
        slots = {ces.name_of(b): i for i, (t, x, b) in enumerate(items) if mkda_tex.is_texture(b) and ces.name_of(b)}
        used = set()
        for t, x, b in sitems:
            if not mkda_tex.is_texture(b) or not ces.name_of(b):
                continue
            nm = ces.name_of(b)
            out_nm = cmap.get(nm, nm)
            if out_nm != nm or out_nm not in info["order"]:
                continue
            if out_nm in slots:
                slot = slots[out_nm]
            else:
                free = [i for n2, i in slots.items() if n2 not in info["order"] and i not in used]
                if not free:             # more textures than the template: add an item
                    more.append((3, "BODY_%03d" % (len(slots) + len(more)), mkda_tex.encode_mkd(mkda_tex.decode_mkda(b))))
                    print("  [%d] texture %-14s -> new item" % (ci, nm))
                    continue
                slot = free[0]
            used.add(slot)
            tex = mkda_tex.decode_mkda(b)
            hdr = bytearray(tex["hdr"])
            if out_nm != nm:
                # the material was folded onto another source texture; that item supplies it
                continue
            rep[slot] = mkda_tex.encode_mkd(tex)
            print("  [%d] texture %-14s -> slot %d (%dx%d)" % (ci, nm, slot, tex["w"], tex["h"]))
        missing = [k for k in info["order"] if not k.startswith("#") and k not in [ces.name_of(rep.get(i, items[i][2])) for i in range(len(items))]
                   + [ces.name_of(b) for t, n, b in more]]
        if missing:
            print("  WARNING textures with no item:", missing)
        if more:                 # the model's texture range (first, last type-3 item) must reach the new ones
            ntex = sum(t == 3 for t, n, b in named) + len(more)
            rep[cost] = struct.pack("<2I", 0, ntex - 1) + rep[cost][8:]
        repl[ci] = mkd_model.rebuild_section(sec, rep)
        if more:
            repl[ci] = add_special.sec_append(repl[ci], more)
    new = mkd_model.rebuild_ssf(d, repl)
    open(out_p, "wb").write(new)
    print("wrote", out_p)
    ini = section_patch(d, new, os.path.basename(tmpl_p))
    if ini:
        ip = os.path.splitext(out_p)[0] + "_sections.ini"
        open(ip, "w").write(ini)
        print("wrote", ip, "(the game reads fighter sections by offset/size from a table in the XBE)")


def section_patch(old, new, fname, xbe="orig/mkd/default.xbe"):
    """The XBE keeps (name ptr, file offset, size) for every top-level section of each fighter
    .ssf (Drahmin: 0x0038C370). Emit a mod patch for the entries that moved or changed size."""
    def ents(b):
        n = struct.unpack_from("<I", b, 0x10)[0]
        return [struct.unpack_from("<2I", b, 0x20 + 16 * i) for i in range(n)]
    eo, en = ents(old), ents(new)
    if eo == en:
        return None
    x = open(xbe, "rb").read()
    pat = b"".join(struct.pack("<2I", *e) for e in eo[:2])
    hit = None
    i = x.find(struct.pack("<2I", *eo[0]))
    while i >= 0:
        ok = all(x[i + 12 * k:i + 12 * k + 8] == struct.pack("<2I", *eo[k]) for k in range(len(eo)))
        if ok:
            hit = i
            break
        i = x.find(struct.pack("<2I", *eo[0]), i + 1)
    if hit is None:
        return None          # template is itself a mod file: its pack is described by roster.ini
    # .rdata raw 0x372000 -> va 0x380880 (tools/xbeinfo.py)
    va = hit - 0x372000 + 0x380880
    lines = ["[%s section table (offsets/sizes of the rebuilt file)]" % fname]
    for k, (a, b) in enumerate(zip(eo, en)):
        for f in range(2):
            if a[f] != b[f]:
                lines.append("0x%08X u32: 0x%X -> 0x%X" % (va + 12 * k + 4 * f, a[f], b[f]))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
