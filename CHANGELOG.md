# Changelog

## 2.1.1

- **Digits in other forms**: fullwidth (０), superscript (⁰), subscript (₀), mathematical (𝟎) and circled (⓪) digits are now read as numbers, a fraction such as ½ or ⅕ on its own is read as a word, and «3½» is «ثلاثة ونصف». They used to reach the speech engine as they were, which has no rules for them; with a 0, that could make it freeze (thanks to Abdulmajeed, who found it in the Apple version).
- **Two of something, as WhatsApp writes it**: «2 رسالتان», «2 ساعتين» or «2 ملفين», where the noun is already a dual, is now read «رسالتان», «ساعتين», «ملفين», instead of being made dual a second time («رسالتانان»). «2 رسالة» is still read «رسالتان», and «1 رسالة واحدة» no longer says «واحدة» twice.

## 2.1

### Voices

New voices are published in the download window as they are ready, whatever the version of Fasih, so they are not listed here.

- **British English**: Fasih now comes with a British English language (Received Pronunciation), so British voices such as Arthur can be chosen as the English voice: London, schedule and car are said the British way.
- **Smoother premium voices**: the engine now builds each sentence from longer stretches of recording, with about a fifth fewer joins, so sentences sound less pieced together. This works for every premium voice, without downloading them again.

### Fasih everywhere

- **Fasih in other programs (SAPI5)**: Tools > Fasih > Fasih voices in other programs lists Fasih's voices among Windows' voices, so JAWS, Balabolka and other book readers, and any program that uses Windows voices can speak with them, in 64-bit and 32-bit programs alike. They speak through the add-on itself, with your Fasih settings, your pronunciation dictionary and everything Fasih knows about reading Arabic, so they read exactly as Fasih does in NVDA, and when Fasih is updated, or a voice is installed or removed, the other programs follow at the next NVDA start. Windows asks once for administrator permission, to register them; turning them off and on again afterwards needs none. The first time, it downloads python.org's small Python (11 MB, checked), unless the voice trainer has already brought one. Programs that follow the reading get the sentences and bookmarks.

### Download voices

- **Several voices at once**: in the download window, Space checks or unchecks a voice, and Install, Remove and the new Save button act on all the checked voices (or on the current one when none is checked). Several voices are downloaded one after the other, and removing them asks only once.
- **Save voices to a folder**: Save to a folder keeps voices as voice packs (.zip), to install later with Install a voice from a file or to share, or as ready add-ons (.nvda-addon), which install by opening them. A voice already installed is exported from your computer; the others are downloaded.

### Make your own voices

