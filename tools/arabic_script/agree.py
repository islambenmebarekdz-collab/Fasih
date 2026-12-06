import sys, os, json, re
sys.path.insert(0,"/home/claude/Fasih/addon_src/sapi"); os.environ["FASIH_NVDA_CONFIG"]="/tmp"
import fasih_sapi_host as h
h.install_stand_ins(); sys.path.insert(0,"/tmp/ad/synthDrivers")
from fasih.arabic import ar_tashkeel as T
part, nparts = int(sys.argv[1]), int(sys.argv[2])
items = json.load(open("/tmp/cor/cands.json"))[part::nparts]
MK = re.compile("[ً-ْٰ]")
def norm(w):
    w = w.replace("ٱ", "ا").replace("ْ", "")          # sukun and wasl spelled either way
    w = re.sub("[^ء-ّٰ]", "", w)
    return w
out = []
for src, cat in items:
    bare = MK.sub("", src)
    try:
        r = T.diacritize_strict(bare, backend="rawi"); b = T.diacritize_strict(bare, backend="shams")
    except Exception:
        continue
    if not r or not b: continue
    S, R, B = [norm(x) for x in src.split()], [norm(x) for x in r.split()], [norm(x) for x in b.split()]
    if not (len(S) == len(R) == len(B)): continue
    rb = sum(x == y for x, y in zip(R, B)); sr = sum(x == y for x, y in zip(S, R)); sb = sum(x == y for x, y in zip(S, B))
    n = len(S)
    # keep: Rawi and Barq agree on every word (their reading is used), or the source agrees in full with one of them
    # each word: the reading at least two of the three (source, Rawi, Barq) give; the sentence is kept only if every
    # word has such a majority
    words, ok = [], True
    rw, bw, sw = r.split(), b.split(), src.split()
    for i in range(n):
        if R[i] == B[i]: words.append(rw[i])
        elif S[i] == R[i]: words.append(rw[i])
        elif S[i] == B[i]: words.append(bw[i])
        else: ok = False; break
    if ok:
        t = " ".join(words)
        if src[-1] in ".؟!" and t[-1] not in ".؟!": t += src[-1]
        out.append([t, cat, "rb" if rb == n else "vote"])
json.dump(out, open("/tmp/cor/agree_%d.json" % part, "w"), ensure_ascii=False)
print(part, len(items), len(out))
