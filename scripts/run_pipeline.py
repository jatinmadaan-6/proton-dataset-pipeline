import argparse, json, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from proton_pipeline.pipeline import run_all

def main():
    p=argparse.ArgumentParser(description="Run the Proton dataset pipeline")
    p.add_argument("--all",action="store_true",required=True); p.add_argument("--config",default="config/pipeline.yaml")
    p.add_argument("--seed",type=int); p.add_argument("--dataset"); p.add_argument("--dry-run",action="store_true")
    p.add_argument("--resume",action="store_true"); p.add_argument("--force",action="store_true"); a=p.parse_args()
    try:
        result=run_all(config_path=a.config,seed=a.seed,dataset=a.dataset,dry_run=a.dry_run,resume=a.resume,force=a.force)
        print(json.dumps(result,indent=2)); raise SystemExit(0 if all(x["status"]=="completed" for x in result) else 1)
    except Exception as exc: print(f"ERROR: {type(exc).__name__}: {exc}",file=sys.stderr); raise SystemExit(1)
if __name__=="__main__": main()
