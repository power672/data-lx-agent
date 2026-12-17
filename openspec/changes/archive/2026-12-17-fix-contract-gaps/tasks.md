# Tasks

修 3 条契约违约（缺口 #2 跨域 / #3 越权用例口径 / #4 request_id 无测试）。
#1 已定暂不处理，#5 成本最高另开变更。

## 1. 建变更骨架

- [x] 1.1 `.openspec.yaml`：`schema: spec-driven`，**不写** `skip_specs`
      ——本变更有真 delta（改 `org-scope-auth` 的「越权用例」），归档时要合进基线。

- [x] 1.2 `proposal.md`：Why 三要点 + 「形态 6/7 已实现但未覆盖」的区分

- [x] 1.3 `specs/org-scope-auth/spec.md`：`## MODIFIED Requirements` 一条
      ⚠️ requirement 标题与两个 Scenario 名必须与基线逐字一致，否则报 "omits scenario"。

## 2. 基线 delta（缺口 #3）

- [x] 2.1 正文改为「SHALL 覆盖下列 10 种形态，每种至少一个用例」
      原句是「SHALL 全部被拦截或限域，10 条无一例外」——把条数写成了契约。

- [x] 2.2 保留完整 10 形态表与两个 Scenario（「跨区提问」「子查询绕行」）

- [x] 2.3 `openspec validate fix-contract-gaps` → valid
      唯一的 WARNING 是 requirement 正文 584 字符（>500），与基线同性质；
      该阈值靠 Scenario 拆分才能满足，本次不改结构。

## 3. CORS 环境分支（缺口 #2）

- [x] 3.1 `main.py`：默认白名单 `localhost:5173` / `127.0.0.1:5173`

- [x] 3.2 `APP_CORS_ORIGINS` 覆盖：`*` 需显式声明，逗号分隔多来源

- [x] 3.3 三种取值实测：默认 → 两条本地；`*` → 通配；`a,b` → 两条

## 4. request_id 回写（缺口 #4）

- [x] 4.1 `main.py`：`response.headers["X-Request-ID"] = request_id`

- [x] 4.2 `tests/test_request_id.py` 2 条
      ① `test_request_id_in_response_header`（存在 + 合法 UUID）
      ② `test_request_id_unique_per_request`（两次不同）

- [x] 4.3 负向验证两条测试各自的判别力
      不回写 → 两条全红；id 提成模块级常量但照常回写 → 只有 ② 红
      （证明 ② 不是 ① 的重复）

## 5. 文档同步

- [x] 5.1 `roadmap/11` 契约违约表 #2 / #3 / #4 三行处置改为「✅ 已修」
      #3 的「实现现状」补逐条比对结果

- [x] 5.2 `AGENTS.md` 守卫单测 167 → 169（新增 2 条；探针⑥ 会校验）

## 6. 验收

- [x] 6.1 `openspec validate fix-contract-gaps` → valid
- [x] 6.2 `openspec validate --specs` → 9 passed
- [x] 6.3 `pytest tests/ -q` → 169 passed
- [x] 6.4 `check_contracts.py` 七条 → PASS
