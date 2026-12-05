# %% [code]
# %% [code]
# Fasih: train Bassam (bilingual Arabic + English), compact first, then premium, over as many Kaggle sessions as needed.
# Every session picks up where the last one stopped: before Kaggle's 12-hour limit the work so far is saved to the
# private dataset riadassoum/bassam-work, and the next session restores it. Finished voices go to riadassoum/bassam-voices.
# Just press Run All in each session until it prints ALL DONE.
import subprocess, os, glob, zipfile, sys, time, json, signal
T0 = time.time()
STOP_AT = 10.75 * 3600          # stop training at 10 h 45 min: the save needs time before the 12-hour limit
SAVE_EVERY = 25 * 60            # and save a copy every 25 minutes, so a session that dies early loses little
def sh(c, check=True): print("$", c, flush=True); return subprocess.run(c, shell=True, check=check)
def hrs(): return "%.1f h" % ((time.time() - T0) / 3600)
os.environ["KAGGLE_API_TOKEN"] = "YOUR_KAGGLE_TOKEN"
# install only these, never touching Kaggle's own numpy/scipy (a changed numpy can bring the session down)
sh("python3 -c 'import numpy;print(numpy.__version__)' > /tmp/np.txt; pip install -q --no-deps pyworld pysptk || pip install -q pyworld pysptk \"numpy==$(cat /tmp/np.txt)\"")
sh("pip install -q kaggle")
sh("python3 -c 'import pyworld, pysptk; print(\"pyworld and pysptk ready\")'")

# ---------------------------------------------------------------- code and engine
W = "/tmp/w"; os.makedirs(W, exist_ok=True)
# Kaggle unpacks uploaded archives: copy the folders, then restore what unpacking loses (exec flags, library links)
CODE = os.path.dirname(glob.glob("/kaggle/input/**/Fasih/train_compact_voice.sh", recursive=True)[0])
BIN = glob.glob("/kaggle/input/**/rhvoice/b/src/utils/RHVoice-make-hts-labels", recursive=True)[0].split("/b/src/")[0]
sh(f"cp -r {CODE} {W}/Fasih && mkdir -p {W}/build && cp -r {BIN} {W}/build/rhvoice")
sh(f"chmod -R u+x {W}/build/rhvoice/b {W}/Fasih/unit/bin; find {W}/Fasih -name '*.sh' -exec chmod +x {{}} +")
for d, lib in [("core", "libRHVoice_core"), ("lib", "libRHVoice")]:
    base = f"{W}/build/rhvoice/b/src/{d}"
    real = max(glob.glob(f"{base}/{lib}.so*"), key=os.path.getsize)
    for name in [f"{lib}.so", f"{lib}.so.1"]:
        t = f"{base}/{name}"
        if os.path.realpath(t) != os.path.realpath(real): sh(f"rm -f {t}; ln -s {os.path.basename(real)} {t}")
RB = f"{W}/build/rhvoice/b"
sh(f"mkdir -p {W}/Fasih/build/rhvoice && ln -sfn {RB} {W}/Fasih/build/rhvoice/b")

# ---------------------------------------------------------------- the work saved by earlier sessions
C, P = "/tmp/comp", "/tmp/prem"
STATE = "riadassoum/bassam-work"
r = sh(f"mkdir -p /tmp/rs && kaggle datasets download {STATE} -p /tmp/rs --unzip -q", check=False)
part = sorted(glob.glob("/tmp/rs/**/state.dat", recursive=True))
if r.returncode == 0 and part:
    sh(f"tar -xf {part[0]} -C / && rm -rf /tmp/rs")
    # files that were being written while the copy was made may be cut short: remove them, their stage makes them again
    if os.path.exists(f"{C}/saved_at"):
        cut = float(open(f"{C}/saved_at").read()) - 240
        for root in (C, P):
            for dp, dn, fn in os.walk(root):
                for n in fn:
                    q = os.path.join(dp, n)
                    if n not in ("progress.txt", "saved_at", "published_compact", "published_premium") and not os.path.islink(q) and os.path.getmtime(q) > cut:
                        os.remove(q)
    print("restored the saved work:", open(f"{C}/progress.txt").read() if os.path.exists(f"{C}/progress.txt") else "", flush=True)
