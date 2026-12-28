#!/usr/bin/env python3
"""Read files from a GameCube disc image (.rvz / .wia from Dolphin, or a plain .iso / .gcm) or a Wii one (.rvz / .wia only).

usage: gcdisc.py list <image>
       gcdisc.py extract <image> <out dir> [path prefix ...]   (e.g. art/ sndsgc/ mk6gc_release.elf)

RVZ / WIA (Dolphin's docs/WiaAndRvz.md), big-endian:
  file head (0x48): magic 'RVZ\\x01' / 'WIA\\x01', version, compat, disc struct size, sha1,
    u64 iso size, u64 file size, sha1
  disc struct (at 0x48): disc type (1 GC), compression (0 none, 2 bzip2, 3 lzma, 4 lzma2, 5 zstd),
    level, chunk size, 0x80 bytes of disc header, partitions (Wii only), u32 n_raw, u64 raw off,
    u32 raw size, u32 n_groups, u64 group off, u32 group size, compressor data
  raw data entries (0x18: u64 disc offset, u64 size, u32 first group, u32 n groups) and group
    entries (RVZ 12 bytes: u32 offset/4, u32 size | 0x80000000 = compressed, u32 packed size;
    WIA 8 bytes) are stored compressed with the disc's method. A raw data range starts at its
    offset rounded down to 0x8000; each group covers chunk_size bytes of it.
  RVZ "packed" groups (packed size != 0): runs of {u32 n; n & 0x80000000 = junk (68-byte seed
    follows, the disc's pseudo-random padding: written as zeros here, it never holds file data),
    else n literal bytes}.
Wii: RVZ / WIA keep the partition data already decrypted, 0x7C00 bytes per 0x8000 sector (no keys needed);
  each group starts with its hash exception lists (u16 count, count x 22 bytes). The game partition holds
  a GameCube-style header and FST whose offsets are / 4.
GameCube file system: header u32 at 0x424 = FST offset, 0x428 = size; FST entries 12 bytes
{u8 is_dir, u24 name offset, u32 file offset / parent, u32 size / next index}, names after them.
"""
import bz2
import lzma
import os
import struct
import sys

try:
    from compression import zstd
except ImportError:            # Python < 3.14
    zstd = None


