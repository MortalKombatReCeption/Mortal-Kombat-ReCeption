#!/bin/bash
# Copies the original game folder, drops in build/default.xbe, and packs an XISO.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$(readlink -f "$ROOT/orig/mkd")"
OUTDIR="${MKD_ISO_OUT:-$ROOT/build/iso}"
STAGE="$OUTDIR/Mortal Kombat Deception Mod"
mkdir -p "$OUTDIR"
rsync -a --delete "$SRC/" "$STAGE/"
cp "$ROOT/build/default.xbe" "$STAGE/default.xbe"
cp "$ROOT/build/default.xbe" "$OUTDIR/default.xbe"
cd "$OUTDIR"
rm -f "MKDeception_Mod.iso"
"$ROOT/tools/bin/extract-xiso" -c "$STAGE" "MKDeception_Mod.iso"
ls -la "$OUTDIR"
