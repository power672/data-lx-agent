"""T6 冒烟：走真实 /api/query 链路，逐行解析 SSE，输出一行 JSON

用法：uv run python scripts/smoke_query.py "问句" thread_id
可丢弃。
"""

import json
import sys

import httpx

URL = "http://127.0.0.1:8000/api/query"


def ask(query: str, thread_id: str) -> dict:
    seen = {"stage": [], "sql": None, "result": None, "error": None, "other": []}
    with httpx.Client(timeout=300) as client:
        with client.stream(
            "POST", URL, json={"query": query, "thread_id": thread_id}
        ) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload:
                    continue
                try:
                    obj = json.loads(payload)
                except json.JSONDecodeError:
                    seen["other"].append(payload)
                    continue
                if "stage" in obj:
                    seen["stage"].append(obj["stage"])
                if "sql" in obj:
                    seen["sql"] = obj["sql"]
                if "result" in obj:
                    seen["result"] = obj["result"]
                if "error" in obj:
                    seen["error"] = obj["error"]
                extra = set(obj) - {"stage", "sql", "result", "error"}
                if extra:
                    seen["other"].append({k: obj[k] for k in extra})
    return seen


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: smoke_query.py <query> <thread_id>")
        return 2
    query, thread_id = sys.argv[1], sys.argv[2]
    try:
        seen = ask(query, thread_id)
    except Exception as exc:  # 连接失败/非 2xx 原样暴露
        print(json.dumps({"query": query, "thread_id": thread_id,
                          "exception": f"{type(exc).__name__}: {exc}"},
                         ensure_ascii=False))
        return 1
    out = {"query": query, "thread_id": thread_id, **seen}
    print(json.dumps(out, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
