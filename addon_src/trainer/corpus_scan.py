# Fasih voice trainer: finds the recordings and their texts in whatever the user picked (a folder, a zip, files),
# whichever way the corpus is laid out:
#   - a table of file names and texts: metadata.csv (LJSpeech "id|text|normalized", Fasih's numbered script
#     "00001|text", Hugging Face audiofolder "file_name,text" with a header), .tsv, .txt, .list
#   - a JSON or JSON Lines file with an audio path and a text per entry (Common Voice style exports, NeMo manifests)
#   - one text file next to each recording (name.wav + name.txt or name.lab)
#   - a plain list of sentences, one per line, with recordings numbered in the same order (1.wav is line 1)
# Pure Python (no NVDA), so it can be tested anywhere. Author: Riad Assoum (Fasih), GPL-3.0.
import csv
import io
import json
import os
import re
import struct
import wave
import zipfile

AUDIO_EXT = (".wav", ".flac", ".mp3", ".ogg", ".oga", ".opus")
TEXT_EXT = (".csv", ".tsv", ".txt", ".list", ".lab", ".json", ".jsonl", ".trans")
SIDE_EXT = (".txt", ".lab", ".normalized.txt", ".original.txt")
_AR = re.compile("[ء-ي]")
_HARAKA = re.compile("[ً-ْ]")
_LETTERS = re.compile(r"[^\W\d_]", re.U)


class Scan:
	def __init__(self):
		self.items = []            # (audio path, text)
		self.audio = 0             # recordings found
		self.unmatched_audio = []  # recordings without a text
		self.unmatched_text = 0    # texts without a recording
		self.how = ""              # how the texts were found, for the user
		self.transcript = ""       # the table or list used, if any
		self.seconds = 0.0         # total length of the matched recordings (estimated for some formats)
		self.estimated = False     # some lengths could not be read exactly
		self.unknown_length = 0    # recordings whose length could not be read at all
		self.diacritized = 0.0     # share of Arabic words that carry harakat (0..1); None without Arabic
		self.arabic = False
		self.latin = False
		self.warnings = []


def key_of(name):
	"""The name a recording is matched by: the file name without folders or extension, in lower case;
	numbers without their leading zeros (00012 = 12)."""
	b = re.split(r"[\\/]", name.strip().strip('"'))[-1]
	for ext in AUDIO_EXT:
		if b.lower().endswith(ext):
			b = b[:-len(ext)]
			break
	b = b.strip().lower()
	return str(int(b)) if b.isdigit() else b


def read_text(path_or_bytes):
	raw = path_or_bytes if isinstance(path_or_bytes, bytes) else open(path_or_bytes, "rb").read()
	for enc in ("utf-8-sig", "utf-16"):
		try:
			t = raw.decode(enc)
			if enc != "utf-16" or raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
				return t
		except UnicodeDecodeError:
			continue
	try:
		return raw.decode("cp1256")
	except UnicodeDecodeError:
		return raw.decode("utf-8", "replace")


def expand(paths, extract_dir, progress=None, cancelled=None):
	"""Every audio and text file in the picked paths. Zips are unpacked (only their audio and text files) into extract_dir."""
	audio, texts = [], []
	paths = list(paths)
	zips = []
	for p in paths:
		if os.path.isdir(p):
			for root, dirs, files in os.walk(p):
				dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__MACOSX"]
				for f in sorted(files):
					if f.lower().endswith(".zip"):
						zips.append(os.path.join(root, f))      # zips inside the folder are opened too
					else:
						_add(os.path.join(root, f), audio, texts)
		else:
			zips.append(p) if p.lower().endswith(".zip") else _add(p, audio, texts)
	for p in zips:
		dest = os.path.join(extract_dir, re.sub(r"[^\w.-]+", "_", os.path.splitext(os.path.basename(p))[0]))
		with zipfile.ZipFile(p) as z:
			names = [n for n in z.namelist() if not n.endswith("/") and "__MACOSX" not in n and n.lower().endswith(AUDIO_EXT + TEXT_EXT)]
			for i, n in enumerate(names):
				if cancelled and cancelled():
					raise KeyboardInterrupt
				out = os.path.normpath(os.path.join(dest, n))
				if not out.startswith(os.path.normpath(dest) + os.sep):
					continue          # a name that would leave the folder
				if not os.path.exists(out) or os.path.getsize(out) != z.getinfo(n).file_size:
					os.makedirs(os.path.dirname(out), exist_ok=True)
					with z.open(n) as src, open(out + ".part", "wb") as dst:
						while True:
							b = src.read(1 << 20)
							if not b:
								break
							dst.write(b)
					os.replace(out + ".part", out)
				_add(out, audio, texts)
				if progress and i % 25 == 0:
					progress(i, len(names))
	return audio, texts


