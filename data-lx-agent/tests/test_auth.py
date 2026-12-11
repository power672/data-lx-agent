"""身份解析单测（M1b-1）

用 HS256 自签 token，不依赖外部服务。
覆盖：正常 / 过期 / 签名错误 / 缺 claim / alg=none。
"""

import time

import jwt
import pytest

from app.conf.app_config import app_config
from app.core.auth import AuthError, decode_token

_SECRET = app_config.auth.jwt_secret


def _make_token(claims: dict, secret: str = _SECRET, alg: str = "HS256") -> str:
    return jwt.encode(claims, secret, algorithm=alg)


def _claims(**overrides) -> dict:
    base = {
        "sub": "u_1001",
        "role": "hq_admin",
        "org_path": "/hq",
        "exp": int(time.time()) + 3600,
    }
    base.update(overrides)
    return base


def test_normal_token_returns_identity():
    """正常 token 解出完整 Identity，字段与 claim 一致。"""
    token = _make_token(_claims(cols=["store_id", "sales"]))
    identity = decode_token(token)

    assert identity["user_id"] == "u_1001"
    assert identity["role"] == "hq_admin"
    assert identity["org_paths"] == ["/hq"]
    assert identity["visible_cols"] == ["store_id", "sales"]


def test_expired_token_raises():
    """过期 token 抛 AuthError，原因是「已过期」。"""
    token = _make_token(_claims(exp=int(time.time()) - 60))

    with pytest.raises(AuthError) as exc:
        decode_token(token)
    assert "过期" in str(exc.value)


def test_bad_signature_raises():
    """用错误密钥签发，签名校验失败。"""
    token = _make_token(_claims(), secret="wrong-secret-also-32-bytes-long-xxxx")

    with pytest.raises(AuthError):
        decode_token(token)


def test_missing_role_claim_raises():
    """缺 role claim 被拒。"""
    claims = _claims()
    del claims["role"]
    token = _make_token(claims)

    with pytest.raises(AuthError) as exc:
        decode_token(token)
    assert "role" in str(exc.value)


def test_alg_none_rejected():
    """alg=none（无签名）一律拒绝。"""
    token = jwt.encode(_claims(), key="", algorithm="none")

    with pytest.raises(AuthError):
        decode_token(token)

def test_default_secret_rejected_in_production(monkeypatch):
    """APP_ENV=production + 默认密钥 → AuthError（不得启动）。"""
    from app.core.auth import DEV_DEFAULT_SECRET

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(app_config.auth, "jwt_secret", DEV_DEFAULT_SECRET)

    token = _make_token(_claims(), secret=DEV_DEFAULT_SECRET)
    with pytest.raises(AuthError) as exc:
        decode_token(token)
    assert "JWT_SECRET" in str(exc.value)


def test_custom_secret_allowed_in_production(monkeypatch):
    """APP_ENV=production + 自定义密钥 → 正常返回。"""
    custom = "prod-secret-from-vault-0123456789abcdef"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(app_config.auth, "jwt_secret", custom)

    token = _make_token(_claims(), secret=custom)
    identity = decode_token(token)
    assert identity["user_id"] == "u_1001"
