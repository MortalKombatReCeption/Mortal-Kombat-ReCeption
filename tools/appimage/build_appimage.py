#!/usr/bin/env python3
"""Build a portable AppImage of the Mortal Kombat: ReCeption port (launcher + game), WITHOUT game assets.

usage: build_appimage.py --runtime <file> [--out MKDeception-x86_64.AppImage] [--icon mkd.png]
                         [--appdir <dir>] [--no-squash]

--runtime: an AppImage type-2 runtime: either a bare runtime file or any existing type-2 AppImage
           (its runtime part is cut off with --appimage-offset). No download is done here.

What goes in (from the repo build dirs, build them first):
  usr/bin/mkd_launcher, mkd_pc, mkd_recomp, mkd-game (script), lib32/{ld-linux.so.2, libc.so.6}
  usr/lib/  ld-linux-x86-64.so.2 + the full ldd closure of mkd_pc, mkd_launcher and the gdk-pixbuf
            SVG loader, INCLUDING glibc: the build machine's glibc is newer than most distros', so
            everything runs through the bundled loader (like run.sh). Left out on purpose (they must
            match the user's GPU driver / sound server, and come from the host): libGL/GLX/EGL/GLES/
            OpenGL/GLdispatch (glvnd), libgbm, libvulkan, libasound, libjack, libpipewire.
  usr/share/glib-2.0/schemas  compiled org.gtk.Settings.* schemas (GTK3 file chooser needs them)
  usr/share/mkd/MODDING.md
  usr/lib/python3.X + usr/lib/python-bin + usr/bin/mkd-python: the build machine's Python with its
            stdlib and Pillow (site-packages), for the launcher's fighter importer
            (usr/share/mkd/tools = tools/importer, mkda, gc, mka, ssf, editor, arena, buttons, ps2)
No orig/mkd, no mods, no saves: the user extracts their own ISO with the launcher.

At run time AppRun picks the writable game folder (MKD_DATA_DIR): $MKD_DATA_DIR if set, else the
folder that contains the .AppImage if writable, else ~/.local/share/mkd-recomp. It holds orig/mkd
(extracted by the launcher), save/, mods/, bugreports/, mkd_launcher.json. `--game` skips the
launcher and starts the game directly.
"""
import argparse
import os
import re
import shutil
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))

EXCLUDE = re.compile(r"^(libGL\.|libGLX|libGLESv|libEGL|libOpenGL|libGLdispatch|libgbm|libvulkan|"
                     r"libasound|libjack|libpipewire|linux-vdso|ld-linux)")
PIXBUF = "/usr/lib/x86_64-linux-gnu/gdk-pixbuf-2.0/2.10.0"


def ldd(path):
    out = subprocess.run(["ldd", path], capture_output=True, text=True).stdout
    libs = {}
    for line in out.splitlines():
        m = re.match(r"\s*(\S+) => (/\S+)", line)
        if m:
            libs[m.group(1)] = m.group(2)
        elif "not found" in line:
            sys.exit("missing library for %s: %s" % (path, line.strip()))
    return libs


def copy_exec(src, dst):
    shutil.copy2(src, dst)          # copy2 follows symlinks: the real file under the soname
    os.chmod(dst, 0o755)


def write(path, text, mode=0o644):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


