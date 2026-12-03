"""Prepare and measure a bilingual (Arabic + English) recording script.

  bi_corpus.py prep IN.txt OUT.tsv      diacritize the Arabic parts with Rawi (English left alone), Fasih text rules
  bi_corpus.py keep IN.txt OUT.tsv      the Arabic is already diacritized: keep it, flag words where Rawi and Barq
                                        both read it differently (likely slips to check)
  bi_corpus.py labels OUT.tsv LABDIR    phone labels from the bilingual RHVoice language (needs RHVOICE_* env)
  bi_corpus.py cover LABDIR [LABDIR..]  what the script covers: phones, phone pairs, Arabic<->English joins
  bi_corpus.py order OUT.tsv PART:TSV:LABDIR ...   one recording script, sentences in the order that covers the
                                        most new phone pairs and language switches first (record from the top)

Author: Riad Assoum project (written with Claude). License: LGPL-2.1+ like RHVoice.
"""
import os, re, sys, glob, subprocess, collections
from xml.sax.saxutils import escape
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import bi_prep

AR_RUN = r"[\u0621-\u0652\u0670\u0671\u0640]+(?:\s+[\u0621-\u0652\u0670\u0671\u0640]+)*"

def rawi():
    sys.path.insert(0, "/home/claude/dup")
    from diac import Rawi
    r = Rawi()
    return r

def in_context(diac):
    """Diacritize a whole mixed line at once, each English stretch standing in as the noun شيء, so the Arabic around
    it keeps its sentence context (a diacritizer given only the fragments between English words gets them wrong)"""
    PH = "شيء"
    def run(line):
        runs = bi_prep.split_runs(line)
        eng = [s for e, s in runs if e]
        masked = ""
        for e, s in runs:
            glued = e and masked and re.search("[\u0621-\u0652\u0640]$", masked)
            masked += ((PH if glued else " " + PH) + " ") if e else s
        out = diac(masked)
        parts = re.split(r"\s*\u0634[\u064B-\u0652]*\u064A[\u064B-\u0652]*\u0621[\u064B-\u0652]*\s*", out)
        if len(parts) != len(eng) + 1:
            return None
        res = parts[0]
        for k, e in enumerate(eng):
            res += (" " if res and not res.endswith(" ") else "") + e.strip() + (" " if parts[k + 1] and not parts[k + 1][0] in ".,،؟?!:" else "") + parts[k + 1]
        return re.sub(r"\s+", " ", res).strip()
    return run

def barq(lib=os.environ.get("BARQ_LIB", "/tmp/barqnew/barq/b/libbarq.so"),
         model=os.environ.get("BARQ_MODEL", "/tmp/barqnew/barq/models/barq.tash")):
    import ctypes
    L = ctypes.CDLL(lib)
    L.tashkeel_create.restype = ctypes.c_void_p; L.tashkeel_create.argtypes = [ctypes.c_char_p]
    L.tashkeel_diacritize.restype = ctypes.c_void_p
    L.tashkeel_diacritize.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    L.tashkeel_free_str.argtypes = [ctypes.c_void_p]; L.tashkeel_set_restore_spelling.argtypes = [ctypes.c_void_p, ctypes.c_int]
    h = L.tashkeel_create(model.encode()); L.tashkeel_set_restore_spelling(h, 0)
    def one(t):
        b = t.encode(); n = ctypes.c_size_t(); p = L.tashkeel_diacritize(h, b, len(b), ctypes.byref(n))
        r = ctypes.string_at(p, n.value).decode(); L.tashkeel_free_str(p); return r
    return one

def _words(t):
    return re.findall(r"[\u0621-\u0652\u0670\u0671]+", t)

def prep(inp, out):
    """id, script text (what the speaker reads), text for the labels, words where Rawi and Barq disagree (check these)"""
    d, b = rawi(), barq()
    rows = [l.strip() for l in open(inp, encoding="utf-8") if l.strip() and not l.startswith("#")]
    flagged = 0
    with open(out, "w", encoding="utf-8") as f:
        for i, l in enumerate(rows, 1):
            cr, cb = in_context(d)(l), in_context(b)(l)
            sr = bi_prep.script_text(cr if cr else l, None if cr else (lambda s: re.sub(AR_RUN, lambda m: d(m.group(0)), s)))
            sb = bi_prep.script_text(cb if cb else l, None if cb else (lambda s: re.sub(AR_RUN, lambda m: b(m.group(0)), s)))
            wr, wb = _words(sr), _words(sb)
            diff = [x for x, y in zip(wr, wb) if x.replace("\u0652", "") != y.replace("\u0652", "")] if len(wr) == len(wb) else wr
            flagged += bool(diff)
            f.write(f"{i:05d}\t{sr}\t{bi_prep.prepare(sr)}\t{' '.join(diff)}\n")
    print(f"{len(rows)} sentences, {flagged} with words to check")

