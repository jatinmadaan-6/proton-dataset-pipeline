from pathlib import Path
import json, zipfile, tarfile
from .utils import atomic_jsonl, stable_id, read_jsonl

def _json_records(path):
    p=Path(path)
    if p.suffix.lower()==".jsonl": return list(read_jsonl(p))
    obj=json.loads(p.read_text(encoding="utf-8"))
    if isinstance(obj,list): return obj
    if isinstance(obj,dict): return [obj]
    raise ValueError(f"Unsupported JSON root in {p}: {type(obj).__name__}")

def _parquet_records(path):
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError("Parquet extraction requires pyarrow. Install with pip install -e '.[hf]'.") from exc
    return pq.read_table(path).to_pylist()

def _get_text(value):
    if value is None: return ""
    if isinstance(value,str): return value
    if isinstance(value,list): return "\n".join(_get_text(v) for v in value)
    if isinstance(value,dict):
        for key in ("text","content","answer","value"):
            if key in value: return _get_text(value[key])
    return str(value)

def extract_pubmedqa(raw_dir="data/raw/pubmedqa"):
    out=[]
    for path in sorted(Path(raw_dir).glob("*.json")):
        if path.name.endswith("manifest.json"): continue
        subset=path.stem
        data=json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data,dict): raise ValueError(f"PubMedQA expected object map in {path}")
        for source_id,rec in sorted(data.items(),key=lambda x:str(x[0])):
            if not isinstance(rec,dict): continue
            context=rec.get("context",{}); paragraphs=context.get("contexts",[]) if isinstance(context,dict) else rec.get("CONTEXTS",[])
            question=_get_text(rec.get("question",rec.get("QUESTION"))); long_answer=rec.get("long_answer",rec.get("LONG_ANSWER")); decision=rec.get("final_decision",rec.get("FINAL_DECISION"))
            answer=_get_text(long_answer) or _get_text(decision)
            if isinstance(paragraphs,str): paragraphs=[paragraphs]
            out.append({"dataset":"PubMedQA","subset":subset,"source_id":str(source_id),"source_document_id":str(source_id),"question":question,"context":"\n".join(map(_get_text,paragraphs)),"final_decision":decision,"long_answer":long_answer,"labels":rec.get("labels",rec.get("LABELS")),"meshes":rec.get("MESHES"),"year":rec.get("YEAR"),"raw_record":rec})
    return out

def extract_qasper(raw_dir="data/raw/qasper"):
    root=Path(raw_dir); paths=[p for p in list(root.rglob("*.json"))+list(root.rglob("*.jsonl")) if not p.name.endswith("manifest.json")]; paths+=list(root.rglob("*.parquet")); out=[]; papers=[]
    # JSONL/JSON split files and nested export are supported; parquet requires an explicit conversion step.
    for path in sorted(paths):
        records=_parquet_records(path) if path.suffix.lower()==".parquet" else _json_records(path)
        split_name=next((name for name in ("train","dev","validation","test") if name in path.stem.lower()),None)
        papers.extend((paper,split_name) for paper in records)
    for archive_path in sorted(root.rglob("*.tgz")):
        with tarfile.open(archive_path,"r:gz") as archive:
            for member in archive.getmembers():
                if member.isfile() and member.name.lower().endswith(".json"):
                    stream=archive.extractfile(member)
                    if stream is not None:
                        data=json.loads(stream.read().decode("utf-8")); split_name=next((name for name in ("train","dev","validation","test") if name in Path(member.name).stem.lower()),None)
                        papers.extend((paper,split_name) for paper in (list(data.values()) if isinstance(data,dict) else data))
    for paper,source_split in papers:
        if not isinstance(paper,dict): continue
        paper_id=str(paper.get("id",paper.get("paper_id",stable_id("PAPER",paper))))
        title=_get_text(paper.get("title")); abstract=_get_text(paper.get("abstract"))
        full=paper.get("full_text",{}) or {}
        if isinstance(full,dict): sections=full.get("section_name",[]); paragraphs=full.get("paragraphs",[])
        elif isinstance(full,list):
            sections=[section.get("section_name","") for section in full if isinstance(section,dict)]
            paragraphs=[p for section in full if isinstance(section,dict) for p in section.get("paragraphs",[])]
        else: sections=[]; paragraphs=[]
        questions=paper.get("qas",paper.get("questions",[])) or []
        for idx,q in enumerate(questions):
            question=_get_text(q.get("question")); answers=q.get("answers",[]) or []
            out.append({"dataset":"QASPER","source_id":str(q.get("question_id",f"{paper_id}:q{idx}")),"source_document_id":paper_id,"source_split":source_split,"title":title,"abstract":abstract,"question":question,"answers":answers,"raw_record":q,"paper_record":paper})
    if not out: raise FileNotFoundError("No QASPER paper/question records found in the official repository snapshot; the available files may be metadata or dummy fixtures only.")
    return out