APPRUN = r'''#!/bin/sh
# Mortal Kombat: ReCeption (portable AppImage). Game assets are NOT included: extract your own Xbox ISO with
# the launcher (Play tab). Writable folder: see MKD_DATA_DIR below.
HERE="$(dirname "$(readlink -f "$0")")"

# RecompLauncher (recomplauncher.json): it unpacks the AppImage and gives the game its own data folder
[ -z "$MKD_DATA_DIR" ] && [ -n "$RECOMPLAUNCHER_DATA" ] && MKD_DATA_DIR="$RECOMPLAUNCHER_DATA"
if [ -z "$MKD_DATA_DIR" ]; then
    if [ -n "$APPIMAGE" ] && [ -w "$(dirname "$APPIMAGE")" ]; then
        MKD_DATA_DIR="$(dirname "$APPIMAGE")"
    else
        MKD_DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/mkd-recomp"
    fi
fi
mkdir -p "$MKD_DATA_DIR/mods" "$MKD_DATA_DIR/save"
[ -f "$MKD_DATA_DIR/mods/MODDING.md" ] || cp "$HERE/usr/share/mkd/MODDING.md" "$MKD_DATA_DIR/mods/" 2>/dev/null
chmod u+w "$MKD_DATA_DIR/mods/MODDING.md" 2>/dev/null
[ -f "$MKD_DATA_DIR/mods/CUSTOM_MOVES.md" ] || cp "$HERE/usr/share/mkd/CUSTOM_MOVES.md" "$MKD_DATA_DIR/mods/" 2>/dev/null
chmod u+w "$MKD_DATA_DIR/mods/CUSTOM_MOVES.md" 2>/dev/null

# bundled libraries first, then the host's (GPU drivers, ALSA, ...)
MKD_LIBPATH="$HERE/usr/lib:/usr/lib/x86_64-linux-gnu:/lib/x86_64-linux-gnu:/usr/lib64:/lib64:/usr/lib:/lib"
MKD_BIN_DIR="$HERE/usr/bin"
MKD_GAME_LAUNCH="$HERE/usr/bin/mkd-game"
export MKD_DATA_DIR MKD_LIBPATH MKD_BIN_DIR MKD_GAME_LAUNCH
# fighter importer (launcher "Extra fighters" tab): bundled Python 3 + Pillow + the converter tools
export MKD_PYTHON="$HERE/usr/bin/mkd-python"
export MKD_TOOLS_DIR="$HERE/usr/share/mkd/tools"

# GTK (launcher only): bundled schemas + pixbuf loaders, no host GIO / input-method modules
CACHE="${XDG_RUNTIME_DIR:-/tmp}/mkd-appimage-pixbuf-$(id -u).cache"
sed "s|@APPDIR@|$HERE|g" "$HERE/usr/lib/gdk-pixbuf-2.0/loaders.cache.in" > "$CACHE" 2>/dev/null
export GDK_PIXBUF_MODULE_FILE="$CACHE"
export GDK_PIXBUF_MODULEDIR="$HERE/usr/lib/gdk-pixbuf-2.0/loaders"
export GSETTINGS_SCHEMA_DIR="$HERE/usr/share/glib-2.0/schemas"
export GIO_MODULE_DIR="$HERE/usr/lib/gio/modules"
export GTK_IM_MODULE_FILE=/dev/null
# Browse buttons: the desktop's own file dialog via xdg-desktop-portal (bundled GTK dialog = fallback)
export GTK_USE_PORTAL=1
export MKD_APPIMAGE_VARS="GTK_USE_PORTAL GDK_PIXBUF_MODULE_FILE GDK_PIXBUF_MODULEDIR GSETTINGS_SCHEMA_DIR GIO_MODULE_DIR GTK_IM_MODULE_FILE MKD_DATA_DIR MKD_LIBPATH MKD_BIN_DIR MKD_GAME_LAUNCH MKD_PYTHON MKD_TOOLS_DIR MKD_APPIMAGE_VARS"

cd "$MKD_DATA_DIR" || exit 1
if [ "$1" = "--prepare" ]; then         # RecompLauncher's setup step: the player's disc -> orig/mkd, no window
    shift
    exec "$MKD_PYTHON" "$MKD_TOOLS_DIR/recomplauncher/prepare.py" "$@"
fi
if [ "$1" = "--game" ]; then
    shift
    exec "$MKD_GAME_LAUNCH" "$@"
fi
exec "$HERE/usr/lib/ld-linux-x86-64.so.2" --library-path "$MKD_LIBPATH" "$HERE/usr/bin/mkd_launcher" "$@"
'''

