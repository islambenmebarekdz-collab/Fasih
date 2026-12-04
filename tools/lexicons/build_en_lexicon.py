"""Build Fasih's English pronunciation lexicon (for the C++ English language's cmulex.fst).

Sources, in order of trust (a later source only adds words the earlier ones lack):
 1. en_extra.tsv: Fasih's own entries (computing, brands, Arabic names), which override everything;
 2. RHVoice's own English lexicon (Festival's CMU lexicon, the one the English voices were trained with), unchanged;
 3. the current CMU Pronouncing Dictionary (cmusphinx/cmudict, BSD) for the words RHVoice's lacks;
 4. Wiktionary's American pronunciations (WikiPron, CC BY-SA), with stress taken from eSpeak NG;
 5. eSpeak NG (GPL-3) for frequent words still missing (wordfreq's list), instead of RHVoice's letter-to-sound guess.
Output: word<TAB>phones, phones in RHVoice's form (lowercase ARPAbet with stress digits).
usage: build_en_lexicon.py rhvoice_cmulex.tsv cmudict.dict eng_latn_us_broad.tsv en_extra.tsv out.tsv
(rhvoice_cmulex.tsv: dump_fst.py of RHVoice English's cmulex.fst)"""
import re, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

OLD, CMU, WP, EXTRA, OUT = sys.argv[1:6]
VOW = {"aa", "ae", "ah", "ao", "aw", "ay", "eh", "er", "ey", "ih", "iy", "ow", "oy", "uh", "uw", "ax"}
WORD = re.compile(r"[a-z]+(?:'[a-z]+)*")

# IPA (American) -> ARPAbet, without stress; tokens are eSpeak's or WikiPron's space-separated phonemes
IPA = {"ɑ": "aa", "ɑː": "aa", "æ": "ae", "ʌ": "ah", "ə": "ax", "ɐ": "ax", "ɔ": "ao", "ɔː": "ao", "aʊ": "aw", "aɪ": "ay",
       "ɛ": "eh", "ɝ": "er", "ɜː": "er", "ɜ": "er", "ɚ": "er", "eɪ": "ey", "ɪ": "ih", "ᵻ": "ih", "ɨ": "ih", "i": "iy",
       "iː": "iy", "oʊ": "ow", "o": "ow", "əʊ": "ow", "ɔɪ": "oy", "ʊ": "uh", "u": "uw", "uː": "uw", "e": "ey", "a": "aa",
       "ɒ": "aa", "b": "b", "tʃ": "ch", "d": "d", "ð": "dh", "f": "f", "ɡ": "g", "g": "g", "h": "hh", "dʒ": "jh",
       "k": "k", "l": "l", "ɫ": "l", "m": "m", "n": "n", "ŋ": "ng", "p": "p", "ɹ": "r", "r": "r", "s": "s", "ʃ": "sh",
       "t": "t", "ɾ": "t", "ʔ": "t", "θ": "th", "v": "v", "w": "w", "ʍ": "w", "j": "y", "z": "z", "ʒ": "zh", "x": "k",
       "ɔːɹ": "ao r", "ɔɹ": "ao r", "ɑːɹ": "aa r", "ɑɹ": "aa r", "ɛɹ": "eh r", "ɪɹ": "ih r", "ʊɹ": "uh r", "oːɹ": "ao r",
       "aɪɚ": "ay er", "aɪə": "ay ax", "iə": "iy ax", "aʊɚ": "aw er", "aʊə": "aw ax", "əl": "ax l", "l̩": "ax l",
       "n̩": "ax n", "m̩": "ax m", "oː": "ao", "eə": "eh r", "ɪə": "ih r", "ʊə": "uh r", "ɑ̃": "aa n", "ɔ̃": "ao n",
       "ɛ̃": "eh n", "æ̃": "ae n"}


