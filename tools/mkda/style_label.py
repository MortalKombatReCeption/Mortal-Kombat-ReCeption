#!/usr/bin/env python3
"""Build an MKD fighting-style label section (style_<x>.sec) from an MKDA style label texture.

usage: style_label.py <template.ssf> <template chunk> <mkda.ssf> <mkda chunk> <TGA_NAME> <out.sec> [hue_shift_deg]
  e.g. style_label.py orig/mkd/art/baraka.ssf 10 reptile.ssf 6 TGA_STYLE_CRAB style_crab.sec
MKD style sections hold one 256x32 P8 label (2 mip levels) named in the section's name table at
0x2C (header 0x1C bytes + one 16-byte entry). The MKDA label is placed at the left of a
transparent canvas of the template's size, and its palette hue is shifted (default +40 degrees,
MKDA orange -> MKD lime) so it matches Deception's HUD.
"""
import colorsys
import os
import struct
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces        # noqa: E402
import mkda_tex   # noqa: E402
import mkd_model  # noqa: E402


def width(sp, sc):
    """pixel width of the MKDA label (the HUD places player 2's label by it: <style>_data field 4)"""
    s = mkda_tex.decode_mkda(ces.nested_items(ces.top_chunks(open(sp, "rb").read())[int(sc)][1])[1][0][2])
    return 1 + max(x for x in range(s["w"]) if any(s["palette"][4 * s["pixels"][y * s["w"] + x] + 3] > 40 for y in range(s["h"])))


def main():
    tp, tc, sp, sc, name, outp = sys.argv[1:7]
    shift = float(sys.argv[7]) if len(sys.argv) > 7 else 40.0
    sec = bytearray(ces.top_chunks(open(tp, "rb").read())[int(tc)][1])
    old_item = ces.nested_items(bytes(sec))[1][0][2]
    t = mkda_tex.decode_mkd(old_item)
    s = mkda_tex.decode_mkda(ces.nested_items(ces.top_chunks(open(sp, "rb").read())[int(sc)][1])[1][0][2])
    W, H = t["w"], t["h"]
    assert s["w"] <= W and s["h"] <= H, "MKDA label bigger than the template's"
    pal = bytearray(s["palette"])
    for i in range(256):
        b, g, r, a = pal[4 * i:4 * i + 4]
        h, l, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        r2, g2, b2 = colorsys.hls_to_rgb((h + shift / 360) % 1, l, sat)
        pal[4 * i:4 * i + 3] = bytes([round(b2 * 255), round(g2 * 255), round(r2 * 255)])
    clear = min(range(256), key=lambda i: s["palette"][4 * i + 3])     # most transparent entry
    lin = [clear] * (W * H)
    for y in range(s["h"]):
        lin[y * W:y * W + s["w"]] = s["pixels"][y * s["w"]:(y + 1) * s["w"]]
    item = bytearray(old_item)
    item[t["pal_off"]:t["pal_off"] + 1024] = pal
    q = t["pix_off"]
    w, h = W, H
    for lvl in range(t["levels"]):
        item[q:q + w * h] = mkda_tex.swizzle(lin, w, h)
        q += w * h
        lin = [lin[(2 * y) * w + 2 * x] for y in range(h // 2) for x in range(w // 2)]
        w, h = w // 2, h // 2
    n = struct.unpack_from("<I", sec, 0x14)[0]
    nm = name.encode()
    assert len(nm) < n, "name longer than the template's name table"
    sec[0x2C:0x2C + n] = nm + b"\0" * (n - len(nm))
    open(outp, "wb").write(mkd_model.rebuild_section(bytes(sec), {0: bytes(item)}))
    print("wrote %s (%s, %dx%d label from %dx%d, %d levels)" % (outp, name, W, H, s["w"], s["h"], t["levels"]))


if __name__ == "__main__":
    main()
