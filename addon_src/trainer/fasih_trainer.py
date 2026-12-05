# Fasih voice trainer for NVDA (Tools > Fasih > Train a voice).
# Trains a compact or premium Fasih voice on the user's own computer from their recordings, the same way Fasih's own voices
# are trained. The training tools are Linux programs, so they run in a small Linux system of their own ("FasihTrainer")
# under the Windows Subsystem for Linux (WSL), which this module installs and drives:
#   1. WSL itself (once, with administrator rights, then a restart of Windows)
#   2. FasihTrainer: an Ubuntu base system imported into WSL, then setup.sh (compiler, Python libraries, Fasih's tools, engine)
#   3. a job: the recordings are found (corpus_scan.py), their texts diacritized if needed, then job.py trains the voice,
#      writing its progress to the job folder, which this dialog shows; the voice pack and a sample come out at the end.
# A job keeps running when the dialog or NVDA is closed (it is its own Windows process) and continues where it stopped
# when it is started again. Author: Riad Assoum (Fasih), GPL-3.0.

import ctypes
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time

import wx
import ui
import addonHandler
import gui
from gui.message import messageBox
from logHandler import log

try:
	addonHandler.initTranslation()
except Exception:
	pass
try:
	_
except NameError:
	def _(text):
		return text

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in __import__("sys").path:
	__import__("sys").path.insert(0, HERE)
import corpus_scan  # noqa: E402

DISTRO = "FasihTrainer"
UBUNTU_BASE = "https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/"
ROOT = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Fasih", "Trainer")
JOBS = os.path.join(ROOT, "jobs")
NO_WINDOW = 0x08000000
NEW_GROUP = 0x00000200
BREAKAWAY = 0x01000000

LANGS = [("Arabic", _("Arabic")), ("English", _("English")), ("French", _("French")), ("ArabicEnglish", _("Arabic and English (one bilingual voice)"))]
QUALITIES = [("compact", _("Compact (statistical voice, a few megabytes; two hours of recordings or more)")),
             ("premium", _("Premium (made of the real recordings, about 20 MB per hour; five hours or more, ten is better)"))]
LICENSES = [_("My own recordings, shared under CC BY 4.0"), "CC BY 4.0", "CC BY-SA 4.0", _("CC0 (public domain)"),
            _("Personal, non-commercial use only")]


# the stages of job.py and the steps of setup.sh, in the interface's language
STAGE_NAMES = {
	"prepare": _("preparing the recordings"), "corpus": _("converting the recordings to 24 kHz"), "labels": _("reading the texts (labels)"),
	"features": _("measuring pitch and spectrum"), "spectrum": _("detailed spectrum"), "alignment": _("aligning the texts with the recordings"),
	"train1": _("training the models, first round"), "train2": _("training the models, second round"), "refine": _("refining duration and pitch"),
	"write": _("writing the voice and its quality settings"), "pack": _("packing the voice and recording its sample"),
	"units": _("building the unit database"), "marks": _("pitch marks"), "models": _("duration, pitch and spectrum models"),
	"audio": _("compressing the audio (Opus)"), "prune": _("removing the units the voice never uses"),
}
SETUP_STEPS = {1: _("system packages (compiler, Python, git)"), 2: _("Python libraries (numpy, scipy, numba, pyworld...)"),
               3: _("Fasih's training tools"), 4: _("the speech engine and its training tools (this takes a while)"), 5: _("ready")}


def fasih_version():
	try:
		return addonHandler.getCodeAddon().version.split("-")[0]
	except Exception:
		return "main"


def to_linux(path):
	"""C:\\Users\\x -> /mnt/c/Users/x (FasihTrainer keeps WSL's default mount point)."""
	path = os.path.abspath(path)
	m = re.match(r"^([A-Za-z]):[\\/](.*)$", path)
	if not m:
		raise ValueError(_("{path} is not on a drive of this computer.").format(path=path))
	return "/mnt/%s/%s" % (m.group(1).lower(), m.group(2).replace("\\", "/"))


def _fmt_duration(sec):
	sec = int(sec or 0)
	h, m = sec // 3600, (sec % 3600) // 60
	if h:
		# Translators: a duration, e.g. "3 h 05 min"
		return _("{h} h {m:02d} min").format(h=h, m=m)
	if m:
		return _("{m} min").format(m=m)
	return _("less than a minute")


# ================================================================== WSL
def _wsl_exe():
	root = os.environ.get("SystemRoot", r"C:\Windows")
	# a 32-bit NVDA (before 2026.1) sees SysWOW64 as System32, which has no wsl.exe; Sysnative is the real one
	for d in ("Sysnative", "System32"):
		p = os.path.join(root, d, "wsl.exe")
		if os.path.exists(p):
			return p
	return os.path.join(root, "System32", "wsl.exe")