else:
    print("no saved work yet: starting from the beginning", flush=True)
def progress(msg):
    os.makedirs(C, exist_ok=True)
    with open(f"{C}/progress.txt", "a") as f: f.write(time.strftime("%Y-%m-%d %H:%M ") + msg + "\n")
    print("PROGRESS:", msg, flush=True)

# ---------------------------------------------------------------- recordings: MP3 -> 24 kHz mono 16-bit WAV (every session)
import soundfile as sf, soxr, numpy as np
from concurrent.futures import ProcessPoolExecutor
S = "/tmp/src"; os.makedirs(S + "/wavs", exist_ok=True)
for z in sorted(glob.glob("/kaggle/input/**/Bassam-*.zip", recursive=True)): zipfile.ZipFile(z).extractall("/tmp/mp3")
MP3 = sorted(glob.glob("/kaggle/input/**/*.mp3", recursive=True)) + sorted(glob.glob("/tmp/mp3/**/*.mp3", recursive=True))
print(len(MP3), "recordings", flush=True)
def conv(f):
    o = S + "/wavs/" + os.path.basename(f)[:-4] + ".wav"
    if os.path.exists(o): return
    x, sr = sf.read(f); x = x.mean(1) if x.ndim > 1 else x
    if sr != 24000: x = soxr.resample(x, sr, 24000, "VHQ")
    sf.write(o, x, 24000, subtype="PCM_16")
with ProcessPoolExecutor(4) as p: list(p.map(conv, MP3, chunksize=64))
sh("rm -rf /tmp/mp3")
sh(f"cp {glob.glob('/kaggle/input/**/metadata.csv', recursive=True)[0]} {S}/metadata.csv; ls {S}/wavs | wc -l")
# the saved work leaves out the audio (it is made again above): put it back where the pipelines expect it
for root in (C, P):
    wd = f"{root}/corpus/wav"
    if os.path.exists(f"{root}/corpus/text.tsv") and (not os.path.isdir(wd) or not os.listdir(wd)):
        sh(f"mkdir -p {root}/corpus/wav && cp -l {S}/wavs/*.wav {root}/corpus/wav/ 2>/dev/null || cp {S}/wavs/*.wav {root}/corpus/wav/")

# ---------------------------------------------------------------- saving
def save(why):
    """the whole work folder, without the audio, as one file Kaggle will not unpack"""
    progress("saving (" + why + ") at " + hrs())
    sh("rm -rf /tmp/st && mkdir -p /tmp/st")
    open(f"{C}/saved_at", "w").write(str(time.time()))
    dirs = " ".join(d[1:] for d in (C, P) if os.path.isdir(d))
    # training keeps writing while this runs: tar then warns "file changed as we read it" and exits with 1, which is only a
    # warning (2 is a real error). Such files are newer than saved_at, so the next restore removes them and their step redoes them.
    r = sh(f"tar -cf /tmp/st/state.dat -C / --warning=no-file-changed --warning=no-file-removed --ignore-failed-read --exclude=tmp/comp/corpus/wav --exclude=tmp/prem/corpus/wav {dirs}", check=False)
    if r.returncode not in (0, 1) or not os.path.exists("/tmp/st/state.dat"):
        print("the copy could not be packed (tar exit %d): training goes on, the next save tries again" % r.returncode, flush=True)
        sh("rm -rf /tmp/st"); return
    sh("ls -la /tmp/st")
    json.dump({"title": "Bassam work (Fasih)", "id": STATE, "licenses": [{"name": "other"}]}, open("/tmp/st/dataset-metadata.json", "w"))
    if sh(f"cd /tmp/st && kaggle datasets version -p . -m '{why}' -q", check=False).returncode != 0:
        if sh("cd /tmp/st && kaggle datasets create -p . -q", check=False).returncode != 0:
            print("the upload failed: training goes on, the next save tries again", flush=True)
    sh("rm -rf /tmp/st"); print("saved at", hrs(), flush=True)

