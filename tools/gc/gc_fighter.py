#!/usr/bin/env python3
"""Build an Xbox (MK: Deception) fighter pack from a GameCube fighter .ssf (Goro, Shao Kahn).

usage: gc_fighter.py <gc art dir> <xbox art dir> <fighter> <out.ssf> [<gc sndsgc dir> <out mod dir>]
  fighter: goro | goro_alt | shaokahn | shaokahn_alt  (section names below, from the GameCube
  executable's <fighter>_file_table; same order as the .ssf)
Prints the roster.ini `pack =` and `module =` lines.

Sounds (with the two optional args): GameCube sound ids in the scripts (_snd_req etc., style data)
are mapped to the Xbox id with the same bank name + event (gc_sounds.py). Sounds of GameCube-only
banks get mod sound ids (block SOUND_BASE[fighter], 0x200 ids): base + event = the fighter's voice
bank (fighter_goro; also `voice_base =`, which the recomp uses for every voice the game asks for),
base + 0x60 + event = its c_ bank, base + 0xA0 + k = other GC-only events (bank shipped as gc_<bank>).
Those banks are converted into <mod>/files/sndsxbox/ and the `[sounds]` lines are written to
<out>_sounds.ini (paste into roster.ini). Player data bank fields are mapped by bank name (else
Baraka's Xbox values).

Per section:
  .mko modules     gc_mko.convert_module (byte order + native renumbering; GameCube-only natives ->
                   Xbox native 5, an empty stub, until the host implements them). fight_fx.mko /
                   blood_fx.mko are taken from the Xbox disc (Baraka's pack) instead.
  nested sections  header/entries byte-swapped, then every item converted:
    MKA3 animations (type 5)   gc_mka.convert
    models (type 4)            gc_model.to_geo -> mkd_model.build_item (Xbox template: Drahmin's body,
                               or his sh_ WEAPON for sh_ models); item header words (first, last
                               texture index of the section's type-3 run) copied from the GameCube item
    textures (types 2/3)       gc_tex.decode_item (CMPR / C8), colour + `<name>_alpha` partner merged,
                               re-encoded as Xbox P8; particle textures (type 2) that an Xbox fighter
                               ships under the same item name are taken from the Xbox disc
    BLOODPATH (type 8)         u32 swap (byte-identical to the Xbox items for 3 fighters)
    FACEDAM (type 1)           u32 swap
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "mkda"), os.path.join(HERE, "..", "ssf")]
import gc_mko       # noqa: E402
import gc_mka       # noqa: E402
import gc_tex       # noqa: E402
import gc_model     # noqa: E402
import ces          # noqa: E402
import mkd_model    # noqa: E402
import add_special  # noqa: E402
import add_style    # noqa: E402
from gc_sec import items as gc_items  # noqa: E402

PACKS = {
    "goro": ["goro.sec 1", "goro_ap.sec 1", "goro.mko 3", "sh_goro.sec 1", "fight_fx.mko 3",
             "blood_fx.mko 3", "goro_fx.mko 3", "shokan.mko 3", "style_shokan.sec 1", "kuatan.mko 3",
             "style_kuatan.sec 1", "goro_gauntlets.mko 3", "style_goro_gauntlets.sec 1",
             "goro_anims.sec 2", "fat_anims_goro_stab.sec 2", "fat_anims_goro_stretch.sec 2",
             "shokan_anims.sec 2", "kuatan_anims.sec 2", "goro_gauntlets_anims.sec 2"],
    "shaokahn": ["shaokahn.sec 1", "shaokahn_ap.sec 1", "shaokahn.mko 3", "sh_shaokahn.sec 1",
                 "fight_fx.mko 3", "blood_fx.mko 3", "shaokahn_fx.mko 3", "shk_1.mko 3",
                 "style_shk_1.sec 1", "shk_2.mko 3", "style_shk_2.sec 1", "shk_ham.mko 3",
                 "style_shk_ham.sec 1", "shaokahn_anims.sec 2", "fat_anims_shaokhan_golf.sec 2",
                 "fat_anims_shaokhan_homerun.sec 2", "shk_1_anims.sec 2", "shk_2_anims.sec 2",
                 "shk_ham_anims.sec 2"],
}
NOOP_NATIVE = 5          # Xbox natives 5-8 / 61 / 62 / 118 are the same empty function
# GameCube-only natives the recomp host implements in spare Xbox slots (roster.inc.c rs_gc_natives;
# slots 7 and 8 are the empty function above and no disc script calls them)
GC_HOST_NATIVES = {303: 7,   # _mks_set_flipped_bones(table): current object +0x8C = bone mirror table
                   1436: 8,  # _reset_fake_bone_matcher(matcher, v1, v2, v3, bone, obj, f): re-target a prop
                   304: 61,  # _mks_start_goro_arms_fixup(): upper arms follow the lower arms (slot 61: empty, unused)
                   1576: 62,  # _bone_matcher_child_set_offset(matcher, vec): matcher +0x3C (slot 62: empty, unused)
                   1104: 11,  # _get_taunts_performed(): Shao Kahn's taunt count (11/15: natives no disc
                   1105: 15}  # _increment_taunts_performed()          script or shipped mod calls)


def log(*a):
    print(*a)
    sys.stdout.flush()


def le_section(sec):
    """GameCube nested section -> little-endian layout with the item bytes still raw."""
    n = struct.unpack_from(">I", sec, 0x10)[0]
    out = bytearray(sec)
    out[0:4] = b" CES"
    for o in range(4, 0x1C, 4):
        out[o:o + 4] = sec[o:o + 4][::-1]
    out[8:12] = b"\0" * 4          # 4 in Armageddon's files; Deception skips the name table then
    for i in range(n):
        for k in range(4):
            o = 0x1C + 16 * i + 4 * k
            out[o:o + 4] = sec[o:o + 4][::-1]
    return bytes(out)


class XboxDonors:
    """items from the Xbox disc used as templates / same-named particle textures"""

    def __init__(self, xart):
        self.xart = xart
        d = open(os.path.join(xart, "mkda_drahmin.ssf"), "rb").read()
        T = ces.top_chunks(d)
        body = ces.nested_items(T[0][1])[1]
        self.body_tmpl = body[mkd_model.body_item(body)][2]
        self.tex_tmpl = next(b for t, n, b in add_special.sec_items(T[0][1]) if t == 3 and b[0])
        sh = add_special.sec_items(T[2][1])
        self.weapon_tmpl = next(b for t, n, b in sh if n == "WEAPON")
        # weapon trail: every Xbox fighter uses the same generic mesh (131 verts / 129 tris, skinned
        # to 13 trail bones, stride 24 + a separate skin VB); the engine drives it from the trail
        # bones, so it must keep that layout (a stride-86 build drew a garbled streak)
        self.trail_tmpl = next(b for t, n, b in sh if n == "WEAPON_TR")
        # unskinned prop template (props loaded by script native n1297 get no bone hierarchy)
        sz = ces.top_chunks(open(os.path.join(xart, "subzero.ssf"), "rb").read())
        self.static_tmpl = next(b for t, n, b in add_special.sec_items(sz[2][1]) if n == "ICEBLOCK")
        # placeholders for models the converter can't handle yet (by item name)
        self.fallback_models = {n: b for t, n, b in add_special.sec_items(T[0][1]) + sh if t == 4}
        self.particles = {}
        for f in ("baraka", "tanya", "boraicho", "subzero", "ermac", "skab", "scorpion"):
            try:
                names = add_style.pack_names(f + ".ssf")
            except BaseException:
                continue
            fd = open(os.path.join(xart, f + ".ssf"), "rb").read()
            FT = ces.top_chunks(fd)
            for i, (n_, t_) in enumerate(names):
                if n_.lower().startswith("sh_"):
                    for t, nm, b in add_special.sec_items(FT[i][1]):
                        if t == 2:
                            self.particles.setdefault(nm, b)
        # fx modules shared by every fighter
        names = add_style.pack_names("baraka.ssf")
        bd = ces.top_chunks(open(os.path.join(xart, "baraka.ssf"), "rb").read())
        self.modules = {n_: bd[i][1] for i, (n_, t_) in enumerate(names) if n_ in ("fight_fx.mko", "blood_fx.mko")}
        label = ces.top_chunks(open(os.path.join(xart, "baraka.ssf"), "rb").read())
        si = next(i for i, (n_, t_) in enumerate(names) if n_.startswith("style_"))
        self.label_tmpl = add_special.sec_items(label[si][1])[0][2]


def convert_texture_section(sec_items, donors, convert_particles=True):
    """{index: new bytes} for the texture items of a section (colour + _alpha merged)."""
    by_iname = {}
    for i, (t, n, b) in enumerate(sec_items):
        if t in (2, 3) and b.find(b"PAD32") > 0:
            by_iname[gc_tex.gc_header(b)[0]] = i
    rep = {}
    for i, (t, n, b) in enumerate(sec_items):
        if t not in (2, 3) or b.find(b"PAD32") < 0:
            continue
        if t == 2 and n in donors.particles and convert_particles:
            rep[i] = donors.particles[n]
            continue
        iname, w, h, px = gc_tex.decode_item(b)
        if iname and iname + "_alpha" in by_iname:
            a = sec_items[by_iname[iname + "_alpha"]][2]
            px = gc_tex.merge_alpha(px, gc_tex.decode_item(a)[3])
        tmpl = donors.label_tmpl if n.startswith("TGA_") else donors.tex_tmpl
        rep[i] = gc_tex.to_xbox_item(iname, w, h, px, tmpl)
    return rep


# GameCube -> Xbox atomic render type (MK atomic extension 0x895302 word 3), from every model item
# both discs share (tools: compare same-named sh_/stage items): 0x300 skinned weapon/body, 0x301
# reflection, 0x302/0x303 trail / additive, 0x304 shadow-ish props, 0x305 plain props (Sub-Zero's
# ICEBLOCK, Tanya's BLADE ...), 0x306 shadow box. The old "minus 0x100" rule drew Goro's sai props
# (0x305) with 0x205 = wrong shader (blue-green streaks).
GC_RENDER_TYPE = {0x300: 0x200, 0x301: 0x203, 0x302: 0x204, 0x303: 0x204, 0x304: 0x205,
                  0x305: 0x206, 0x306: 0x207}


def gc_atomic_ext(item):
    """the GameCube atomic's MK extension 0x895302 (16 bytes) with its render type word mapped to the
    Xbox value (GC_RENDER_TYPE)"""
    q = item.find(struct.pack("<I", 0x895302))
    if q < 0:
        return None
    w = list(struct.unpack_from("<4I", item, q + 12))
    w[3] = GC_RENDER_TYPE.get(w[3], w[3])
    return struct.pack("<4I", *w)


def trail_model(item, trail_tmpl, tex_names):
    """GC WEAPON_TR -> the Xbox generic trail mesh with the GC texture name written into its
    material's texture String chunk (in place; the name must fit the chunk)."""
    name = next((n for n in sorted(tex_names, key=len, reverse=True) if n and n.encode() in item and not n.endswith("_alpha")), None)
    if name is None:
        raise ValueError("no texture name found in the GC trail")
    out = bytearray(trail_tmpl)
    old = b"broadsword_trail"
    q = out.find(old)
    if q < 0 or struct.unpack_from("<I", out, q - 12)[0] != 2:
        raise ValueError("template trail texture String chunk not found")
    size = struct.unpack_from("<I", out, q - 8)[0]
    nb = name.encode()
    if len(nb) + 1 > size:
        raise ValueError("trail texture name %s longer than the template's chunk (%d)" % (name, size))
    out[q:q + size] = nb + b"\0" * (size - len(nb))
    out[0:8] = struct.pack("<2I", *struct.unpack_from(">2I", item, 0))   # texture range of this model
    return bytes(out), name