def _add(path, audio, texts):
	low = path.lower()
	if low.endswith(AUDIO_EXT):
		audio.append(path)
	elif low.endswith(TEXT_EXT):
		try:
			if os.path.getsize(path) < 200 * 1024 * 1024:
				texts.append(path)
		except OSError:
			pass


# ---------------------------------------------------------------- reading transcript files
def _rows(text):
	"""(delimiter, rows) for a table, or None."""
	lines = [l for l in text.splitlines() if l.strip()]
	if not lines:
		return None
	best = None
	for d in ("|", "\t", ","):
		n = sum(1 for l in lines[:200] if d in l)
		if n >= 0.8 * min(len(lines), 200) and (best is None or n > best[1]):
			best = (d, n)
	if best is None:
		return None
	d = best[0]
	if d == ",":
		rows = list(csv.reader(io.StringIO("\n".join(lines))))
	else:
		rows = [l.split(d) for l in lines]
	return d, rows


def _letters_share(s):
	s = s.strip()
	return len(_LETTERS.findall(s)) / len(s) if s else 0.0


def table_pairs(text, keys):
	"""{key: text} from a table whose id column matches the recordings best, and the number of rows."""
	r = _rows(text)
	if not r:
		return {}, 0
	_d, rows = r
	width = max(len(x) for x in rows[:50])
	if width < 2:
		return {}, 0
	# the id column: the one whose values are recording names most often
	best_c, best_n = 0, -1
	for c in range(width):
		n = sum(1 for x in rows if len(x) > c and key_of(x[c]) in keys)
		if n > best_n:
			best_c, best_n = c, n
	if best_n <= 0:
		return {}, len(rows)
	# the text column: mostly letters and the longest; with several (LJSpeech: as written, then normalized) the last one,
	# where numbers are already words; harakat win for Arabic
	cands = []
	for c in range(width):
		if c == best_c:
			continue
		vals = [x[c] for x in rows[:300] if len(x) > c]
		if not vals:
			continue
		share = sum(_letters_share(v) for v in vals) / len(vals)
		avg = sum(len(v) for v in vals) / len(vals)
		har = sum(len(_HARAKA.findall(v)) for v in vals) / max(1, sum(len(_AR.findall(v)) for v in vals))
		if share > 0.4 and avg > 3:
			cands.append((har > 0.3, c, avg))
	if not cands:
		return {}, len(rows)
	top = max(a for _h, _c, a in cands)
	good = [x for x in cands if x[2] > 0.6 * top]
	text_c = max(good, key=lambda x: (x[0], x[1]))[1]
	out = {}
	real = [x for x in rows if len(x) > max(best_c, text_c)]
	for x in real:
		k = key_of(x[best_c])
		if k in keys and x[text_c].strip():
			out[k] = x[text_c].strip()
	if real and key_of(real[0][best_c]) not in keys:
		real = real[1:]          # a header ("file_name,text") is not a missing recording
	return out, len(real)


