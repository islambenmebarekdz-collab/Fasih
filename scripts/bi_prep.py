"""Text preparation for Fasih's bilingual (Arabic + English) voices.

Arabic stretches get Fasih's usual treatment (normalize, light case, pausal endings, wasl); English stretches are
left exactly as written, for the English dictionary inside the bilingual language. An Arabic article or one-letter
prefix written straight onto an English word ("الEnglish", "وَNVDA", "بالـWindows") is split off and given its
vowel marks, so it is read as part of the same breath: "fi l-English", "wa NVDA", "bi l-Windows".

usage: python3 bi_prep.py < text   (one sentence per line, diacritized Arabic or plain English or both)
Author: Riad Assoum project (written with Claude). License: LGPL-2.1+ like RHVoice.
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_prep

LATIN = r"[A-Za-z][A-Za-z'’]*"
# Arabic prefix glued to a Latin word: optional wa/fa, optional bi/li/ka, optional article (with or without marks / tatweel)
GLUE = re.compile(r"(?<![\u0621-\u0652\u0670\u0671])"
                  r"((?:[وف][\u064E]?)?(?:[بلك][\u0650\u064E]?)?(?:[اٱ]?ل[\u0652]?)?)[\u064B-\u0652]*\u0640* ?(?=[A-Za-z])")
_ART = re.compile(r"^((?:[وف]\u064E?)?(?:[بك]\u0650?)?)[اٱ]?ل\u0652?$")
_LI_ART = re.compile(r"^((?:[وف]\u064E?)?)ل\u0650?ل\u0652?$")

def _prefix(p):
    """Give an Arabic prefix in front of an English word its marks; the article loses its hamza in connected speech."""
    if not p:
        return ""
    m = _LI_ART.match(p)
    if m and p.count("ل") == 2:   # li + article: "lil-"
        return re.sub("^([وف])(?!\u064E)", "\\1\u064E", m.group(1)) + "لِلْ"
    m = _ART.match(p)
    if m and "ل" in p:
        lead = m.group(1)
        lead = re.sub("^([وف])(?!\u064E)", "\\1\u064E", lead)
        lead = re.sub("([بك])(?!\u0650)", "\\1\u0650", lead)
        return lead + ("ٱلْ" if lead else "الْ")   # mark_wasl turns a lone article into a wasla after a word
    p = re.sub("([وف])(?![\u064E\u0650])", "\\1\u064E", p)
    p = re.sub("([بلك])(?![\u064E\u0650])", "\\1\u0650", p)
    return p

def split_runs(line):
    """Split a line into (is_english, text) runs; spaces and punctuation stay with the run before them."""
    out = []
    for m in re.finditer(LATIN + r"(?:[\s\-]+" + LATIN + r")*|[^A-Za-z]+", line):
        s = m.group(0)
        eng = bool(re.match("[A-Za-z]", s))
        if out and out[-1][0] == eng:
            out[-1] = (eng, out[-1][1] + s)
        else:
            out.append((eng, s))
    return out

def script_text(line, diacritize=None):
    """The sentence as a speaker reads it: Arabic diacritized (if diacritize is given), prefixes split off English."""
    if diacritize:
        line = "".join(s if eng else diacritize(s) for eng, s in split_runs(line))
    return GLUE.sub(lambda m: _prefix(m.group(1)) + " " if m.group(1) else m.group(0), line)

def prepare(line, diacritize=None):
    """One sentence of mixed text -> text for the bilingual language. diacritize(text) may add Arabic marks first."""
    line = script_text(line, diacritize)
    parts = []
    for eng, s in split_runs(line):
        if eng or not re.search("[\u0621-\u064A]", s):
            parts.append(s)
        else:
            parts.append(ar_prep.light_case(ar_prep.normalize(s)))
    text = re.sub(r"\s+", " ", "".join(parts)).strip()
    text = ar_prep.pausal_ending(text)
    return ar_prep.mark_wasl(text)

if __name__ == "__main__":
    for l in sys.stdin:
        if l.strip():
            print(prepare(l.strip()))
