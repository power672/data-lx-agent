# 验收结论：non-additive-guard

| 项 | 内容 |
|---|---|
| 验收日期 | 2026-12-16 |
| 范围 | `conf/grain.yaml` 的 `non_additive` 声明、`fanout_guard.detect_non_additive`、`validate_sql` 接入 |
| 输入 | `eval/cases_chain.yaml` 29 条（C07 无 gold_sql、C13 标 known_fail） |
| 结论 | 通过。错写法被拒、正确写法放行、28 条 gold_sql 零误杀 |

## 一、为什么需要这个守卫

`target_achievement`（达成率）= `SUM(dws_store_day.gmv) / SUM(fact_target.target_gmv)`。
两种写法差 22 倍，且**错的那个看起来是对的**：

```sql
-- 错写法：得 4.33%
SELECT SUM(d.gmv) / SUM(t.target_gmv) * 100
FROM dws_store_day d
JOIN fact_target t ON d.store_id = t.store_id AND t.month_key = '2026-11'
WHERE d.date_id BETWEEN 20261101 AND 20261130;

-- 正确写法：得 95.31%
SELECT SUM(d.gmv) / (SELECT SUM(target_gmv) FROM fact_target WHERE month_key='2026-11') * 100
FROM dws_store_day d
WHERE d.date_id BETWEEN 20261101 AND 20261130;
```

`detect_fanout` 对这两支都**放行**，而且放行是对的：行数 22 × 1 = 22 没变多。
错在 `SUM(target_gmv)` 把同一个「月目标」累加了 22 次——这是度量语义问题，
不是行数问题。

## 二、判定方式：用「非主表」而非「比较两侧粒度」

```
SELECT SUM(target_gmv) FROM fact_target                → 主表，放行
SELECT SUM(t.target_gmv) FROM 细表 JOIN fact_target t  → 警告
```

「是否来自 JOIN 表」AST 一眼可判；「谁粒度更细」要读表结构、解析 join 链，
复杂易错。代价是它不区分「放大」的动机——这个代价在第三节反噬了一次。

## 三、C26 误杀与判据修正

| 项 | 内容 |
|---|---|
| 现象 | `area_sqm` 声明为 non_additive → C26（坪效）被误杀 |
| 更严重 | 守卫建议「改为子查询先聚合」，照做得 2369.24（元/㎡/月），期望 107.69（元/㎡/天） |
| 根因 | 面积在店日粒度下 ×22 = ㎡·天，正是坪效的分母；×N 是口径需要，不是重复累加 |
| 修正 | `dim_store` 改回 `non_additive: []`；判据改为「任何口径 ×N 都错」 |
| 教训 | **守卫的「修正建议」可能引入新错误**——AST 不知道口径，只描述问题不给改写 |

三种写法的实测值（`dw` 库，2026-11，100 店 × 22 天 = 2200 行）：

| 写法 | 结果 | 说明 |
|---|---|---|
| `SUM(gmv)/SUM(s.area_sqm)`（JOIN） | **107.6926** | C26 gold，正确 |
| `SUM(gmv)/(SELECT SUM(area_sqm))` | **2369.2381** | 守卫曾建议的改写，元/㎡/月，错 |
| 指标定义 formula（`÷COUNT(DISTINCT date_id)÷SUM(area)`） | **107.6926** | 与第一行等价 |

第一行与第三行代数等价：11 月每店恰好 22 天（`[(22, 100)]`），
`SUM(area_sqm)` 在店日粒度上 = 面积 × 22 = ㎡·天。

**这就是判据的由来**：只有「无论什么口径，被跨粒度 ×N 都错」的列才能收进
`non_additive`。`area_sqm` 存在一种合法口径需要那个 ×22，所以不能收。
`target_gmv` 无论如何都不该在店日粒度上求和（月目标不是日目标之和的逆），所以能收。

## 四、改动清单

| 文件 | 改动 |
|---|---|
| `conf/grain.yaml` | 14 张表各加 `non_additive`；文件头补「收录判据」 |
| `app/agent/fanout_guard.py` | 新增 `_detect_non_additive_sum` 及 4 个辅助函数、公开包装 `detect_non_additive` |
| `app/agent/nodes/validate_sql.py` | `warnings = detect_fanout(...) + detect_non_additive(...)` |
| `tests/test_non_additive_guard.py` | 7 条（含 ⑦ 全唯一键 JOIN 仍命中） |
| `tests/test_grain_non_additive.py` | 4 条（含「area_sqm 必须不在声明中」） |

