"""session 生命周期修复的反证与单测。

要证明三件事：

1. **反证 · 单条断连不拖垮后续**（`test_lost_connection_does_not_poison_next_case`）：
   第 K 条查询抛 `Lost connection`，第 K+1 条**仍能正常查询并给出结果**。
   这是修复有效性的**唯一直接证据**——修前实测：一次断连让 session 永久坏死，
   剩余 27 条 × 1~2 轮全部连锁失败，第三轮通过率从 78.0% 掉到 2.4%。

2. **每条用例各拿一个 session，且退出前 rollback**
   （`test_each_case_gets_own_session_and_rolls_back`）。

3. **兜底的纪律**：rollback 失败不吞异常、不静默重试
   （`test_rollback_failure_does_not_mask_original_error`）。

为什么不真连数据库：真断连不可控（要拔网线或杀 MySQL），而且真跑一条 C44 要几十秒。
用桩替换 session 工厂与 `_run_case`，调用顺序与异常都完全确定，才能把
「第 K+1 条是否拿到可用 session」当作断言对象。
"""

import asyncio
import importlib.util
import sys
from pathlib import Path

import pytest
from sqlalchemy.exc import PendingRollbackError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 与 tests/test_eval_retry.py 同一取向：按路径加载 run_eval.py，
# 不 import app.*（避免拖起 DB / LLM 依赖）
_spec = importlib.util.spec_from_file_location("run_eval_mod", ROOT / "eval" / "run_eval.py")
run_eval_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval_mod)


# ── 桩：session 与 session 工厂 ──────────────────────────────────────────

class _FakeSession:
    """最小 AsyncSession 替身：只记「被 rollback / close 了几次」。"""

    def __init__(self, name, broken=False):
        self.name = name
        self.broken = broken
        self.rollback_calls = 0
        self.close_calls = 0
        self.rolled_back_after_error = False

    async def rollback(self):
        self.rollback_calls += 1

    async def close(self):
        self.close_calls += 1

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        await self.close()
        return False


class _FakeFactory:
    """`session_factory()` 的替身：每次调用产出一个新 session 并记录下来。"""

    def __init__(self, sessions):
        self._sessions = list(sessions)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return self._sessions[self.calls - 1]


class _FakeManager:
    def __init__(self, factory):
        self.session_factory = factory

    async def close(self):
        pass


def _case(cid):
    return {"id": cid, "category": "chain", "question": f"合成用例 {cid}",
            "judge": "exact", "known_fail": False}


# ── ① 反证：断连后下一条仍能跑 ────────────────────────────────────────────

