"""Fasih voice trainer: trains one voice, started by the NVDA add-on (Tools > Fasih > Train a voice). Usage: job.py JOB_DIR
It runs natively on Windows with the trainer's own Python (and on Linux the same way); the training steps are in
pipeline_py.py. Where things are comes from the environment the add-on sets:
  FASIH_WORK   folder for the heavy work (default /root/fasih-jobs)
  FASIH_CODE   the training scripts in the repository's layout (default /opt/fasih/code)
  FASIH_LANGS  folder of language folders Arabic, English, French, ArabicEnglish (default: inside FASIH_CODE)
  FASIH_BIN    RHVoice-make-hts-labels, fasih-us-encode, fasih-us-usage (default: the engine build in FASIH_CODE)
  FASIH_LIB    the engine library, RHVoice.dll or libRHVoice.so

JOB_DIR is the job's folder. The add-on writes into it:
  job.json    the voice's settings (names, language, quality, gender, metadata, sample text)
  corpus.tsv  one recording per line: id <TAB> audio file (a Linux path) <TAB> text
and reads from it what this script writes:
  status.json the state for the dialog (stage, progress, time left, errors), rewritten every few seconds
  log.txt     everything the training tools print
  Fasih-voice-NAME.zip and sample.wav when the voice is ready
Writing a file named "cancel" into JOB_DIR stops the training; running job.py again continues where it stopped
(every stage keeps its results). The heavy work lives in /root/fasih-jobs/ID, on the Linux disk, which is much faster.
Author: Riad Assoum (Fasih), GPL-3.0."""
import json, os, signal, subprocess, sys, time, shutil, zipfile, re

JOB = sys.argv[1]
WIN = os.name == "nt"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline_py  # noqa: E402
CODE = os.environ.get("FASIH_CODE", "/opt/fasih/code")
_B = os.path.join(CODE, "build", "rhvoice", "b", "src")
BIN = os.environ.get("FASIH_BIN") or os.path.join(CODE, "unit", "bin")
LABELS = os.path.join(BIN, "RHVoice-make-hts-labels.exe") if os.environ.get("FASIH_BIN") and WIN else \
    (os.path.join(BIN, "RHVoice-make-hts-labels") if os.environ.get("FASIH_BIN") else os.path.join(_B, "utils", "RHVoice-make-hts-labels"))
LIB = os.environ.get("FASIH_LIB") or os.path.join(_B, "lib", "libRHVoice.so")
if not WIN:
    os.environ["LD_LIBRARY_PATH"] = os.path.join(_B, "core") + ":" + os.environ.get("LD_LIBRARY_PATH", "")
    os.environ["PATH"] = os.path.dirname(sys.executable) + ":" + os.environ.get("PATH", "")
else:
    # the label maker finds the engine's core library next to RHVoice.dll
    os.environ["PATH"] = os.path.dirname(LIB) + os.pathsep + os.environ.get("PATH", "")
cfg = json.load(open(os.path.join(JOB, "job.json"), encoding="utf-8"))
NAME = cfg["name"]                       # the voice's (Latin) name, also its folder name
LANG = cfg["language"]                   # Arabic, English, French or ArabicEnglish
QUALITY = cfg["quality"]                 # compact or premium
GENDER = cfg.get("gender", "male")
VOICE_NAME = NAME + " Premium" if QUALITY == "premium" else NAME   # the name NVDA lists
HOME = os.path.join(os.environ.get("FASIH_WORK", "/root/fasih-jobs"), cfg["id"])
SRC = os.path.join(HOME, "src")          # metadata.csv + wavs/
WORK = os.path.join(HOME, QUALITY)
os.makedirs(HOME, exist_ok=True)
LOG = open(os.path.join(JOB, "log.txt"), "a", encoding="utf-8", buffering=1)
CORES = os.cpu_count() or 2
T0 = time.time()
state = {"state": "running", "started": T0, "stage": "", "stage_no": 0, "stages": 0, "progress": 0.0,
         "eta": None, "detail": "", "error": "", "hours": None, "recordings": None, "skipped": 0}