`non_additive` 三张非空表的实际值：

```yaml
fact_target:        [target_gmv]   # 月目标在店日粒度上求和 = 4.33%，正确 95.31%
snapshot_inventory: [on_hand]      # 日快照库存，跨日相加无意义
其余 12 张:         []
```

`snapshot_inventory` 的列名按 `SHOW COLUMNS` 实查为
`store_id / product_id / dt / on_hand / status`——设计稿里写的
`qty / amount` **不存在**，已按实测改为 `on_hand`。

## 五、验收

| # | 检查 | 期望 | 实测 |
|---|---|---|---|
| 1 | 错写法（JOIN 后 `SUM(target_gmv)`） | 被拒，文案含列名与表名 | ✅ 1 条，含 `target_gmv` / `fact_target` |
| 2 | 正确写法（子查询先聚合） | 零警告 | ✅ 0 条 |
| 3 | `SELECT SUM(target_gmv) FROM fact_target` | 零警告（主表） | ✅ 0 条 |
| 4 | 29 条 gold_sql | 零误杀 | ✅ 28/29 零警告（C07 无 gold_sql） |
| 5 | 未声明的列被 SUM | 零警告 | ✅ 0 条 |
| 6 | 14 张表都有 `non_additive` | 测试强制 | ✅ 14/14 |

第 3 条是正向对照：没有它，「一律禁止 SUM 不可加列」的错误实现也能通过 1、2。

### F1：达成率 95.31 的来源

```
错写法 JOIN 后 SUM: (Decimal('4.33'),)
正确写法 各自先聚合: (Decimal('95.31'),)
JOIN 后行数/店数/每店复制份数: (2200, 100, Decimal('22.0000'))
```

`4.33 × 22 = 95.26`，与 95.31 同量级，差 0.05 来自各自先四舍五入到 2 位。

### F2：拒绝文案

```
fact_target.target_gmv 是不可加度量（门店×月目标），却在一个以
dws_store_day（门店×日）为主表的查询里被 SUM——JOIN 后它会被按左表行数
重复累加，结果偏大 N 倍（N = 左表每个门店×月目标对应的行数）。
请确认这个求和是否需要跨粒度；若不需要，改为子查询先聚合。
```

### F3：29 条零误杀

```
用例总数: 29
  !! 无 gold_sql: C07      # judge: refused 的拒答用例，本就没有 gold_sql
零警告: 28/29
fanout 命中: 0 条
non_additive 命中: 0 条
```

## 六、新守卫的独有价值

4.1 那份错写法 `detect_fanout` 本来就能拦住（`store_id` 不是
`fact_target` 的唯一键），所以它证明不了新守卫的必要性。

按全唯一键 JOIN 才能分开两者：

```sql
SELECT SUM(d.gmv) / SUM(t.target_gmv)
FROM dws_store_day d
JOIN fact_target t ON d.store_id = t.store_id AND t.month_key = '2026-11'
```

```
fanout 条数       = 0
non_additive 条数 = 1
```

行数 22 × 1 = 22 不变 → 扇出检测判安全（**它是对的**）；
值被累加 22 次 → 只有本守卫能看见。这就是 `test_full_unique_key_join_still_warns`
要钉住的事。

## 七、已知局限

| 局限 | 后果 | 处理 |
|---|---|---|
| 只覆盖 `SUM` | `AVG` / `MAX` 不检测 | 本批刻意为之：AVG/MAX 不会重复累加，SUM 错得最隐蔽 |
| 需要限定名 | `SUM(target_gmv)` 不带表前缀时跳过 | 宁可漏报不误报；生成链路里 JOIN 后基本都带别名 |
| 判据靠人声明 | 新表忘了声明会被测试挡下 | `test_all_tables_declared` 强制 |
| 不区分动机 | 需要 ×N 的合法口径会被误拦 | 用第三节判据在声明层排除，而非在检测层猜 |
