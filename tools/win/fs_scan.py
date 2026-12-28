#!/usr/bin/env python3
"""List every real fs:-prefixed instruction of the retail XBE (for the Windows build, where FS belongs to
Windows). Uses Ghidra's function list (ghidra/out/functions.tsv) to disassemble from real instruction
boundaries with objdump; prints  addr  bytes  instruction.  Usage: fs_scan.py <xbe> [out.tsv]"""
import re, struct, subprocess, sys, os

xbe = sys.argv[1]
d = open(xbe, "rb").read()
base = struct.unpack_from("<I", d, 0x104)[0]
nsec, sec_hdr = struct.unpack_from("<II", d, 0x11C)
secs = []
for i in range(nsec):
    flags, va, vsz, raw, rsz = struct.unpack_from("<5I", d, sec_hdr - base + i * 56)
    secs.append((va, vsz, raw, rsz, flags))
def raw_of(a):
    for va, vsz, raw, rsz, fl in secs:
        if va <= a < va + rsz: return raw + a - va
    return None
here = os.path.dirname(os.path.abspath(__file__))
funcs = []
for l in open(os.path.join(here, "../../ghidra/out/functions.tsv")):
    f = l.split("\t")
    funcs.append((int(f[0], 16), int(f[1])))
out = []
for a, n in funcs:
    r = raw_of(a)
    if r is None or 0x64 not in d[r:r + n]: continue
    txt = subprocess.run(["objdump", "-D", "-b", "binary", "-m", "i386", "--adjust-vma=%#x" % (a - r),
                          "--start-address=%#x" % r, "--stop-address=%#x" % (r + n), xbe],
                         capture_output=True, text=True).stdout
    for line in txt.splitlines():
        m = re.match(r"\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )+)\s*(.*)", line)
        if m and "%fs:" in m.group(3):
            out.append("%s\t%s\t%s" % (m.group(1), m.group(2).strip(), m.group(3).strip()))
res = "\n".join(out) + "\n"
if len(sys.argv) > 2: open(sys.argv[2], "w").write(res)
else: sys.stdout.write(res)
