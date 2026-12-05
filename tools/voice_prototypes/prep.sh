set -e
REPO=/home/claude/Fasih; R=/tmp/aseel/train; RB=/tmp/t2/build/rhvoice/b
export LD_LIBRARY_PATH="$RB/src/core:$RB/src/lib" RHVOICE_LABELS="$RB/src/utils/RHVoice-make-hts-labels" RHVOICE_LABEL_CONFIG=/tmp/aseel/labelcfg RHV_LANG=Arabic
mkdir -p /tmp/aseel/labelcfg /tmp/aseel/rhvdata/languages /tmp/aseel/rhvdata/voices /tmp/aseel/langs
ln -sfn $REPO/lang/Arabic /tmp/aseel/rhvdata/languages/Arabic; ln -sfn $REPO/voices/Aseel /tmp/aseel/rhvdata/voices/ref; ln -sfn $REPO/lang/Arabic /tmp/aseel/langs/Arabic
export RHV_DATA=/tmp/aseel/rhvdata RHV_LANG_DIR=/tmp/aseel/langs REPO
mkdir -p $R/work $R/corpus; cd $R
[ -e data ] || { ln -s $RHV_DATA data; ln -s $RHV_LANG_DIR lang; ln -s $REPO/tools tools; mkdir -p scripts; cp $REPO/scripts/*.py $REPO/scripts/*.sh scripts/; ln -s /tmp/aseel/corpus/wav corpus/wav; cp /tmp/aseel/corpus/text.tsv corpus/text.tsv; }
if [ ! -s work/ids.txt ]; then
  python3 scripts/make_ssml.py corpus/text.tsv work/input.ssml work/ids.txt | tail -n 1; mkdir -p work/lab0
  RHVOICE_DATA_PATH=$R/data RHVOICE_CONFIG_PATH=$RHVOICE_LABEL_CONFIG $RHVOICE_LABELS -p u work/input.ssml work/lab0 2>&1 | tail -n 1
fi
N=$(wc -l < work/ids.txt); H=$((N/2))
echo "== feats $(date +%H:%M)"
python3 scripts/feats.py corpus/wav work/feat 0 $H & python3 scripts/feats.py corpus/wav work/feat $H $N; wait
python3 scripts/feats2.py work/feat2 0 $H & python3 scripts/feats2.py work/feat2 $H $N; wait
echo "== align $(date +%H:%M)"
python3 scripts/align.py init | tail -1
for k in 1 2 3 4; do python3 scripts/align.py iter | tail -1; done
for k in 1 2; do python3 scripts/align.py iter --pauses | tail -1; done
python3 scripts/align.py final --pauses | tail -1
python3 scripts/full_labels.py | tail -1
echo "== PREP DONE $(date +%H:%M)"
