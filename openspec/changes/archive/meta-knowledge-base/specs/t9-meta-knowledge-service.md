# T9 · 核心业务服务（MetaKnowledgeService）

## 目标

编排知识库构建全流程，内聚幂等清空逻辑。

## 编排流程（build(config_path)）

1. 加载 `meta_config.yaml` → `MetaConfig`
2. **表元数据入库**：遍历 tables，反射 dw 表结构 → save_table_infos + save_column_infos
3. **字段向量化**：字段名+描述+别名 拼接 → `aembed_documents` 分批 → upsert 到 column 集合
4. **取值全文索引**：对 `index=True` 的维度字段，读 distinct 取值 → upsert 到 ES
5. **指标入库**：save_metric_infos + save_column_metric_infos
6. **指标向量化**：指标名+描述 拼接 → 向量化 → upsert 到 metric 集合

## 幂等契约（K1，在 build 开始时统一执行）

- `meta_mysql_repository.truncate_all()` 清空 4 表
- `column_qdrant_repository.recreate_collection()` + `metric_qdrant_repository.recreate_collection()`
- `value_es_repository.recreate_index()`

## 依赖注入

构造参数：`meta_mysql_repository / dw_mysql_repository / embedding_client / column_qdrant_repository / value_es_repository / metric_qdrant_repository`。

## 验收标准

- [ ] 6 步流程完整执行无报错
- [ ] 重复执行后 MySQL/Qdrant/ES 数据量不变（幂等）
- [ ] 指标相关字段正确关联（column_metric）
