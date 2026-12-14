"""身份解析（M1b-1）

只做「你是谁」——解析 Authorization 里的 JWT 并校验。
不做辖域解析、不做 SQL 注入（属后续批次）。

刻意不依赖 FastAPI：便于单测，也便于将来在非 HTTP 入口复用。
"""

import os
from typing import TypedDict

import jwt
from jwt import ExpiredSignatureError, InvalidTokenError

from app.conf.app_config import app_config
from app.core.log import logger

# 开发默认密钥（仅 APP_ENV=dev 允许使用）
DEV_DEFAULT_SECRET = "dev-only-secret-change-me-32bytes-min"

# 缺省可见级别（token 里没带 cols 时使用）。只给 public 是最小权限。
# 不 import scope_columns.PUBLIC 是为了保持本模块零业务依赖（见模块 docstring）。
PUBLIC_LEVEL = "public"


class Identity(TypedDict):
    """当前请求身份。"""

    user_id: str
    role: str
    org_paths: list[str]
    visible_cols: list[str]


class AuthError(Exception):
    """鉴权失败，message 为可读中文原因。"""


_REQUIRED_CLAIMS = ("sub", "role", "org_path")

# 默认密钥警告只打一次（模块级）
_dev_warned = False


def _check_secret_safety(key: str) -> None:
    """默认密钥的生产守卫。

    APP_ENV != dev 时禁止使用默认密钥；dev 下只警告一次。
    """
    global _dev_warned

    if key != DEV_DEFAULT_SECRET:
        return

    env = os.getenv("APP_ENV", "dev")
    if env != "dev":
        raise AuthError("生产环境必须显式设置 JWT_SECRET，禁止使用默认密钥")
    if not _dev_warned:
        _dev_warned = True
        logger.warning("正在使用开发默认 JWT 密钥，生产环境必须设置 JWT_SECRET")


def _get_secret() -> str:
    """从 app_config 取 JWT 密钥，缺失则报错。"""
    key = app_config.auth.jwt_secret
    if not key:
        raise AuthError("服务端未配置 JWT 密钥（app_config.auth.jwt_secret）")
    _check_secret_safety(key)
    return key


def decode_token(token: str) -> Identity:
    """解析并校验 JWT，返回 Identity。

    校验：签名（HS256）、过期时间、必需 claim。
    任何一项不通过都抛 AuthError，message 为可读中文。
    """
    if not token:
        raise AuthError("缺少 token")

    key = _get_secret()

    try:
        payload = jwt.decode(
            token,
            key,
            algorithms=["HS256"],
            options={"require": list(_REQUIRED_CLAIMS)},
        )
    except ExpiredSignatureError as e:
        raise AuthError("token 已过期") from e
    except jwt.InvalidAlgorithmError as e:
        raise AuthError("token 签名算法不被接受（仅允许 HS256）") from e
    except jwt.MissingRequiredClaimError as e:
        raise AuthError(f"token 缺少必需 claim：{e.claim}") from e
    except InvalidTokenError as e:
        raise AuthError("token 无效（签名错误或格式非法）") from e

    org_path = payload["org_path"]
    org_paths = [org_path] if isinstance(org_path, str) else list(org_path)

    cols = payload.get("cols")
    # 缺省 cols → 只给 public（最小权限）。不得回落到 ["*"]：
    # 通配已在 M1b-2 移除，["*"] 会让所有列都判定为不可见（含 public），语义错乱。
    visible_cols = [PUBLIC_LEVEL] if cols is None else (
        [cols] if isinstance(cols, str) else list(cols)
    )

    return Identity(
        user_id=str(payload["sub"]),
        role=str(payload["role"]),
        org_paths=org_paths,
        visible_cols=visible_cols,
    )