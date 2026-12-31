from pathlib import Path
import yaml

def load_yaml(path):
    with Path(path).open(encoding="utf-8") as f:
        value = yaml.safe_load(f)
    return value or {}

def load_config(path="config/pipeline.yaml"):
    cfg = load_yaml(path)
    cfg["_config_path"] = str(Path(path))
    return cfg
