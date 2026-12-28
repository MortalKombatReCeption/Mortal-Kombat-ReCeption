#!/usr/bin/env python3
"""
Mod build: compile src/inject/*.c -> flat binary at MODCODE VA, inject into a
copy of the original XBE, apply hooks from patches/hooks.toml.

  python3 tools/build.py            -> build/default.xbe

hooks.toml entries:
  [[call]]   at = 0x...  to = "symbol"            # retarget an existing E8 rel32 call
  [[jmp]]    at = 0x...  to = "symbol" size = N   # overwrite N bytes with JMP (rest NOP)
  [[midhook]] at = 0x... to = "symbol" size = N   # pushad; call sym; popad; <orig N bytes>; jmp back
                                                  # orig bytes must be position independent
  [[bytes]]  at = 0x...  data = "90 90"           # raw patch
Every entry may carry  expect = "e8 .. .. .. .."  (hex; '..' wildcard) checked
against the original bytes so a wrong address fails the build instead of the game.
"""
import os, re, struct, subprocess, sys, tomllib, glob, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from xbe import Xbe

ORIG = os.path.join(ROOT, "orig/mkd_clean.xbe")
if not os.path.exists(ORIG):
    ORIG = os.path.join(ROOT, "orig/mkd/default.xbe")
SRC = os.path.join(ROOT, "src/inject")
OUT = os.path.join(ROOT, "build")
CFLAGS = ["-m32", "-march=pentium3", "-O2", "-ffreestanding", "-fno-pic", "-fno-pie",
          "-fno-stack-protector", "-fno-asynchronous-unwind-tables", "-fno-builtin",
          "-mno-red-zone", "-fcf-protection=none", "-Wall", "-Werror=implicit-function-declaration",
          "-I", SRC]


def sh(*a):
    print(" ", " ".join(a)); subprocess.run(a, check=True)


def check_expect(x, at, expect):
    if not expect: return
    pat = expect.split()
    got = x.read_va(at, len(pat))
    for i, p in enumerate(pat):
        if p != ".." and int(p, 16) != got[i]:
            sys.exit(f"expect mismatch at {at:08X}: wanted {expect}, found {got.hex(' ')}")


def main():
    os.makedirs(OUT, exist_ok=True)
    x = Xbe(open(ORIG, "rb").read())
    base = x.next_free_va()
    hooks = tomllib.load(open(os.path.join(ROOT, "patches/hooks.toml"), "rb"))

    # midhook stubs are generated as asm so the linker resolves everything
    stubs = [".intel_syntax noprefix", ".section .text.stubs,\"ax\""]
    for i, h in enumerate(hooks.get("midhook", [])):
        orig = x.read_va(h["at"], h["size"])
        if orig[0] in (0xE8, 0xE9, 0xEB) or (orig[0] & 0xF0) == 0x70:
            sys.exit(f"midhook at {h['at']:08X}: first instruction is relative, choose another spot")
        stubs += [f".global __mid{i}", f"__mid{i}:", "pushfd", "pushad", "push esp",
                  f"call {h['to']}", "add esp,4", "popad", "popfd",
                  ".byte " + ",".join(str(b) for b in orig),
                  f"jmp {h['at'] + h['size']:#x}"]
    open(os.path.join(OUT, "stubs.s"), "w").write("\n".join(stubs) + "\n")

    objs = []
    for c in sorted(glob.glob(os.path.join(SRC, "*.c"))) + [os.path.join(OUT, "stubs.s")]:
        o = os.path.join(OUT, os.path.basename(c) + ".o")
        sh("gcc", *CFLAGS, "-c", c, "-o", o); objs.append(o)
    elf, binf = os.path.join(OUT, "mod.elf"), os.path.join(OUT, "mod.bin")
    sh("ld", "-m", "elf_i386", "-T", os.path.join(SRC, "link.ld"),
       "-T", os.path.join(SRC, "symbols.ld"), f"--defsym=__mod_base={base:#x}",
       "-Map", os.path.join(OUT, "mod.map"), "-o", elf, *objs)
    sh("objcopy", "-O", "binary", elf, binf)
    syms = {}
    for line in subprocess.run(["nm", elf], capture_output=True, text=True).stdout.splitlines():
        a, _, n = line.split(None, 2); syms[n] = int(a, 16)
    blob = open(binf, "rb").read()
    bss_end = syms.get("__mod_end", base + len(blob))
    x.add_section("MODCODE", base, blob, vsize=bss_end - base)
    print(f"MODCODE @ {base:08X}  file {len(blob):#x}  mem {bss_end - base:#x}")

    def target(name):
        if name not in syms: sys.exit(f"unknown hook target {name}")
        return syms[name]

    for h in hooks.get("call", []):
        check_expect(x, h["at"], h.get("expect"))
        assert x.read_va(h["at"], 1) == b"\xE8", f"no CALL at {h['at']:08X}"
        x.patch_va(h["at"], b"\xE8" + struct.pack("<i", target(h["to"]) - h["at"] - 5))
    for h in hooks.get("jmp", []):
        check_expect(x, h["at"], h.get("expect"))
        x.patch_va(h["at"], b"\xE9" + struct.pack("<i", target(h["to"]) - h["at"] - 5) + b"\x90" * (h["size"] - 5))
    for i, h in enumerate(hooks.get("midhook", [])):
        check_expect(x, h["at"], h.get("expect"))
        assert h["size"] >= 5
        x.patch_va(h["at"], b"\xE9" + struct.pack("<i", syms[f"__mid{i}"] - h["at"] - 5) + b"\x90" * (h["size"] - 5))
    for h in hooks.get("bytes", []):
        check_expect(x, h["at"], h.get("expect"))
        x.patch_va(h["at"], bytes.fromhex(h["data"]))

    out = os.path.join(OUT, "default.xbe")
    open(out, "wb").write(x.d)
    print("wrote", out)


if __name__ == "__main__":
    main()
