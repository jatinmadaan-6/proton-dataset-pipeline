import json
from pathlib import Path
from proton_pipeline.canonical import to_canonical
from proton_pipeline.validation import schema_validator, validate_record
from proton_pipeline.extraction import extract_pubmedqa, extract_qasper, extract_scifact, write_extracted
from proton_pipeline.deduplication import detect_duplicates
from proton_pipeline.splitting import split_records
from proton_pipeline.conversion import to_conversation
from proton_pipeline.utils import stable_id

def sample(doc, source_id):
    return {"schema_version":"1.0","sample_id":stable_id("P",source_id),"source":{"dataset":"QASPER","source_id":source_id,"source_document_id":doc},"task":{"task_type":"scientific_question_answering"},"content":{"input":"Question? Context text.","output":"Answer."},"evidence":{"supporting_evidence":[],"contradicting_evidence":[],"evidence_metadata":{}},"annotations":{},"quality":{"validation_status":"passed","review_status":"approved","quality_flags":[]},"generation":{"is_synthetic":False}}

def test_canonical_schema_and_stable_id():
    row=to_canonical({"dataset":"PubMedQA","source_id":"p1","source_document_id":"d1","question":"q","context":"ctx","long_answer":"a"})
    assert row["sample_id"]==to_canonical({"dataset":"PubMedQA","source_id":"p1","source_document_id":"d1","question":"q","context":"ctx","long_answer":"a"})["sample_id"]
    assert not validate_record(row,schema_validator())

def test_pubmed_extraction(tmp_path):
    raw=tmp_path/"pqa_labeled.json"
    raw.write_text(json.dumps({"p1":{"QUESTION":"?","question":"Which?","context":{"contexts":["one","two"]},"final_decision":"yes","long_answer":"Because","labels":{"final_decision":"yes"}}}),encoding="utf-8")
    row=extract_pubmedqa(tmp_path)[0]
    assert row["source_id"]=="p1" and row["context"]=="one\ntwo" and row["final_decision"]=="yes"

def test_duplicate_detection():
    a=sample("doc","1"); b=sample("doc","2"); b["sample_id"]=a["sample_id"]
    result=detect_duplicates([a,b])
    assert result["exact_duplicate_groups"]

def test_near_duplicate_similarity_is_reported():
    a=sample("doc-a","near-a"); b=sample("doc-b","near-b")
    words=[f"word{i}" for i in range(80)]
    a["content"]["input"]=" ".join(words); b["content"]["input"]=" ".join(words[:35]+["changed"]+words[36:])
    result=detect_duplicates([a,b],threshold=.7)
    assert result["near_duplicate_pairs"]

def test_group_split_isolated_and_deterministic():
    rows=[sample("paper-a",str(i)) for i in range(8)]+[sample("paper-b","x")]
    one=split_records(rows,7); two=split_records(rows,7)
    assert [(s,r["sample_id"]) for s,r in one]==[(s,r["sample_id"]) for s,r in two]
    groups={}
    for split,row in one: groups.setdefault(row["source"]["source_document_id"],set()).add(split)
    assert all(len(v)==1 for v in groups.values())

def test_conversation_approved_only():
    row=sample("d","s")
    assert to_conversation(row)["messages"][0]["role"]=="system"
    row["quality"]["review_status"]="pending"
    try: to_conversation(row)
    except ValueError: pass
    else: raise AssertionError("pending sample should not convert")

def test_qasper_nested_question_evidence_is_retained(tmp_path):
    paper={"id":"paper-1","title":"Study","abstract":["summary"],"full_text":{"section_name":["Methods"],"paragraphs":[["Paragraph"]]},"qas":[{"question_id":"q1","question":"How?","answers":[{"answer":{"free_form_answer":"Carefully","unanswerable":False},"evidence":[[0,1]]}]}]}
    (tmp_path/"train.json").write_text(json.dumps([paper]),encoding="utf-8")
    row=extract_qasper(tmp_path)[0]
    assert row["source_document_id"]=="paper-1" and row["answers"][0]["evidence"]==[[0,1]]
    assert row["paper_record"]["full_text"]["section_name"]==["Methods"]
    write_extracted("qasper",[row],tmp_path)
    question=json.loads((tmp_path/"qasper.jsonl").read_text(encoding="utf-8"))
    paper=json.loads((tmp_path/"qasper_papers.jsonl").read_text(encoding="utf-8"))
    assert question["paper_record_ref"].endswith("#paper-1")
    assert paper["paper_record"]["full_text"]["paragraphs"]==[["Paragraph"]]

def test_scifact_claim_document_sentence_relationship(tmp_path):
    (tmp_path/"claims_train.jsonl").write_text(json.dumps({"id":3,"claim":"Claim","label":"SUPPORT","evidence":{"42":[0]}})+"\n",encoding="utf-8")
    (tmp_path/"corpus.jsonl").write_text(json.dumps({"doc_id":42,"abstract":["evidence sentence"]})+"\n",encoding="utf-8")
    row=extract_scifact(tmp_path)[0]
    assert row["evidence"][0]["doc_id"]=="42"
    assert row["evidence"][0]["sentences"][0]["text"]=="evidence sentence"
    assert row["related_documents"]==["42"]

def test_scifact_shared_document_group_never_splits():
    a=sample("paper-a","claim-a"); b=sample("paper-b","claim-b")
    a["source"]["source_document_id"]=None; b["source"]["source_document_id"]=None
    a["annotations"]={"related_document_ids":["doc-x","doc-y"]}
    b["annotations"]={"related_document_ids":["doc-y"]}
    result=split_records([a,b],17)
    assert result[0][0]==result[1][0]

def test_official_qasper_test_group_remains_test():
    train=sample("doc-train","q-train"); test=sample("doc-test","q-test")
    test["annotations"]={"source_split":"test"}
    splits=split_records([train,test],42)
    assert {r["sample_id"]:s for s,r in splits}[test["sample_id"]]=="test"

def test_qasper_answer_forms_are_preserved():
    row={"dataset":"QASPER","source_id":"q1","source_document_id":"p1","title":"T","abstract":"A","question":"Q","answers":[{"answer":{"free_form_answer":"","extractive_spans":["source span"],"yes_no":None,"unanswerable":False,"evidence":["paragraph"]}}]}
    canonical=to_canonical(row)
    assert canonical["content"]["output"]=="source span"
    assert canonical["evidence"]["supporting_evidence"]==["paragraph"]
