# Fasih for SAPI5 programs (JAWS, book readers...): the speech host.
#
# fasih_sapi.dll (the SAPI5 voice that other programs load) starts this script with a Python of its own and talks to it
# through stdin/stdout. The script runs the very same Fasih driver that NVDA runs, from the installed add-on folder, with
# the user's own NVDA settings and dictionaries: whatever Fasih reads in NVDA it reads the same way here, and an update of
# the add-on reaches the SAPI5 voices too. Nothing of NVDA itself is needed: the few NVDA modules the driver imports are
# replaced below by small stand-ins.
#
# Requests (one JSON object per line on stdin):
#   {"op": "speak", "id": 1, "voice": "Jamal", "rate": 50, "volume": 100, "items": ["text", {"mark": 3}, {"chars": true}]}
#   {"op": "cancel"}       stops the current request
#   {"op": "voices"}       the installed voices
#   {"op": "quit"}
# Replies (stdout): one byte of type, 4 bytes of length (little endian), then the payload:
#   A  audio: 16-bit mono PCM at 24 kHz       M  a mark was reached (4 bytes, its number)
#   D  the request is over (4 bytes, its id)  J  JSON (the voices)       E  an error (text)
#
# Copyright Riad Assoum, GPL 2 like the rest of Fasih.

import json
import os
import struct
import sys
import threading
import time
import types

RATE_OUT = 24000
# settings that rewrite the voice files: NVDA's Fasih applies them, the host only reads the files
QUALITY = ("clarity", "breathiness", "sharpening", "consonantRepair", "modulationPostfilter")
ADDON = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.environ.get("FASIH_NVDA_CONFIG") or os.path.dirname(os.path.dirname(ADDON))
IDLE_EXIT = float(os.environ.get("FASIH_SAPI_IDLE", "300"))   # seconds without a request: the host exits (restarted on demand)

_out = sys.stdout.buffer
_out_lock = threading.Lock()
sys.stdout = sys.stderr       # a stray print() must never corrupt the audio stream


def send(kind, payload=b""):
	with _out_lock:
		_out.write(kind + struct.pack("<I", len(payload)) + payload)
		_out.flush()


def _log(*a):
	try:
		with open(os.path.join(os.environ.get("LOCALAPPDATA") or CONFIG, "Fasih", "sapi", "host.log"), "a", encoding="utf-8") as f:
			f.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
	except Exception:
		pass


# ---------- the NVDA modules the driver imports, as small stand-ins ----------

def _nvda_ini_settings():
	"""The [speech] > [[fasih]] section of the user's nvda.ini: Fasih's options as the user set them in NVDA."""
	out = {}
	try:
		lines = open(os.path.join(CONFIG, "nvda.ini"), encoding="utf-8-sig").read().splitlines()
	except OSError:
		return out
	sect = []
	for line in lines:
		s = line.strip()
		if s.startswith("["):
			depth = len(s) - len(s.lstrip("["))
			sect = sect[:depth - 1] + [s.strip("[]").strip()]
			continue
		if sect == ["speech", "fasih"] and "=" in s:
			k, v = s.split("=", 1)
			out[k.strip()] = v.strip().strip('"')
	return out


class _Log:
	def _w(self, level, msg, *a, **k):
		if k.get("exc_info"):
			import traceback
			msg = "%s\n%s" % (msg, traceback.format_exc())
		_log(level, msg)

	def error(self, msg, *a, **k): self._w("ERROR", msg, **k)
	def warning(self, msg, *a, **k): self._w("WARNING", msg, **k)
	def info(self, msg, *a, **k): pass
	def debug(self, msg, *a, **k): pass
	debugWarning = warning


class _Notify:
	def __init__(self):
		self.handler = None

	def notify(self, **kw):
		if self.handler:
			self.handler(**kw)


class _Setting:
	def __init__(self, id, *a, **k):
		self.id = id


class _SynthDriverBase:
	@classmethod
	def VoiceSetting(cls): return _Setting("voice")
	@classmethod
	def RateSetting(cls): return _Setting("rate")
	@classmethod
	def RateBoostSetting(cls): return _Setting("rateBoost")
	@classmethod
	def PitchSetting(cls): return _Setting("pitch")
	@classmethod
	def VolumeSetting(cls): return _Setting("volume")


class _VoiceInfo:
	def __init__(self, id, displayName, language=None):
		self.id, self.displayName, self.language = id, displayName, language


class _Command:
	def __init__(self, *a, **k):
		self.args = a
		for name, v in zip(self._fields, a):
			setattr(self, name, v)
		for name, v in k.items():
			setattr(self, name, v)


def _cmd(name, *fields):
	return type(name, (_Command,), {"_fields": fields})


CharacterModeCommand = _cmd("CharacterModeCommand", "state")
IndexCommand = _cmd("IndexCommand", "index")
LangChangeCommand = _cmd("LangChangeCommand", "lang")
PitchCommand = _cmd("PitchCommand", "offset")
RateCommand = _cmd("RateCommand", "offset")
VolumeCommand = _cmd("VolumeCommand", "offset")