GAME = r'''#!/bin/sh
# start the game (mkd_pc, which starts mkd_recomp) from the game data folder (cwd)
BIN="$(dirname "$(readlink -f "$0")")"
APPDIR="$(dirname "$(dirname "$BIN")")"
: "${MKD_BIN_DIR:=$BIN}"
: "${MKD_LIBPATH:=$APPDIR/usr/lib:/usr/lib/x86_64-linux-gnu:/lib/x86_64-linux-gnu:/usr/lib64:/lib64:/usr/lib:/lib}"
export MKD_BIN_DIR
[ -n "$MKD_DATA_DIR" ] || export MKD_DATA_DIR="$PWD"
exec "$APPDIR/usr/lib/ld-linux-x86-64.so.2" --library-path "$MKD_LIBPATH" "$BIN/mkd_pc" --recomp "$@"
'''

PYWRAP = r'''#!/bin/sh
# bundled Python (fighter importer): stdlib + Pillow from the AppImage, run by the bundled loader
BIN="$(dirname "$(readlink -f "$0")")"
APPDIR="$(dirname "$(dirname "$BIN")")"
export PYTHONHOME="$APPDIR/usr"
export PYTHONPATH="$APPDIR/usr/lib/@PYVER@/site-packages"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export MKD_PYTHON="$BIN/mkd-python"
exec "$APPDIR/usr/lib/ld-linux-x86-64.so.2" --library-path "$APPDIR/usr/lib:/usr/lib/x86_64-linux-gnu:/lib/x86_64-linux-gnu:/usr/lib64:/lib64:/usr/lib:/lib" "$APPDIR/usr/lib/python-bin/@PYVER@" "$@"
'''

# subprocesses of the converter tools use sys.executable: point it at the wrapper (the real binary
# can't start without the bundled loader on older distros)
SITECUSTOM = """import os, sys
if os.environ.get("MKD_PYTHON"):
    sys.executable = os.environ["MKD_PYTHON"]
"""

