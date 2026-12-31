from .utils import stable_id

def to_canonical(row, licence="pending_review", licence_url=None, source_url=None):
    ds=row.get("dataset","unknown"); srcid=str(row.get("source_id",stable_id("SRC",row)))
    docid=row.get("source_document_id")
    if ds=="PubMedQA":
        inp=(row.get("question","")+"\n\nResearch context:\n"+row.get("context","")).strip()
        output=str(row.get("long_answer") or row.get("final_decision") or "")
        task="biomedical_question_answering"; evidence=[]; ann={"subset":row.get("subset"),"final_decision":row.get("final_decision"),"labels":row.get("labels"),"mesh_terms":row.get("meshes"),"publication_year":row.get("year"),"raw_record":row.get("raw_record")}
    elif ds=="QASPER":
        from .extraction import _get_text
        inp=(f"Paper: {row.get('title','')}\nAbstract: {_get_text(row.get('abstract',''))}\n\nQuestion: {row.get('question','')}").strip()
        answers=row.get("answers",[]); output=""; answer_texts=[]
        unanswerable_flags=[]; answer_evidence=[]
        for ans in answers:
            if isinstance(ans,dict):
                free=ans.get("answer",{}); txt=free.get("free_form_answer","") if isinstance(free,dict) else ""
                if txt: answer_texts.append(str(txt))
                if isinstance(free,dict):
                    spans=free.get("extractive_spans",[]) or []
                    if spans: answer_texts.append(" ".join(map(str,spans)))
                    yes_no=free.get("yes_no")
                    if isinstance(yes_no,bool): answer_texts.append("Yes" if yes_no else "No")
                    unanswerable_flags.append(bool(free.get("unanswerable",False)))
                    answer_evidence.extend(free.get("evidence",[]) or [])
                    answer_evidence.extend(free.get("highlighted_evidence",[]) or [])
        output="\n".join(answer_texts)
        if not output and unanswerable_flags and all(unanswerable_flags): output="Unanswerable based on the source annotation."
        task="scientific_question_answering"; evidence=answer_evidence
        evidence_text=[str(x) for x in answer_evidence if isinstance(x,str) and x.strip()]
        if evidence_text: inp += "\n\nSource evidence:\n"+"\n".join(evidence_text)
        ann={"answers":answers,"source_split":row.get("source_split"),"unanswerable":bool(unanswerable_flags) and all(unanswerable_flags),"paper_id":docid,"paper_record_ref":row.get("paper_record_ref"),"raw_record":row.get("raw_record")}
    elif ds=="SciFact":
        inp="Claim: "+str(row.get("claim","")); docs=row.get("evidence",[])
        for item in docs:
            sentence_text=[s.get("text") for s in item.get("sentences",[]) if s.get("text")]
            if sentence_text: inp += "\nEvidence ("+str(item.get("label") or "unspecified")+"): "+" ".join(sentence_text)
        output=str(row.get("label") or ""); task="claim_verification"; evidence=docs
        ann={"original_label":row.get("label"),"related_document_ids":row.get("related_documents",[]),"raw_record":row.get("raw_record")}
    elif ds=="BioASQ":
        raw=row.get("raw_record",{}); inp=str(raw.get("body",raw.get("question",""))); output=str(raw.get("ideal_answer",raw.get("exact_answer","")))
        if isinstance(raw.get("ideal_answer"),list): output="\n".join(map(str,raw["ideal_answer"]))
        task="biomedical_question_answering"; evidence=raw.get("snippets",[]); ann={"raw_record":raw,"original_type":raw.get("type"),"original_answers":raw.get("exact_answer")}
    else: raise ValueError(f"Unsupported dataset: {ds}")
    sid=stable_id("PROTON",{"dataset":ds,"source_id":srcid,"question":inp})
    flags=[]
    if not inp.strip(): flags.append("empty_input")
    if not output.strip(): flags.append("missing_answer")
    return {"schema_version":"1.0","sample_id":sid,"source":{"dataset":ds,"source_id":srcid,"source_document_id":docid,"source_url":source_url,"licence":licence,"licence_source_url":licence_url,"source_version":None,"raw_record_ref":f"data/extracted/{ds.lower()}.jsonl"},"task":{"task_type":task,"instruction":"Answer using the supplied research context."},"content":{"input":inp,"output":output},"evidence":{"supporting_evidence":evidence,"contradicting_evidence":[],"evidence_metadata":{}},"annotations":ann,"quality":{"validation_status":"failed" if flags else "passed","review_status":"pending","quality_flags":flags},"generation":{"is_synthetic":False,"generator_model":None,"generation_version":None}}
