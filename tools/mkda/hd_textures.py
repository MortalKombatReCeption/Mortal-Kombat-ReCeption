#!/usr/bin/env python3
"""HD texture pack for a converted fighter: upscale every named texture of a built MKD .ssf and
save it under the name the PC port's HD-texture system looks for (mkd_<w>x<h>_<hash>.png).

usage: hd_textures.py <built.ssf> <out_dir> [--scale 4] [--upscaler "cmd {in} {out}"]

The hash is texmod_hash() from src/pc/texmod.c over what mkd_recomp puts in the texture pool for
a P8 texture (format 5): the 1024-byte BGRA palette followed by the swizzled level-0 indices.
Default upscaler: Pillow Lanczos + a light unsharp mask. --upscaler runs an external tool instead
(for example an AI upscaler: "realesrgan-ncnn-vulkan -i {in} -o {out} -s 4").
"""
import os
import shlex
import struct
import subprocess
import sys
import tempfile

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
import ces          # noqa: E402
import mkda_tex     # noqa: E402

M64 = (1 << 64) - 1
P8_SWIZ = 5


def texmod_hash(w, h, fmt, data):
    x = 0x9E3779B97F4A7C15 ^ (w << 32) ^ (h << 8) ^ fmt
    n = len(data) // 8 * 8
    for i in range(0, n, 8):
        x ^= struct.unpack_from("<Q", data, i)[0]
        x = (x * 0xFF51AFD7ED558CCD) & M64
        x ^= x >> 32
    for b in data[n:]:
        x ^= b
        x = (x * 0x100000001B3) & M64
    x ^= x >> 33
    x = (x * 0xC4CEB9FE1A85EC53) & M64
    x ^= x >> 33
    return x


def textures(ssf):
    """yield (chunk, name, w, h, game_name, rgba_bytes) for every named texture in chunks 0/1."""
    d = open(ssf, "rb").read()
    for ci, (kind, c) in enumerate(ces.top_chunks(d)[:2]):
        r = ces.nested_items(c)
        if not r:
            continue
        for t, x, b in r[1]:
            nm = ces.name_of(b)
            if not nm or not mkda_tex.is_texture(b):
                continue
            tx = mkda_tex.decode_mkd(b)
            w, h = tx["w"], tx["h"]
            raw = tx["palette"] + b[tx["pix_off"]:tx["pix_off"] + w * h]
            hs = texmod_hash(w, h, P8_SWIZ, raw)
            pal = tx["palette"]
            rgba = bytearray()
            for i in tx["pixels"]:
                bb, g, rr, a = pal[4 * i:4 * i + 4]
                rgba += bytes((rr, g, bb, a))
            yield ci, nm, w, h, "mkd_%dx%d_%016x" % (w, h, hs), bytes(rgba)


def upscale(img, scale, cmd):
    from PIL import Image, ImageFilter
    if cmd:
        with tempfile.TemporaryDirectory() as td:
            i, o = os.path.join(td, "in.png"), os.path.join(td, "out.png")
            img.save(i)
            subprocess.run([a.format(**{"in": i, "out": o}) for a in shlex.split(cmd)], check=True)
            return Image.open(o).convert("RGBA")
    w, h = img.size
    rgb = img.convert("RGB").resize((w * scale, h * scale), Image.LANCZOS)
    rgb = rgb.filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=2))
    a = img.getchannel("A").resize((w * scale, h * scale), Image.LANCZOS)
    rgb.putalpha(a)
    return rgb


def main():
    from PIL import Image
    args = sys.argv[1:]
    scale, cmd = 4, None
    if "--scale" in args:
        i = args.index("--scale"); scale = int(args[i + 1]); del args[i:i + 2]
    if "--upscaler" in args:
        i = args.index("--upscaler"); cmd = args[i + 1]; del args[i:i + 2]
    ssf, out = args[0], args[1]
    os.makedirs(out, exist_ok=True)
    for ci, nm, w, h, gname, rgba in textures(ssf):
        img = Image.frombytes("RGBA", (w, h), rgba)
        big = upscale(img, scale, cmd)
        p = os.path.join(out, "%s_%s.png" % (nm, gname))
        big.save(p)
        print("[%d] %-18s %dx%d -> %s (%dx%d)" % (ci, nm, w, h, os.path.basename(p), big.width, big.height))


if __name__ == "__main__":
    main()
