import torch, sys, os, numpy as np, json
sys.path.insert(0,"/tmp/aseel/nn"); import dsp, model as M
which=sys.argv[1]; out=sys.argv[2]; os.makedirs(out,exist_ok=True)
tr,te=M.split(); D=M.load_all(te)
text={l.split("\t")[0]:l.rstrip("\n").split("\t")[2] for l in open("/tmp/aseel/corpus/text.tsv",encoding="utf-8")}
open(os.path.join(os.path.dirname(out),"test_text.txt"),"w").write("\n".join(text[u] for u in te)+"\n")
torch.manual_seed(0)
if which=="ddsp":
    net=M.Enc(2+2*dsp.NB); net.load_state_dict(torch.load("/tmp/aseel/nn/ddsp.pt")); net.eval()
elif which=="dnn":
    net=M.Enc(40+1+1+7); net.load_state_dict(torch.load("/tmp/aseel/nn/dnn.pt")); net.eval(); st=np.load("/tmp/aseel/nn/dnn_norm.npz")
import time; tt=0; ta=0
for k,d in enumerate(D):
    g=lambda key: torch.tensor(d[key][None].astype(np.int64 if key in ("ph","cat") else np.float32))
    a=time.perf_counter()
    with torch.no_grad():
        o=net(g("ph"),g("cat"),g("num"),g("st"))
        if which=="ddsp":
            v=(o[...,1]>0).float(); f0=torch.exp(o[...,0])*v
            y=dsp.synth(f0,o[...,2:2+dsp.NB]-3,o[...,2+dsp.NB:]-5)[0].numpy()
        else:
            import pysptk, pyworld as pw
            o=o[0].numpy(); mgc=o[:,:40]*st["mstd"]+st["mmean"]; lf0=o[:,40]*st["fstd"]+st["fmean"]; v=o[:,41]>0; bap=o[:,42:]*st["bstd"]+st["bmean"]
            f0=np.where(v,np.exp(lf0),0).astype(np.float64)
            sp=pysptk.mc2sp(mgc.astype(np.float64),0.466,1024)
            cent=np.array([500,1500,3000,5000,7000,9000,11000]); fr=np.linspace(0,12000,513)
            ap=np.clip(10**(np.stack([np.interp(fr,cent,b) for b in bap])/20),0,1).astype(np.float64); ap[~v]=1
            y=pw.synthesize(f0,np.ascontiguousarray(sp),np.ascontiguousarray(ap),24000,5.0)/32768
    tt+=time.perf_counter()-a; ta+=len(d["lf0"])*0.005
    y=y/max(np.abs(y).max(),1e-6)*0.7*np.abs(d["wav"]).max()/32768
    (np.clip(y,-1,1)*32767).astype("<i2").tofile(f"{out}/{k:03d}.raw")
print(which,"real-time factor %.3f"%(tt/ta))
