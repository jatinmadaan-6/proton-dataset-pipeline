import argparse, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from proton_pipeline.review import apply_review

def main():
    p=argparse.ArgumentParser(description="Apply human review decisions to canonical records")
    p.add_argument("--decisions",required=True,help="JSONL with sample_id, review_status, reviewer, and reason")
    p.add_argument("--input",default="data/canonical/canonical.jsonl")
    p.add_argument("--output",default="data/reviewed/canonical_reviewed.jsonl")
    args=p.parse_args(); result=apply_review(args.input,args.decisions,args.output)
    print(f"Applied {len(result)} review decisions; output: {args.output}")
if __name__=="__main__": main()
