#!/usr/bin/env python3
"""cpu_box.png (256x256, same layout as the select screen's PS_P2_HL) -> src/recomp/cpu_box.h: the visible part as BGRA
bytes for PLAYER VS CPU (vscpu.inc.c sends it instead of player 2's cursor box). CPU VS CPU's player 1 box:
make_cpu_box.py tools/menu/cpu_box_p1.png src/recomp/cpu_box_p1.h CPU1_BOX g_cpu_box_p1  (layout of PS_P1_HL)
usage: make_cpu_box.py [png] [out.h] [macro prefix] [array name]"""
import os
import sys
from PIL import Image

here = os.path.dirname(os.path.abspath(__file__))
src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "cpu_box.png")
out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, "..", "..", "src", "recomp", "cpu_box.h")
pre = sys.argv[3] if len(sys.argv) > 3 else "CPU_BOX"
arr = sys.argv[4] if len(sys.argv) > 4 else "g_cpu_box"
im = Image.open(src).convert("RGBA")
assert im.size == (256, 256), im.size
x0, y0, x1, y1 = im.split()[3].getbbox()
c = im.crop((x0, y0, x1, y1))
px = c.tobytes()
b = bytearray()
for i in range(0, len(px), 4):
    r, g, bl, a = px[i:i + 4]
    b += bytes((bl, g, r, a))
with open(out, "w") as f:
    f.write("/* made by tools/menu/make_cpu_box.py from tools/menu/%s: do not edit */\n" % os.path.basename(src))
    f.write("#define %s_X %d\n#define %s_Y %d\n#define %s_W %d\n#define %s_H %d\n" % (pre, x0, pre, y0, pre, x1 - x0, pre, y1 - y0))
    f.write("static const unsigned char %s[%d] = {\n" % (arr, len(b)))
    for i in range(0, len(b), 24):
        f.write("  " + ",".join(str(v) for v in b[i:i + 24]) + ",\n")
    f.write("};\n")
print(out, x0, y0, x1 - x0, y1 - y0)
