# Design: 版本控制初始化
## 决策
### D1 · 仓库根为 E:\学习\智数（含 openspec 与 data-lx-agent）
规格与代码必须同版本演进；拆两个仓库会导致「规格在 A、代码在 B」的版本错配。
### D2 · 先私有，暂不公开
根目录含教学文档《大模型项目之数仓灵犀.md》（265 KB），公开即等于发布他人材料，存在版权风险。
### D3 · 仅 SSH，不用 HTTPS + 令牌
HTTPS 令牌若写进 remote URL 会落进 .git/config；SSH 一次配置长期免密。
### D4 · 误纳入大文件后用 amend，而不是补新提交
首次提交尚未推送成功，amend 可保持历史只有一个干净提交；若补一个「删除大文件」的提交，1.5 GB 仍会永久留在历史里。
## 事故复盘：首次提交误纳入 1.5 GB 对象
- 现象：push 时显示 129 MiB / 2222 对象，远超预估的 8.7 MB
- 根因：根目录 .gitignore 未创建就执行了 git add -A，models/ 与 npm-cache/ 被纳入
- 修复：git rm -r --cached . → 建 .gitignore → git add -A → git commit --amend
→ git reflog expire --expire=now --all → git gc --prune=now
- 结果：273 对象 / 5.97 MiB
- 教训一：git gc --prune=now 不会删除 reflog 仍引用的对象，必须先 expire reflog
- 教训二：git check-ignore 默认跳过已跟踪文件，验证忽略规则要用 --no-index
- 教训三：首推前先算体积，别等 push 卡在 10% 才发现
## 风险矩阵
| 风险 | 概率 | 影响 | 缓解 |
|---|---|---|---|
| 误提交大文件 | 中 | 高 | 提交前跑关卡命令 |
| 密钥入库 | 低 | 高 | .env 忽略 + 提交前 grep |
| 令牌写进 remote | 中 | 中 | 只使用 SSH 地址 |
