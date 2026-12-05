#!/bin/bash
# Build Fasih's bilingual Arabic + English data-only RHVoice language into $OUT (default ../ArabicEnglish).
# English comes from $EN (default: RHVoice's English, CMU dictionary); point EN at another English language folder
# with cmulex.fst / cmulex.lts / lseq.fst (and replace en_phones.tsv) to use another English, a British one say.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
RH=${RH:-$HERE/../build/rhvoice}
EN=${EN:-$HERE/../third_party/rhvoice-english}
EN_SYL=${EN_SYL:-$RH/src/scripts/English/syl.foma}
OUT=$(realpath -m "${1:-$HERE/ArabicEnglish}")
GEN=$HERE/src_bi
python3 "$HERE/gen_bilingual.py" "$GEN" "$EN_SYL" >/dev/null
mkdir -p "$OUT/en"
cd "$GEN"
for f in g2p syl tok downcase gpos spell numbers key msg lseq; do
  rm -f $f.att
  foma -e "source $f.foma" -e "write att $f.att" -s >/dev/null 2>&1
  [ -s $f.att ] || { echo "foma failed: $f"; exit 1; }
  python3 "$RH/src/scripts/general/att2bin" $f.att "$OUT/$f.fst"
done
python3 "$RH/src/scripts/general/dtree2bin" phrasing.tree "$OUT/phrasing.dt"
python3 "$RH/src/scripts/general/dtree2bin" "$HERE/pitch-mod-ar.tree" "$OUT/pitch-mod.dt"   # 2.1: question intonation
cp phonemes.xml "$OUT/"
cp "$HERE/Arabic/labelling.xml" "$OUT/labelling.xml"   # the same labels as Arabic: the phone names carry the language
cp "$EN/cmulex.fst" "$EN/cmulex.lts" "$EN/lseq.fst" "$OUT/en/"
python3 - "$OUT/graph.txt" <<'PY'
import sys
letters = [chr(c) for c in list(range(0x0621, 0x063B)) + list(range(0x0641, 0x064B))] + ["ٱ", "ڤ", "پ", "گ", "چ"]
marks = [chr(c) for c in range(0x064B, 0x0653)] + ["ٰ", "ـ"]
with open(sys.argv[1], "w", encoding="utf-8") as f:
    for ch in letters:
        f.write(f"{ch} {'v' if ch in chr(0x627)+chr(0x648)+chr(0x64A)+chr(0x649) else 'c'}\n")
    for ch in marks:
        f.write(f"{ch} {'v' if ch in ''.join(chr(c) for c in range(0x64B,0x651)) else 'c'}\n")
    for ch in "abcdefghijklmnopqrstuvwxyz":
        f.write(f"{ch} {'v' if ch in 'aeiouy' else 'c'}\n")
PY
printf 'name=ArabicEnglish\ndata_only=true\nformat=1\nrevision=1\n' > "$OUT/language.info"
printf 'language2=ar\nlanguage3=ara\ncountry2=EN\ncountry3=ENG\nms_id=1025\n' > "$OUT/locale.info"
printf 'g2p.case=false\nuse_pseudo_english=false\n' > "$OUT/language.conf"
echo "built $OUT"
