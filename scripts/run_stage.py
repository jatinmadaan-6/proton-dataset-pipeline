import argparse, json, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from proton_pipeline.pipeline import run_stage, STAGES
from proton_pipeline.acquisition import import_bioasq

def main():
    p=argparse.ArgumentParser(description="Run one Proton dataset pipeline stage")
    p.add_argument("--stage",choices=STAGES,required=True); p.add_argument("--config",default="config/pipeline.yaml")
    p.add_argument("--seed",type=int); p.add_argument("--dataset"); p.add_argument("--dry-run",action="store_true")
    p.add_argument("--resume",action="store_true"); p.add_argument("--force",action="store_true"); p.add_argument("--archive",help="Official user-downloaded BioASQ archive")
    p.add_argument("--subset",action="append",help="PubMedQA subset (repeatable): pqa_labeled, pqa_artificial, pqa_unlabeled")
    a=p.parse_args()
    if a.archive:
        print(json.dumps(import_bioasq(a.archive),indent=2)); return
    try: print(json.dumps(run_stage(a.stage,a.config,a.seed,a.dataset,a.dry_run,a.resume,a.force,a.subset),indent=2))
    except Exception as exc: print(f"ERROR: {type(exc).__name__}: {exc}",file=sys.stderr); raise SystemExit(1)
if __name__=="__main__": main()