def log(msg):
    LOG.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def save_status():
    """status.json for the window. On Windows the swap is refused while the window happens to be reading the file:
    it is tried again a few times, and if the file stays busy this update is skipped (the next one comes in seconds).
    A progress report never stops the training."""
    state["heartbeat"] = time.time()
    tmp = os.path.join(JOB, "status.json.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
    except OSError:
        return
    for i in range(20):
        try:
            os.replace(tmp, os.path.join(JOB, "status.json"))
            return
        except PermissionError:
            time.sleep(0.05 * (i + 1))
        except OSError:
            return


def _replace(src, dst):
    """os.replace that waits while Windows has dst open in another program (the window, a player)."""
    for i in range(60):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == 59:
                raise
            time.sleep(0.5)


def cancelled():
    return os.path.exists(os.path.join(JOB, "cancel"))


class Stopped(Exception):
    pass


# ------------------------------------------------------------------ stages and progress
# (key, title, weight, done(), count()) - done() tells from the files on disk whether a stage has finished, so a run
# that is started again knows where it is; count() gives (done, total) inside a stage when that can be measured.
def n_ids():
    p = os.path.join(T, "work", "ids.txt")
    try:
        return sum(1 for _ in open(p))
    except OSError:
        return 0


def count_dir(d, ext):
    try:
        return sum(1 for f in os.listdir(d) if f.endswith(ext))
    except OSError:
        return 0


def exists(*p):
    return os.path.exists(os.path.join(*p)) and os.path.getsize(os.path.join(*p)) > 0


if QUALITY == "compact":
    T = os.path.join(WORK, "train")
    V = os.path.join(WORK, "voice", NAME)
    STAGES = [
        ("prepare", "preparing the recordings", 3, lambda: exists(SRC, "metadata.csv"), None),
        ("corpus", "converting the recordings to 24 kHz", 2, lambda: exists(T, "corpus", "text.tsv"), lambda: (count_dir(os.path.join(T, "corpus", "wav"), ".wav"), state["recordings"] or 0)),
        ("labels", "reading the texts (labels)", 2, lambda: n_ids() and count_dir(os.path.join(T, "work", "lab0"), ".lab") >= n_ids(), lambda: (count_dir(os.path.join(T, "work", "lab0"), ".lab"), n_ids())),
        ("features", "measuring pitch and spectrum", 14, lambda: n_ids() and count_dir(os.path.join(T, "work", "feat", "bap"), ".bap") >= n_ids() or exists(T, "work", "mono.ssml"), lambda: (count_dir(os.path.join(T, "work", "feat", "bap"), ".bap"), n_ids())),
        ("spectrum", "detailed spectrum", 8, lambda: n_ids() and count_dir(os.path.join(T, "work", "feat2", "vuv"), ".vuv") >= n_ids() or exists(T, "work", "mono.ssml"), lambda: (count_dir(os.path.join(T, "work", "feat2", "vuv"), ".vuv"), n_ids())),
        ("alignment", "aligning the texts with the recordings", 14, lambda: exists(T, "work", "mono.ssml"), None),
        ("train1", "training the models, first round", 18, lambda: exists(T, "work", "train2", "codes.npy"), None),
        ("train2", "training the models, second round", 18, lambda: exists(T, "work", "train2v2", "tree_mgc_4.pkl"), None),
        ("refine", "refining duration and pitch", 10, lambda: exists(T, "work", "train2v5", "tree_lf0_4.pkl"), None),
        ("write", "writing the voice and its quality settings", 6, lambda: exists(V, "variants", "ms_gain.txt"), None),
        ("pack", "packing the voice and recording its sample", 1, lambda: exists(JOB, "done"), None),
    ]
else:
    T = WORK
    V = os.path.join(WORK, "voice", NAME)
    STAGES = [
        ("prepare", "preparing the recordings", 3, lambda: exists(SRC, "metadata.csv"), None),
        ("corpus", "converting the recordings to 24 kHz", 3, lambda: exists(T, "corpus", "text.tsv"), lambda: (count_dir(os.path.join(T, "corpus", "wav"), ".wav"), state["recordings"] or 0)),
        ("labels", "reading the texts (labels)", 2, lambda: n_ids() and count_dir(os.path.join(T, "work", "lab0"), ".lab") >= n_ids(), lambda: (count_dir(os.path.join(T, "work", "lab0"), ".lab"), n_ids())),
        ("features", "measuring pitch and spectrum", 18, lambda: n_ids() and count_dir(os.path.join(T, "work", "feat", "bap"), ".bap") >= n_ids() or exists(T, "work", "mono.ssml"), lambda: (count_dir(os.path.join(T, "work", "feat", "bap"), ".bap"), n_ids())),
        ("alignment", "aligning the texts with the recordings", 25, lambda: exists(T, "work", "mono.ssml"), None),
        ("units", "building the unit database", 10, lambda: exists(V, "units.bin"), None),
        ("marks", "pitch marks", 8, lambda: exists(V, "marks.bin"), None),
        ("models", "duration, pitch and spectrum models", 12, lambda: exists(V, "models.bin"), None),
        ("audio", "compressing the audio (Opus)", 8, lambda: exists(V, "voice.info"), None),
        ("prune", "removing the units the voice never uses", 8, lambda: exists(HOME, "pruned"), None),
        ("pack", "packing the voice and recording its sample", 3, lambda: exists(JOB, "done"), None),
    ]
state["stages"] = len(STAGES)
TOTAL_W = float(sum(s[2] for s in STAGES))
_stage_t = {}


def update_progress():
    """Overall progress from the finished stages and the current one; the time left from how fast it has gone so far."""
    # a stage is done when its own files say so or when a later stage is done (some files are deleted once used)
    last = -1
    for i, (key, title, w, done, count) in enumerate(STAGES):
        try:
            if done():
                last = i
        except Exception:
            pass
    cur = last + 1 if last + 1 < len(STAGES) else None
    done_w = float(sum(s[2] for s in STAGES[:last + 1]))
    if cur is None:
        state.update(progress=1.0, stage_no=len(STAGES), eta=0)
        return
    key, title, w, done, count = STAGES[cur]
    _stage_t.setdefault(key, time.time())
    frac, detail = None, ""
    if count:
        try:
            a, b = count()
            if b:
                frac = min(1.0, a / float(b))
                detail = "%d of %d" % (a, b)
        except Exception:
            pass
    if frac is None:
        # nothing to count: assume it goes at the pace of the stages before it, never claiming more than 90%
        rate = state.get("_rate")
        spent = time.time() - _stage_t[key]
        frac = min(0.9, spent / (rate * w)) if rate else 0.0
    p = (done_w + w * frac) / TOTAL_W
    spent_total = time.time() - state.get("_run_start", T0)
    if p > 0.02 and spent_total > 120:
        state["_rate"] = spent_total / (p * TOTAL_W)       # seconds per unit of weight, measured in this run
        state["eta"] = int(spent_total * (1 - p) / p)
    else:
        state["eta"] = None
    state.update(stage=key, stage_title=title, stage_no=cur + 1, progress=round(p, 4), detail=detail)


def _start(cmd, e, cwd, out=None):
    out = out or LOG
    if WIN:
        return subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, cwd=cwd, env=e,
                                creationflags=0x08000000 | 0x00000200)     # no window, own process group
    return subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, cwd=cwd, env=e, preexec_fn=os.setsid)


