import torch, torch.nn as nn, json, numpy as np, glob, os, random
V=json.load(open("/tmp/aseel/ds/vocab.json"))
NPH=len(V["phones"])+1; NCAT=V["ncat"]+1
class Enc(nn.Module):
    """small convolutional acoustic model: the same structure is easy to run in C"""
    def __init__(s, out, H=256):
        super().__init__()
        s.pe=nn.Embedding(NPH,32); s.ce=nn.EmbeddingBag(NCAT,32,mode="sum")
        s.inp=nn.Linear(5*32+32+61+9,H)
        s.convs=nn.ModuleList([nn.Conv1d(H,H,5,padding=2*d,dilation=d) for d in (1,2,4,8,1,2)])
        s.out=nn.Linear(H,out)
    def forward(s, ph, cat, num, st):           # (B,T,5) (B,T,61) (B,T,61) (B,T,9)
        B,T,_=ph.shape
        e=s.pe(ph.long()).reshape(B,T,-1)
        c=s.ce(cat.long().reshape(B*T,-1)).reshape(B,T,-1)
        h=torch.relu(s.inp(torch.cat([e,c,num.float(),st.float()],-1))).transpose(1,2)
        for cv in s.convs: h=h+torch.relu(cv(h))
        return s.out(h.transpose(1,2))
def load_all(ids):
    D=[]
    for u in ids:
        z=np.load(f"/tmp/aseel/ds/{u}.npz"); D.append({k:z[k] for k in z.files})
    return D
def split():
    ids=sorted(os.path.basename(f)[:-4] for f in glob.glob("/tmp/aseel/ds/*.npz"))
    return ids[:-50], ids[-50:]
def batch(D, B, T, rng):
    out={k:[] for k in ("ph","cat","num","st","mgc","lf0","bap","wav")}
    for _ in range(B):
        d=D[rng.randrange(len(D))]; n=len(d["lf0"])
        s=rng.randrange(max(1,n-T)); e=s+T
        if e>n: s,e=0,n
        for k in out:
            v=d[k][s*120:e*120] if k=="wav" else d[k][s:e]
            if len(v)<(T*120 if k=="wav" else T):
                pad=[(0,(T*120 if k=="wav" else T)-len(v))]+[(0,0)]*(v.ndim-1); v=np.pad(v,pad, constant_values=(-1e10 if k=="lf0" else 0))
            out[k].append(v)
    return {k:torch.tensor(np.stack(v).astype(np.float32 if k not in ("ph","cat") else np.int64)) for k,v in out.items()}
