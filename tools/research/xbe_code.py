"""Small helpers for comparing functions of two XBEs: section mapping, reading, and an address-free signature of a
function (objdump disassembly: mnemonics + operands with addresses / big immediates masked)."""
import re
import struct
import subprocess
import tempfile
import os


class Xbe:
    def __init__(self, path):
        self.d = open(path, "rb").read()
        d = self.d
        base = struct.unpack_from("<I", d, 0x104)[0]
        ns = struct.unpack_from("<I", d, 0x11C)[0]
        sh = struct.unpack_from("<I", d, 0x120)[0] - base
        self.secs = [struct.unpack_from("<5I", d, sh + 56 * i)[1:] for i in range(ns)]

    def off(self, va):
        for v, vs, ra, rs in self.secs:
            if v <= va < v + min(vs, rs if rs else vs):
                return ra + va - v
        return None

    def u32(self, va):
        o = self.off(va)
        return None if o is None else struct.unpack_from("<I", self.d, o)[0]

    def code(self, va, n=600):
        o = self.off(va)
        return self.d[o:o + n] if o is not None else b""

    def is_code(self, va):
        o = self.off(va)
        return o is not None and va < 0x400000


_DIS = {}


def disasm(blob, va):
    fd, p = tempfile.mkstemp(suffix=".bin")
    os.write(fd, blob)
    os.close(fd)
    r = subprocess.run(["objdump", "-D", "-b", "binary", "-m", "i386", "--adjust-vma=%#x" % va, p],
                       capture_output=True, text=True).stdout
    os.unlink(p)
    out = []
    for l in r.splitlines():
        m = re.match(r"\s*([0-9a-f]+):\s+(?:[0-9a-f]{2} )+\s*(.*)", l)
        if m and m.group(2):
            out.append((int(m.group(1), 16), m.group(2).strip()))
    return out


def signature(x, va, maxins=120):
    """[(mnemonic, masked operands)] until the first ret (or jmp to elsewhere at depth 0 after a ret-less tail)"""
    key = (id(x), va)
    if key in _DIS:
        return _DIS[key]
    sig, calls = [], []
    for a, t in disasm(x.code(va, 1200), va):
        mn = t.split()[0]
        ops = t[len(mn):].strip()
        tgt = re.match(r"(?:0x)?([0-9a-f]+)\s*$", ops)
        if mn in ("call", "jmp") and tgt:
            calls.append(int(tgt.group(1), 16))
            ops = "T"
        ops = re.sub(r"0x[0-9a-f]{5,}", "A", ops)          # addresses / big constants
        ops = re.sub(r"\b[0-9a-f]{5,}\b", "A", ops)
        sig.append(mn + " " + ops)
        if len(sig) >= maxins or mn.startswith("ret"):
            break
    _DIS[key] = (sig, calls)
    return sig, calls


def deep(x, va, depth=1):
    """signature of the function and of the functions it calls (depth levels), as one list"""
    sig, calls = signature(x, va)
    out = list(sig)
    if depth:
        for c in calls[:4]:
            if x.is_code(c):
                out += ["--"] + deep(x, c, depth - 1)
    return out


def similar(a, b):
    import difflib
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