def run(cmd, env=None, cwd=None, parallel=False, quiet=False):
    """A training step (or, with parallel, several at once) in its own process group, so cancelling stops all of it."""
    global children
    cmds = cmd if parallel else [cmd]
    e = dict(os.environ)
    e.update(env or {})
    if not quiet:
        for c in cmds:
            log("$ " + " ".join(str(x) for x in c))
    children = [_start([str(x) for x in c], e, cwd, subprocess.DEVNULL if quiet else None) for c in cmds]
    last = 0
    while any(p.poll() is None for p in children):
        time.sleep(1)
        if cancelled():
            stop_children(cleanup=True)
            raise Stopped()
        if any(p.poll() not in (None, 0) for p in children):
            break
        if time.time() - last > 5:
            update_progress()
            save_status()
            last = time.time()
    bad = [(c, p.returncode) for c, p in zip(cmds, children) if p.poll() not in (None, 0)]
    if bad:
        stop_children()
        c, rc = bad[0]
        prog = c[1] if os.path.basename(str(c[0])).lower().startswith("python") and len(c) > 1 else c[0]
        raise RuntimeError("%s failed (exit %d): see log.txt" % (os.path.basename(str(prog)), rc))
    children = []


children = []


def stop_children(cleanup=False):
    """Ends the running steps. cleanup (only when the user stops the training): files written in the last two minutes may
    be cut short, so they are removed and their step makes them again. A step that failed by itself wrote its files
    completely (or not at all), and the next step may need them, so nothing is removed then."""
    global children
    for p in children:
        if p.poll() is not None:
            continue
        try:
            if WIN:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
            else:
                os.killpg(p.pid, signal.SIGTERM)
                for _ in range(20):
                    if p.poll() is not None:
                        break
                    time.sleep(0.5)
                else:
                    os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, OSError):
            pass
    children = []
    if not cleanup:
        return
    cut = time.time() - 120
    for root, dirs, files in os.walk(WORK):
        for f in files:
            q = os.path.join(root, f)
            try:
                if not os.path.islink(q) and os.path.getmtime(q) > cut:
                    os.remove(q)
            except OSError:
                pass


