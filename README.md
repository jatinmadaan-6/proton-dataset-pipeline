# Proton AI dataset pipeline

This repository prepares public or user-provided scientific research data as validated, traceable conversational datasets. It does not train a model, fetch model weights, give clinical advice, or treat public access as permission to train on or redistribute source material.

## Architecture

`scripts/run_pipeline.py` runs acquisition, extraction, validation, canonicalization, deduplication, splitting, optional generation, evaluation/review, conversation conversion, and export in order. `scripts/run_stage.py` runs a single stage. Dataset adapters are under `src/proton_pipeline`; the common envelope is `config/schema.json` (Proton Intermediate Schema v1). Raw sources live under `data/raw` and are never edited by the pipeline. Outputs and reports are separate. Stage manifests are written to `reports/runs`.

The canonical record retains source-specific material in `annotations`, links evidence in `evidence`, and records a raw-record reference. QASPER records are emitted per question with the containing paper and its nested annotations retained. SciFact claims retain evidence records and document relationships. PubMedQA preserves the final decision, long answer, and labels. Records without reliable document grouping use a documented fallback based on dataset and source ID; the split manifest marks those cases.

## Windows setup (PowerShell)

```powershell
cd path\to\proton-dataset-pipeline
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Python 3.10–3.14 is supported by project metadata. Python 3.11 is a conservative choice for the optional Hugging Face/Parquet stack. For QASPER repository downloads and Parquet support:

```powershell
python -m pip install -e ".[hf]"
```

Run `python scripts/validate_installation.py` to check the schema and config.

## Acquisition

PubMedQA defaults to PQA-L (`pqa_labeled`). Optional PQA-A and PQA-U can be selected explicitly:

```powershell
python scripts/run_stage.py --stage acquisition --dataset pubmedqa
python scripts/run_stage.py --stage acquisition --dataset pubmedqa --subset pqa_artificial
```

The adapter downloads configured official repository files, records URL, UTC time, byte count, and SHA-256 in an acquisition manifest, and reuses existing files. It refuses to overwrite an existing raw file, including with `--force`.

QASPER inspects the official `allenai/qasper` Hugging Face repository and downloads the v0.3 data archives identified by its official dataset builder. Its paper registry is written once to `data/extracted/qasper_papers.jsonl`; question rows retain paper references, split membership, full answer annotations, and evidence. The report distinguishes paper counts from question counts. SciFact downloads the official repository archive and the data release URL documented in that repository. Verify terms and document-level rights independently before using any source for training or redistribution.

BioASQ is an import-only adapter. Download an archive through BioASQ's authorized process, then import it locally:

```powershell
python scripts/run_stage.py --stage acquisition --archive C:\path\to\official-bioasq-archive.zip
```

The importer checks ZIP integrity and copies the archive without replacing an existing raw file. Access restrictions are not bypassed. PeerRead is not acquired: the repository notes licensing constraints for some portions, and the Hugging Face card reports an unknown license. Its status remains pending review.

## Running stages

```powershell
python scripts/run_stage.py --stage acquisition --dataset pubmedqa
python scripts/run_stage.py --stage extraction --dataset pubmedqa
python scripts/run_stage.py --stage validation --dataset pubmedqa
python scripts/run_stage.py --stage canonical --dataset pubmedqa
python scripts/run_stage.py --stage deduplication --dataset pubmedqa
python scripts/run_stage.py --stage splitting --dataset pubmedqa --seed 42
python scripts/run_stage.py --stage generation --dataset pubmedqa
python scripts/run_stage.py --stage evaluation --dataset pubmedqa
python scripts/run_stage.py --stage conversion --dataset pubmedqa
python scripts/run_stage.py --stage export --dataset pubmedqa
```

Use `--config config/pipeline.yaml`, `--dry-run`, `--resume`, `--force`, and `--seed`. PubMedQA `--subset` is repeatable and selects the requested subsets; PQA-A and PQA-U are opt-in. `--dry-run` prints the requested stage plan and makes no changes. `--resume` reuses downloaded raw files and existing extracted JSONL outputs; downstream deterministic stages are recomputed from their inputs. `--force` rebuilds generated outputs but never replaces raw source files. The orchestrator is:

```powershell
python scripts/run_pipeline.py --all --dataset pubmedqa
```

Stage failures stop the run and are recorded as machine-readable run manifests. BioASQ archive import is a separate local action. Configure `datasets` and `optional_datasets` in `config/pipeline.yaml` to control scope; optional PubMedQA subsets are not enabled by default.

## Canonical schema and migrations

The envelope requires `schema_version`, stable `sample_id`, `source`, `task`, `content`, `quality`, and `generation`. Evidence and source-specific annotations remain structured and may retain the complete original record. In v1, `source_document_id` can be null when the source has no reliable grouping identifier. Every canonical write is validated against `config/schema.json`; invalid rows are stored in `data/quarantined/schema_failures.jsonl` with validation reasons. Do not edit v1 in place for incompatible changes: publish a new schema version and an explicit migration that records input/output versions and preserves the original record.

## Quality and human review

Automated checks cover schema validity, empty input/answer flags, duplicate IDs/content, source traceability, evidence presence, and record counts. These checks do not establish scientific truth. Exact and normalized duplicate groups and configurable near-duplicate pairs are reported; near similarity uses Jaccard similarity over unique contiguous 8-word shingles and no near duplicate is silently removed. Evaluation writes `data/reviewed/review_queue.jsonl`. A reviewer can create a JSONL file with `sample_id`, `review_status` (`approved`, `rejected`, or `pending`), `reviewer`, and `reason`, then apply it:

```powershell
python scripts/apply_review.py --decisions data/reviewed/decisions.jsonl
python scripts/run_stage.py --stage conversion
python scripts/run_stage.py --stage export
```

Review decisions retain an audit trail. Conversion only accepts records whose review status is `approved` and whose quality validation passed. Synthetic records require separate human approval.

Synthetic generation is disabled by default and no API key is needed for non-generation stages. The provider boundary deliberately raises an actionable error if enabled without an implemented provider adapter; generated biomedical examples are never auto-approved.

## Conversational JSONL and Unsloth

Task-specific system prompts are in `config/task_prompts.yaml`. Export rows use `messages` with system/user/assistant roles and separate `metadata`. The stored conversation has no Qwen special tokens. The final training preparation step must apply the actual target tokenizer's chat template exactly once. Example (after installing an appropriate, already-approved Qwen/Unsloth environment and making the model available):

```python
from datasets import load_dataset
from unsloth import FastLanguageModel