def _xml(s):
	return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


class _SsmlConverter:
	"""What speechXml.SsmlConverter gives the driver, for what SAPI5 programs send: text, marks and spelled text."""

	def __init__(self, defaultLanguage):
		self.lang = defaultLanguage

	def convertToXml(self, items):
		out, chars = [], False
		for x in items:
			if isinstance(x, str):
				t = _xml(x)
				out.append('<say-as interpret-as="characters">%s</say-as>' % t if chars and t.strip() else t)
			elif isinstance(x, IndexCommand):
				out.append('<mark name="%d"/>' % x.index)
			elif isinstance(x, CharacterModeCommand):
				chars = x.state
		return '<speak xml:lang="%s">%s</speak>' % (_xml(self.lang or "ar").replace("_", "-"), "".join(out))


def _speechXml():
	m = types.ModuleType("speechXml")
	m.SsmlConverter = _SsmlConverter
	m.EncloseAllCommand = m.SetAttrCommand = m.DelAttrCommand = _Command
	m.toXmlLang = lambda l: l.replace("_", "-")
	return m


class _WavePlayer:
	"""nvwave.WavePlayer: the sound goes to the SAPI5 program, at 24 kHz whatever the voice's own rate."""

	def __init__(self, channels=1, samplesPerSec=24000, bitsPerSample=16, outputDevice=None, **k):
		self.rate = samplesPerSec
		self.state = None

	def feed(self, data, size=None, onDone=None):
		if size is not None:
			data = bytes(data[:size]) if not isinstance(data, bytes) else data[:size]
		if data:
			if self.rate != RATE_OUT:
				import audioop
				data, self.state = audioop.ratecv(bytes(data), 2, 1, self.rate, RATE_OUT, self.state)
			if _host.live():
				_host.audio += len(data)
				send(b"A", bytes(data))
		if onDone:
			onDone()

	def idle(self): pass
	def stop(self): self.state = None
	def pause(self, switch): pass
	def close(self): pass
	def sync(self): pass


class _Addon:
	def __init__(self, path):
		self.path = path
		self.name = os.path.basename(path)
		self.isPendingRemove = os.path.exists(os.path.join(path, "pendingRemove"))


def _running_addons():
	base = os.path.dirname(ADDON)
	for name in sorted(os.listdir(base)):
		p = os.path.join(base, name)
		if "." in name or not os.path.isfile(os.path.join(p, "manifest.ini")):
			continue        # fasih.pendingInstall and the like
		a = _Addon(p)
		if not a.isPendingRemove:
			yield a


def install_stand_ins():
	def mod(name, **attrs):
		m = types.ModuleType(name)
		m.__dict__.update(attrs)
		sys.modules[name] = m
		return m
	audio = {"outputDevice": "default"}
	mod("config", conf={"speech": audio, "audio": audio})
	mod("globalVars", appArgs=types.SimpleNamespace(configPath=CONFIG))
	mod("nvwave", WavePlayer=_WavePlayer)
	mod("logHandler", log=_Log())
	sys.modules["speechXml"] = _speechXml()
	mod("synthDriverHandler", SynthDriver=_SynthDriverBase, synthDoneSpeaking=_Notify(), synthIndexReached=_Notify(), VoiceInfo=_VoiceInfo)
	mod("speech")
	mod("speech.commands", CharacterModeCommand=CharacterModeCommand, IndexCommand=IndexCommand, LangChangeCommand=LangChangeCommand,
		PitchCommand=PitchCommand, RateCommand=RateCommand, VolumeCommand=VolumeCommand)
	sys.modules["speech"].commands = sys.modules["speech.commands"]
	mod("languageHandler", getLanguage=lambda: "ar")
	mod("autoSettingsUtils")
	mod("autoSettingsUtils.driverSetting", BooleanDriverSetting=_Setting, DriverSetting=_Setting, NumericDriverSetting=_Setting)
	mod("autoSettingsUtils.utils", StringParameterInfo=_VoiceInfo)
	mod("addonHandler", initTranslation=lambda: None, getRunningAddons=_running_addons)
	mod("addonAPIVersion", CURRENT=(2026, 1, 0))
	mod("buildVersion", version_year=2026)


# ---------- the host ----------

