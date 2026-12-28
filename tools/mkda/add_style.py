#!/usr/bin/env python3
"""Give a converted fighter one of Deception's own fighting styles, taken from another fighter.

usage: add_style.py <fighter.ssf> <donor.ssf> <slot 1-3> <style.mko> <style.sec> <anims.sec> <out.ssf>
       add_style.py <fighter.ssf> - <slot> <style.mko file> <style.sec file> <anims.sec file> <out.ssf>
  e.g. add_style.py mkda_reptile.ssf orig/mkd/art/baraka.ssf 1 hunggar.mko style_hung_gar.sec hunggar_anims.sec out.ssf
The donor's three sections are found through its pack table in the XBE (the .ssf itself has no
names), appended to the fighter file, and style slot <slot> in the fighter's main .mko (top
section 3, the `*_styles` strings, 16-byte slots) is renamed to <style.mko>.
Prints the roster.ini `extra =` line the new sections need.
"""
import os
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mkd_model    # noqa: E402

XBE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "orig", "mkd", "default.xbe")


def pack_names(ssf_name):
    """[(record name, type)] per top section of a built-in fighter .ssf, from the XBE pack table."""
    x = open(XBE, "rb").read()

    def rd(va, n):
        off = va - 0x380880 + 0x372000 if 0x380880 <= va < 0x3E3580 else va - 0x3E3580 + 0x3D5000
        return x[off:off + n]

    def s(va):
        return rd(va, 48).split(b"\0")[0].decode("latin1")
    # a fighter's pack or its alternate-costume pack; Li Mei / Liu Kang only list <x>_alt.ssf (same
    # section layout as <x>.ssf), so <x>.ssf also matches <x>_alt.ssf
    want = {ssf_name.lower(), ssf_name.lower().replace(".ssf", "_alt.ssf")}
    for cid in range(41):
        nm, pack0, alt, mkon = struct.unpack("<4I", rd(0x3F89E0 + cid * 16, 16))
        pack = None
        for cand in (pack0, alt):
            if not cand:
                continue
            rec0 = struct.unpack("<I", rd(cand, 4))[0]
            if s(struct.unpack("<I", rd(rec0, 4))[0]).lower() in want:
                pack = cand
                break
        if pack is None:
            continue
        out = []
        for k in range(64):
            rec, off, sz = struct.unpack("<3I", rd(pack + 12 + 12 * k, 12))
            if rec == 0:
                break
            n_, p_, t_ = struct.unpack("<3I", rd(rec, 12))
            out.append((s(n_), t_))
        return out
    raise SystemExit("no built-in fighter uses " + ssf_name)


def main():
    fighter, donor, slot, smko, ssec, sanims, out = sys.argv[1:8]
    slot = int(slot)
    d = open(fighter, "rb").read()
    extra, line = [], []
    if donor == "-":
        # the three sections are files (e.g. from style_translate.py); section kinds as Hung Gar's
        for path, kind, rtype in ((smko, 1, 3), (ssec, 2, 1), (sanims, 3, 2)):
            extra.append((kind, open(path, "rb").read()))
            line.append("%s %d" % (os.path.basename(path), rtype))
        smko = os.path.basename(smko)
    else:
        dd = open(donor, "rb").read()
        names = pack_names(os.path.basename(donor))
        n = struct.unpack_from("<I", dd, 0x10)[0]
        ents = [struct.unpack_from("<4I", dd, 0x20 + 16 * i) for i in range(n)]
    for want in ((smko, ssec, sanims) if donor != "-" else ()):
        idx = [i for i, (nm, t) in enumerate(names) if nm.lower() == want.lower()]
        if not idx:
            raise SystemExit("%s has no %s" % (donor, want))
        i = idx[0]
        off, sz, _, kind = ents[i]
        extra.append((kind, dd[off:off + sz]))
        line.append("%s %d" % (names[i][0], names[i][1]))
    # rename the style slot in the fighter's main .mko (top section 3)
    tops = ces.top_chunks(d)
    mk = bytearray(tops[3][1])
    h = struct.unpack_from("<8I", mk, 0)
    p = 0x20 + 12 * h[0] + 16 * h[6] + h[2]
    s4 = bytes(mk[p:p + h[3]])
    slots = [i for i in range(0, len(s4), 4) if s4[i:i + 4] and s4[i:].split(b"\0")[0].endswith(b".mko")
             and (i == 0 or s4[i - 1] == 0)]
    styles = []
    for i in slots:
        nm = s4[i:].split(b"\0")[0]
        if nm not in (b"fight_fx.mko", b"blood_fx.mko") and len(styles) < 3:
            styles.append(i)
    if slot < 1 or slot > len(styles):
        raise SystemExit("fighter has %d style slots" % len(styles))
    at = p + styles[slot - 1]
    new = smko.encode() + b"\0"
    if len(new) > 16:
        raise SystemExit("style module name too long for a 16-byte slot")
    mk[at:at + len(new)] = new
    print("style slots:", [s4[i:].split(b"\0")[0].decode() for i in styles], "-> slot %d = %s" % (slot, smko))
    d = mkd_model.rebuild_ssf(d, {3: bytes(mk)})
    d = mkd_model.append_sections(d, extra)
    open(out, "wb").write(d)
    print("wrote", out)
    print("roster.ini:  extra = " + ", ".join(line))


if __name__ == "__main__":
    main()
