from .utils import read_jsonl, atomic_jsonl

def apply_review(input_path, decisions_path, output_path):
    records={r["sample_id"]:r for r in read_jsonl(input_path)}
    decisions=list(read_jsonl(decisions_path)); audit=[]
    for decision in decisions:
        sid=decision["sample_id"]; status=decision["review_status"]
        if sid not in records: raise KeyError(f"Unknown sample_id {sid}")
        if status not in {"approved","rejected","pending"}: raise ValueError(f"Invalid review status: {status}")
        rec=records[sid]; before=rec["quality"]["review_status"]; rec["quality"]["review_status"]=status
        rec["quality"].setdefault("review_audit",[]).append({"from":before,"to":status,"reviewer":decision.get("reviewer"),"reason":decision.get("reason")})
        audit.append(rec)
    atomic_jsonl(output_path,[records[k] for k in sorted(records)])
    return audit