def convert_model(item, tmpl, static_tmpl=None, stride=86):
    g, fl, nodes, fw = gc_model.to_geo(item)
    if not g.skinned and static_tmpl is not None:
        out, info = mkd_model.build_static_item(static_tmpl, g, gc_atomic_ext(item), log=lambda *a: None)
        out = bytearray(out)
        out[0:8] = struct.pack("<2I", *struct.unpack_from(">2I", item, 0))
        return bytes(out), info
    out, info = mkd_model.build_item(tmpl, item, src={"geos": [g]}, src_framelist=(fl, nodes),
                                     src_fw=fw, src_skeleton=True, log=lambda *a: None, stride=stride)
    out = bytearray(out)
    out[0:8] = struct.pack("<2I", *struct.unpack_from(">2I", item, 0))   # texture range of this model
    return bytes(out), info


def convert_section(sec, name, donors):
    its = gc_items(sec)
    rep = {}
    if name.endswith("_anims.sec") or name.startswith("fat_anims"):
        for i, (t, n, b) in enumerate(its):
            if b[:4] == b"MKA\x03":
                rep[i] = gc_mka.convert(b)
        return mkd_model.rebuild_section(le_section(sec), rep)
    rep.update(convert_texture_section(its, donors))
    sh = name.startswith("sh_")
    tex_names = [gc_tex.gc_header(b)[0] for t, n, b in its if t in (2, 3) and b.find(b"PAD32") > 0]
    for i, (t, n, b) in enumerate(its):
        if t == 4 and sh and n == "WEAPON_TR":
            rep[i], tn = trail_model(b, donors.trail_tmpl, tex_names)
            log("    model %s: Xbox generic trail mesh, texture %s" % (n, tn))
        elif t == 4:
            try:
                if n == "REFLECT":
                    # untextured reflection/shadow mesh with its own small skeleton; the fighter's
                    # *_obj_to_shadow_bone_map indexes its bones, so a placeholder with fewer bones
                    # crashed on reflective stages (0x1368FE). Xbox layout: stride 22.
                    rep[i], info = convert_model(b, donors.fallback_models["REFLECT"], None, stride=22)
                else:
                    rep[i], info = convert_model(b, donors.weapon_tmpl if sh else donors.body_tmpl, donors.static_tmpl)
                log("    model %s: %d verts, %d tris" % (n, info["nv"], len(info["tris"])))
            except Exception as ex:
                fb = donors.fallback_models.get(n) or donors.fallback_models.get("WEAPON" if sh else "REFLECT")
                log("    model %s: NOT converted (%s) - Drahmin's Xbox %s used as a placeholder" % (n, ex, n if n in donors.fallback_models else "stand-in"))
                fb = bytearray(fb)
                fb[0:8] = struct.pack("<2I", *struct.unpack_from(">2I", b, 0))
                rep[i] = bytes(fb)
        elif t in (8, 1):
            rep[i] = b"".join(b[k:k + 4][::-1] for k in range(0, len(b) - 3, 4)) + b[len(b) - len(b) % 4:]
    return mkd_model.rebuild_section(le_section(sec), rep)


