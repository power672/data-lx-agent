"""pytest 全局夹具。

## 为什么需要自动清理辖域缓存

`app/agent/nodes/resolve_scope.py` 的 `_scope_cache` 是**进程级** dict——
生命周期跨越整个测试会话。它不清理会造成两类问题：

1. **测试之间互相污染**（2026-12-24 实测）：`test_fatal_error_routing.py` 的
   `test_org_scope_disjoint_sets_fatal_error` 与 `test_org_scope_overlapping_passes`
   用同一个 path prefix（`/HQ/R03/R03-P07/R03-P07-长沙/`）配不同的假仓储返回值。
   第一条把 `[S00062, S00063]` 写进缓存，第二条期望 `[S00045, S00062]` 却命中旧值，
   于是「有交集」的用例被判成「不相交」而 FAIL。
   两条测试单独跑都过、一起跑才红——这类顺序依赖最难查。

2. **掩盖真实缺陷**：若某个测试本该验证「查库失败会怎样」，
   缓存命中会让它根本不查库，测试假通过。

用 autouse 夹具在每个测试前后各清一次，而不是要求每个测试自己记得清：
「记得清」是不可执行的约定，迟早漏。
"""

import pytest


@pytest.fixture(autouse=True)
def _clear_scope_cache_between_tests():
    """每个测试前后清空辖域缓存（autouse）。

    清两次（before + after）而不是只 after：
    - before 防住「有人先手动预热了缓存」；
    - after 防住「本测试写脏了下一个测试」。
    成本可忽略（一个 dict.clear()），收益是测试顺序无关。
    """
    from app.agent.nodes.resolve_scope import clear_scope_cache

    clear_scope_cache()
    yield
    clear_scope_cache()
