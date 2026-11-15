"""Self-contained protocol-contract verification for the OpenAI-compatible backend.

No API key and no external model are used. A local HTTP server implements
POST /v1/chat/completions with the exact OpenAI response shape, then the FULL
validation chain runs with ODIN_LLM_BACKEND=openai_compat against it.

EVIDENCE TYPE: PROTOCOL_CONTRACT_ONLY.
This proves request construction, bearer auth, per-agent system-prompt
injection, response parsing, Runtime state / memory / action logging and
backend swappability. It does NOT provide real-model behaviour evidence,
and it does NOT unlock any anthropomorphism conclusion.

    python scripts/verify_llm_protocol.py
    python scripts/verify_llm_protocol.py --library data/library/personas.real.jsonl
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from llm.mock import DeterministicMockLLM  # noqa: E402
from validation.run import run_validation  # noqa: E402

API_KEY = "local-contract-only"
MODEL_ID = "local-protocol-stub-v1"
ENV_KEYS = ("ODIN_LLM_BACKEND", "ODIN_LLM_BASE_URL", "ODIN_LLM_API_KEY", "ODIN_LLM_MODEL")


class Recorder:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()

    def add(self, item: dict[str, Any]) -> None:
        with self.lock:
            self.requests.append(item)


def make_handler(recorder: Recorder, generator: DeterministicMockLLM):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            return

        def do_POST(self) -> None:  # noqa: N802 - stdlib naming
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            auth = self.headers.get("Authorization", "")
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self.send_error(400, "invalid JSON")
                return

            messages = payload.get("messages") or []
            system = next((str(m.get("content", "")) for m in messages
                           if m.get("role") == "system"), "")
            recorder.add({
                "path": self.path,
                "auth_ok": auth == f"Bearer {API_KEY}",
                "model": payload.get("model"),
                "temperature": payload.get("temperature"),
                "max_tokens": payload.get("max_tokens"),
                "roles": [m.get("role") for m in messages],
                "system_sha256": hashlib.sha256(system.encode("utf-8")).hexdigest(),
                "system_chars": len(system),
            })

            content = generator.generate(messages)
            body = json.dumps({
                "id": "chatcmpl-local-contract",
                "object": "chat.completion",
                "created": 0,
                "model": payload.get("model") or MODEL_ID,
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--library", default="data/library/personas.real.jsonl")
    parser.add_argument("--out-dir", default="validation_runs/protocol")
    parser.add_argument("--agents", type=int, default=5)
    args = parser.parse_args()

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    recorder = Recorder()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(recorder, DeterministicMockLLM()))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    saved = {key: os.environ.get(key) for key in ENV_KEYS}
    os.environ.update({
        "ODIN_LLM_BACKEND": "openai_compat",
        "ODIN_LLM_BASE_URL": f"http://127.0.0.1:{port}/v1",
        "ODIN_LLM_API_KEY": API_KEY,
        "ODIN_LLM_MODEL": MODEL_ID,
    })
    try:
        result = run_validation(args.library, args.out_dir, args.agents)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    requests = recorder.requests
    system_hashes = {r["system_sha256"] for r in requests}
    checks = {
        "request_count": len(requests),
        "validation_calls": result["calls"],
        "request_count_matches_calls": len(requests) == result["calls"],
        "all_requests_hit_chat_completions": all(
            r["path"].endswith("/chat/completions") for r in requests),
        "all_bearer_headers_correct": all(r["auth_ok"] for r in requests),
        "all_requests_have_system_and_user": all(
            "system" in r["roles"] and "user" in r["roles"] for r in requests),
        "all_system_prompts_nonempty": all(r["system_chars"] > 0 for r in requests),
        "distinct_system_prompts": len(system_hashes),
        "distinct_system_prompts_match_agents": len(system_hashes) == result["agents"],
        "backend_is_openai_compat": result["runtime_checks"]["llm_backend"] == "openai_compat",
        "persona_unchanged": result["runtime_checks"]["persona_unchanged"],
        "conclusion_still_closed": result["conclusion_allowed"] is False,
    }
    boolean_checks = [v for k, v in checks.items() if isinstance(v, bool)]
    passed = all(boolean_checks)

    report = {
        "evidence_type": "PROTOCOL_CONTRACT_ONLY",
        "real_model_used": False,
        "stub_model_id": MODEL_ID,
        "endpoint": f"http://127.0.0.1:{port}/v1/chat/completions (in-process, shut down after run)",
        "library": args.library,
        "out_dir": args.out_dir,
        "checks": checks,
        "passed": passed,
        "key_metrics": result["key_metrics"],
        "limitation": (
            "A local deterministic stub served the OpenAI Chat Completions protocol. "
            "The generated text is identical in kind to the mock backend, so this run "
            "verifies the ADAPTER AND RUNTIME CONTRACT only. No real LLM was called; "
            "no behavioural, personality-validity or anthropomorphism claim is supported. "
            "evaluation.json in this directory labels the backend 'openai_compat' by enum; "
            "the actual endpoint was this local stub."
        ),
        "to_run_with_a_real_model": (
            "Set ODIN_LLM_BACKEND=openai_compat, ODIN_LLM_BASE_URL, ODIN_LLM_API_KEY, "
            "ODIN_LLM_MODEL, then run: python -m validation.run --library "
            "data/library/personas.real.jsonl --out-dir validation_runs/real_model"
        ),
    }
    (out / "protocol_verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out / "protocol_requests.jsonl").open("w", encoding="utf-8") as fh:
        for row in requests:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps({"evidence_type": report["evidence_type"],
                      "real_model_used": False,
                      "passed": passed,
                      "checks": checks}, ensure_ascii=False, indent=2))
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