_JSON_AUDIO = ("audio_filepath", "audio", "file_name", "filename", "file", "path", "wav", "audio_path", "id")
_JSON_TEXT = ("text", "sentence", "transcript", "transcription", "normalized_text", "normalized", "label")


def json_pairs(text, keys):
	try:
		data = json.loads(text)
		if isinstance(data, list):
			entries = data
		elif isinstance(data, dict):
			entries = data.get("data") or data.get("items") or list(data.values())
		else:
			entries = []
	except ValueError:
		entries = []
		for l in text.splitlines():
			l = l.strip()
			if l.startswith("{"):
				try:
					entries.append(json.loads(l))
				except ValueError:
					pass
	out = {}
	for e in entries if isinstance(entries, list) else []:
		if not isinstance(e, dict):
			continue
		a = next((e[k] for k in _JSON_AUDIO if isinstance(e.get(k), str)), None)
		if a is None and isinstance(e.get("audio"), dict):
			a = e["audio"].get("path")
		t = next((e[k] for k in _JSON_TEXT if isinstance(e.get(k), str) and e[k].strip()), None)
		if a and t and key_of(a) in keys:
			out[key_of(a)] = t.strip()
	return out, len(entries) if isinstance(entries, list) else 0


def lines_pairs(text, keys):
	"""A plain list of sentences for recordings numbered in the same order (1-based or 0-based)."""
	lines = [l.strip() for l in text.splitlines() if l.strip()]
	nums = sorted(int(k) for k in keys if k.isdigit())
	if not lines or len(nums) < 0.5 * len(keys):
		return {}, len(lines)
	start = 0 if 0 in nums else 1
	out = {str(i): lines[i - start] for i in nums if 0 <= i - start < len(lines)}
	return out, len(lines)


# ---------------------------------------------------------------- lengths
def duration(path):
	"""(seconds, exact) from the file's header, without decoding; (None, False) when unknown."""
	low = path.lower()
	try:
		if low.endswith(".wav"):
			try:
				with wave.open(path) as w:
					return w.getnframes() / float(w.getframerate()), True
			except wave.Error:
				return _wav_any(path)
		if low.endswith(".flac"):
			with open(path, "rb") as f:
				h = f.read(42)
			if h[:4] == b"fLaC":
				x = int.from_bytes(h[18:26], "big")
				sr = x >> 44
				n = x & ((1 << 36) - 1)
				if sr:
					return n / float(sr), True
		if low.endswith(".mp3"):
			return _mp3(path)
	except Exception:
		pass
	return None, False


def _wav_any(path):
	"""WAV files the wave module refuses (32-bit float, extensible): sizes from the chunks."""
	with open(path, "rb") as f:
		d = f.read(1 << 16)
	if d[:4] != b"RIFF":
		return None, False
	i = 12
	rate = align = None
	while i + 8 <= len(d):
		cid, size = d[i:i + 4], struct.unpack("<I", d[i + 4:i + 8])[0]
		if cid == b"fmt ":
			_fmt, _ch, rate, _bps, align = struct.unpack("<HHIIH", d[i + 8:i + 22])
		elif cid == b"data" and rate and align:
			total = os.path.getsize(path) - (i + 8)
			return min(size, total) / float(align * rate), True
		i += 8 + size + (size & 1)
	return None, False


_MP3_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
_MP3_KBPS1 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
_MP3_KBPS2 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)