class Wsl:
	exe = _wsl_exe()

	@classmethod
	def run(cls, args, timeout=60, input=None):
		env = dict(os.environ, WSL_UTF8="1")
		try:
			p = subprocess.run([cls.exe] + args, capture_output=True, timeout=timeout, env=env, creationflags=NO_WINDOW, input=input)
		except (OSError, subprocess.TimeoutExpired) as e:
			return -1, str(e)
		out = p.stdout + p.stderr
		text = out.decode("utf-16-le", "replace") if out[1:2] == b"\0" else out.decode("utf-8", "replace")
		return p.returncode, text.replace("\0", "").strip()

	@classmethod
	def linux(cls, command, timeout=120):
		return cls.run(["-d", DISTRO, "-u", "root", "--", "bash", "-c", command], timeout=timeout)

	@classmethod
	def state(cls):
		"""("no_wsl" | "no_distro" | "not_ready" | "ready", detail)"""
		if not os.path.exists(cls.exe):
			return "no_wsl", ""
		rc, out = cls.run(["--status"], timeout=30)
		if rc != 0 and ("not installed" in out.lower() or "--install" in out):
			return "no_wsl", out
		rc, out = cls.run(["-l", "-q"], timeout=30)
		if rc != 0 and "--install" in out:
			return "no_wsl", out
		if DISTRO.lower() not in [l.strip().lower() for l in out.splitlines()]:
			return "no_distro", ""
		rc, out = cls.linux("cat /opt/fasih/ready 2>/dev/null", timeout=90)
		if rc == 0 and out.strip():
			return "ready", out.strip().splitlines()[-1]
		return "not_ready", out

	@classmethod
	def install_wsl(cls):
		"""Windows asks for administrator rights; returns the installer's exit code once it has finished (None if refused)."""
		class SEI(ctypes.Structure):
			_fields_ = [("cbSize", ctypes.c_ulong), ("fMask", ctypes.c_ulong), ("hwnd", ctypes.c_void_p), ("lpVerb", ctypes.c_wchar_p),
			            ("lpFile", ctypes.c_wchar_p), ("lpParameters", ctypes.c_wchar_p), ("lpDirectory", ctypes.c_wchar_p),
			            ("nShow", ctypes.c_int), ("hInstApp", ctypes.c_void_p), ("lpIDList", ctypes.c_void_p), ("lpClass", ctypes.c_wchar_p),
			            ("hkeyClass", ctypes.c_void_p), ("dwHotKey", ctypes.c_ulong), ("hIcon", ctypes.c_void_p), ("hProcess", ctypes.c_void_p)]
		sei = SEI()
		sei.cbSize = ctypes.sizeof(SEI)
		sei.fMask = 0x40                     # SEE_MASK_NOCLOSEPROCESS
		sei.lpVerb, sei.lpFile, sei.lpParameters, sei.nShow = "runas", cls.exe, "--install --no-distribution", 1
		if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)) or not sei.hProcess:
			return None
		ctypes.windll.kernel32.WaitForSingleObject(ctypes.c_void_p(sei.hProcess), 0xFFFFFFFF)
		code = ctypes.c_ulong()
		ctypes.windll.kernel32.GetExitCodeProcess(ctypes.c_void_p(sei.hProcess), ctypes.byref(code))
		ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(sei.hProcess))
		return code.value

	@classmethod
	def import_distro(cls, status, cancelled):
		"""Downloads Ubuntu's minimal base system (about 30 MB, checked against Ubuntu's SHA256SUMS) and imports it as FasihTrainer."""
		import requests
		os.makedirs(ROOT, exist_ok=True)
		status(_("Looking for Ubuntu's base system..."))
		sums = requests.get(UBUNTU_BASE + "SHA256SUMS", timeout=30).text
		files = re.findall(r"^([0-9a-f]{64}) \*?(ubuntu-base-24\.04(?:\.(\d+))?-base-amd64\.tar\.gz)$", sums, re.M)
		if not files:
			raise RuntimeError(_("Ubuntu's base system was not found."))
		sha, name, _p = max(files, key=lambda f: int(f[2] or 0))
		tgz = os.path.join(ROOT, name)
		h = hashlib.sha256()
		with requests.get(UBUNTU_BASE + name, stream=True, timeout=(15, 60)) as r:
			r.raise_for_status()
			total = int(r.headers.get("Content-Length", 0)) or None
			done = 0
			with open(tgz, "wb") as f:
				for chunk in r.iter_content(1 << 16):
					if cancelled():
						raise KeyboardInterrupt
					f.write(chunk)
					h.update(chunk)
					done += len(chunk)
					if total:
						status(_("Downloading Ubuntu's base system: {pct}%").format(pct=done * 100 // total))
		if h.hexdigest() != sha:
			os.remove(tgz)
			raise RuntimeError(_("The download is damaged (checksum mismatch). Try again."))
		status(_("Unpacking..."))
		tar = tgz[:-3]
		with gzip.open(tgz, "rb") as src, open(tar, "wb") as dst:
			shutil.copyfileobj(src, dst, 1 << 20)
		os.remove(tgz)
		target = os.path.join(ROOT, "system")
		os.makedirs(target, exist_ok=True)
		status(_("Installing the trainer's Linux system..."))
		rc, out = cls.run(["--import", DISTRO, target, tar, "--version", "2"], timeout=900)
		if rc != 0:
			# WSL 2 needs virtualization; WSL 1 does not, and is enough for training (somewhat slower)
			log.warning("Fasih trainer: WSL 2 import failed (%s), trying WSL 1" % out)
			rc, out = cls.run(["--import", DISTRO, target, tar, "--version", "1"], timeout=900)
		os.remove(tar)
		if rc != 0:
			raise RuntimeError(out or _("WSL could not install the trainer's system."))

	@classmethod
	def setup(cls, line_cb):
		"""Runs setup.sh; line_cb(line) for each line it prints. Returns the Popen."""
		p = subprocess.Popen([cls.exe, "-d", DISTRO, "-u", "root", "--", "bash", to_linux(os.path.join(HERE, "setup.sh")), fasih_version()],
		                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW, env=dict(os.environ, WSL_UTF8="1"))

		def reader():
			for raw in iter(p.stdout.readline, b""):
				line_cb(raw.decode("utf-8", "replace").rstrip())
			p.wait()
			line_cb(None)
		threading.Thread(target=reader, daemon=True).start()
		return p

	@classmethod
	def start_job(cls, job_dir):
		"""job.py as a Windows process of its own: it goes on when NVDA or this dialog is closed."""
		args = [cls.exe, "-d", DISTRO, "-u", "root", "--", "/opt/fasih/venv/bin/python3", to_linux(os.path.join(HERE, "job.py")), to_linux(job_dir)]
		for flags in (NO_WINDOW | NEW_GROUP | BREAKAWAY, NO_WINDOW | NEW_GROUP):
			try:
				return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
			except OSError:
				continue
		raise RuntimeError(_("The training could not be started."))


# ================================================================== jobs
class Job:
	def __init__(self, path):
		self.path = path

	@property
	def id(self):
		return os.path.basename(self.path)

	@property
	def cfg(self):
		try:
			with open(os.path.join(self.path, "job.json"), encoding="utf-8") as f:
				return json.load(f)
		except (OSError, ValueError):
			return {}

	def status(self):
		try:
			with open(os.path.join(self.path, "status.json"), encoding="utf-8") as f:
				st = json.load(f)
		except (OSError, ValueError):
			return {"state": "new"}
		if st.get("state") == "running" and time.time() - st.get("heartbeat", 0) > 90:
			st["state"] = "interrupted"         # the computer was turned off, or WSL stopped it
		return st

	def running(self):
		return self.status().get("state") == "running"

	def pack(self):
		st = self.status()
		p = os.path.join(self.path, st.get("pack", "")) if st.get("pack") else None
		return p if p and os.path.isfile(p) else None

	def sample(self):
		p = os.path.join(self.path, "sample.wav")
		return p if os.path.isfile(p) else None

	def stop(self):
		open(os.path.join(self.path, "cancel"), "w").close()

	def start(self):
		for f in ("cancel",):
			try:
				os.remove(os.path.join(self.path, f))
			except OSError:
				pass
		Wsl.start_job(self.path)

	def describe(self):
		c, st = self.cfg, self.status()
		state = {"new": _("not started"), "running": _("training"), "stopped": _("stopped"), "interrupted": _("interrupted"),
		         "failed": _("failed"), "done": _("ready")}.get(st.get("state"), st.get("state", ""))
		if st.get("state") == "running":
			state += " %d%%" % int(100 * st.get("progress", 0))
		q = _("premium") if c.get("quality") == "premium" else _("compact")
		return "%s (%s, %s): %s" % (c.get("name", self.id), dict(LANGS).get(c.get("language"), ""), q, state)


def list_jobs():
	try:
		return sorted((Job(os.path.join(JOBS, d)) for d in os.listdir(JOBS) if os.path.isfile(os.path.join(JOBS, d, "job.json"))),
		              key=lambda j: -os.path.getmtime(os.path.join(j.path, "job.json")))
	except OSError:
		return []


def sample_text(lang, name, name_ar):
	ar = name_ar or name
	if lang == "Arabic":
		return "مَرْحَبًا، أَنَا %s، صَوْتٌ جَدِيدٌ مِنْ أَصْوَاتِ فَصِيحٍ. يُسْعِدُنِي أَنْ أَقْرَأَ لَكَ مَا تَشَاءُ." % ar
	if lang == "English":
		return "Hello, I'm %s, a new Fasih voice. I'm happy to read anything you like." % name
	if lang == "French":
		return "Bonjour, je m'appelle %s, une nouvelle voix de Fasih. Je lis volontiers tout ce que vous voulez." % name
	return "مَرْحَبًا، أَنَا %s، صَوْتٌ جَدِيدٌ مِنْ أَصْوَاتِ فَصِيحٍ. And I can read English too: hello, I'm %s." % (ar, name)


def _fasih_module(name):
	import importlib
	return importlib.import_module("synthDrivers.fasih." + name)


def prepare_spoken(text, lang):
	"""The text the way Fasih prepares it before the engine reads it (diacritization, numbers, liaison...)."""
	try:
		if lang in ("Arabic", "ArabicEnglish"):
			return _fasih_module("arabic_pipeline").process(text, diacritize=True)
		if lang == "English":
			return _fasih_module("en_prep").prepare(text)
		if lang == "French":
			return _fasih_module("fr_prep").prepare(text)
	except Exception:
		log.debugWarning("Fasih trainer: text not prepared", exc_info=True)
	return text


def diacritize(text):
	try:
		T = _fasih_module("arabic.ar_tashkeel")
		d = T.diacritize_strict(text, backend="rawi_barq")
		return d if d and d.strip() else text
	except Exception:
		log.debugWarning("Fasih trainer: diacritization failed", exc_info=True)
		return text


# ================================================================== the dialog
class TrainerDialog(wx.Dialog):
	"""A few steps (Back / Next), then the training with its progress. Each step starts with an explanation box,
	which gets the focus, so the step is read; Tab goes to its controls."""

	def __init__(self, parent):
		super().__init__(parent, title=_("Fasih voice trainer"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.scan = None
		self.paths = []
		self.job = None
		self.setup_proc = None
		self._busy = False
		self._cancel = threading.Event()
		self._last_stage = None
		self.sysState = "unknown"
		self.mode = None
		self.book = wx.Simplebook(self)
		self.pages = []
		for make in (self._page_start, self._page_voice, self._page_recordings, self._page_names, self._page_summary, self._page_progress):
			p = wx.Panel(self.book)
			p.SetSizer(wx.BoxSizer(wx.VERTICAL))
			make(p)
			self.book.AddPage(p, "")
			self.pages.append(p)
		buttons = wx.BoxSizer(wx.HORIZONTAL)
		self.backBtn = wx.Button(self, label=_("< &Back"))
		self.nextBtn = wx.Button(self, label=_("&Next >"))
		self.closeBtn = wx.Button(self, wx.ID_CLOSE, _("Cl&ose"))
		for b in (self.backBtn, self.nextBtn, self.closeBtn):
			buttons.Add(b, 0, wx.ALL, 4)
		self.backBtn.Bind(wx.EVT_BUTTON, lambda e: self.go(self.book.GetSelection() - 1))
		self.nextBtn.Bind(wx.EVT_BUTTON, self.onNext)
		self.closeBtn.Bind(wx.EVT_BUTTON, lambda e: self.Close())
		self.Bind(wx.EVT_CLOSE, self.onClose)
		self.SetEscapeId(wx.ID_CLOSE)
		main = wx.BoxSizer(wx.VERTICAL)
		main.Add(self.book, 1, wx.EXPAND | wx.ALL, 6)
		main.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 4)
		self.SetSizer(main)
		self.SetSize((760, 640))
		self.timer = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, self.onTimer, self.timer)
		self.CentreOnScreen()
		self.go(0)
		self.checkSystem()

	# ---------------------------------------------------------- helpers
	def _explain(self, page, text, lines=7):
		page.GetSizer().Add(wx.StaticText(page, label=_("About this step:")), 0, wx.LEFT | wx.TOP, 6)
		box = wx.TextCtrl(page, value=text, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2, size=(-1, lines * 18))
		page.GetSizer().Add(box, 0, wx.EXPAND | wx.ALL, 6)
		page.explain = box
		return box

	def _labelled(self, page, text, ctrl, sizer=None):
		s = sizer or page.GetSizer()
		s.Add(wx.StaticText(page, label=text), 0, wx.LEFT | wx.TOP, 6)
		s.Add(ctrl, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
		return ctrl

	def go(self, i):
		i = max(0, min(i, len(self.pages) - 1))
		self.book.SetSelection(i)
		titles = [_("Start"), _("The voice"), _("Recordings"), _("Name and details"), _("Summary"), _("Training")]
		self.SetTitle(_("Fasih voice trainer: step {n} of {t}, {name}").format(n=i + 1, t=len(titles), name=titles[i]))
		self.backBtn.Show(0 < i < 5)
		self.nextBtn.Show(0 < i < 4)
		self.nextBtn.SetLabel(_("&Next >"))
		if i == 4:
			self.refreshSummary()
		self.Layout()
		wx.CallAfter(self.pages[i].explain.SetFocus)

	def onNext(self, evt):
		i = self.book.GetSelection()
		msg = self.validate(i)
		if msg:
			messageBox(msg, _("Fasih voice trainer"), wx.OK | wx.ICON_WARNING, self)
			return
		self.go(i + 1)

	def validate(self, i):
		if i == 2:
			if self._busy:
				return _("Wait until the recordings have been checked.")
			if not self.scan or not self.scan.items:
				return _("Choose the recordings first: a folder, a zip file, or the audio files with their text file.")
		if i == 3:
			name = self.nameEn.GetValue().strip()
			if not re.fullmatch(r"[A-Za-z][A-Za-z0-9 _-]{1,30}", name):
				return _("Write the voice's name in Latin letters (2 to 31 letters, digits, spaces or hyphens), for example Bassam.")
			if any(j.cfg.get("name", "").lower() == name.lower() and j.cfg.get("quality") == self.qualityKey() and j.status().get("state") != "done" for j in list_jobs()):
				return _("A voice named {name} is already being trained. Continue it from the first step, or choose another name.").format(name=name)
			if self.official.GetValue():
				missing = [label for ctrl, label in ((self.author, _("your name")), (self.source, _("where the recordings come from")),
				           (self.licence, _("the licence")), (self.descEn, _("the English description"))) if not ctrl.GetValue().strip()]
				if missing:
					return _("To submit the voice as an official Fasih voice, also fill in: {list}.").format(list=", ".join(missing))
		return None

	# ---------------------------------------------------------- page 1: start
	def _page_start(self, p):
		self._explain(p, _(
			"The trainer makes a new Fasih voice from recordings of one speaker, on this computer, exactly the way Fasih's own voices are made. "
			"You choose the language, the quality and the recordings, give the voice a name, and the trainer does the rest: it prepares the recordings, "
			"trains the voice, packs it and records a sample of it saying its name. Then you can install it in Fasih, keep it for yourself, or submit it "
			"to become an official Fasih voice.\n\n"
			"What it needs:\n"
			"- Windows 10 or 11 with the Windows Subsystem for Linux (WSL). The trainer installs it if needed (once, with administrator rights and a restart).\n"
			"- An internet connection for the first setup (about 1.5 GB to download), and about 10 GB of free disk space plus three times the size of the recordings.\n"
			"- Time: a compact voice takes many hours (often a night or more), a premium voice one to a few hours. The computer must stay on; "
			"the trainer keeps it awake while NVDA runs. You can close this window and even NVDA: the training goes on, and you can come back here to follow it.\n"
			"- Recordings of one speaker: at least two hours for a compact voice, five or more for a premium one. Each recording needs its text."), lines=12)
		s = p.GetSizer()
		self.systemText = self._labelled(p, _("The trainer on this computer:"), wx.TextCtrl(p, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 60)))
		row = wx.BoxSizer(wx.HORIZONTAL)
		self.setupBtn = wx.Button(p, label=_("&Set up the trainer"))
		self.setupBtn.Bind(wx.EVT_BUTTON, self.onSetup)
		row.Add(self.setupBtn, 0, wx.ALL, 4)
		s.Add(row, 0, wx.LEFT, 2)
		self.jobList = self._labelled(p, _("&Voices trained or in training:"), wx.ListBox(p, size=(-1, 110)))
		row = wx.BoxSizer(wx.HORIZONTAL)
		self.newBtn = wx.Button(p, label=_("&Train a new voice..."))
		self.openBtn = wx.Button(p, label=_("&Open the selected voice"))
		self.deleteBtn = wx.Button(p, label=_("&Delete the selected voice"))
		for b in (self.newBtn, self.openBtn, self.deleteBtn):
			row.Add(b, 0, wx.ALL, 4)
		s.Add(row, 0, wx.LEFT, 2)
		self.newBtn.Bind(wx.EVT_BUTTON, lambda e: self.go(1))
		self.openBtn.Bind(wx.EVT_BUTTON, self.onOpenJob)
		self.deleteBtn.Bind(wx.EVT_BUTTON, self.onDeleteJob)
		self.jobList.Bind(wx.EVT_LISTBOX_DCLICK, self.onOpenJob)
		self.refreshJobs()

	def refreshJobs(self):
		self.jobs = list_jobs()
		self.jobList.Set([j.describe() for j in self.jobs] or [_("(none yet)")])
		self.jobList.SetSelection(0)
		has = bool(self.jobs)
		self.openBtn.Enable(has)
		self.deleteBtn.Enable(has)

	def checkSystem(self):
		self.systemText.SetValue(_("Checking..."))
		self.setupBtn.Disable()
		self.newBtn.Disable()

		def work():
			try:
				st = Wsl.state()
			except Exception as e:
				st = ("error", str(e))
			wx.CallAfter(self._systemChecked, st)
		threading.Thread(target=work, daemon=True).start()

	def _systemChecked(self, st):
		if not self:
			return
		self.sysState, detail = st
		texts = {
			"no_wsl": _("The Windows Subsystem for Linux (WSL) is not installed. Set up the trainer to install it: Windows asks for administrator rights, then the computer must restart. Then come back here and set up the trainer again."),
			"no_distro": _("WSL is installed. The trainer's own Linux system is not set up yet: set up the trainer (about 1.5 GB to download, 20 to 40 minutes)."),
			"not_ready": _("The trainer's setup has not finished. Set up the trainer again: it continues where it stopped."),
			"ready": _("The trainer is ready (Fasih's training tools {v}).").format(v=detail),
			"error": _("WSL could not be checked: {e}").format(e=detail),
		}
		text = texts.get(self.sysState, detail)
		if self.sysState == "ready" and detail != fasih_version():
			text += " " + _("Set up the trainer again to update its tools to Fasih {v}.").format(v=fasih_version())
		self.systemText.SetValue(text)
		self.setupBtn.SetLabel(_("&Update the trainer") if self.sysState == "ready" else _("&Set up the trainer"))
		self.setupBtn.Enable()
		self.newBtn.Enable(self.sysState == "ready")

	def onSetup(self, evt):
		if self.sysState == "no_wsl":
			if messageBox(_("Windows will ask for administrator rights to install the Windows Subsystem for Linux. When it has finished, restart the computer, "
			                "then open the trainer again and choose Set up the trainer. Install WSL now?"), _("Fasih voice trainer"), wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
				return
			self.systemText.SetValue(_("Installing WSL... Answer Windows' question about administrator rights."))
			self.setupBtn.Disable()

			def work():
				code = Wsl.install_wsl()
				wx.CallAfter(self._wslInstalled, code)
			threading.Thread(target=work, daemon=True).start()
			return
		self.go(5)
		self.progressMode("setup")
		self._cancel.clear()
		self.setupLines = []

		def status(text):
			wx.CallAfter(self.setStatus, text)

		def work():
			try:
				if self.sysState == "no_distro":
					Wsl.import_distro(status, self._cancel.is_set)
				wx.CallAfter(self._runSetup)
			except KeyboardInterrupt:
				wx.CallAfter(self._setupFinished, False, _("The setup was stopped."))
			except Exception as e:
				log.error("Fasih trainer: system install failed", exc_info=True)
				msg = str(e)
				if "virtual" in msg.lower() or "0x80370102" in msg:
					msg += "\n" + _("Virtualization may be turned off in the computer's firmware (BIOS/UEFI) settings.")
				wx.CallAfter(self._setupFinished, False, msg)
		threading.Thread(target=work, daemon=True).start()

	def _wslInstalled(self, code):
		if not self:
			return
		if code is None:
			self.systemText.SetValue(_("WSL was not installed (administrator rights were refused)."))
		elif code == 0:
			self.systemText.SetValue(_("WSL is installed. Restart the computer, then open the trainer again and choose Set up the trainer."))
			messageBox(_("WSL is installed. Restart the computer, then open Tools > Fasih > Train a voice again and choose Set up the trainer."),
			           _("Fasih voice trainer"), wx.OK | wx.ICON_INFORMATION, self)
		else:
			self.systemText.SetValue(_("The WSL installer ended with error {code}. Restart the computer and try again.").format(code=code))
		self.setupBtn.Enable()

	STEPS = 4

	def _runSetup(self):
		self.setStatus(_("Setting up the trainer..."))
		self.setupStart = time.time()

		def line(text):
			wx.CallAfter(self._setupLine, text)
		try:
			self.setup_proc = Wsl.setup(line)
		except Exception as e:
			self._setupFinished(False, str(e))

	def _setupLine(self, text):
		if not self:
			return
		if text is None:
			rc = self.setup_proc.returncode if self.setup_proc else -1
			self.setup_proc = None
			err = next((l[6:] for l in reversed(self.setupLines) if l.startswith("ERROR ")), "")
			if self._cancel.is_set():
				self._setupFinished(False, _("The setup was stopped. Set up the trainer again to continue."))
			elif rc == 0:
				self._setupFinished(True, _("The trainer is ready."))
			else:
				tail = "\n".join(l for l in self.setupLines[-8:])
				self._setupFinished(False, (err or _("The setup failed (error {rc}).").format(rc=rc)) + "\n\n" + tail)
			return
		self.setupLines.append(text)
		if len(self.setupLines) > 400:
			del self.setupLines[:100]
		with open(os.path.join(ROOT, "setup.log"), "a", encoding="utf-8") as f:
			f.write(text + "\n")
		m = re.match(r"STEP (\d+) (.*)", text)
		if m:
			n = int(m.group(1))
			self.setupStep = (n, SETUP_STEPS.get(n, m.group(2)))
			self.gauge.SetValue(min(100, (n - 1) * 100 // self.STEPS))
			if self.IsActive():
				ui.message(self.setupStep[1])
		step = getattr(self, "setupStep", (1, ""))
		detail = text[7:] if text.startswith("DETAIL ") else ""
		self.setStatus(_("Setting up the trainer: step {n} of {t}, {what}\nTime so far: {spent}\n{detail}").format(
			n=min(step[0], self.STEPS), t=self.STEPS, what=step[1], spent=_fmt_duration(time.time() - self.setupStart), detail=detail[:200]))

	def _setupFinished(self, ok, msg):
		if not self:
			return
		self.setStatus(msg)
		self.gauge.SetValue(100 if ok else self.gauge.GetValue())
		self.progressMode("setup_done")
		ui.message(msg.split("\n")[0])
		self.checkSystem()
		self.refreshJobs()

	def onOpenJob(self, evt):
		i = self.jobList.GetSelection()
		if not self.jobs or i < 0:
			return
		self.job = self.jobs[i]
		self.go(5)
		self.progressMode("job")
		self.onTimer()
		self.timer.Start(2000)

	def onDeleteJob(self, evt):
		i = self.jobList.GetSelection()
		if not self.jobs or i < 0:
			return
		j = self.jobs[i]
		if j.running():
			messageBox(_("Stop the training first."), _("Fasih voice trainer"), wx.OK | wx.ICON_WARNING, self)
			return
		if messageBox(_("Delete {name}: its training work and its files (the voice pack and sample too, unless you have kept a copy)?").format(name=j.cfg.get("name", j.id)),
		              _("Fasih voice trainer"), wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
			return
		Wsl.linux("rm -rf /root/fasih-jobs/%s" % re.sub(r"[^\w.-]", "", j.id), timeout=600)
		shutil.rmtree(j.path, ignore_errors=True)
		self.refreshJobs()

	# ---------------------------------------------------------- page 2: language, quality, gender
	def _page_voice(self, p):
		self._explain(p, _(
			"Choose the voice's language, its quality and the speaker's gender.\n\n"
			"Language: the language of the recordings. A bilingual voice is one Arabic voice that also reads English itself, in the same breath, "
			"from recordings that mix both languages (Fasih's bilingual recording script).\n\n"
			"Quality: a compact voice is a statistical voice (like most of Fasih's voices): small, smooth and steady, and fine with two hours of recordings. "
			"A premium voice is made of pieces of the real recordings: it sounds exactly like the speaker, but needs more recordings (five hours or more) "
			"and is larger. You can train both from the same recordings, one after the other.\n\n"
			"Gender sets the pitch range the trainer looks for."), lines=10)
		s = p.GetSizer()
		self.lang = wx.RadioBox(p, label=_("&Language"), choices=[l for _k, l in LANGS], majorDimension=1, style=wx.RA_SPECIFY_COLS)
		self.quality = wx.RadioBox(p, label=_("&Quality"), choices=[l for _k, l in QUALITIES], majorDimension=1, style=wx.RA_SPECIFY_COLS)
		self.gender = wx.RadioBox(p, label=_("Speaker's &gender"), choices=[_("Male"), _("Female")], majorDimension=2, style=wx.RA_SPECIFY_COLS)
		for c in (self.lang, self.quality, self.gender):
			s.Add(c, 0, wx.EXPAND | wx.ALL, 6)
		self.lang.Bind(wx.EVT_RADIOBOX, lambda e: self.updateSample())

	def langKey(self):
		return LANGS[self.lang.GetSelection()][0]

	def qualityKey(self):
		return QUALITIES[self.quality.GetSelection()][0]

	# ---------------------------------------------------------- page 3: recordings
	def _page_recordings(self, p):
		self._explain(p, _(
			"Choose the recordings and their texts. You can pick a whole folder, a zip file, or the audio files together with their text file; "
			"the trainer finds out by itself how they belong together:\n"
			"- a table of file names and texts, such as metadata.csv (\"name|text\" or \"name,text\", with or without a header; LJSpeech, "
			"Fasih's numbered recording script \"00001|text\", Hugging Face audio folders), a .tsv or .txt file;\n"
			"- a JSON or JSON Lines file with an audio path and a text for each recording;\n"
			"- a text file next to each recording, with the same name (name.wav and name.txt);\n"
			"- a plain list of sentences, one per line, with recordings numbered in the same order (1.wav is the first line).\n"
			"Audio can be WAV, FLAC, MP3, OGG or Opus, at any sample rate, mono or stereo. Recordings longer than 40 seconds are left out.\n"
			"Arabic text should be fully diacritized. If it is not, the trainer can diacritize it with Rawi and Barq, as Fasih does when it reads."), lines=11)
		s = p.GetSizer()
		row = wx.BoxSizer(wx.HORIZONTAL)
		b1 = wx.Button(p, label=_("Choose a &folder..."))
		b2 = wx.Button(p, label=_("Choose a &zip file or files..."))
		b3 = wx.Button(p, label=_("C&lear"))
		for b in (b1, b2, b3):
			row.Add(b, 0, wx.ALL, 4)
		s.Add(row, 0, wx.LEFT, 2)
		b1.Bind(wx.EVT_BUTTON, self.onFolder)
		b2.Bind(wx.EVT_BUTTON, self.onFiles)
		b3.Bind(wx.EVT_BUTTON, lambda e: self.setPaths([]))
		self.scanText = self._labelled(p, _("What the trainer &found:"), wx.TextCtrl(p, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 170)))
		self.diacBox = wx.CheckBox(p, label=_("&Diacritize the texts that are not diacritized (Rawi + Barq), recommended"))
		self.diacBox.SetValue(True)
		s.Add(self.diacBox, 0, wx.ALL, 6)
		self.diacBox.Hide()

	def onFolder(self, evt):
		with wx.DirDialog(self, _("Folder with the recordings and their texts")) as d:
			if d.ShowModal() == wx.ID_OK:
				self.setPaths(self.paths + [d.GetPath()])

	def onFiles(self, evt):
		wild = _("Recordings, texts and zip files") + " (*.zip;*.wav;*.flac;*.mp3;*.ogg;*.opus;*.csv;*.tsv;*.txt;*.json;*.jsonl)|*.zip;*.wav;*.flac;*.mp3;*.ogg;*.opus;*.csv;*.tsv;*.txt;*.json;*.jsonl|" + _("All files") + " (*.*)|*.*"
		with wx.FileDialog(self, _("Zip file, or recordings with their text file"), wildcard=wild, style=wx.FD_OPEN | wx.FD_MULTIPLE | wx.FD_FILE_MUST_EXIST) as d:
			if d.ShowModal() == wx.ID_OK:
				self.setPaths(self.paths + list(d.GetPaths()))

	def setPaths(self, paths):
		self.paths = paths
		self.scan = None
		self.diacBox.Hide()
		if not paths:
			self.scanText.SetValue("")
			return
		self._busy = True
		self.scanText.SetValue(_("Looking at the recordings..."))
		extract = os.path.join(ROOT, "unpacked")
		self._cancel.clear()

		def progress(stage, a, b):
			what = {"unzip": _("Unpacking the zip file"), "read": _("Reading the text files"), "length": _("Measuring the recordings")}.get(stage, stage)
			wx.CallAfter(self.scanText.SetValue, "%s: %d / %d" % (what, a, b))

		def work():
			try:
				sc = corpus_scan.scan(paths, extract, progress, self._cancel.is_set)
				err = None
			except Exception as e:
				log.error("Fasih trainer: scan failed", exc_info=True)
				sc, err = None, str(e)
			wx.CallAfter(self._scanned, sc, err)
		threading.Thread(target=work, daemon=True).start()

	def _scanned(self, sc, err):
		if not self:
			return
		self._busy = False
		self.scan = sc
		if err or sc is None:
			self.scanText.SetValue(_("The recordings could not be read: {e}").format(e=err))
			return
		lines = []
		hows = {"table": _("a table of names and texts"), "json": _("a JSON file"), "sidecar": _("a text file next to each recording"),
		        "lines": _("a list of sentences in the order of the numbered recordings")}
		lines.append(_("Recordings found: {n}").format(n=sc.audio))
		if sc.items:
			lines.append(_("Recordings with their text: {n}, found through {how}{file}").format(
				n=len(sc.items), how=hows.get(sc.how, sc.how), file=(" (%s)" % os.path.basename(sc.transcript)) if sc.transcript else ""))
			hours = sc.seconds / 3600.0
			length = _("{h:.1f} hours").format(h=hours)
			if sc.estimated or sc.unknown_length:
				length = _("about {h:.1f} hours (measured exactly during the training)").format(h=hours)
			lines.append(_("Length: {l}").format(l=length))
			need = 2 if self.qualityKey() == "compact" else 5
			if hours < need and not sc.unknown_length:
				lines.append(_("Warning: a {q} voice needs at least {n} hours; with less, it can sound unclear.").format(q=_("compact") if need == 2 else _("premium"), n=need))
			lines.append(_("First recording: {f}\nIts text: {t}").format(f=os.path.basename(sc.items[0][0]), t=sc.items[0][1][:200]))
		else:
			lines.append(_("No texts were found for the recordings. Add the text file (for example metadata.csv) or the folder that holds it."))
		if sc.unmatched_audio:
			lines.append(_("Recordings without a text (left out): {n}, for example {f}").format(n=len(sc.unmatched_audio), f=os.path.basename(sc.unmatched_audio[0])))
		if sc.unmatched_text:
			lines.append(_("Lines of text without a recording (left out): {n}").format(n=sc.unmatched_text))
		if sc.arabic and self.langKey() in ("English", "French"):
			lines.append(_("Warning: the texts are in Arabic but the language chosen is {l}.").format(l=dict(LANGS)[self.langKey()]))
		if sc.diacritized is not None and self.langKey() in ("Arabic", "ArabicEnglish"):
			pct = int(round(100 * sc.diacritized))
			lines.append(_("Diacritized Arabic words: {p}%").format(p=pct))
			self.diacBox.Show(pct < 90)
		if sc.latin and self.langKey() == "Arabic":
			lines.append(_("Some texts contain Latin letters: for Arabic voices that also read English, choose the bilingual language."))
		self.scanText.SetValue("\n".join(lines))
		self.pages[2].Layout()
		ui.message(lines[1] if len(lines) > 1 else lines[0])

	# ---------------------------------------------------------- page 4: names and details
	def _page_names(self, p):
		self._explain(p, _(
			"Give the voice a name in Latin letters (it names its files and appears in NVDA's voice list) and, for Arabic voices, in Arabic; "
			"diacritize the Arabic name if you can, so the sample says it right. The sample is a short sentence in which the voice introduces itself by its name.\n\n"
			"The details are kept with the voice and shown when it is installed. If you want the voice to become an official Fasih voice "
			"(offered to everyone in Tools > Fasih > Download voices), tick the box: then say who made it, where the recordings come from and under which licence "
			"they may be shared. You will be able to send it when the training has finished; Riad Assoum reviews every voice before it is published."), lines=9)
		s = p.GetSizer()
		grid = wx.FlexGridSizer(cols=2, vgap=4, hgap=6)
		grid.AddGrowableCol(1)

		def field(label, style=0, size=(-1, -1)):
			grid.Add(wx.StaticText(p, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
			c = wx.TextCtrl(p, style=style, size=size)
			grid.Add(c, 1, wx.EXPAND)
			return c
		self.nameEn = field(_("Name in &Latin letters:"))
		self.nameAr = field(_("Name in &Arabic:"))
		self.author = field(_("&Made by:"))
		self.descEn = field(_("Description in &English:"))
		self.descAr = field(_("Description in A&rabic:"))
		self.source = field(_("&Source of the recordings:"), wx.TE_MULTILINE, (-1, 44))
		grid.Add(wx.StaticText(p, label=_("Licen&ce:")), 0, wx.ALIGN_CENTER_VERTICAL)
		self.licence = wx.ComboBox(p, choices=LICENSES, style=wx.CB_DROPDOWN)
		grid.Add(self.licence, 1, wx.EXPAND)
		self.sample = field(_("Sa&mple sentence:"), wx.TE_MULTILINE, (-1, 44))
		s.Add(grid, 0, wx.EXPAND | wx.ALL, 6)
		self.official = wx.CheckBox(p, label=_("I want to submit this voice to become an &official Fasih voice"))
		s.Add(self.official, 0, wx.ALL, 6)
		try:
			self.author.SetValue(_setting("trainerAuthor", ""))
		except Exception:
			pass
		self._sampleEdited = False
		self.nameEn.Bind(wx.EVT_TEXT, lambda e: self.updateSample())
		self.nameAr.Bind(wx.EVT_TEXT, lambda e: self.updateSample())
		self.sample.Bind(wx.EVT_TEXT, self.onSampleEdit)

	def updateSample(self):
		if getattr(self, "_sampleEdited", False) or not hasattr(self, "sample"):
			return
		name = self.nameEn.GetValue().strip() or "Fasih"
		self._settingSample = True
		self.sample.ChangeValue(sample_text(self.langKey(), name, self.nameAr.GetValue().strip()))
		self._settingSample = False

	def onSampleEdit(self, evt):
		self._sampleEdited = bool(self.sample.GetValue().strip())

	# ---------------------------------------------------------- page 5: summary
	def _page_summary(self, p):
		self._explain(p, _(
			"Check everything, then start the training. You can stop it at any time with Stop: what is done is kept, and Continue goes on from there, "
			"even days later. The pitch range is found from the gender; change it only if the speaker's voice is unusually low or high."), lines=4)
		s = p.GetSizer()
		self.summary = self._labelled(p, _("Su&mmary:"), wx.TextCtrl(p, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 220)))
		row = wx.BoxSizer(wx.HORIZONTAL)
		row.Add(wx.StaticText(p, label=_("Lowest &pitch (Hz):")), 0, wx.ALIGN_CENTER_VERTICAL | wx.ALL, 4)
		self.f0min = wx.SpinCtrl(p, min=40, max=200, initial=60)
		row.Add(self.f0min, 0, wx.ALL, 4)
		row.Add(wx.StaticText(p, label=_("&Highest pitch (Hz):")), 0, wx.ALIGN_CENTER_VERTICAL | wx.ALL, 4)
		self.f0max = wx.SpinCtrl(p, min=200, max=700, initial=300)
		row.Add(self.f0max, 0, wx.ALL, 4)
		for c in (self.f0min, self.f0max):
			c.Bind(wx.EVT_SPINCTRL, lambda e: setattr(self, "_f0Touched", True))
		s.Add(row, 0, wx.LEFT, 2)
		self.awake = wx.CheckBox(p, label=_("&Keep the computer awake while training (while NVDA runs)"))
		self.awake.SetValue(bool(_setting("trainerAwake", True)))
		s.Add(self.awake, 0, wx.ALL, 6)
		b = wx.Button(p, label=_("&Start training"))
		b.Bind(wx.EVT_BUTTON, self.onStart)
		s.Add(b, 0, wx.ALL, 6)

	def refreshSummary(self):
		male = self.gender.GetSelection() == 0
		if not getattr(self, "_f0Touched", False):
			self.f0min.SetValue(60 if male else 90)
			self.f0max.SetValue(300 if male else 450)
		sc = self.scan
		hours = sc.seconds / 3600.0 if sc else 0
		est = (hours * (6 if self.qualityKey() == "compact" else 0.8)) / max(1, (os.cpu_count() or 2) / 2.0)
		lines = [
			_("Voice: {n}{ar}").format(n=self.nameEn.GetValue().strip(), ar=(" (%s)" % self.nameAr.GetValue().strip()) if self.nameAr.GetValue().strip() else ""),
			_("Language: {l}").format(l=dict(LANGS)[self.langKey()]),
			_("Quality: {q}").format(q=_("premium") if self.qualityKey() == "premium" else _("compact")),
			_("Speaker: {g}").format(g=_("male") if male else _("female")),
			_("Recordings: {n}, {h:.1f} hours").format(n=len(sc.items) if sc else 0, h=hours),
		]
		if self.diacBox.IsShown() and self.diacBox.GetValue():
			lines.append(_("Texts without harakat are diacritized first (Rawi + Barq)."))
		lines.append(_("Sample sentence: {s}").format(s=self.sample.GetValue().strip()))
		if self.official.GetValue():
			lines.append(_("To be submitted as an official voice. Made by {a}; source: {s}; licence: {l}.").format(
				a=self.author.GetValue().strip(), s=self.source.GetValue().strip(), l=self.licence.GetValue().strip()))
		lines.append(_("Rough estimate of the training time on this computer ({c} processor threads): {t}. The real time is shown as the training goes.").format(
			c=os.cpu_count() or 2, t=_fmt_duration(max(600, est * 3600))))
		self.summary.SetValue("\n".join(lines))

	def onStart(self, evt):
		self._f0Touched = True
		_set_setting("trainerAuthor", self.author.GetValue().strip())
		_set_setting("trainerAwake", self.awake.GetValue())
		name = self.nameEn.GetValue().strip()
		jid = "%s-%s-%s" % (re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower(), self.qualityKey(), time.strftime("%Y%m%d-%H%M%S"))
		path = os.path.join(JOBS, jid)
		os.makedirs(path, exist_ok=True)
		lang = self.langKey()
		cfg = {
			"id": jid, "name": name, "name_ar": self.nameAr.GetValue().strip() or name, "language": lang, "quality": self.qualityKey(),
			"gender": "male" if self.gender.GetSelection() == 0 else "female", "author": self.author.GetValue().strip(),
			"description": self.descEn.GetValue().strip(), "description_ar": self.descAr.GetValue().strip(),
			"source": self.source.GetValue().strip(), "license": self.licence.GetValue().strip(), "official_request": self.official.GetValue(),
			"f0_min": self.f0min.GetValue(), "f0_max": self.f0max.GetValue(), "version": "1.0", "fasih_version": fasih_version(),
			"sample_source": self.sample.GetValue().strip(), "awake": self.awake.GetValue(), "created": time.time(),
		}
		self.job = Job(path)
		self.go(5)
		self.progressMode("prepare")
		items = list(self.scan.items)
		diac = self.diacBox.IsShown() and self.diacBox.GetValue()
		self._cancel.clear()

		def work():
			try:
				cfg["sample_text"] = prepare_spoken(cfg["sample_source"], lang)
				rows = []
				t0 = time.time()
				for i, (audio, text) in enumerate(items):
					if self._cancel.is_set():
						raise KeyboardInterrupt
					if lang in ("Arabic", "ArabicEnglish"):
						ar = re.findall("[\u0621-\u064a]", text)
						har = re.findall("[\u064b-\u0652]", text)
						if diac and ar and len(har) < 0.5 * len(ar):
							text = diacritize(text)
					rows.append("%s\t%s\t%s\n" % ("u%05d" % (i + 1), to_linux(audio), " ".join(text.replace("\t", " ").split())))
					if i % 20 == 0:
						wx.CallAfter(self.setStatus, _("Preparing the texts: {a} of {b}\nTime so far: {t}").format(a=i, b=len(items), t=_fmt_duration(time.time() - t0)))
						wx.CallAfter(self.gauge.SetValue, i * 100 // max(1, len(items)))
				with open(os.path.join(path, "corpus.tsv"), "w", encoding="utf-8") as f:
					f.writelines(rows)
				with open(os.path.join(path, "job.json"), "w", encoding="utf-8") as f:
					json.dump(cfg, f, ensure_ascii=False, indent=1)
				self.job.start()
				wx.CallAfter(self._started)
			except KeyboardInterrupt:
				shutil.rmtree(path, ignore_errors=True)
				wx.CallAfter(self._startFailed, _("Stopped before the training started."))
			except Exception as e:
				log.error("Fasih trainer: start failed", exc_info=True)
				shutil.rmtree(path, ignore_errors=True)
				wx.CallAfter(self._startFailed, str(e))
		threading.Thread(target=work, daemon=True).start()

	def _started(self):
		if not self:
			return
		ui.message(_("Training started"))
		self.progressMode("job")
		self.timer.Start(2000)
		_monitor.watch(self.job)
		self.refreshJobs()

	def _startFailed(self, msg):
		if not self:
			return
		self.job = None
		self.setStatus(msg)
		self.progressMode("setup_done")

	# ---------------------------------------------------------- page 6: progress
	def _page_progress(self, p):
		self._explain(p, _(
			"The progress of the setup or of the training. The status below is updated every few seconds; the stage is also spoken when it changes. "
			"You can close this window: the training goes on, and Tools > Fasih > Train a voice shows it again."), lines=3)
		s = p.GetSizer()
		self.status = self._labelled(p, _("S&tatus:"), wx.TextCtrl(p, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 200)))
		self.gauge = wx.Gauge(p, range=100)
		s.Add(self.gauge, 0, wx.EXPAND | wx.ALL, 6)
		row = wx.BoxSizer(wx.HORIZONTAL)
		self.stopBtn = wx.Button(p, label=_("&Stop"))
		self.contBtn = wx.Button(p, label=_("&Continue"))
		self.listenBtn = wx.Button(p, label=_("&Listen to the sample"))
		self.installBtn = wx.Button(p, label=_("&Install the voice"))
		self.folderBtn = wx.Button(p, label=_("Open the &folder"))
		self.submitBtn = wx.Button(p, label=_("Su&bmit as an official voice..."))
		self.logBtn = wx.Button(p, label=_("Show the lo&g"))
		self.homeBtn = wx.Button(p, label=_("Back to the &start"))
		for b in (self.stopBtn, self.contBtn, self.listenBtn, self.installBtn, self.folderBtn, self.submitBtn, self.logBtn, self.homeBtn):
			row.Add(b, 0, wx.ALL, 3)
		s.Add(row, 0, wx.LEFT, 2)
		self.progressButtons = row
		self.stopBtn.Bind(wx.EVT_BUTTON, self.onStop)
		self.contBtn.Bind(wx.EVT_BUTTON, self.onContinue)
		self.listenBtn.Bind(wx.EVT_BUTTON, self.onListen)
		self.installBtn.Bind(wx.EVT_BUTTON, self.onInstall)
		self.folderBtn.Bind(wx.EVT_BUTTON, lambda e: os.startfile(self.job.path) if self.job else None)
		self.submitBtn.Bind(wx.EVT_BUTTON, self.onSubmit)
		self.logBtn.Bind(wx.EVT_BUTTON, self.onLog)
		self.homeBtn.Bind(wx.EVT_BUTTON, self.onHome)

	def progressMode(self, mode, st=None):
		state = (st or {}).get("state")
		show = {
			"setup": (self.stopBtn,),
			"setup_done": (self.homeBtn, self.logBtn),
			"prepare": (self.stopBtn,),
			"job": (self.stopBtn, self.logBtn, self.homeBtn) if state in (None, "running", "new") else
			       (self.contBtn, self.logBtn, self.homeBtn, self.folderBtn) if state in ("stopped", "interrupted", "failed") else
			       (self.listenBtn, self.installBtn, self.submitBtn, self.folderBtn, self.logBtn, self.homeBtn),
		}[mode]
		self.mode = mode
		for b in (self.stopBtn, self.contBtn, self.listenBtn, self.installBtn, self.folderBtn, self.submitBtn, self.logBtn, self.homeBtn):
			b.Show(b in show)
		if mode == "job" and state == "done":
			self.listenBtn.Enable(bool(self.job and self.job.sample()))
		self.pages[5].Layout()

	def setStatus(self, text):
		if self and self.status.GetValue() != text:
			self.status.SetValue(text)

	def onTimer(self, evt=None):
		if not self.job:
			return
		st = self.job.status()
		state = st.get("state", "new")
		c = self.job.cfg
		lines = [_("{name}: {lang}, {q} voice").format(name=c.get("name", ""), lang=dict(LANGS).get(c.get("language"), ""),
		                                                q=_("premium") if c.get("quality") == "premium" else _("compact"))]
		if state in ("running", "new"):
			lines.append(_("Stage {n} of {t}: {what}{detail}").format(n=st.get("stage_no", 0) or 1, t=st.get("stages", 0) or "?",
			             what=STAGE_NAMES.get(st.get("stage"), st.get("stage_title") or _("starting")), detail=(" (%s)" % st["detail"]) if st.get("detail") else ""))
			lines.append(_("Done: {p}%").format(p=int(100 * st.get("progress", 0))))
			lines.append(_("Time so far: {t}").format(t=_fmt_duration(time.time() - st.get("_run_start", st.get("started", time.time())))))
			lines.append(_("Time left: {t}").format(t=_("about {t}").format(t=_fmt_duration(st["eta"])) if st.get("eta") else _("being estimated...")))
		elif state == "done":
			lines.append(_("The voice is ready: {pack} ({mb:.1f} MB).").format(pack=st.get("pack", ""), mb=st.get("size", 0) / 1e6))
			if not self.job.sample():
				lines.append(_("The sample could not be recorded; the log says why."))
			lines.append(_("Install it to use it in Fasih, keep the file, or submit it as an official voice."))
		elif state == "failed":
			lines.append(_("The training failed: {e}").format(e=st.get("error", "")))
			lines.append(_("Continue tries again from where it stopped. Show the log for the details."))
		elif state in ("stopped", "interrupted"):
			lines.append(_("The training is stopped at stage {n} of {t} ({p}% done). Continue goes on from there.").format(
				n=st.get("stage_no", 0), t=st.get("stages", 0), p=int(100 * st.get("progress", 0))))
		if st.get("hours"):
			lines.append(_("Recordings used: {n}, {h:.2f} hours{sk}").format(n=st.get("recordings", 0), h=st["hours"],
			             sk=(_("; left out: {k} (see the log)").format(k=st["skipped"]) if st.get("skipped") else "")))
		self.setStatus("\n".join(lines))
		self.gauge.SetValue(int(100 * st.get("progress", 0)))
		if self.mode == "job":
			key = (state, st.get("stage"))
			if key != self._last_stage:
				if self._last_stage is not None and self.IsActive():
					ui.message(lines[1])
				self._last_stage = key
				self.progressMode("job", st)

	def onStop(self, evt):
		if self.mode == "setup":
			self._cancel.set()
			if self.setup_proc:
				try:
					self.setup_proc.terminate()
				except Exception:
					pass
			return
		if self.mode == "prepare":
			self._cancel.set()
			return
		if self.job and messageBox(_("Stop the training? What is done is kept; Continue goes on from there."), _("Fasih voice trainer"),
		                           wx.YES_NO | wx.ICON_QUESTION, self) == wx.YES:
			self.job.stop()
			self.setStatus(_("Stopping..."))

	def onContinue(self, evt):
		if not self.job:
			return
		if self.sysState != "ready":
			messageBox(_("The trainer is not ready: set it up first."), _("Fasih voice trainer"), wx.OK | wx.ICON_WARNING, self)
			return
		try:
			self.job.start()
		except Exception as e:
			messageBox(str(e), _("Fasih voice trainer"), wx.OK | wx.ICON_ERROR, self)
			return
		self._last_stage = None
		self.progressMode("job", {"state": "running"})
		_monitor.watch(self.job)
		self.timer.Start(2000)

	def onListen(self, evt):
		p = self.job and self.job.sample()
		if p:
			import nvwave
			nvwave.playWaveFile(p, asynchronous=True)

	def onInstall(self, evt):
		p = self.job and self.job.pack()
		if p:
			install_voice_file(p, self)

	def onLog(self, evt):
		p = os.path.join(self.job.path, "log.txt") if self.job else os.path.join(ROOT, "setup.log")
		if os.path.isfile(p):
			os.startfile(p)

	def onHome(self, evt):
		self.timer.Stop()
		self.job = None
		self._last_stage = None
		self.refreshJobs()
		self.go(0)

	def onSubmit(self, evt):
		if self.job:
			submit_dialog(self, self.job)

	def onClose(self, evt):
		self.timer.Stop()
		if self.setup_proc and self.setup_proc.poll() is None:
			if messageBox(_("The setup is still running. Stop it? (Setting up again continues where it stopped.)"), _("Fasih voice trainer"),
			              wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
				self.timer.Start(2000)
				return
			self._cancel.set()
			try:
				self.setup_proc.terminate()
			except Exception:
				pass
		self._cancel.set()
		self.Destroy()


# ================================================================== submitting a voice
ISSUE_URL = "https://github.com/riadassoum/Fasih/issues/new"


def submit_dialog(parent, job):
	c, st = job.cfg, job.status()
	pack = job.pack()
	size = os.path.getsize(pack) / 1e6 if pack else 0
	body = "\n".join([
		"## Voice submission", "",
		"| | |", "|---|---|",
		"| Name | %s |" % c.get("name", ""), "| Arabic name | %s |" % c.get("name_ar", ""),
		"| Language | %s |" % c.get("language", ""), "| Quality | %s |" % c.get("quality", ""), "| Gender | %s |" % c.get("gender", ""),
		"| Made by | %s |" % c.get("author", ""), "| Source of the recordings | %s |" % c.get("source", "").replace("\n", " "),
		"| Licence | %s |" % c.get("license", ""), "| Recordings | %s, %s hours |" % (st.get("recordings", ""), st.get("hours", "")),
		"| Trained with | Fasih %s voice trainer |" % c.get("fasih_version", ""), "",
		"**Description (English):** %s" % c.get("description", ""), "",
		"**الوصف:** %s" % c.get("description_ar", ""), "",
		"Voice pack: %s (%.1f MB). %s" % (os.path.basename(pack or ""), size,
		                                  "Attached below." if size <= 24 else "Link (Google Drive, Dropbox...): "),
		"Sample: sample.wav, attached below.", "",
		"- [ ] I have the right to share these recordings under the licence above.",
	])
	msg = _(
		"Your browser opens a new report on Fasih's GitHub page, with the voice's details already written. Then:\n"
		"1. Sign in to GitHub (a free account) if asked.\n"
		"2. Attach the voice pack ({pack}) and sample.wav by dragging them into the text box or with \"Paste, drop, or click to add files\". "
		"The folder with both files opens too.{big}\n"
		"3. Tick the box saying you have the right to share the recordings, and submit.\n\n"
		"The text is also copied to the clipboard, in case you prefer to send it another way. Open the page now?").format(
		pack=os.path.basename(pack or ""),
		big=("\n" + _("The pack is larger than GitHub accepts (25 MB): upload it to Google Drive, Dropbox or similar and paste its link instead.")) if size > 24 else "")
	if messageBox(msg, _("Submit as an official voice"), wx.YES_NO | wx.ICON_INFORMATION, parent) != wx.YES:
		return
	import urllib.parse
	import webbrowser
	try:
		import api
		api.copyToClip(body)
	except Exception:
		pass
	webbrowser.open(ISSUE_URL + "?" + urllib.parse.urlencode({"title": "Voice submission: %s (%s, %s)" % (c.get("name"), c.get("language"), c.get("quality")), "body": body}))
	try:
		subprocess.Popen(["explorer", "/select,", pack or job.path])
	except Exception:
		pass


# ================================================================== installing a voice from a file
def install_voice_file(path, parent=None):
	"""Installs a Fasih voice pack (from the trainer or the voices release), an RHVoice voice add-on, or a zip of a voice folder."""
	import importlib
	fv = importlib.import_module("globalPlugins.fasihVoices")
	return fv.install_voice_file(path, parent)


# ================================================================== background: keep awake, tell when a voice is ready
class _Monitor:
	ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001

	def __init__(self):
		self.jobs = {}
		self.timer = None
		self.awake = False

	def start(self):
		for j in list_jobs():
			if j.running():
				self.watch(j)

	def watch(self, job):
		self.jobs[job.path] = job
		if self.timer is None:
			self.timer = wx.Timer()
			self.timer.Bind(wx.EVT_TIMER, self.tick)
		if not self.timer.IsRunning():
			self.timer.Start(30000)
		self.tick()

	def tick(self, evt=None):
		keep = False
		for path, job in list(self.jobs.items()):
			st = job.status()
			if st.get("state") == "running":
				keep = keep or bool(job.cfg.get("awake", True))
				continue
			del self.jobs[path]
			if st.get("state") in ("done", "failed"):
				self.notify(job, st)
		self.setAwake(keep)
		if not self.jobs and self.timer:
			self.timer.Stop()

	def setAwake(self, on):
		if on == self.awake:
			return
		try:
			ctypes.windll.kernel32.SetThreadExecutionState(self.ES_CONTINUOUS | (self.ES_SYSTEM_REQUIRED if on else 0))
			self.awake = on
		except Exception:
			pass

	def notify(self, job, st):
		name = job.cfg.get("name", "")
		if st.get("state") == "done":
			msg = _("Fasih: the voice {name} is ready. Open the trainer (Tools > Fasih > Train a voice) to listen to it and install it.").format(name=name)
		else:
			msg = _("Fasih: the training of {name} failed. Open the trainer (Tools > Fasih > Train a voice) for the details.").format(name=name)
		ui.message(msg)
		try:
			import nvwave
			nvwave.playWaveFile(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Media", "Windows Notify System Generic.wav"), asynchronous=True)
		except Exception:
			pass


_monitor = _Monitor()


def _setting(key, default=None):
	import importlib
	return importlib.import_module("globalPlugins.fasihVoices")._setting(key, default)


def _set_setting(key, value):
	import importlib
	return importlib.import_module("globalPlugins.fasihVoices")._set_setting(key, value)


def open_trainer():
	gui.mainFrame.prePopup()
	d = TrainerDialog(gui.mainFrame)
	d.Show()
	gui.mainFrame.postPopup()
