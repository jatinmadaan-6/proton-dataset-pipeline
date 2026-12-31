from .config import load_yaml

def to_conversation(record, prompts=None):
    prompts=prompts or load_yaml("config/task_prompts.yaml")["prompts"]
    task=record["task"]["task_type"]
    if task not in prompts: raise ValueError(f"No system prompt configured for task type {task}")
    if record.get("quality",{}).get("review_status")!="approved": raise ValueError("Only approved canonical records can be converted")
    if record.get("quality",{}).get("validation_status")!="passed": raise ValueError("Only structurally and quality-valid records can be converted")
    return {"messages":[{"role":"system","content":prompts[task]},{"role":"user","content":record["content"]["input"]},{"role":"assistant","content":record["content"]["output"]}],"metadata":{"sample_id":record["sample_id"],"source_dataset":record["source"]["dataset"],"source_id":record["source"].get("source_id"),"task_type":task,"is_synthetic":record.get("generation",{}).get("is_synthetic",False)}}

def validate_conversation(row):
    msgs=row.get("messages")
    if not isinstance(msgs,list) or len(msgs)<3: return ["messages must contain system, user, assistant"]
    roles=[m.get("role") for m in msgs]
    if roles[:3]!=["system","user","assistant"]: return ["first three roles must be system, user, assistant"]
    if any(role not in {"system","user","assistant"} for role in roles): return ["invalid role"]
    if any(not isinstance(m.get("content"),str) for m in msgs): return ["message content must be string"]
    return []