DESKTOP = """[Desktop Entry]
Type=Application
Name=Mortal Kombat: ReCeption
Comment=PC port of Mortal Kombat: Deception (needs your own Xbox game files)
Exec=mkd_launcher
Icon=mkd
Categories=Game;ActionGame;
Terminal=false
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime", required=True)
    ap.add_argument("--out", default="MKDeception-x86_64.AppImage")
    ap.add_argument("--icon", default=None)
    ap.add_argument("--appdir", default=None)
    ap.add_argument("--no-squash", action="store_true")
    a = ap.parse_args()

    bins = {"mkd_launcher": os.path.join(REPO, "build/launcher/mkd_launcher"),
            "mkd_pc": os.path.join(REPO, "build/pc/mkd_pc"),
            "mkd_recomp": os.path.join(REPO, "build/recomp/mkd_recomp")}
    for p in bins.values():
        if not os.path.isfile(p):
            sys.exit("not built: " + p)

    appdir = os.path.abspath(a.appdir or os.path.splitext(a.out)[0] + ".AppDir")
    if os.path.exists(appdir):
        shutil.rmtree(appdir)
    ub, ul = os.path.join(appdir, "usr/bin"), os.path.join(appdir, "usr/lib")
    for d in (ub, os.path.join(ub, "lib32"), ul, os.path.join(ul, "gdk-pixbuf-2.0/loaders"),
              os.path.join(ul, "gio/modules"), os.path.join(appdir, "usr/share/glib-2.0/schemas"),
              os.path.join(appdir, "usr/share/mkd")):
        os.makedirs(d)

    for n, p in bins.items():
        copy_exec(p, os.path.join(ub, n))
    write(os.path.join(ub, "mkd-game"), GAME, 0o755)

    # 32-bit side: mkd_recomp is freestanding apart from the loader + libc
    for n in ("ld-linux.so.2", "libc.so.6"):
        src = next((os.path.join(d, n) for d in ("/usr/lib32", "/lib32", "/usr/lib/i386-linux-gnu",
                                                    "/lib/i386-linux-gnu") if os.path.exists(os.path.join(d, n))), None)
        if not src:
            sys.exit("32-bit %s not found (install libc6-i386)" % n)
        copy_exec(src, os.path.join(ub, "lib32", n))

    # Python for the fighter importer: interpreter, stdlib (no tests / tk / idle), Pillow, tools
    pyver = "python%d.%d" % sys.version_info[:2]
    pybin = os.path.realpath(sys.executable)
    os.makedirs(os.path.join(ul, "python-bin"))
    copy_exec(pybin, os.path.join(ul, "python-bin", pyver))
    write(os.path.join(ub, "mkd-python"), PYWRAP.replace("@PYVER@", pyver), 0o755)
    stdlib = os.path.dirname(os.__file__)
    skip = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "__pycache__", "site-packages",
            "dist-packages", "lib2to3", "pydoc_data", "config-3"}
    shutil.copytree(stdlib, os.path.join(ul, pyver),
                    ignore=lambda d, names: [n for n in names if n in skip or n.startswith("config-") or n.endswith(".pyc")
                                             or n.startswith("_tkinter")])
    sp = os.path.join(ul, pyver, "site-packages")
    os.makedirs(sp)
    import PIL
    shutil.copytree(os.path.dirname(PIL.__file__), os.path.join(sp, "PIL"),
                    ignore=lambda d, names: [n for n in names if n == "__pycache__"])
    write(os.path.join(sp, "sitecustomize.py"), SITECUSTOM)
    pyexts = [os.path.join(dp, n) for dp, dn, fn in os.walk(os.path.join(ul, pyver)) for n in fn if n.endswith(".so")]
    tdir = os.path.join(appdir, "usr/share/mkd/tools")
    for sub in ("importer", "mkda", "gc", "mka", "ssf", "editor", "arena", "recomplauncher", "buttons", "ps2"):   # arena: mka_arena.py uses its arena_model; buttons + ps2: button icons
        shutil.copytree(os.path.join(REPO, "tools", sub), os.path.join(tdir, sub),
                        ignore=lambda d, names: [n for n in names if n == "__pycache__" or n.endswith((".pyc", ".pkl"))])
    shutil.copy2(os.path.join(REPO, "tools", "dirlink.py"), tdir)      # work-folder links (importer, Kreate-A-Fighter)

    # pixbuf loaders: SVG (icon themes) + whatever else is there; cache with @APPDIR@ paths
    loaders = []
    ldir = os.path.join(PIXBUF, "loaders")
    for n in sorted(os.listdir(ldir)) if os.path.isdir(ldir) else []:
        if n.endswith(".so") and ("svg" in n or "png" in n or "jpeg" in n):
            dst = os.path.join(ul, "gdk-pixbuf-2.0/loaders", n)
            copy_exec(os.path.join(ldir, n), dst)
            loaders.append(dst)
    cache = open(os.path.join(PIXBUF, "loaders.cache")).read() if os.path.exists(os.path.join(PIXBUF, "loaders.cache")) else ""
    keep = []
    for block in cache.split("\n\n"):
        m = re.match(r'"([^"]+/loaders/([^"/]+))"', block.strip())
        if m and os.path.exists(os.path.join(ul, "gdk-pixbuf-2.0/loaders", m.group(2))):
            keep.append(block.strip().replace(m.group(1), "@APPDIR@/usr/lib/gdk-pixbuf-2.0/loaders/" + m.group(2)))
    # every entry must end with a blank line: gdk-pixbuf 2.42 (bundled) only registers a loader there
    write(os.path.join(ul, "gdk-pixbuf-2.0/loaders.cache.in"), "".join(k + "\n\n" for k in keep))

    # library closure
    libs = {}
    for p in [os.path.join(ub, "mkd_pc"), os.path.join(ub, "mkd_launcher"),
              os.path.join(ul, "python-bin", pyver)] + loaders + pyexts:
        libs.update(ldd(p))
    skipped = []
    for soname, path in sorted(libs.items()):
        if EXCLUDE.match(soname):
            skipped.append(soname)
            continue
        copy_exec(path, os.path.join(ul, soname))
    # gdk-pixbuf: the build machine's 2.44 decodes PNG/JPEG only through glycin's loader programs on the
    # host; without them (most distros) every PNG icon fails and GTK 3 aborts (user: Browse with a PNG
    # icon theme). Use Ubuntu 22.04's 2.42.8 instead (PNG/JPEG built in, same ABI, deps already bundled).
    old_pb = os.path.join(HERE, "third_party/libgdk_pixbuf-2.0.so.0.4200.8")
    copy_exec(old_pb, os.path.join(ul, "libgdk_pixbuf-2.0.so.0"))
    for soname in ("libglycin-2.so.0",):
        if os.path.exists(os.path.join(ul, soname)):
            os.remove(os.path.join(ul, soname))
    for soname in ldd(old_pb):
        if not EXCLUDE.match(soname) and not os.path.exists(os.path.join(ul, soname)):
            raise SystemExit("gdk-pixbuf 2.42 needs %s, not bundled" % soname)
    ld64 = "/lib64/ld-linux-x86-64.so.2"
    copy_exec(ld64, os.path.join(ul, "ld-linux-x86-64.so.2"))
    # glibc pieces that are dlopen'ed, not in ldd output (name lookups / iconv are not needed)
    for extra in ("libmvec.so.1",):
        src = os.path.join("/lib/x86_64-linux-gnu", extra)
        if os.path.exists(src) and not os.path.exists(os.path.join(ul, extra)):
            copy_exec(src, os.path.join(ul, extra))

    # GSettings schemas for GTK3
    sd = os.path.join(appdir, "usr/share/glib-2.0/schemas")
    for n in os.listdir("/usr/share/glib-2.0/schemas"):
        if n.startswith("org.gtk.Settings.") and n.endswith(".gschema.xml"):
            shutil.copy(os.path.join("/usr/share/glib-2.0/schemas", n), sd)
    subprocess.run(["glib-compile-schemas", sd], check=True)

    for nm in ("MODDING.md", "CUSTOM_MOVES.md"):
        md = os.path.join(REPO, nm)
        if os.path.exists(md):
            shutil.copy(md, os.path.join(appdir, "usr/share/mkd", nm))

    write(os.path.join(appdir, "AppRun"), APPRUN, 0o755)
    shutil.copy2(os.path.join(REPO, "recomplauncher.json"), appdir)    # RecompLauncher reads /recomplauncher.json
    write(os.path.join(appdir, "mkd-recomp.desktop"), DESKTOP)
    icon = a.icon or os.path.join(HERE, "mkd.png")
    if os.path.exists(icon):
        shutil.copy(icon, os.path.join(appdir, "mkd.png"))
        os.makedirs(os.path.join(appdir, "usr/share/icons/hicolor/256x256/apps"))
        shutil.copy(icon, os.path.join(appdir, "usr/share/icons/hicolor/256x256/apps/mkd.png"))
        try:
            os.symlink("mkd.png", os.path.join(appdir, ".DirIcon"))
        except OSError:                 # folders that allow no symlinks (shared / network drives): a copy works too
            shutil.copy(os.path.join(appdir, "mkd.png"), os.path.join(appdir, ".DirIcon"))
    else:
        print("warning: no icon", icon)

    print("AppDir %s: %d libraries bundled; from the host: %s" % (appdir, len([n for n in os.listdir(ul) if ".so" in n]), ", ".join(sorted(set(skipped)))))
    if a.no_squash:
        return

    # runtime: bare file, or cut from an existing AppImage
    a.runtime = os.path.abspath(a.runtime)      # a bare name is not found when it is started
    rt = open(a.runtime, "rb").read()
    try:
        off = int(subprocess.run([a.runtime, "--appimage-offset"], capture_output=True, text=True,
                                 timeout=20).stdout.strip())
        rt = rt[:off]
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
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
    if len(rt) > 4000000:
        sys.exit("the runtime could not be cut out of %s (%d bytes left)" % (a.runtime, len(rt)))
    print("%s: %.1f MB (runtime %d bytes)" % (a.out, os.path.getsize(a.out) / 1e6, len(rt)))


if __name__ == "__main__":
    main()