model, tokenizer = FastLanguageModel.from_pretrained(
    model_name="YOUR_APPROVED_QWEN_MODEL",
    max_seq_length=4096,
    load_in_4bit=True,
)
data = load_dataset("json", data_files="data/conversational/train.jsonl", split="train")

def format_example(row):
    # Apply the Qwen tokenizer chat template once; do not template upstream too.
    return {"text": tokenizer.apply_chat_template(row["messages"], tokenize=False, add_generation_prompt=False)}

formatted = data.map(format_example)
```

This example describes the expected interface only; it does not download weights or run training. `training_manifest.json` states that training has not been executed. Export token lengths are approximate Unicode word/punctuation counts; obtain exact lengths with the selected Qwen tokenizer during training preparation.

## Reproducibility and reports

IDs are content/source-derived, JSONL output uses canonical key ordering, and dataset splits use source document groups plus a fixed seed. Reuse the same raw source bytes, config, and software versions for byte-stable canonical content and split membership. UTC processing timestamps are intentionally outside record IDs. `metadata/source_manifest.csv` and `metadata/licence_manifest.csv` start with unresolved licensing status; acquisition manifests add actual file hashes and counts when a download succeeds. Reports are calculated from data that actually exists and do not invent counts.

## Troubleshooting

- `Stage requires extracted/canonical outputs`: run the prerequisite stage first.
- QASPER Parquet parsing error: install the `hf` extra (`pyarrow` is optional).
- Download failure: check network availability and the official source URL; failed downloads do not create success records.
- Existing raw target: inspect its hash and manifest; move it yourself if you intend to acquire a new version. The pipeline does not replace it.
- Empty conversational export: records remain pending human review until explicit approvals are applied.
- Large or inaccessible sources: run datasets separately and record the failure; no dataset is treated as acquired solely because it is listed in config.

## Licensing considerations

All configured licenses are `pending_review`. Confirm dataset terms and underlying paper/document terms separately, especially for SciFact and QASPER. Do not redistribute raw source material without permission. Public availability does not establish commercial, training, or redistribution rights.
