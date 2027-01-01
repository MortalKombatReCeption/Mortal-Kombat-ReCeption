#!/bin/sh
# Windows build of mkd_launcher from Linux: llvm-mingw + the MSYS2 GTK3 runtime unpacked in third_party/win/gtk3.
# Output build/win/launcher/: mkd_launcher.exe + the GTK DLLs it needs + share\ (icons, compiled schemas) +
# lib\gdk-pixbuf-2.0\2.10.0\loaders (PNG, JPEG, ICO, SVG). Copy the whole folder's contents into the game folder.
# LLVM_MINGW / GTK3_WIN override the folders.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"; L="$HERE/.."; REPO="$HERE/../../.."
LM="${LLVM_MINGW:-$REPO/third_party/win/llvm-mingw}"; CC="$LM/bin/x86_64-w64-mingw32-clang"; OD="$LM/bin/llvm-objdump"
G="${GTK3_WIN:-$REPO/third_party/win/gtk3/ucrt64}"
O="$REPO/build/win/launcher"; T="$O/obj"; mkdir -p "$T"
export PKG_CONFIG_LIBDIR="$G/lib/pkgconfig"
CF="$(pkg-config --define-prefix --cflags gtk+-3.0)"; LB="$(pkg-config --define-prefix --libs gtk+-3.0)"
for f in launcher_ui.c launcher_core.c launcher_pads.c xiso_c.c mkda_conv.c ../pc/mods.c; do
    "$CC" -O2 -w -include "$L/../pc/win/pc_compat.h" $CF -c "$L/$f" -o "$T/$(basename "${f%.c}").o"
done
"$CC" -o "$O/mkd_launcher.exe" "$T"/*.o -mwindows $LB
PL="$O/lib/gdk-pixbuf-2.0/2.10.0/loaders"; mkdir -p "$PL"
for l in libpixbufloader-png libpixbufloader-jpeg libpixbufloader-ico pixbufloader_svg; do
    cp -f "$G/lib/gdk-pixbuf-2.0/2.10.0/loaders/$l.dll" "$PL/"
done
# every DLL the exe and the loaders need, found in the runtime's bin
python3 - "$G/bin" "$OD" "$O" "$O/mkd_launcher.exe" "$PL"/*.dll <<'PY'
import sys, subprocess, os, shutil
bindir, od, out, *start = sys.argv[1:]
have = {f.lower(): f for f in os.listdir(bindir)}
need, todo = set(), list(start)
while todo:
    for l in subprocess.run([od, '-p', todo.pop()], capture_output=True, text=True).stdout.splitlines():
        if 'DLL Name:' in l:
            d = l.split(':', 1)[1].strip().lower()
            if d in have and d not in need:
                need.add(d); todo.append(os.path.join(bindir, have[d]))
for d in need: shutil.copy2(os.path.join(bindir, have[d]), out)
print(len(need), 'GTK runtime DLLs')
# anything imported that is neither here nor a Windows system DLL = a package missing from the runtime
import re
win = re.compile(r"^(api-ms-|ext-ms-)|^(advapi32|bcrypt|bcryptprimitives|cfgmgr32|comctl32|comdlg32|crypt32|d2d1|d3d\d+|dnsapi|dwmapi|dwrite|dxgi|gdi32|gdiplus|hid|imm32|iphlpapi|kernel32|msimg32|msvcrt|ncrypt|ntdll|ole32|oleaut32|opengl32|rpcrt4|secur32|setupapi|shell32|shlwapi|user32|userenv|usp10|uxtheme|version|winmm|winspool|ws2_32|wsock32|mswsock)\.(dll|drv)$")
bad = set()
for f in [os.path.join(out, x) for x in os.listdir(out) if x.lower().endswith(('.dll', '.exe'))] + start[1:]:
    for l in subprocess.run([od, '-p', f], capture_output=True, text=True).stdout.splitlines():
        if 'DLL Name:' in l:
            d = l.split(':', 1)[1].strip().lower()
            if not os.path.exists(os.path.join(out, d)) and d not in {x.lower() for x in os.listdir(out)} and not win.match(d):
                bad.add(d)
if bad:
    raise SystemExit('MISSING DLLs (add their MSYS2 package to third_party/win/gtk3): ' + ' '.join(sorted(bad)))
PY
cp -f "$G/bin/gspawn-win64-helper.exe" "$G/bin/gspawn-win64-helper-console.exe" "$O/"   # GLib runs child processes through these
mkdir -p "$O/share/icons" "$O/share/glib-2.0/schemas"
cp -rf "$G/share/icons/Adwaita" "$G/share/icons/hicolor" "$O/share/icons/"
cp -f "$G"/share/glib-2.0/schemas/org.gtk.Settings.*.gschema.xml "$O/share/glib-2.0/schemas/"
glib-compile-schemas "$O/share/glib-2.0/schemas"
echo "built $O/mkd_launcher.exe"
