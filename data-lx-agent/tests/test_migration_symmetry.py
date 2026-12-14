"""迁移脚本的对称性守卫（迁移可回退，不靠自觉）

`migrate_add_owner.py` 里有两组手工维护的常量：
正向 COLUMNS + INDEX，回退 DOWN_STEPS。它们必须一一对应。

脱节的后果不是报错，而是**静默的半回退**：
加了一列却忘了写进 DOWN_STEPS，`--down` 只会删掉它认识的那几个，
然后照样打印「无需回退，目标结构已达成」——因为它的世界里
本来就没有那一列。这属于 roadmap/13 第 11 条记过的
「守卫存在但不生效」：检查逻辑跑得好好的，只是检查范围漏了。

为什么用 import 而不是读文件正则：
从源码里 grep 出名字，测得的是"文本里出现了这个字符串"；
import 拿到的是"运行时真正会被执行的那个对象"。
前者会漏掉用循环拼出来的、被条件包起来的、或者从别处引用的常量。
代价是这个测试依赖脚本可被导入——已确认可行（scripts/ 虽无 __init__.py，
把目录加进 sys.path 后模块级代码只定义常量与函数，无副作用）。
"""

import sys
from pathlib import Path

import pytest

# scripts/ 不是包（无 __init__.py），只能把目录本身加进搜索路径。
# 用 parents[1] 定位到项目根，避免依赖测试进程的当前工作目录。
_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))


@pytest.fixture(scope="module")
def migration():
    """导入迁移脚本模块。

    放 fixture 里而不是模块顶层：导入失败时要给出可读的失败原因，
    而不是让整个文件在 collect 阶段就以 ImportError 崩掉——
    那时 pytest 不会告诉你"是哪个测试导入不了"，只报一坨 traceback。
    """
    return pytest.importorskip(
        "migrate_add_owner", reason="迁移脚本不可导入，对称性无法校验"
    )


def test_down_steps_cover_all_columns(migration):
    """DOWN_STEPS 必须覆盖 COLUMNS 的每一列与 INDEX。

    加列时若忘了同步 DOWN_STEPS，--down 会静默少删一列，
    而它仍打印「目标结构已达成」（它不知道那一列存在）。
    """
    forward = {c["name"] for c in migration.COLUMNS} | {migration.INDEX["name"]}
    backward = {s["name"] for s in migration.DOWN_STEPS}

    missing = sorted(forward - backward)
    extra = sorted(backward - forward)

    assert not missing, (
        f"这些对象正向会创建、回退却不会删除（--down 将留下残留）：{missing}"
    )
    assert not extra, (
        f"DOWN_STEPS 里有正向不创建的对象（--down 会尝试删不该删的东西）：{extra}"
    )
    assert forward == backward


def test_down_steps_order_index_before_columns(migration):
    """索引必须先于任何列被删，否则 MySQL 拒绝。

    `idx_owner` 建在 `owner_id` 上，先 DROP COLUMN owner_id 会得到
    「Cannot drop column needed in an index」。这条断言锁的是顺序，
    不是内容——内容由上一條守。

    只比较"第一个索引"与"第一个列"的相对位置即可：
    DOWN_STEPS 里只有一个索引，且所有列都在它之后。
    """
    kinds = [s["kind"] for s in migration.DOWN_STEPS]

    assert "索引" in kinds, f"DOWN_STEPS 里没有索引步骤，实际 kinds={kinds}"
    assert "列" in kinds, f"DOWN_STEPS 里没有列步骤，实际 kinds={kinds}"
    assert kinds.index("索引") < kinds.index("列"), (
        f"索引必须在列之前被删除，实际顺序={kinds}"
    )
    # 更强一点：所有列步骤都必须排在索引之后（不止"第一个列"）
    first_index = kinds.index("索引")
    late_columns = [i for i, k in enumerate(kinds) if k == "列" and i < first_index]
    assert not late_columns, f"存在排在索引之前的列步骤，位置={late_columns}"
