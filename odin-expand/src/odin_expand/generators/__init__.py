"""虚拟 Agent / 议题 / 网络 / 内容生成器。"""
from .network import assign_blocks, build_block_edges, edges_to_adjacency
from .scenario import ISSUE_ID, ROLE_IDS, SPACE_ID, generate_bundle

__all__ = [
    "ISSUE_ID",
    "ROLE_IDS",
    "SPACE_ID",
    "assign_blocks",
    "build_block_edges",
    "edges_to_adjacency",
    "generate_bundle",
]
