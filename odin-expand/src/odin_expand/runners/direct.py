"""不经由 Sim 实验层的直接运行适配器：供 CLI、冒烟测试与程序化调用。

产物写入**调用方指定的目录**（研究工作区），不会写进 Expand / Foundation 源码仓库。
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from odin_foundation.contracts import CanonicalBundle
from odin_foundation.io import write_json, write_jsonl
from odin_foundation.provenance import AuditTrail, action_summary
from odin_foundation.schemas import RunManifest
from odin_foundation.utilities.hashing import sha256_file

from ..adapters.sim_types import make_run_request
from ..domain_metrics import final_polarization
from ..dynamics.config import ExpandConfig
from ..dynamics.model import ExpandDynamics

__all__ = ["DirectResult", "run_direct", "smoke_check", "write_artifacts"]


@dataclass
class DirectResult:
    request: Any
    output: Any
    model: ExpandDynamics
    config: ExpandConfig
    bundle: CanonicalBundle
    manifest: RunManifest
    artifacts: dict[str, str] | None = None


def run_direct(
    request: Any,
    *,
    base_config: ExpandConfig | None = None,
    components: Mapping[str, str] | None = None,
) -> DirectResult:
    model = ExpandDynamics(base_config=base_config, components=components)
    output = model.run(request)
    bundle = model.last_bundle
    config = model.last_config
    if bundle is None or config is None or bundle.manifest is None:
        raise RuntimeError("ExpandDynamics.run() 未记录 Bundle/Config，无法生成运行产物")
    return DirectResult(
        request=request,
        output=output,
        model=model,
        config=config,
        bundle=bundle,
        manifest=bundle.manifest,
    )


def write_artifacts(
    result: DirectResult,
    out_dir: str | Path,
    *,
    full_bundle: bool = False,
) -> dict[str, str]:
    """落盘：bundle.json / run_manifest.json / summary.json / audit.jsonl / files.json。"""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    output = result.output
    meta = dict(output.meta)
    audit = AuditTrail.from_dict(meta.get("audit", {"trail_id": result.manifest.run_id,
                                                   "events": []}))
    if full_bundle:
        from odin_foundation.io import write_bundle

        write_bundle(result.bundle, root / "bundle_files")

    summary = {
        "run_id": result.manifest.run_id,
        "config_id": meta.get("config_id", ""),
        "traj_hash": output.traj_hash,
        "network_hash": output.network_hash,
        "config_hash": meta.get("config_hash", ""),
        "seed": int(result.request.seed),
        "model_name": output.model_name,
        "params": dict(output.params),
        "cost": dict(output.cost),
        "series_final_ord": {k: float(v[-1]) for k, v in output.series_ord.items()},
        "series_final_all": {k: float(v[-1]) for k, v in output.series_all.items()},
        "capability_notes": meta.get("capability_notes", []),
        "versions": {
            "odin_expand": meta.get("expand_version"),
            "odin_foundation": meta.get("foundation_version"),
            "odin_sim": meta.get("odin_sim_version"),
            "plugin": meta.get("plugin_version"),
        },
        "schema_version": meta.get("schema_version"),
        "audit_verified": audit.verify(),
        "action_summary": action_summary(audit.events),
    }
    paths = {
        "bundle": write_json(root / "bundle.json", result.bundle),
        "run_manifest": write_json(root / "run_manifest.json", result.manifest),
        "summary": write_json(root / "summary.json", summary),
        "audit": write_jsonl(root / "audit.jsonl",
                             [event.to_dict() for event in audit.events]),
    }
    listing = {
        "format": "odin_expand.run_artifacts.v1",
        "run_id": result.manifest.run_id,
        "files": {
            key: {"file": Path(path).name, "sha256": sha256_file(path)}
            for key, path in paths.items()
        },
    }
    write_json(root / "files.json", listing)
    result.artifacts = {key: str(path) for key, path in paths.items()}
    result.artifacts["files"] = str(root / "files.json")
    return result.artifacts


def smoke_check(
    *,
    seed: int = 7,
    overrides: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """最小端到端自检：可复现性、配对同初始状态、治理剂量响应、Bundle 校验。

    使用小配置以保证在秒级完成；不改变任何注册表状态。
    """
    settings = {"n_agents": 24, "n_steps": 12, "n_dims": 3}
    settings.update(dict(overrides or {}))
    param_overrides = {f"expand.{k}": v for k, v in settings.items()}
    control = make_run_request(
        mode="governed", seed=seed, beta_gov=0.0, tau=0,
        scenario="polarized", param_overrides=param_overrides,
    )
    repeat = replace(control)
    different_seed = replace(control, seed=seed + 1)
    treated = replace(control, beta_gov=0.8, tau=3)

    result_control = run_direct(control)
    result_repeat = run_direct(repeat)
    result_other_seed = run_direct(different_seed)
    result_treated = run_direct(treated)

    import numpy as np

    same_initial = bool(np.array_equal(
        result_control.output.traj[0], result_treated.output.traj[0]
    ))
    pol_control = final_polarization(
        [[float(v) for v in vec] for vec in result_control.output.traj[-1]]
    )
    pol_treated = final_polarization(
        [[float(v) for v in vec] for vec in result_treated.output.traj[-1]]
    )
    checks = {
        "deterministic_same_seed": result_control.output.traj_hash == result_repeat.output.traj_hash,
        "different_seed_changes_hash": (
            result_control.output.traj_hash != result_other_seed.output.traj_hash
        ),
        "paired_same_initial_state": same_initial,
        "governance_reduces_polarization": bool(pol_treated < pol_control),
        "bundle_valid": bool(result_control.bundle.validate().ok),
        "audit_chain_valid": bool(
            AuditTrail.from_dict(result_control.output.meta["audit"]).verify()
        ),
        "series_length_ok": all(
            len(arr) == settings["n_steps"]
            for arr in (*result_control.output.series_ord.values(),
                        *result_control.output.series_all.values())
        ),
    }
    return {
        "ok": all(checks.values()),
        "checks": checks,
        "seed": seed,
        "config": settings,
        "traj_hash_control": result_control.output.traj_hash,
        "traj_hash_treated": result_treated.output.traj_hash,
        "polarization_control": float(pol_control),
        "polarization_treated": float(pol_treated),
        "run_id": result_control.manifest.run_id,
    }
