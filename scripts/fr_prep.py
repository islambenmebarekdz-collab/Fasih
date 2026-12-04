"""French text front end for the Fasih French voice (training and the NVDA add-on).

RHVoice reads one word at a time, so the liaison (les‿amis, c'est‿un, mon‿ami) is written
here: the consonant heard at the start of the next word is put before it as ‿z, ‿t, ‿n, ‿r
or ‿p, which the French g2p reads as that sound. Common abbreviations are expanded.
Author: Riad Assoum project (written with Claude). License: GPL-3.0 like Fasih."""
import re

LIAISON = "‿"
VOWEL_START = set("aàâæeéèêëiîïoôöuùûüyœ")
# words starting with an aspirated h (no liaison, no elision) and others that refuse liaison
NO_LIAISON_NEXT = {
    "haricot", "haricots", "héros", "hache", "haches", "haine", "hasard", "haut", "haute", "hauts", "hautes",
    "honte", "hors", "huit", "huitième", "hibou", "hiboux", "hall", "halte", "hamac", "hameau", "hanche",
    "handicap", "hangar", "hareng", "harpe", "hausse", "hérisson", "hêtre", "hockey", "homard", "hongrois",
    "hollande", "hublot", "huer", "hurler", "hutte", "onze", "onzième", "oui", "ouistiti", "yaourt", "yoga",
    "yacht", "et", "ou", "où",
}
# word -> liaison consonant (the common, obligatory or near-obligatory ones)
LINK = {}
for w in ("les des ces mes tes ses nos vos leurs aux quels quelles plusieurs certains certaines "
          "nous vous ils elles deux trois six dix dans chez sans sous très plus moins gros mauvais "
          "quelques autres mêmes").split():
    LINK[w] = "z"
for w in "un aucun mon ton son on en bien rien bon".split():
    LINK[w] = "n"
for w in "est sont petit grand tout quand dont vingt cent font vont doit peut fait étaient était".split():
    LINK[w] = "t"
LINK.update({"premier": "r", "dernier": "r", "trop": "p", "beaucoup": "p"})

# plural adjectives and determiners before a noun, and a few more linking words
for w in ("petits petites grands grandes bons bonnes beaux belles nouveaux nouvelles vieux vieilles anciens "
          "anciennes premiers premières derniers dernières différents différentes divers diverses tels telles "
          "aucuns mes vos nos ses tes ces leurs aux quels quelles lesquels lesquelles desquels auxquels "
          "assez jamais toujours après depuis").split():
    LINK.setdefault(w, "z")
for w in "comment fort vont avaient seront serait sont ont".split():
    LINK.setdefault(w, "t")
LINK["ont"] = "t"

ABBR = [(r"\bM\.\s", "Monsieur "), (r"\bMM\.\s", "Messieurs "), (r"\bMme\b\.?", "Madame"),
        (r"\bMlle\b\.?", "Mademoiselle"), (r"\bDr\b\.?", "Docteur"), (r"\bSt\b\.?", "Saint"),
        (r"\betc\.", "et cetera"), (r"\bp\.\s?ex\.", "par exemple"), (r"\bn°\s?", "numéro "),
        (r"(\d)\s?%", r"\1 pour cent"), (r"(\d)\s?€", r"\1 euros"), (r"(\d)\s?\$", r"\1 dollars")]
_L = "A-Za-zÀ-ÖØ-öø-ÿŒœ"
_TOKEN = re.compile("‿?[" + _L + "]+(?:'[" + _L + "]+)*'?|[^\\s" + _L + "‿]+|\\s+")

# ------------------------------------------------------------------ numbers
_U = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze",
      "treize", "quatorze", "quinze", "seize"]
_T = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}
# feminine nouns often counted: "vingt et une heures", "une fois"
FEM = set("heure heures fois minute minutes seconde secondes semaine semaines année années personne personnes "
          "page pages fille filles femme femmes voix chose choses journée journées place places".split())


def _b100(n):
    if n <= 16: return _U[n]
    if n < 20: return "dix-" + _U[n - 10]
    t, u = divmod(n, 10)
    if t in _T: return _T[t] + ("" if u == 0 else (" et un" if u == 1 else "-" + _U[u]))
    if t == 7: return "soixante" + (" et onze" if u == 1 else "-" + _b100(10 + u))
    if t == 8: return "quatre-vingt" + ("s" if u == 0 else "-" + _U[u])
    return "quatre-vingt-" + _b100(10 + u)