# ------------------------------------------------------------------ 1. recordings
def prepare():
    """corpus.tsv (Windows audio in any format soundfile reads: WAV, FLAC, MP3, OGG, Opus) -> SRC/metadata.csv + SRC/wavs/ID.wav"""

    from concurrent.futures import ProcessPoolExecutor
    rows = []
    for line in open(os.path.join(JOB, "corpus.tsv"), encoding="utf-8"):
        p = line.rstrip("\n").split("\t")
        if len(p) == 3 and p[2].strip():
            rows.append(p)
    os.makedirs(os.path.join(SRC, "wavs"), exist_ok=True)
    state["recordings"] = len(rows)
    ok, bad, secs = [], [], 0.0
    with ProcessPoolExecutor(CORES) as ex:
        futs = [ex.submit(_convert, r) for r in rows]
        for i, (r, f) in enumerate(zip(rows, futs)):
            try:
                d = f.result()
                if d < 0.3 or d > 40:
                    bad.append((r[1], "too short or too long (%.1f s)" % d))
                else:
                    ok.append(r)
                    secs += d
            except Exception as e:
                bad.append((r[1], str(e)[:120]))
            if i % 50 == 0:
                state.update(stage="prepare", stage_title=STAGES[0][1], stage_no=1, detail="%d of %d" % (i, len(rows)),
                             progress=round(STAGES[0][2] * i / max(1, len(rows)) / TOTAL_W, 4))
                save_status()
                if cancelled():
                    ex.shutdown(cancel_futures=True)
                    raise Stopped()
    for path, why in bad:
        log("skipped %s: %s" % (path, why))
    state.update(hours=round(secs / 3600, 2), recordings=len(ok), skipped=len(bad))
    if not ok:
        raise RuntimeError("none of the recordings could be read")
    with open(os.path.join(SRC, "metadata.csv.tmp"), "w", encoding="utf-8") as f:
        for i, _path, text in ok:
            f.write("%s|%s\n" % (i, " ".join(text.split())))
    os.replace(os.path.join(SRC, "metadata.csv.tmp"), os.path.join(SRC, "metadata.csv"))
    json.dump({"hours": state["hours"], "recordings": len(ok), "skipped": len(bad)}, open(os.path.join(HOME, "corpus.json"), "w"))
    log("%d recordings (%.2f hours), %d skipped" % (len(ok), secs / 3600, len(bad)))


