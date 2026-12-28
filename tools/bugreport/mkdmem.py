#!/usr/bin/env python3
"""Read a bug report memory snapshot (memory.bin, format MKDMEM01) written by mkd_recomp.

  mkdmem.py memory.bin regions                 list captured address ranges
  mkdmem.py memory.bin hex   ADDR [LEN]        hexdump (default 256 bytes)
  mkdmem.py memory.bin u32   ADDR [COUNT]      dwords
  mkdmem.py memory.bin f32   ADDR [COUNT]      floats
  mkdmem.py memory.bin str   ADDR              C string
  mkdmem.py memory.bin chase ADDR OFF [OFF..]  follow pointers: *(ADDR)+OFF -> ... and print the final dword
  mkdmem.py memory.bin find  HEXBYTES          search for a byte pattern (e.g. "4b6f6e7175657374")
  mkdmem.py memory.bin extract OUT.bin ADDR LEN  write a raw range to a file (e.g. for Ghidra)

Addresses are game (Xbox virtual) addresses, hex with or without 0x.
"""
import struct, sys


def load(path):
    with open(path, 'rb') as f:
        data = f.read()
    if data[:8] != b'MKDMEM01':
        sys.exit('not an MKDMEM01 file')
    regs, off = [], 8
    while off + 8 <= len(data):
        addr, ln = struct.unpack_from('<II', data, off)
        off += 8
        regs.append((addr, ln, off))
        off += ln
    return data, regs


class Mem:
    def __init__(self, path):
        self.data, self.regs = load(path)

    def read(self, addr, n):
        out = bytearray()
        while n > 0:
            for a, ln, off in self.regs:
                if a <= addr < a + ln:
                    k = min(n, a + ln - addr)
                    out += self.data[off + addr - a: off + addr - a + k]
                    addr += k; n -= k
                    break
            else:
                raise KeyError('address %08X not in snapshot' % addr)
        return bytes(out)

    def u32(self, addr):
        return struct.unpack('<I', self.read(addr, 4))[0]


def ranges(regs):
    merged = []
    for a, ln, _ in sorted(regs):
        if merged and merged[-1][1] == a:
            merged[-1][1] = a + ln
        else:
            merged.append([a, a + ln])
    return merged


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    m = Mem(sys.argv[1])
    cmd, args = sys.argv[2], sys.argv[3:]
    h = lambda s: int(s, 16)
    if cmd == 'regions':
        for lo, hi in ranges(m.regs):
            print('%08X-%08X  %8u KB' % (lo, hi, (hi - lo) // 1024))
    elif cmd == 'hex':
        a, n = h(args[0]), int(args[1], 0) if len(args) > 1 else 256
        b = m.read(a, n)
        for i in range(0, len(b), 16):
            row = b[i:i + 16]
            print('%08X  %-48s %s' % (a + i, ' '.join('%02X' % x for x in row),
                                      ''.join(chr(x) if 32 <= x < 127 else '.' for x in row)))
    elif cmd in ('u32', 'f32'):
        a, n = h(args[0]), int(args[1], 0) if len(args) > 1 else 8
        fmt = '<%d%s' % (n, 'I' if cmd == 'u32' else 'f')
        for i, v in enumerate(struct.unpack(fmt, m.read(a, 4 * n))):
            print('%08X  %s' % (a + 4 * i, ('%08X' % v) if cmd == 'u32' else repr(v)))
    elif cmd == 'str':
        a, s = h(args[0]), b''
        while len(s) < 4096:
            c = m.read(a + len(s), 1)
            if c == b'\0':
                break
            s += c
        print(s.decode('latin-1'))
    elif cmd == 'chase':
        a = h(args[0])
        for o in args[1:]:
            p = m.u32(a)
            print('[%08X] = %08X' % (a, p))
            a = p + h(o)
        print('[%08X] = %08X' % (a, m.u32(a)))
    elif cmd == 'find':
        pat = bytes.fromhex(args[0])
        for a, ln, off in m.regs:
            i = m.data.find(pat, off, off + ln)
            while i >= 0:
                print('%08X' % (a + i - off))
                i = m.data.find(pat, i + 1, off + ln)
    elif cmd == 'extract':
        with open(args[0], 'wb') as f:
            f.write(m.read(h(args[1]), int(args[2], 0)))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
