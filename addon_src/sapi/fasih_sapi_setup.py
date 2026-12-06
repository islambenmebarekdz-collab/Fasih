# Fasih in other programs (SAPI5): Tools > Fasih > Fasih voices in other programs.
#
# Makes the Fasih voices available to SAPI5 programs (JAWS, Balabolka and other book readers, anything that lists Windows
# voices), speaking through this very add-on: fasih_sapi.dll hands the text to fasih_sapi_host.py, which runs the Fasih
# driver from the add-on folder with the user's NVDA settings and dictionaries. There is one Fasih to keep up to date.
#
# What it sets up:
#   once, with administrator rights (Windows asks): the folder %ProgramData%\Fasih\SAPI (the users may write to it), the
#     two classes of fasih_sapi.dll (64-bit and 32-bit programs) and Voices\TokenEnums\Fasih, which makes SAPI ask the DLL
#     for the voice list;
#   then, without them: the DLLs copied there, and HKCU\Software\Fasih\SAPI (where Python, the host and NVDA's
#     configuration are, Enabled, and Tokens: the voices). The list is rewritten each time NVDA starts, so voices installed
#     or removed later appear in other programs without any question.
#   Python: the trainer's own if it is there, otherwise python.org's embeddable Python (11 MB, checked against its
#     SHA-256) in %LOCALAPPDATA%\Fasih\Python.
#
# Copyright Riad Assoum, GPL 2 like the rest of Fasih.

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import zipfile

import winreg

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.dirname(HERE)
LOCAL = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Fasih")
PYDIR = os.path.join(LOCAL, "Python")
TRAINER_PY = os.path.join(LOCAL, "Trainer", "python", "python.exe")
SHARED = os.path.join(os.environ.get("ProgramData") or "C:\\ProgramData", "Fasih", "SAPI")
KEY = r"Software\Fasih\SAPI"
CLSID_VOICE = "{E3B5A7C2-4F19-4D8B-9A6E-2C7F1D0A5B31}"
CLSID_LIST = "{E3B5A7C2-4F19-4D8B-9A6E-2C7F1D0A5B32}"
ENUM_KEY = r"SOFTWARE\Microsoft\Speech\Voices\TokenEnums\Fasih"
LCID = {"Arabic": "401", "ArabicEnglish": "401;409"}


def _config_path():
	import globalVars
	return globalVars.appArgs.configPath


# ---------- state ----------

def machine_ready():
	"""Whether the part that needs administrator rights is in place (and points at this DLL folder)."""
	try:
		with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, ENUM_KEY, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
			if winreg.QueryValueEx(k, "CLSID")[0].upper() != CLSID_LIST:
				return False
		with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Classes\CLSID\%s\InprocServer32" % CLSID_VOICE, 0,
				winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
			return os.path.normcase(winreg.QueryValueEx(k, "")[0]) == os.path.normcase(os.path.join(SHARED, "fasih_sapi_x64.dll"))
	except OSError:
		return False


def enabled():
	try:
		with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
			return bool(winreg.QueryValueEx(k, "Enabled")[0]) and machine_ready()
	except OSError:
		return False


def python_exe():
	for p in (os.path.join(PYDIR, "python.exe"), TRAINER_PY):
		if os.path.isfile(p):
			return p
	return None


# ---------- the voices ----------

def _voice_info(path):
	out = {}
	try:
		for line in open(path, encoding="utf-8"):
			if "=" in line:
				k, v = line.split("=", 1)
				out[k.strip()] = v.strip()
	except OSError:
		pass
	return out


def fasih_voices():
	"""(name, language, gender) of every Fasih voice the driver offers (Arabic and bilingual), bundled or installed."""
	dirs = [os.path.join(ADDON, "synthDrivers", "fasih", "data", "voices")]
	addons = os.path.dirname(ADDON)
	try:
		for name in os.listdir(addons):
			p = os.path.join(addons, name)
			if "." not in name and name.lower().startswith("rhvoice-voice-fasih-") and not os.path.exists(os.path.join(p, "pendingRemove")):
				dirs.append(os.path.join(p, "data"))
	except OSError:
		pass
	out = {}
	for d in dirs:
		cands = [d] if os.path.isfile(os.path.join(d, "voice.info")) else [os.path.join(d, x) for x in (os.listdir(d) if os.path.isdir(d) else [])]
		for c in cands:
			info = _voice_info(os.path.join(c, "voice.info"))
			if info.get("name") and info.get("language") in LCID:
				out[info["name"]] = (info["name"], info["language"], info.get("gender", "female"))
	return sorted(out.values())


