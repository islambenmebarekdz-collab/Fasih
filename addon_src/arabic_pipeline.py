# -*- coding: utf-8 -*-
"""Arabic text pipeline run (on the TTS thread) before RHVoice sees the text.

Combines the best processing of three add-ons:
  * ClaritySynth 3.0 (Riad Assoum): number/date/currency reading (ar_textnorm),
    Rawi diacritization that keeps the user's own harakat (ar_tashkeel + ar_g2p).
  * PlanetBlindTech's RHVoice Arabic (GPL-3.0): user dictionary and default
    pronunciation rules, emoji/symbol names, single-character names,
    presentation-form cleanup, post-diacritization fixes and pausal sukoon.
  * This add-on: connected-speech hamzat al-wasl marking (ar_prep), matching training.
Any failure falls back to the text so far, so speech never stops.
"""
import os
import re
import unicodedata
import threading

_AR = re.compile(r"[؀-ۿ]")
_lock = threading.Lock()
_boot_lock = threading.Lock()
_ready = None

# user-adjustable (set by the driver)
options = {"read_emojis": True, "pausal_ending": True, "full_case": False, "mixed_priority": "auto"}


def _log_error(msg):
    try:
        from logHandler import log
        log.error(msg, exc_info=True)
    except Exception:
        pass


def _boot():
    """Load Rawi once; thread-safe (preload thread and TTS thread may race)."""
    global _ready
    if _ready is not None:
        return _ready
    with _boot_lock:
        if _ready is not None:
            return _ready
        try:
            from .arabic import ar_tashkeel
            ar_tashkeel.set_backend(options.get("diacritizer", "rawi_barq"))
            _ready = True
        except Exception:
            _log_error("Fasih: tashkeel unavailable")
            _ready = False
    return _ready


def init_dictionaries(config_dir):
    try:
        from .pbt import dictionary_manager as dm
        dm.load_default()
        dm.load_user_dictionary(config_dir)
    except Exception:
        _log_error("Fasih: dictionaries unavailable")


def preload():
    """Load Rawi in the background so the first utterance is not slow (and the pause model and fixed words)."""
    try:
        _pause_model(); _fixed_table()
    except Exception:
        pass
    def run():
        if _boot():
            try:
                from .arabic import ar_tashkeel
                ar_tashkeel.diacritize_strict("بسم", backend=ar_tashkeel.get_backend())
            except Exception:
                pass
    threading.Thread(target=run, daemon=True).start()


_TAN_AFTER_ALIF = re.compile("\u0627\u064b")                        # اً -> ًا (standard spelling)
_FATHA_TAN = re.compile("\u064e+(?=[\u0627\u0649]?\u064b)|(?<=\u064b)\u064e+")  # fatha next to tanween
_DUP = re.compile("([\u064b-\u0652])\\1+")                          # the same mark twice


def _tanween_pre(text):
    return _TAN_AFTER_ALIF.sub("\u064b\u0627", text)


def _alif_fatha(text):
    # a fatha written on the alif instead of the letter before it (لاَم): the voice would read
    # the alif as a hamza (لَآم). Put the fatha back on the letter: لَام.
    return re.sub("([\u0628-\u064a])\u0627\u064e", "\\1\u064e\u0627", text)


