#!/usr/bin/env python3
"""Windows bundle of the mod tools (fighter importer, Kreate-A-Fighter's maker, character editor, arena editor).

    python3 tools/win/package_tools.py [--out build/win/tools]

Runs on Linux or Windows (plain Python, no Windows programs needed). Inputs, from third_party/win/dl/py:
python-3.12.10-embed-amd64.zip + the win_amd64 wheels of PySide6-Essentials, shiboken6, numpy, Pillow, PyOpenGL.
Output folder (tools/win/package_windows.sh puts it into <package>\\runtime):

    python\\          the embeddable Python with the wheels unpacked into Lib\\site-packages
    tools\\           the tools as plain .py files (they find their data next to themselves)

The starters in the game folder (src/win_starter) point MKD_PYTHON / MKD_TOOLS_DIR here; the editors start through
tools\\win_start.py (log + error box, pythonw.exe has no console).
"""
import argparse
import glob
import os
import shutil
import struct
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
DL = os.environ.get("MKD_WIN_PY_DL") or os.path.join(REPO, "third_party", "win", "dl", "py")   # build_windows.bat sets it
SKIP_TOP = {"headless", "research", "appimage", "win", "SofdecVideoTools", "__pycache__", "gow", "bin"}   # gow: retired tools; bin: Linux extract-xiso
WHEELS = ("pyside6_essentials-*-win_amd64.whl", "shiboken6-*-win_amd64.whl", "numpy-*-win_amd64.whl",
          "pillow-*-win_amd64.whl", "pyopengl-*.whl")


# Qt modules the tools import (QtMultimedia is optional and not in PySide6-Essentials) + the OpenGL ones under them
QT_USED = ("QtCore", "QtGui", "QtWidgets", "QtOpenGL", "QtOpenGLWidgets")
QT_PLUGINS = ("platforms", "styles", "imageformats", "iconengines")
QT_DROP_DIRS = ("qml", "translations", "metatypes", "include", "typesystems", "glue", "doc", "resources", "scripts",
                "support", "lib")


def pe_imports(path):
    """DLL names a PE file imports (import directory, by hand: no Windows tools needed)"""
    b = open(path, "rb").read()
    pe = struct.unpack_from("<I", b, 0x3C)[0]
    nsec, opt_sz = struct.unpack_from("<H", b, pe + 6)[0], struct.unpack_from("<H", b, pe + 20)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", b, opt)[0]
    dd = opt + (112 if magic == 0x20B else 96)
    imp_rva = struct.unpack_from("<I", b, dd + 8)[0]
    secs = [struct.unpack_from("<IIII", b, opt + opt_sz + 40 * i + 8) for i in range(nsec)]   # vsize, va, rawsize, raw

    def off(rva):
        for vs, va, rs, raw in secs:
            if va <= rva < va + max(vs, rs):
                return rva - va + raw
        return None
    names, o = [], off(imp_rva) if imp_rva else None
    while o is not None:
        name_rva = struct.unpack_from("<I", b, o + 12)[0]
        if not name_rva:
            break
        n = off(name_rva)
        names.append(b[n:b.index(b"\0", n)].decode("ascii", "replace"))
        o += 20
    return names


def trim_pyside(pyside):
    """drop what the tools never load: Qt programs (Designer...), QML, translations, and every Qt DLL / module
    outside the import closure of QT_USED + the plugins Qt needs at run time"""
    for n in os.listdir(pyside):
        p = os.path.join(pyside, n)
        if n.endswith(".exe") or (os.path.isdir(p) and n in QT_DROP_DIRS):
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    for n in os.listdir(os.path.join(pyside, "plugins")):
        if n not in QT_PLUGINS:
            shutil.rmtree(os.path.join(pyside, "plugins", n))
    have = {n.lower(): n for n in os.listdir(pyside) if n.endswith(".dll")}
    start = [os.path.join(pyside, m + ".pyd") for m in QT_USED]
    start += [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(pyside, "plugins")) for f in fs if f.endswith(".dll")]
    keep, todo = set(), list(start)
    while todo:
        for d in pe_imports(todo.pop()):
            d = d.lower()
            if d in have and d not in keep:
                keep.add(d)
                todo.append(os.path.join(pyside, have[d]))
    keep |= {"opengl32sw.dll", "d3dcompiler_47.dll"}      # Qt's software OpenGL (no GPU driver) and its helper
    for low, n in have.items():
        if low not in keep and (low.startswith("qt6") or low in ("opengl32sw.dll",)):
            os.remove(os.path.join(pyside, n))
    for n in os.listdir(pyside):
        if n.endswith((".pyd", ".pyi")) and n.split(".")[0] not in QT_USED and n.split(".")[0] != "__init__":
            os.remove(os.path.join(pyside, n))
    # plugins (and PySide's QML helper) that need a Qt DLL that is not shipped could never load: drop them
    left = {n.lower() for n in os.listdir(pyside)}
    cands = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(pyside, "plugins")) for f in fs if f.endswith(".dll")]
    cands += [os.path.join(pyside, n) for n in os.listdir(pyside) if n.lower().startswith("pyside6qml")]
    for p in cands:
        if p.endswith(".dll") and any(d.lower().startswith("qt6") and d.lower() not in left for d in pe_imports(p)):
            os.remove(p)


def one(pattern):
    m = sorted(glob.glob(os.path.join(DL, pattern)))
    if not m:
        raise SystemExit("missing %s in %s" % (pattern, DL))
    return m[-1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(REPO, "build", "win", "tools"))
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    if os.path.isdir(out):
        shutil.rmtree(out)
    py = os.path.join(out, "python")
    sp = os.path.join(py, "Lib", "site-packages")
    os.makedirs(sp)
    with zipfile.ZipFile(one("python-3.*-embed-amd64.zip")) as z:
        z.extractall(py)
    # the ._pth file fixes sys.path of the embeddable Python: add site-packages and turn on `import site`
    pth = glob.glob(os.path.join(py, "python3*._pth"))[0]
    lines = [l.rstrip("\r\n") for l in open(pth)]
    lines = [l for l in lines if l.strip() not in ("#import site", "import site")]
    lines += [r"Lib\site-packages", "import site"]
    with open(pth, "w", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    for w in WHEELS:
        with zipfile.ZipFile(one(w)) as z:
            z.extractall(sp)
    trim_pyside(os.path.join(sp, "PySide6"))
    # tools: every folder the importer, editors and Kreate-A-Fighter use (they copy tools\ into work folders)
    td = os.path.join(out, "tools")
    src = os.path.join(REPO, "tools")
    for n in sorted(os.listdir(src)):
        p = os.path.join(src, n)
        if n in SKIP_TOP:
            continue
        if os.path.isdir(p):
            shutil.copytree(p, os.path.join(td, n), ignore=lambda d, names: [
                x for x in names if x in ("__pycache__", "cc") or x.endswith((".pyc", ".pkl"))])
        elif n.endswith(".py"):
            os.makedirs(td, exist_ok=True)
            shutil.copy2(p, td)
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(out) for f in fs)
    print("built %s (%.0f MB)" % (out, size / 1e6))


if __name__ == "__main__":
    main()
