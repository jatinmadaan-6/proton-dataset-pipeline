from pathlib import Path
import json, shutil
import re, statistics
import csv
from .config import load_config, load_yaml
from .acquisition import acquire
from .extraction import extract_dataset, write_extracted
from .canonical import to_canonical
from .validation import schema_validator, validate_record
from .utils import read_jsonl, atomic_jsonl, utc_now, sha256_file
from .deduplication import detect_duplicates
from .splitting import split_records
from .reports import write_json, quality_report, export_reports
from .conversion import to_conversation

STAGES=["acquisition","extraction","validation","canonical","deduplication","splitting","generation","evaluation","conversion","export"]

def _paths(cfg): return cfg["paths"]

def run_stage(stage, config_path="config/pipeline.yaml", seed=None, dataset=None, dry_run=False, resume=False, force=False, subsets=None):
    cfg=load_config(config_path); paths=_paths(cfg); seed=cfg.get("seed",42) if seed is None else seed
    datasets=[dataset] if dataset else cfg.get("datasets",["pubmedqa"])
    result={"stage":stage,"started_utc":utc_now(),"seed":seed,"datasets":datasets,"status":"planned" if dry_run else "running","dry_run":dry_run}
    if stage not in STAGES: raise ValueError(f"Unknown stage {stage}; choose from {', '.join(STAGES)}")
    if dry_run: return result
    prerequisites={"validation":"extracted","canonical":"extracted","deduplication":"canonical","splitting":"canonical","generation":"canonical","evaluation":"canonical","conversion":"canonical","export":"canonical"}
    needed=prerequisites.get(stage)
    if needed:
        candidate=Path(paths[needed])
        exists=candidate.exists() and (any(candidate.iterdir()) if candidate.is_dir() else True)
        if not exists: raise RuntimeError(f"Stage '{stage}' requires {needed} outputs. Run its prerequisite stages first.")
    base=Path("reports/runs"); base.mkdir(parents=True,exist_ok=True)
    try:
        if stage=="acquisition":
            data=[]
            for ds in datasets:
                if ds=="bioasq": data.append({"dataset":ds,"status":"pending_user_archive","detail":"Use the BioASQ local archive import command."}); continue
                data.extend(acquire(ds,raw_dir=paths["raw"],force=force,subsets=subsets))
            report_entries=[]
            raw_root=Path(paths["raw"])
            for manifest in sorted(raw_root.glob("*/acquisition_manifest.json")):
                try: report_entries.extend(json.loads(manifest.read_text(encoding="utf-8")))
                except (json.JSONDecodeError,OSError): continue
            write_json("reports/acquisition/acquisition_report.json",{"entries":report_entries,"generated_utc":utc_now()}); result["details"]=data
            versions_path=Path(paths["metadata"])/"dataset_versions.json"
            if versions_path.exists(): versions=json.loads(versions_path.read_text(encoding="utf-8"))
            else: versions={"schema_version":"1.0","datasets":{}}
            for item in data:
                name=item.get("dataset")
                if name and item.get("status") in {"downloaded","reused","imported"}:
                    entries=versions.setdefault("datasets",{}); version_key=next((k for k in entries if k.casefold()==name.casefold()),name)
                    entries.setdefault(version_key,{})["status"]="acquired"
                    entries[version_key]["source_version"]=item.get("source_version")
                    entries[version_key]["sha256"]=item.get("sha256")
                elif name and item.get("status")=="metadata_only_no_records":
                    entries=versions.setdefault("datasets",{}); version_key=next((k for k in entries if k.casefold()==name.casefold()),name)
                    entries.setdefault(version_key,{})["status"]="metadata_only_no_records"
            write_json(versions_path,versions)
            source_manifest=Path(paths["metadata"])/"source_manifest.csv"
            if source_manifest.exists():
                records=list(csv.DictReader(source_manifest.open(encoding="utf-8",newline="")))
                for item in data:
                    for row in records:
                        if row.get("dataset","").casefold()==item.get("dataset","").casefold():
                            if item.get("status") in {"downloaded","reused","imported"}:
                                row["download_url"]=item.get("download_url",item.get("path","")); row["source_version"]=item.get("source_version",row.get("source_version","")); row["review_status"]="acquired_licence_pending"
                            elif item.get("status")=="metadata_only_no_records": row["review_status"]="metadata_only_no_records"
                with source_manifest.open("w",encoding="utf-8",newline="") as f:
                    writer=csv.DictWriter(f,fieldnames=list(records[0]) if records else []); writer.writeheader(); writer.writerows(records)
        elif stage=="extraction":
            for ds in datasets:
                cached=Path(paths["extracted"])/f"{ds}.jsonl"
                if resume and not force and cached.exists():
                    result.setdefault("record_counts",{})[ds]=sum(1 for _ in read_jsonl(cached)); result.setdefault("reused_outputs",[]).append(str(cached)); continue
                records=extract_dataset(ds,Path(paths["raw"])/ds); write_extracted(ds,records,paths["extracted"])
                result.setdefault("record_counts",{})[ds]=len(records)
        elif stage=="validation":
            details={}
            for ds in datasets:
                source=Path(paths["extracted"])/f"{ds}.jsonl"
                if not source.exists(): raise FileNotFoundError(f"Missing extracted input {source}; run extraction first.")
                rows=list(read_jsonl(source)); missing=[]
                for i,row in enumerate(rows):
                    if not row.get("source_id"): missing.append({"index":i,"field":"source_id"})
                    if not row.get("dataset"): missing.append({"index":i,"field":"dataset"})
                details[ds]={"record_count":len(rows),"detected_fields":sorted({k for r in rows for k in r}),"missing_required_fields":missing,"validation_failures":len(missing)}
            write_json("reports/schema/schema_report.json",details); result["details"]=details
        elif stage=="canonical":
            sources=load_yaml("config/sources.yaml")["datasets"]; rows=[]
            for ds in datasets:
                file=Path(paths["extracted"])/f"{ds}.jsonl"
                if not file.exists(): raise FileNotFoundError(f"Missing extracted input {file}; run extraction first.")
                spec=sources.get(ds,{})
                dataset_rows=[to_canonical(r,licence=spec.get("licence","pending_review"),licence_url=spec.get("licence_source_url"),source_url=spec.get("source_url")) for r in read_jsonl(file)]
                dataset_rows.sort(key=lambda r:r["sample_id"])
                atomic_jsonl(Path(paths["canonical"])/"by_dataset"/f"{ds}.jsonl",dataset_rows)
            for file in sorted((Path(paths["canonical"])/"by_dataset").glob("*.jsonl")):
                rows.extend(read_jsonl(file))
            source_hashes={file.stem:sha256_file(file) for file in Path(paths["extracted"]).glob("*.jsonl")}
            rows.sort(key=lambda r:r["sample_id"]); atomic_jsonl(Path(paths["canonical"])/"canonical.jsonl",rows)
            provenance=[{"sample_id":r["sample_id"],"source_dataset":r["source"]["dataset"],"source_id":r["source"].get("source_id"),"source_document_id":r["source"].get("source_document_id"),"extracted_file_sha256":source_hashes.get(r["source"]["dataset"].lower()),"schema_version":r["schema_version"],"pipeline_config_version":cfg.get("version"),"processing_timestamp_utc":utc_now()} for r in rows]
            atomic_jsonl(Path(paths["metadata"])/"provenance.jsonl",provenance)
            validator=schema_validator(); valid=[]; bad=[]
            for row in rows:
                errs=validate_record(row,validator)
                if errs: bad.append({"record":row,"reasons":[e.message for e in errs]})
                else: valid.append(row)
            atomic_jsonl(Path(paths["quarantined"])/"schema_failures.jsonl",bad)
            quality_bad=[{"record":r,"reasons":r["quality"].get("quality_flags",[])} for r in valid if r["quality"].get("validation_status")=="failed"]
            atomic_jsonl(Path(paths["quarantined"])/"quality_failures.jsonl",quality_bad)
            result.update(records=len(rows),schema_valid=len(valid),schema_invalid=len(bad),quality_failed=len(quality_bad))
        elif stage=="deduplication":
            rows=list(read_jsonl(Path(paths["canonical"])/"canonical.jsonl")); report=detect_duplicates(rows,cfg.get("near_duplicate_threshold",.92))
            write_json("reports/quality/deduplication_report.json",report); result["counts"]={"exact_duplicate_groups":len(report["exact_duplicate_groups"]),"normalized_duplicate_groups":len(report["normalized_duplicate_groups"]),"near_duplicate_pairs":len(report["near_duplicate_pairs"]),"threshold":report["threshold"]}
        elif stage=="splitting":
            rows=list(read_jsonl(Path(paths["canonical"])/"canonical.jsonl")); splits=split_records(rows,seed,cfg.get("split"))
            manifest=[]; split_content={"train":[],"validation":[],"test":[]}
            for name,row in splits:
                split_content.setdefault(name,[]).append(row)
                doc=row["source"].get("source_document_id"); related=row.get("annotations",{}).get("related_document_ids",[])
                manifest.append({"sample_id":row["sample_id"],"source_document_id":doc,"source_document_group":related,"assigned_split":name,"split_seed":seed,"split_configuration_version":cfg.get("version"),"grouping_fallback_used":not bool(doc or related)})
            for name,split_rows in split_content.items():
                split_dir=Path(paths["splits"])/name; atomic_jsonl(split_dir/"records.jsonl",split_rows)
                for stale in split_dir.glob("PROTON_*.jsonl"):
                    stale.unlink()
            atomic_jsonl(Path(paths["metadata"])/"split_manifest.jsonl",manifest); result["split_counts"]={n:sum(1 for s,_ in splits if s==n) for n in ("train","validation","test")}
            result["records_using_fallback_grouping"]=sum(not (r["source"].get("source_document_id") or r.get("annotations",{}).get("related_document_ids")) for r in rows)
        elif stage=="generation":
            write_json("reports/quality/generation_report.json",{"enabled":False,"reason":"Synthetic generation is disabled by default; no records generated."}); result["enabled"]=False
        elif stage=="evaluation":
            rows=list(read_jsonl(Path(paths["canonical"])/"canonical.jsonl")); review=[r for r in rows if r["quality"]["review_status"]=="pending"]
            atomic_jsonl(Path(paths["reviewed"])/"review_queue.jsonl",review)
            duplicate_path=Path("reports/quality/deduplication_report.json")
            duplicates=json.loads(duplicate_path.read_text(encoding="utf-8")) if duplicate_path.exists() else {}
            schema_quarantine=Path(paths["quarantined"])/"schema_failures.jsonl"; quality_quarantine=Path(paths["quarantined"])/"quality_failures.jsonl"
            quarantined=sum(1 for p in (schema_quarantine,quality_quarantine) if p.exists() for _ in read_jsonl(p))
            write_json("reports/quality/quality_report.json",quality_report(rows,duplicates=duplicates,quarantined=quarantined)); result["review_queue_count"]=len(review)
        elif stage=="conversion":
            reviewed=Path(paths["reviewed"])/"canonical_reviewed.jsonl"
            source=reviewed if reviewed.exists() else Path(paths["canonical"])/"canonical.jsonl"
            rows=list(read_jsonl(source)); approved=[r for r in rows if r["quality"]["review_status"]=="approved"]
            conv=[to_conversation(r) for r in approved]; atomic_jsonl(Path(paths["conversational"])/"approved.jsonl",conv); result["converted"]=len(conv)
        elif stage=="export":
            rows=list(read_jsonl(Path(paths["canonical"])/"canonical.jsonl")); splitrows=split_records(rows,seed,cfg.get("split")); convfile=Path(paths["conversational"])/"approved.jsonl"
            approved={r["metadata"]["sample_id"]:r for r in read_jsonl(convfile)} if convfile.exists() else {}
            for name in ("train","validation","test"):
                output=[approved[r["sample_id"]] for split,r in splitrows if split==name and r["sample_id"] in approved]
                atomic_jsonl(Path(paths["conversational"])/f"{name}.jsonl",output)
            write_json(Path(paths["conversational"])/"dataset_statistics.json",{"canonical_records":len(rows),"approved_exports":len(approved),"split_counts":{n:sum(1 for s,_ in splitrows if s==n and _["sample_id"] in approved) for n in ("train","validation","test")}})
            write_json(Path(paths["conversational"])/"training_manifest.json",{"format":"messages-jsonl","seed":seed,"chat_template":"Apply the target Qwen tokenizer chat template once during training preparation; stored messages contain no special tokens.","training_executed":False})
            lengths=[len(re.findall(r"\w+|[^\w\s]",r["content"]["input"]+" "+r["content"]["output"])) for r in rows]
            def percentile(values,p):
                if not values: return None
                values=sorted(values); return values[max(0,min(len(values)-1,round((len(values)-1)*p)))]
            write_json(Path(paths["conversational"])/"token_length_report.json",{"method":"approximate Unicode word/punctuation token count; target-model tokenizer is intentionally not downloaded","record_count":len(lengths),"average":statistics.mean(lengths) if lengths else None,"p50":percentile(lengths,.5),"p90":percentile(lengths,.9),"p95":percentile(lengths,.95),"max":max(lengths) if lengths else None})
            lic=load_yaml("config/sources.yaml")["datasets"]
            write_json("reports/licensing/licensing_report.json",{"generated_utc":utc_now(),"datasets":{k:{"licence":v.get("licence","pending_review"),"licence_source_url":v.get("licence_source_url"),"underlying_document_licence":"pending_review","permitted_use":"not determined","review_status":"pending_review"} for k,v in lic.items()}})
            export_reports(rows,splitrows); result["exported"]=len(approved)
        result["status"]="completed"
    except Exception as exc:
        result["status"]="failed"; result["error"]=f"{type(exc).__name__}: {exc}"
        write_json(base/(utc_now().replace(':','').replace('-','')+"_"+stage+".json"),result)
        raise
    result["finished_utc"]=utc_now(); write_json(base/(result["finished_utc"].replace(':','').replace('-','')+"_"+stage+".json"),result)
    return result

def run_all(**kwargs):
    results=[]
    for stage in STAGES:
        results.append(run_stage(stage,**kwargs))
        if results[-1]["status"]!="completed": break
    return results
