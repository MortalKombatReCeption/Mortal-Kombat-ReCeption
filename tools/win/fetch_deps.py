#!/usr/bin/env python3
"""Download, check and unpack everything the Windows build needs (run by build_windows.bat).

  fetch_deps.py <deps folder>

Reads tools/win/deps.txt (kind, SHA-256, URL). Every file is downloaded into <deps>/dl and its SHA-256 compared with
the list; a file that differs is deleted and the script stops (exit 1) before anything is unpacked or run. Files
already there with the right hash are not downloaded again. Then:
  llvm    -> <deps>/llvm-mingw          (clang for Windows)
  sdl2    -> <deps>/sdl2                (SDL2-devel mingw kit)
  ffmpeg  -> <deps>/ffmpeg              (FFmpeg shared libraries + headers)
  msys    -> <deps>/gtk3/ucrt64         (MSYS2 packages of the GTK3 runtime for the launcher; .tar.zst, unpacked with
                                         the zstandard wheel = kind zstd)
  python, wheel -> <deps>/dl/py         (embeddable Python + wheels, read by tools/win/package_tools.py)
Only the Python standard library (+ the checked zstandard wheel) is used, so the embeddable Python can run it.
"""
import hashlib
import os
import shutil
import sys
import tarfile
import time
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))


def read_list():
    out = []
    for l in open(os.environ.get("MKD_DEPS_LIST") or os.path.join(HERE, "deps.txt"), encoding="utf-8"):   # override: tests
        l = l.split("#", 1)[0].split()
        if len(l) == 3:
            out.append((l[0], l[1].lower(), l[2]))
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def download(url, path, want):
    if os.path.exists(path) and sha256(path) == want:
        print("  have      %s" % os.path.basename(path))
        return
    for attempt in range(3):
        try:
            print("  download  %s" % url, flush=True)
            req = urllib.request.Request(url, headers={"User-Agent": "mkdecomp-build"})
            with urllib.request.urlopen(req, timeout=120) as r, open(path + ".part", "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            os.replace(path + ".part", path)
            break
        except OSError as e:
            print("    failed (%s)%s" % (e, ", trying again" if attempt < 2 else ""))
            time.sleep(3)
    else:
        raise SystemExit("could not download %s" % url)
    got = sha256(path)
    if got != want:
        os.remove(path)
        raise SystemExit("SHA-256 MISMATCH for %s\n  expected %s\n  got      %s\nThe file was deleted; nothing was "
                         "unpacked or run. If the project moved to a newer version, update tools/win/deps.txt."
                         % (os.path.basename(path), want, got))
    print("    sha256 ok")


def safe_zip(path, dest):
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            t = os.path.realpath(os.path.join(dest, n))
            if not t.startswith(os.path.realpath(dest) + os.sep) and t != os.path.realpath(dest):
                raise SystemExit("%s: unsafe path %s" % (path, n))
        z.extractall(dest)
        return {n.split("/")[0] for n in z.namelist()}


def only_top(dest, tops, name):
    """the archive's single top folder -> dest/name"""
    tops = [t for t in tops if t]
    if len(tops) != 1:
        raise SystemExit("unexpected archive layout for %s: %s" % (name, tops))
    tgt = os.path.join(dest, name)
    if os.path.exists(tgt):
        shutil.rmtree(tgt)
    os.rename(os.path.join(dest, tops[0]), tgt)


def tar_members(tf, dest, strip=None):
    tops = set()
    for m in tf:
        if m.issym() or m.islnk() or m.isdev():
            continue                                  # no links on Windows; the packages need none
        n = m.name.lstrip("./")
        if strip is not None:
            if not n.startswith(strip):
                continue                              # .PKGINFO, .BUILDINFO, .MTREE
        if ".." in n.split("/") or n.startswith("/"):
            raise SystemExit("unsafe path in archive: %s" % m.name)
        m.name = n
        tops.add(n.split("/")[0])
        tf.extract(m, dest, set_attrs=False)
    return tops


def main(deps):
    deps = os.path.abspath(deps)
    dl = os.path.join(deps, "dl")
    pydl = os.path.join(dl, "py")
    os.makedirs(pydl, exist_ok=True)
    items = read_list()
    print("Downloading and checking %d files..." % len(items))
    files = []
    for kind, want, url in items:
        name = url.rsplit("/", 1)[1]
        path = os.path.join(pydl if kind in ("python", "wheel") else dl, name)
        download(url, path, want)
        files.append((kind, path))
    print("All %d files match their SHA-256. Unpacking..." % len(files))
    zw = next(p for k, p in files if k == "zstd")
    zdir = os.path.join(deps, "zstd")
    safe_zip(zw, zdir)
    sys.path.insert(0, zdir)
    try:
        import zstandard

        def zst(f):
            return zstandard.ZstdDecompressor().stream_reader(f)
    except ImportError:                    # Python 3.14+ (tests on Linux): the standard library reads zstd too
        from compression import zstd as _z

        def zst(f):
            return _z.ZstdFile(f)
    gtk = os.path.join(deps, "gtk3")
    for kind, path in files:
        if kind == "llvm":
            only_top(deps, safe_zip(path, deps), "llvm-mingw")
        elif kind == "ffmpeg":
            only_top(deps, safe_zip(path, deps), "ffmpeg")
        elif kind == "sdl2":
            with tarfile.open(path, "r:gz") as tf:
                only_top(deps, tar_members(tf, deps), "sdl2")
        elif kind == "msys":
            with open(path, "rb") as f, zst(f) as r, \
                    tarfile.open(fileobj=r, mode="r|") as tf:
                tar_members(tf, gtk, strip="ucrt64/")
    print("Unpacked into %s" % deps)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
