import sys, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from proton_pipeline.validation import schema_validator
from proton_pipeline.config import load_config

def main():
    checks={"python":sys.version.split()[0],"schema_valid":False,"config_valid":False,"optional_hf_available":False}
    schema_validator(); checks["schema_valid"]=True
    load_config(); checks["config_valid"]=True
    try: import huggingface_hub; checks["optional_hf_available"]=True
    except ImportError: pass
    print(json.dumps(checks,indent=2)); return 0
if __name__=="__main__": raise SystemExit(main())
