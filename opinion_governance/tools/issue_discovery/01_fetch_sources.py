#!/usr/bin/env python3
"""
ODIN 议题自动发现流水线 / Step 01: 数据源真实下载与校验

职责:
  1. 对已在数据清单中登记的数据源执行真实 HTTP 下载
  2. 记录每个文件的 URL / HTTP 状态 / 字节数 / SHA-256 / 行数 / 字段
  3. 生成 data/raw/source_manifest.json 与 logs/fetch_log.jsonl
  4. 失败项显式记录失败原因, 绝不伪造成已下载

约束:
  - 只下载可匿名公开访问、且许可信息可核验的文件
  - 不绕过登录/访问控制/反爬机制
  - 所有统计来自实际落盘文件
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "issue_discovery"
INTERIM = ROOT / "data" / "intermediate" / "issue_discovery"
LOGS = ROOT / "data" / "logs" / "issue_discovery"
for d in (RAW, INTERIM, LOGS):
    d.mkdir(parents=True, exist_ok=True)

HF = "https://hf-mirror.com/datasets/{ds}/resolve/main/{path}"
GH_API_RAW = "https://api.github.com/repos/emilyallaway/zero-shot-stance/contents/data/VAST/{path}"

PIPELINE_VERSION = "2.0.0"

# 数据源清单: 许可信息来自各数据集页面 cardData / 仓库文件, 由 00 阶段实测核验
SOURCES = [
    {
        "dataset_id": "VAST",
        "name": "VAST (Varied Stance Topics)",
        "priority": 1,
        "homepage": "https://github.com/emilyallaway/zero-shot-stance/tree/master/data/VAST",
        "paper": "Allaway & McKeown, 2020, Zero-Shot Stance Detection: A Dataset and Model using Generalized Topic Representations (ACL 2020)",
        "license": "unspecified",
        "license_status": "upstream_only",
        "license_note": ("官方仓库无 LICENSE 文件 (GitHub API license=null); tasksource/vast/provenance.json "
                         "明确写 license='unspecified'. 上游语料 Habernal et al. 2018 (ARC / NYT Room for Debate) "
                         "为 Apache-2.0. 属许可条件项, 需研究者签署确认, 不计入严格许可口径."),
        "files": [
            {"path": "vast_train.csv", "url": GH_API_RAW.format(path="vast_train.csv"), "local": "vast_train.csv"},
            {"path": "vast_dev.csv", "url": GH_API_RAW.format(path="vast_dev.csv"), "local": "vast_dev.csv"},
            {"path": "vast_test.csv", "url": GH_API_RAW.format(path="vast_test.csv"), "local": "vast_test.csv"},
        ],
        "expected_sha256": {
            "vast_train.csv": "b2f0d69a73231b8ef22f10e4df7d759cf228505ce5252506068da6aa7fe42109",
            "vast_dev.csv": "ea6f4c4aa7d35c1f961a7e041099b7e8a7420cdb1199b96b8f4f1d0e7d01d02c",
            "vast_test.csv": "32931d3390c5bf71fcfbb98e517ae38a11388d4258afbb5b0d612a6211335cec",
        },
    },
    {
        "dataset_id": "VAST_TASKSOURCE",
        "name": "tasksource/vast (parquet repackage)",
        "priority": 1,
        "homepage": "https://hf-mirror.com/datasets/tasksource/vast",
        "paper": "Allaway & McKeown 2020; repackaged by tasksource (sileod)",
        "license": "other (provenance: unspecified)",
        "license_status": "upstream_only",
        "license_note": "README: 'Dataset license is unspecified; no code license is applied to the comments.'",
        "files": [
            {"path": "data/train-00000-of-00001.parquet", "url": HF.format(ds="tasksource/vast", path="data/train-00000-of-00001.parquet"), "local": "hf_vast_data_train-00000-of-00001.parquet"},
            {"path": "data/validation-00000-of-00001.parquet", "url": HF.format(ds="tasksource/vast", path="data/validation-00000-of-00001.parquet"), "local": "hf_vast_data_validation-00000-of-00001.parquet"},
            {"path": "data/test-00000-of-00001.parquet", "url": HF.format(ds="tasksource/vast", path="data/test-00000-of-00001.parquet"), "local": "hf_vast_data_test-00000-of-00001.parquet"},
            {"path": "provenance.json", "url": HF.format(ds="tasksource/vast", path="provenance.json"), "local": "hf_vast_provenance.json"},
            {"path": "README.md", "url": HF.format(ds="tasksource/vast", path="README.md"), "local": "hf_vast_README.md"},
        ],
        "expected_sha256": {},
    },
    {
        "dataset_id": "IBM_CLAIM_STANCE",
        "name": "IBM Debater - Claim Stance Dataset",
        "priority": 1,
        "homepage": "https://hf-mirror.com/datasets/ibm-research/claim_stance",
        "paper": "Bar-Haim et al., 2017, Improving Claim Stance Classification with Lexical Knowledge Expansion and Context Utilization",
        "license": "cc-by-3.0",
        "license_status": "verified",
        "license_note": "HF dataset cardData.license = cc-by-3.0",
        "files": [
            {"path": "train.csv", "url": HF.format(ds="ibm-research/claim_stance", path="train.csv"), "local": "ibm_claim_train.csv"},
            {"path": "test.csv", "url": HF.format(ds="ibm-research/claim_stance", path="test.csv"), "local": "ibm_claim_test.csv"},
            {"path": "train_topic.csv", "url": HF.format(ds="ibm-research/claim_stance", path="train_topic.csv"), "local": "ibm_claim_train_topic.csv"},
            {"path": "test_topic.csv", "url": HF.format(ds="ibm-research/claim_stance", path="test_topic.csv"), "local": "ibm_claim_test_topic.csv"},
            {"path": "dev_topic.csv", "url": HF.format(ds="ibm-research/claim_stance", path="dev_topic.csv"), "local": "ibm_claim_dev_topic.csv"},
            {"path": "README.md", "url": HF.format(ds="ibm-research/claim_stance", path="README.md"), "local": "ibm_claim_README.md"},
        ],
        "expected_sha256": {},
    },
    {
        "dataset_id": "SEMEVAL2016T6",
        "name": "SemEval-2016 Task 6 (Stance Detection, republished)",
        "priority": 1,
        "homepage": "https://hf-mirror.com/datasets/krishnagarg09/SemEval2016Task6",
        "paper": "Mohammad et al., 2016, SemEval-2016 Task 6: Detecting Stance in Tweets",
        "license": "mit",
        "license_status": "verified",
        "license_note": "HF dataset cardData.license = mit (republisher license; original corpus terms still apply)",
        "files": [
            {"path": "train.csv", "url": HF.format(ds="krishnagarg09/SemEval2016Task6", path="train.csv"), "local": "semeval_train.csv"},
            {"path": "val.csv", "url": HF.format(ds="krishnagarg09/SemEval2016Task6", path="val.csv"), "local": "semeval_val.csv"},
            {"path": "test.csv", "url": HF.format(ds="krishnagarg09/SemEval2016Task6", path="test.csv"), "local": "semeval_test.csv"},
            {"path": "README.md", "url": HF.format(ds="krishnagarg09/SemEval2016Task6", path="README.md"), "local": "semeval_README.md"},
        ],
        "expected_sha256": {},
    },
    {
        "dataset_id": "XSTANCE",
        "name": "x-stance (multilingual Swiss political stance)",
        "priority": 1,
        "homepage": "https://hf-mirror.com/datasets/strombergnlp/x-stance",
        "paper": "Vamvas & Sennrich, 2020, X-Stance: A Multilingual Multi-Target Dataset for Stance Detection",
        "license": "mit",
        "license_status": "verified",
        "license_note": "HF dataset cardData.license = mit",
        "files": [
            {"path": "x-stance-train-de.csv", "url": HF.format(ds="strombergnlp/x-stance", path="x-stance-train-de.csv"), "local": "xstance_train_de.csv"},
            {"path": "x-stance-valid-de.csv", "url": HF.format(ds="strombergnlp/x-stance", path="x-stance-valid-de.csv"), "local": "xstance_valid_de.csv"},
            {"path": "x-stance-test-de.csv", "url": HF.format(ds="strombergnlp/x-stance", path="x-stance-test-de.csv"), "local": "xstance_test_de.csv"},
            {"path": "x-stance-train-fr.csv", "url": HF.format(ds="strombergnlp/x-stance", path="x-stance-train-fr.csv"), "local": "xstance_train_fr.csv"},
            {"path": "dataset_infos.json", "url": HF.format(ds="strombergnlp/x-stance", path="dataset_infos.json"), "local": "xstance_dataset_infos.json"},
            {"path": "README.md", "url": HF.format(ds="strombergnlp/x-stance", path="README.md"), "local": "xstance_README.md"},
        ],
        "expected_sha256": {},
    },
    {
        "dataset_id": "CREATEDEBATE",
        "name": "CreateDebate Arguments",
        "priority": 2,
        "homepage": "https://hf-mirror.com/datasets/azza1625/createdebate-arguments",
        "paper": "CreateDebate corpus as used in argument mining literature (see dataset card)",
        "license": "cc-by-4.0",
        "license_status": "verified",
        "license_note": "HF dataset cardData.license = cc-by-4.0",
        "files": [
            {"path": "data/train-00000-of-00001.parquet", "url": HF.format(ds="azza1625/createdebate-arguments", path="data/train-00000-of-00001.parquet"), "local": "createdebate_train.parquet"},
            {"path": "README.md", "url": HF.format(ds="azza1625/createdebate-arguments", path="README.md"), "local": "createdebate_README.md"},
        ],
        "expected_sha256": {},
    },
    {
        "dataset_id": "DEBATESUM",
        "name": "DebateSum (debate motions + arguments)",
        "priority": 2,
        "homepage": "https://hf-mirror.com/datasets/Hellisotherpeople/DebateSum",
        "paper": "Roush et al., DebateSum (see dataset card)",
        "license": "mit",
        "license_status": "verified",
        "license_note": "HF dataset cardData.license = mit",
        "files": [
            {"path": "DebateSumV3.csv", "url": HF.format(ds="Hellisotherpeople/DebateSum", path="DebateSumV3.csv"), "local": "debatesum_v3.csv"},
            {"path": "README.md", "url": HF.format(ds="Hellisotherpeople/DebateSum", path="README.md"), "local": "debatesum_README.md"},
        ],
        "expected_sha256": {},
    },
    {
        "dataset_id": "PERSPECTRUM",
        "name": "Perspectrum (claims + perspectives, republished)",
        "priority": 2,
        "homepage": "https://hf-mirror.com/datasets/Lots-of-LoRAs/task738_perspectrum_classification",
        "paper": "Chen et al., 2019, Seeing Things from a Different Angle: Discovering Diverse Perspectives about Claims (NAACL 2019)",
        "license": "apache-2.0",
        "license_status": "verified",
        "license_note": "HF dataset cardData.license = apache-2.0",
        "files": [
            {"path": "data/train-00000-of-00001.parquet", "url": HF.format(ds="Lots-of-LoRAs/task738_perspectrum_classification", path="data/train-00000-of-00001.parquet"), "local": "perspectrum_train.parquet"},
            {"path": "data/valid-00000-of-00001.parquet", "url": HF.format(ds="Lots-of-LoRAs/task738_perspectrum_classification", path="data/valid-00000-of-00001.parquet"), "local": "perspectrum_valid.parquet"},
            {"path": "README.md", "url": HF.format(ds="Lots-of-LoRAs/task738_perspectrum_classification", path="README.md"), "local": "perspectrum_README.md"},
        ],
        "expected_sha256": {},
    },
    {
        "dataset_id": "IBM_ARGKP",
        "name": "IBM Debater - Argument Keypoint Analysis (ArgKP)",
        "priority": 1,
        "homepage": "https://hf-mirror.com/datasets/NLP-Debater-Project/IBM-Debater-ArgKP",
        "paper": "Bar-Haim et al., 2020, From Arguments to Key Points: Towards Automatic Argument Summarization (ACL 2020)",
        "license": "mit",
        "license_status": "verified",
        "license_note": "HF dataset cardData.license = mit",
        "files": [
            {"path": "ArgKP_combined.csv", "url": HF.format(ds="NLP-Debater-Project/IBM-Debater-ArgKP", path="ArgKP_combined.csv"), "local": "argkp_combined.csv"},
            {"path": "ArgKP_stance_balanced.csv", "url": HF.format(ds="NLP-Debater-Project/IBM-Debater-ArgKP", path="ArgKP_stance_balanced.csv"), "local": "argkp_stance_balanced.csv"},
            {"path": "readme.txt", "url": HF.format(ds="NLP-Debater-Project/IBM-Debater-ArgKP", path="readme.txt"), "local": "argkp_readme.txt"},
            {"path": "README.md", "url": HF.format(ds="NLP-Debater-Project/IBM-Debater-ArgKP", path="README.md"), "local": "argkp_README.md"},
        ],
        "expected_sha256": {},
    },
    {
        "dataset_id": "UTDS_MOTIONS",
        "name": "English Debate Motions",
        "priority": 2,
        "homepage": "https://hf-mirror.com/datasets/kokhayas/english-debate-motions-utds",
        "paper": "dataset card only; no publication cited",
        "license": "unspecified",
        "license_status": "unverified",
        "license_note": "HF dataset has no license tag and no cardData.license -> 按硬性准入 6 排除",
        "files": [
            {"path": "data/train.csv", "url": HF.format(ds="kokhayas/english-debate-motions-utds", path="data/train.csv"), "local": "utds_train.csv"},
            {"path": "README.md", "url": HF.format(ds="kokhayas/english-debate-motions-utds", path="README.md"), "local": "utds_README.md"},
        ],
        "expected_sha256": {},
    },
    {
        "dataset_id": "XSTANCE_ZURICH",
        "name": "ZurichNLP/x_stance (loader only)",
        "priority": 1,
        "homepage": "https://hf-mirror.com/datasets/ZurichNLP/x_stance",
        "paper": "Vamvas & Sennrich 2020",
        "license": "cc-by-nc-4.0",
        "license_status": "verified",
        "license_note": "仓库仅含加载脚本 x_stance.py, 实际语料需外部下载; 本流水线不据此生成议题",
        "files": [
            {"path": "README.md", "url": HF.format(ds="ZurichNLP/x_stance", path="README.md"), "local": "xstance_zurich_README.md"},
        ],
        "expected_sha256": {},
    },
]

MAX_BYTES = 400 * 1024 * 1024
# 单文件采集上限: 超过则显式跳过并记录真实 Content-Length, 不做部分下载冒充完整数据
HEAD_MAX_BYTES = 100 * 1024 * 1024
# 00 阶段 HEAD 实测的超大文件(真实 Content-Length), 不再发起请求, 直接登记为未采集
KNOWN_TOO_LARGE = {
    "debatesum_v3.csv": 1245478374,  # DebateSumV3.csv, 实测 1,245,478,374 bytes
}


def sha256_of(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_file(p: Path) -> dict:
    """读取落盘文件的真实行数与字段(不做任何推断)."""
    out = {"rows": None, "columns": [], "format": p.suffix.lower()}
    try:
        if p.suffix.lower() in (".csv", ".tsv"):
            with p.open("r", encoding="utf-8", errors="replace", newline="") as f:
                r = csv.reader(f, delimiter="\t" if p.suffix.lower() == ".tsv" else ",")
                header = next(r, [])
                out["columns"] = header
                out["rows"] = sum(1 for _ in r)
        elif p.suffix.lower() == ".parquet":
            import pandas as pd
            d = pd.read_parquet(p)
            out["columns"] = [str(c) for c in d.columns]
            out["rows"] = int(len(d))
        elif p.suffix.lower() in (".json", ".jsonl", ".md", ".txt"):
            with p.open("r", encoding="utf-8", errors="replace") as f:
                out["rows"] = sum(1 for _ in f)
    except Exception as e:
        out["probe_error"] = f"{type(e).__name__}: {e}"
    return out


def download(url: str, dest: Path, expected: str | None = None) -> dict:
    rec = {"url": url, "local": dest.name}
    if dest.name in KNOWN_TOO_LARGE:
        rec.update({"status": "skipped_size_limit", "http_status": None,
                    "content_length": KNOWN_TOO_LARGE[dest.name],
                    "error": f"实测 Content-Length={KNOWN_TOO_LARGE[dest.name]} bytes, "
                             f"超过 HEAD_MAX_BYTES={HEAD_MAX_BYTES}; 未采集, 不做部分下载"})
        return rec
    if dest.exists() and dest.stat().st_size > 0:
        digest = sha256_of(dest)
        if expected is None or digest == expected:
            rec.update({"status": "reused_verified", "http_status": None, "bytes": dest.stat().st_size,
                        "sha256": digest})
            return rec
    try:
        headers = {"Accept": "application/vnd.github.raw+json"} if "api.github.com" in url else {}
        # 先做 HEAD 取得真实 Content-Length; 超限文件显式跳过
        try:
            hr = requests.head(url, allow_redirects=True, timeout=(30, 60), headers=headers)
            clen = hr.headers.get("Content-Length")
            if clen and int(clen) > HEAD_MAX_BYTES:
                rec.update({"status": "skipped_size_limit", "http_status": hr.status_code,
                            "content_length": int(clen),
                            "error": f"file is {int(clen)} bytes, exceeds HEAD_MAX_BYTES={HEAD_MAX_BYTES}; not collected"})
                return rec
        except Exception as he:
            rec["head_warning"] = f"{type(he).__name__}: {he}"
        with requests.get(url, stream=True, timeout=(30, 180), headers=headers) as r:
            rec["http_status"] = r.status_code
            if r.status_code != 200:
                rec.update({"status": "failed", "error": f"HTTP {r.status_code}"})
                return rec
            tmp = dest.with_suffix(dest.suffix + ".part")
            total = 0
            with tmp.open("wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    if chunk:
                        f.write(chunk)
                        total += len(chunk)
                        if total > MAX_BYTES:
                            raise ValueError(f"file exceeds MAX_BYTES={MAX_BYTES}")
            tmp.replace(dest)
        digest = sha256_of(dest)
        rec.update({"status": "downloaded", "bytes": total, "sha256": digest})
        if expected and digest != expected:
            rec["hash_match"] = False
            rec["status"] = "hash_mismatch"
        elif expected:
            rec["hash_match"] = True
    except Exception as e:
        rec.update({"status": "failed", "error": f"{type(e).__name__}: {e}"})
    return rec


def run_one(src: dict, f: dict) -> dict:
    dest = RAW / f["local"]
    expected = src.get("expected_sha256", {}).get(f["local"])
    rec = download(f["url"], dest, expected)
    # 网络抖动导致的超时, 重试一次(幂等 GET)
    if rec["status"] == "failed" and "timeout" in str(rec.get("error", "")).lower():
        rec = download(f["url"], dest, expected)
    rec["path_in_dataset"] = f["path"]
    if rec["status"] in ("downloaded", "reused_verified", "hash_mismatch") and dest.exists():
        rec.update(probe_file(dest))
    return rec


def main() -> int:
    # 清理上次中断留下的 .part 临时文件(仅删除本流水线自己创建的临时文件)
    for p in RAW.glob("*.part"):
        p.unlink()
    ts = datetime.now(timezone.utc).isoformat()
    log_lines = []
    manifest = {
        "pipeline_version": PIPELINE_VERSION,
        "generated_at_utc": ts,
        "note": "所有 entries 均为实际 HTTP 下载并落盘校验; status=failed/skipped_size_limit 表示未取得完整数据",
        "sources": [],
    }
    entries = []
    for src in SOURCES:
        entry = {k: src[k] for k in ("dataset_id", "name", "priority", "homepage", "paper",
                                     "license", "license_status", "license_note")}
        entry["files"] = [None] * len(src["files"])
        entries.append((src, entry))

    jobs = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for si, (src, entry) in enumerate(entries):
            for fi, f in enumerate(src["files"]):
                jobs.append((si, fi, f, pool.submit(run_one, src, f)))
        for si, fi, f, fut in jobs:
            try:
                rec = fut.result()
            except Exception as e:
                rec = {"url": f["url"], "local": f["local"], "status": "failed",
                       "error": f"{type(e).__name__}: {e}"}
            entries[si][1]["files"][fi] = rec
            log_lines.append({"ts": ts, "dataset_id": entries[si][0]["dataset_id"], **rec})
            print(f"[{entries[si][0]['dataset_id']:<20}] {f['local']:<46} {rec['status']:<20} "
                  f"bytes={rec.get('bytes','-')} rows={rec.get('rows','-')}", flush=True)

    for src, entry in entries:
        entry["files_ok"] = sum(1 for x in entry["files"] if x["status"] in ("downloaded", "reused_verified"))
        entry["status"] = "success" if entry["files_ok"] > 0 else "failed"
        manifest["sources"].append(entry)

    (RAW / "source_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    with (LOGS / "fetch_log.jsonl").open("w", encoding="utf-8") as f:
        for line in log_lines:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")

    ok = sum(1 for s in manifest["sources"] if s["status"] == "success")
    print(f"\n数据源成功 {ok}/{len(SOURCES)}; 文件成功 {sum(s['files_ok'] for s in manifest['sources'])}")
    print("manifest ->", RAW / "source_manifest.json")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