def _mp3(path):
	"""Length from the first frame (Xing/Info frame count when there is one, otherwise size / bitrate)."""
	size = os.path.getsize(path)
	with open(path, "rb") as f:
		d = f.read(16384)
	i = 0
	if d[:3] == b"ID3":
		i = 10 + ((d[6] & 0x7f) << 21 | (d[7] & 0x7f) << 14 | (d[8] & 0x7f) << 7 | (d[9] & 0x7f))
		with open(path, "rb") as f:
			f.seek(i)
			d = f.read(16384)
		size -= i
		i = 0
	while i + 4 < len(d):
		if d[i] == 0xFF and d[i + 1] & 0xE0 == 0xE0:
			ver = (d[i + 1] >> 3) & 3
			br = (d[i + 2] >> 4) & 15
			sri = (d[i + 2] >> 2) & 3
			if ver != 1 and 0 < br < 15 and sri < 3:
				sr = _MP3_RATES[ver][sri]
				kbps = (_MP3_KBPS1 if ver == 3 else _MP3_KBPS2)[br]
				spf = 1152 if ver == 3 else 576
				x = d.find(b"Xing", i, i + 64)
				if x < 0:
					x = d.find(b"Info", i, i + 64)
				if x >= 0 and d[x + 7] & 1:
					frames = struct.unpack(">I", d[x + 8:x + 12])[0]
					return frames * spf / float(sr), True
				return size * 8 / (kbps * 1000.0), False
		i += 1
	return None, False


# ---------------------------------------------------------------- the scan
def scan(paths, extract_dir, progress=None, cancelled=None):
	"""Find the recordings and their texts. progress(stage, done, total) is called now and then."""
	s = Scan()
	audio, texts = expand(paths, extract_dir, (lambda a, b: progress("unzip", a, b)) if progress else None, cancelled)
	s.audio = len(audio)
	if not audio:
		s.warnings.append("no recordings")
		return s
	by_key = {}
	dup = 0
	for a in audio:
		k = key_of(a)
		if k in by_key:
			dup += 1
		by_key[k] = a
	if dup:
		s.warnings.append("duplicate names: %d" % dup)
	keys = set(by_key)
	best = ({}, "", "", 0)          # pairs, how, file, rows
	# one text file per recording
	side = {}
	for k, a in by_key.items():
		stem = os.path.splitext(a)[0]
		for ext in SIDE_EXT:
			if os.path.isfile(stem + ext):
				t = read_text(stem + ext).strip()
				if t:
					side[k] = " ".join(t.split())
				break
	if side:
		best = (side, "sidecar", "", len(side))
	stems = {os.path.splitext(a)[0] for a in audio}
	texts = [t for t in texts if os.path.splitext(t)[0] not in stems and not t.lower().endswith((".normalized.txt", ".original.txt"))]
	for i, t in enumerate(sorted(texts, key=lambda p: (os.path.basename(p).lower() not in ("metadata.csv", "metadata.tsv", "metadata.txt"), len(p)))):
		if cancelled and cancelled():
			raise KeyboardInterrupt
		if progress:
			progress("read", i, len(texts))
		try:
			content = read_text(t)
		except OSError:
			continue
		low = t.lower()
		tries = []
		if low.endswith((".json", ".jsonl")):
			tries.append(("json",) + json_pairs(content, keys))
		else:
			tries.append(("table",) + table_pairs(content, keys))
			tries.append(("lines",) + lines_pairs(content, keys))
		for how, pairs, rows in tries:
			if len(pairs) > len(best[0]):
				best = (pairs, how, t, rows)
	pairs, s.how, s.transcript, rows = best
	for k in sorted(pairs, key=lambda k: (len(k), k)):
		s.items.append((by_key[k], " ".join(pairs[k].split())))
	s.unmatched_audio = [by_key[k] for k in sorted(keys - set(pairs))]
	s.unmatched_text = max(0, rows - len(pairs)) if s.how != "sidecar" else 0
	# lengths and the text's script
	ar_words = har_words = 0
	for i, (a, t) in enumerate(s.items):
		if progress and i % 200 == 0:
			progress("length", i, len(s.items))
		d, exact = duration(a)
		if d is None:
			s.unknown_length += 1
		else:
			s.seconds += d
			s.estimated |= not exact
		for w in t.split():
			if _AR.search(w):
				ar_words += 1
				if _HARAKA.search(w):
					har_words += 1
		if re.search("[A-Za-z]", t):
			s.latin = True
	s.arabic = ar_words > 0
	s.diacritized = har_words / float(ar_words) if ar_words else None
	return s
