import re,glob,os,numpy as np,soundfile as sf,json
W="/tmp/aseel/train/work"; O="/tmp/aseel/ds"
PH=re.compile(r"^([^^]*)\^([^-]*)-([^+]*)\+([^=]*)=([^@]*)@")
SPL=re.compile(r"[_/:+\-@&#$!;|^=]")
ids=sorted(os.path.basename(f)[:-4] for f in glob.glob(W+"/full/*.lab"))
phones={}; cats={}
def pid(p): return phones.setdefault(p,len(phones))
def cid(k,v): return cats.setdefault((k,v),len(cats))
NUMPOS=None
for u in ids:
    labs=[l.split() for l in open(f"{W}/full/{u}.lab") if l.strip()]
    a=np.load(f"{W}/align/{u}.npy")
    mgc=np.fromfile(f"{W}/feat2/mgc/{u}.mgc",np.float32).reshape(-1,40)
    lf0=np.fromfile(f"{W}/feat/lf0/{u}.lf0",np.float32); bap=np.fromfile(f"{W}/feat/bap/{u}.bap",np.float32).reshape(-1,7)
    T=min(len(mgc),len(lf0),len(bap),a[-1,3])
    x,_=sf.read(f"/tmp/aseel/corpus/wav/{u}.wav",dtype="int16")
    T=min(T,len(x)//120)
    ph=np.zeros((T,5),np.int16); num=np.zeros((T,61),np.float16); cat=np.zeros((T,61),np.int16); st=np.zeros((T,9),np.float16)
    lab_rows=[]
    for l in labs:
        lab=l[2]; m=PH.match(lab); toks=SPL.split(lab[lab.index("@")+1:])
        nv=[];cv=[]
        for k,t in enumerate(toks):
            if t.isdigit(): nv.append(min(int(t),60)/10.0); cv.append(0)
            else: nv.append(-1.0); cv.append(cid(k,t))
        lab_rows.append(([pid(p) for p in m.groups()],nv,cv))
    for p,s,b,e in a:
        if b>=T: continue
        e=min(e,T); n=e-b
        P=a[a[:,0]==p]; pb,pe=P[0,2],P[-1,3]
        r=lab_rows[p] if p<len(lab_rows) else lab_rows[-1]
        for t in range(b,e):
            ph[t]=r[0]; num[t]=r[1]; cat[t]=r[2]
            v=np.zeros(9,np.float16); v[s]=1; v[5]=(t-b+0.5)/n; v[6]=(t-pb+0.5)/max(pe-pb,1); v[7]=n/20; v[8]=(pe-pb)/50
            st[t]=v
    np.savez(f"{O}/{u}.npz",ph=ph,num=num,cat=cat,st=st,mgc=mgc[:T],lf0=lf0[:T],bap=bap[:T],wav=x[:T*120])
json.dump({"phones":phones,"ncat":len(cats)},open(O+"/vocab.json","w"),ensure_ascii=False)
print(len(ids),"utts",len(phones),"phones",len(cats),"cats")
