"""Download real dataset files.

The local sandbox cannot reach huggingface.co (proxy CONNECT 502), but the
HF mirror ``hf-mirror.com`` IS reachable and served the full SPB-2508
data.jsonl (5,000 rows, sha256 4fcc12ec...). ``--mirror auto`` (default)
tries the mirror first and falls back to the official host.

After downloading, record the header and checksum before generating a library:
    python -m odin_persona.pipeline --probe data/raw/spb_2508_full.jsonl

Usage:
    python scripts/fetch_datasets.py --only spb
    python scripts/fetch_datasets.py --only spb --mirror official
    python scripts/fetch_datasets.py --all
"""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

OFFICIAL_HOST = "https://huggingface.co/"
MIRROR_HOST = "https://hf-mirror.com/"

TARGETS: dict[str, dict[str, str]] = {
    "spb": {
        "url": "https://huggingface.co/datasets/marcodsn/SPB-2508/resolve/main/data.jsonl",
        "dest": "data/raw/spb_2508_full.jsonl",
        "expected_sha256": "4fcc12ec71ac731aa7cf8aa7c3f95644a734432a8dff9c1fe3cfbcf7af1ecad5",
        "license": "CC BY 4.0",
        "note": "5,000 structured personas. PRIMARY source for the real library.",
    },
    "psyagent_8b": {
        "url": "https://huggingface.co/datasets/zmengal0116/PsyAgent/resolve/main/data/llama-3.1-8b-instruct/train-00000-of-00001.parquet",
        "dest": "data/raw/psyagent_8b.parquet",
        "license": "CC BY 4.0",
        "note": "38,880 records, zero empty output blocks. SECONDARY, independent agent group.",
    },
    "personahub": {
        "url": "https://huggingface.co/datasets/proj-persona/PersonaHub/resolve/main/persona.jsonl",
        "dest": "data/raw/personahub_persona.jsonl",
        "license": "CC BY-NC-SA-4.0",
        "note": "OPTIONAL, NOT included by default (D3). 21.6 MB. NC-SA propagates to derived works.",
    },
    "spc": {
        "url": "https://huggingface.co/datasets/google/Synthetic-Persona-Chat/resolve/main/data/Synthetic-Persona-Chat_train.csv",
        "dest": "data/raw/spc_train.csv",
        "license": "CC BY 4.0",
        "note": "Role-play dialogue only. NOT a persona source; validation reference only.",
    },
}

NOT_RECOMMENDED = {
    "PIPPA": "Contains real human logs and NSFW content; excluded by DATASET_AUDIT.md.",
    "divdata": "Agent run logs (result layer); excluded from Persona Schema by project boundary.",
}


def candidate_urls(spec: dict[str, str], mode: str) -> list[tuple[str, str]]:
    official = spec["url"]
    mirror = official.replace(OFFICIAL_HOST, MIRROR_HOST, 1)
    if mode == "official":
        return [("official", official)]
    if mode == "hf-mirror":
        return [("hf-mirror", mirror)]
    return [("hf-mirror", mirror), ("official", official)]


def fetch(name: str, mode: str = "auto") -> dict[str, object]:
    spec = TARGETS[name]
    dest = Path(spec["dest"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for channel, url in candidate_urls(spec, mode):
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": "odin-persona-pipeline/0.1"}
            )
            digest = hashlib.sha256()
            with urllib.request.urlopen(request, timeout=120) as response, dest.open("wb") as out:
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
                    digest.update(chunk)
            actual_sha = digest.hexdigest()
            expected = spec.get("expected_sha256")
            if expected and actual_sha != expected:
                raise ValueError(f"checksum mismatch: expected {expected}, got {actual_sha}")
            rows: int | None = None
            if dest.suffix == ".jsonl":
                with dest.open("r", encoding="utf-8") as fh:
                    rows = sum(1 for line in fh if line.strip())
            return {
                "name": name,
                "channel": channel,
                "url": url,
                "path": str(dest),
                "bytes": dest.stat().st_size,
                "sha256": actual_sha,
                "checksum_verified_against_manifest": bool(expected),
                "jsonl_rows": rows,
                "license": spec["license"],
                "note": spec["note"],
            }
        except Exception as exc:  # noqa: BLE001 - try the next channel, report all failures
            errors.append(f"{channel}: {type(exc).__name__}: {exc}")
            continue
    raise RuntimeError("; ".join(errors))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=sorted(TARGETS), action="append", default=[])
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--mirror", choices=("auto", "hf-mirror", "official"), default="auto",
                        help="Channel selection; 'auto' tries hf-mirror.com first")
    parser.add_argument("--report", default="data/raw/download_report.json")
    args = parser.parse_args()
    names = sorted(TARGETS) if args.all else (args.only or ["spb"])
    results: list[dict[str, object]] = []
    for name in names:
        try:
            result = fetch(name, args.mirror)
            results.append(result)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        except Exception as exc:  # noqa: BLE001 - report all failures, continue other targets
            results.append({"name": name, "error": f"{type(exc).__name__}: {exc}"})
            print(json.dumps(results[-1], ensure_ascii=False, indent=2))
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({"mirror_mode": args.mirror, "results": results,
                                  "excluded": NOT_RECOMMENDED},
                                 ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if all("error" not in r for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
