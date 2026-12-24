"""列级可见性的单点判决（AccessPlan，第 6 项 三步曲 ③）

## 为什么要它

`allowed = set(identity.get("visible_cols") or []) if identity else set()`
这一行在 4 个节点里**逐字重复**（`recall_column` / `recall_value` /
`merge_retrieved_info` / `execute_sql`）。它们现在恰好一致，靠的是
「没人改过其中一份」——这不是设计，是巧合。

2026-12-24 摸底实测：这 4 处 + `execute_sql` 的 2 段共用同一个局部变量，
一共 5 个判决点，**全部只需要 `allowed` 这个 set，全都不需要完整的 identity**
（唯一例外是 `filter_metric`，它用 `role` 走 DB 查 `visible_roles`，
输入成熟时间不同，不在本结构内）。

## 快照前提（失效条件，必须遵守）

identity 在整条链路里**只在 `query_service._build_state` 写入一次**
（`app/services/query_service.py:153`），之后所有节点只读、不改、不派生。

实测证据（2026-12-24）：

    $ grep -rn "identity=identity|'identity':|\"identity\":" app/ --include=*.py
    app/services/query_service.py:153:  identity=identity,   ← 唯一写入点

其余全部是 `state.get("identity")` 读取。因此本对象与「各节点各自从
identity 现算 allowed」**完全等价**，不存在快照漂移。

⚠️ **若将来实现「会话中途换身份」（hq 代看、身份提升、token 续期重签），
这个前提会破，AccessPlan 就会变成一份会漂移的快照。**
届时必须改成「每次判决时重新生成」或「身份变更时重建」。

## 本版只放 allowed

以下都**不进**本版，各有理由：
- `denied_columns`：召回层剔除的列要能被后续节点追加，
  可变化会破坏 `frozen=True`（且它填不出来——建 AccessPlan 时还不知道
  问句涉及哪些列，要等 `recall_column`）
- 指标白名单：输入成熟时间不同（要等 `recall_metric` + LLM 过滤）
- 行范围：`store_ids` 已是单一来源（`resolve_scope` 产出），
  再包一层只是换个名字，不消除重复

## 与「静默剔除 / 引用即拒」的关系

本模块**只提供判断依据，不规定处置方式**。5 个判决点的处置有意不同：
- ①②③⑤ 静默剔除（用户无感知，列不进 prompt 或结果被裁）
- ④ `execute_sql` 1c 引用即拒（抛异常，连列存在性都不泄露）

这是两种安全策略，不是同一件事的两种写法。AccessPlan 不抹平它们。
"""

from dataclasses import dataclass
from typing import Optional

from app.core.auth import Identity


@dataclass(frozen=True)
class AccessPlan:
    """列级可见性的单点判决（不可变）。

    只承载「哪些敏感级别可见」，不承载「该怎么处置」。

    `frozen=True` 是刻意的：判决一旦产出就不该被下游改写。
    若某个节点发现自己需要改它，说明该信息本应来自另一个结构
    （比如 `denied_columns` 属于「判决结果的旁路记录」，不是判决本身）。
    """

    allowed: frozenset[str]

    @classmethod
    def from_identity(cls, identity: Optional[Identity]) -> "AccessPlan":
        """由身份构造。identity 为 None 时返回空集合（只能看 public）。

        空集合的语义是「除 public 外全不可见」，由 `column_allowed` 保证
        （2026-12-24 修例 1：public 恒放行，先判级别再求交）。

        ⚠️ 用 `.get("visible_cols") or ()` 而不是 `identity["visible_cols"]`：
        `visible_cols` 在类型上是必填（`Identity` 是 TypedDict），但值可能是
        `None`——测试替身与 `auth.py` 之外的构造点都可能给 None。
        直接下标在这里会在测试里抛 `TypeError: 'NoneType' is not iterable`，
        而不是给出「只能看 public」。用 `or ()` 让 None 静默降级为最小权限。
        """
        if not identity:
            return cls(allowed=frozenset())
        return cls(allowed=frozenset(identity.get("visible_cols") or ()))
