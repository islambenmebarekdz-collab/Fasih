import numpy as np, torch, pysptk, pyworld as pw, soundfile as sf, os, sys
sys.path.insert(0,"/tmp/aseel/nn"); import dsp
import glob
ids=sorted(os.path.basename(p)[:-4] for p in glob.glob("/tmp/aseel/train/work/feat/bap/*.bap"))[:11]
text={l.split("\t")[0]:l.rstrip("\n").split("\t")[2] for l in open("/tmp/aseel/corpus/text.tsv",encoding="utf-8")}
F="/tmp/aseel/train/work/feat"
for d in ("orig","world","ddsp"): os.makedirs(f"ct/{d}",exist_ok=True)
open("ct/text.txt","w").write("\n".join(text[i] for i in ids)+"\n")
W=dsp.mel_basis().numpy()
pinv=np.linalg.pinv(W)
for k,u in enumerate(ids):
    x,_=sf.read(f"/tmp/aseel/corpus/wav/{u}.wav")
    mgc=np.fromfile(f"{F}/mgc/{u}.mgc",np.float32).reshape(-1,31).astype(np.float64); lf0=np.fromfile(f"{F}/lf0/{u}.lf0",np.float32); bap=np.fromfile(f"{F}/bap/{u}.bap",np.float32).reshape(-1,7)
    f0=np.where(lf0>-1e9,np.exp(lf0.astype(np.float64)),0.0).astype(np.float64)
    sp=pysptk.mc2sp(mgc,0.466,1024)          # power spectrum (int16 units^2)
    T=min(len(f0),len(sp)); f0=f0[:T]; sp=sp[:T]; bap=bap[:T]
    # band aperiodicity -> per-bin ap (linear interpolation of the 7 bands)
    cent=np.array([500,1500,3000,5000,7000,9000,11000]); fr=np.linspace(0,12000,513)
    apdb=np.stack([np.interp(fr,cent,b) for b in bap]); ap=np.clip(10**(apdb/20),0,1).astype(np.float64)
    ap[f0==0]=1
    y=pw.synthesize(f0,np.ascontiguousarray(sp),np.ascontiguousarray(ap**2*0+ap),24000,5.0)/32768
    amp=np.sqrt(sp)/32768
    henv=np.log(np.maximum(amp*np.sqrt(np.clip(1-ap**2,0,1)),1e-7))@pinv.T
    nenv=np.log(np.maximum(amp*ap,1e-7))@pinv.T
    z=dsp.synth(torch.tensor(f0[None],dtype=torch.float32),torch.tensor(henv[None],dtype=torch.float32),torch.tensor(nenv[None],dtype=torch.float32))[0].numpy()
    z=z/ (np.abs(z).max()+1e-9)*0.5*np.abs(x).max()/max(np.abs(x).max(),1e-9)
    for d,s in (("orig",x),("world",y),("ddsp",z)):
        (np.clip(s,-1,1)*32767).astype("<i2").tofile(f"ct/{d}/{k:03d}.raw")
