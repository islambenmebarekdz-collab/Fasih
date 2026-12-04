"""Build Fasih's French pronunciation lexicon, in ipa-dict's format (word<TAB>/ipa/), for lang_fr/gen_fr.py.

Sources:
 1. fr_extra.tsv: Fasih's own entries (computing, brands, names), which override everything;
 2. ipa-dict fr_FR (MIT), about 246,000 word forms, corrected by Wiktionary (WikiPron, CC BY-SA) where the two disagree:
    ipa-dict has real mistakes in frequent words (viennent read « vienn », faisait with è, fasse with an r);
    ipa-dict is kept when one of Wiktionary's variants agrees with it, and for verbs in -ent, which Wiktionary
    sometimes gives the noun's or adjective's reading;
 3. Wiktionary's words that ipa-dict lacks (about 32,000);
 4. eSpeak NG (GPL-3) for frequent words still missing (wordfreq's list), instead of the letter-to-sound rules:
    on words they both know, eSpeak is right three times in four, the rules about half the time.
usage: build_fr_lexicon.py fr_FR.txt fra_latn_broad.tsv fr_extra.tsv out.txt"""
import re, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
IPD, WP, EXTRA, OUT = sys.argv[1:5]
LOWER = "abcdefghijklmnopqrstuvwxyzàâæçèéêëîïñôöùûüÿœ"
WORD = re.compile("[" + LOWER + "]+(?:'[" + LOWER + "]+)*")

IPA = {"i": "i", "e": "e", "ɛ": "E", "a": "a", "ɑ": "a", "ɔ": "O", "o": "o", "u": "u", "y": "y", "ø": "eu", "œ": "oe",
       "ə": "ax", "ɛ̃": "en", "œ̃": "en", "ɑ̃": "an", "ɔ̃": "on", "j": "j", "w": "w", "ɥ": "hw", "p": "p", "b": "b", "t": "t",
       "d": "d", "k": "k", "g": "g", "ɡ": "g", "f": "f", "v": "v", "s": "s", "z": "z", "ʃ": "sh", "ʒ": "zh", "m": "m",
       "n": "n", "ɲ": "gn", "ŋ": "ng", "l": "l", "ʁ": "r", "r": "r", "x": "r", "ɪ": "i", "ʊ": "u"}
SKIP = set("ˈˌː.‿()ʼ' -")


def phones(p):
    out, i = [], 0
    while i < len(p):
        if p[i] in SKIP: i += 1; continue
        if p[i:i + 2] in IPA: out.append(IPA[p[i:i + 2]]); i += 2; continue
        if p[i] in IPA: out.append(IPA[p[i]]); i += 1; continue
        return None
    return out


def loose(ph):
    return [{"E": "e", "O": "o", "oe": "eu"}.get(x, x) for x in ph if x != "ax"]


def clean(p):
    """-> an IPA string gen_fr.py can read, or None"""
    p = p.replace(" ", "").replace("ˈ", "").replace("ˌ", "").replace("ɐ", "a").replace("ɹ", "ʁ").replace("ɾ", "ʁ")
    p = p.replace("ã", "ɑ̃").replace("õ", "ɔ̃").replace("ẽ", "ɛ̃").replace("ʀ", "ʁ")
    return p if phones(p) else None


lex, src = {}, {}
for line in open(EXTRA, encoding="utf-8"):
    line = line.split("#")[0].strip()
    if line:
        w, p = line.split("\t"); lex[w] = p; src[w] = "extra"

wp = {}
for line in open(WP, encoding="utf-8"):
    w, p = line.rstrip("\n").split("\t")
    c = clean(p)
    if c and WORD.fullmatch(w): wp.setdefault(w, []).append(c)

fixed = 0
for line in open(IPD, encoding="utf-8"):
    w, p = line.rstrip("\n").split("\t")
    w = w.lower().replace("’", "'")
    if w in lex or not WORD.fullmatch(w): continue
    p = p.split(",")[0].strip().strip("/")
    if not phones(p): continue
    if w in wp:
        mine = loose(phones(p))
        if not any(loose(phones(v)) == mine for v in wp[w]):
            v = wp[w][0]
            verb = w.endswith("ent") and phones(v)[-1:] == ["an"] and phones(p)[-1:] != ["an"]
            if not verb:
                p = v; fixed += 1
    lex[w] = p; src[w] = "ipa-dict"

for w, v in wp.items():
    if w not in lex:
        lex[w] = v[0]; src[w] = "wiktionary"

n_es = 0
try:
    import wordfreq, espeak_g2p
    espeak_g2p.voice("fr")
    for w in wordfreq.top_n_list("fr", 200000):
        if w in lex or not WORD.fullmatch(w) or len(w) < 3: continue
        e = espeak_g2p.ipa(w)
        if "(" in e: continue
        c = clean(e)
        if c: lex[w] = c; src[w] = "espeak"; n_es += 1
except ImportError:
    pass

# homograph keys written by scripts/fr_prep.py when the sentence shows the reading (2.1)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts"))
import fr_prep
for w in fr_prep.ENT_VERBS:
    if w in lex and lex[w].endswith("ɑ̃"):
        lex[w + "vb"] = lex[w][:-2]; src[w + "vb"] = "homograph"        # ils président: the ent is silent
for w in fr_prep.TIONS_VERBS:
    if w in lex and lex[w].endswith("sjɔ̃"):
        lex[w + "vb"] = lex[w][:-4] + "tjɔ̃"; src[w + "vb"] = "homograph"  # nous portions
lex.update({"sixc": "si", "dixc": "di", "huitc": "ɥi", "touspron": "tus", "plusfin": "plys", "estpoint": "ɛst"})

with open(OUT, "w", encoding="utf-8") as f:
    for w in sorted(lex):
        f.write(f"{w}\t/{lex[w]}/\n")
from collections import Counter
print(len(lex), "words;", fixed, "ipa-dict entries corrected from Wiktionary;", dict(Counter(src.values())), file=sys.stderr)
