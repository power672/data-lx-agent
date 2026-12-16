# Tasks

## 1. 模板

- [x] 1.1 读 `add_extra_context.py` 的 `_time_section`，确认现有输出
- [x] 1.2 改为始终输出，内容含三种 key 的类型与示例
- [x] 1.3 命中 `time_range` 时追加具体范围（保留现有行为）

## 2. 验收

- [x] 2.1 贴出改后的 `_time_section` 输出（一段完整文本）
- [x] 2.2 C26 `--runs 5` → 5/5
- [x] 2.3 "上周"类用例仍正常（C10）→ 3/3
- [x] 2.4 全量 `--runs 3`，记录结果 → 28/28，GATE PASS
- [x] 2.5 pytest / 探针七条 / 自检
- [x] 2.6 写 verification.md