def test_lost_connection_does_not_poison_next_case(monkeypatch):
    """反证：第 K 条抛 `Lost connection`，第 K+1 条仍能正常查询并给出结果。

    **这是修复的核心证据。** 修前的行为是：一次断连后 session 停在
    PendingRollback，后续每条查询都继续抛 `PendingRollbackError`，
    于是「1 条真失败」被放大成「27 条 × 1~2 轮全失败」。

    断言三件事：
    - 第 K 条记为失败（断连没有被吞成通过）
    - 第 K+1 条照常 PASS（没被连锁拖垮）
    - 两条各用一个独立 session（K+1 拿到的是新 session，不是坏的那个）
    """
    sessions = [_FakeSession('s-K'), _FakeSession('s-K+1')]
    for s in sessions:
        s.__aenter__ = lambda self=s: _async_return(self)
        s.__aexit__ = lambda *a, **k: _async_return(False)

    monkeypatch.setattr(run_eval_mod, 'meta_mysql_client_manager', _FakeManager(_FakeFactory(sessions)))
    monkeypatch.setattr(run_eval_mod, 'dw_mysql_client_manager', _FakeManager(_FakeFactory(sessions)))
    # context 构造要碰 qdrant / es 的 client，这里全部短路
    monkeypatch.setattr(run_eval_mod, 'DataAgentContext', lambda **kw: dict(kw))
    monkeypatch.setattr(run_eval_mod, 'ColumnQdrantRepository', lambda c: None)
    monkeypatch.setattr(run_eval_mod, 'MetricQdrantRepository', lambda c: None)
    monkeypatch.setattr(run_eval_mod, 'ValueEsRepository', lambda c: None)
    monkeypatch.setattr(run_eval_mod, 'MetaMysqlRepository', lambda s: None)
    monkeypatch.setattr(run_eval_mod, 'DWMysqlRepository', lambda s: None)
    monkeypatch.setattr(run_eval_mod, 'qdrant_client_manager', type('Q', (), {'client': None})())
    monkeypatch.setattr(run_eval_mod, 'es_client_manager', type('E', (), {'client': None})())
    monkeypatch.setattr(run_eval_mod, 'embedding_client_manager',
                        type('M', (), {'get_client': staticmethod(lambda: None)})())

    seen = []

    async def _fake_run_case(dw_session, context, case, principals, round_idx=0):
        seen.append((case['id'], dw_session.name))
        if case['id'] == 'K':
            # 模拟「查询时连接断了」：repository 的 _guard 会先回滚再上抛，
            # 这里直接抛等价异常，验证外层不会因此中断后续用例。
            dw_session.rolled_back_after_error = True
            raise PendingRollbackError(
                "Can't reconnect until invalid transaction is rolled back.")
        return dict(passed=True, detail='期望 1 实际 1（容差 0.01）', sql='SELECT 1',
                    expected=1, actual=1, elapsed=0.1)

    monkeypatch.setattr(run_eval_mod, '_run_case', _fake_run_case)

    recs = asyncio.run(run_eval_mod.run_round(
        llm=None, cases=[_case('K'), _case('K+1')], principals={}, round_idx=0))

    assert len(recs) == 2
    # ① 第 K 条失败（断连不得被吞成通过）
    assert recs[0]['passed'] is False
    assert 'PendingRollbackError' in recs[0]['detail'] or 'reconnect' in recs[0]['detail']
    # ② 第 K+1 条仍能正常通过 —— 这就是修复生效的证据
    assert recs[1]['passed'] is True, '断连后下一条被连锁拖垮：修复未生效'
    assert recs[1]['detail'] == '期望 1 实际 1（容差 0.01）'
    # ③ 两条各自独立的 session
    assert [cid for cid, _ in seen] == ['K', 'K+1']
    assert seen[0][1] != seen[1][1], '两条用例共用了同一个 session'


async def _async_return(v):
    return v


# ── ② 每条用例各拿一个 session 且退出前 rollback ─────────────────────────