SOUND_BASE = {"goro": 0x7200, "shaokahn": 0x7400}
# Baraka's Xbox player data bank fields: fallback when a GameCube bank has no Xbox counterpart
XBOX_BANK_FALLBACK = {24: 56, 25: 88, 26: 135, 27: 104, 30: 154, 31: 153}


class Sounds:
    def __init__(self, base, cbank, fbank):
        import gc_sounds
        self.gc, xb = gc_sounds.tables()
        self.g2x = gc_sounds.gc_to_xbox()
        img = gc_sounds._Img(gc_sounds.XBE, False)
        self.xnames = gc_sounds._table(img, 0x003FDFF0, 1, 0x003FC490, 163)[1]
        gimg = gc_sounds._Img(gc_sounds.GC_ELF, True)
        self.gnames = gc_sounds._table(gimg, 0x80350618, 1, 0x8034CF94, 136)[1]
        self.base, self.c, self.f = base, cbank, fbank
        others = sorted(i for i, (b, e, g, c) in enumerate(self.gc)
                        if b and i not in self.g2x and b not in (cbank, fbank))
        self.other = {i: k for k, i in enumerate(others)}
        self.used = {}
        for b, e, g, c in self.gc:
            if b == fbank and e < 92:
                self.used[base + e] = (b, e, g, c)
        self.mapped = {}

    def bank_file(self, b):
        return b if b in (self.c, self.f) else "gc_" + b

    def map(self, gid):
        if gid in self.g2x:
            r = self.g2x[gid]
        elif gid >= len(self.gc) or not self.gc[gid][0]:
            return gid                                   # placeholder / not a sound id
        else:
            b, e, g, c = self.gc[gid]
            if b == self.f and e < 92:
                r = self.base + e
            elif b == self.c:
                r = self.base + 0x60 + e
            else:
                r = self.base + 0xA0 + self.other[gid]
            self.used[r] = (self.bank_file(b), e, g, c)
        self.mapped[gid] = r
        return r

    def bank(self, field, v):
        if v < len(self.gnames) and self.gnames[v] in self.xnames:
            return self.xnames.index(self.gnames[v])
        return XBOX_BANK_FALLBACK[field]

    def write(self, gsnd, mod, ini):
        import gc_audio
        out = os.path.join(mod, "files", "sndsxbox")
        for gb in sorted({b for b, e, g, c in self.gc if b and self.bank_file(b) in {u[0] for u in self.used.values()}}):
            ne, ns = gc_audio.convert_bank(gsnd, gb, out, self.bank_file(gb))
            log("sound bank %s -> %s (%d events, %d samples)" % (gb, self.bank_file(gb), ne, ns))
        with open(ini, "w") as f:
            f.write("voice_base = 0x%04X\n\n[sounds]\n" % self.base)
            for mid in sorted(self.used):
                b, e, g, c = self.used[mid]
                f.write("0x%04X = %s %d %.3f %d\n" % (mid, b, e, g, c))
        log("%d mod sounds -> %s; script sound ids mapped: %s" % (
            len(self.used), ini, " ".join("%d->0x%x" % kv for kv in sorted(self.mapped.items()))))


