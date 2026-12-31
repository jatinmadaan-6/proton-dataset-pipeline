from collections import Counter
from pathlib import Path
import json, csv
from .utils import utc_now

def write_json(path,obj):
    p=Path(path); p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")

def quality_report(records, duplicates=None, quarantined=0):
    return {"generated_utc":utc_now(),"total_records":len(records),"valid_records":sum(r.get("quality",{}).get("validation_status")=="passed" for r in records),"invalid_records":sum(r.get("quality",{}).get("validation_status")=="failed" for r in records),"quarantined_records":quarantined,"duplicates":duplicates or {},"missing_answers":sum("missing_answer" in r.get("quality",{}).get("quality_flags",[]) for r in records),"missing_evidence":sum(not r.get("evidence",{}).get("supporting_evidence") for r in records),"review_status_distribution":dict(Counter(r.get("quality",{}).get("review_status") for r in records))}

def export_reports(records, split_rows, out="reports/final"):
    out=Path(out); out.mkdir(parents=True,exist_ok=True)
    tasks=Counter(r["task"]["task_type"] for r in records); sources=Counter(r["source"]["dataset"] for r in records)
    split_counts=Counter(s for s,_ in split_rows)
    report={"generated_utc":utc_now(),"total_canonical_records":len(records),"total_approved_records":sum(r["quality"]["review_status"]=="approved" for r in records),"original_records":sum(not r["generation"]["is_synthetic"] for r in records),"synthetic_records":sum(r["generation"]["is_synthetic"] for r in records),"split_counts":dict(split_counts),"task_distribution":dict(tasks),"source_distribution":dict(sources),"rejection_count":sum(r["quality"]["review_status"]=="rejected" for r in records)}
    write_json(out/"final_dataset_report.json",report)
    for filename,counter in (("task_distribution.csv",tasks),("source_distribution.csv",sources)):
        with (out/filename).open("w",newline="",encoding="utf-8") as f:
            w=csv.writer(f); w.writerow(["name","count"]); w.writerows(sorted(counter.items()))
    return report
