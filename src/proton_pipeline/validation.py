import json
from pathlib import Path
from jsonschema import Draft202012Validator

def schema_validator(path="config/schema.json"):
    schema = json.loads(Path(path).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)

def validate_record(record, validator=None):
    validator = validator or schema_validator()
    return sorted(validator.iter_errors(record), key=lambda e: list(e.absolute_path))

def validate_canonical_file(source, quarantined, schema_path="config/schema.json"):
    from .utils import read_jsonl, atomic_jsonl
    validator = schema_validator(schema_path); good=[]; bad=[]
    for row in read_jsonl(source):
        errors = validate_record(row, validator)
        if errors: bad.append({"record": row, "reasons": [e.message for e in errors]})
        else: good.append(row)
    if bad: atomic_jsonl(quarantined, bad)
    return good, bad