def build(gart, xart, fighter, out, gsnd=None, mod=None):
    base = fighter.replace("_alt", "")
    pack = PACKS[base]
    names = [p.rsplit(" ", 1)[0] for p in pack]
    if fighter.endswith("_alt"):
        # only the body sections and the base anims get an _alt name (GC goro_alt_file_table:
        # goro_alt.sec, goro_alt_ap.sec, goro_alt_anims.sec; every module/style is shared)
        alt = {base + ".sec", base + "_ap.sec", base + "_anims.sec"}
        names = [n.replace(base, fighter, 1) if n in alt else n for n in names]
    donors = XboxDonors(xart)
    secs = gc_mko.ssf_sections(os.path.join(gart, fighter + ".ssf"))
    assert len(secs) == len(names), (len(secs), len(names))
    new = []
    unmapped = {}
    snd = None
    if gsnd:
        b = base
        snd = Sounds(SOUND_BASE[base], {"goro": "c_goro", "shaokahn": "c_shao_kahn"}[b],
                     {"goro": "fighter_goro", "shaokahn": "fighter_sk"}[b])
    for i, ((t, c), name) in enumerate(zip(secs, names)):
        if name in donors.modules:
            new.append(donors.modules[name])
            log("  %2d %-30s from the Xbox disc" % (i, name))
        elif c[:4] != b"SEC ":
            m, un = gc_mko.convert_module(c, {}, lambda k: GC_HOST_NATIVES.get(k, NOOP_NATIVE), snd)
            for k, v in un.items():
                if k in GC_HOST_NATIVES:
                    continue
                unmapped["n%d %s" % (k, gc_mko.gc_name(k))] = v
            new.append(m)
            log("  %2d %-30s module%s" % (i, name, (" (GC-only natives -> stub: %s)" % un) if un else ""))
        else:
            log("  %2d %-30s section" % (i, name))
            new.append(convert_section(c, name, donors))
    # top-level Xbox .ssf: header like Midway's (count, "0.2", total size), sections 0x800-aligned
    n = len(new)
    hdr = bytearray(0x800)
    hdr[0:4] = b" CES"
    struct.pack_into("<3I", hdr, 4, 4, 0, 0x80)
    struct.pack_into("<I", hdr, 0x10, n)
    hdr[0x14:0x18] = b"0.2\0"
    struct.pack_into("<I", hdr, 0x1C, 1)
    outb = bytearray(hdr)
    ents = []
    for (t, c), data in zip(secs, new):
        outb += b"\0" * ((-len(outb)) % 0x800)
        ents.append((len(outb), len(data), 0, t))
        outb += data
    outb += b"\0" * ((-len(outb)) % 0x800)
    for i, e in enumerate(ents):
        struct.pack_into("<4I", outb, 0x20 + 16 * i, *e)
    struct.pack_into("<I", outb, 0x18, len(outb))
    open(out, "wb").write(outb)
    log("wrote %s (%d bytes, %d sections)" % (out, len(outb), n))
    if unmapped:
        log("GameCube-only natives replaced by the Xbox no-op native %d: %s" % (NOOP_NATIVE, unmapped))
    log("roster.ini: pack = " + ", ".join("%s %s" % (nm, p.rsplit(" ", 1)[1]) for nm, p in zip(names, pack)))
    log("roster.ini: module = " + next(nm for nm in names if nm.endswith(".mko") and nm.startswith(base)))
    if snd:
        snd.write(gsnd, mod, os.path.splitext(out)[0] + "_sounds.ini")


if __name__ == "__main__":
    if len(sys.argv) not in (5, 7):
        print(__doc__)
    else:
        build(*sys.argv[1:])
