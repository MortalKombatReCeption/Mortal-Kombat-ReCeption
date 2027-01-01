#!/bin/sh
# The whole Windows install, built from Linux: game (mkd_pc.exe + mkd_recomp.exe), launcher (GTK3), mod tools
# (Python bundle). Output build/win/MKDeception/: copy its contents into a game folder (the one with orig\mkd).
# Layout: three starters (src/win_starter) + runtime\ holding everything else.
# Steps run: the recomp, pc, launcher and starter builds and tools/win/package_tools.py
set -e
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
sh "$REPO/src/recomp/win/build.sh"
sh "$REPO/src/pc/win/build.sh"
sh "$REPO/src/launcher/win/build.sh"
sh "$REPO/src/win_starter/build.sh"
python3 "$REPO/tools/win/package_tools.py"
O="$REPO/build/win/MKDeception"; RT="$O/runtime"
rm -rf "$O"; mkdir -p "$RT"
cp "$REPO/build/win/recomp/mkd_recomp.exe" "$REPO/build/win/recomp/mkd_recomp_core.dll" "$REPO/build/win/recomp/mkd_threads.exe" "$RT/"
cp "$REPO"/build/win/pc/*.exe "$REPO"/build/win/pc/*.dll "$RT/"
(cd "$REPO/build/win/launcher" && tar --exclude=obj -cf - .) | (cd "$RT" && tar -xf -)
(cd "$REPO/build/win/tools" && tar -cf - .) | (cd "$RT" && tar -xf -)
cp "$REPO"/build/win/starters/*.exe "$O/"
mkdir -p "$O/mods"; cp "$REPO/MODDING.md" "$REPO/CUSTOM_MOVES.md" "$O/mods/"   # beginner guides
cp "$REPO/recomplauncher.json" "$O/"   # RecompLauncher reads it at the top of the zip
du -sh "$O"
