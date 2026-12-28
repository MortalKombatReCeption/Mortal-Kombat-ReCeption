#!/bin/sh
# ==============================================================================================================
#  Mortal Kombat: ReCeption - one-step Linux build (Ubuntu / Debian x86_64)
#
#    ./build_linux.sh              build the game, launcher and both editors as AppImages
#    ./build_linux.sh --deps       first install the build packages with apt (asks for your sudo password)
#    ./build_linux.sh --no-appimage  only build the programs (no AppImages, no download)
#    ./build_linux.sh --keep       keep the downloaded AppImage runtime in build/linux_deps
#    ./build_linux.sh --appimages-only   delete the plain programs without asking (only the AppImages stay)
#    ./build_linux.sh --keep-binaries    keep the plain programs without asking
#
#  At the end only build/linux/ is left (the compile folders build/recomp, build/pc, build/launcher and the
#  packers' work folders are deleted). After the AppImages the script asks whether to delete the plain programs
#  (mkd_recomp, mkd_pc, mkd_launcher) too, as everything is inside the AppImages; without a terminal they are kept.
#
#  The AppImages need the type-2 AppImage runtime: it is downloaded from github.com/AppImage/type2-runtime
#  (pinned release), checked against its SHA-256 (a file that differs is deleted and the build stops) and deleted
#  again at the end. Output: build/linux/ (MKDeception-x86_64.AppImage, D3KOMP-Editor-x86_64.AppImage,
#  MKD-Arena-Editor-x86_64.AppImage, plus the plain mkd_recomp / mkd_pc / mkd_launcher). Copy the AppImages into
#  your game folder and start MKDeception-x86_64.AppImage. The manual steps are in README.md.
# ==============================================================================================================
set -e
REPO="$(cd "$(dirname "$0")" && pwd)"
cd "$REPO"
RT_URL="https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64"
RT_SHA="2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"
PKGS="clang lld cmake make pkg-config curl squashfs-tools libsdl2-dev libgtk-3-dev libavformat-dev libavcodec-dev \
libswscale-dev libswresample-dev libavutil-dev python3 python3-pil python3-numpy python3-opengl \
python3-pyside6.qtwidgets python3-pyside6.qtopenglwidgets python3-pyside6.qtmultimedia libc6-i386"

DEPS=0; APPIMAGE=1; KEEP=0; BINS=ask
for a in "$@"; do
  case "$a" in
    --deps) DEPS=1 ;;
    --no-appimage) APPIMAGE=0 ;;
    --keep) KEEP=1 ;;
    --appimages-only) BINS=delete ;;
    --keep-binaries) BINS=keep ;;
    -h|--help) awk 'NR>1 && /^set -e/{exit} NR>1' "$0"; exit 0 ;;
    *) echo "unknown option: $a (see --help)"; exit 1 ;;
  esac
done

if [ "$DEPS" = 1 ]; then
  echo "== Installing build packages (apt)"
  sudo apt-get update
  # shellcheck disable=SC2086
  sudo apt-get install -y $PKGS
fi
for t in clang ld.lld cmake make pkg-config python3; do
  command -v "$t" >/dev/null 2>&1 || { echo "$t is missing: run ./build_linux.sh --deps (or install the packages in README.md)"; exit 1; }
done

echo "== Game: mkd_recomp (32-bit Xbox code host)"
make -C src/recomp
echo "== Game: mkd_pc (window, sound, input)"
cmake -S src/pc -B build/pc -DCMAKE_C_COMPILER=clang
make -C build/pc -j"$(nproc)"
echo "== Launcher"
cmake -S src/launcher -B build/launcher -DCMAKE_C_COMPILER=clang
make -C build/launcher -j"$(nproc)"

OUT="$REPO/build/linux"
mkdir -p "$OUT"
cp -f build/recomp/mkd_recomp build/pc/mkd_pc build/launcher/mkd_launcher "$OUT/"

if [ "$APPIMAGE" = 1 ]; then
  command -v mksquashfs >/dev/null 2>&1 || { echo "mksquashfs is missing: install squashfs-tools (or ./build_linux.sh --deps)"; exit 1; }
  D="$REPO/build/linux_deps"; RT="$D/runtime-x86_64"
  mkdir -p "$D"
  cleanup() { [ "$KEEP" = 1 ] || rm -rf "$D"; }
  trap cleanup EXIT
  if [ ! -f "$RT" ] || ! echo "$RT_SHA  $RT" | sha256sum -c --status; then
    echo "== Downloading the AppImage runtime: $RT_URL"
    curl -L --fail --retry 3 -o "$RT" "$RT_URL"
  fi
  if ! echo "$RT_SHA  $RT" | sha256sum -c --status; then
    echo "SHA-256 MISMATCH for $RT (expected $RT_SHA): deleted, nothing was run."
    rm -f "$RT"; exit 1
  fi
  echo "   sha256 ok"
  chmod +x "$RT"
  echo "== AppImage: launcher + game + fighter importer"
  python3 tools/appimage/build_appimage.py --runtime "$RT" --out "$OUT/MKDeception-x86_64.AppImage"
  echo "== AppImage: character editor (D3KOMP)"
  python3 tools/editor/packaging/build_editor_appimage.py --runtime "$RT" --out "$OUT/D3KOMP-Editor-x86_64.AppImage"
  echo "== AppImage: arena editor"
  python3 tools/editor/packaging/build_editor_appimage.py --runtime "$RT" --app arena --out "$OUT/MKD-Arena-Editor-x86_64.AppImage"
  rm -rf "$OUT"/*.AppDir "$OUT"/*.squashfs                 # the packers' work folders
fi

# only build/linux stays: the compile folders are copies of what is in it
rm -rf build/recomp build/pc build/launcher
if [ "$APPIMAGE" = 1 ]; then
  if [ "$BINS" = ask ]; then
    BINS=keep
    if [ -t 0 ]; then
      printf "Delete the plain programs (mkd_recomp, mkd_pc, mkd_launcher)? The AppImages contain them. [y/N] "
      read -r ans || ans=""
      case "$ans" in y|Y|yes|YES) BINS=delete ;; esac
    fi
  fi
  [ "$BINS" = delete ] && rm -f "$OUT/mkd_recomp" "$OUT/mkd_pc" "$OUT/mkd_launcher"
fi

echo
echo "Done: $OUT"
ls -1 "$OUT"
[ "$APPIMAGE" = 1 ] && echo "Copy the AppImages into your game folder and start MKDeception-x86_64.AppImage."
exit 0