def extract_scifact(raw_dir="data/raw/scifact"):
    root=Path(raw_dir); out=[]
    claims=[]; corpus={}
    def ingest_jsonl(name, lines):
        nonlocal claims,corpus
        if Path(name).name.startswith("claims_"):
            claims.extend(json.loads(line) for line in lines if line.strip())
        elif Path(name).name=="corpus.jsonl":
            for line in lines:
                if line.strip():
                    doc=json.loads(line); corpus[str(doc.get("doc_id",doc.get("id")))]=doc
    for path in root.rglob("claims*.jsonl"):
        ingest_jsonl(path.name,path.read_text(encoding="utf-8").splitlines())
    for path in root.rglob("corpus*.jsonl"):
        ingest_jsonl(path.name,path.read_text(encoding="utf-8").splitlines())
    for path in root.rglob("*.tar.gz"):
        with tarfile.open(path,"r:gz") as archive:
            for member in archive.getmembers():
                if member.isfile() and (Path(member.name).name.startswith("claims_") or Path(member.name).name=="corpus.jsonl"):
                    stream=archive.extractfile(member)
                    if stream is not None: ingest_jsonl(member.name,stream.read().decode("utf-8").splitlines())
    if not claims and not corpus: return []
    for claim in claims:
        cid=str(claim.get("claim_id",claim.get("id"))); evidence=claim.get("evidence",{}) or {}
        docs=[]
        if isinstance(evidence,dict):
            for doc_id,rationales in evidence.items():
                doc=corpus.get(str(doc_id)); abstracts=doc.get("abstract",[]) if isinstance(doc,dict) else []
                if isinstance(rationales,list) and all(isinstance(x,int) for x in rationales): rationales=[{"sentences":rationales}]
                for rationale in rationales or []:
                    if isinstance(rationale,dict): sentence_ids=rationale.get("sentences",[]); label=rationale.get("label")
                    else: sentence_ids=rationale if isinstance(rationale,list) else []; label=None
                    snippets=[]
                    for sentence_id in sentence_ids or []:
                        try: snippets.append({"sentence_id":sentence_id,"text":abstracts[int(sentence_id)]})
                        except (IndexError,TypeError,ValueError): snippets.append({"sentence_id":sentence_id,"text":None})
                    docs.append({"doc_id":str(doc_id),"sentence_ids":sentence_ids,"label":label,"sentences":snippets,"document":doc})
        related=sorted(set(map(str,claim.get("cited_doc_ids",[])))|{str(d.get("doc_id")) for d in docs})
        labels=sorted({d["label"] for d in docs if d.get("label")})
        label=labels[0] if len(labels)==1 else ("CONFLICT" if len(labels)>1 else claim.get("label","NOT ENOUGH INFO"))
        out.append({"dataset":"SciFact","source_id":cid,"source_document_id":None,"claim":claim.get("claim",""),"label":label,"evidence":docs,"related_documents":related,"raw_record":claim})
    return out

def extract_dataset(dataset, raw_dir=None):
    raw_dir=raw_dir or f"data/raw/{dataset}"
    if dataset=="pubmedqa": return extract_pubmedqa(raw_dir)
    if dataset=="qasper": return extract_qasper(raw_dir)
    if dataset=="scifact": return extract_scifact(raw_dir)
    if dataset=="bioasq":
        out=[]
        for archive in Path(raw_dir).rglob("*.zip"):
            with zipfile.ZipFile(archive) as z:
                for name in sorted(n for n in z.namelist() if n.lower().endswith((".json",".jsonl"))):
                    raw=z.read(name).decode("utf-8")
                    if name.lower().endswith(".jsonl"): records=[json.loads(line) for line in raw.splitlines() if line.strip()]
                    else:
                        obj=json.loads(raw); records=obj if isinstance(obj,list) else [obj]
                    for rec in records:
                        if isinstance(rec,dict): out.append({"dataset":"BioASQ","source_id":str(rec.get("id",stable_id("BIO",rec))),"source_document_id":None,"raw_record":rec,"archive_member":name})
        for path in Path(raw_dir).rglob("*.json"):
            if path.name.endswith("manifest.json"): continue
            for rec in _json_records(path):
                if isinstance(rec,dict): out.append({"dataset":"BioASQ","source_id":str(rec.get("id",stable_id("BIO",rec))),"source_document_id":None,"raw_record":rec})
        return out
    raise ValueError(f"No extractor for {dataset}")

def write_extracted(dataset, records, out_dir="data/extracted"):
    path=Path(out_dir)/f"{dataset}.jsonl"
    if dataset=="qasper":
        papers={}
        normalized=[]
        for row in records:
            paper=row.get("paper_record",{}); paper_id=str(row.get("source_document_id"))
            if paper: papers[paper_id]=paper
            out=dict(row); out.pop("paper_record",None); out["paper_record_ref"]=f"data/extracted/qasper_papers.jsonl#{paper_id}"; normalized.append(out)
        atomic_jsonl(Path(out_dir)/"qasper_papers.jsonl",[{"source_document_id":pid,"paper_record":papers[pid]} for pid in sorted(papers)])
        records=normalized
    atomic_jsonl(path,records); return path
