"""Fasih in other programs (SAPI5): the speech host (run like fasih_sapi.dll runs it) and the setup's pure parts.
The host test needs a Linux build of RHVoice (FASIH_TEST_RHVOICE_LIB) and an unpacked add-on (FASIH_TEST_ADDON); it is
skipped without them. The DLL itself is tested under Wine with sapi/src/test_client.cpp and test_list.cpp."""
import json, os, shutil, struct, subprocess, sys, tempfile, types

HERE = os.path.dirname(os.path.abspath(__file__))
SAPI = os.path.join(HERE, "..", "addon_src", "sapi")
fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += not ok


# ---------- the setup: commands, voice list ----------
sys.modules["winreg"] = types.SimpleNamespace()
sys.modules["globalVars"] = types.SimpleNamespace(appArgs=types.SimpleNamespace(configPath="C:\\cfg"))
sys.path.insert(0, SAPI)
import fasih_sapi_setup as st
cmds = st._reg_commands(True)
check("install: folder first, then users may update it", cmds[0].startswith("mkdir") and "S-1-5-32-545" in cmds[1])
check("install: both classes in both views", sum(1 for c in cmds if "InprocServer32\" /ve" in c) == 4 and any("x86.dll" in c and "/reg:32" in c for c in cmds))
check("install: TokenEnums in both views", sum(1 for c in cmds if "TokenEnums\\Fasih" in c) == 2)
check("remove: deletes what install added", sum(1 for c in st._reg_commands(False) if c.startswith("reg delete")) == 6)
root = tempfile.mkdtemp()
addon = os.path.join(root, "addons", "fasih")
for d, info in (("synthDrivers/fasih/data/voices/Riad", "name=Riad\nlanguage=Arabic\ngender=male\n"),
                ("synthDrivers/fasih/data/voices/Bdl", "name=Bdl\nlanguage=English\n"),
                ("../RHVoice-voice-fasih-nour/data", "name=Nour\nlanguage=Arabic\ngender=female\n"),
                ("../RHVoice-voice-fasih-bassam/data", "name=Bassam\nlanguage=ArabicEnglish\ngender=male\n"),
                ("../RHVoice-voice-fasih-gone/data", "name=Gone\nlanguage=Arabic\n")):
    p = os.path.normpath(os.path.join(addon, d))
    os.makedirs(p)
    open(os.path.join(p, "voice.info"), "w").write(info)
open(os.path.join(root, "addons", "RHVoice-voice-fasih-gone", "pendingRemove"), "w").close()
os.makedirs(os.path.join(root, "addons", "RHVoice-voice-fasih-nour.pendingInstall", "data"))
st.ADDON = addon
v = st.fasih_voices()
check("voices: Arabic and bilingual ones, bundled and installed, not English, not pending removal: %s" % v,
      v == [("Bassam", "ArabicEnglish", "male"), ("Nour", "Arabic", "female"), ("Riad", "Arabic", "male")])
check("bilingual voices are listed as Arabic and English", st.LCID["ArabicEnglish"] == "401;409")
shutil.rmtree(root)

# ---------- the host ----------
lib, ad = os.environ.get("FASIH_TEST_RHVOICE_LIB"), os.environ.get("FASIH_TEST_ADDON")
if lib and ad:
    cfg = tempfile.mkdtemp()
    dst = os.path.join(cfg, "addons", "fasih")
    shutil.copytree(ad, dst, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
    open(os.path.join(dst, "manifest.ini"), "w").close()
    os.makedirs(os.path.join(dst, "sapi"), exist_ok=True)
    shutil.copy(os.path.join(SAPI, "fasih_sapi_host.py"), os.path.join(dst, "sapi"))
    open(os.path.join(cfg, "nvda.ini"), "w").write("[speech]\n    synth = fasih\n    [[fasih]]\n        readEmojis = False\n        rate = 10\n")
    p = subprocess.Popen([sys.executable, os.path.join(dst, "sapi", "fasih_sapi_host.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         env=dict(os.environ, FASIH_RHVOICE_LIB=lib, LOCALAPPDATA=cfg))

    def rd():
        h = p.stdout.read(5)
        return (h[:1], p.stdout.read(struct.unpack("<I", h[1:])[0])) if len(h) == 5 else (None, None)

    def say(items, rid, cancel_at=0):
        p.stdin.write((json.dumps({"op": "speak", "id": rid, "rate": 50, "volume": 100, "items": items}) + "\n").encode()); p.stdin.flush()
        pcm, marks = b"", []
        while True:
            k, d = rd()
            if k is None:
                return None, marks
            if k == b"A":
                pcm += d
                if cancel_at and len(pcm) > cancel_at:
                    p.stdin.write(b'{"op":"cancel"}\n'); p.stdin.flush(); cancel_at = 0
            elif k == b"M":
                marks.append(struct.unpack("<i", d)[0])
            elif k == b"D":
                return (pcm, marks) if struct.unpack("<i", d)[0] == rid else (None, marks)

    k, d = rd()
    check("host starts and lists the voices", k == b"J" and json.loads(d)["voices"])
    pcm, marks = say(["الله أكبر،", {"mark": 5}, "رسالة صوتية 0:05"], 1)
    check("speaks, with the mark in between", pcm and len(pcm) > 48000 and marks == [5])
    pcm, _m = say(["هذا نص طويل جدا " * 30], 2, cancel_at=24000)
    check("a stop ends the request early", pcm is not None and len(pcm) < 48000 * 4)
    pcm, _m = say(["مرحبا"], 3)
    check("speaks again after a stop", pcm and len(pcm) > 12000)
    p.stdin.write(b'{"op":"quit"}\n'); p.stdin.flush()
    check("quits", p.wait(20) == 0)
    shutil.rmtree(cfg, ignore_errors=True)
else:
    print("skip the host (FASIH_TEST_RHVOICE_LIB and FASIH_TEST_ADDON not set)")

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)
