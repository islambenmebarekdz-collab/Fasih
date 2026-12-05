import torch, time, random, sys, numpy as np
sys.path.insert(0,"/tmp/aseel/nn"); import model as M
torch.set_num_threads(2); torch.manual_seed(0)
tr,te=M.split(); D=M.load_all(tr)
mg=np.concatenate([d["mgc"] for d in D[:500]]); lf=np.concatenate([d["lf0"][d["lf0"]>-1e9] for d in D[:500]]); bp=np.concatenate([d["bap"] for d in D[:500]])
st=dict(mmean=mg.mean(0),mstd=mg.std(0)+1e-5,fmean=lf.mean(),fstd=lf.std(),bmean=bp.mean(0),bstd=bp.std(0)+1e-5)
np.savez("/tmp/aseel/nn/dnn_norm.npz",**st); S={k:torch.tensor(np.float32(v)) for k,v in st.items()}
net=M.Enc(49)
import os
if os.path.exists("/tmp/aseel/nn/dnn.pt"): net.load_state_dict(torch.load("/tmp/aseel/nn/dnn.pt")); print("resumed",flush=True)
opt=torch.optim.Adam(net.parameters(),3e-4); sched=torch.optim.lr_scheduler.CosineAnnealingLR(opt,int(sys.argv[1]),eta_min=2e-5); rng=random.Random(0); t0=time.time()
for step in range(1,int(sys.argv[1])+1):
    b=M.batch(D,16,200,rng)
    o=net(b["ph"],b["cat"],b["num"],b["st"])
    v=(b["lf0"]>-1e9).float(); lf=torch.where(v>0,(b["lf0"]-S["fmean"])/S["fstd"],torch.zeros_like(b["lf0"]))
    L=((o[...,:40]-(b["mgc"]-S["mmean"])/S["mstd"])**2).mean()+(((o[...,40]-lf)**2)*v).sum()/v.sum().clamp(1)\
      +torch.nn.functional.binary_cross_entropy_with_logits(o[...,41],v)+((o[...,42:]-(b["bap"]-S["bmean"])/S["bstd"])**2).mean()
    opt.zero_grad(); L.backward(); opt.step(); sched.step()
    if step%2000==0: torch.save(net.state_dict(),'/tmp/aseel/nn/dnn.pt')
    if step%200==0: print(step,"%.3f"%L.item(),"%.0fs"%(time.time()-t0),flush=True)
torch.save(net.state_dict(),"/tmp/aseel/nn/dnn.pt")