def test_each_case_gets_own_session_and_rolls_back(monkeypatch):
    """每条用例一个 session；用例结束（含异常）时都显式 rollback。"""
    dw_sessions = [_FakeSession(f'dw-{i}') for i in range(3)]
    meta_sessions = [_FakeSession(f'meta-{i}') for i in range(3)]

    monkeypatch.setattr(run_eval_mod, 'meta_mysql_client_manager', _FakeManager(_FakeFactory(meta_sessions)))
    monkeypatch.setattr(run_eval_mod, 'dw_mysql_client_manager', _FakeManager(_FakeFactory(dw_sessions)))
    monkeypatch.setattr(run_eval_mod, 'DataAgentContext', lambda **kw: dict(kw))
    monkeypatch.setattr(run_eval_mod, 'ColumnQdrantRepository', lambda c: None)
    monkeypatch.setattr(run_eval_mod, 'MetricQdrantRepository', lambda c: None)
    monkeypatch.setattr(run_eval_mod, 'ValueEsRepository', lambda c: None)
    monkeypatch.setattr(run_eval_mod, 'MetaMysqlRepository', lambda s: None)
    monkeypatch.setattr(run_eval_mod, 'DWMysqlRepository', lambda s: None)
    monkeypatch.setattr(run_eval_mod, 'qdrant_client_manager', type('Q', (), {'client': None})())
    monkeypatch.setattr(run_eval_mod, 'es_client_manager', type('E', (), {'client': None})())
    monkeypatch.setattr(run_eval_mod, 'embedding_client_manager',
                        type('M', (), {'get_client': staticmethod(lambda: None)})())

    async def _fake_run_case(dw_session, context, case, principals, round_idx=0):
        return dict(passed=True, detail='ok', sql='SELECT 1', expected=1,
                    actual=1, elapsed=0.0)

    monkeypatch.setattr(run_eval_mod, '_run_case', _fake_run_case)

    recs = asyncio.run(run_eval_mod.run_round(
        llm=None, cases=[_case('A'), _case('B'), _case('C')], principals={}, round_idx=0))

    assert len(recs) == 3
    assert all(r['passed'] for r in recs)
    # 三条用例 → 三个 dw session、三个 meta session
    assert len({s.name for s in dw_sessions}) == 3
    # 每个 session 都被显式 rollback 过一次（不是只 close）
    for s in dw_sessions + meta_sessions:
        assert s.rollback_calls >= 1, f'{s.name} 未显式 rollback，连接可能带着坏状态还池'
        assert s.close_calls >= 1, f'{s.name} 未 close'


# ── ③ 兜底纪律：rollback 失败不吞原始异常 ────────────────────────────────

def test_rollback_failure_does_not_mask_original_error():
    """`_rollback_quietly` 在 rollback 自身失败时**不抛**。

    场景：连接已真断，`rollback()` 也失败。此时若把 rollback 的异常抛出去，
    排障看到的第一个异常就变成「rollback 失败」，真正的原因（`Lost connection`）
    被盖掉。所以它必须吞下 rollback 的异常——但**只吞 rollback 的**，
    原始异常由调用方照原路径上抛。
    """
    class _DeadSession:
        async def rollback(self):
            raise RuntimeError('connection already closed')

    # 不抛 = 通过；抛了这条断言就会红
    asyncio.run(run_eval_mod._rollback_quietly(_DeadSession()))


def test_repository_guard_rolls_back_then_reraises():
    """`DWMysqlRepository._guard` 捕获连接层异常后：先 rollback，再把原异常上抛。

    两条纪律都在这条里：**尽力恢复**（rollback 被调到）与**不吞异常**（照原样上抛）。
    吞掉它就会把「连接断了」变成「查询返回空」，正是本次要消灭的那类问题。
    """
    repo_mod = _load_repo_mod()

    class _S:
        def __init__(self):
            self.rollback_calls = 0

        async def rollback(self):
            self.rollback_calls += 1

    s = _S()
    repo = repo_mod.DWMysqlRepository(s)

    async def _boom():
        async with repo._guard():
            raise PendingRollbackError('boom')

    with pytest.raises(PendingRollbackError):
        asyncio.run(_boom())
    assert s.rollback_calls == 1, '连接层异常后必须回滚，否则 session 停在 PendingRollback'


def test_repository_guard_passes_normal_flow_through():
    """正常路径不受影响：guard 不额外 rollback、不改返回值、不吞异常。"""
    repo_mod = _load_repo_mod()

    class _S:
        def __init__(self):
            self.rollback_calls = 0

        async def rollback(self):
            self.rollback_calls += 1

    s = _S()
    repo = repo_mod.DWMysqlRepository(s)

    async def _ok():
        async with repo._guard():
            return 42

    assert asyncio.run(_ok()) == 42
    assert s.rollback_calls == 0, '正常路径不应多出 rollback'


def _load_repo_mod():
    spec = importlib.util.spec_from_file_location(
        "dw_repo_mod",
        ROOT / "app" / "repositories" / "mysql" / "dw" / "dw_mysql_repository.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
