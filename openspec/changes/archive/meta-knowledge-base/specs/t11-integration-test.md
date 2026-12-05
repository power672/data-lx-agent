# T11 · 集成验证

## 目标

端到端验证知识库构建，重点验证幂等性与性能约束。

## 验证内容

1. **端到端**：跑一遍 build，MySQL（4 表）/ Qdrant（2 集合）/ ES（1 索引）均有数据。
2. **幂等**：跑两遍，数据量不变（table_info/column_info/metric_info/column_metric、Qdrant 点数、ES 文档数）。
3. **性能**：LIMIT、batch_size 生效，无全表扫描。

## 实测数据（记录于 2026-12-03）

| 存储 | 数据量 |
|---|---|
| MySQL table_info | 5 |
| MySQL column_info | 24 |
| MySQL metric_info | 4 |
| MySQL column_metric | 4 |
| Qdrant column | 24 |
| Qdrant metric | 4 |
| ES values | 18 |

## 环境修复记录

- ES 容器缺 IK 中文分词插件（文档隐含依赖），已安装 `analysis-ik` 8.19.0 并重启激活。
- Qdrant client 1.16.2 vs server 1.20.3 版本警告，后续已加 `check_compatibility=False` 消除。

## 验收标准

- [ ] 两遍运行数据量不变（幂等）
- [ ] 无 IK 缺失导致的 ES 建索引失败
- [ ] 分批写入生效