# invisible format characters (ZWNJ, ZWJ, zero-width space, direction marks, BOM, soft hyphen,
# tatweel): the voice read them as breaks inside a word
_INVISIBLE = re.compile("[\u00ad\u061c\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
_TATWEEL = "\u0640"
# names said when the cursor lands on one of them alone (sent raw, they hung the engine)
_INV_NAMES = {"\u200c": "مَانِعُ ٱلْوَصْل", "\u200d": "وَاصِل", "\u200b": "مَسَافَةٌ صِفْرِيَّة",
              "\u200e": "عَلَامَةُ ٱلْيَسَار", "\u200f": "عَلَامَةُ ٱلْيَمِين", "\u061c": "عَلَامَةٌ عَرَبِيَّة",
              "\u00ad": "شَرْطَةٌ مَخْفِيَّة", "\ufeff": "رَمْزٌ خَفِيّ", _TATWEEL: "تَطْوِيل"}


def _clean_invisible(text):
    """None if the text is only invisible characters / tatweel (then it is named or skipped)."""
    s = text.strip()
    if len(s) == 1 and (s in _INV_NAMES or _INVISIBLE.match(s)):
        return _INV_NAMES.get(s, "رَمْزٌ خَفِيّ")
    text = _INVISIBLE.sub("", text)
    if _TATWEEL in text:
        rest = text.replace(_TATWEEL, "")
        # inside or next to words the tatweel is only stretching: dropped (Rawi never sees it);
        # tatweels on their own are named
        text = rest if rest.strip() else _INV_NAMES[_TATWEEL]
    return text if text.strip() else " "


def _alif_marks(text):
    # a haraka on a bare alif (اُ، اِ، اْ، اّ) or on آ (which already holds its vowel) was read as an
    # extra vowel or a stutter: the mark is dropped (the alif's fathatan, اً, stays)
    text = re.sub("\u0627[\u064c-\u0652]+", "\u0627", text)
    return re.sub("\u0622[\u064b-\u0652]+", "\u0622", text)


def _tanween_post(text):
    text = _alif_marks(_alif_fatha(text))
    text = re.sub("\u0625[\u064e\u064f]", "\u0625\u0650", text)   # إ always takes kasra
    text = re.sub("(?<=\u064a\u0652)\u0643\u064e(?=\u0645)", "\u0643\u064f", text)  # عَلَيْكُم
    text = re.sub("(?<=\u064a\u0652)\u0647[\u064e\u064f](?=\u0645)", "\u0647\u0650", text)  # عَلَيْهِم
    text = _TAN_AFTER_ALIF.sub("\u064b\u0627", text)
    text = _FATHA_TAN.sub("", text)
    return _DUP.sub("\\1", text)


_MARKS_RE = re.compile("[\u064b-\u0652]")


def _strip_lone_tanween(text):
    """A word whose only mark is a final tanween (e.g. منبعًا) would be kept as
    'already diacritized' and left bare. Drop that tanween so Rawi vowels the word,
    and remember which words had it. Returns (text, set of word indexes)."""
    words = text.split(" ")
    had = set()
    for i, w in enumerate(words):
        m = re.search("([\u064b-\u064d])(\u0627|\u0649)?([^\u0621-\u064a]*)$", w)
        if m and len(_MARKS_RE.findall(w)) == 1:
            words[i] = w[:m.start()] + (m.group(2) or "") + m.group(3)
            had.add((i, m.group(1)))
    return " ".join(words), had


def _restore_tanween(text, had):
    if not had:
        return text
    words = text.split(" ")
    for i, mark in had:
        if i >= len(words):
            continue
        w = words[i]
        m = re.search("[\u064b-\u0650]?(\u0627|\u0649)?([^\u0621-\u064a\u064b-\u0652]*)$", w)
        if m:
            words[i] = w[:m.start()] + mark + (m.group(1) or "") + m.group(2)
    return " ".join(words)


# --- mixed Arabic / Latin text ---------------------------------------------------------
# A Latin island is a run of Latin words with what is attached to them (Ctrl+C, e-mail
# addresses, 5 PM, v2.0). In "auto" and "secondary" modes it is hidden from the Arabic
# normalizer and diacritizer, so the secondary voice gets it exactly as written
# (before, "I like playing" became "أول like playing": I was taken for a Roman numeral).
_LAT_WORD = r"[A-Za-z][A-Za-z0-9@._+\-/'\u2019&#%]*"
_ISLAND = re.compile(r"(?:\d+(?:[.,:]\d+)*[ \t]*)?" + _LAT_WORD + r"(?:[ \t]*[.,:;!?]?[ \t]+(?=[A-Za-z0-9])(?:\d+(?:[.,:]\d+)*|" + _LAT_WORD + r"))*")
_ROMAN_OK = re.compile(r"(?:X{0,2})(?:IX|IV|V?I{0,3})")
_PUA = 0xE000


def _protect(text, mode):
    if mode == "arabic":
        return text, []
    keep = []

    def repl(m):
        tok = m.group(0)
        if mode == "auto" and len(tok) >= 2 and _ROMAN_OK.fullmatch(tok):
            # a Roman numeral right after an Arabic word (الفصل IV) is read in Arabic
            before = text[:m.start()].rstrip()
            if before and _AR.search(before[-1]):
                return tok
        keep.append(tok)
        return chr(_PUA + len(keep) - 1)
    out = _ISLAND.sub(repl, text)
    if mode == "secondary":
        def num(m):
            keep.append(m.group(0))
            return chr(_PUA + len(keep) - 1)
        out = re.sub(r"[0-9\u0660-\u0669]+(?:[.,:/][0-9\u0660-\u0669]+)*", num, out)
    return out, keep


def _unprotect(text, keep):
    if not keep:
        return text
    return re.sub("[\uE000-\uF8FF]", lambda m: keep[ord(m.group(0)) - _PUA] if ord(m.group(0)) - _PUA < len(keep) else "", text)


def _step(fn, text):
    try:
        out = fn(text)
        return out if isinstance(out, str) and out.strip() else text
    except Exception:
        return text


def process(text, diacritize=True, is_cancelled=None):
    """is_cancelled, if given, is polled by the diacritizer between sentences."""
    if not text or not text.strip():
        return text
    from .pbt import dictionary_manager as dm
    from .pbt import pbt_textnorm as pt
    from .arabic import ar_prep
    char_request = not diacritize
    # icon-font characters (Private Use Area) would collide with the placeholders used below
    text = re.sub("[\ue000-\uf8ff]", "", text)
    if not text.strip():
        return text
    text = _fold_digits(text)
    if _INVISIBLE.search(text) or _TATWEEL in text:
        new = _clean_invisible(text)
        if new != text and not new.strip():
            return new
        if new in _INV_NAMES.values():
            return _engine_safe(_step(ar_prep.mark_wasl, new))
        text = new
    out = _step(dm.apply_user_dictionary, text)
    out = _step(dm.apply_default_rules, out)
    # single characters (cursor movement, spelling): name them
    if (char_request or len(out.strip()) == 1) and not re.fullmatch(r"\s*[A-Za-z0-9]\s*", out):
        # Arabic letters, harakat and symbols get spoken names; Latin letters stay for the English voice
        name = _step(pt.get_single_char_name, out) if out.strip() else out
        if name != out and out.strip() == "\u0627" and options.get("lone_alif_tanween"):
            # 2.1: Khaled holds the l of a lone أَلِف so long that it is heard as «اللف»; only «أَلِفٌ» comes out right
            return "\u0623\u064e\u0644\u0650\u0641\u064c"
        if name != out:
            # a name is said on its own, so in its pausal form (شَدَّة, not شَدَّةٌ)
            return _engine_safe(_step(ar_prep.mark_wasl, _step(ar_prep.pausal_ending, _alif_fatha(name))))
    if options.get("read_emojis", True):
        out = _step(dm.replace_emojis, out)
    if not _AR.search(out):
        # numbers on their own (no Latin letters) are read as Arabic words
        # ("secondary voice first" leaves them to the secondary voice, as the setting says)
        if options.get("mixed_priority", "auto") == "secondary":
            return out
        if re.search(r"[0-9\u0660-\u0669]", out) and not re.search(r"[A-Za-z]", out):
            try:
                from .arabic import ar_textnorm
                num = ar_textnorm.normalize(out)
            except Exception:
                num = out
            if not _AR.search(num):
                return out
            out = num  # continue: diacritize the number words like any Arabic text
            diacritize = True
        else:
            return out  # pure Latin/other text: the English voice reads it
    out, keep = _protect(out, options.get("mixed_priority", "auto"))
    try:
        return _engine_punct(_unprotect(_arabic_core(out, diacritize, pt, ar_prep, is_cancelled), keep))
    except Exception:
        return _engine_punct(_unprotect(out, keep))


# The engine only knows Latin ? and ; as sentence ends: with ؟ and ؛ a
# question got a comma's pause and no question intonation.
_PUNCT = str.maketrans({"\u061F": "?", "\u061B": ";", "\u2026": "..."})


# Inputs the engine cannot pronounce, which make it drop the WHOLE sentence, not just the word
# (found by trying every letter and mark pair): alef wasla straight after a letter that has no
# vowel (پٱلجبوب), tatweel next to some letters, and the rare letters U+063B-U+063F.
_RARE = str.maketrans({"\u063B": "\u0643", "\u063C": "\u0643", "\u063D": "\u064A",
                       "\u063E": "\u064A", "\u063F": "\u064A", "\u0640": None})
_BAD_WASL = re.compile("(?<=[\u0621-\u064A\u0671-\u06D3])\u0671")


# ژ and ڨ also fail after an alef and under a shadda: there, use the nearest letters the engine
# always reads (ژ -> ج, ڨ -> گ).
_BAD_ZH = re.compile("(?<=[\u0627\u0671])[\u0698\u06A8]|[\u0698\u06A8](?=\u0651)")


# A wasl alif is silent only when a word before it carries the voice on; at the start of speech or after a pause
# (punctuation, a line break, brackets, quotes) it is spoken with its vowel, so it gets back a plain alif there
# (the engine drops ٱ: "ٱللَّه أَكبر" alone was heard "llah").
_WASL_AFTER_PAUSE = re.compile("(^|[.!?\u061F:\u061B\u060C,;\n\"'\u00AB\u00BB()\\[\\]{}\u2013\u2014\u2026-])(\\s*)\u0671")


# 2.1.1: digits written in other forms (fullwidth ０, superscript ⁰, subscript ₀, mathematical 𝟎, circled ⓪) were not
# read as numbers and reached the engine as they were; the Arabic language has no rules for digits, and a 0 could
# freeze RHVoice (found by Abdulmajeed Almarzoqi in the Apple version). They become ordinary digits first, and any
# digit or number sign still left when the text goes to the engine is spoken as a word, never passed on.
_DIGIT_WORDS = ("صفر", "واحد", "اثنان", "ثلاثة", "أربعة", "خمسة", "ستة", "سبعة", "ثمانية", "تسعة")
_FRACTION_WORDS = {"½": "نصف", "¼": "ربع", "¾": "ثلاثة أرباع", "⅓": "ثلث", "⅔": "ثلثان", "⅛": "ثمن"}


def _fold_digits(text):
    if text.isascii():
        return text
    out = []
    for ch in text:
        if "\u2150" <= ch <= "\u218b" and ch not in _FRACTION_WORDS:
            out.append(unicodedata.normalize("NFKC", ch).replace("\u2044", "/"))   # Ⅻ -> XII, ⅕ -> 1/5
        elif ch in _FRACTION_WORDS and not (out and (out[-1].isdigit() or out[-1] == " ")) and not text.strip() != ch:
            out.append(_FRACTION_WORDS[ch])          # a fraction on its own (3½ is left to the number reader)
        elif ch.isdigit() and not ("0" <= ch <= "9" or "\u0660" <= ch <= "\u0669" or "\u06f0" <= ch <= "\u06f9"):
            d = unicodedata.digit(ch, None)
            out.append(str(d) if d is not None else ch)
        else:
            out.append(ch)
    return "".join(out)


def _numbers_to_words(s):
    def word(m):
        ch = m.group(0)
        if ch in _FRACTION_WORDS:
            return " %s " % _FRACTION_WORDS[ch]
        d = unicodedata.digit(ch, None)
        return " %s " % _DIGIT_WORDS[d] if d is not None else " "
    return re.sub(r"[^\W_]", lambda m: word(m) if unicodedata.numeric(m.group(0), None) is not None else m.group(0), s) \
        if any(unicodedata.numeric(c, None) is not None for c in s) else s


def _engine_safe(s):
    if not s:
        return s
    s = _numbers_to_words(s)
    s = _WASL_AFTER_PAUSE.sub(lambda m: m.group(1) + m.group(2) + "\u0627", s)
    s = _BAD_WASL.sub("\u0627", s.translate(_RARE))
    return _BAD_ZH.sub(lambda m: "\u062C" if m.group(0) == "\u0698" else "\u06AF", s)


def _engine_punct(s):
    return _engine_safe(s).translate(_PUNCT) if s else s


_ABD = re.compile("(?<![\u0621-\u064a])(\u0639\u0628\u062f)(?=\u0627\u0644[\u0621-\u064a]{2})")


# ---------------------------------------------------------------- fixed words (2.1)
# Names, places, brands and dialect words the diacritizers misread (they learnt Modern Standard Arabic), with their
# vowels fixed in arabic/ar_fixed.tsv. A name keeps the diacritizer's case ending; a line marked = is used as written.
_FIXED = None
_WORD_RE = re.compile("[\u0621-\u064A\u0671][\u0621-\u0652\u0670\u0671]*")


def _fixed_table():
    global _FIXED
    if _FIXED is None:
        _FIXED = {}
        try:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arabic", "ar_fixed.tsv")
            for line in open(path, encoding="utf-8"):
                if line.startswith("#") or "\t" not in line:
                    continue
                parts = line.rstrip("\n").split("\t")
                _FIXED[parts[0]] = (parts[1], len(parts) > 2 and parts[2] == "=")
        except Exception:
            _log_error("Fasih: fixed words not loaded")
    return _FIXED


def _fixed_words(text):
    table = _fixed_table()
    if not table:
        return text

    def repl(m):
        tok = m.group(0)
        bare = _MARKS_RE.sub("", tok).replace("\u0671", "\u0627").replace("\u0670", "")
        for cut in (0, 1, 2):
            pre, core = bare[:cut], bare[cut:]
            if cut and (any(c not in "\u0648\u0641\u0628\u0644\u0643" for c in pre) or len(core) < 3):
                break
            hit = table.get(core)
            if not hit:
                continue
            vowelled, exact = hit
            if cut and exact and pre != "\u0648":
                continue         # an exact entry (= in ar_fixed.tsv) never stands for part of a longer word
            # the prefix letters with the diacritizer's own marks
            i, seen = 0, 0
            while seen < cut and i < len(tok):
                if not _MARKS_RE.match(tok[i]):
                    seen += 1
                i += 1
            while i < len(tok) and _MARKS_RE.match(tok[i]):
                i += 1
            head = tok[:i]
            if exact:
                return head + vowelled
            ending = re.search("[\u064B-\u0652]*$", tok).group(0)
            return head + re.sub("[\u064B-\u0652]+$", "", vowelled) + ending
        return tok
    return _WORD_RE.sub(repl, text)


# ---------------------------------------------------------------- pauses in long sentences (2.1)
# A long stretch without punctuation was read in one breath. A short pause is put where a reader takes one:
# before a word that opens a clause (لكن، حيث، لأن، عندما، ثم...; not before الذي, which binds to its noun), or a clause opened by و (وقال، وفي، وكان...),
# once the stretch is long, and never in the last two words.
_BREAK_WORDS = set("لكن لكنّ ولكن ولكنّ لكنه لكنها لكنهم ولكنه ولكنها بل ثم حيث لأن لان لأنه لأنها كما حتى إذ إذا "
                   "عندما بينما حينما أما إلا كي لكي مما بعدما كلما وذلك فإن وإن وإذا ولكن وبينما وحيث وعندما إنما وهو وهي وهم "
                   "فهو فهي فهم وقد فقد ولذلك لذلك لذا ولذا وأما".split())
_WAW_CLAUSE = set("قال كان كانت أكد أضاف أشار أوضح يقول تقول يعتبر تعتبر في من على إن أن قد لم لا ما يمكن تم سيتم بعد قبل خلال "
                  "منذ هذا هذه ذلك تلك يجب".split())
_BREAK_EVERY = 8


_PAUSES = None


def _pause_model():
    """2.1: a small learned model of where a writer puts a comma or a full stop (logistic regression on the words
    around each gap, trained with tools/train_pauses.py on asas-ai/arabic_punctuation, CC BY 4.0, and the
    punctuated Arabic MSA 25K transcripts). At its threshold, 87% of the pauses it adds fall where the text's own
    punctuation was, against 62% for the hand rules, and it finds twice as many."""
    global _PAUSES
    if _PAUSES is None:
        try:
            import json
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arabic", "ar_pauses.json")
            with open(path, encoding="utf-8") as f:
                m = json.load(f)
            _PAUSES = (m["bias"], m["w"])
        except Exception:
            _PAUSES = False
    return _PAUSES


def _pause_norm(w):
    w = re.sub("[\u064b-\u0652\u0670\u0640]", "", w)
    w = re.sub("[\u0625\u0623\u0622\u0671]", "\u0627", w)
    return re.sub(r"[^\u0621-\u064a0-9]", "", w)


_PAUSE_THRESHOLD, _PAUSE_MIN_WORDS, _MAX_RUN = 0.7, 3, 14


def _phrase_breaks(text):
    model = _pause_model()
    tokens = re.split(r"(\s+)", text)
    idx = [k for k, t in enumerate(tokens) if t.strip()]
    if not model:
        return _phrase_breaks_rules(text)
    import math
    bias, W = model
    words = [_pause_norm(tokens[k]) or "_" for k in idx]
    since = 0
    zs = {}
    for i in range(len(idx) - 1):
        tok = tokens[idx[i]]
        if re.search(r"[\u060c,.;:!?\u061f\u061b]$", tok):
            since = 0
            continue
        w, n = words[i], words[i + 1]
        p = words[i - 1] if i > 0 else "<s>"
        n2 = words[i + 2] if i + 2 < len(words) else "</s>"
        feats = ("w=" + w, "n=" + n, "p=" + p, "wn=" + w + "|" + n, "ws=" + w[-2:], "np=" + n[:2], "np1=" + n[:1],
                 "n2p=" + n2[:2], "s=%d" % min(since, 15), "r=%d" % min(len(words) - 1 - i, 6), "nlen=%d" % min(len(n), 8))
        z = bias + sum(W.get(f, 0.0) for f in feats)
        zs[i] = z
        if z > math.log(_PAUSE_THRESHOLD / (1 - _PAUSE_THRESHOLD)) and since >= _PAUSE_MIN_WORDS and len(words) - 1 - i >= 2:
            tokens[idx[i]] = tok + "\u060c"
            since = 0
        else:
            since += 1
    # 2.1: a stretch still longer than _MAX_RUN words (a list of nouns joined by و, where a writer puts no comma) got
    # no breath at all and its end was rushed: a pause goes at the gap the model finds likeliest, not in its first or
    # last three words, until no stretch is that long
    def run_ends(i):
        return re.search(r"[\u060c,.;:!?\u061f\u061b]$", tokens[idx[i]]) is not None
    changed = options.get("long_run_breaks", False)    # only for the bilingual voices (set by the driver)
    while changed:
        changed = False
        start = 0
        for end in range(len(idx)):
            if end == len(idx) - 1 or run_ends(end):
                if end - start + 1 > _MAX_RUN:
                    cands = [i for i in range(start + 3, end - 2) if i in zs]
                    if cands:
                        best = max(cands, key=lambda i: zs[i])
                        tokens[idx[best]] += "\u060c"
                        changed = True
                        break
                start = end + 1
    return "".join(tokens)


def _phrase_breaks_rules(text):
    tokens = re.split(r"(\s+)", text)
    since, words_left = 0, sum(1 for t in tokens if t.strip())
    out = []
    for t in tokens:
        if not t.strip():
            out.append(t); continue
        bare = _MARKS_RE.sub("", t).replace("\u0671", "\u0627")
        words_left -= 1
        opens = bare in _BREAK_WORDS or (bare[:1] == "\u0648" and bare[1:] in _WAW_CLAUSE)
        if opens and since >= _BREAK_EVERY and words_left >= 2 and out:
            k = len(out) - 1
            while k >= 0 and not out[k].strip():
                k -= 1
            if k >= 0 and not re.search(r"[\u060c,.;:!?\u061f\u061b\-]$", out[k]):
                out[k] = out[k] + "\u060c"
                since = 0
        since = 0 if re.search(r"[\u060c,.;:!?\u061f\u061b]$", t) else since + 1
        out.append(t)
    return "".join(out)


# ---------------------------------------------------------------- Qur'an (Uthmani script)
# 2.1: the Mushaf's own marks, which the voices do not know, are turned into ordinary spelling:
# the dagger alif is a long a (ذَٰلِكَ, مَٰلِكِ: maaliki, not maliki), the small waw and ya after a pronoun are long
# vowels (إِنَّهُۥ, بِهِۦ), the Mushaf's sukun, tanween and madda forms become the usual marks, a letter marked as never
# pronounced is left out (أُو۟لَٰٓئِكَ), and the pause signs are pauses where stopping is required or preferred.
_UTH_CHARS = re.compile("[\u0653\u0654\u0670\u06D6-\u06ED\u08F0-\u08F2\u0656\u0657\u065E]")
_UTH_MAP = str.maketrans({"\u06E1": "\u0652", "\u0657": "\u064B", "\u065E": "\u064C", "\u0656": "\u064D",
                          "\u08F0": "\u064B", "\u08F1": "\u064C", "\u08F2": "\u064D", "\u06E2": "", "\u06ED": "",
                          "\u06E3": "", "\u06E8": "", "\u06EA": "", "\u06EB": "", "\u06EC": "", "\u06DC": "",
                          "\u06D9": "", "\u06D6": "", "\u06DB": "", "\u06E0": "", "\u06E4": ""})


def _uthmani(text):
    if not _UTH_CHARS.search(text):
        return text
    t = re.sub("[\u06D7\u06DA\u06D8]", "\u060c", text)                  # قلى، ج، م: a pause
    t = re.sub("([\u064E\u064F\u0650])\u06E2", lambda m: {"\u064E": "\u064B", "\u064F": "\u064C", "\u0650": "\u064D"}[m.group(1)], t)  # تَوَّابَۢا: tanween
    t = re.sub("[\u0621-\u064A]\u06DF", "", t)                           # a letter never pronounced
    t = t.replace("\u06DF", "")
    t = re.sub("\u0648\u0670", "\u0627", t)                               # ٱلصَّلَوٰة -> ٱلصَّلَاة
    t = re.sub("\u0649\u0670", "\u0649", t)                               # عَلَىٰ: already long
    t = re.sub("\u064E?\u0670", "\u064E\u0627", t)                        # ذَٰلِكَ -> ذَالِكَ
    t = re.sub("(?<=\u064F)\u06E5|\u06E5", "\u0648", t)                   # إِنَّهُۥ -> إِنَّهُو
    t = re.sub("\u06E6|\u06E7", "\u064A", t)                              # بِهِۦ -> بِهِي
    t = t.translate(_UTH_MAP)
    # hamza written above a seat (ٱلۡـَٔاخِرَة, سُـِٔلَ): on a tatweel it is a bare hamza, on a letter the usual form
    t = re.sub("\u0640([\u064B-\u0652]*)\u0654", "\u0621\\1", t)
    t = re.sub("([\u0627\u0648\u064A\u0649])([\u064B-\u0652]*)\u0654", lambda m: {"\u0627": "\u0623", "\u0648": "\u0624",
               "\u064A": "\u0626", "\u0649": "\u0626"}[m.group(1)] + m.group(2), t)
    t = re.sub("\u0627([\u064B-\u0652]*)\u0653", "\u0622\\1", t)      # ٱلسَّمَآءِ: alif with madda
    t = t.replace("\u0653", "").replace("\u0654", "\u0621")
    t = re.sub("\u060c\\s*\u060c", "\u060c", t)
    return t


def _arabic_core(out, diacritize, pt, ar_prep, is_cancelled=None):
    out = _step(_uthmani, out)
    out = _step(pt.normalize_presentation_forms, out)
    out = _ABD.sub("\\1 ", out)        # names written joined: عبدالله -> عبد الله
    try:
        from .arabic import ar_textnorm
        out = _step(ar_textnorm.normalize, out)
    except Exception:
        pass
    if pt.is_pre_diacritized_spelling(out):
        return _step(ar_prep.mark_wasl, _alif_marks(_alif_fatha(out)))
    out = _step(_tanween_pre, out)
    # 2.1: a fully vowelled text (the Qur'an, poetry, hadith, school books) keeps the case endings its author wrote
    letters = len(re.findall("[\u0621-\u064A]", out))
    vowelled = letters > 3 and len(_MARKS_RE.findall(out)) >= 0.6 * letters
    if diacritize and _boot():
        try:
            from .arabic import ar_tashkeel
            bare, had = _strip_lone_tanween(out)
            with _lock:
                d = ar_tashkeel.diacritize_strict(bare, backend=ar_tashkeel.get_backend(), is_cancelled=is_cancelled)
            if d and d.strip():
                out = _restore_tanween(d, had)
        except Exception:
            pass
        out = _step(pt.dedupe_tanween, out)
        out = _step(pt.fix_bare_hamza_vowel, out)
        out = _step(pt.swap_tanween_fatha_alif, out)
    out = _step(_tanween_post, out)
    if diacritize and not vowelled:
        out = _step(_fixed_words, out)
        out = _step(_phrase_breaks, out)
    if not options.get("full_case", False) and not vowelled:
        out = _step(ar_prep.light_case, out)     # everyday reading: no case endings mid-phrase
    if options.get("pausal_ending", True):
        out = _step(ar_prep.pausal_ending, out)  # our own waqf (PBT's dropped teh marbuta)
        out = _step(_tanween_post, out)
    return _step(ar_prep.mark_wasl, out)


# ---------------------------------------------------------------- Latin text without a secondary voice
# Only used when no non-Arabic RHVoice voice is installed at all: the Arabic voice then reads Latin
# text in a rough Arabic transliteration (fully vowelled, so it is spoken, not left silent or garbled).
_FATHA, _KASRA, _DAMMA, _SUKUN = "َ", "ِ", "ُ", "ْ"
_LAT_DI = {"sh": "ش", "ch": "تش", "th": "ث", "ph": "ف", "gh": "غ", "kh": "خ", "ck": "ك", "qu": "كو", "wh": "و"}
_LAT_C = {"b": "ب", "c": "ك", "d": "د", "f": "ف", "g": "گ", "h": "ه", "j": "ج", "k": "ك", "l": "ل", "m": "م",
          "n": "ن", "p": "پ", "q": "ك", "r": "ر", "s": "س", "t": "ت", "v": "ڤ", "w": "و", "x": "كْس", "z": "ز"}
# vowel letter -> (harakah on the consonant before, long-vowel letter or "")
_LAT_V = {"a": (_FATHA, "ا"), "e": (_KASRA, "ي"), "i": (_KASRA, "ي"), "o": (_DAMMA, "و"), "u": (_DAMMA, "و"),
          "y": (_KASRA, "ي"), "à": (_FATHA, "ا"), "é": (_KASRA, "ي"), "è": (_KASRA, "ي"), "ê": (_KASRA, "ي")}
_LAT_START = {_FATHA: "أَ", _KASRA: "إِ", _DAMMA: "أُ"}
LATIN_NAMES = {"a": "إِيه", "b": "بِي", "c": "سِي", "d": "دِي", "e": "إِي", "f": "إِف", "g": "جِي", "h": "إِتْش",
               "i": "آي", "j": "جِيه", "k": "كِيه", "l": "إِل", "m": "إِم", "n": "إِن", "o": "أُو", "p": "پِي",
               "q": "كْيُو", "r": "آر", "s": "إِس", "t": "تِي", "u": "يُو", "v": "ڤِي", "w": "دَبْلْيُو", "x": "إِكْس",
               "y": "وَاي", "z": "زِد"}


def _latin_word(w):
    if w.isupper() and 1 < len(w) <= 5:      # an acronym (NVDA, OK, PDF): letter by letter
        return " ".join(LATIN_NAMES.get(c, "") for c in w.lower())
    w = re.sub(r"(.)\1+", r"\1", w.lower())
    if len(w) > 3 and w.endswith("e") and w[-2] not in "aeiouy":
        w = w[:-1]                            # silent final e (file, make)
    if len(w) == 1 and w in LATIN_NAMES:
        return LATIN_NAMES[w]
    out, i = [], 0
    while i < len(w):
        two = w[i:i + 2]
        if two in _LAT_DI:
            cons, i = _LAT_DI[two], i + 2
        elif w[i] in _LAT_C:
            cons, i = _LAT_C[w[i]], i + 1
            if cons == "ك" and w[i - 1] == "c" and i < len(w) and w[i] in "eiy":
                cons = "س"
        elif w[i] in _LAT_V:
            h, long_ = _LAT_V[w[i]]; i += 1
            while i < len(w) and w[i] in _LAT_V:
                i += 1                        # a vowel group is one vowel
            out.append(_LAT_START[h] + (long_ if long_ != "ا" else "ا") if not out else long_)
            continue
        else:
            i += 1; continue
        # the consonant takes the vowel that follows it, or a sukun
        if i < len(w) and w[i] in _LAT_V:
            h, long_ = _LAT_V[w[i]]; i += 1
            while i < len(w) and w[i] in _LAT_V:
                i += 1
            last = i >= len(w)
            out.append(cons + h + (long_ if (last or len(w) <= 3) else ""))
        else:
            out.append(cons + _SUKUN)
    return "".join(out)


def latin_to_arabic(text):
    return re.sub(r"[A-Za-zÀ-ÿ]+", lambda m: _latin_word(m.group(0)), text)


def set_diacritizer(name):
    """Switch the diacritizer; falls back to Rawi if the other one cannot load."""
    options["diacritizer"] = name
    if _ready:
        try:
            from .arabic import ar_tashkeel
            if name != "rawi" and not ar_tashkeel._get(name):
                raise RuntimeError(name)
            ar_tashkeel.set_backend(name)
        except Exception:
            _log_error("Fasih: diacritizer %s unavailable, using Rawi" % name)
            options["diacritizer"] = "rawi"
            try:
                ar_tashkeel.set_backend("rawi")
            except Exception:
                pass
