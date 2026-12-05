# Spec: H1 密钥治理与执行留痕

## 需求 1 · 目录内零明文密钥

**Given** 项目目录 `E:\学习\智数`
**When** 执行 `Get-ChildItem -Recurse -File | Where-Object { $_.FullName -notmatch '\\(\.venv|node_modules|npm-cache|npm-global|models)\\' } | Select-String -Pattern 'sk-[A-Za-z0-9]{20,}'`
**Then** 无任何命中（`.env.example` 的占位符 `sk-your-key-here` 除外）

**Given** 未设置 `DEEPSEEK_API_KEY`
**When** 调用 `get_llm()`
**Then** 抛出 `RuntimeError`，消息包含环境变量名与 PowerShell 设置示例

**Given** 已设置 `DEEPSEEK_API_KEY`
**When** 运行单条 E2E
**Then** 正常返回，不出现配置类错误

## 需求 2 · 配置引用契约

- `conf/app_config.yaml` 的 `llm.api_key` 值必须是 `${oc.env:DEEPSEEK_API_KEY,""}`，不得是字面量
- `app_config.py` 的数据类结构不变（仍为 `api_key: str`）
- 校验位置固定在 `app/agent/llm.py::get_llm()`，不在配置加载层做

## 需求 3 · `.env` 契约

- `.env` 被 `.gitignore` 忽略，`.env.example` 保留
- README「启动前准备」必须给出两种方式：PowerShell 环境变量、`uv run --env-file .env`

## 需求 4 · 执行留痕

- 变更目录下存在 `progress.md`，按任务逐条记录：日期 / 任务编号 / 改动文件 / 验证命令 / 输出摘要
- `tasks.md` 中任何 `[x]` 必须有对应 progress 条目
- 任务开始前记录「改前状态」（关键配置的旧值），确保可人工还原

## 验收标准

- [ ] 全目录扫描无真实 key
- [ ] 缺 key 报错可读、有中文指引
- [ ] 设置 key 后 E2E 正常
- [ ] progress.md 有 T1 的完整记录