def ipa_tokens(s):
    """-> list of (arpabet phone, stress) with stress 1/2 on vowels the IPA marks, else 0; None if unknown"""
    out, pending = [], 0
    for t in s.split():
        while t and t[0] in "ˈˌ":
            pending = 1 if t[0] == "ˈ" else 2; t = t[1:]
        t = t.replace("̩", "̩")
        if not t: continue
        if t in ("ˈ", "ˌ", ".", "‿"): continue
        key = t if t in IPA else t.rstrip("̥̚ʰʲ̯")
        if key not in IPA: return None
        for ph in IPA[key].split():
            if ph in VOW:
                out.append((ph, pending)); pending = 0
            else:
                out.append((ph, None))
    return out


def arpa(toks):
    """(phone, stress) list -> RHVoice phones: stress digits on vowels, unstressed ah -> ax"""
    res, has1 = [], any(s == 1 for _, s in toks)
    first = True
    for ph, s in toks:
        if s is None:
            res.append(ph); continue
        if not has1 and first: s = 1          # a word always has one main stress
        first = False
        if ph == "ax" and s: ph = "ah"          # a stressed schwa is ah; an unstressed ʌ stays ah (un- in unable)
        res.append(f"{ph}{s}")
    return res


def esp_word(w):
    import espeak_g2p
    s = espeak_g2p.ipa(w)
    if "(" in s: return None                   # eSpeak switched language: not a reliable English guess
    t = ipa_tokens(s)
    return arpa(t) if t else None


lex, src = {}, {}
for extra in EXTRA.split(","):           # en_extra.tsv,en_homographs.tsv
    for line in open(extra, encoding="utf-8"):
        line = line.split("#")[0].strip()
        if not line: continue
        w, p = line.split("\t")
        lex[w.lower()] = p.split(); src[w.lower()] = "extra"

for line in open(OLD, encoding="utf-8"):
    w, p = line.rstrip("\n").split("\t")
    if w not in lex:
        lex[w] = p.split(); src[w] = "rhvoice"

for line in open(CMU, encoding="utf-8"):
    line = line.split("#")[0].strip()
    if not line: continue
    w, *p = line.split()
    if "(" in w or not WORD.fullmatch(w) or w in lex: continue
    # as in Festival's lexicon: an unstressed AH is the schwa ax
    lex[w] = ["ax" if x == "AH0" else x.lower() for x in p]; src[w] = "cmu"

import espeak_g2p
espeak_g2p.voice("en-us")
n_wp = 0
seen = set()
for line in open(WP, encoding="utf-8"):
    w, p = line.rstrip("\n").split("\t")
    w = w.lower()
    if not WORD.fullmatch(w) or w in lex or w in seen: continue
    seen.add(w)
    t = ipa_tokens(p)
    if not t: continue
    # stress: from eSpeak's own reading of the word, vowel by vowel, when the vowel counts agree
    e = espeak_g2p.ipa(w)
    et = ipa_tokens(e) if "(" not in e else None
    ev = [s for _, s in et if s is not None] if et else []
    wv = [i for i, (_, s) in enumerate(t) if s is not None]
    if et and len(ev) == len(wv):
        for k, i in enumerate(wv):
            t[i] = (t[i][0], ev[k])
    lex[w] = arpa(t); src[w] = "wiktionary"; n_wp += 1

n_es = 0
try:
    import wordfreq
    for w in wordfreq.top_n_list("en", 200000):
        if w in lex or not WORD.fullmatch(w) or len(w) < 4 or not re.search("[aeiouy]", w): continue
        p = esp_word(w)
        if p: lex[w] = p; src[w] = "espeak"; n_es += 1
except ImportError:
    pass

with open(OUT, "w", encoding="utf-8") as f:
    for w in sorted(lex):
        # RHVoice's English (Festival's CMU lexicon) has two stress levels: secondary stress counts as stressed
        f.write(w + "\t" + " ".join(x.replace("2", "1") for x in lex[w]) + "\n")
from collections import Counter
print(len(lex), "words", dict(Counter(src.values())), file=sys.stderr)