def _convert(r):
    import soundfile as sf, soxr, numpy as np
    i, path, _text = r
    out = os.path.join(SRC, "wavs", i + ".wav")
    if os.path.exists(out):
        return sf.info(out).duration
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    x = x.mean(1)
    # quiet silence at both ends is fine; long silences make the alignment slower and worse: trim to 0.25 s
    thr = max(1e-4, float(np.abs(x).max()) * 0.02)
    loud = np.flatnonzero(np.abs(x) > thr)
    if len(loud):
        pad = int(0.25 * sr)
        x = x[max(0, loud[0] - pad):loud[-1] + pad]
    if sr != 24000:
        x = soxr.resample(x, sr, 24000, "VHQ")
    peak = float(np.abs(x).max()) or 1.0
    if peak > 0.99:
        x = x * (0.99 / peak)
    sf.write(out + ".tmp.wav", x, 24000, subtype="PCM_16")
    os.replace(out + ".tmp.wav", out)
    return len(x) / 24000.0


# ------------------------------------------------------------------ 2. training
def f0_range():
    lo, hi = (60, 300) if GENDER == "male" else (90, 450)
    return {"RHV_F0_MIN": str(cfg.get("f0_min") or lo), "RHV_F0_MAX": str(cfg.get("f0_max") or hi)}


LANG_DIRS = {"Arabic": "lang/Arabic", "English": "third_party/rhvoice-english", "French": "lang_fr/French", "ArabicEnglish": "lang/ArabicEnglish"}


def lang_dir():
    if os.environ.get("FASIH_LANGS"):
        return os.path.join(os.environ["FASIH_LANGS"], LANG)
    d = os.path.join(CODE, LANG_DIRS[LANG])
    if LANG == "ArabicEnglish" and not exists(d, "en", "cmulex.fst"):
        run(["bash", os.path.join(CODE, "lang", "build_bilingual.sh"), d], env={"RH": os.path.join(CODE, "build", "rhvoice")}, cwd=CODE)
    return d


def ctx():
    def stage(s):
        log("== " + s)
    c = pipeline_py.Ctx(CODE, os.path.dirname(lang_dir()), LABELS, BIN, LIB, run, CORES, LANG, GENDER, env=f0_range(), stage=stage)
    c.ldir = lang_dir()
    c.env.update(RHVOICE_LABELS=LABELS, WORKERS=str(CORES))
    return c


def train():
    c = ctx()
    if QUALITY == "compact":
        pipeline_py.compact(c, NAME, SRC, WORK)
    else:
        pipeline_py.premium(c, NAME, SRC, WORK)
        if not exists(HOME, "pruned"):
            state.update(stage="prune")
            save_status()
            pipeline_py.prune(c, WORK, NAME)
            open(os.path.join(HOME, "pruned"), "w").close()


# ------------------------------------------------------------------ 3. pack and sample
PREMIUM_FILES = ("voice.info", "voice.params", "units.bin", "audio.opa", "mel.bin", "marks.bin", "models.bin", "phonesim.txt",
                 "layout.txt", "phones.txt", "context.txt", "weights.txt", "eq.txt")


def manifest():
    """fasih-voice.json: what the add-on shows and installs the voice with (and the catalogue entry if it becomes official)."""
    m = {k: cfg.get(k, "") for k in ("name", "name_ar", "gender", "language", "quality", "version", "author", "description",
                                       "description_ar", "source", "license", "official_request")}
    m["name"] = VOICE_NAME
    m["id"] = re.sub(r"[^a-z0-9-]+", "-", VOICE_NAME.lower()).strip("-")
    m.update(hours=state.get("hours"), recordings=state.get("recordings"), trained=time.strftime("%Y-%m-%d"), trainer="Fasih %s" % cfg.get("fasih_version", ""))
    return m


