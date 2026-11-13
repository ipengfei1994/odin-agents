"""运行适配器：直接运行、产物落盘与 CLI。"""
from .direct import DirectResult, run_direct, smoke_check, write_artifacts

__all__ = ["DirectResult", "run_direct", "smoke_check", "write_artifacts"]
