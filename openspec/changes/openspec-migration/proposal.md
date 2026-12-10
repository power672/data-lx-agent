# 提案：迁移到 OpenSpec 标准目录结构

## 1. 为什么

openspec validate 无法解析我们的文档：基线是 specs/<name>.md 平铺文件，
官方要求 specs/<capability>/spec.md。导致工具无法校验、archive 无法自动合并 delta，
已实际造成 1 次漏合并（semantic-slots）。

## 2. 做什么

- 8 份现有基线迁为 specs/<name>/spec.md（内容一字不改）
- 补齐第 9 份 semantic-slots 基线
- 更新 3 处路径引用
- 归档的 45 个历史 delta 文件不动

## 3. 不做

不改基线正文、不动 archive、不改代码。

## 4. 验收

openspec list --specs 能看到 9 个能力；git diff --diff-filter=M openspec/specs 为空。
