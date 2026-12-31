from collections import defaultdict
import re
from .utils import canonical_json, text_fingerprint, stable_id

def detect_duplicates(records, threshold=0.92):
    exact=defaultdict(list); normalized=defaultdict(list)
    for r in records:
        content_payload={"task":r.get("task"),"content":r.get("content"),"evidence":r.get("evidence")}
        exact[canonical_json(content_payload)].append(r["sample_id"])
        normalized[text_fingerprint(r.get("content",{}).get("input","")+"\n"+r.get("content",{}).get("output",""))].append(r["sample_id"])
    exact_groups=[v for v in exact.values() if len(v)>1]; norm_groups=[v for v in normalized.values() if len(v)>1]
    candidates=[(r["sample_id"],text_fingerprint(r.get("content",{}).get("input","")+"\n"+r.get("content",{}).get("output",""))) for r in records]
    near=[]; buckets=defaultdict(list); shingles=[]
    for i,(sid,txt) in enumerate(candidates):
        words=re.findall(r"\w+",txt)
        if len(words)<8: continue
        sig={" ".join(words[j:j+8]) for j in range(len(words)-7)}
        shingles.append((i,sig))
        for shingle in sig: buckets[shingle].append(i)
    pairs=set(); common_limit=max(40,len(records)//10)
    for indexes in buckets.values():
        if len(indexes)>common_limit: continue
        for pos,i in enumerate(indexes):
            for j in indexes[pos+1:]: pairs.add((min(i,j),max(i,j)))
    sig_by_index=dict(shingles)
    for i,j in sorted(pairs):
        sid,a=candidates[i]; sid2,b=candidates[j]
        if len(a)<40 or len(b)<40 or abs(len(a)-len(b))/max(len(a),len(b))>=0.3: continue
        left,right=sig_by_index.get(i,set()),sig_by_index.get(j,set())
        similarity=len(left&right)/len(left|right) if left and right else 0
        if similarity>=threshold: near.append([sid,sid2])
    return {"exact_duplicate_groups":exact_groups,"normalized_duplicate_groups":norm_groups,"near_duplicate_pairs":near,"threshold":threshold,"near_duplicate_method":"Jaccard similarity over unique contiguous 8-word shingles; candidate pairs must share a shingle"}

