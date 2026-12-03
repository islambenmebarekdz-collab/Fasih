# Bilingual voices: Arabic and English from one speaker

Usually a TTS reading «الحاسوب في الEnglish يعني Computer» stops the Arabic voice, hands the English word to an English voice, then hands back. A Fasih bilingual voice is a single voice whose language holds both phone sets, so it reads the whole sentence in one breath.

## How it works

- **One language, two phone sets** (`lang/build_bilingual.sh`, `lang/gen_bilingual.py`): the language ArabicEnglish is Fasih's Arabic language plus the English phones. English phones are written with the prefix `e`: `eaa`, `eih`, `et`. Both sets share the same features (vowel height, place and manner of articulation, voicing), plus a `lang` feature, so the models can learn what the two languages have in common.
- **Reading words** (`engine/rhvoice-bilingual.patch`): when a data-only language has an `en/` folder (`cmulex.fst`, `cmulex.lts`, `lseq.fst`), the engine reads words in Latin letters with that English dictionary and its letter-to-sound rules. Arabic words go through Fasih's Arabic rules as before. The Arabic language has no `en/` folder, so it is unchanged.
- **Tokens**: Arabic and Latin words are separate tokens even when written together (الEnglish), and capitalised acronyms (NVDA) are spelled out letter by letter.
- **Syllables and stress**: the Arabic rules apply to Arabic words, and CMU's English onsets with dictionary stress apply to English words. Both are in one `syl.fst`.
- **Text preparation** (`scripts/bi_prep.py`): Arabic text gets Fasih's rules, while English is left exactly as written. An Arabic prefix written onto an English word is split off and given its marks (الEnglish → الْ English, read "il-English" after a word; للMac → لِلْ Mac).
- **NVDA add-on**: a voice of this language shows up as `ar_EN`. The driver then sends English to the same voice instead of a secondary voice.

## Using another English

Your British English: replace `lang/en_phones.tsv` with your phone set and its features, and build with `EN=/path/to/your/English/language` (the folder with `cmulex.fst`, `cmulex.lts`, `lseq.fst`). If the British syllable rules differ, also set `EN_SYL`.

## Building a voice

1. Record the script in `tools/bilingual_script/` together with the Arabic corpus. The `Fasih-Bilingual-Corpus` package has the recording order and a reading guide.
2. Make labels with the ArabicEnglish language: `tools/bi_corpus.py keep` / `labels`, or the usual training scripts pointed at this language.
3. Train compact and premium exactly as for an Arabic voice. Set the voice's `voice.info` to `language=ArabicEnglish`.

`tools/bi_corpus.py cover` reports what a script covers: phones of each language, phone pairs, and Arabic↔English switch points. `order` arranges sentences so a recording session covers the most new material first.
