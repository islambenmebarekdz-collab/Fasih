import torch, time, random, sys, numpy as np
sys.path.insert(0,"/tmp/aseel/nn"); import dsp, model as M
torch.set_num_threads(2); torch.manual_seed(0)
tr,te=M.split(); D=M.load_all(tr); print("loaded",len(D),flush=True)
net=M.Enc(2+2*dsp.NB); opt=torch.optim.Adam(net.parameters(),2.5e-4)
import pysptk
PINV=torch.tensor(np.linalg.pinv(dsp.mel_basis().numpy()))
CENT=np.array([500,1500,3000,5000,7000,9000,11000]); FR=np.linspace(0,12000,513)
def teacher(mgc,bap,voiced):
    # envelopes from the WORLD analysis, in the synthesizer's own terms (as in the copy-synthesis test)
    B,T,_=mgc.shape
    sp=pysptk.mc2sp(mgc.reshape(-1,40).numpy().astype(np.float64),0.466,1024)
    ap=10**(np.stack([np.interp(FR,CENT,b) for b in bap.reshape(-1,7).numpy()])/20); ap=np.clip(ap,0,1)
    ap[voiced.reshape(-1).numpy()==0]=1
    amp=np.sqrt(sp)/32768
    h=np.log(np.maximum(amp*np.sqrt(np.clip(1-ap**2,0,1)),1e-7)); n=np.log(np.maximum(amp*ap,1e-7))
    h=torch.tensor(h,dtype=torch.float32)@PINV.T; n=torch.tensor(n,dtype=torch.float32)@PINV.T
    return h.reshape(B,T,-1), n.reshape(B,T,-1)
rng=random.Random(0)
def mrstft(y,x):
    L=0
    for n,h in ((512,128),(1024,256),(2048,512)):
        w=torch.hann_window(n)
        Y=torch.stft(y,n,h,n,w,return_complex=True).abs()+1e-5; X=torch.stft(x,n,h,n,w,return_complex=True).abs()+1e-5
        L=L+(torch.norm(X-Y)/torch.norm(X))+torch.mean(torch.abs(torch.log(X)-torch.log(Y)))
    return L
step=0; t0=time.time(); start=int(sys.argv[1]) if len(sys.argv)>1 else 0
if start: net.load_state_dict(torch.load("/tmp/aseel/nn/ddsp.pt")); step=start
while step<int(sys.argv[2] if len(sys.argv)>2 else 20000):
    b=M.batch(D,6,160,rng)
    o=net(b["ph"],b["cat"],b["num"],b["st"])
    lf0p,vuvp=o[...,0],o[...,1]; henv=o[...,2:2+dsp.NB]-3; nenv=o[...,2+dsp.NB:]-5
    voiced=(b["lf0"]>-1e9).float(); lf0t=torch.where(voiced>0,b["lf0"],torch.zeros_like(b["lf0"]))
    f0=torch.exp(lf0t)*voiced
    y=dsp.synth(f0,henv,nenv); x=b["wav"]/32768
    th,tn=teacher(b['mgc'],b['bap'],voiced)
    aux=(max(0.1,1-step/6000) if step<12000 else max(0.02,0.1-(step-12000)/40000))*(torch.mean(torch.abs(henv-th))+torch.mean(torch.abs(nenv-tn)))
    L=aux+mrstft(y,x)+torch.sum(torch.abs(lf0p-lf0t)*voiced)/voiced.sum().clamp(1)*5+torch.nn.functional.binary_cross_entropy_with_logits(vuvp,voiced)
    opt.zero_grad(); L.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(),1.0); opt.step(); step+=1
    if step%50==0: print(step,"loss %.3f"%L.item(),"%.0fs"%(time.time()-t0),flush=True)
    if step%500==0: torch.save(net.state_dict(),"/tmp/aseel/nn/ddsp.pt")
torch.save(net.state_dict(),"/tmp/aseel/nn/ddsp.pt")
