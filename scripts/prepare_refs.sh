#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/family_photos"
OUT="$SRC/_prepared"
mkdir -p "$OUT"

convert_ref() {
  local out_name="$1"
  local src_file="$2"
  local in_path="$SRC/$src_file"
  local out_path="$OUT/$out_name"
  if [[ ! -f "$in_path" ]]; then
    echo "MISSING: $in_path" >&2
    exit 1
  fi
  /usr/bin/sips -Z 1024 -s format jpeg -s formatOptions 90 "$in_path" --out "$out_path" >/dev/null
  echo "OK: $out_name <- $src_file"
}

# Primary portraits for all 13 family members
convert_ref "nicolas_ref.jpg"   "Nicolas 13.PNG"
convert_ref "nicolas_ref2.jpg"  "Nicolas 39.jpg"
convert_ref "cassiano_ref.jpg"  "Cassiano 72.jpg"
convert_ref "isabella_ref.jpg"  "Isabella 8.PNG"
convert_ref "hermes_ref.jpg"    "Hermes 393.PNG"
convert_ref "lia_ref.jpg"       "Lia 43.PNG"
convert_ref "anselmo_ref.jpg"   "Anselmo Bernardimjpg.jpg"
convert_ref "erica_ref.jpg"     "Erica 1.jpg"
convert_ref "erica_ref2.jpg"    "Erica 35.PNG"
convert_ref "henrique_ref.jpg"  "Henrique 1.jpg"
convert_ref "henrique_ref2.jpg" "Henrique 5.PNG"
convert_ref "nicole_ref.jpg"    "Nicole 1.PNG"
convert_ref "laura_ref.jpg"     "Laura 3.PNG"
convert_ref "laura_ref2.jpg"    "Laura 52.jpg"
convert_ref "helena_ref.jpg"    "Helena 7.PNG"
convert_ref "tita_ref.jpg"      "Tita 34.jpg"
convert_ref "tita_ref2.jpg"     "Tita 2.PNG"
convert_ref "frida_ref.jpg"     "Frida Dog 1.HEIC"
convert_ref "frida_ref2.jpg"    "Frida 3.HEIC"

echo "Prepared $(ls -1 "$OUT"/*.jpg | wc -l | tr -d ' ') reference portraits in $OUT"
