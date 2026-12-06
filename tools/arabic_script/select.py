import json, re, random, math, heapq, collections
random.seed(3)
ab=json.load(open("pool_ab.json")); ms=json.load(open("msa25k.json"))
MARK="ًٌٍَُِّْٰ"
def clean(v):
    v=re.sub(r"\s+"," ",v.strip()).replace("ـ","")
    v=re.sub(r"\s+([،؛؟!.:])",r"\1",v)
    if not re.match(r"^[ء-ْٰ\s،؛؟!.:]+$",v): return None
    if v[-1] not in ".؟!": v=v.rstrip("،؛:")+"."
    w=v.split()
    if not 5<=len(w)<=24: return None
    return v
pool={}
def add(cat,v):
    v=clean(v) if v else None
    if v and v not in pool: pool[v]=cat
for r in ms:
    if (r.get("tashkeel_density") or 0)>=0.7: add("msa:"+r["category"], r["text"])
for v in ab["wikipedia"]: add("wikipedia",v)
for v in ab["shamela"]: add("classical",v)
for v in ab["hadith"]: add("classical",v)
print("pool",len(pool),collections.Counter(c.split(":")[0] for c in pool.values()))
def units(v):
    out=[]
    for w in v.split():
        w=re.sub(r"[^ء-ْٰ]","",w)
        u=re.findall("[ء-ي]["+MARK+"]*",w)
        out.append(u)
    f=collections.Counter()
    prev=None
    for u in out:
        if not u: continue
        for x in u: f["1:"+x]+=1
        for a,b in zip(u,u[1:]): f["2:"+a+b]+=1
        for a,b,c in zip(u,u[1:],u[2:]): f["3:"+a+b+c]+=1
        f["I:"+u[0]]+=1; f["F:"+u[-1]]+=1
        if prev: f["X:"+prev[-1]+"|"+u[0]]+=1
        prev=u
    return f
sents=list(pool); U=[units(v) for v in sents]
df=collections.Counter(k for f in U for k in f)
W={k:1.0/math.log(2+c) for k,c in df.items()}   # rarer units weigh more
have=collections.Counter(); TARGET=4
quota={"msa":5400,"wikipedia":1300,"classical":1300}
taken=collections.Counter(); chosen=[]
def gain(i):
    f=U[i]; return sum(W[k]*max(0,min(n,TARGET-have[k])) for k,n in f.items())/math.sqrt(len(sents[i].split()))
heap=[(-gain(i),i) for i in range(len(sents))]; heapq.heapify(heap)
cat_of=lambda i: pool[sents[i]].split(":")[0]
mcat=collections.Counter()
while heap and len(chosen)<sum(quota.values()):
    g,i=heapq.heappop(heap); c=cat_of(i)
    if taken[c]>=quota[c]: continue
    if c=="msa" and mcat[pool[sents[i]]]>=quota["msa"]//10+40: continue
    ng=gain(i)
    if heap and ng < -heap[0][0]-1e-9: heapq.heappush(heap,(-ng,i)); continue
    chosen.append(i); taken[c]+=1; mcat[pool[sents[i]]]+=1
    for k,n in U[i].items(): have[k]+=n
q=sum(1 for i in chosen if sents[i].endswith("؟"))
words=sum(len(sents[i].split()) for i in chosen)
cov3=sum(1 for k in df if k.startswith("3:") and have[k]>0); all3=sum(1 for k in df if k.startswith("3:"))
print("chosen",len(chosen),taken,"questions",q,"words",words,"hours ~%.1f"%(words/120/60*1.0*60/60), "trigram coverage %d/%d"%(cov3,all3))
json.dump([[sents[i],pool[sents[i]]] for i in chosen],open("chosen.json","w"),ensure_ascii=False)
