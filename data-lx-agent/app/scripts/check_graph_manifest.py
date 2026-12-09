"""graph-manifest 一致性校验（约束 D）

读 `app/agent/graph-manifest.yaml` 的节点名集合，
与 `app/agent/graph.py` 中 add_node("<name>", ...) 的实参集合比对。
数量或名称不一致 → 退出码 1。

用法：
    uv run python -m app.scripts.check_graph_manifest
"""

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "app" / "agent" / "graph-manifest.yaml"
GRAPH_PY = ROOT / "app" / "agent" / "graph.py"

ADD_NODE_PATTERN = re.compile(r"""add_node\(\s*["']([^"']+)["']""")


def _fmt(names: list[str]) -> str:
    return "[" + ", ".join(names) + "]"


def main() -> int:
    manifest_nodes = [n["name"] for n in yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))["nodes"]]
    source = GRAPH_PY.read_text(encoding="utf-8")
    add_node_names = ADD_NODE_PATTERN.findall(source)

    manifest_set = set(manifest_nodes)
    add_node_set = set(add_node_names)
    missing = sorted(manifest_set - add_node_set)
    extra = sorted(add_node_set - manifest_set)

    print(
        f"manifest {len(manifest_nodes)} / add_node {len(add_node_names)} "
        f"/ 缺失: {_fmt(missing)} / 多余: {_fmt(extra)}"
    )

    ok = not missing and not extra and len(manifest_nodes) == len(add_node_names)
    if not ok:
        print("[check] 结果：FAIL（manifest 与 add_node 不一致）")
        return 1
    print("[check] 结果：PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
