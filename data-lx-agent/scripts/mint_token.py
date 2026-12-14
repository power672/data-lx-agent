#!/usr/bin/env python
"""开发用 JWT 签发脚本（M1b-1，tasks 6.1）

两种用法：
    uv run python scripts/mint_token.py --persona region_east
    uv run python scripts/mint_token.py --role hq --org /HQ/

不连库、不写文件：只读 eval/principals.yaml（persona 模式）与本地配置，
把 token 打到 stdout。默认有效期 24 小时。
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# 让脚本能 import app.*（sys.path[0] 是 scripts/，需上溯到项目根）
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import jwt
import yaml

from app.conf.app_config import app_config

PRINCIPALS_PATH = Path(__file__).resolve().parents[1] / "eval" / "principals.yaml"

# 缺省可见级别（最小权限）；通配 "*" 已在 M1b-2 移除
PUBLIC_LEVEL = "public"


def _load_persona(name: str) -> dict:
    """从 eval/principals.yaml 读一个 persona 的完整字段。"""
    if not PRINCIPALS_PATH.is_file():
        raise SystemExit(f"找不到 {PRINCIPALS_PATH}，无法使用 --persona 模式")
    with open(PRINCIPALS_PATH, encoding="utf-8") as f:
        principals = yaml.safe_load(f) or {}
    spec = principals.get(name)
    if spec is None:
        available = ", ".join(sorted(principals)) or "（空）"
        raise SystemExit(f"persona 不存在：{name}；可选：{available}")
    return spec


def _parse_orgs(raw: str) -> list[str]:
    """--org 支持逗号分隔，也支持重复传（argparse action=append 后逐项展开）。"""
    return [p.strip() for p in raw.split(",") if p.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="签发开发用 JWT")
    parser.add_argument("--persona", help="从 eval/principals.yaml 取身份，如 region_east")
    parser.add_argument(
        "--role",
        help="手动模式：角色名，取值 hq / region / area / supervisor / store / franchisee",
    )
    parser.add_argument(
        "--org",
        action="append",
        default=[],
        help="手动模式：组织路径，可逗号分隔或重复传，如 /HQ/ 或 /HQ/R01/,/HQ/R02/",
    )
    parser.add_argument("--user", help="手动模式：user_id，缺省 dev-<role>")
    parser.add_argument(
        "--cols",
        help="手动模式：允许的敏感级别，逗号分隔，如 public,cost；缺省 public",
    )
    parser.add_argument("--hours", type=int, default=24, help="有效期小时数，默认 24")
    args = parser.parse_args(argv)

    if args.persona and (args.role or args.org):
        raise SystemExit("--persona 与 --role/--org 不能同时使用")
    if not args.persona and not args.role:
        raise SystemExit("必须指定 --persona，或 --role 搭配 --org")

    if args.persona:
        spec = _load_persona(args.persona)
        user_id = spec["user_id"]
        role = spec["role"]
        org_paths = list(spec["org_paths"])
        # 缺省只给 public（最小权限）。不得回落到 ["*"]：通配已在 M1b-2 移除。
        cols = list(spec.get("visible_cols") or [PUBLIC_LEVEL])
    else:
        org_paths = [p for raw in args.org for p in _parse_orgs(raw)]
        if not org_paths:
            raise SystemExit("手动模式必须至少给一个 --org")
        user_id = args.user or f"dev-{args.role}"
        role = args.role
        # 手动模式：--cols 缺省 public，需要看成本时显式传 --cols public,cost
        cols = _parse_orgs(args.cols) if args.cols else [PUBLIC_LEVEL]

    secret = app_config.auth.jwt_secret
    if not secret:
        raise SystemExit("服务端未配置 JWT 密钥（app_config.auth.jwt_secret）")

    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "role": role,
        "org_path": org_paths if len(org_paths) > 1 else org_paths[0],
        "cols": cols if len(cols) > 1 else cols[0],
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=args.hours)).timestamp()),
    }
    token = jwt.encode(payload, secret, algorithm="HS256")

    print(f"TOKEN={token}")
    print()
    print("# 直接可用：")
    print("curl -N -X POST http://localhost:8000/api/query \\")
    print('  -H "Content-Type: application/json" \\')
    print(f'  -H "Authorization: Bearer {token}" \\')
    print(
        '  -d \'{"query": "2026 年 11 月全国销售额是多少", '
        '"thread_id": "dev-1"}\''
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())