def pack():
    z = os.path.join(JOB, "Fasih-voice-%s.zip" % VOICE_NAME.replace(" ", "-"))
    tmp = z + ".tmp"
    readme = "%s\n\n%s\n\nSource of the recordings: %s\nLicence: %s\nAuthor: %s\nTrained with Fasih's voice trainer (Fasih %s), compact HTS voice\n" % (
        NAME, cfg.get("description", ""), cfg.get("source", ""), cfg.get("license", ""), cfg.get("author", ""), cfg.get("fasih_version", ""))
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        if QUALITY == "compact":
            for f in ("voice.info", "voice.params"):
                zf.write(os.path.join(V, f), "data/" + f)
            zf.write(os.path.join(V, "24000", "bpf.txt"), "data/24000/bpf.txt")
            for f in sorted(os.listdir(os.path.join(V, "variants"))):
                zf.write(os.path.join(V, "variants", f), "variants/" + f)
        else:
            vq = _vq_units()
            for f in PREMIUM_FILES:
                p = os.path.join(V, f)
                if not os.path.exists(p):
                    continue
                if f == "voice.info":
                    # "Name Premium", as Fasih's own premium voices, so it can sit next to a compact voice of the same name
                    info = open(p, encoding="utf-8").read()
                    zf.writestr("data/voice.info", re.sub(r"(?m)^name=.*$", "name=" + VOICE_NAME, info))
                elif f == "units.bin":
                    zf.writestr("data/units.bin.q", vq(p))
                else:
                    zf.write(p, "data/" + f, compress_type=zipfile.ZIP_STORED if f == "audio.opa" else zipfile.ZIP_DEFLATED)
            readme = readme.replace("compact HTS voice", "premium unit-selection voice")
        zf.writestr("README.md", readme)
        zf.writestr("fasih-voice.json", json.dumps(manifest(), ensure_ascii=False, indent=1))
    _replace(tmp, z)
    log("voice pack: %s (%.1f MB)" % (z, os.path.getsize(z) / 1e6))
    return z


def _vq_units():
    """make_packs.py's vq_units, without running the rest of that script."""
    src = open(os.path.join(CODE, "tools", "make_packs.py"), encoding="utf-8").read()
    a = src.index("def vq_units(")
    b = src.index("\ndef transpose_units(")
    ns = {"os": os, "sys": sys, "REPO": CODE}
    exec(src[a:b], ns)
    return ns["vq_units"]


