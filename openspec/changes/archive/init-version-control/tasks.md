# Tasks: 版本控制初始化（T1–T3）
> 状态标记：[x] 已完成 · [ ] 待办
## T1 · 忽略规则与仓库初始化
1. 在 E:\学习\智数 新建根 .gitignore（内容见 specs/v1-repo-hygiene.md）
2. git init -b main
**验收**
- [x] git check-ignore --no-index -v models 有输出
- [x] git check-ignore --no-index -v npm-cache 有输出
## T2 · 首次提交（含一次事故修复）
1. git add -A
2. 关卡：git ls-files | Select-String 'models/|npm-cache|node_modules|\.venv' 必须无输出
3. git commit -m "chore(repo): 初始化仓库（openspec 规格 + data-lx-agent + frontend）"
4. 首次执行时因 .gitignore 缺失导致 1.5 GB 误纳入，按 design.md「事故复盘」修正：
git rm -r --cached . → git add -A → git commit --amend
→ git reflog expire --expire=now --all → git gc --prune=now
**验收**
- [x] (git ls-files).Count = 236
- [x] git count-objects -vH 的 size-pack = 5.97 MiB
- [x] git grep -n -I -E 'sk-[A-Za-z0-9]{20,}' HEAD 无输出
## T3 · 远端关联与推送
1. git remote add origin git@gitee.com:kunhuakk/data-lx-agent.git
2. git push -u origin main
3. Gitee 仓库设置 → 默认分支改为 main
**验收**
- [x] git remote -v 为 SSH 地址，无凭据
- [x] git log --oneline 显示 (HEAD -> main, origin/main) 576e0e1
- [x] Gitee 仓库首页能正常显示代码（默认分支已设为 main）
## DoD
- [x] proposal 验收总纲 5 条满足
- [x] 事故复盘已写入 design.md
