"""`_canon` 的确定性测试（固化验收时的一次性验证）。

要证明的事：门店编号归一化只做「编号 → 名称」的映射替换，
并且**保持容器类型**。两件事都属于"改一行就可能静默坏掉"的类型：

- 映射方向：如果哪天有人加上反查（名称 → 编号），`expected` 侧的名称也会被
  换成编号，而 gold 侧本该就是名称——两侧同时变形，比对可能仍然成立，
  但错误方向会反向传播，排查时极难定位。
- 容器类型：`type(obj)(...)` 若被顺手改成 `list(...)`，
  `tuple` 会变成 `list`。`_judge` 的 `ranking` 分支用 `enumerate(expected)`
  逐项解包 `(name, val)`，list 里装 tuple 也能跑；但如果有地方依赖
  `expected` 是 tuple（例如做 `hash` 或当 dict key），就会 TypeError。
  这条测试直接钉住类型，不让这种改动无声通过。
"""

import importlib.util
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# run_eval.py 不在包内，按路径加载；只取 _canon 与那个模块级缓存变量，
# 不触发 DB / LLM 依赖（与 tests/test_aggregate.py 同一手法）
_spec = importlib.util.spec_from_file_location("run_eval_mod", ROOT / "eval" / "run_eval.py")
run_eval_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval_mod)

_canon = run_eval_mod._canon


@pytest.fixture(autouse=True)
def _fixed_map(monkeypatch):
    """固定映射，避免测试依赖真实 dim_store 的内容。"""
    monkeypatch.setattr(
        run_eval_mod, "_STORE_ID_TO_NAME", {"S00066": "长沙老城区店"}
    )


def test_scalar_id_replaced():
    """① 命中映射的编号 → 换成名称。"""
    assert _canon("S00066") == "长沙老城区店"


def test_scalar_name_unchanged():
    """② 未命中（已经是名称）→ 原样返回，不能反向替换成编号。"""
    assert _canon("长沙老城区店") == "长沙老城区店"


def test_tuple_type_preserved():
    """③ tuple 进 tuple 出——守住 `type(obj)(...)` 不被改成 `list(...)`。"""
    result = _canon(("S00066", 1))
    assert type(result) is tuple
    assert result == ("长沙老城区店", 1)


def test_dict_recursive():
    """④ dict 的值与嵌套 list 都要递归替换。"""
    assert _canon({"a": "S00066", "b": ["S00066"]}) == {
        "a": "长沙老城区店",
        "b": ["长沙老城区店"],
    }


def test_non_str_passthrough():
    """Decimal 等非 str 原样返回（金额是 Decimal，不能被当字符串处理）。"""
    assert _canon(Decimal("435322.45")) == Decimal("435322.45")
    assert _canon(435322.45) == 435322.45
    assert _canon(None) is None


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