def write_voices():
	"""HKCU\\Software\\Fasih\\SAPI\\Tokens: one SAPI voice per Fasih voice (read by fasih_sapi.dll when a program lists voices)."""
	voices = fasih_voices()
	with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY + r"\Tokens") as tokens:
		have = []
		i = 0
		while True:
			try:
				have.append(winreg.EnumKey(tokens, i))
			except OSError:
				break
			i += 1
		want = {"Fasih-" + v[0]: v for v in voices}
		for old in have:
			if old not in want:
				_delete_tree(tokens, old)
		for key, (name, lang, gender) in want.items():
			label = "Fasih %s" % name + (" (Arabic English)" if lang == "ArabicEnglish" else " (Arabic)")
			with winreg.CreateKey(tokens, key) as k:
				winreg.SetValueEx(k, "", 0, winreg.REG_SZ, label)
				winreg.SetValueEx(k, LCID[lang].split(";")[0], 0, winreg.REG_SZ, label)
				winreg.SetValueEx(k, "CLSID", 0, winreg.REG_SZ, CLSID_VOICE)
				winreg.SetValueEx(k, "FasihVoice", 0, winreg.REG_SZ, name)
				with winreg.CreateKey(k, "Attributes") as a:
					for n, v in (("Name", "Fasih " + name), ("Gender", "Male" if gender.lower() == "male" else "Female"),
							("Age", "Adult"), ("Language", LCID[lang]), ("Vendor", "Fasih")):
						winreg.SetValueEx(a, n, 0, winreg.REG_SZ, v)
	return voices


def _delete_tree(parent, name):
	with winreg.OpenKey(parent, name, 0, winreg.KEY_ALL_ACCESS) as k:
		while True:
			try:
				sub = winreg.EnumKey(k, 0)
			except OSError:
				break
			_delete_tree(k, sub)
	winreg.DeleteKey(parent, name)


def write_settings(on=True):
	with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as k:
		winreg.SetValueEx(k, "Python", 0, winreg.REG_SZ, python_exe() or "")
		winreg.SetValueEx(k, "Host", 0, winreg.REG_SZ, os.path.join(HERE, "fasih_sapi_host.py"))
		winreg.SetValueEx(k, "Config", 0, winreg.REG_SZ, _config_path())
		winreg.SetValueEx(k, "Enabled", 0, winreg.REG_DWORD, 1 if on else 0)


def copy_dlls():
	"""The DLLs into %ProgramData%\\Fasih\\SAPI. One a program has loaded cannot be overwritten, but it can be renamed: the new
	one takes its place for the programs started from now on."""
	os.makedirs(SHARED, exist_ok=True)
	for f in os.listdir(SHARED):
		if f.endswith(".old"):
			try:
				os.remove(os.path.join(SHARED, f))
			except OSError:
				pass
	for name in ("fasih_sapi_x64.dll", "fasih_sapi_x86.dll"):
		src, dst = os.path.join(HERE, name), os.path.join(SHARED, name)
		if os.path.isfile(dst) and _same(src, dst):
			continue
		if os.path.isfile(dst):
			try:
				os.remove(dst)
			except OSError:
				os.replace(dst, dst + ".%d.old" % os.getpid())
		shutil.copyfile(src, dst + ".part")
		os.replace(dst + ".part", dst)


def _same(a, b):
	h = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
	return os.path.getsize(a) == os.path.getsize(b) and h(a) == h(b)


def refresh():
	"""When NVDA starts: if the voices are on, bring the DLLs, the paths and the voice list up to date (no questions)."""
	try:
		with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
			if not winreg.QueryValueEx(k, "Enabled")[0]:
				return
	except OSError:
		return
	if not machine_ready() or not python_exe():
		return
	try:
		copy_dlls()
	except OSError:
		pass          # the folder is not writable (another user set it up): the DLLs there still work
	write_settings(True)
	write_voices()


# ---------- the part that needs administrator rights ----------

def _reg_commands(install):
	cmds = []
	views = (("64", "fasih_sapi_x64.dll"), ("32", "fasih_sapi_x86.dll"))
	for view, dll in views:
		for clsid in (CLSID_VOICE, CLSID_LIST):
			base = r"HKLM\SOFTWARE\Classes\CLSID\%s" % clsid
			if install:
				cmds.append('reg add "%s" /ve /d "Fasih" /f /reg:%s' % (base, view))
				cmds.append('reg add "%s\\InprocServer32" /ve /d "%s" /f /reg:%s' % (base, os.path.join(SHARED, dll), view))
				cmds.append('reg add "%s\\InprocServer32" /v ThreadingModel /d Both /f /reg:%s' % (base, view))
			else:
				cmds.append('reg delete "%s" /f /reg:%s' % (base, view))
		if install:
			cmds.append('reg add "HKLM\\%s" /v CLSID /d "%s" /f /reg:%s' % (ENUM_KEY, CLSID_LIST, view))
		else:
			cmds.append('reg delete "HKLM\\%s" /f /reg:%s' % (ENUM_KEY, view))
	if install:
		cmds.insert(0, 'mkdir "%s"' % SHARED)
		# the users may update the DLLs (when Fasih is updated) without asking for administrator rights again
		cmds.insert(1, 'icacls "%s" /grant *S-1-5-32-545:(OI)(CI)M /T /Q' % SHARED)
	return cmds