class Host:
	def __init__(self):
		self.lock = threading.Lock()
		self.current = None          # id of the request being spoken
		self.last = time.time()
		self.synth = None
		self.audio = 0
		self.request = None

	def live(self):
		return self.current is not None

	def start(self):
		install_stand_ins()
		sys.path.insert(0, os.path.join(ADDON, "synthDrivers"))
		import fasih
		lib = os.environ.get("FASIH_RHVOICE_LIB")
		if lib:
			fasih.getLibraryPaths = lambda: [lib]       # tests outside Windows
		sys.modules["synthDriverHandler"].synthIndexReached.handler = lambda synth=None, index=None, **k: (
			self.live() and send(b"M", struct.pack("<i", int(index))))
		self.fasih = fasih
		# The voice files belong to NVDA's Fasih: the host never rewrites them (NVDA may have them open, and rewriting
		# a voice while an engine uses it silenced it). Only a pack installed since NVDA last ran, which has no
		# voice.data yet, gets one.
		original = fasih._apply_quality

		def apply_missing(st, packs_only=False):
			missing = any(p and not os.path.isfile(os.path.join(vd, "24000", "voice.data"))
				for _n, vd, _v2, p in fasih._voice_dirs())
			return original(st, packs_only=True) if missing else False
		fasih._apply_quality = apply_missing
		self.synth = fasih.SynthDriver()
		# the user's own Fasih options from NVDA (secondary voice, diacritizer, emojis, case endings...); rate, volume and the
		# voice come from the SAPI5 program
		settings = _nvda_ini_settings()
		for k, v in settings.items():
			if k in QUALITY or k in ("voice", "rate", "volume") or not hasattr(self.synth, "_set_" + k):
				continue
			try:
				val = {"True": True, "False": False}.get(v, v)
				if isinstance(val, str) and val.lstrip("-").isdigit():
					val = int(val)
				getattr(self.synth, "_set_" + k)(val)
			except Exception:
				_log("cannot apply", k, v)

	def voices(self):
		out = []
		langs = getattr(self.synth, "_SynthDriver__voice_languages", {})
		for p in self.synth._arabic_voices():
			out.append({"name": p, "language": langs.get(p, "ar")})
		return out

	def queue(self):
		return self.synth._SynthDriver__tts_queue

	def fence(self, rid):
		def done():
			with self.lock:
				if self.current == rid:
					self.current = None
					req = self.request or {}
					text = "".join(x for x in req.get("items", []) if isinstance(x, str))
					if not self.audio and text.strip() and not req.get("cancelled"):
						_log("no sound: voice %r, %d characters: %r" % (req.get("voice"), len(text), text[:200]))
					send(b"D", struct.pack("<i", rid))
		return done

	def speak(self, req):
		s = self.synth
		voice = req.get("voice")
		if voice and voice != s._get_voice():
			s._set_voice(voice)
		s._set_rate(max(0, min(100, int(req.get("rate", 50)))))
		s._set_volume(max(0, min(100, int(req.get("volume", 100)))))
		if "pitch" in req:
			s._set_pitch(max(0, min(100, int(req["pitch"]))))
		seq = []
		for x in req.get("items", []):
			if isinstance(x, str):
				seq.append(x)
			elif "mark" in x:
				seq.append(IndexCommand(int(x["mark"])))
			elif "chars" in x:
				seq.append(CharacterModeCommand(bool(x["chars"])))
		rid = int(req.get("id", 0))
		with self.lock:
			self.current = rid
			self.audio = 0
			self.request = req
		s.speak(seq)
		self.queue().put(self.fence(rid))

	def cancel(self):
		with self.lock:
			rid = self.current
		if rid is not None:
			if self.request:
				self.request["cancelled"] = True
			self.synth.cancel()
			self.queue().put(self.fence(rid))

	def pending_update(self):
		"""NVDA is about to replace the add-on (an update waits for its restart): the host lets go of its files."""
		return os.path.exists(ADDON + ".pendingInstall") or os.path.exists(os.path.join(ADDON, "pendingRemove"))


_host = Host()


def _watch():
	while True:
		time.sleep(2)
		if _host.current is None and (time.time() - _host.last > IDLE_EXIT or _host.pending_update()):
			os._exit(0)


def main():
	if _host.pending_update():
		send(b"E", "Fasih is being updated: restart NVDA to finish.".encode("utf-8"))
		return 3
	try:
		_host.start()
	except Exception as e:
		import traceback
		_log("start failed", traceback.format_exc())
		send(b"E", ("Fasih could not start: %s" % e).encode("utf-8"))
		return 2
	send(b"J", json.dumps({"ready": True, "voices": _host.voices()}).encode("utf-8"))
	threading.Thread(target=_watch, daemon=True).start()
	for line in sys.stdin.buffer:
		_host.last = time.time()
		try:
			req = json.loads(line.decode("utf-8"))
		except ValueError:
			continue
		op = req.get("op")
		try:
			if op == "speak":
				_host.speak(req)
			elif op == "cancel":
				_host.cancel()
			elif op == "voices":
				send(b"J", json.dumps({"voices": _host.voices()}).encode("utf-8"))
			elif op == "quit":
				break
		except Exception as e:
			import traceback
			_log("request failed", traceback.format_exc())
			if op == "speak":
				with _host.lock:
					rid, _host.current = _host.current, None
				send(b"E", str(e).encode("utf-8"))
				send(b"D", struct.pack("<i", rid or 0))
	os._exit(0)      # the driver's threads are daemons; RHVoice is left to the OS


if __name__ == "__main__":
	sys.exit(main())