def publish(folder, name):
    """a finished voice into riadassoum/bassam-voices (created the first time, a new version after)"""
    O = "/kaggle/working/out"; sh(f"mkdir -p {O} && rm -rf {O}/{name} && cp -r {folder} {O}/{name}")
    json.dump({"title": "Bassam voices (Fasih)", "id": "riadassoum/bassam-voices", "licenses": [{"name": "other"}]}, open(f"{O}/dataset-metadata.json", "w"))
    if sh(f"cd {O} && kaggle datasets version -p . -m '{name}' -r tar -q", check=False).returncode != 0:
        sh(f"cd {O} && kaggle datasets create -p . -r tar -q")
    progress(name + " published to riadassoum/bassam-voices")

def run(cmd, label):
    """run a resumable training stage; True if it finished, False if time ran out (the work is then saved)"""
    progress(label + " started at " + hrs())
    pr = subprocess.Popen(cmd, shell=True, preexec_fn=os.setsid)
    last = time.time()
    while pr.poll() is None:
        time.sleep(30)
        if time.time() - T0 > STOP_AT:
            os.killpg(pr.pid, signal.SIGTERM); time.sleep(20)
            try: os.killpg(pr.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            # files written in the last minutes may be cut short: remove them, the stage makes them again
            sh(f"find {C} {P} -type f -mmin -4 -not -name progress.txt -delete 2>/dev/null", check=False)
            progress(label + " stopped by the time limit at " + hrs())
            save(label + ": stopped at the time limit")
            print("SESSION DONE: press Run All again in a new session to continue", flush=True)
            return False
        if time.time() - last > SAVE_EVERY:
            changed = subprocess.run(f"find {C} {P} -type f -newer {C}/saved_at 2>/dev/null | head -1", shell=True, capture_output=True, text=True).stdout.strip() if os.path.exists(f"{C}/saved_at") else "yes"
            if changed: save(label + ": periodic copy")
            last = time.time()
    if pr.returncode != 0:
        progress(label + " FAILED (exit %d) at %s" % (pr.returncode, hrs())); save(label + ": failed")
        raise SystemExit("training failed: see the log above")
    progress(label + " finished at " + hrs())
    return True

env = f"RHV_BUILD={RB} WORKERS=4"
# ---------------------------------------------------------------- 1. compact
if not os.path.exists(f"{C}/published_compact"):
    if not run(f"cd {W}/Fasih && {env} bash train_compact_voice.sh Bassam {S} {C} ArabicEnglish male 2>&1 | grep -v '^tree\\|^stats' | tail -60", "compact"):
        sys.exit(0)
    publish(f"{C}/voice/Bassam", "Bassam-compact")
    open(f"{C}/published_compact", "w").write("1")
    save("compact finished")

# ---------------------------------------------------------------- 2. premium: reuses compact's audio and alignment
if not os.path.exists(f"{C}/published_premium"):
    if not os.path.exists(f"{P}/work/align"):
        sh(f"mkdir -p {P}/work {P}/corpus && cp /tmp/comp/corpus/text.tsv {P}/corpus/ && mkdir -p {P}/corpus/wav && (cp -l {S}/wavs/*.wav {P}/corpus/wav/ 2>/dev/null || cp {S}/wavs/*.wav {P}/corpus/wav/)")
        for f in ["ids.txt", "input.ssml", "mono.ssml", "mono", "full", "align", "align_models.pkl"]:
            sh(f"cp -r /tmp/comp/train/work/{f} {P}/work/")
    if not run(f"cd {W}/Fasih && {env} bash train_premium_voice.sh Bassam {S} {P} ArabicEnglish male 2>&1 | tail -40", "premium"):
        sys.exit(0)
    sh(f"mkdir -p /tmp/pv && cd {P}/voice/Bassam && cp $(ls | grep -v 'audio.pcm\\|unit_labels.txt') /tmp/pv/")
    publish("/tmp/pv", "Bassam-premium")
    open(f"{C}/published_premium", "w").write("1")
    save("premium finished")
print("ALL DONE: both voices are in riadassoum/bassam-voices", flush=True)
