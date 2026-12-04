import pyarrow.parquet as pq, re, random, json, math, collections, pickle
random.seed(0)
lines=[]
for f in ["train-00000-of-00015-f5b4d0a1f02e3f83.parquet","train-00007-of-00015-9646ffc474ce86bd.parquet"]:
    pf=pq.ParquetFile(f)
    for b in pf.iter_batches(batch_size=50000,columns=["text"]):
        lines+=[t for t in b.column(0).to_pylist() if t and len(t)>60]
        if len(lines)>200000: break
lines=random.sample(lines,60000)
lines+=[json.loads(l)["text"] for l in open("/tmp/names/msa.jsonl")]
random.shuffle(lines)
PUN=re.compile(r"[،,؛;.:!؟?]+$")
def norm(w):
    w=re.sub("[ً-ْٰـ]","",w); w=re.sub("[إأآٱ]","ا",w)
    return re.sub(r"[^ء-ي0-9]","",w)
def examples(line):
    W=[];Y=[]
    for t in line.split():
        y=1 if PUN.search(t) else 0; w=norm(t)
        if not w:
            if W and y: Y[-1]=1
            continue
        W.append(w); Y.append(y)
    return W,Y
def feats(W,i,since):
    w=W[i]; n=W[i+1] if i+1<len(W) else "</s>"; p=W[i-1] if i>0 else "<s>"; n2=W[i+2] if i+2<len(W) else "</s>"
    return ["w="+w,"n="+n,"p="+p,"wn="+w+"|"+n,"ws="+w[-2:],"np="+n[:2],"np1="+n[:1],"n2p="+n2[:2],
            "s=%d"%min(since,15),"r=%d"%min(len(W)-1-i,6),"nlen=%d"%min(len(n),8)]
def build(L):
    out=[]
    for l in L:
        W,Yl=examples(l); since=0
        for i in range(len(W)-1):
            out.append((feats(W,i,since),Yl[i])); since=0 if Yl[i] else since+1
    return out
te=lines[:4000]; tr=lines[4000:]
D=build(tr); T=build(te)
cnt=collections.Counter(k for f,_ in D for k in f)
print("train examples",len(D),"pos %.3f"%(sum(y for _,y in D)/len(D)),flush=True)
w=collections.defaultdict(float); b=0.0; lr=0.1; l2=1e-6
for ep in range(4):
    random.shuffle(D)
    for f,y in D:
        f=[k for k in f if cnt[k]>=5]
        z=b+sum(w[k] for k in f); p=1/(1+math.exp(-max(-30,min(30,z))))
        g=p-y; b-=lr*g
        for k in f: w[k]-=lr*(g+l2*w[k])
    lr*=0.5; print("epoch",ep,flush=True)
def prob(f): z=b+sum(w.get(k,0) for k in f); return 1/(1+math.exp(-max(-30,min(30,z))))
P=[(prob(f),y) for f,y in T]; npos=sum(y for _,y in P)
for th in (0.5,0.7,0.8,0.9):
    pr=[y for p,y in P if p>th]; print("th",th,"precision %.3f recall %.3f"%(sum(pr)/max(len(pr),1), sum(pr)/npos))
model={"bias":round(b,3),"w":{k:round(v,3) for k,v in w.items() if abs(v)>=0.05}}
json.dump(model,open("pause_model.json","w"),ensure_ascii=False)
pickle.dump(te,open("test_lines.pkl","wb"))
print("kept",len(model["w"]))
