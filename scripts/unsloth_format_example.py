"""Illustrative Unsloth formatting interface; never downloads weights or trains."""
from datasets import load_dataset
from transformers import AutoTokenizer

MODEL = "YOUR_APPROVED_QWEN_MODEL"
tokenizer = AutoTokenizer.from_pretrained(MODEL, trust_remote_code=False)
data = load_dataset("json", data_files="data/conversational/train.jsonl", split="train")

def format_row(row):
    return {"text": tokenizer.apply_chat_template(row["messages"], tokenize=False, add_generation_prompt=False)}

formatted = data.map(format_row)
print(formatted[0]["text"])
