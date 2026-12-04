#!/bin/bash
# Rebuild the English lexicon (third_party/rhvoice-english/cmulex.fst) from tools/lexicons (2.1).
# rhvoice_cmulex.tsv is RHVoice's original lexicon (dump_fst.py of its cmulex.fst), kept first so that the words the
# English voices were trained with keep their pronunciations. Needs foma, espeakng-loader and wordfreq (pip).
set -e
HERE=$(cd "$(dirname "$0")" && pwd); REPO=$HERE/../..
RH=${RH:-$REPO/build/rhvoice}
T=$(mktemp -d)
curl -sSL -o "$T/cmudict.dict" https://raw.githubusercontent.com/cmusphinx/cmudict/master/cmudict.dict
curl -sSL -o "$T/eng.tsv" https://raw.githubusercontent.com/CUNY-CL/wikipron/master/data/scrape/tsv/eng_latn_us_broad.tsv
python3 "$HERE/build_en_lexicon.py" "$HERE/rhvoice_cmulex.tsv" "$T/cmudict.dict" "$T/eng.tsv" "$HERE/en_extra.tsv,$HERE/en_homographs.tsv" "$HERE/en_lexicon.tsv"
python3 "$HERE/lex2att.py" "$HERE/en_lexicon.tsv" "$T/lex.att"
foma -e "read att $T/lex.att" -e "minimize net" -e "write att $T/min.att" -s >/dev/null
python3 "$RH/src/scripts/general/att2bin" "$T/min.att" "$REPO/third_party/rhvoice-english/cmulex.fst"
rm -rf "$T"
