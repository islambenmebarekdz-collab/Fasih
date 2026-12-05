"""Fasih's voice training without a Unix shell: the steps of train_compact_voice.sh (with tools/new_voice.sh,
tools/pipeline.sh, scripts/run_voice.sh, tools/final_trees.sh, tools/calib.sh), unit/train_voice.sh and
unit/prune_voice.sh, in Python, so the trainer runs natively on Windows (it runs on Linux too, the same way).
Every step is skipped when its result is already there, exactly as in the shell scripts, so a stopped training
continues where it was. Directory links are symbolic links on Linux and junctions on Windows (no administrator
rights needed), file links are hard links; where the disk cannot link, files are copied.

The training scripts are run as they are (scripts/, unit/, tools/ of the repository, shipped with the add-on in
trainer/code), each in its own process through the run() function the caller gives, which can stop them.
Author: Riad Assoum (Fasih), GPL-3.0."""
import os
import shutil
import sys

PY = sys.executable
WIN = os.name == "nt"


# ------------------------------------------------------------------ links
def link_dir(src, dst):
    """dst becomes the folder src (a link, or a copy where links are impossible)."""
    if os.path.lexists(dst):
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        if WIN:
            import _winapi
            _winapi.CreateJunction(os.path.abspath(src), os.path.abspath(dst))
        else:
            os.symlink(os.path.abspath(src), dst)
        if os.path.isdir(dst):
            return
    except (OSError, AttributeError, ImportError):
        pass
    if os.path.lexists(dst):
        try:
            os.rmdir(dst)
        except OSError:
            os.remove(dst)
    shutil.copytree(src, dst)


def link_file(src, dst):
    if os.path.lexists(dst):
        os.remove(dst)
    try:
        os.link(os.path.realpath(src), dst)
    except OSError:
        shutil.copy2(src, dst)


def link_all(src_dir, dst_dir, skip):
    """Every file of src_dir into dst_dir except those whose names match the regular expression skip (new_voice.sh's link())."""
    import re
    os.makedirs(dst_dir, exist_ok=True)
    for f in sorted(os.listdir(src_dir)):
        if not re.search(skip, f):
            link_file(os.path.join(src_dir, f), os.path.join(dst_dir, f))


def count(d, ext):
    try:
        return sum(1 for f in os.listdir(d) if f.endswith(ext))
    except OSError:
        return 0


def ok(*p):
    p = os.path.join(*p)
    return os.path.exists(p) and os.path.getsize(p) > 0


