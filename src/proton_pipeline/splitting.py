import hashlib

def split_records(records, seed=42, proportions=None):
    proportions=proportions or {"train":.8,"validation":.1,"test":.1}
    if abs(sum(proportions.values())-1)>1e-9: raise ValueError("Split proportions must sum to 1")
    # Union records connected by any source document identifier (SciFact claims
    # can cite several papers and papers can support several claims).
    parents=list(range(len(records)))
    def find(i):
        while parents[i]!=i: parents[i]=parents[parents[i]]; i=parents[i]
        return i
    def union(a,b):
        ra,rb=find(a),find(b)
        if ra!=rb: parents[max(ra,rb)]=min(ra,rb)
    first_by_doc={}; fallback_by_index={}
    for i,r in enumerate(records):
        docs=[]; src=r.get("source",{}); doc=src.get("source_document_id")
        if doc: docs.append(str(doc))
        ann=r.get("annotations",{}) or {}
        docs.extend(map(str,ann.get("related_document_ids",[])))
        if docs:
            for d in set(docs):
                if d in first_by_doc: union(i,first_by_doc[d])
                else: first_by_doc[d]=i
        else:
            fallback_by_index[i]=f"fallback:{src.get('dataset')}:{src.get('source_id')}"
    components={}
    for i,r in enumerate(records):
        root=find(i); components.setdefault(root,[]).append(r)
    group_keys={root:sorted({str(d) for r in rows for d in ([r.get('source',{}).get('source_document_id')] if r.get('source',{}).get('source_document_id') else [])+list((r.get('annotations',{}) or {}).get('related_document_ids',[]))}) for root,rows in components.items()}
    keys={root:("docs:"+"|".join(group_keys[root]) if group_keys[root] else fallback_by_index[next(i for i in range(len(records)) if find(i)==root)]) for root in components}
    names=list(proportions); ordered=sorted(components,key=lambda root:hashlib.sha256(f"{seed}:{keys[root]}".encode()).hexdigest())
    targets={k:proportions[k]*len(ordered) for k in names}; counts={k:0 for k in names}; assignment={}
    # Preserve official QASPER test papers as test data so they can never flow
    # into training or prompt-tuning records after a new split is made.
    for root,group_records in components.items():
        if any((r.get("annotations",{}) or {}).get("source_split")=="test" for r in group_records):
            assignment[root]="test"; counts["test"]+=1
    for root in ordered:
        if root in assignment: continue
        chosen=max(names,key=lambda n:(targets[n]-counts[n],-names.index(n)))
        assignment[root]=chosen; counts[chosen]+=1
    rows=[]
    index_by_id={id(r):i for i,r in enumerate(records)}
    for r in sorted(records,key=lambda x:x["sample_id"]): rows.append((assignment[find(index_by_id[id(r)])],r))
    return rows

