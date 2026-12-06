import json, re, math, heapq, collections
MARK="\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0670"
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

BAD_START=set('من في على إلى الى عن ما لا أن ان إن إلا الا أو او ثم بل حتى كما لكن الذي التي الذين وهو وهي فهو فهي مع عند قد لم لن به بها له لها منه منها فيه فيها عليه عليها'.split())
src=sum((json.load(open("agree_%d.json"%k)) for k in (0,1)),[])
qs=json.load(open("q_ok.json"))+[l for l in open("q.txt",encoding="utf-8").read().split("\n") if l.strip() and l not in json.load(open("q_ok.json"))]
seen=set(); items=[]
for t,c,how in src:
    t=re.sub(r"\s+([،؛؟!.:])",r"\1",t.strip())
    if t[-1] not in ".؟!": t=t.rstrip("،؛:")+"."
    cc=c.split(":")[0]
    if cc=="classical":
        first=re.sub("[\u064b-\u0652\u0670]","",t.split()[0])
        # passages cut out of a longer text read badly: no line starting in mid-sentence, no verse or ellipsis
        if first in BAD_START or "..." in t or ".." in t or "#" in t or t.count("؛")>1: continue
    if t not in seen and 5<=len(t.split())<=24: seen.add(t); items.append((t,cc))
print(len(items), collections.Counter(c for _,c in items))
sents=[t for t,_ in items]; cats=[c for _,c in items]; U=[units(v) for v in sents]
df=collections.Counter(k for f in U for k in f); W={k:1.0/math.log(2+c) for k,c in df.items()}
have=collections.Counter(); TARGET=4; quota={"msa":6446,"classical":0}; taken=collections.Counter(); chosen=[]
gain=lambda i: sum(W[k]*max(0,min(n,TARGET-have[k])) for k,n in U[i].items())/math.sqrt(len(sents[i].split()))
heap=[(-gain(i),i) for i in range(len(sents))]; heapq.heapify(heap)
while heap and len(chosen)<sum(quota.values()):
    g,i=heapq.heappop(heap)
    if taken[cats[i]]>=quota[cats[i]]: continue
    ng=gain(i)
    if heap and ng < -heap[0][0]-1e-9: heapq.heappush(heap,(-ng,i)); continue
    chosen.append(i); taken[cats[i]]+=1
    for k,n in U[i].items(): have[k]+=n
lines=[sents[i] for i in chosen]
# a question or exclamation every 40 lines, so even a partial recording has some
for j,q in enumerate(qs): lines.insert(min(len(lines),20+j*40), q)
words=sum(len(l.split()) for l in lines)
c3=sum(1 for k in df if k[0]=="3" and have[k]); a3=sum(1 for k in df if k[0]=="3")
print(len(lines), taken, "words",words, "trigram units covered %d of %d"%(c3,a3))
json.dump(lines,open("final.json","w"),ensure_ascii=False)