class Image:
    def __init__(self, path):
        self.f = open(path, "rb")
        magic = self.f.read(4)
        self.rvz = magic in (b"RVZ\x01", b"WIA\x01")
        self.is_rvz = magic == b"RVZ\x01"
        self.cache = {}
        self.part = None
        if self.rvz:
            self._open_wia()

    # ---------------------------------------------------------------- RVZ / WIA
    def _decomp(self, data):
        c = self.comp
        if c == 0 or c == 1:
            return data
        if c == 5:
            if zstd is None:
                raise RuntimeError("zstd needs Python 3.14+")
            return zstd.decompress(data)
        if c == 2:
            return bz2.decompress(data)
        if c in (3, 4):
            filt = [{"id": lzma.FILTER_LZMA1 if c == 3 else lzma.FILTER_LZMA2,
                     "dict_size": 1 << 26}]
            raise RuntimeError("LZMA-compressed RVZ/WIA is not supported; recompress with zstd in Dolphin")
        raise RuntimeError("unknown compression %d" % c)

    def _open_wia(self):
        f = self.f
        f.seek(0)
        h = f.read(0x48)
        disc_size = struct.unpack_from(">I", h, 12)[0]
        self.iso_size = struct.unpack_from(">Q", h, 0x24)[0]
        d = f.read(disc_size)
        self.disc_type, self.comp, _lvl, self.chunk = struct.unpack_from(">IIiI", d, 0)
        self.dhead = d[16:16 + 0x80]
        o = 16 + 0x80
        n_part, part_size, part_off = struct.unpack_from(">IIQ", d, o)
        o += 16 + 20
        n_raw, raw_off, raw_size, n_grp, grp_off, grp_size = struct.unpack_from(">IQIIQI", d, o)
        if self.disc_type not in (1, 2):
            raise RuntimeError("not a GameCube or Wii image (disc type %d)" % self.disc_type)
        f.seek(part_off)
        pt = f.read(n_part * part_size)
        # per partition: the two ranges {first sector, sectors, first group, groups} of its data
        self.parts = [[struct.unpack_from(">4I", pt, part_size * i + 16 + 16 * j) for j in (0, 1)] for i in range(n_part)]
        self.part = None
        f.seek(raw_off)
        raw = self._decomp(f.read(raw_size))
        self.raw = [struct.unpack_from(">QQII", raw, 0x18 * i) for i in range(n_raw)]
        f.seek(grp_off)
        g = self._decomp(f.read(grp_size))
        es = 12 if self.is_rvz else 8
        self.groups = []
        for i in range(n_grp):
            if self.is_rvz:
                off4, size, packed = struct.unpack_from(">III", g, es * i)
            else:
                off4, size = struct.unpack_from(">II", g, es * i)
                packed = 0
            self.groups.append((off4 * 4, size, packed))
        if self.disc_type == 2:
            self._open_wii()

    def _open_wii(self):
        """the partition with the game: the biggest one with a FST"""
        for p in sorted(self.parts, key=lambda p: -sum(r[1] for r in p)):
            self.part = p
            if struct.unpack(">I", self.read(0x18, 4))[0] == 0x5D1C9EA3:
                return
        raise RuntimeError("no Wii game partition found")

    def _read_part(self, pos, n):
        """bytes of the game partition's (decrypted) data"""
        first = self.part[0][0]
        step = self.chunk // 0x8000 * 0x7C00
        out = bytearray()
        while n > 0:
            for s0, ns, g0, ng in self.part:
                start, end = (s0 - first) * 0x7C00, (s0 - first + ns) * 0x7C00
                if start <= pos < end:
                    k, inner = divmod(pos - start, step)
                    want = min(step, end - start - k * step)
                    data = self._group(g0 + k, want, True)
                    m = min(n, want - inner)
                    c = data[inner:inner + m]
                    out += c + b"\0" * (m - len(c))
                    break
            else:
                m = min(n, 0x7C00)
                out += b"\0" * m
            pos += m
            n -= m
        return bytes(out)

    def _group(self, gi, want, wii=False):
        if gi in self.cache:
            return self.cache[gi]
        off, size, packed = self.groups[gi]
        comp = bool(size & 0x80000000) if self.is_rvz else self.comp > 1
        size &= 0x7FFFFFFF
        if size == 0:
            data = b"\0" * want
        else:
            self.f.seek(off)
            data = self.f.read(size)
            if comp:
                data = self._decomp(data)
            if wii:                          # skip the hash exception lists
                p = 0
                for _ in range(max(1, self.chunk // 0x200000)):
                    p += 2 + 22 * struct.unpack_from(">H", data, p)[0]
                data = data[(p if comp and self.comp > 1 else (p + 3) & ~3):]
            if packed:
                out = bytearray()
                p = 0
                while p < len(data) and len(out) < want:
                    n = struct.unpack_from(">I", data, p)[0]
                    p += 4
                    if n & 0x80000000:
                        out += b"\0" * (n & 0x7FFFFFFF)
                        p += 68
                    else:
                        out += data[p:p + n]
                        p += n
                data = bytes(out)
        if len(self.cache) > 64:
            self.cache.clear()
        self.cache[gi] = data
        return data

    def read(self, pos, n):
        if not self.rvz:
            self.f.seek(pos)
            return self.f.read(n)
        if self.part:
            return self._read_part(pos, n)
        out = bytearray()
        while n > 0:
            if pos < 0x80:
                k = min(n, 0x80 - pos)
                out += self.dhead[pos:pos + k]
            else:
                k = None
                for roff, rsize, g0, ng in self.raw:
                    start = roff - roff % 0x8000
                    end = roff + rsize
                    if start <= pos < end:
                        rel = pos - start
                        gi = g0 + rel // self.chunk
                        inner = rel % self.chunk
                        want = min(self.chunk, end - (start + (rel // self.chunk) * self.chunk))
                        data = self._group(gi, want)
                        k = min(n, want - inner)
                        chunk = data[inner:inner + k]
                        out += chunk + b"\0" * (k - len(chunk))
                        break
                if k is None:               # not covered: zeros
                    k = min(n, 0x8000 - pos % 0x8000)
                    out += b"\0" * k
            pos += k
            n -= k
        return bytes(out)

    # ---------------------------------------------------------------- GameCube FST
    def files(self):
        """{path: (offset, size)}"""
        mul = 4 if self.part else 1
        fst_off, fst_size = (v * mul for v in struct.unpack(">II", self.read(0x424, 8)))
        fst = self.read(fst_off, fst_size)
        n = struct.unpack_from(">I", fst, 8)[0]
        names = fst[12 * n:]
        out = {}
        stack = [(n, "")]                    # (end index, dir prefix)
        i = 1
        while i < n:
            while stack and i >= stack[-1][0]:
                stack.pop()
            w0, a, b = struct.unpack_from(">III", fst, 12 * i)
            noff = w0 & 0xFFFFFF
            name = names[noff:names.index(b"\0", noff)].decode("latin1")
            prefix = stack[-1][1] if stack else ""
            if w0 >> 24:
                stack.append((b, prefix + name + "/"))
            else:
                out[prefix + name] = (a * mul, b)
            i += 1
        return out

    def extract(self, out_dir, prefixes=None, progress=None):
        fl = self.files()
        sel = [p for p in sorted(fl) if not prefixes or any(p.lower().startswith(x.lower()) for x in prefixes)]
        for k, p in enumerate(sel):
            off, size = fl[p]
            dst = os.path.join(out_dir, p)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as o:
                pos = 0
                while pos < size:
                    n = min(1 << 22, size - pos)
                    o.write(self.read(off + pos, n))
                    pos += n
            if progress:
                progress(k + 1, len(sel), p)
        return len(sel)


def main():
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "list":
        for p, (o, s) in sorted(Image(a[1]).files().items()):
            print("%10d %s" % (s, p))
    elif len(a) >= 3 and a[0] == "extract":
        n = Image(a[1]).extract(a[2], a[3:] or None,
                                lambda k, t, p: print("[%d/%d] %s" % (k, t, p), flush=True))
        print("extracted %d files" % n)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
