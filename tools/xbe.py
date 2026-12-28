#!/usr/bin/env python3
"""
Minimal XBE rewriter used by the mod framework.

  * add_section(): appends a new preloaded RWX section (our injected C code)
  * patch_va():    overwrites bytes at a virtual address inside an existing section

Adding a section header requires shifting everything in the image header that
follows the section-header array by 0x38 bytes and fixing every pointer that
pointed past it. The Deception header has ~0x3D4 bytes of slack before the
first section's raw data at 0x1000, so one (or a few) extra sections fit.

Signatures/digests are NOT recomputed: works on xemu and modded consoles
(which do not verify retail signatures), not on a stock retail console.
"""
import struct

SEC_HDR = 0x38
F_WRITABLE, F_PRELOAD, F_EXEC = 1, 2, 4
F_HEAD_RO, F_TAIL_RO = 0x10, 0x20


def _align(x, a): return (x + a - 1) & ~(a - 1)


class Xbe:
    def __init__(self, data: bytes):
        self.d = bytearray(data)
        assert self.d[:4] == b"XBEH"

    # --- raw helpers -------------------------------------------------------
    def u32(self, o): return struct.unpack_from("<I", self.d, o)[0]
    def w32(self, o, v): struct.pack_into("<I", self.d, o, v & 0xFFFFFFFF)

    @property
    def base(self): return self.u32(0x104)
    @property
    def hdr_size(self): return self.u32(0x108)
    @property
    def nsec(self): return self.u32(0x11C)
    @property
    def sec_hdr_off(self): return self.u32(0x120) - self.base

    def sections(self):
        out = []
        for i in range(self.nsec):
            o = self.sec_hdr_off + i * SEC_HDR
            fl, va, vs, raw, rs, nm = struct.unpack_from("<6I", self.d, o)
            no = nm - self.base
            name = self.d[no:self.d.index(0, no)].decode()
            out.append(dict(i=i, off=o, flags=fl, va=va, vsize=vs, raw=raw, rsize=rs, name=name))
        return out

    def va_to_file(self, va):
        for s in self.sections():
            if s["va"] <= va < s["va"] + s["rsize"]:
                return s["raw"] + va - s["va"]
        raise ValueError(f"VA {va:08X} not file-backed")

    def patch_va(self, va, data: bytes):
        o = self.va_to_file(va)
        end = self.va_to_file(va + len(data) - 1)
        assert end == o + len(data) - 1, "patch crosses section boundary"
        self.d[o:o + len(data)] = data

    def read_va(self, va, n):
        o = self.va_to_file(va)
        return bytes(self.d[o:o + n])

    # --- section insertion -------------------------------------------------
    def _first_raw(self):
        return min(s["raw"] for s in self.sections())

    def add_section(self, name: str, va: int, data: bytes, vsize: int = None):
        base = self.base
        shift_at = self.sec_hdr_off + self.nsec * SEC_HDR      # file offset of insertion point
        shift_va = shift_at + base
        hs = self.hdr_size
        extra = name.encode() + b"\0"
        new_hs = _align(hs + SEC_HDR, 4)
        name_off = new_hs
        new_hs = _align(name_off + len(extra), 4)
        ref_off = new_hs                                       # head/tail page refcounts (2x u16)
        new_hs += 4
        if new_hs > self._first_raw():
            raise RuntimeError("no slack in XBE header for another section")

        def fix(v):  # pointer fix-up for anything located after the insertion point
            return v + SEC_HDR if shift_va <= v < base + hs else v

        # 1) pointers in the image header
        for off in (0x118, 0x120, 0x14C, 0x150, 0x154, 0x164, 0x168, 0x16C, 0x170):
            self.w32(off, fix(self.u32(off)))
        # TLS and PE fields point outside the header; untouched.
        # 2) pointers inside each existing section header (name, head ref, tail ref)
        for s in self.sections():
            o = s["off"]
            for fo in (0x14, 0x1C, 0x20):
                self.w32(o + fo, fix(self.u32(o + fo)))
        # 3) physically shift header bytes
        self.d[shift_at + SEC_HDR:hs + SEC_HDR] = self.d[shift_at:hs]
        self.d[shift_at:shift_at + SEC_HDR] = b"\0" * SEC_HDR
        # header pointers moved too (the section array itself is before shift_at, so no move)
        # 4) write name + refcounts in the new slack
        self.d[name_off:name_off + len(extra)] = extra
        self.d[ref_off:ref_off + 4] = b"\0" * 4

        # 5) append raw data at end of file, page aligned
        raw = _align(len(self.d), 0x1000)
        self.d.extend(b"\0" * (raw - len(self.d)))
        self.d.extend(data)
        self.d.extend(b"\0" * (_align(len(self.d), 0x1000) - len(self.d)))

        vsize = vsize or len(data)
        struct.pack_into("<9I", self.d, shift_at,
                         F_WRITABLE | F_PRELOAD | F_EXEC,
                         va, vsize, raw, len(data),
                         base + name_off,
                         0,                          # section ref count
                         base + ref_off, base + ref_off + 2)
        # digest (20 bytes) left zero
        self.w32(0x11C, self.nsec + 1)
        self.w32(0x108, new_hs)
        self.w32(0x10C, max(self.u32(0x10C), _align(va + vsize, 0x1000) - base))
        return raw

    def next_free_va(self):
        return _align(max(s["va"] + s["vsize"] for s in self.sections()), 0x1000)