class Ctx:
    """Where things are. code: folder with scripts/, unit/, tools/, engine/, addon_src/ (the repository's layout).
    langs: folder of language folders (Arabic, English, French, ArabicEnglish). labels_exe: RHVoice-make-hts-labels.
    bin_dir: fasih-us-encode / fasih-us-usage. rhvoice_lib: the engine library (libRHVoice.so or RHVoice.dll)."""

    def __init__(self, code, langs, labels_exe, bin_dir, rhvoice_lib, run, workers, lang, gender, env=None, stage=None):
        self.code, self.langs, self.labels, self.bin, self.lib = code, langs, labels_exe, bin_dir, rhvoice_lib
        self.run, self.W, self.lang, self.gender = run, max(1, workers), lang, gender
        self.env = dict(env or {})
        self.env.update(RHV_LANG=lang, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        self.stage = stage or (lambda s: None)
        self.ldir = os.path.join(langs, lang)

    def py(self, args, cwd, env=None):
        e = dict(self.env)
        e.update(env or {})
        self.run([PY] + list(args), env=e, cwd=cwd)

    def parallel(self, cmds, cwd, env=None):
        """Several commands at once (the shell scripts' "&" and "wait")."""
        e = dict(self.env)
        e.update(env or {})
        self.run(cmds, env=e, cwd=cwd, parallel=True)

    def exe(self, name):
        return os.path.join(self.bin, name + (".exe" if WIN else ""))


def make_root(c, R):
    """A training root as the shell scripts set it up: data/ (the language and a stand-in voice for the labeller),
    lang/ (the language), scripts/ (a copy of the training scripts), labelcfg/, corpus/, work/."""
    for d in ("work", "corpus/wav", "labelcfg", "data/languages", "data/voices"):
        os.makedirs(os.path.join(R, d), exist_ok=True)
    link_dir(c.ldir, os.path.join(R, "data", "languages", c.lang))
    link_dir(c.ldir, os.path.join(R, "lang", c.lang))
    ref = os.path.join(R, "data", "voices", "ref")
    if not os.path.exists(ref):
        # the labeller only needs the language; a voice of it is listed so the language is loaded, as in the shell setup
        os.makedirs(os.path.join(ref, "24000"))
        with open(os.path.join(ref, "voice.info"), "w") as f:
            f.write("name=Ref\nlanguage=%s\ngender=male\nformat=4\nrevision=1\n" % c.lang)
        shutil.copy(os.path.join(c.code, "engine", "bpf.txt"), os.path.join(ref, "24000"))
    sd = os.path.join(R, "scripts")
    os.makedirs(sd, exist_ok=True)
    for f in os.listdir(os.path.join(c.code, "scripts")):
        if f.endswith((".py", ".tsv")):
            shutil.copy(os.path.join(c.code, "scripts", f), sd)
    tl = os.path.join(R, "tools")
    if not os.path.exists(tl):
        link_dir(os.path.join(c.code, "tools"), tl)


def corpus(c, src, R):
    """metadata.csv + wavs/ -> R/corpus/wav at 24 kHz and R/corpus/text.tsv (id, seconds, text)."""
    if ok(R, "corpus", "text.tsv"):
        return
    c.stage("corpus: 24 kHz audio and text")
    c.py([os.path.abspath(__file__), "corpus", src, os.path.join(R, "corpus"), str(c.W)], cwd=R)


def labels(c, R):
    if ok(R, "work", "ids.txt") and count(os.path.join(R, "work", "lab0"), ".lab") >= n_ids(R):
        return
    c.stage("labels")
    e = dict(c.env, RHVOICE_DATA_PATH=os.path.join(R, "data"), RHVOICE_CONFIG_PATH=os.path.join(R, "labelcfg"))
    for attempt in range(2):
        c.py(["scripts/make_ssml.py", "corpus/text.tsv", "work/input.ssml", "work/ids.txt"], cwd=R)
        lab0 = os.path.join(R, "work", "lab0")
        shutil.rmtree(lab0, ignore_errors=True)
        os.makedirs(lab0)
        try:
            c.run([c.labels, "-p", "u", "work/input.ssml", "work/lab0"], env=e, cwd=R)
            return
        except RuntimeError:
            if attempt:
                raise
        # one sentence the language cannot read at all (only symbols, only foreign letters...) stops the labeller for
        # every sentence: find those sentences, leave them out (the log lists them) and label again
        bad = _unreadable(c, R, e)
        if not bad:
            raise RuntimeError("the labeller failed, but no single sentence could be blamed: see log.txt")
        rows = open(os.path.join(R, "corpus", "text.tsv"), encoding="utf-8").read().splitlines(True)
        if len(bad) > max(20, len(rows) // 20):
            raise RuntimeError("%d sentences cannot be read in this language: is the language right?" % len(bad))
        keep = [r for r in rows if r.split("\t", 1)[0] not in bad]
        for r in rows:
            if r.split("\t", 1)[0] in bad:
                c.stage("left out, unreadable text: " + r.rstrip("\n"))
        with open(os.path.join(R, "corpus", "text.tsv"), "w", encoding="utf-8") as f:
            f.writelines(keep)


def _unreadable(c, R, e):
    """The ids of the sentences the labeller refuses, found by labelling the document in pieces and halving the pieces that fail."""
    import re
    ssml = open(os.path.join(R, "work", "input.ssml"), encoding="utf-8").read()
    head = ssml.split("\n", 1)[0] + "\n"
    sents = re.findall(r"^<s>.*</s>$", ssml, re.M)
    ids = open(os.path.join(R, "work", "ids.txt")).read().split()
    T = os.path.join(R, "work", "labtest")
    c.stage("finding the sentences the language cannot read")

    def fails(lo, hi):
        shutil.rmtree(T, ignore_errors=True)
        os.makedirs(os.path.join(T, "out"))
        with open(os.path.join(T, "t.ssml"), "w", encoding="utf-8") as f:
            f.write(head + "\n".join(sents[lo:hi]) + "\n</speak>\n")
        try:
            try:
                c.run([c.labels, "-p", "u", os.path.join(T, "t.ssml"), os.path.join(T, "out")], env=e, cwd=R, quiet=True)
            except TypeError:       # a run() without quiet
                c.run([c.labels, "-p", "u", os.path.join(T, "t.ssml"), os.path.join(T, "out")], env=e, cwd=R)
            return False
        except RuntimeError:
            return True
    bad, stack = [], []
    step = 500
    for lo in range(0, len(sents), step):
        if fails(lo, min(len(sents), lo + step)):
            stack.append((lo, min(len(sents), lo + step)))
    while stack:
        lo, hi = stack.pop()
        if hi - lo == 1:
            bad.append(ids[lo])
            continue
        mid = (lo + hi) // 2
        for a, b in ((lo, mid), (mid, hi)):
            if fails(a, b):
                stack.append((a, b))
    shutil.rmtree(T, ignore_errors=True)
    c.stage("%d sentence(s) cannot be read and are left out" % len(bad))
    return set(bad)


def n_ids(R):
    with open(os.path.join(R, "work", "ids.txt")) as f:
        return sum(1 for _ in f)


def split_runs(c, script, out, N, R, env=None):
    cmds = [[PY, script, *( ["corpus/wav"] if script.endswith("feats.py") else [] ), out, str(N * k // c.W), str(N * (k + 1) // c.W)] for k in range(c.W)]
    c.parallel(cmds, cwd=R, env=env)


def align(c, R, workers=None):
    if ok(R, "work", "mono.ssml"):
        return
    c.stage("alignment")
    w = ["--workers", str(workers)] if workers else []
    c.py(["scripts/align.py", "init"] + w, cwd=R)
    for _ in range(4):
        c.py(["scripts/align.py", "iter"] + w, cwd=R)
    for _ in range(2):
        c.py(["scripts/align.py", "iter", "--pauses"] + w, cwd=R)
    c.py(["scripts/align.py", "final", "--pauses"] + w, cwd=R)
    c.py(["scripts/full_labels.py"], cwd=R, env={"RHVOICE_LABELS": c.labels, "RHVOICE_LABEL_CONFIG": os.path.join(R, "labelcfg")})


# ------------------------------------------------------------------ compact
def compact(c, name, src, out_root):
    """train_compact_voice.sh NAME SRC OUT LANG GENDER: the finished voice in OUT/voice/NAME."""
    R = os.path.join(out_root, "train")
    make_root(c, R)
    corpus(c, src, R)
    W2 = os.path.join(R, "work")
    tr = {"RHV_MGC_DIM": "40", "RHV_MGC_DIR": "feat2"}
    if not ok(W2, "train2v2", "tree_mgc_4.pkl"):
        # tools/pipeline.sh
        labels(c, R)
        N = n_ids(R)
        if count(os.path.join(W2, "feat", "bap"), ".bap") < N:
            c.stage("features")
            split_runs(c, "scripts/feats.py", "work/feat", N, R)
        if count(os.path.join(W2, "feat2", "vuv"), ".vuv") < N:
            c.stage("40-coef spectrum")
            split_runs(c, "scripts/feats2.py", "work/feat2", N, R)
        # scripts/run_voice.sh
        align(c, R)
        e1 = dict(tr, RHV_MIN_OCC_MGC="200", RHV_TRAIN_DIR="train1")
        os.makedirs(os.path.join(W2, "train1"), exist_ok=True)
        if not ok(W2, "train1", "codes.npy"):
            c.stage("stats 1")
            c.py(["scripts/train.py", "stats"], cwd=R, env=e1)
        c.stage("trees 1")
        c.py(["scripts/train.py", "trees"], cwd=R, env=e1)
        if not ok(W2, "train2", "codes.npy"):
            c.stage("context realign")
            c.py(["scripts/train.py", "realign"], cwd=R, env=e1)
            os.makedirs(os.path.join(W2, "train2"), exist_ok=True)
            c.stage("stats 2")
            c.py(["scripts/train.py", "stats"], cwd=R, env=dict(e1, RHV_TRAIN_DIR="train2"))
        e2 = dict(e1, RHV_TRAIN_DIR="train2")
        c.stage("trees 2")
        c.py(["scripts/train.py", "trees"], cwd=R, env=e2)
        c.py(["scripts/train.py", "gv"], cwd=R, env=e2)
        # tools/final_trees.sh . train2: the same, with larger spectrum trees
        link_all(os.path.join(W2, "train2"), os.path.join(W2, "train2v2"), r"^(tree_mgc|leafof_mgc|gv\.npz)")
        c.py(["scripts/train.py", "trees", "0.5"], cwd=R, env=dict(tr, RHV_TRAIN_DIR="train2v2", RHV_ONLY_STREAMS="mgc", RHV_MIN_OCC_MGC="50"))
    if not ok(W2, "calib.txt"):
        with open(os.path.join(W2, "ids.txt")) as f, open(os.path.join(W2, "calib.txt"), "w") as g:
            for i, line in enumerate(f, 1):
                if i % 60 == 20:
                    g.write(line)
    if not ok(W2, "train2v2", "vratio.npy"):
        calib(c, R, "train2v2")
    # tools/new_voice.sh
    if not ok(W2, "train2v3", "tree_dur_None.pkl"):
        link_all(os.path.join(W2, "train2v2"), os.path.join(W2, "train2v3"), r"^(tree_dur|leafof_dur)")
        c.stage("duration")
        c.py(["scripts/train.py", "trees"], cwd=R, env=dict(tr, RHV_TRAIN_DIR="train2v3", RHV_ONLY_STREAMS="dur", RHV_DUR_FINAL_CAP="1.5", RHV_DUR_SPLIT_PAU="1"))
    if not ok(W2, "train2v4_lf0st", "st_lf0_4.npy"):
        c.stage("pitch statistics")
        c.py(["scripts/train.py", "stats"], cwd=R, env=dict(tr, RHV_TRAIN_DIR="train2v4_lf0st", RHV_VOICED_OK="h,Q", RHV_LF0_CLEAN="1", RHV_STATS_NO_MGC="1"))
    if not ok(W2, "train2v5", "tree_lf0_4.pkl"):
        link_all(os.path.join(W2, "train2v3"), os.path.join(W2, "train2v5"), r"^(tree_lf0|leafof_lf0|st_lf0)")
        for f in os.listdir(os.path.join(W2, "train2v4_lf0st")):
            if f.startswith("st_lf0_"):
                link_file(os.path.join(W2, "train2v4_lf0st", f), os.path.join(W2, "train2v5", f))
        c.stage("pitch trees")
        c.py(["scripts/train.py", "trees"], cwd=R, env=dict(tr, RHV_TRAIN_DIR="train2v5", RHV_ONLY_STREAMS="lf0", RHV_MIN_OCC_LF0="200"))
    for d in ("feat", "feat2", "lab0"):
        shutil.rmtree(os.path.join(W2, d), ignore_errors=True)
    write_compact(c, name, R, os.path.join(out_root, "voice", name))


def calib(c, R, T):
    """tools/calib.sh: how flat the model's spectrum is against the recordings -> work/T/vratio.npy"""
    c.stage("calibration")
    N = "Calib" + os.path.basename(os.path.dirname(R) if os.path.basename(R) == "train" else R)
    V = os.path.join(R, "data", "voices", N)
    os.makedirs(os.path.join(V, "24000"), exist_ok=True)
    shutil.copy(os.path.join(c.code, "engine", "bpf.txt"), os.path.join(V, "24000"))
    with open(os.path.join(V, "voice.info"), "w") as f:
        f.write("name=%s\nlanguage=%s\ngender=male\nformat=4\nrevision=1\n" % (N, c.lang))
    with open(os.path.join(V, "voice.params"), "w") as f:
        f.write("beta=0.300\ngain=0.7\n")
    e = {"RHV_MGC_DIM": "40", "RHV_MGC_DIR": "feat2", "RHV_TRAIN_DIR": T, "RHV_VOCODER": "world"}
    c.py(["scripts/train.py", "write", os.path.join(V, "24000", "voice.data")], cwd=R, env=e)
    c.py([os.path.join(c.code, "tools", "eval_voice.py"), R, N, "work/calib.txt"], cwd=R,
         env={"EVAL_SAVE_GV": "work/%s/vratio.npy" % T, "RHVOICE_LIB": c.lib})
    shutil.rmtree(V, ignore_errors=True)


def write_compact(c, name, R, V):
    """The voice as Fasih ships it: variants/base.data plus patches for its quality settings, gain, and the modulation postfilter."""
    VAR = os.path.join(V, "variants")
    if ok(VAR, "ms_gain.txt"):
        return
    c.stage("writing the voice and its variants")
    os.makedirs(os.path.join(V, "24000"), exist_ok=True)
    os.makedirs(VAR, exist_ok=True)
    shutil.copy(os.path.join(c.code, "engine", "bpf.txt"), os.path.join(V, "24000"))
    with open(os.path.join(V, "voice.info"), "w") as f:
        f.write("name=%s\nlanguage=%s\ngender=%s\nformat=4\nrevision=1\n" % (name, c.lang, c.gender))
    with open(os.path.join(V, "voice.params"), "w") as f:
        f.write("beta=0.300\ngain=0.7\n")
    with open(os.path.join(VAR, "gain.txt"), "w") as f:
        f.write("0.7\n")
    extra = {"RHV_PAU_SILENT": "1", "RHV_DUR_SCALE": "1"}
    if c.lang == "Arabic":
        extra["RHV_ALLAH"] = "1"
    vs = os.path.join(R, "work", "train2v2", "vratio.npy")
    if ok(vs):
        extra.update(RHV_VSCALE=vs, RHV_VSCALE_W="0.7")

    def wr(bap, more, out):
        e = dict(extra, RHV_PAU_SCALE="1.0", RHV_TRAIN_DIR="train2v5", RHV_MGC_DIR="feat2", RHV_MGC_DIM="40", RHV_VOCODER="world",
                 RHV_DUR_PCT="97", RHV_LEVEL_DB="0", RHV_BAP_OFFSET_DB=str(bap))
        e.update(more)
        c.py(["scripts/train.py", "write", out], cwd=R, env=e)
    tmp = os.path.join(R, "variants_tmp")
    os.makedirs(tmp, exist_ok=True)
    base = os.path.join(VAR, "base.data")
    wr(0, {}, base)
    mk = os.path.join(c.code, "addon_src", "mkpatch.py")
    for n in (6, 12, 20):
        wr(-n, {}, os.path.join(tmp, "b%d.data" % n))
        c.py([mk, base, os.path.join(tmp, "b%d.data" % n), os.path.join(VAR, "b%d.patch" % n)], cwd=R)
    wr(0, {"RHV_FIX_VOICELESS": "1", "RHV_PHONE_C0": "Q:1-3:-3", "RHV_SOFT_UNVOICED": "1"}, os.path.join(tmp, "repair.data"))
    c.py([mk, base, os.path.join(tmp, "repair.data"), os.path.join(VAR, "repair.patch")], cwd=R)
    shutil.rmtree(tmp, ignore_errors=True)
    # the modulation postfilter, measured against the recordings
    c.stage("modulation postfilter")
    MS = os.path.join(R, "msdata")
    shutil.rmtree(MS, ignore_errors=True)
    vd = os.path.join(MS, "voices", name)
    os.makedirs(os.path.join(vd, "24000"))
    link_dir(c.ldir, os.path.join(MS, "languages", c.lang))
    for f in ("voice.info", "voice.params"):
        shutil.copy(os.path.join(V, f), vd)
    shutil.copy(os.path.join(V, "24000", "bpf.txt"), os.path.join(vd, "24000"))
    shutil.copy(base, os.path.join(vd, "24000", "voice.data"))
    out = os.path.join(VAR, "ms_gain.txt")
    c.py([os.path.join(c.code, "tools", "ms_estimate.py"), name, MS, os.path.join(R, "corpus"), out + ".tmp"], cwd=R, env={"RHVOICE_LIB": c.lib})
    os.replace(out + ".tmp", out)
    _rmtree_links(MS)


def _rmtree_links(d):
    """Removes a folder without following the links inside it (a junction's target must survive)."""
    for root, dirs, files in os.walk(d, topdown=True):
        for x in list(dirs):
            p = os.path.join(root, x)
            if os.path.islink(p) or (WIN and _is_junction(p)):
                try:
                    os.rmdir(p) if WIN else os.remove(p)
                except OSError:
                    os.remove(p)
                dirs.remove(x)
    shutil.rmtree(d, ignore_errors=True)


def _is_junction(p):
    try:
        return os.path.isjunction(p)
    except AttributeError:
        return False


# ------------------------------------------------------------------ premium
def premium(c, name, src, R, opus_kbps=48):
    """unit/train_voice.sh NAME SRC R LANG GENDER: the finished voice in R/voice/NAME."""
    make_root(c, R)
    unit = os.path.join(c.code, "unit")
    corpus(c, src, R)
    labels(c, R)
    N = n_ids(R)
    W2 = os.path.join(R, "work")
    if count(os.path.join(W2, "feat", "bap"), ".bap") < N:
        c.stage("features (pitch, spectrum)")
        p = os.path.join(R, "scripts", "feats.py")
        s = open(p, encoding="utf-8").read()
        s = s.replace("    ap = pw.d4c(x, f0, t, SR)\n", "    ap = np.ones_like(sp)*0.5\n")     # aperiodicity is not used by unit voices
        open(p, "w", encoding="utf-8").write(s)
        split_runs(c, "scripts/feats.py", "work/feat", N, R)
    align(c, R, workers=c.W)
    V = os.path.join(R, "voice", name)
    os.makedirs(V, exist_ok=True)
    if not ok(V, "units.bin"):
        c.stage("unit database")
        c.py([os.path.join(unit, "build_units.py"), R, V], cwd=R, env={"RHV_LABELLING": os.path.join(c.ldir, "labelling.xml")})
    if not ok(V, "marks.bin"):
        c.stage("pitch marks")
        c.py([os.path.join(unit, "build_units.py"), R, V, "marks"], cwd=R, env={"WORKERS": str(c.W)})
    if not ok(V, "models.bin"):
        c.stage("models")
        c.py([os.path.join(unit, "build_models.py"), V, os.path.join(c.ldir, "phonemes.xml")], cwd=R)
    if not ok(V, "audio.opa"):
        c.stage("audio compression (Opus)")
        c.run([c.exe("fasih-us-encode"), V, str(opus_kbps), "celt", "0"], env=c.env, cwd=R)
    c.py([os.path.join(unit, "compact_voice.py"), V], cwd=R)
    if not ok(V, "weights.txt"):
        with open(os.path.join(V, "weights.txt"), "w") as f:
            f.write("join_f0 12\nmax_cands 150\nling 0.5\ndur 0.6\nf0 0.6\nspec 0.4\njoin 1.5\njoin_base_edge 3\nvocoder 0\n")
    with open(os.path.join(V, "voice.info"), "w") as f:
        f.write("name=%s\nlanguage=%s\ngender=%s\nformat=3\nrevision=1\n" % (name, c.lang, c.gender))
    return V


def prune(c, R, name):
    """unit/prune_voice.sh: units the voice never chooses, and their audio, are removed (no audible difference)."""
    import numpy as np
    V = os.path.join(R, "voice", name)
    WK = os.path.join(R, "work")
    c.stage("pruning")
    for f in ("units.bin", "audio.opa"):
        if not os.path.exists(os.path.join(V, f + ".unpruned")):
            shutil.copy(os.path.join(V, f), os.path.join(V, f + ".unpruned"))
        shutil.copy(os.path.join(V, f + ".unpruned"), os.path.join(V, f))
    ids = sorted(n[:-4] for n in os.listdir(os.path.join(WK, "mono")) if n.endswith(".lab"))
    txt = {}
    with open(os.path.join(R, "corpus", "text.tsv"), encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 3:
                txt[p[0]] = p[2]
    lines = []
    for i, u in enumerate(ids):
        t = txt.get(u, "").strip()
        ty = "q" if t.endswith(("?", "؟")) else "e" if t.endswith("!") else "s"
        lines.append("%d %s %s\n" % (i, os.path.join(WK, "full", u + ".lab"), ty))
    T = os.path.join(R, "prune_tmp")
    shutil.rmtree(T, ignore_errors=True)
    os.makedirs(T)
    parts = []
    for k in range(c.W):
        chunk = lines[len(lines) * k // c.W:len(lines) * (k + 1) // c.W]
        if not chunk:
            continue
        p = os.path.join(T, "part_%02d" % k)
        with open(p, "w", encoding="utf-8") as f:
            f.writelines(chunk)
        parts.append(p)
    c.parallel([[c.exe("fasih-us-usage"), V, p, p + ".used", p + ".u32"] for p in parts], cwd=R)
    np.sum([np.fromfile(p + ".u32", "<u4").astype(np.uint64) for p in parts], 0).astype("<u4").tofile(os.path.join(T, "uses.u32"))
    unit = os.path.join(c.code, "unit")
    c.py([os.path.join(unit, "prune_voice.py"), V, os.path.join(T, "uses.u32")], cwd=R)
    c.py([os.path.join(unit, "prune_audio.py"), V], cwd=R)
    shutil.rmtree(T, ignore_errors=True)


# ------------------------------------------------------------------ the corpus step, as a program of its own
def _one(args):
    import soundfile as sf
    import soxr
    S, D, i, t = args
    o = os.path.join(D, "wav", i + ".wav")
    x, sr = sf.read(os.path.join(S, "wavs", i + ".wav"))
    if x.ndim > 1:
        x = x.mean(1)
    if sr != 24000:
        x = soxr.resample(x, sr, 24000, "VHQ")
    if not os.path.exists(o):
        sf.write(o, x, 24000, subtype="PCM_16")
    return i, len(x) / 24000, t.strip()


def _corpus_main(S, D, W):
    from multiprocessing import Pool
    os.makedirs(os.path.join(D, "wav"), exist_ok=True)
    rows = []
    with open(os.path.join(S, "metadata.csv"), encoding="utf-8") as f:
        for line in f:
            if "|" in line:
                i, t = line.rstrip("\n").split("|", 1)
                rows.append((S, D, i, t))
    with Pool(W) as p:
        out = p.map(_one, rows, 64)
    with open(os.path.join(D, "text.tsv.tmp"), "w", encoding="utf-8") as f:
        for i, d, t in out:
            f.write("%s\t%.3f\t%s\n" % (i, d, t))
    os.replace(os.path.join(D, "text.tsv.tmp"), os.path.join(D, "text.tsv"))
    print(len(out), "utterances,", round(sum(o[1] for o in out) / 3600, 2), "hours")


if __name__ == "__main__":
    if sys.argv[1] == "corpus":
        _corpus_main(sys.argv[2], sys.argv[3], int(sys.argv[4]))
