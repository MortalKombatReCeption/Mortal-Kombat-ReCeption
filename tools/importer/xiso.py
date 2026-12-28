#!/usr/bin/env python3
"""
Pure-Python Xbox XISO (XDVDFS) reader & extractor.
Works on Windows and Linux with no external binaries; supports both
standard XISOs (magic at 0x10000) and Redump full-disc images (0x18310000).
"""
import os
import struct

SECTOR = 2048
MAGIC = b"MICROSOFT*XBOX*MEDIA"
OFFSETS = (0x10000, 0x18310000, 0x0FD90000)


class XisoReader:
    def __init__(self, path: str):
        self.f = open(path, "rb")
        self.part_base = None
        for off in OFFSETS:
            self.f.seek(off)
            hdr = self.f.read(32)
            if len(hdr) == 32 and hdr[:20] == MAGIC:
                self.part_base = off - 32 * SECTOR
                self.root_sector, self.root_size = struct.unpack_from("<II", hdr, 20)
                break
        if self.part_base is None:
            self.f.close()
            raise ValueError(f"{path}: not a valid Xbox XISO image")

    def close(self):
        self.f.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def _read_dir(self, sector: int, size: int):
        if sector == 0 or size == 0:
            return
        self.f.seek(self.part_base + sector * SECTOR)
        buf = self.f.read(size)
        stack = [0]
        seen = set()
        while stack:
            off = stack.pop()
            if off in seen or off + 14 > len(buf):
                continue
            seen.add(off)
            left, right, start_sec, fsize, attr, nlen = struct.unpack_from("<HHIIBB", buf, off)
            if left and left != 0xFFFF:
                stack.append(left * 4)
            if right and right != 0xFFFF:
                stack.append(right * 4)
            name = buf[off + 14: off + 14 + nlen].decode("latin-1")
            yield name, bool(attr & 0x10), start_sec, fsize

    def walk(self):
        """Yield (rel_path, is_dir, start_sector, size) for every entry."""
        dirs = [("", self.root_sector, self.root_size)]
        while dirs:
            prefix, sec, sz = dirs.pop(0)
            for name, is_dir, fsec, fsz in self._read_dir(sec, sz):
                rel = f"{prefix}/{name}" if prefix else name
                yield rel, is_dir, fsec, fsz
                if is_dir:
                    dirs.append((rel, fsec, fsz))

    def extract_all(self, out_dir: str, progress=None):
        entries = list(self.walk())
        files = [e for e in entries if not e[1]]
        for rel, is_dir, _, _ in entries:
            if is_dir:
                os.makedirs(os.path.join(out_dir, rel), exist_ok=True)
        for idx, (rel, _, sec, sz) in enumerate(files):
            dst = os.path.join(out_dir, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            self.f.seek(self.part_base + sec * SECTOR)
            rem = sz
            with open(dst, "wb") as wf:
                while rem > 0:
                    chunk = self.f.read(min(rem, 1024 * 1024))
                    if not chunk:
                        break
                    wf.write(chunk)
                    rem -= len(chunk)
            if progress:
                progress(idx + 1, len(files), rel)
        return len(files)
