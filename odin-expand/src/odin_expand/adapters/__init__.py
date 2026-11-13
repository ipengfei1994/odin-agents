"""Foundation ↔ ODIN-Sim 适配层：Bundle、初始状态、拓扑、RunRequest、RunOutput。"""
from .bundle import (
    ExpandTopology,
    InitialState,
    bundle_to_initial_state,
    edges_to_index_pairs,
    manifest_from_request,
    network_spec_from_bundle,
    run_request_from_manifest,
    snapshot_from_opinions,
)
from .outputs import build_run_output, compute_network_hash, compute_traj_hash
from .sim_types import SimNotAvailableError, registry_names, sim_available, sim_version

__all__ = [
    "ExpandTopology",
    "InitialState",
    "SimNotAvailableError",
    "build_run_output",
    "bundle_to_initial_state",
    "compute_network_hash",
    "compute_traj_hash",
    "edges_to_index_pairs",
    "manifest_from_request",
    "network_spec_from_bundle",
    "registry_names",
    "run_request_from_manifest",
    "sim_available",
    "sim_version",
    "snapshot_from_opinions",
]
