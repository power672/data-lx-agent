# Tasks

## 1. 声明

- [x] 1.1 `conf/grain.yaml` 14 张表各加 `non_additive` 字段
- [x] 1.2 `tests/test_grain_non_additive.py::test_all_tables_declared`
      14 张表都必须有 non_additive 字段（可为空列表），缺失即 FAIL

## 2. 检测

- [x] 2.1 `fanout_guard.py` 新增 `_detect_non_additive_sum(ast) -> list[str]`
- [x] 2.2 `tests/test_non_additive_guard.py`，7 条（①–⑥ + ⑦ 全唯一键 JOIN 仍命中）

## 3. 接入

- [x] 3.1 `validate_sql` 把两类警告合并返回

## 4. 验收

- [x] 4.1 target_achievement 正确 gold（子查询先聚合）实跑得 95.31%
- [x] 4.2 错写法被 validate_sql 拒绝
- [x] 4.3 29 条 gold_sql 零误杀（28/29，C07 无 gold_sql）
- [x] 4.4 pytest / 探针七条 / 自检
- [x] 4.5 写 verification.md
