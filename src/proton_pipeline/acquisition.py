from pathlib import Path
import json, zipfile, csv, tarfile
from .utils import safe_download, utc_now, sha256_file
from .config import load_yaml

def acquire(dataset, source_config="config/sources.yaml", raw_dir="data/raw", force=False, subsets=None):
    sources=load_yaml(source_config)["datasets"]
    if dataset not in sources: raise ValueError(f"Unknown dataset: {dataset}")
    spec=sources[dataset]; root=Path(raw_dir)/dataset; root.mkdir(parents=True, exist_ok=True); entries=[]
    manifest=root/"acquisition_manifest.json"
    previous=[]
    if manifest.exists():
        try: previous=json.loads(manifest.read_text(encoding="utf-8"))
        except (json.JSONDecodeError,OSError): previous=[]
    if dataset == "pubmedqa":
        selected=subsets or spec["default_subsets"]
        for name in selected:
            url=spec["files"][name]; target=root/(name+".json")
            result=safe_download(url,target,force=force)
            try:
                obj=json.loads(target.read_text(encoding="utf-8")); result["record_count"]=len(obj) if isinstance(obj,(dict,list)) else None
            except (UnicodeDecodeError,json.JSONDecodeError): result["record_count"]=None
            entries.append({"dataset":dataset,"subset":name,"source_url":spec["source_url"],"download_url":url,"timestamp_utc":utc_now(),**result})
    elif dataset == "scifact":
        url=spec["archive_url"]; target=root/"scifact-source.zip"
        result=safe_download(url,target,force=force); entries.append({"dataset":dataset,"source_url":spec["source_url"],"download_url":url,"timestamp_utc":utc_now(),**result})
        if zipfile.is_zipfile(target):
            with zipfile.ZipFile(target) as z:
                bad=z.testzip()
                if bad: raise ValueError(f"Corrupt SciFact repository archive member: {bad}")
        else: raise ValueError(f"Downloaded SciFact archive is not a valid zip: {target}")
        data_url=spec["data_archive_url"]; data_target=root/"scifact-data.tar.gz"
        data_result=safe_download(data_url,data_target,force=force)
        if not tarfile.is_tarfile(data_target): raise ValueError(f"Downloaded SciFact release is not a valid tar.gz: {data_target}")
        with tarfile.open(data_target,"r:gz") as archive:
            member_names=[m.name for m in archive.getmembers() if m.isfile()]
            claims=[n for n in member_names if Path(n).name.startswith("claims_") and n.endswith(".jsonl")]
            corpus=[n for n in member_names if Path(n).name=="corpus.jsonl"]
            claim_count=0; corpus_count=0
            for member in archive.getmembers():
                if not member.isfile() or not (Path(member.name).name.startswith("claims_") or Path(member.name).name=="corpus.jsonl"): continue
                stream=archive.extractfile(member)
                if stream is None: continue
                count=sum(1 for line in stream if line.strip())
                if Path(member.name).name.startswith("claims_"): claim_count+=count
                else: corpus_count=count
        entries.append({"dataset":dataset,"source_url":spec["source_url"],"download_url":data_url,"timestamp_utc":utc_now(),"record_count":claim_count,"corpus_record_count":corpus_count,"record_count_files":len(claims),"corpus_files":len(corpus),**data_result})
    elif dataset == "qasper":
        try:
            from huggingface_hub import snapshot_download
        except ImportError as exc: raise RuntimeError("QASPER acquisition needs optional dependencies: pip install -e '.[hf]'") from exc
        path=snapshot_download(repo_id=spec["repo_id"], repo_type="dataset", revision=spec.get("revision","main"), local_dir=str(root/"hf_snapshot"))
        from .utils import sha256_file
        files=[]
        for file in sorted(Path(path).rglob("*")):
            if file.is_file() and ".cache" not in file.parts: files.append({"path":str(file.relative_to(path)),"size_bytes":file.stat().st_size,"sha256":sha256_file(file)})
        payloads=[x for x in files if Path(x["path"]).suffix.lower() in {".parquet",".json",".jsonl",".csv"} and not x["path"].startswith("dummy/") and Path(x["path"]).name not in {"dataset_infos.json"}]
        status="downloaded" if payloads else "metadata_only_no_records"
        entries.append({"dataset":dataset,"source_url":spec["source_url"],"download_url":f"https://huggingface.co/datasets/{spec['repo_id']}","source_version":spec.get("revision"),"timestamp_utc":utc_now(),"path":path,"files":files,"payload_files":len(payloads),"status":"metadata_snapshot_downloaded" if not payloads else "downloaded"})
        for data_url in spec.get("data_archives",[]):
            name=data_url.rsplit("/",1)[-1]; data_target=root/name
            data_result=safe_download(data_url,data_target,force=force)
            paper_count=question_count=0
            if not tarfile.is_tarfile(data_target): raise ValueError(f"QASPER release archive is not a valid tar file: {data_target}")
            with tarfile.open(data_target,"r:gz") as archive:
                for member in archive.getmembers():
                    if member.isfile() and member.name.lower().endswith(".json"):
                        stream=archive.extractfile(member)
                        if stream is not None:
                            obj=json.loads(stream.read().decode("utf-8")); papers=list(obj.values()) if isinstance(obj,dict) else obj
                            paper_count+=len(papers)
                            question_count+=sum(len(paper.get("qas",[])) for paper in papers if isinstance(paper,dict))
            entries.append({"dataset":dataset,"source_url":spec["source_url"],"download_url":data_url,"source_version":"0.3.0","timestamp_utc":utc_now(),"paper_record_count":paper_count,"question_count":question_count,**data_result})
    elif dataset == "bioasq":
        raise RuntimeError("BioASQ is user-import only. Use --archive with the official archive you downloaded.")
    elif dataset == "peerread":
        raise RuntimeError("PeerRead acquisition is disabled pending licensing review.")
    for entry in entries:
        prior=next((x for x in previous if x.get("subset")==entry.get("subset") and x.get("dataset")==entry.get("dataset")),None)
        if entry.get("status")=="downloaded": entry["download_timestamp_utc"]=entry["timestamp_utc"]
        elif prior:
            recorded=prior.get("download_timestamp_utc") or (prior.get("timestamp_utc") if prior.get("status")=="downloaded" else None)
            if not recorded:
                for run_file in sorted(Path("reports/runs").glob("*_acquisition.json")):
                    try: run=json.loads(run_file.read_text(encoding="utf-8"))
                    except (json.JSONDecodeError,OSError): continue
                    match=next((x for x in run.get("details",[]) if x.get("dataset")==entry.get("dataset") and x.get("subset")==entry.get("subset") and x.get("status")=="downloaded"),None)
                    if match: recorded=match.get("timestamp_utc"); break
            entry["download_timestamp_utc"]=recorded
        else: entry["download_timestamp_utc"]=None
    manifest.write_text(json.dumps(entries,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return entries

def import_bioasq(archive, raw_dir="data/raw/bioasq"):
    archive=Path(archive)
    if not archive.is_file(): raise FileNotFoundError(archive)
    if archive.suffix.lower()==".zip":
        with zipfile.ZipFile(archive) as z:
            bad=z.testzip()
            if bad: raise ValueError(f"Corrupt member in archive: {bad}")
            members=[n for n in z.namelist() if n.lower().endswith((".json",".jsonl"))]
            if not members: raise ValueError("BioASQ ZIP contains no JSON or JSONL task records.")
            for name in members:
                if Path(name).is_absolute() or ".." in Path(name).parts: raise ValueError(f"Unsafe archive member path: {name}")
                raw=z.read(name)
                try:
                    if name.lower().endswith(".jsonl"):
                        for line in raw.decode("utf-8").splitlines():
                            if line.strip() and not isinstance(json.loads(line),dict): raise ValueError(f"Invalid JSONL record in {name}")
                    else:
                        value=json.loads(raw.decode("utf-8"))
                        if not isinstance(value,(dict,list)): raise ValueError(f"Unexpected JSON root in {name}")
                except (UnicodeDecodeError,json.JSONDecodeError) as exc: raise ValueError(f"Malformed BioASQ JSON member {name}: {exc}") from exc
    dest=Path(raw_dir); dest.mkdir(parents=True,exist_ok=True); target=dest/archive.name
    if target.exists(): raise FileExistsError(f"Refusing to overwrite {target}")
    target.write_bytes(archive.read_bytes())
    entry={"dataset":"bioasq","status":"imported","path":str(target),"sha256":sha256_file(target),"size_bytes":target.stat().st_size,"timestamp_utc":utc_now(),"licence":"pending_review"}
    (dest/"acquisition_manifest.json").write_text(json.dumps([entry],indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return entry