def _b1000(n, plural=True):
    h, r = divmod(n, 100)
    out = []
    if h: out.append("cent" if h == 1 else _U[h] + " cent" + ("s" if r == 0 and plural else ""))
    if r or not h: out.append(_b100(r))
    t = " ".join(out)
    return t[:-1] if (not plural and t.endswith("vingts")) else t


def number_words(n):
    if n == 0: return "zéro"
    parts = []
    for div, one, many in ((10 ** 9, "un milliard", "milliards"), (10 ** 6, "un million", "millions"), (1000, "mille", "mille")):
        q, n = divmod(n, div)
        if q: parts.append(one if q == 1 else _b1000(q, False) + " " + many)
    if n: parts.append(_b1000(n))
    return " ".join(parts)


def _ordinal(n):
    if n == 1: return "premier"
    w = number_words(n)
    if w.endswith("cinq"): return w + "uième"
    if w.endswith("neuf"): return w[:-1] + "vième"
    if w.endswith("e"): w = w[:-1]
    if w.endswith("vingts") or w.endswith("cents"): w = w[:-1]
    if w.endswith(" et un") or w == "un": return w[:-2] + "unième"
    return w + "ième"


def _digits(s):
    return " ".join(_U[int(c)] for c in s)


def _decimal(whole, frac):
    """3,05 -> trois virgule zéro cinq: the zeros after the comma are read; a long fraction digit by digit."""
    w = number_words(int(whole)) if len(whole) <= 12 else _digits(whole)
    zeros = len(frac) - len(frac.lstrip("0"))
    rest = frac[zeros:]
    parts = ["zéro"] * zeros
    if rest:
        parts.append(number_words(int(rest)) if len(rest) <= 3 else _digits(rest))
    return w + " virgule " + " ".join(parts)


def _numbers(text):
    text = re.sub(r"\b(\d{1,2})\s?h\s?(\d{2})\b", lambda m: f"{m.group(1)} heures {m.group(2)}", text)
    text = re.sub(r"\b1(er|re|ère)\b", lambda m: "premier" if m.group(1) == "er" else "première", text)
    text = re.sub(r"\b(\d{1,12})(e|ème|eme)\b", lambda m: _ordinal(int(m.group(1))), text)
    text = re.sub(r"\b(\d+),(\d+)\b", lambda m: _decimal(m.group(1), m.group(2)), text)

    def card(m):
        n = m.group(1)
        if len(n) > 12: return _digits(n)
        w = number_words(int(n))
        nxt = text[m.end():].lstrip().split(" ")[0].lower().strip(".,;:!?") if m.end() < len(text) else ""
        if nxt in FEM and (w == "un" or w.endswith((" un", "-un"))):
            w += "e"
        return w
    return re.sub(r"\b(\d+)\b", card, text)

# ------------------------------------------------------------------ letters, acronyms, symbols
# The French RHVoice language has no names for letters in character mode (it says « caractère soixante-cinq »),
# so letters are named here and spoken as words.
LETTERS = {"a": "a", "b": "bé", "c": "cé", "d": "dé", "e": "eu", "f": "effe", "g": "gé", "h": "ache", "i": "i",
           "j": "ji", "k": "ka", "l": "elle", "m": "emme", "n": "enne", "o": "o", "p": "pé", "q": "ku", "r": "erre",
           "s": "esse", "t": "té", "u": "u", "v": "vé", "w": "double vé", "x": "ixe", "y": "i grec", "z": "zède",
           "é": "e accent aigu", "è": "e accent grave", "ê": "e accent circonflexe", "ë": "e tréma",
           "à": "a accent grave", "â": "a accent circonflexe", "î": "i accent circonflexe", "ï": "i tréma",
           "ô": "o accent circonflexe", "ù": "u accent grave", "û": "u accent circonflexe", "ü": "u tréma",
           "ÿ": "i grec tréma", "ç": "cé cédille", "œ": "o e collés", "æ": "a e collés"}
# acronyms said as words, not spelled
WORD_ACRONYMS = {"UNESCO", "OTAN", "ONU", "SIDA", "OVNI", "CAF", "SMIC", "ZUP", "COVID", "NASA", "LASER", "RADAR"}


def letter_name(ch):
    """one character -> its French name, or None (digits and symbols are left to the engine)"""
    return LETTERS.get(ch.lower())


