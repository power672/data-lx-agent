"""冒烟：走真实 /api/query 链路，逐行解析 SSE，输出一行 JSON

用法：
    uv run --env-file .env python scripts/smoke_query.py "问句" thread_id
    uv run --env-file .env python scripts/smoke_query.py "问句" thread_id --token <jwt>

token 来源优先级：--token > 环境变量 SMOKE_TOKEN。都没有则退出码 2 并给出
签发提示——M1b-3 起 /api/query 要求身份，不带 token 必然 401，
与其让调用方对着一行 401 猜，不如直接告诉他怎么签。

可丢弃。
"""

import argparse
import json
import os
import sys

import httpx

URL = "http://127.0.0.1:8000/api/query"


def ask(query: str, thread_id: str, token: str) -> dict:
    seen = {"stage": [], "sql": None, "result": None, "error": None, "other": []}
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(timeout=300) as client:
        with client.stream(
            "POST",
            URL,
            json={"query": query, "thread_id": thread_id},
            headers=headers,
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


def _resolve_token(cli_token: str | None) -> str | None:
    """--token 优先，其次环境变量 SMOKE_TOKEN。空串视同未提供。"""
    return cli_token or os.getenv("SMOKE_TOKEN") or None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="走真实 /api/query 链路的冒烟脚本")
    parser.add_argument("query", help="问句")
    parser.add_argument("thread_id", help="会话标识")
    parser.add_argument(
        "--token",
        default=None,
        help="JWT；缺省读环境变量 SMOKE_TOKEN。用 scripts/mint_token.py 签发",
    )
    args = parser.parse_args(argv)

    token = _resolve_token(args.token)
    if not token:
        print(
            "错误：缺少 token。M1b-3 起 /api/query 要求身份，不带 token 会 401。\n"
            "  先用 mint_token 签一个：\n"
            "    uv run python scripts/mint_token.py --persona hq_admin\n"
            "  然后任选一种传入：\n"
            '    --token "<签出的 token>"\n'
            "    $env:SMOKE_TOKEN=\"<签出的 token>\"   # PowerShell\n"
            "    SMOKE_TOKEN=\"<签出的 token>\"        # bash",
            file=sys.stderr,
        )
        return 2

    try:
        seen = ask(args.query, args.thread_id, token)
    except Exception as exc:  # 连接失败/非 2xx 原样暴露
        print(
            json.dumps(
                {
                    "query": args.query,
                    "thread_id": args.thread_id,
                    "exception": f"{type(exc).__name__}: {exc}",
                },
                ensure_ascii=False,
            )
        )
        return 1

    out = {"query": args.query, "thread_id": args.thread_id, **seen}
    print(json.dumps(out, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
