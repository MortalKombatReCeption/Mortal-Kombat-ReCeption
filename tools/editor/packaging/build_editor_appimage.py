#!/usr/bin/env python3
"""Build the character editor as a portable Linux AppImage (D3KOMP Editor).

usage: build_editor_appimage.py --runtime <type-2 runtime or any type-2 AppImage> [--app character|arena]
                                [--out D3KOMP-Editor-x86_64.AppImage] [--appdir <dir>] [--no-squash]
  --app arena: the MKD Arena Editor (tools/arena/app) instead, default --out MKD-Arena-Editor-x86_64.AppImage

Bundles the build machine's Python (stdlib, PySide6 QtCore/Gui/Widgets/OpenGL/OpenGLWidgets + shiboken6,
numpy, PyOpenGL, Pillow), the Qt 6 plugins it needs (xcb + wayland platforms, GL integrations, image
formats, icon engines, input contexts, xdg portal theme), the ldd closure of all of it INCLUDING glibc
and its loader (same scheme as tools/appimage/build_appimage.py, whose helpers are reused), and the tools
(usr/share/mkd-editor/tools/{editor,mkda,ssf,gc,mka}). GPU / sound libraries come from the host.

At run time the game folder is $MKD_DATA_DIR, else the folder holding the .AppImage (put it next to
the game's AppImage), else the last one picked in the editor (File > Game folder...).
"""
import argparse
import os
import shutil
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "tools", "appimage"))
import build_appimage as B      # noqa: E402

QT_MODULES = ("QtCore", "QtGui", "QtWidgets", "QtOpenGL", "QtOpenGLWidgets", "QtNetwork", "QtMultimedia")
QT_PLUGINS = ("platforms", "xcbglintegrations", "imageformats", "iconengines", "platforminputcontexts",
              "platformthemes", "wayland-decoration-client", "wayland-graphics-integration-client",
              "wayland-shell-integration", "egldeviceintegrations", "generic", "multimedia")
SKIP_PLUGIN = ("libqgtk3",)     # GTK theme plugin would pull in the whole GTK stack

APPRUN = r'''#!/bin/sh
# D3KOMP Editor (MK: Deception character editor), portable AppImage
HERE="$(dirname "$(readlink -f "$0")")"
if [ -z "$MKD_DATA_DIR" ] && [ -n "$APPIMAGE" ]; then
    MKD_DATA_DIR="$(dirname "$APPIMAGE")"
fi
export MKD_DATA_DIR
LP="$HERE/usr/lib:/usr/lib/x86_64-linux-gnu:/lib/x86_64-linux-gnu:/usr/lib64:/lib64:/usr/lib:/lib"
export PYTHONHOME="$HERE/usr"
export PYTHONPATH="$HERE/usr/lib/@PYVER@/site-packages"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export QT_PLUGIN_PATH="$HERE/usr/lib/qt6/plugins"
export QT_QPA_PLATFORM_PLUGIN_PATH="$HERE/usr/lib/qt6/plugins/platforms"
unset QT_QPA_PLATFORMTHEME_PLUGIN_PATH
exec "$HERE/usr/lib/ld-linux-x86-64.so.2" --library-path "$LP" "$HERE/usr/lib/python-bin/@PYVER@" \
     "$HERE/usr/share/mkd-editor/tools/editor/app/mkd_editor.py" "$@"
'''