- **The voice trainer**: Tools > Fasih > Train a voice makes a new Fasih voice from your own recordings, on your computer, the same way Fasih's voices are made. It walks you through a few steps, each explained: the language (Arabic, English, French, or Arabic and English in one bilingual voice), the quality (compact or premium), the speaker's gender, and the recordings. Pick a folder, a zip file or the files themselves, and the trainer works out on its own which text goes with which recording: a metadata.csv or other table of names and texts (LJSpeech, Fasih's numbered recording script, Hugging Face audio folders), a JSON file, a text file next to each recording, or a numbered list of sentences. WAV, FLAC, MP3, OGG and Opus all work, and Arabic texts without harakat can be diacritized with Rawi and Barq first. Give the voice a name in Latin letters and in Arabic, and it records a sample in which it introduces itself by that name. While it trains, the window shows the stage, how much is done, the time so far and the time left, and says each new stage. Stop keeps what is done and Continue goes on from there, even days later. The training carries on if you close the window or NVDA, the computer is kept awake meanwhile, and Fasih tells you when the voice is ready. Then you can listen to it, install it, or submit it to become an official Fasih voice, with its source and licence. It runs on Windows itself: the first time, it downloads its own copy of Python and the libraries it needs (about 120 MB, each file checked), with no administrator rights, no restart and nothing else to install.
- **Install a voice from a file**: Tools > Fasih > Install a voice from a file installs a voice pack from the trainer or from anyone else, official or not, as well as RHVoice voice add-ons and zipped voice folders.
- **Bilingual voices built in**: the Arabic and English language that bilingual voices speak now comes with the add-on.

### Reading

- **Rawi + Barq, the new default diacritizer**: Rawi reads the text, and wherever it is unsure of a word, the whole word is taken from Barq, since the two make different mistakes. It makes fewer mistakes than either one alone: in a test of Modern Standard Arabic news and articles, about one word error in seven fewer than Rawi. If you used Rawi, the default of 2.0, Fasih switches you to Rawi + Barq once; you can pick Rawi again in the Diacritizer setting, and Fasih keeps your choice. Rawi and Barq remain available on their own there.
- **Rawi without onnxruntime**: Rawi now runs on Fasih's own small engine, with exactly the same results, a faster start, and a smaller add-on.
- **Newer Barq**: Barq, the diacritizer you can choose instead of Rawi, is updated to Shamseddin's release of December 2, 2026. It makes fewer diacritic mistakes, especially in case endings, and knows about 4,400 more words.
- **صلى الله and similar phrases**: a long vowel before the article is now shortened even when its letter carries a shadda, so «صَلَّى ٱللَّهُ» is read ṣalla-llāhu, not ṣallā-llāhu.
- **Better English**: the English voices now read what a screen reader meets every day the way a person would: money ($12.50 is twelve dollars and fifty cents, £5, €20), dates (2026-12-04 is the fourth of December twenty twenty-six), decades (the 1990s), percentages, units (10 km), keyboard shortcuts (Ctrl+Alt+Del is Control Alt Delete, Alt+F4), web and e-mail addresses, file names, Windows paths, abbreviations such as e.g., i.e., etc. and Dr., Roman numerals such as World War II and Henry VIII, and camelCase or snake_case names. Before, many of these were dropped or garbled. This also helps bilingual voices.
- **Better French**: single letters are now named properly when you move by character or spell (A, É accent aigu, Ç cédille, W double vé), where Elise used to say «caractère soixante-cinq». Acronyms such as PDF and SNCF are spelled with French letter names, and dates, units, °C, keyboard shortcuts, web and e-mail addresses, Roman numerals (Louis XIV, XXIe siècle) and common English words such as week-end, e-mail and Windows are read correctly.
- **Larger English and French dictionaries**: the English dictionary grows from about 118,000 to about 249,000 words and the French one from about 246,000 to about 360,000, with corrections, so far fewer words are guessed from their spelling. English now knows words like hotkey, readme, emoji, GitHub's neighbours and many Arabic names (Khaled, Haytham, Aseel); French now says weekend, YouTube, Google, Windows, bug, podcast, inférence and authentiquement correctly, and no longer misreads common words such as fasse, tir and viennent. In a test of 20 everyday French sentences, the words Whisper misheard fell from 19% to 9%. The words the voices were trained with keep their pronunciation, and speech starts just as fast.
- **Words spelled alike**: English and French now look at the words around a word spelled like another to choose its reading. In English, "Read more" is no longer heard "red more", a Close button says close as in closing, and "I use", "excuse me", "record the record", "where they live" and "a live stream" are each read the right way, as are about 60 more words such as present, update, object, separate and bass. In French, «ils président» and «les poules couvent» drop their ending, «nous portions» is said with a t, «six livres» and «dix jours» lose their final consonant, «ils sont tous là» and «en plus» keep their s, and «à l'est» means the east.
- **Questions sound like questions**: a sentence ending in ؟ now rises at the end, so «هل أنت بخير؟» is no longer read like a statement. This works for every compact voice already installed, without downloading them again.
- **The Qur'an in the Uthmani script**: the Mushaf's own marks are now read properly. The dagger alif is a long a (مَٰلِكِ is māliki, not maliki; ذَٰلِكَ, ٱلصَّلَوٰة), the small waw and ya after a pronoun are long vowels (إِنَّهُۥ، بِهِۦ), letters marked as silent are left out (أُو۟لَٰٓئِكَ), the Mushaf's forms of sukun and tanween are understood, and the signs where stopping is required or preferred give a pause.
- **Written case endings are kept**: in fully vowelled text, such as the Qur'an, poetry, hadith and school books, every ending the author wrote is now read, instead of being dropped mid-phrase as in everyday reading.
- **Names, places and dialect**: about 480 names, places, brands and common dialect words now have fixed vowels, among them about 160 classical and modern names found automatically in large vowelled corpora, where the diacritizers, trained on Modern Standard Arabic, often guessed wrong: رِيَاض، بَيْرُوت، طَرَابُلُس، يُوتْيُوب، ٱلْكُمْبْيُوتَر, and Levantine, Egyptian, Gulf and Iraqi words such as شُو، هَيْك، كْتِير، هَلَّق، بَدِّي، إِزَّيَّك، دِلْوَقْتِي، وَايِد، مَاكُو.
- **Breathing in long sentences**: a long stretch without punctuation now gets a short pause where a reader would take one. A small model, trained on millions of words of punctuated Arabic, decides where: 87% of the pauses it adds fall where a writer would have put a comma or a full stop. It adds less than a millisecond per sentence.
- **Ordinals**: «الفصل 3» is now «الفصل الثالث», «الصفحة 12» «الصفحة الثانية عشرة» and «الحرب العالمية 2» «الحرب العالمية الثانية»; counts such as «الصفحة 12 من 340» and room or bus numbers keep the plain number.
- **Times**: one o'clock is now «الساعة الواحدة», not «الأولى», so 01:05 م is «الساعة الواحدة وخمس دقائق مساء». A quarter or twenty to the hour counts from the next hour, so 12:45 is «الواحدة إلا ربعا», not «الثانية عشرة إلا ربعا». «الساعة» is no longer said twice in «الساعة الآن 1:00», and twenty past is «والثلث».
- **Durations are durations**: 0:05 after a voice message, a call, a video or a word such as المدة is now read «خمس ثوان», not «الثانية عشرة صباحا وخمس ثوان». A time is read as a time of day only when it is one: after الساعة, with ص or م, or in a range such as من 9:00 إلى 5:00.
- **One and two before a word**: «1 رسالة» is «رسالة واحدة» and «2 رسالة» «رسالتان», as Arabic says them, instead of the bare numbers.
- **Dates, codes and other numbers**: ISO and dotted dates (2026-12-06, 6.12.2026), verification codes and PINs (read digit by digit), phone numbers, °C and °F, fractions such as ½ and ¾, and thousands written with dots are now read properly.
- **Words no longer run together**: what NVDA says in separate pieces, such as a file name and its position in a list, is kept apart, so «Fasih.nvda-addon 1 of 4249» is no longer heard «addonone of», nor «file.pdf 4 of 10» «pdffour». Long file extensions are read as words (nvda-addon is N V D A addon, not spelled out letter by letter).
- **No more clicks during say all**: NVDA marks its place in the text as it reads, and when a mark came before Fasih had sound ready, Fasih sent it along with a millisecond of silence. In the middle of a word, that cut the voice to nothing and back, which was heard as a click. The mark now waits for the next sound, so the voice is never interrupted.
- **No more silent sentences**: a sentence that began with punctuation was not spoken at all, often along with what came after it. This happened with text like «: "كان»، «... السلام عليكم», and when reading continuously, where a line could start with leftover punctuation such as «». يا» or «). قال», or numbers following «))].». Every word is now spoken, and the pause the punctuation stands for is kept. This affected the English voice too.

## 2.0

### Voices

- **Premium voices**: a new kind of voice to download, Aseel Premium, Haytham Premium, Jamal Premium, Leen Premium and Zayd Premium, made of real recorded speech chosen and joined unit by unit rather than generated, so they sound like the person. The download window marks each voice as premium or compact.
- **Haytham (هيثم), a new voice to download**: trained on seven and a half hours of natural, expressive speech, with breaths and the wide pitch range of a human reader. He is the most natural Fasih voice.
- **Leen (لين)**: a female voice trained on the Leen Arabic Dataset from PlanetBlindTech's BayanTTS, also available as a premium voice.
- **Bassel (باسل) and Rana (رنا)**: a male and a female voice from the same family as Sami and Nour, each trained on six to seven hours.
- **Hadi (هادي)**: a male voice from a professional speaker's recordings, the smallest Fasih voice (2.5 MB).
- **Listen from the internet**: voices added after your copy of Fasih was built play their sample from the internet in the download window, so every voice can be heard before you install it.
- **Only updated voices are offered as updates**: "Check for updates" no longer offers voices that have not changed.
- **Voice descriptions in your language**: the download window shows a description of the selected voice, in Arabic when NVDA is in Arabic, and downloaded voices are described in Arabic in NVDA's add-on manager too.

### Reading

- **Normal voices with NVDA in French**: with NVDA's interface in French, and other languages that write decimals with a comma, every voice sounded high-pitched and fast. They now sound as they should.
- **No more silent sentences**: a sentence that contained a word the voices could not pronounce (for example one with a rarely used letter) was not spoken at all. Now such a word is left out and the rest of the sentence is read; پ چ ژ ڤ ڨ گ ک ی are read as letters, with their vowels.
- **Barq 3**: Fasih now uses Barq 3, the newest version of PlanetBlindTech's engine by Shamseddin. In my tests it makes fewer mistakes than 1.3.1's Barq on classical text, Rawi's own test, news and the independent SadeedDiac-25 benchmark, and about as many on modern sentences.

### Help

- **Up-to-date help**: the English and Arabic help pages now always match the current version.
- **Full documentation in Arabic**: I wrote complete documentation in Arabic, in the docs/ar folder of the repository: installing and updating, every voice and where it comes from, with measurements comparing premium and compact voices, every setting, how the code and the engine work, training your own voices, and building the add-on.

### Training your own voices

- **Train from a fresh copy of the repository**: one command (`bash unit/build_engine.sh`) fetches and builds everything training needs, and both training scripts find it on their own. Compact training now finishes a voice exactly like Fasih's own, with its quality settings and modulation postfilter, and works with recordings whose names are not zero-padded. A new script, `unit/prune_voice.sh`, makes a premium voice smaller without an audible difference.

## 1.3.1

- **Barq is more accurate and faster**: Fasih now uses the newest version of Barq, PlanetBlindTech's engine by Shamseddin, with tighter grammar rules and wider word context. In my tests it makes about a third fewer mistakes than 1.3's Barq on modern sentences and news, and fewer on classical text, where it now does better than Rawi; it is also several times faster than 1.3's Barq. Choose it under Diacritizer in NVDA's voice settings.
- **Aisha (عائشة), a new voice to download**: a female voice trained by PlanetBlindTech with Fasih's recipe, matched to the other voices' pace and loudness. Find her in Tools > Fasih > Download voices > "Arabic: Fasih voices".

## 1.3

### Voices

- **Smaller add-on, voices on demand.** The add-on now carries Aseel (the new default voice), Riad, the English voice Bdl and the French voice Elise. Every other Fasih voice is installed from Tools > Fasih > Download voices > "Arabic: Fasih voices", each as its own small add-on that NVDA keeps across Fasih updates and that follows Fasih's settings. Each one can be heard first with the Listen button, and an installed voice with a newer version shows "Update available".
- **Updating from 1.2.** Jamal, Nour, Sami, Faris, Huda, Karim, Rima, Lamees, Zayd and Reem are now downloads. If you used one of them, Fasih speaks with Aseel and tells you once where to get your voice back, with a button that opens Download voices. A secondary voice that is no longer there is replaced by Bdl.
- **Four new voices to download:**
  - **Nabil (نبيل)**, a clear male voice in Modern Standard Arabic, for non-commercial use.
  - **Amjad (أمجد)**, a male voice in Modern Standard Arabic.
  - **Shahrazad (شهرزاد)**, a female storyteller's voice made from a real reader's audiobook, Aïda Boumaza's LibriVox recording of Alf Layla wa Layla.
  - **Evan**, a male English voice you can choose as Fasih's English voice instead of Bdl. Evan was trained on speech from OpenEVV's Adult Male 1, so his voice data is IBM's, and he is for personal, non-commercial use only; the notice in his pack explains why.

  Nabil, Amjad and Shahrazad read الله with the heavy lam after a or u and the light lam after i.
- **A clearer English voice.** Bdl replaces SLT. In my tests with speech recognition at the same speaking rate, Bdl was understood with about half of SLT's errors at normal speed, and with fewer errors at fast rates. SLT can still be downloaded from Download voices.
- **English as loud as Arabic.** Bdl is matched to Aseel's loudness, so switching between Arabic and English no longer jumps in volume.
- **Modulation postfilter** (on by default; a new setting turns it off). HMM voices change their sound too smoothly from moment to moment, which makes them a little muffled. Fasih now restores part of the natural movement measured in each voice's recordings (the time-invariant modulation spectrum postfilter of Takamichi et al., at half strength). Pitch, timing and loudness are unchanged.
- **Riad** now has the same gentle tone correction as the other voices, with his pitch unchanged.

### Speech

- **Faster response.** Speech starts about 40 ms sooner after each key press, because the silence the voices put before their first sound is trimmed to 5 ms. To get the old behaviour, turn off "Start speaking without leading silence" in NVDA's voice settings.
- **Steadier speech in long passages.** Each sentence is spoken as its own utterance, so a voice no longer turns rough or shaky partway through a long paragraph.
- **Everyday reading by default.** In the middle of a phrase, case endings (tanween and a final damma or kasra) are no longer pronounced, as most people read, and a comma is a pause like a full stop. Endings that carry meaning stay (قرأتُ، أنتِ، لكِ), as does the vowel that joins a word to a following ال. Turn on "Full case endings (classical reading)" in the voice settings for full i'rab.
- **Arabic questions sound like questions.** ؟ and ؛ only got a comma's pause; they now end the sentence like ? and ;, with question intonation.
- **Text in a marked language goes to a voice of that language.** When a web page or document marks a passage as French, English or another language (and NVDA's automatic language switching is on), an installed voice of that language reads it. Without such a mark, or without such a voice, the secondary voice reads it as before.

### Diacritization

- **Rawi is more accurate and twice as fast.** Fasih now uses its own fine-tuned Rawi: Rawi v3, trained further on modern Arabic sentences, fully vowelled books from Shamela and QCRI's diacritized Arabic Wikipedia. Against 1.2's Rawi, measured by the share of words with a wrong vowel:
  - modern news (WikiNews): 12.9%, down from 17.3%
  - other modern sentences: 16.6%, down from 20.4%
  - classical book text: 19.7%, down from 22.2%

  The training scripts and results are in tools/rawi_ft.
- **A second diacritizer to choose from: Barq (برق)**, PlanetBlindTech's tashkeel engine by Shamseddin, fine-tuned for Fasih on 9.5 million vowelled sentences. It is about thirty times faster than Rawi, nearly as accurate on modern news and a little more accurate on classical text. Rawi stays the default. Choose under Diacritizer in NVDA's voice settings or in the synth settings ring.
- **Diacritize text** in Tools > Fasih adds harakat to Arabic text of any length, typed, pasted or opened from a text or Word file. You choose Rawi or Barq in the window itself. Long texts show their progress and can be stopped, and the result can be copied or saved.
- **No invented hamza.** The diacritizer sometimes put a hamza on a plain و or ي (البور read as البؤر, كاين as كائن, الوادي as الوادئ); the letters are now spoken as written. Impossible vowels on أ and إ, and a doubled ئ in مئة, are corrected.

### Arabic text

- **Screen-reader text reads better:**
  - زر، ملف، مجلد and مربع (button, file, folder, check box) are vowelled correctly on their own.
  - لديك is no longer read as feminine.
  - "..." is a pause, instead of being named in the middle of a sentence.
  - Durations are read as durations: in رسالة صوتية، 0:45 is خمس وأربعون ثانية, and a video's 12:34 is minutes and seconds.
  - "1 - 20 من 350" is a range, read with the right case.
  - Prices take the genitive (بدلا من أربعين دولار).
  - Version numbers (الإصدار 2026.3), units (كم/س، كغ، GB), list letters (أ) ب)), file names with underscores, "رقم #" and © next to "محفوظة" are read naturally.
  - Digits in phone numbers are spoken cleanly.
