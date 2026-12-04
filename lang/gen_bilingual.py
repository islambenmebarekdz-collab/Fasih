"""Generate the foma sources of Fasih's bilingual (Arabic + English) RHVoice language.

One language, one phone set holding both: Arabic words go through Fasih's Arabic rules (gen_foma.py), words in
Latin letters through an English dictionary (en/cmulex.fst, read by the engine) and come out as English phones
marked with the prefix "e" (eaa, eih, et ...). Both are syllabified and labelled together, so a voice trained on
this language speaks both languages in one breath, with no second voice to hand over to.

usage: gen_bilingual.py OUT_SRC_DIR ENGLISH_SYL_FOMA [EN_PHONES_TSV]
Author: Riad Assoum project (written with Claude). License: LGPL-2.1+ like RHVoice.
"""
import os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT, EN_SYL = sys.argv[1], sys.argv[2]
TSV = sys.argv[3] if len(sys.argv) > 3 else os.path.join(HERE, "en_phones.tsv")
P = "e"  # English phone prefix (must match en_prefix in the engine)

subprocess.run([sys.executable, os.path.join(HERE, "gen_foma.py"), OUT], check=True, stdout=subprocess.DEVNULL)

def rd(n):
    return open(os.path.join(OUT, n), encoding="utf-8").read()

def wr(n, t):
    open(os.path.join(OUT, n), "w", encoding="utf-8").write(t)

def q(s):
    return '"' + s + '"'

# ---------------------------------------------------------------- English phone table
EN = []
for l in open(TSV, encoding="utf-8"):
    if l.strip() and not l.startswith("#"):
        EN.append(l.split())
EN_V = [r[0] for r in EN if r[1] == "+"]
EN_C = [r[0] for r in EN if r[1] == "-"]

# ---------------------------------------------------------------- alphabet and tokens
LOW, UP = "abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
wr("alphabet.foma", rd("alphabet.foma") + f"""define Latin [{" | ".join(q(c) for c in LOW + UP)}] ;
define CapLatin [{" | ".join(q(c) for c in UP)}] ;
""")
wr("tok.foma", """source alphabet.foma
define NZDigit 1|2|3|4|5|6|7|8|9 ;
define Digit %0|NZDigit ;
define Number %0 | [NZDigit Digit*] ;
define Apos %' | "’" ;
define ArWord Grapheme+ ;
define LatWord Latin+ [Apos Latin+]* ;
define Acronym CapLatin CapLatin+ ;
define Stage1 Number @-> ... num || _ ,,
ArWord @-> ... word || _ .#. | \\Grapheme ,,
LatWord @-> ... word || _ .#. | \\Latin ,,
\\[Grapheme | Digit | Latin] @-> ... sym || _ ;
define Stage2 num -> dig || Digit^15 _ ;
define Letter CapLatin - ["I" | "A"] ;
define Stage3 word -> lseq || [.#. | \\Latin] [Acronym | Letter] _ ;
regex Stage1 .o. Stage2 .o. Stage3 ;
""")
# Arabic words keep their letters; English words pass through unchanged
wr("downcase.foma", "regex ?* ;\n")   # every character passes unchanged (digits included)

# ---------------------------------------------------------------- syllables: Arabic rules or English onsets
src = open(EN_SYL, encoding="utf-8").read()
onsets = set()
for m in re.finditer(r"\{(\w+)\}|\[([a-z ]+)\]", src.split("define Onset2", 1)[1].split("define Onset ", 1)[0]):
    onsets.add(tuple(m.group(1)) if m.group(1) else tuple(m.group(2).split()))
ons1 = [c for c in EN_C if c != "ng"]
def pc(x):
    return q(P + x)
ev = " | ".join(pc(v + s) for v in EN_V for s in ("", "0", "1"))
ar = rd("syl.foma").replace("regex [C | V]+ .o. MarkSyl .o. Stress ;", "define ArabicSyl [C | V]+ .o. MarkSyl .o. Stress ;")
wr("syl.foma", ar + f"""
# English words: phones marked "{P}", stress on the vowels (0/1), CMU's allowed onsets
define EV [{ev}] ;
define EC [{" | ".join(pc(c) for c in EN_C)}] ;
define EOnset [0 | {" | ".join(pc(c) for c in ons1)} | {" | ".join("[" + " ".join(pc(c) for c in o) + "]" for o in sorted(onsets) if all(c in EN_C for c in o))}] ;
define EnglishSyl [EV | EC]* EV [EV | EC]* .o. [[EV EC*] @> ... "." || _ [EOnset EV]] ;
regex ArabicSyl | EnglishSyl ;
""")

# ---------------------------------------------------------------- English function words in the word classes
EFUNC = {
 "Prep": "in on at of to for from by with about into over under after before between through during without within upon",
 "Conj": "and or but if because so than that when while although though unless whether nor",
 "Part": "not no the a an to do does did is are was were be been am has have had will would can could shall should may might must",
 "Pron": "i you he she it we they me him her us them my your his its our their this these those who what which",
}
g = rd("gpos.foma")
for tag, words in EFUNC.items():
    forms = sorted({x for w in words.split() for x in (w, w.capitalize(), w.upper())})
    g = re.sub(rf"(define {tag} \[)", lambda m: m.group(1) + " | ".join(q(f) for f in forms) + " | ", g, count=1)
wr("gpos.foma", g)

# ---------------------------------------------------------------- phonemes.xml: both sets, plus the language
x = rd("phonemes.xml").replace('/>', ' lang="a"/>').replace('<phoneme name="pau" vc="-" cons="-" lang="a"/>', '<phoneme name="pau" vc="-" cons="-" lang="0"/>')
add = []
for ph, vc, vl, vh, vf, vr, cp, ct, cv in EN:
    if vc == "+":
        add.append(f'<phoneme name="{P}{ph}" vc="+" vlng="{vl}" vheight="{vh}" vfront="{vf}" vrnd="{vr}" cons="-" lang="e"/>')
    else:
        add.append(f'<phoneme name="{P}{ph}" vc="-" cons="+" cplace="{cp}" ctype="{ct}" cvox="{cv}" emph="-" lang="e"/>')
x = x.replace("</phonemes>", "\n".join(add) + "\n</phonemes>")
wr("phonemes.xml", x)
print("bilingual sources written to", OUT)