def spell(word):
    return " ".join(LETTERS.get(c.lower(), c) for c in word)


ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def _roman(s):
    total, prev = 0, 0
    for c in reversed(s):
        v = ROMAN[c]
        total = total - v if v < prev else total + v
        prev = max(prev, v)
    return total


SYM = {".": "point", "/": "barre oblique", "\\": "barre oblique inversée", "-": "tiret", "_": "tiret bas",
       ":": "deux-points", "?": "point d'interrogation", "=": "égal", "&": "et", "#": "dièse", "@": "arobase",
       "~": "tilde", "%": "pour cent", "+": "plus"}
UNITS = {"km": "kilomètres", "kg": "kilos", "g": "grammes", "mg": "milligrammes", "cm": "centimètres",
         "mm": "millimètres", "m": "mètres", "km/h": "kilomètres heure", "l": "litres", "ml": "millilitres",
         "ko": "kilo-octets", "mo": "méga-octets", "go": "giga-octets", "to": "téra-octets", "°c": "degrés",
         "°": "degrés", "ghz": "gigahertz", "mhz": "mégahertz", "hz": "hertz", "ms": "millisecondes"}
KEYS = {"ctrl": "Contrôle", "alt": "Alt", "maj": "Majuscule", "shift": "Majuscule", "suppr": "Supprimer",
        "del": "Supprimer", "échap": "Échap", "esc": "Échap", "entrée": "Entrée", "enter": "Entrée", "tab": "Tab",
        "inser": "Insérer", "win": "Windows", "nvda": "N V D A"}


def _address(s):
    out = []
    m = re.match(r"(https?|ftp)://", s, re.I)
    if m:
        out.append(spell(m.group(1)) + " deux-points barre oblique barre oblique")
        s = s[m.end():]
    for piece in re.split(r"([./\\\-_:?=&#~%+@])", s):
        if not piece: continue
        if piece in SYM: out.append(SYM[piece])
        elif piece.lower() == "www": out.append("trois double vé")
        elif len(piece) <= 3 and piece.isalpha() and not re.search("[aeiouyéèê]", piece.lower()): out.append(spell(piece))
        else: out.append(piece)
    return " ".join(out)


# hyphenated or spaced spellings of words the French lexicon knows in one piece (2.1: the loanwords themselves,
# Windows, Google, YouTube..., are in the lexicon with their French pronunciation)
LOANWORDS = {"week-end": "weekend", "week-ends": "weekends", "e-mail": "email", "e-mails": "emails", "Wi-Fi": "wifi",
             "wi-fi": "wifi", "Wifi": "wifi", "WiFi": "wifi"}


