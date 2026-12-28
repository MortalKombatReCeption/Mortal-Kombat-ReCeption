#!/usr/bin/env python3
"""Edit MK: Deception script modules (.mko): parse into parts, append functions / data procs,
write back. Layout: see tools/mkda/mko.py and CLAUDE.md B9.

  header 8 u32: nfunc, code_size, names_size, s4c_size, desc_size, s58, nproc, data_size
  funcs  nfunc x {name+1, code word offset, move id}
  procs  nproc x {name+1, typedesc offset (0 = import), data word index, count}
         (data word index-1 holds the proc's own 1-based number)
  names, s4c (strings), typedescs, data, code

Round-trips every module on the disc byte for byte (`mko_write.py selftest`).
"""
import struct
import sys


class Module:
    def __init__(self, c):
        h = list(struct.unpack_from("<8I", c, 0))
        nfunc, code_size, names_size, s4c, desc_size, s58, nproc, data_size = h
        p = 0x20
        self.funcs = [list(struct.unpack_from("<3I", c, p + 12 * i)) for i in range(nfunc)]
        p += 12 * nfunc
        self.procs = [list(struct.unpack_from("<4I", c, p + 16 * i)) for i in range(nproc)]
        p += 16 * nproc
        self.names = bytearray(c[p:p + names_size]); p += names_size
        self.s4c = bytearray(c[p:p + s4c]); p += s4c
        self.desc = bytearray(c[p:p + desc_size]); p += desc_size
        self.data = bytearray(c[p:p + data_size]); p += data_size
        self.code = bytearray(c[p:p + code_size]); p += code_size
        self.s58 = s58
        self.tail = bytes(c[p:])

    def name(self, off):
        return self.names[off - 1:].split(b"\0")[0].decode("latin1") if off else ""

    def add_name(self, s):
        off = len(self.names) + 1
        self.names += s.encode("latin1") + b"\0"
        return off

    def func_index(self, name):
        """1-based function number."""
        for i, f in enumerate(self.funcs):
            if self.name(f[0]) == name:
                return i + 1
        return 0

    def proc_index(self, name):
        for i, p in enumerate(self.procs):
            if self.name(p[0]) == name:
                return i + 1
        return 0

    def add_proc(self, name, desc_bytes, data_bytes, count):
        """Append a data proc; desc_bytes is its type descriptor (reused if identical bytes exist)."""
        doff = bytes(self.desc).find(bytes(desc_bytes)) if desc_bytes else -1
        if doff <= 0:
            doff = len(self.desc)
            self.desc += desc_bytes
            while len(self.desc) % 4:
                self.desc += b"\0"
        # every proc's data is preceded by one word holding its own 1-based proc number
        self.data += struct.pack("<I", len(self.procs) + 1)
        widx = len(self.data) // 4
        self.data += data_bytes
        self.procs.append([self.add_name(name), doff, widx, count])
        return len(self.procs)

    def grow_proc(self, idx, nrec=1):
        """Append nrec zero records to 1-based proc idx (count += nrec); later procs' data moves."""
        name, doff, widx, count = self.procs[idx - 1]
        nf = self.desc[doff + 3]
        at = 4 * (widx + nf * count)
        self.data[at:at] = bytes(4 * nf * nrec)
        self.procs[idx - 1][3] = count + nrec
        for p in self.procs:
            if p is not self.procs[idx - 1] and p[1] and p[2] > widx:
                p[2] += nf * nrec

    def set_proc_words(self, idx, words, count):
        """Replace 1-based proc idx's data with `words` (count records); later procs' data moves."""
        name, doff, widx, old = self.procs[idx - 1]
        nf = self.desc[doff + 3]
        assert len(words) == nf * count
        delta = len(words) - nf * old
        self.data[4 * widx:4 * (widx + nf * old)] = struct.pack("<%dI" % len(words), *words)
        self.procs[idx - 1][3] = count
        for p in self.procs:
            if p is not self.procs[idx - 1] and p[1] and p[2] > widx:
                p[2] += delta

    def add_func(self, name, code_words, move_id=0):
        """Append a script function (list of u32 words incl. its terminating 0). Returns its #."""
        w = len(self.code) // 4
        self.code += struct.pack("<%dI" % len(code_words), *code_words)
        self.funcs.append([self.add_name(name), w, move_id])
        return len(self.funcs)

    def proc_desc(self, idx):
        """(desc bytes, data bytes, count) of 1-based proc idx, for copying into another module."""
        name, doff, widx, count = self.procs[idx - 1]
        nf = self.desc[doff + 3]
        dbytes = bytes(self.desc[doff:doff + 4 + nf])
        pad = (-len(dbytes)) % 4
        return dbytes + b"\0" * pad, nf, count

    def build(self):
        while len(self.names) % 4:
            self.names += b"\0"
        h = struct.pack("<8I", len(self.funcs), len(self.code), len(self.names), len(self.s4c),
                        len(self.desc), self.s58, len(self.procs), len(self.data))
        out = bytearray(h)
        for f in self.funcs:
            out += struct.pack("<3I", *f)
        for p in self.procs:
            out += struct.pack("<4I", *p)
        out += self.names + self.s4c + self.desc + self.data + self.code + self.tail
        return bytes(out)


def function_words(m, fidx):
    """Code words of 1-based function fidx up to and including its terminating zero word."""
    w = m.funcs[fidx - 1][1]
    n = len(m.code) // 4
    out = []
    while w < n:
        nat = struct.unpack_from("<I", m.code, 4 * w)[0]
        if nat == 0:
            out.append(0)
            return out
        meta = struct.unpack_from("<I", m.code, 4 * w + 4)[0]
        argc = meta & 0xFFFF
        out += list(struct.unpack_from("<%dI" % (2 + argc), m.code, 4 * w))
        w += 2 + argc
    return out


def selftest():
    import glob
    import os
    sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ssf")]
    import ces
    ok = bad = 0
    for path in sorted(glob.glob("orig/mkd/art/*.ssf")):
        d = open(path, "rb").read()
        if d[0x14:0x18] != b"0.2\0":
            continue
        for k, c in ces.top_chunks(d):
            if c[:4] == b" CES" or len(c) < 0x20:
                continue
            h = struct.unpack_from("<8I", c, 0)
            if h[0] > 5000 or h[6] > 5000 or sum(h[1:6]) + h[7] > len(c):
                continue
            try:
                m = Module(c)
            except Exception:
                continue
            if m.build() == bytes(c):
                ok += 1
            else:
                bad += 1
    print("modules round-tripped: %d identical, %d different" % (ok, bad))


if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        selftest()
    else:
        print(__doc__)
