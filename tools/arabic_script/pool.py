import pyarrow.parquet as pq, re, json, os, sys, random
from huggingface_hub import hf_hub_download
random.seed(7)
AR=re.compile(r"^[ء-ْٰ\s،؛؟!.,:\-]+$")
MARK=re.compile(r"[ً-ْ]")
LET="ابتثجحخدذرزسشصضطظعغفقكلمنهويىءآأؤإئة"
def good(v):
    v=re.sub(r"\s+"," ",v.strip())
    if not AR.match(v): return None
    w=v.split()
    if not 6<=len(w)<=22 or len(v)>170: return None
    lets=[c for c in v if c in LET]
    # every consonant marked except long vowels/alif-forms
    cons=[i for i,c in enumerate(v) if c in LET and c not in "اىآ"]
    marked=sum(1 for i in cons if i+1<len(v) and MARK.match(v[i+1]) or (i+2<len(v) and v[i+1]=="ّ"))
    if marked < 0.85*len(cons): return None
    if v[-1] not in ".؟!": v=v.rstrip("،؛:,-")+"."
    return v
keep={"wikipedia":[], "tashkeela":[], "shamela":[], "hadith":[]}
cap={"wikipedia":60000,"tashkeela":20000,"shamela":20000,"hadith":3000}
for k in range(8):
    f=hf_hub_download('Abdou/arabic-tashkeel-dataset',f'data/train-0000{k}-of-00008.parquet',repo_type='dataset',local_dir='./ab')
    t=pq.read_table(f,columns=["vocalized","source"]).to_pandas()
    for src in keep:
        sub=t[t.source==src].vocalized.tolist(); random.shuffle(sub)
        for v in sub:
            if len(keep[src])>=cap[src]: break
            g=good(v)
            if g: keep[src].append(g)
    os.remove(f); print(k,{s:len(x) for s,x in keep.items()},flush=True)
json.dump(keep,open("pool_ab.json","w"),ensure_ascii=False)
