# 2.1: during say all, an index mark with no audio ready used to be sent with 1 ms of silence, cutting the wave (a click)
import sys,types,math,array
from unittest import mock
for m in ["nvwave","synthDriverHandler","speech","speech.commands","languageHandler","config","logHandler","globalVars","addonHandler","speechXml","synthDrivers","nvdaBuiltin","winUser","winKernel","NVDAHelper","gui","wx","core","queueHandler","globalPluginHandler","api","ui","braille","extensionPoints","driverHandler","autoSettingsUtils","autoSettingsUtils.driverSetting","autoSettingsUtils.utils"]:
    sys.modules[m]=mock.MagicMock()
sys.path.insert(0,"/home/claude/Fasih/addon_src/synthDrivers")
src=open("/home/claude/Fasih/addon_src/synthDrivers/fasih/__init__.py").read()
a=src.index("class AudioPlayer:"); b=src.index("class MarkCallback:")
sys.path.insert(0,"/home/claude/Fasih/addon_src")
import loudness, threading
feeds=[]; notes=[]
class P:
    def feed(self,data,onDone=None): feeds.append(data); (onDone and onDone())
    def stop(self): pass
    def idle(self): pass
ns={"threading":threading,"array":array,"log":mock.MagicMock(),"nvwave":mock.MagicMock(),"synthIndexReached":types.SimpleNamespace(notify=lambda synth,index: notes.append(index)),
    "_post_filter":loudness.Output(6.0)}
exec(src[a:b],ns)
ap=ns["AudioPlayer"](mock.MagicMock(),threading.Event()); ap.get_player=lambda: P(); ap._AudioPlayer__sample_rate=24000
sig=array.array("h",[int(8000*math.sin(2*math.pi*150*n/24000)) for n in range(24000)])
ap.on_new_message()
pos=0; k=0
for size in [300,20,500,10,10,700,30,2000,5,400]:
    ap.play(sig[pos:pos+size].tobytes()); pos+=size
    ap.on_index(k); k+=1
    ap.on_index(k); k+=1        # two marks in a row: the second used to add 1 ms of silence
ap.on_done()
out=array.array("h"); [out.frombytes(f) for f in feeds]
zeros=max((len(r) for r in "".join("0" if v==0 else "1" for v in out[100:-100]).split("1")),default=0)
assert notes==list(range(k)), "marks lost"
assert zeros==0, "silence inserted inside speech: %d samples" % zeros
print("ok   say all: index marks never cut the wave")
