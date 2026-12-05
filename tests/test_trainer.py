"""Tests of the voice trainer's Windows side without Windows or NVDA: corpus recognition, and a walk through
the dialog with a stand-in wx (python3 tests/test_trainer.py)."""
import json, os, sys, tempfile, threading, time, types, wave, zipfile
from unittest import mock
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "addon_src", "trainer"))
import corpus_scan as cs
fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else ": got %r, want %r" % (got, want)))


def wav(p, sec=1.0):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with wave.open(p, "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(b"\0\0" * int(16000 * sec))


T = tempfile.mkdtemp()
for i in range(1, 6):
    wav(f"{T}/lj/wavs/LJ001-{i:04d}.wav")
open(f"{T}/lj/metadata.csv", "w").write("".join(f"LJ001-{i:04d}|Chapter {i}|Chapter {['one','two','three','four','five'][i-1]} words\n" for i in range(1, 6)))
for i in range(1, 6):
    wav(f"{T}/num/{i:05d}.wav", 2)
open(f"{T}/num/script.txt", "w").write("تعليمات\n\n" + "".join(f"{i}|ذَهَبَ الطَّالِبُ {i}\n" for i in range(1, 6)))
for i in range(1, 4):
    wav(f"{T}/side/a{i}.wav"); open(f"{T}/side/a{i}.txt", "w").write(f"hello {i}")
for i in range(1, 4):
    wav(f"{T}/lines/{i}.wav")
open(f"{T}/lines/sentences.txt", "w").write("one\ntwo\nthree\n")
for i in range(1, 4):
    wav(f"{T}/hf/data/clip{i}.wav")
open(f"{T}/hf/metadata.csv", "w").write("file_name,text\n" + "".join(f'data/clip{i}.wav,"نَصٌّ، رقم {i}"\n' for i in range(1, 4)))
for i in range(1, 4):
    wav(f"{T}/js/c{i}.wav")
open(f"{T}/js/manifest.jsonl", "w").write("".join(json.dumps({"audio_filepath": f"c{i}.wav", "text": f"line {i}"}) + "\n" for i in range(1, 4)))
with zipfile.ZipFile(f"{T}/c.zip", "w") as z:
    for i in range(1, 6):
        z.write(f"{T}/num/{i:05d}.wav", f"Corpus/wavs/{i:05d}.wav")
    z.write(f"{T}/num/script.txt", "Corpus/script.txt")
    z.writestr("../evil.txt", "x")
cases = [("lj", "table", 5, "Chapter one words"), ("num", "table", 5, "ذَهَبَ الطَّالِبُ 1"), ("side", "sidecar", 3, "hello 1"),
         ("lines", "lines", 3, "one"), ("hf", "table", 3, "نَصٌّ، رقم 1"), ("js", "json", 3, "line 1"), ("c.zip", "table", 5, "ذَهَبَ الطَّالِبُ 1")]
for d, how, n, first in cases:
    s = cs.scan([os.path.join(T, d)], os.path.join(T, "x"))
    check("corpus %s: found by %s" % (d, how), (s.how, len(s.items), s.items[0][1] if s.items else None), (how, n, first))
s = cs.scan([os.path.join(T, "hf")], os.path.join(T, "x"))
check("a csv header is not a missing recording", s.unmatched_text, 0)
check("length from wav headers", round(cs.scan([os.path.join(T, "num")], os.path.join(T, "x")).seconds), 10)
check("zip names outside the folder are not unpacked", os.path.exists(os.path.join(T, "evil.txt")), False)
check("00012 matches 12", cs.key_of("wavs/00012.wav"), "12")

# ---- the dialog, with a stand-in wx
wx = types.ModuleType("wx")


class W:
    def __init__(self, *a, **k):
        self._v = k.get("value", k.get("initial", "")); self._sel = 0; self._shown = True; self._pages = []
        self._lbl = k.get("label", ""); self._choices = []
    def SetValue(self, v): self._v = v
    ChangeValue = SetValue
    def GetValue(self): return self._v
    def SetSelection(self, i): self._sel = i
    def GetSelection(self): return self._sel
    def Set(self, items): self._choices = list(items)
    def Show(self, b=True): self._shown = b
    def Hide(self): self._shown = False
    def IsShown(self): return self._shown
    def SetLabel(self, l): self._lbl = l
    def GetSizer(self): return self._sizer
    def SetSizer(self, s): self._sizer = s
    def IsActive(self): return True
    def AddPage(self, p, t): self._pages.append(p)
    def IsRunning(self): return False
    def __getattr__(self, n):
        if n.startswith("__"):
            raise AttributeError(n)
        return lambda *a, **k: None


for n in "Dialog Panel Simplebook BoxSizer FlexGridSizer StaticText TextCtrl Button CheckBox RadioBox ListBox ComboBox SpinCtrl Gauge Timer DirDialog FileDialog".split():
    setattr(wx, n, type(n, (W,), {}))
wx.CallAfter = lambda f, *a, **k: f(*a, **k)
wx.__getattr__ = lambda name: 1
sys.modules["wx"] = wx
for m in ("ui", "gui", "gui.message", "logHandler", "addonHandler", "api", "nvwave"):
    sys.modules[m] = mock.MagicMock()
sys.modules["addonHandler"].getCodeAddon.return_value.version = "2.1"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
import fasih_trainer as ft
ft._setting = lambda k, d=None: d
ft._set_setting = lambda k, v: None
check("runtime list: Python and every library pinned with a checksum",
      all(len(f["sha256"]) == 64 and f["url"].startswith("https://") for f in [ft._runtime_spec()["python"]] + ft._runtime_spec()["wheels"]), True)
check("trainer not set up yet", ft.Runtime.state()[0], "not_ready")
ft.Runtime.state = classmethod(lambda cls: ("ready", "1"))
started = []
ft.Runtime.start_job = classmethod(lambda cls, d: started.append(d))
d = ft.TrainerDialog(None)
check("system ready", d.sysState, "ready")
d.go(1); d.quality.SetSelection(1)
d.setPaths([os.path.join(T, "num")])
for _ in range(50):
    if not d._busy:
        break
    time.sleep(0.05)
check("recordings found", len(d.scan.items), 5)
d.go(3)
d.nameEn.SetValue("Bassam"); d.nameAr.SetValue("بَسَّام"); d.updateSample()
check("sample says the name", "بَسَّام" in d.sample.GetValue(), True)
d.nameEn.SetValue("بسام")
check("Latin name required", bool(d.validate(3)), True)
d.nameEn.SetValue("Bassam")
d.official.SetValue(True)
check("official needs details", bool(d.validate(3)), True)
for c in (d.author, d.source, d.licence, d.descEn):
    c.SetValue("x")
check("details complete", d.validate(3), None)
d.go(4); d.onStart(None)
for _ in range(100):
    if started:
        break
    time.sleep(0.05)
jd = started[0] if started else None
check("job started", bool(jd), True)
cfg = json.load(open(os.path.join(jd, "job.json"), encoding="utf-8"))
check("job settings", (cfg["name"], cfg["quality"], cfg["language"], cfg["official_request"]), ("Bassam", "premium", "Arabic", True))
lines = open(os.path.join(jd, "corpus.tsv"), encoding="utf-8").readlines()
check("corpus lines with the recordings' own paths", (len(lines), lines[0].split("\t")[1].startswith(T)), (5, True))
json.dump({"state": "running", "stage": "alignment", "stage_no": 5, "stages": 11, "progress": 0.4, "eta": 3700, "heartbeat": time.time(), "_run_start": time.time() - 60},
          open(os.path.join(jd, "status.json"), "w"))
d.onTimer()
check("status shows the stage and time left", ("5 of 11" in d.status.GetValue(), "1 h 01 min" in d.status.GetValue()), (True, True))
json.dump({"state": "running", "heartbeat": time.time() - 600}, open(os.path.join(jd, "status.json"), "w"))
check("a silent job is interrupted", ft.Job(jd).status()["state"], "interrupted")
print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)
