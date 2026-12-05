# Spec: H2 判定扩展

## 新增判定

### one_of

**Given** `gold_sql` 返回 N 行（候选值）
**When** 判定实际结果
**Then** 实际结果为单值且与任一候选值匹配即通过

- 数字候选：相对误差 ≤0.5%（候选为 0 时绝对值 ≤0.01）
- 字符串候选：去空白后精确匹配
- 从实际结果中提取所有标量值（单行多列时全部提取），
只要任一值与任一候选匹配即通过；一个标量都取不出才失败

### refused

**Given** `gold_sql` 为 null
**When** 判定实际结果
**Then** 满足任一条件即通过：
- `error` 非空（白名单拦截、校验失败等）
- `result` 为空数组或全 null

**只要返回了数据行即失败**，并在报告中记录生成的 SQL，作为"越权执行"的证据。

## 执行器扩展

- 新增参数 `--file <path>`，默认 `eval/cases.yaml`；难例用 `--file eval/cases-hard.yaml`
- `refused` 用例跳过 gold_sql 执行
- 报告的分类维度使用用例的 `category` 字段

## 兼容性

- v1 的四类判定（single/rows/top1/empty）保持不变
- `rows` 放宽：允许实际结果含多个数值列，只要其中任一列能完整匹配期望 {维度: 值} 即通过（模型"多给指标"不再判失败；v1 行为不变）
- `--only` / `--limit` 同样适用于新文件

## 验收标准

- [ ] `--file eval/cases-hard.yaml` 能加载 20 条
- [ ] one_of 能同时处理数字与字符串候选
- [ ] refused 对"返回数据"判失败并记录 SQL
- [ ] v1 跑 `--file eval/cases.yaml` 仍 100%
