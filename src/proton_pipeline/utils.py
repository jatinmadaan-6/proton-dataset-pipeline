import hashlib, json, os, re, shutil, tempfile, urllib.request
from pathlib import Path
from datetime import datetime, timezone

def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""): h.update(chunk)
    return h.hexdigest()

def stable_id(prefix, value, length=20):
    return f"{prefix}_{hashlib.sha256(canonical_json(value).encode('utf-8')).hexdigest()[:length]}"

def text_fingerprint(text):
    return re.sub(r"\s+", " ", text.casefold()).strip()

def utc_now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")

def atomic_jsonl(path, rows):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows: f.write(canonical_json(row) + "\n")
    os.replace(tmp, path)

def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if line.strip():
                try: yield json.loads(line)
                except json.JSONDecodeError as exc: raise ValueError(f"{path}:{line_no}: invalid JSON: {exc}")

def safe_download(url, target, force=False):
    target = Path(target); target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and not force: return {"status": "reused", "path": str(target), "sha256": sha256_file(target), "size_bytes": target.stat().st_size}
    if target.exists(): raise FileExistsError(f"Refusing to overwrite existing raw file: {target}")
    tmp = target.with_name(target.name + ".partial")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ProtonDatasetPipeline/0.1"})
        with urllib.request.urlopen(req, timeout=90) as response, tmp.open("wb") as out: shutil.copyfileobj(response, out)
        os.replace(tmp, target)
    except Exception:
        if tmp.exists(): tmp.unlink()
        raise
    return {"status": "downloaded", "path": str(target), "sha256": sha256_file(target), "size_bytes": target.stat().st_size}