DESKTOP = """[Desktop Entry]
Type=Application
Name=D3KOMP Editor
Comment=Character editor for the Mortal Kombat: ReCeption port
Exec=mkd_editor
Icon=d3komp-editor
Categories=Development;Game;
Terminal=false
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--app", choices=("character", "arena"), default="character")
    ap.add_argument("--appdir", default=None)
    ap.add_argument("--no-squash", action="store_true")
    a = ap.parse_args()
    arena = a.app == "arena"
    a.out = a.out or ("MKD-Arena-Editor-x86_64.AppImage" if arena else "D3KOMP-Editor-x86_64.AppImage")

    appdir = os.path.abspath(a.appdir or os.path.splitext(a.out)[0] + ".AppDir")
    if os.path.exists(appdir):
        shutil.rmtree(appdir)
    ul = os.path.join(appdir, "usr/lib")
    os.makedirs(os.path.join(ul, "python-bin"))

    pyver = "python%d.%d" % sys.version_info[:2]
    pybin = os.path.realpath(sys.executable)
    B.copy_exec(pybin, os.path.join(ul, "python-bin", pyver))
    stdlib = os.path.dirname(os.__file__)
    skip = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "__pycache__", "site-packages",
            "dist-packages", "lib2to3", "pydoc_data"}
    shutil.copytree(stdlib, os.path.join(ul, pyver),
                    ignore=lambda d, names: [n for n in names if n in skip or n.startswith("config-")
                                             or n.endswith(".pyc") or n.startswith("_tkinter")])
    sp = os.path.join(ul, pyver, "site-packages")
    os.makedirs(sp)
    nocache = lambda d, names: [n for n in names if n == "__pycache__" or n.endswith(".pyc")]  # noqa: E731

    import PySide6
    import shiboken6
    import numpy
    import OpenGL
    import PIL
    ps = os.path.dirname(PySide6.__file__)
    dst = os.path.join(sp, "PySide6")
    os.makedirs(dst)
    for n in os.listdir(ps):
        p = os.path.join(ps, n)
        if n.endswith(".so") or n.endswith(".pyi"):
            if n.split(".")[0] in QT_MODULES and n.endswith(".so"):
                B.copy_exec(p, os.path.join(dst, n))
        elif os.path.isdir(p):
            if n in ("support", "glue"):
                shutil.copytree(p, os.path.join(dst, n), ignore=nocache)
        elif n.endswith(".py"):
            shutil.copy(p, dst)
    for mod in (shiboken6, numpy, OpenGL, PIL):
        src = os.path.dirname(mod.__file__)
        shutil.copytree(src, os.path.join(sp, os.path.basename(src)), symlinks=False,
                        ignore=lambda d, names: [n for n in names if n in ("__pycache__", "tests", "testing")
                                                 or n.endswith(".pyc")])
    for p in [os.path.join(os.path.dirname(numpy.__file__), "..", "numpy.libs")]:
        if os.path.isdir(p):
            shutil.copytree(p, os.path.join(sp, "numpy.libs"))

    # Qt plugins
    qtp = subprocess.run([sys.executable, "-c", "from PySide6 import QtCore;print(QtCore.QLibraryInfo.path("
                          "QtCore.QLibraryInfo.LibraryPath.PluginsPath))"], capture_output=True, text=True).stdout.strip()
    plugins = []
    for sub in QT_PLUGINS:
        sdir = os.path.join(qtp, sub)
        if not os.path.isdir(sdir):
            continue
        os.makedirs(os.path.join(ul, "qt6/plugins", sub))
        for n in os.listdir(sdir):
            if n.endswith(".so") and not n.startswith(SKIP_PLUGIN):
                d = os.path.join(ul, "qt6/plugins", sub, n)
                B.copy_exec(os.path.join(sdir, n), d)
                plugins.append(d)

    # tools
    tdir = os.path.join(appdir, "usr/share/mkd-editor/tools")
    for sub in ("editor", "mkda", "ssf", "gc", "mka", "arena"):     # arena: arena_model reads the fatality preview's props
        if not os.path.isdir(os.path.join(REPO, "tools", sub)):
            continue
        shutil.copytree(os.path.join(REPO, "tools", sub), os.path.join(tdir, sub),
                        ignore=lambda d, names: [n for n in names if n in ("__pycache__", "packaging")
                                                 or n.endswith((".pyc", ".pkl"))])

    # library closure (every .so under the AppDir + the interpreter), glibc and its loader included
    sos = [os.path.join(dp, n) for dp, dn, fn in os.walk(appdir) for n in fn if ".so" in n]
    libs, skipped = {}, set()
    for p in [os.path.join(ul, "python-bin", pyver)] + sos:
        try:
            libs.update(B.ldd(p))
        except SystemExit as e:
            print("warning:", e)
    for soname, path in sorted(libs.items()):
        if B.EXCLUDE.match(soname):
            skipped.add(soname)
            continue
        if not os.path.exists(os.path.join(ul, soname)):
            B.copy_exec(path, os.path.join(ul, soname))
    # second pass: libraries of the libraries
    for n in list(os.listdir(ul)):
        p = os.path.join(ul, n)
        if os.path.isfile(p) and ".so" in n:
            for soname, path in B.ldd(p).items():
                if not B.EXCLUDE.match(soname) and not os.path.exists(os.path.join(ul, soname)):
                    B.copy_exec(path, os.path.join(ul, soname))
    B.copy_exec("/lib64/ld-linux-x86-64.so.2", os.path.join(ul, "ld-linux-x86-64.so.2"))
    for extra in ("libmvec.so.1",):
        src = os.path.join("/lib/x86_64-linux-gnu", extra)
        if os.path.exists(src) and not os.path.exists(os.path.join(ul, extra)):
            B.copy_exec(src, os.path.join(ul, extra))

    run = APPRUN.replace("@PYVER@", pyver)
    desk, ico = DESKTOP, "d3komp-editor"
    if arena:
        run = run.replace("tools/editor/app/mkd_editor.py", "tools/arena/app/mkd_arena_editor.py").replace(
            "MK: Deception character editor", "MK: Deception arena editor").replace("D3KOMP Editor", "MKD Arena Editor")
        desk = DESKTOP.replace("D3KOMP Editor", "MKD Arena Editor").replace("Character editor", "Arena editor").replace(
            "mkd_editor", "mkd_arena_editor").replace("d3komp-editor", "mkd-arena-editor")
        ico = "mkd-arena-editor"
    B.write(os.path.join(appdir, "AppRun"), run, 0o755)
    B.write(os.path.join(appdir, ico + ".desktop"), desk)
    icon = os.path.join(REPO, "tools/editor/app/logo.png")
    shutil.copy(icon, os.path.join(appdir, ico + ".png"))
    os.makedirs(os.path.join(appdir, "usr/share/icons/hicolor/256x256/apps"))
    shutil.copy(icon, os.path.join(appdir, "usr/share/icons/hicolor/256x256/apps/%s.png" % ico))
    try:
        os.symlink(ico + ".png", os.path.join(appdir, ".DirIcon"))
    except OSError:                 # folders that allow no symlinks (shared / network drives): a copy works too
        shutil.copy(os.path.join(appdir, ico + ".png"), os.path.join(appdir, ".DirIcon"))
    print("AppDir %s: %d libraries; from the host: %s" % (appdir, len([n for n in os.listdir(ul) if ".so" in n]),
                                                          ", ".join(sorted(skipped))))
    if a.no_squash:
        return

    rt = open(os.path.abspath(a.runtime), "rb").read()
    try:
        off = int(subprocess.run([os.path.abspath(a.runtime), "--appimage-offset"], capture_output=True,
                                 text=True, timeout=20).stdout.strip())
        rt = rt[:off]
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    if len(rt) > 4000000:
        sys.exit("the runtime could not be cut out of %s" % a.runtime)
    sq = a.out + ".squashfs"
    if os.path.exists(sq):
        os.remove(sq)
    subprocess.run(["mksquashfs", appdir, sq, "-root-owned", "-noappend", "-comp", "zstd",
                    "-Xcompression-level", "19", "-b", "1M", "-quiet"], check=True)
    with open(a.out, "wb") as f:
        f.write(rt)
        f.write(open(sq, "rb").read())
    os.remove(sq)
    os.chmod(a.out, os.stat(a.out).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print("%s: %.1f MB" % (a.out, os.path.getsize(a.out) / 1e6))


if __name__ == "__main__":
    main()