- **Numbers read the way Arabic says them.** The number agrees with the counted noun (ثلاث سيارات، خمس دقائق، إحدى وعشرون طالبة، ثلاثة كتب), takes the genitive after prepositions and words like عام (خلال عشرين دقيقة، عام ألفين وستة وعشرين), and و is joined to the next number. Also new:
  - thousands separators (1,250,000) and negative numbers (سالب خمس درجات)
  - ranges (3-5 أيام) and simple fractions (نصف كوب)
  - version numbers (2.5.1)
  - ordinals up to 99 (الدرس الـ5، القرن الـ21), feminine after a feminine noun
  - dates with month names (2 مايو، 15 كانون الثاني 1990)
  - page and volume numbers (ص 45، ج 2)
  - times, which say صباحا or مساء once, with minutes counted properly
- **No more words glued to abbreviations.** A word ending in م or د before a full stop was read as an abbreviation (الرحيم. became الرحيمهندس, 632م. became …مهندس). Abbreviations now expand only as whole words, a one-letter title (د. م. أ.) only before a name, and a year followed by م or هـ is read ميلادي or هجري.
- **Honorific signs** (ﷺ, (ص), (رض), (ع)) are read in full, and emoji no longer leave stray symbols behind.
- **Spelling.** Moving by character over a letter with marks names the marks too (بَّ is باء شدة فتحة), and Persian letters (پ چ ڤ گ ی) and the lam-alef ligature have names.
- **Pronunciation dictionary** in Tools > Fasih: add, edit, listen to and remove your own pronunciations, applied at once. Entries also match with و ف ب ل ك attached.