def _symbols(text):
    text = re.sub(r"(?<![\w-])(" + "|".join(map(re.escape, sorted(LOANWORDS, key=len, reverse=True))) + r")(?![\w-])", lambda m: LOANWORDS[m.group(1)], text)
    text = re.sub(r"(?:(?:https?|ftp)://|www\.)[^\s<>\"]+[^\s<>\".,;:!?)]", lambda m: _address(m.group(0)), text, flags=re.I)
    text = re.sub(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b", lambda m: _address(m.group(0)), text)
    text = re.sub(r"\b(?:[A-Za-zé]+\d*\s*\+\s*)+[A-Za-z0-9]+\b", lambda m: " ".join(
        KEYS.get(p.lower(), p) for p in re.split(r"\s*\+\s*", m.group(0))), text)
    # siècles and rois : XXIe siècle, Louis XIV, chapitre III
    text = re.sub(r"\b([IVXLC]{2,6}|[IVX])(e|ème)\b", lambda m: _ordinal(_roman(m.group(1))), text)
    text = re.sub(r"\b(Louis|Henri|Charles|François|Napoléon|Philippe|Jean|Pie|Benoît|Léon|Grégoire|Paul|Jean-Paul|Elizabeth|Élisabeth)\s+(I)\b",
                  lambda m: m.group(1) + " premier", text)
    text = re.sub(r"\b([A-ZÉ][a-zéèêëàâîïôûç-]+)\s+([IVXLC]{2,6}|[VX])\b", lambda m: m.group(1) + " " + number_words(_roman(m.group(2))), text)
    def unit(m):
        u = UNITS[m.group(2).lower()]
        if m.group(1) in ("1", "un"): u = u[:-1] if u.endswith("s") else u
        return m.group(1) + " " + u
    text = re.sub(r"(\d)\s?(km/h|°C|°|" + "|".join(sorted((k for k in UNITS if k[0].isalpha() and "/" not in k), key=len, reverse=True)) + r")(?![\w/])",
                  unit, text, flags=re.I)
    # dates : 04/12/2026 -> 4 décembre 2026
    mois = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
    def date(m):
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        if not (1 <= mo <= 12 and 1 <= d <= 31): return m.group(0)
        return ("1er" if d == 1 else str(d)) + " " + mois[mo - 1] + " " + y
    text = re.sub(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", date, text)
    text = re.sub(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", lambda m: date(type("M", (), {"group": lambda self, i: [m.group(0), m.group(3), m.group(2), m.group(1)][i]})()), text)
    # sigles : PDF, SNCF, USB épelés avec les noms des lettres
    text = re.sub(r"\b[A-Z]{2,5}\b", lambda m: m.group(0) if m.group(0) in WORD_ACRONYMS or m.group(0) in ("XXI",) else spell(m.group(0)), text)
    text = re.sub(r"(?<=\w)\s*&\s*(?=\w)", " et ", text)
    return text


def _no_liaison(word):
    """Aspirated h and other words refusing liaison, plural and feminine forms included
    (handicaps, hautes, hiboux)."""
    w = word.split("'")[0]
    if w in NO_LIAISON_NEXT:
        return True
    for cut in ("s", "x", "es", "e"):
        if w.endswith(cut) and w[:-len(cut)] in NO_LIAISON_NEXT:
            return True
    return False


def _tail(word):
    # c'est -> est, qu'ils -> ils ; a liaison prefix already written is ignored
    if word.startswith(LIAISON): word = word[2:]
    return word.lower().split("'")[-1]


_PRON = {"il", "ils", "elle", "elles", "on", "en", "y", "je", "nous", "vous"}


# ------------------------------------------------------------------ homographs
# Words spelled alike, read differently: « les poules du couvent couvent », « ils président le comité », « nous
# portions », « six livres » / « j'en ai six », « ils sont tous là », « à l'est », « en plus ». The words around
# decide, and the word is replaced by a key of the French lexicon with the right reading (tools/lexicons/fr_extra.tsv
# and build_fr_lexicon.py): présidentvb (the verb, ent silent), portionsvb (t, not s), sixc (si), touspron (tous with
# its s), plusfin (plus with its s), estpoint (the east).
ENT_VERBS = set("""président content différent excellent précédent violent parent couvent résident ferment influent excédent
 émergent affluent divergent convergent adhérent référent confluent négligent expédient somnolent""".split())
TIONS_VERBS = set("""relations actions formations stations options notions directions éditions infections promotions portions
 exécutions auditions inventions injections affections objections contractions rations interceptions potions sécrétions exemptions
 assertions adoptions acceptions prospections translations détections désertions mentions intentions exceptions""".split())
SUBJ_PL = {"ils", "elles", "qui", "ne", "n'", "se", "s'", "y"}
OBJ_PRON = {"le", "la", "les", "l'", "leur", "lui", "me", "m'", "te", "t'", "nous", "vous", "en"}
DETERMINERS = set("le la les l' un une des du de d' ce cet cette ces mon ton son ma ta sa mes tes ses notre votre nos vos leur leurs "
                  "quelques plusieurs chaque aucun aucune".split())
NUM_SILENT = {"six": "sixc", "dix": "dixc", "huit": "huitc"}
_CONS = set("bcdfgjklmnpqrstvwxzç")


def _homographs(toks):
    words = []                                  # (token index, lowercase word) or (None, None) at a boundary
    for k, t in enumerate(toks):
        if t[:1].isalpha() or t.startswith(LIAISON):
            words.append((k, t.lower()))
        elif not t.isspace() and any(c in t for c in ".!?;:,()«»\"–—"):
            words.append((None, None))
    for i, (k, w) in enumerate(words):
        if k is None:
            continue
        p1 = words[i - 1][1] if i > 0 else None
        p2 = words[i - 2][1] if i > 1 else None
        n1 = words[i + 1][1] if i + 1 < len(words) else None
        tail = w.split("'")[-1]
        if tail in ENT_VERBS:
            subj = p1 in SUBJ_PL or (p1 or "").endswith(("'ils", "'elles")) or p1 == tail or \
                ((p1 or "")[-1:] in ("s", "x") and p1 not in DETERMINERS and p2 in DETERMINERS) or \
                (p1 in OBJ_PRON and (p2 in SUBJ_PL or (p2 or "").endswith(("'ils", "'elles"))))
            if subj and p1 not in DETERMINERS - OBJ_PRON:
                toks[k] = toks[k] + "vb"
        elif tail in TIONS_VERBS and p1 in ("nous", "‿znous"):
            toks[k] = toks[k] + "vb"
        elif tail in NUM_SILENT and n1 and n1[:1] in _CONS and n1 not in ("cents", "mille", "millions", "milliards") \
                and not n1.startswith(LIAISON) and k + 2 < len(toks) and toks[k + 1] == " ":
            toks[k] = NUM_SILENT[tail]          # six livres (si), dix jours (di), huit personnes (ɥi)
        elif tail == "tous":
            if n1 is None or n1 in ("les", "ces", "mes", "tes", "ses", "nos", "vos", "leurs", "deux", "trois", "ceux", "celles", "ceux-ci"):
                pron = n1 is None and p1 is not None and p1 not in ("de", "pour", "après", "à")  # « ils sont tous. » « merci à tous » (tus)
                pron = pron or (n1 is None and p1 in ("à", "pour", "de", "après", "nous", "vous", "eux"))
            else:
                pron = p1 in ("sont", "étaient", "seront", "ont", "avons", "avez", "sommes", "êtes", "nous", "vous", "eux", "ils",
                              "elles", "proviennent", "viennent", "vont", "venus", "partis", "arrivés", "presque", "à", "pour", "de")
            if pron:
                toks[k] = "touspron"
        elif tail == "plus":
            neg = any(x in ("ne", "n'", "non", "ni") or (x or "").startswith(("n'",)) for _, x in words[max(0, i - 4):i])
            if (n1 is None and not neg) or (p1 == "en" and not neg) or (p1 is None and n1 is None) or (p1 is None and toks[k][:1].isupper() is False and n1 is None):
                toks[k] = "plusfin"
            elif (p1 == "de" and n1 is None) or (p1 in (None,) and w == "plus" and n1 in ("de",) and False):
                toks[k] = "plusfin"
        elif w in ("l'est", "l'est-ce") and p1 in ("à", "de", "vers", "dans", "par", "depuis", "nord", "sud"):
            toks[k] = "l'estpoint"
        elif w == "est" and p1 in ("nord", "sud"):
            toks[k] = "estpoint"
    return toks


def prepare(text):
    text = text.replace("’", "'").replace("ʼ", "'")
    for pat, rep in ABBR:
        text = re.sub(pat, rep, text)
    # numbers with a thousands space or dot (1 000, 1.000) are joined, then read in words
    text = re.sub(r"(?<=\d)[   .](?=\d{3}\b)", "", text)
    text = _symbols(text)
    text = _numbers(text)
    toks = _homographs(_TOKEN.findall(text))
    for i, t in enumerate(toks):
        if not (t[:1].isalpha() or t.startswith(LIAISON)) or i + 2 >= len(toks):
            continue
        sep, nxt = toks[i + 1], toks[i + 2]
        hyphen = sep == "-"
        if not ((sep.isspace() and "\n" not in sep) or hyphen) or not nxt[:1].isalpha():
            continue
        w, low = _tail(t), nxt.lower()
        c = LINK.get(w)
        if hyphen:
            # inversion: dit-il, vont-ils, a-t-elle (already written), allons-y, prends-en
            if low in _PRON and low not in ("je", "nous", "vous"):
                c = "t" if w[-1:] in "td" else ("z" if w[-1:] in "sxz" else None)
            elif w == "vingt" and low == "et":
                c = "t"
            elif low.startswith(("et", "un", "huit", "onze")) and w in ("vingt", "trente", "quarante", "cinquante", "soixante"):
                c = None
            elif w not in ("deux", "trois", "six", "dix", "vingt", "cent") or _no_liaison(low):
                c = None
        if w == "vingt" and low == "et":
            c = "t"
        if w == "neuf" and low in ("heures", "ans", "hommes"):
            toks[i] = t[:-1] + "ve"          # neuf‿heures: the f itself becomes v (read as neuve)
            continue
        if not c or (_no_liaison(low) and not (w == "vingt" and low == "et")):
            continue
        if low[0] in VOWEL_START or (low[0] == "h" and len(low) > 1):
            toks[i + 2] = LIAISON + c + nxt
    return "".join(toks)


if __name__ == "__main__":
    import sys
    for line in sys.stdin:
        print(prepare(line.rstrip("\n")))