def keep(inp, out):
    d, b = rawi(), barq()
    strip = lambda t: re.sub("[\u064B-\u0652\u0670]", "", t)
    norm = lambda w: w.replace("\u0652", "").replace("\u0671", "\u0627")
    rows = [l.strip() for l in open(inp, encoding="utf-8") if l.strip() and not l.startswith("#")]
    flagged = 0
    with open(out, "w", encoding="utf-8") as f:
        for i, l in enumerate(rows, 1):
            mine = bi_prep.script_text(l)
            cr, cb = in_context(d)(strip(l)), in_context(b)(strip(l))
            diff = []
            if cr and cb:
                wm, wr, wb = _words(mine), _words(bi_prep.script_text(cr)), _words(bi_prep.script_text(cb))
                if len(wm) == len(wr) == len(wb):
                    diff = [f"{m}→{r}" for m, r, x in zip(wm, wr, wb) if norm(r) == norm(x) and norm(m) != norm(r)]
            flagged += bool(diff)
            f.write(f"{i:05d}\t{l}\t{bi_prep.prepare(mine)}\t{' '.join(diff)}\n")   # the speaker reads the line as written
    print(f"{len(rows)} sentences, {flagged} with words to check")

def labels(tsv, labdir):
    os.makedirs(labdir, exist_ok=True)
    rows = [l.rstrip("\n").split("\t") for l in open(tsv, encoding="utf-8")]
    ssml = os.path.join(labdir, "in.ssml")
    open(ssml, "w", encoding="utf-8").write('<speak xml:lang="ar">' + "".join(f"<s>{escape(r[2])}</s>" for r in rows) + "</speak>")
    b = os.environ.get("RHB", "/tmp/t2/build/rhvoice/b")
    subprocess.run([b + "/src/utils/RHVoice-make-hts-labels", "-p", "u", ssml, labdir], check=True,
                   env=dict(os.environ, LD_LIBRARY_PATH=b + "/src/lib:" + b + "/src/core"))

def phones(lab):
    return [re.match(r"[^-]*-([^+]*)\+", l.split()[-1]).group(1) for l in open(lab) if l.strip()]

def lang(p):
    return "" if p == "pau" else ("en" if p.startswith("e") and p not in ("E",) else "ar")

def cover(dirs):
    ph, pairs, sw = collections.Counter(), collections.Counter(), collections.Counter()
    n = 0
    for d in dirs:
        for lab in glob.glob(os.path.join(d, "u_*.lab")):
            n += 1; P = phones(lab)
            ph.update(P)
            for a, b in zip(P, P[1:]):
                pairs[(a, b)] += 1
                if lang(a) and lang(b) and lang(a) != lang(b):
                    sw[(a, b)] += 1
    en = [p for p in ph if lang(p) == "en"]; ar = [p for p in ph if lang(p) == "ar"]
    print(f"sentences {n}; phones: Arabic {len(ar)}, English {len(en)}; phone pairs {len(pairs)}; "
          f"Arabic<->English joins {sum(sw.values())} ({len(sw)} different)")
    print("rarest phones:", ", ".join(f"{p} {c}" for p, c in sorted(ph.items(), key=lambda x: x[1])[:12]))
    return ph, pairs, sw

def order(out, parts):
    items = []
    for spec in parts:
        name, tsv, labdir = spec.split(":")
        rows = [l.rstrip("\n").split("\t") for l in open(tsv, encoding="utf-8")]
        for k, r in enumerate(rows):
            lab = os.path.join(labdir, f"u_{k + 1}.lab")
            if not os.path.exists(lab):
                continue
            P = phones(lab)
            units = set(P) | {a + "|" + b for a, b in zip(P, P[1:])}
            sw = {a + ">" + b for a, b in zip(P, P[1:]) if lang(a) and lang(b) and lang(a) != lang(b)}
            items.append(dict(part=name, id=r[0], text=r[1], units=units, sw=sw, n=len(P)))
    seen = collections.Counter(); left = list(range(len(items))); res = []
    # greedy: what a sentence adds, divided by its length; a language switch counts three times
    while left:
        best = max(left, key=lambda i: (sum(1.0 / (1 + seen[u]) for u in items[i]["units"]) +
                                        3 * sum(1.0 / (1 + seen[u]) for u in items[i]["sw"])) / (5 + items[i]["n"]))
        left.remove(best); res.append(items[best])
        seen.update(items[best]["units"]); seen.update(items[best]["sw"])
    with open(out, "w", encoding="utf-8") as f:
        f.write("order\tid\tpart\ttext\n")
        for k, it in enumerate(res, 1):
            f.write(f"{k:05d}\t{it['part']}-{it['id']}\t{it['part']}\t{it['text']}\n")
    print(f"{len(res)} sentences ordered into {out}")

if __name__ == "__main__":
    c = sys.argv[1]
    if c == "prep": prep(sys.argv[2], sys.argv[3])
    elif c == "keep": keep(sys.argv[2], sys.argv[3])
    elif c == "labels": labels(sys.argv[2], sys.argv[3])
    elif c == "cover": cover(sys.argv[2:])
    elif c == "order": order(sys.argv[2], sys.argv[3:])
