import torch, sys, os, numpy as np, json
sys.path.insert(0,"/tmp/aseel/nn"); import dsp, model as M
which=sys.argv[1]; out=sys.argv[2]; POST=len(sys.argv)>3 and sys.argv[3]=='post'; PF=float(sys.argv[5]) if len(sys.argv)>5 else 0.5; GVW=float(sys.argv[4]) if len(sys.argv)>4 else 0; os.makedirs(out,exist_ok=True)
tr,te=M.split(); D=M.load_all(te[:21])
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
            h=o[...,2:2+dsp.NB]-3; n=o[...,2+dsp.NB:]-5
            if POST:   # sharpen the harmonic envelope's peaks against its smoothed shape (as the formant post-filter does)
                k=torch.ones(1,1,9)/9
                sm=torch.nn.functional.conv1d(torch.nn.functional.pad(h.reshape(-1,1,dsp.NB),(4,4),mode="replicate"),k).reshape(h.shape)
                h=sm+(h-sm)*1.35
            y=dsp.synth(f0,h,n)[0].numpy()
        else:
            import pysptk, pyworld as pw
            o=o[0].numpy(); mgc=o[:,:40]*st["mstd"]+st["mmean"]; lf0=o[:,40]*st["fstd"]+st["fmean"]; v=o[:,41]>0; bap=o[:,42:]*st["bstd"]+st["bmean"]
            f0=np.where(v,np.exp(lf0),0).astype(np.float64)
            mgc=mgc.astype(np.float64)
            if POST:   # global variance: give each spectral trajectory the variance of real speech
                gv=np.load("/tmp/aseel/nn/gv.npy"); mu=mgc.mean(0); r=np.sqrt(gv/np.maximum(mgc.var(0),1e-8)); r[0]=1
                mgc=mu+(mgc-mu)*(1+GVW*(r-1))
            if POST:   # the compact voices' formant post-filter (beta 0.3), energy kept
                sp0=pysptk.mc2sp(mgc,0.466,1024); m2=mgc.copy(); m2[:,2:]*=1.0+PF
                sp1=pysptk.mc2sp(m2,0.466,1024); m2[:,0]+=0.5*np.log(sp0.sum(1)/np.maximum(sp1.sum(1),1e-9)); mgc=m2
            sp=pysptk.mc2sp(mgc,0.466,1024)
            cent=np.array([500,1500,3000,5000,7000,9000,11000]); fr=np.linspace(0,12000,513)
            ap=np.clip(10**(np.stack([np.interp(fr,cent,b) for b in bap])/20),0,1).astype(np.float64); ap[~v]=1
            y=pw.synthesize(f0,np.ascontiguousarray(sp),np.ascontiguousarray(ap),24000,5.0)/32768
    tt+=time.perf_counter()-a; ta+=len(d["lf0"])*0.005
    y=y/max(np.abs(y).max(),1e-6)*0.7*np.abs(d["wav"]).max()/32768
    (np.clip(y,-1,1)*32767).astype("<i2").tofile(f"{out}/{k:03d}.raw")
print(which,"real-time factor %.3f"%(tt/ta))