def _engine():
    """An engine data folder with the new voice and its language, and sample.py, which speaks with it."""
    data = os.path.join(HOME, "sampledata")
    if os.path.exists(data):
        pipeline_py._rmtree_links(data)
    vd = os.path.join(data, "voices", NAME)
    if QUALITY == "compact":
        os.makedirs(os.path.join(vd, "24000"))
        for f in ("voice.info", "voice.params"):
            shutil.copy(os.path.join(V, f), vd)
        shutil.copy(os.path.join(V, "24000", "bpf.txt"), os.path.join(vd, "24000"))
        shutil.copy(os.path.join(V, "variants", "base.data"), os.path.join(vd, "24000", "voice.data"))
        if exists(V, "variants", "ms_gain.txt"):
            shutil.copy(os.path.join(V, "variants", "ms_gain.txt"), os.path.join(vd, "24000"))
    else:
        pipeline_py.link_dir(V, vd)
    pipeline_py.link_dir(lang_dir(), os.path.join(data, "languages", LANG))
    code = r'''
import sys, os, tempfile, wave, numpy as np
from ctypes import *
lib = CDLL(sys.argv[1]); data, voice, out = sys.argv[2], sys.argv[3], sys.argv[4]; text = open(sys.argv[5], encoding="utf-8").read()
LEVEL = out == "-"         # measure: each line spoken, the mean speech level printed (dBFS)
SR_CB = CFUNCTYPE(c_int, c_int, c_void_p); SPEECH_CB = CFUNCTYPE(c_int, POINTER(c_short), c_uint, c_void_p)
MARK_CB = CFUNCTYPE(c_int, c_char_p, c_void_p); WORD_CB = CFUNCTYPE(c_int, c_uint, c_uint, c_void_p)
AUDIO_CB = CFUNCTYPE(c_int, c_char_p, c_void_p); DONE_CB = CFUNCTYPE(None, c_void_p)
class Callbacks(Structure):
    _fields_ = [("set_sample_rate", SR_CB), ("play_speech", SPEECH_CB), ("process_mark", MARK_CB), ("word_starts", WORD_CB),
                ("word_ends", WORD_CB), ("sentence_starts", WORD_CB), ("sentence_ends", WORD_CB), ("play_audio", AUDIO_CB), ("done", DONE_CB)]
class Init(Structure):
    _fields_ = [("data_path", c_char_p), ("config_path", c_char_p), ("resource_paths", POINTER(c_char_p)), ("callbacks", Callbacks), ("options", c_uint)]
class Params(Structure):
    _fields_ = [("voice_profile", c_char_p), ("absolute_rate", c_double), ("absolute_pitch", c_double), ("absolute_volume", c_double),
                ("relative_rate", c_double), ("relative_pitch", c_double), ("relative_volume", c_double), ("punctuation_mode", c_int),
                ("punctuation_list", c_char_p), ("capitals_mode", c_int), ("flags", c_int)]
lib.RHVoice_new_tts_engine.argtypes = (POINTER(Init),); lib.RHVoice_new_tts_engine.restype = c_void_p
lib.RHVoice_new_message.argtypes = (c_void_p, c_char_p, c_uint, c_int, POINTER(Params), c_void_p); lib.RHVoice_new_message.restype = c_void_p
lib.RHVoice_speak.argtypes = (c_void_p,); lib.RHVoice_delete_message.argtypes = (c_void_p,)
buf = []; rate = [24000]
def on_sr(r, ud): rate[0] = r; return 1
def on_speech(s, n, ud): buf.append(np.ctypeslib.as_array(s, (n,)).copy()); return 1
cbs = Callbacks(SR_CB(on_sr), SPEECH_CB(on_speech), MARK_CB(lambda *a: 1), WORD_CB(lambda *a: 1), WORD_CB(lambda *a: 1),
                WORD_CB(lambda *a: 1), WORD_CB(lambda *a: 1), AUDIO_CB(lambda *a: 1), DONE_CB(lambda *a: None))
eng = lib.RHVoice_new_tts_engine(byref(Init(data.encode(), tempfile.mkdtemp().encode(), (c_char_p * 1)(None), cbs, 0)))
assert eng, "the engine did not start"
p = Params(voice.encode(), 0, 0, 0, 1, 1, 1, 0, None, 0, 0); b = text.encode("utf-8")
if LEVEL:
    lv = []
    for line in text.splitlines():
        if not line.strip():
            continue
        del buf[:]
        b = line.encode("utf-8")
        m = lib.RHVoice_new_message(eng, b, len(b), 0, byref(p), None)
        if not m:
            continue
        lib.RHVoice_speak(m); lib.RHVoice_delete_message(m)
        if buf:
            x = np.concatenate(buf).astype(np.float64) / 32768
            x = x[np.abs(x) > 0.01]
            if len(x):
                lv.append(np.sqrt((x ** 2).mean()))
    print("LEVEL %.2f" % (20 * np.log10(np.mean(lv))))
    raise SystemExit(0)
m = lib.RHVoice_new_message(eng, b, len(b), 0, byref(p), None); assert m, "the engine refused the text"
lib.RHVoice_speak(m); lib.RHVoice_delete_message(m)
x = np.concatenate(buf) if buf else np.zeros(1, np.int16)
with wave.open(out, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate[0]); w.writeframes(x.astype("<i2").tobytes())
print("sample: %.1f s" % (len(x) / rate[0]))
'''
    open(os.path.join(HOME, "sample.py"), "w").write(code)
    return data


TARGET_DB = -27.0     # the speech level of Fasih's premium voices, matched to the compact ones