### English and French

- **English words read correctly.** Every English voice (Bdl, Evan and any other RHVoice English voice) knows about 12,000 more words from the current CMU Pronouncing Dictionary, about half of which used to be guessed wrongly. "changer" no longer loses a sound, and "Nabil" keeps its l.
- **French numbers read correctly in more cases.** The zeros after the decimal comma are read (3,05 is trois virgule zéro cinq, no longer trois virgule cinq). Very long numbers and fractions are read digit by digit instead of being skipped. une is used after numbers ending in un before a feminine noun (quatre-vingt-une heures).
- **French liaison** is no longer made before plural or feminine forms of words that refuse it (les handicaps, les hautes).

### Add-on

- **Check for updates** in Tools > Fasih, and once a day automatically. It shows what is new, then downloads, verifies and installs the new version, or skips it. It also finds newer versions of your downloaded voices. Beta versions are offered only if you ask for them.
- **Cancelling a voice download** closes the window at once, even when the server has stopped answering, and a stalled download now gives up after a short time instead of waiting indefinitely.

## 1.2

### Voices

Fasih now has twelve Arabic voices and its first French one.

- **Karim (male) and Rima (female)**, trained on about 4.8 hours each of the synthetic part of ArVoice (MBZUAI, CC BY 4.0), from Google's ar-XA-Wavenet-C and ar-XA-Wavenet-D voices.
- **Lamees (female)**, a young voice trained on about 4.7 hours generated with Nabra-82M (oddadmix, Apache-2.0, a fine-tune of Kokoro-82M).
- **Zayd (male)**, PlanetBlindTech's voice, adapted at their request: retrained with Fasih's recipe on their whole corpus of 10,023 clips (12.5 hours).
- **Riad (male)**, my own voice. I gave a clip of my voice as the reference, and about 3.5 hours of my voice were generated from it with SILMA TTS (Apache-2.0) and trained like the other voices.
- **Reem (female) and Aseel (male)**, trained by PlanetBlindTech with Fasih's recipe and added at their request: Reem on about 6.1 hours of synthetic speech from SILMA TTS, Aseel on about 12 hours made from the voice of Mr. Aseel Bashir, with his consent.
- **Elise (female, French)**, the first French RHVoice voice, trained on the SIWIS French Speech Synthesis Database (9.2 hours of studio recordings, CC BY 4.0). It is a secondary voice: choose it under Secondary voice and Latin-script text is read in French.
- **Every voice speaks at the same rate.** Sami, for example, spoke much more slowly than the others; all voices now speak at Jamal's pace, with pauses left as they were. NVDA's rate setting therefore means the same thing on every voice.
- **Bass and tone brought closer together.** Each voice except Riad gets a gentle correction (at most about 4 dB) towards the average of the voices of its gender, so switching voices no longer changes the sound so much, and the loudness of every voice is matched again afterwards.
- **The name of God (الله) is pronounced with a heavy lam** after a or u (وَاللَّهُ، قَالَ اللَّهُ) and a light one after i (بِسْمِ اللَّهِ) in every voice.
- **Sharpening is no longer in the add-on,** to keep it small. The setting comes back when the voices are written again from their training output with `FASIH_SHARP=1` (`addon_src/build_addon.sh`).

