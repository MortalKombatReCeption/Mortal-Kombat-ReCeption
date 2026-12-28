#!/bin/bash
# Rebuild mods/da_builtin/files/art/mkda_<x>.ssf: MKDA special-move scripts translated into the
# built-in MKDA fighters' main modules (tools/mkda/builtin_specials.py). Function numbers printed
# here are the ones roster.ini's `special =` lines use (3, 4, ... after start/reload).
# usage: build.sh <mkda artxbox dir> <out mod dir>
set -e
D="$1"; OUT="$2"; HERE="$(cd "$(dirname "$0")" && pwd)"; A="$HERE/../../../orig/mkd/art"
mkdir -p "$OUT/files/art"
# b <mkd file> <mkda file> <first id of his sounds, see build_costumes.py> <functions...>
b() { "${PYTHON:-python3}" "$HERE/../builtin_specials.py" "--snd=$2:$3" "$A/mkda_$1.ssf" "$D/$2.ssf" "$OUT/files/art/mkda_$1.ssf" "${@:4}" | grep " = #"; }
b quanchi quanchi 0x6200 floor_kick
b cage cage 0x6400 shadow_kick cage_splits_uppercut
b sonya sonya 0x6500 sonya_liu_kang_kick
b nitara vamp_f 0x6600 super_leg_slam batgirl_escape
b kitana kitana 0x6900 pretty_kitana_kick
b drahmin drahmin 0x6a00 drahmin_propeller drahmin_uppercut
# pause-menu move lists (Jax / Kung Lao only get a list: their specials are Midway's own functions)
for f in jax kunglao shang frost; do cp "$A/mkda_$f.ssf" "$OUT/files/art/mkda_$f.ssf"; done
for f in quanchi cage sonya nitara kitana drahmin jax kunglao shang frost; do
  "${PYTHON:-python3}" "$HERE/../movelist.py" "$OUT/files/art/mkda_$f.ssf" "$HERE/movelist_$f.txt" "$OUT/files/art/mkda_$f.ssf.tmp" >/dev/null
  mv "$OUT/files/art/mkda_$f.ssf.tmp" "$OUT/files/art/mkda_$f.ssf"
done
"${PYTHON:-python3}" "$HERE/../classic_moves.py" fatality:raiden "$A/mkda_rayden.ssf" "$D/rayden.ssf" "$OUT/files/art/mkda_rayden.ssf"
"${PYTHON:-python3}" "$HERE/../raiden_light.py" "$OUT/files/art/mkda_rayden.ssf" "$D/rayden.ssf" "$D/alt_rayden.ssf" "$OUT/files/art/mkda_rayden.ssf.tmp"
mv "$OUT/files/art/mkda_rayden.ssf.tmp" "$OUT/files/art/mkda_rayden.ssf"
"${PYTHON:-python3}" "$HERE/../jax_moves.py" "$OUT/files/art/mkda_jax.ssf" "$D/jax.ssf" "$OUT/files/art/mkda_jax.ssf.tmp"
mv "$OUT/files/art/mkda_jax.ssf.tmp" "$OUT/files/art/mkda_jax.ssf"
"${PYTHON:-python3}" "$HERE/../kunglao_moves.py" "$OUT/files/art/mkda_kunglao.ssf" "$D/kunglao.ssf" "$OUT/files/art/mkda_kunglao.ssf.tmp"
mv "$OUT/files/art/mkda_kunglao.ssf.tmp" "$OUT/files/art/mkda_kunglao.ssf"
"${PYTHON:-python3}" "$HERE/../quanchi_moves.py" "$OUT/files/art/mkda_quanchi.ssf" "$D/quanchi.ssf" "$OUT/files/art/mkda_quanchi.ssf.tmp"
mv "$OUT/files/art/mkda_quanchi.ssf.tmp" "$OUT/files/art/mkda_quanchi.ssf"
"${PYTHON:-python3}" "$HERE/../cage_moves.py" "$OUT/files/art/mkda_cage.ssf" "$D/cage.ssf" "$OUT/files/art/mkda_cage.ssf.tmp"
mv "$OUT/files/art/mkda_cage.ssf.tmp" "$OUT/files/art/mkda_cage.ssf"
"${PYTHON:-python3}" "$HERE/../sonya_moves.py" "$OUT/files/art/mkda_sonya.ssf" "$D/sonya.ssf" "$OUT/files/art/mkda_sonya.ssf.tmp"
mv "$OUT/files/art/mkda_sonya.ssf.tmp" "$OUT/files/art/mkda_sonya.ssf"
"${PYTHON:-python3}" "$HERE/../nitara_moves.py" "$OUT/files/art/mkda_nitara.ssf" "$D/vamp_f.ssf" "$OUT/files/art/mkda_nitara.ssf.tmp"
mv "$OUT/files/art/mkda_nitara.ssf.tmp" "$OUT/files/art/mkda_nitara.ssf"
"${PYTHON:-python3}" "$HERE/../shang_moves.py" "$OUT/files/art/mkda_shang.ssf" "$D/shangtsung.ssf" "$OUT/files/art/da_shang.ssf"
rm "$OUT/files/art/mkda_shang.ssf"
"${PYTHON:-python3}" "$HERE/../frost_moves.py" "$OUT/files/art/mkda_frost.ssf" "$D/subzerette.ssf" "$OUT/files/art/mkda_frost.ssf.tmp"
mv "$OUT/files/art/mkda_frost.ssf.tmp" "$OUT/files/art/mkda_frost.ssf"
"${PYTHON:-python3}" "$HERE/../kitana_moves.py" "$OUT/files/art/mkda_kitana.ssf" "$D/kitana.ssf" "$OUT/files/art/mkda_kitana.ssf.tmp"
mv "$OUT/files/art/mkda_kitana.ssf.tmp" "$OUT/files/art/mkda_kitana.ssf"
"${PYTHON:-python3}" "$HERE/../drahmin_moves.py" "$OUT/files/art/mkda_drahmin.ssf" "$D/drahmin.ssf" "$OUT/files/art/da_drahmin.ssf"
rm "$OUT/files/art/mkda_drahmin.ssf"
# second costumes, cloth, sounds; writes $OUT/roster.ini
"${PYTHON:-python3}" "$HERE/build_costumes.py" "$D" "$OUT"
# victory poses (player data field 78): the first V_<style>_into / _loop pair of the DA file; Raiden keeps Midway's
for p in "$OUT"/files/art/mkda_*.ssf "$OUT"/files/art/da_*.ssf; do
  s=$(basename "$p" .ssf); s=${s#mkda_}; s=${s#da_}; s=${s%_alt}
  case $s in nitara) s=vamp_f;; shang) s=shangtsung;; frost) s=subzerette;; esac
  [ -f "$D/$s.ssf" ] || continue
  "${PYTHON:-python3}" "$HERE/../victory.py" "$p" "$D/$s.ssf" auto - "$p.tmp" >/dev/null && mv "$p.tmp" "$p"
done