class _SHELLEXECUTEINFO(ctypes.Structure):
	_fields_ = [("cbSize", ctypes.c_ulong), ("fMask", ctypes.c_ulong), ("hwnd", ctypes.c_void_p), ("lpVerb", ctypes.c_wchar_p),
		("lpFile", ctypes.c_wchar_p), ("lpParameters", ctypes.c_wchar_p), ("lpDirectory", ctypes.c_wchar_p), ("nShow", ctypes.c_int),
		("hInstApp", ctypes.c_void_p), ("lpIDList", ctypes.c_void_p), ("lpClass", ctypes.c_wchar_p), ("hkeyClass", ctypes.c_void_p),
		("dwHotKey", ctypes.c_ulong), ("hIconOrMonitor", ctypes.c_void_p), ("hProcess", ctypes.c_void_p)]


def run_elevated(install):
	"""Runs the registry and folder commands as administrator (Windows asks the user). True when they all succeeded."""
	script = os.path.join(tempfile.gettempdir(), "fasih_sapi_%s.cmd" % ("install" if install else "remove"))
	done = script + ".ok"
	if os.path.exists(done):
		os.remove(done)
	lines = ["@echo off", "chcp 65001 >nul"]
	for c in _reg_commands(install):
		ok_only = c.startswith("mkdir") or not install    # a folder already there, or a key already gone, is fine
		lines.append(c + " >nul 2>&1" + ("" if ok_only else " || exit /b 1"))
	lines.append('echo ok> "%s"' % done)
	with open(script, "w", encoding="utf-8") as f:
		f.write("\r\n".join(lines) + "\r\n")
	info = _SHELLEXECUTEINFO()
	info.cbSize = ctypes.sizeof(info)
	info.fMask = 0x40        # SEE_MASK_NOCLOSEPROCESS
	info.lpVerb = "runas"
	info.lpFile = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "cmd.exe")
	info.lpParameters = '/c "%s"' % script
	info.nShow = 0
	if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
		return False          # the user said no
	ctypes.windll.kernel32.WaitForSingleObject(ctypes.c_void_p(info.hProcess), 120000)
	ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(info.hProcess))
	try:
		os.remove(script)
	except OSError:
		pass
	ok = os.path.exists(done)
	if ok:
		os.remove(done)
	return ok


# ---------- Python ----------

def get_python(progress, cancelled):
	"""The embeddable Python, when neither it nor the trainer's is there."""
	if python_exe():
		return python_exe()
	import requests
	spec = json.load(open(os.path.join(ADDON, "trainer", "runtime.json"), encoding="utf-8"))["python"]
	os.makedirs(LOCAL, exist_ok=True)
	part = os.path.join(LOCAL, "python-embed.zip.part")
	h = hashlib.sha256()
	done = 0
	with requests.get(spec["url"], stream=True, timeout=(15, 60)) as r:
		r.raise_for_status()
		with open(part, "wb") as out:
			for chunk in r.iter_content(1 << 16):
				if cancelled():
					raise KeyboardInterrupt
				out.write(chunk)
				h.update(chunk)
				done += len(chunk)
				progress(done, spec["size"])
	if h.hexdigest() != spec["sha256"]:
		os.remove(part)
		raise RuntimeError("python-embed.zip: checksum mismatch")
	new = PYDIR + ".new"
	shutil.rmtree(new, ignore_errors=True)
	with zipfile.ZipFile(part) as z:
		z.extractall(new)
	os.remove(part)
	shutil.rmtree(PYDIR, ignore_errors=True)
	os.replace(new, PYDIR)
	return python_exe()


def test_host(timeout=120):
	"""Starts the host as fasih_sapi.dll would and waits for it to be ready: None, or what went wrong."""
	import struct
	env = dict(os.environ, FASIH_NVDA_CONFIG=_config_path())
	for k in list(env):
		if k.upper().startswith("PYTHON"):
			env.pop(k)
	try:
		p = subprocess.Popen([python_exe(), "-X", "utf8", "-s", "-E", os.path.join(HERE, "fasih_sapi_host.py")], stdin=subprocess.PIPE,
			stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, creationflags=0x08000000)
	except OSError as e:
		return str(e)
	result = []

	def read():
		head = p.stdout.read(5)
		if len(head) == 5:
			result.append((head[:1], p.stdout.read(struct.unpack("<I", head[1:])[0])))
	t = threading.Thread(target=read, daemon=True)
	t.start()
	t.join(timeout)
	try:
		p.stdin.close()
		p.wait(5)
	except Exception:
		p.kill()
	if not result:
		return "no answer"
	kind, data = result[0]
	return None if kind == b"J" else data.decode("utf-8", "replace")


def remove_user_part():
	try:
		_delete_tree(winreg.HKEY_CURRENT_USER, KEY)
	except OSError:
		pass