### French

- **A French language for RHVoice**: a pronunciation lexicon of about 241,000 words (ipa-dict, MIT) with spelling rules for words it lacks, elided words joined to the next word (l'ami, jusqu'à), numbers read in full up to the billions (soixante-dix, quatre-vingts, vingt et un), syllables and stress. It works in RHVoice itself, outside Fasih too.
- **Liaison** when Elise reads inside Fasih: after determiners, pronouns, prepositions and common adverbs (les‿amis, mon‿ami, chez‿eux, très‿important), in chains (c'est‿un‿honneur), before a mute h (un‿honneur, deux‿hommes), after plural adjectives (de petits‿enfants), in inversions (dit-‿il, vont-‿ils, allons-‿y) and in numbers (vingt‿et‿un, vingt-‿et-une heures, cent‿ans, neuf heures read with a v); never before an aspirated h (les héros) or after et.
- **Numbers, times and ordinals in words** for Elise: 21 heures and 21h30 (vingt et une heures, with une before feminine nouns), 1er, 2e, 21e (premier, deuxième, vingt et unième), decimals (3,5) and 1 000; common abbreviations (M., Mme, etc.) too.
- **Automatic secondary voice follows NVDA's language**: with NVDA in French, Latin text is read by Elise instead of the English voice (in 1.1 French menus and messages were read by the English voice, or by the Arabic voice when the secondary voice was off, and were unintelligible); otherwise an English voice is preferred.
- **The secondary voice can no longer be turned off.** A saved None becomes Automatic. If no other voice is installed at all, the Arabic voice reads Latin text in a rough Arabic transliteration, with acronyms spelled out (NVDA, PDF), instead of falling silent or garbling it.

### Arabic text

- **Tatweel** (ـ) is dropped inside a word before diacritization, so مـحـمـد is read محمد, and named تَطْوِيل when it is alone.
- **Invisible characters no longer freeze the voice.** The zero-width non-joiner, zero-width joiner, zero-width space, direction marks, BOM and soft hyphen sent alone to the engine made it hang for about 20 seconds while moving by character. Inside text they are removed; alone they are named (مَانِعُ ٱلْوَصْل، عَلَامَةُ ٱلْيَمِين...).
- **A haraka written on a bare alif or on آ** (اُ، اِ، اْ، آَ) is dropped, so it is no longer read as an extra vowel or a stutter. The fathatan of كِتَاباً is kept.
- **A final ي after an unvowelled letter** gets its kasra (في الدانمارك is read فِي ٱلدَّانِمَارْك, not as if the ي were a consonant).

### Add-on

- **Download more voices from NVDA's Tools menu** (Fasih > Download voices): every RHVoice voice published for Alexander Linkov's RHVoice Voice Manager, by language, with a real progress window (size, speed, time elapsed and remaining, Cancel) and a checksum check. Voices are installed as standard RHVoice voice add-ons, the same ones the Voice Manager installs, and become available as secondary voices after NVDA restarts.

## 1.1

### Voices

- **Two new voices: Faris (male) and Huda (female)**, trained on the synthetic part of ArVoice (MBZUAI, CC BY 4.0).
- **Clearer sound in all voices.** The spectrum models are about 2.5 times larger, and variance scaling restores the natural liveliness of the spectrum that statistical voices tend to flatten. Unlike the old global variance option, it cannot click.
- **ه and the hamza no longer sound like a dry cough.** They were forced to be voiceless, so they were synthesized as a burst of noise. They are now voiced where the speaker voiced them.
- **No more dragged sounds.** The last word of a long sentence could be stretched to 0.6 s per sound in Faris and Huda, and some sounds in rare contexts (such as the ه of يَهْوَاهُ in Jamal) were held far too long. No speech sound now lasts longer than twice its usual length, or than it ever does in nearly all of the recordings.
- **New setting, Consonant repair (off by default).** It turns down the vowel-like low frequencies that the edges of ق ط ش sometimes keep, gives Huda's ق a crisper release and rebuilds Faris's and Huda's voiceless consonants from their own noise, which removes the breathy cough on those letters. It also makes the voices sound somewhat muffled, so it is off by default and the voices sound as they did before; turn it on in the voice settings or the settings ring if the cough bothers you more than the muffling.
- **Long texts start speaking sooner and stop at once.** A long text (say all, a whole page) is now prepared and spoken a few hundred characters at a time, cut after a sentence or a line break, or at a comma or space when there is none, instead of all at once. Speech starts after the first piece, and pressing Control also stops the diacritizer between sentences instead of waiting for it to finish.
- **Louder.** Fasih now plays about 6 dB louder, so volume 100 matches other screen-reader voices. A look-ahead limiter turns the gain down on the loudest peaks instead of clipping them.

### Arabic text

- **Shadda:** a shadda you type without its vowel no longer removes the vowel (شدّ is read شَدَّ, محمّد is read مُحَمَّد).
- **Punctuation no longer breaks the reading of a sentence.** A colon, full stop, bracket or quotation mark used to cut the sentence into pieces that were diacritized separately, so the word before it was vowelled as if the text ended there (جَمِيلَا: instead of جَمِيلًا:، حَقْ. instead of حَقّ.). Measured on 400 human-vowelled sentences, accuracy is now the same with or without punctuation.
- **A word you vowelled partly keeps the rest of its harakat before punctuation** (الإسلامية before a comma lost its ة).
- **PlanetBlindTech's dictionary adapted to Fasih:** single ordinary words are now read from the sentence (they forced one reading: سجل، فعل، علم، قبل، تعالى...), half-vowelled hints are dropped, and a sukun written on the lam of the article before a sun letter is no longer pronounced (الْسَّلَام was read with an L). Names and phrases are kept.
- **Waqf on a word ending in shadda** (حَقّ، ثُمّ) now works whatever order the marks are in.
- **Joined names** such as عبدالله and عبدالرحمن are read as two words.
- **Long vowels before hamzat al-wasl** are shortened as in real speech: بِهَذَا ٱلصَّوْتِ is read bihādha-ṣṣawt, فِي ٱلْبَيْتِ fi-lbayt, عَلَى ٱلْأَرْضِ ʿala-lʾarḍ.
- **Letter names:** ل is read لَام, not لَآم (a fatha written on the alif was read as a hamza).
- **Waqf:** فَتًى becomes فَتَى at a pause, and the names of single characters are said in pausal form (شَدَّة).
- **Mixed Arabic and English:** Latin text is passed to the secondary voice exactly as written (I like playing is no longer read with I as a Roman numeral, and Ctrl+C stays Ctrl+C). A number just before a Latin word goes with it (5 PM). A new setting chooses the priority.

### Speech and responsiveness

- **Diacritizer time limit:** once the Rawi helper is running, speech waits at most 1 s for it instead of 3 s.
- **Faster start:** speech begins on the first finished part of an utterance; the silence before each utterance is trimmed from about 40 ms to 8 ms; the gap between the Arabic and English parts of one utterance is shortened; voices are loaded in the background before their first use.
- **Interrupting** stops the text preparation as well as the sound.
- **Say All and index marks** stay in step across Arabic and English parts, and NVDA is told speech is finished only once, at the end.

### Settings

- **New: Mixed Arabic and Latin text** chooses which voice reads numbers, symbols and Roman numerals next to Latin text.
- **Settings ring:** Mixed text is in it too.
- **Quality settings** are written once, 1.5 s after the last change, and never switch you back to Fasih if you chose another synthesizer meanwhile.
- **Sharpening** is now clearly stronger than the default and no longer clicks.
- **No clipping at the start of an utterance.** The limiter started each utterance at full gain, so a loud first sound could clip; it now starts at a safe gain.
- **Very long sentences** (no full stop for more than 800 characters) are cut for the diacritizer without losing the spaces at the cuts, and a single extremely long word is cut too instead of being sent whole.
- **Secondary voice first** now leaves a number on its own (123) to the secondary voice, as the setting says, instead of reading it in Arabic.
- **Changing Clarity, Breathiness, Sharpening or Consonant repair** no longer freezes NVDA for a moment. The voice files are prepared by one background worker and each is replaced in one step, so a voice is never left half written, and changing several settings quickly never loses one of them.
- **Fasih always uses its own Rawi model,** even when ClaritySynth is installed with its own downloaded models.

### Add-on

- **Arabic translation** of the add-on.
- **Requires NVDA 2026.1 or later** (64-bit).
- **Rebuilding:** `addon_src/build_release.sh` builds the add-on from a clean checkout of the repository.
- **Tests:** Arabic regression tests in `tests/test_arabic.py`.

## 1.0

First release: Jamal, Nour and Sami, with Rawi diacritization (in a separate helper process), the WORLD vocoder, and primary and secondary voices for Arabic and English.
