# Tasks

## 1. 值归一化

- [x] 1.1 `run_eval.py` 新增 `store_id → store_name` 映射加载
      来源 `SELECT store_id, store_name FROM dw.dim_store`，模块级缓存
      读取失败 → 返回空映射 + logger.warning（不抛异常）
- [x] 1.2 新增递归归一化函数 `_canon(obj)`：
      标量 → 查映射，命中则替换；未命中原样
      list / tuple / dict → 逐元素/逐值递归
- [x] 1.3 在 `_judge` 分派前对 `expected` 与 `actual` 各调一次 `_canon`

## 2. known_fail 期限

- [x] 2.1 `tests/test_known_fail_reason.py` 增加：`known_fail: true` 必须有
      非空 `known_fail_review_by`，缺失 → FAIL
      另加 `test_review_by_format`：必须匹配 `^\d{4}-\d{2}-\d{2}$`
      （到期检查是字符串比较，只在补零格式下等价于日期比较）
- [x] 2.2 C13 补 `known_fail_review_by: "2027-03-15"`（隔离后 3 个月）
      说明：不用过去日期。今天隔离、复核期却是 11 个月前，
      逻辑自相矛盾，且警告会立刻变成每次必打的噪音。
      验收 3.4 需要过期样本时，临时改成一个过去日期，验完即改回。
- [x] 2.3 在**门禁段之前**（不受 --only 过滤的那一层）检查：
      读全部 cases，任一 known_fail 的 review_by 早于今天 → 打印
      `⚠️ known_fail 已到期未复核：C13（review_by ...）`
      **不阻断门禁，但必须打印**
      理由：`_print_report` 拿到的 records 已被 --only 过滤，
      放在那里会导致"只跑部分用例时，其它到期项不提示"。
      到期复核是跨用例的健康检查，应放在全集视角。

## 3. 验收

- [x] 3.1 `--runs 3 --only C01`，贴归一化前后的轮次对比
- [x] 3.2 `--only C08` 结果不变
- [x] 3.3 阳性对照：把 actual 里的编号改成另一家店的编号 → 必须仍 FAIL
- [x] 3.4 review_by 到期警告实测：
      临时把 C13 的 review_by 改成过去日期 → 跑一次 → 应打印到期警告
      **验完必须复原**，并 grep 确认：
        grep known_fail_review_by eval/cases_chain.yaml
        → 必须是 2027-03-15
      若忘了复原，C13 会带着过去日期进 archive，以后每次评测都打噪音警告
- [x] 3.5 pytest / 探针七条 / 自检
- [x] 3.6 同步 AGENTS.md 的单测条数（若新增测试）