def match_level():
    """A premium voice speaks at the level of its recordings; Fasih's premium voices are all matched to one level
    (a voice that is too loud also clips). The level is measured on a dozen of its own sentences and written as
    level_db in weights.txt."""
    w = os.path.join(V, "weights.txt")
    lines = open(w, encoding="utf-8").read().splitlines() if os.path.exists(w) else []
    if any(l.startswith("level_db ") for l in lines):
        return
    rows = [l.rstrip("\n").split("\t") for l in open(os.path.join(WORK, "corpus", "text.tsv"), encoding="utf-8")]
    texts = [r[2] for r in rows if len(r) >= 3][::max(1, len(rows) // 12)][:12]
    data = _engine()
    open(os.path.join(HOME, "level.txt"), "w", encoding="utf-8").write("\n".join(texts))
    out = os.path.join(HOME, "level.out")
    with open(out, "w") as f:
        p = subprocess.run([sys.executable, os.path.join(HOME, "sample.py"), LIB, data, NAME, "-", os.path.join(HOME, "level.txt")],
                           stdout=f, stderr=subprocess.STDOUT, creationflags=0x08000000 if WIN else 0)
    got = re.findall(r"LEVEL (-?[\d.]+)", open(out).read())
    if p.returncode != 0 or not got:
        log("the level could not be measured; the voice keeps its own level")
        return
    db = round(max(-24.0, min(6.0, TARGET_DB - float(got[0]))), 1)
    lines.append("level_db %.1f" % db)
    open(w, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    log("speech level %.1f dBFS, matched to %.0f dBFS: level_db %.1f" % (float(got[0]), TARGET_DB, db))


def sample():
    """sample.wav: the new voice saying the sample text (prepared by the add-on the way Fasih prepares text when speaking)."""
    text = cfg.get("sample_text") or NAME
    data = _engine()
    open(os.path.join(HOME, "sample.txt"), "w", encoding="utf-8").write(text)
    run([sys.executable, os.path.join(HOME, "sample.py"), LIB, data, NAME, os.path.join(JOB, "sample.wav.tmp"), os.path.join(HOME, "sample.txt")])
    _replace(os.path.join(JOB, "sample.wav.tmp"), os.path.join(JOB, "sample.wav"))


# ------------------------------------------------------------------ main
def main():
    lock = open(os.path.join(HOME, "lock"), "w")
    try:
        if WIN:
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("already running")
        return 0
    for f in ("cancel", "done"):
        try:
            os.remove(os.path.join(JOB, f))
        except OSError:
            pass
    if os.path.exists(os.path.join(HOME, "corpus.json")):
        state.update(json.load(open(os.path.join(HOME, "corpus.json"))))
    state["_run_start"] = time.time()
    log("training %s: %s, %s, %s, %d cores" % (NAME, LANG, QUALITY, GENDER, CORES))
    try:
        update_progress()
        save_status()
        if not exists(SRC, "metadata.csv"):
            prepare()
        train()
        update_progress()
        state.update(stage="pack", stage_title=STAGES[-1][1], stage_no=len(STAGES))
        save_status()
        if QUALITY == "premium":
            try:
                match_level()
            except Exception as e:
                log("the level could not be matched: %s" % e)
        z = pack()
        try:
            sample()
        except Exception as e:
            log("the sample could not be made: %s" % e)
        open(os.path.join(JOB, "done"), "w").close()
        state.update(state="done", progress=1.0, eta=0, pack=os.path.basename(z), size=os.path.getsize(z))
        log("finished in %d minutes" % ((time.time() - state["_run_start"]) / 60))
    except Stopped:
        state.update(state="stopped")
        log("stopped; run again to continue")
    except Exception as e:
        stop_children()
        state.update(state="failed", error=str(e) or e.__class__.__name__)
        log("FAILED: %s" % state["error"])
    finally:
        state["finished"] = time.time()
        for _ in range(10):
            save_status()
            if not os.path.exists(os.path.join(JOB, "status.json.tmp")):
                break
            time.sleep(1)
    return 0


def _term(*a):
    open(os.path.join(JOB, "cancel"), "w").close()


signal.signal(signal.SIGTERM, _term)
if not WIN:
    signal.signal(signal.SIGHUP, _term)
if __name__ == "__main__":
    sys.exit(main())
