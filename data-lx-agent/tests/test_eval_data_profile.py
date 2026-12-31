"""评测结果 JSON 的数据版本标注（`data_profile` / `data_version`）

2026-12-30 · `l1-data-upgrade`：L0 → L1 数据档位切换后，结果 JSON 要能回答
「这次评测跑在哪份数据上」。做法是顶层加两个字段：

- `data_profile`：`L1` / `L0`（由 manifest 所在目录名 `chain_l1` / `chain_l0` 推出）
- `data_version`：该 manifest.json 的 sha256（全长 16 进制）

测试只验 `_load_data_profile()`：**不依赖真实 data/ 目录**（monkeypatch 到 tmp_path），
也**不阻断评测**（manifest 找不到 → (None, None)）。
"""

import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location("run_eval_mod", ROOT / "eval" / "run_eval.py")
run_eval_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval_mod)

_load = run_eval_mod._load_data_profile


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """去掉外部可能设的 EVAL_MANIFEST，每个用例自己造目录。"""
    monkeypatch.delenv("EVAL_MANIFEST", raising=False)
    yield


def test_chain_l1_manifest_resolved(tmp_path, monkeypatch):
    """① 有 chain_l1/manifest.json → ('L1', sha256)。"""
    man = tmp_path / "chain_l1" / "manifest.json"
    man.parent.mkdir(parents=True)
    man.write_text('{"params": {"stores": 300}}', encoding="utf-8")
    monkeypatch.setattr(run_eval_mod, "DATA_DIR", tmp_path)

    profile, version = _load()
    assert profile == "L1"
    assert version == hashlib.sha256(man.read_bytes()).hexdigest()
    assert len(version) == 64


def test_chain_l1_takes_precedence_over_l0(tmp_path, monkeypatch):
    """② 两个目录都在 → 优先 chain_l1（当前档位）。"""
    l0 = tmp_path / "chain_l0" / "manifest.json"
    l1 = tmp_path / "chain_l1" / "manifest.json"
    for p in (l0, l1):
        p.parent.mkdir(parents=True)
        p.write_text('{"x": 1}', encoding="utf-8")
    monkeypatch.setattr(run_eval_mod, "DATA_DIR", tmp_path)

    profile, version = _load()
    assert profile == "L1"
    assert version == hashlib.sha256(l1.read_bytes()).hexdigest()


def test_missing_manifest_returns_none(tmp_path, monkeypatch):
    """③ 一个 manifest 都没有 → (None, None)，不抛异常（不阻断评测）。"""
    monkeypatch.setattr(run_eval_mod, "DATA_DIR", tmp_path)
    assert _load() == (None, None)


def test_env_manifest_override(tmp_path, monkeypatch):
    """④ EVAL_MANIFEST 指定路径优先于目录推断。"""
    man = tmp_path / "chain_l0" / "manifest.json"
    man.parent.mkdir(parents=True)
    man.write_text('{"y": 2}', encoding="utf-8")
    monkeypatch.setenv("EVAL_MANIFEST", str(man))
    monkeypatch.setattr(run_eval_mod, "DATA_DIR", tmp_path / "does-not-exist")

    profile, version = _load()
    assert profile == "L0"
    assert version == hashlib.sha256(man.read_bytes()).hexdigest()


def test_out_dict_has_fields():
    """⑤ out 字典的键在两个口径里都在（源码里检查，避免真跑一轮）。"""
    src = (ROOT / "eval" / "run_eval.py").read_text(encoding="utf-8")
    assert "'data_profile': data_profile" in src
    assert "'data_version': data_version" in src
