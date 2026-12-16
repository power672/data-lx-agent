# Proposal: non-additive-guard

## Why

`target_achievement`（达成率）= `SUM(dws_store_day.gmv) / SUM(fact_target.target_gmv)`。
两种写法差 22 倍，且**错的那个看起来是对的**：

```sql
-- 错写法：得 4.33%
SELECT SUM(d.gmv) / SUM(t.target_gmv) * 100
FROM dws_store_day d
JOIN fact_target t
ON d.store_id = t.store_id AND t.month_key = '2026-11'
WHERE d.date_id BETWEEN 20261101 AND 20261130;

-- 正确写法：得 95.31%
SELECT SUM(d.gmv) / (SELECT SUM(target_gmv) FROM fact_target WHERE month_key='2026-11') * 100
FROM dws_store_day d
WHERE d.date_id BETWEEN 20261101 AND 20261130;
```

4.33% 和 95.31% 都是「像模像样的百分比」。用户拿到 4.33% 不会怀疑系统算错，
只会认为业绩崩了。**这是本变更唯一的动机：让静默错误变成显式拒绝。**

### 为什么现有守卫拦不住

`dws_store_day`（门店×日，22 行/店月）JOIN `fact_target`（门店×月，1 行/店月）：
**行数 22 × 1 = 22，没有变多。**

`detect_fanout` 判的是「右表连接键是否覆盖右表唯一键」。
`ON d.store_id = t.store_id AND t.month_key = '2026-11'` 里右表的连接键是
`[store_id, month_key]`，恰好等于 `fact_target` 的声明唯一键 → 判为不扇出、**放行**。

它放行是对的：行数确实没变多。真正的错在于 `SUM(t.target_gmv)` 把同一个
「月目标」累加了 22 次——这是**度量语义**问题，不是行数问题。

**`grain.yaml` 只声明了「一行是什么」，从未声明「数值怎么加」。**

## What Changes

### 1. `conf/grain.yaml` 增加 `non_additive`

14 张表各加一行，无不可加列写 `[]`（显式声明，不是省略）。

| 表 | non_additive | 依据 |
|---|---|---|
| `fact_target` | `[target_gmv]` | 月目标，跨日相加得 22 倍 |
| `dim_store` | `[area_sqm]` | 面积，JOIN 后按行复制 |
| `snapshot_inventory` | `[on_hand]` | 日快照库存，跨日相加无意义 |
| 其余 11 张 | `[]` | 无可加性陷阱 |

> `snapshot_inventory` 的列名已按 `SHOW COLUMNS FROM dw.snapshot_inventory` 核对：
> 实际列是 `store_id / product_id / dt / on_hand / status`。
> **不存在 `qty` / `amount`** —— 设计稿里写的这两个列名是猜的，按实测改为 `on_hand`。

### 2. `fanout_guard.py` 新增 `_detect_non_additive_sum`

判定规则：**`SUM(非主表的 non_additive 列)` → 警告**

「主表」= 该 SUM 所在的 SELECT 的 FROM 基表（`from_.this`）。
子查询里的 SUM 以自己的 SELECT 的 FROM 为准。

为什么用「非主表」而不是「比较两侧粒度」：

```sql
SELECT SUM(target_gmv) FROM fact_target
-- 主表求和，无歧义（就是这个粒度上的一份）→ 放行

SELECT SUM(t.target_gmv) FROM dws_store_day d JOIN fact_target t ON ...
-- JOIN 进来的表被按左表行数复制了 N 份 → 警告
```

**「是否来自 JOIN 表」用 AST 一眼能看出；「谁粒度更细」要读表结构、解析 join 链，复杂且易错。**

### 3. `validate_sql` 合并两类警告

`detect_fanout` 与 `_detect_non_additive_sum` 的结果合并返回，
任一非空即 `error`（可重试，交 `correct_sql` 改写）。

## 影响面

| 项 | 变化 |
|---|---|
| 29 条 gold_sql | **零误杀**（验收项 4.3） |
| 现有守护 | 只增不减，`detect_fanout` 行为不变 |
| 生成链路 | 多一类拒绝理由，`correct_sql` 能改写 |
| 元数据 | `grain.yaml` 是声明文件，不进 meta 库，无需重建知识库 |

## 不做

- **不做「两侧粒度比较」**：AST 层看不出粒度，要读 `grain.yaml` 的 `grain` 字段做语义推断，脆弱。
- **不做 AVG / MAX 的检查**：它们不会因重复累加而错（AVG 重复取平均不变、MAX 重复取最大不变）。本批只做 SUM（错得最隐蔽）。
- **不改 29 条用例**。
