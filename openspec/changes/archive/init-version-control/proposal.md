# Proposal: 版本控制初始化（init-version-control）
## Why
项目此前没有 git 仓库：改动不可回溯、无备份；后续 eval-baseline 需要"改动前后对比"，
没有版本控制就无法复现历史基线。
## What
| 编号 | 内容 |
|---|---|
| T1 | 根 .gitignore + 仓库初始化 |
| T2 | 首次提交（含一次误纳入大文件的修复） |
| T3 | 远端关联、推送与默认分支 |
## 约束（V1–V4）
### V1 · 大文件零入库
models/（1.2 GB 模型）、npm-cache/（309 MB）、node_modules/、.venv/ 一律不得进入历史。
### V2 · 密钥零明文
.env 与 .env.* 被忽略，仅 .env.example 入库；提交内容不得出现 sk- 真实密钥。
### V3 · 首个提交即基线
首个提交必须干净（不含垃圾对象与临时脚本），发现误纳入用 amend 修正，不制造补救提交。
### V4 · 远端不含凭据
远端使用 SSH 地址；禁止 https://用户名:令牌@host 形式（会把令牌写进 .git/config）。
## 不在范围内
CI/CD、Git LFS、.gitattributes 换行策略、公开仓库（当前为私有）
## 验收总纲
```text
1. git ls-files 无 models/ npm-cache/ node_modules/ .venv/
2. 提交内容扫描 sk-[A-Za-z0-9]{20,} 无命中
3. git count-objects -vH 的 size-pack < 10 MB
4. origin 为 git@gitee.com:kunhuakk/data-lx-agent.git（无凭据）
5. Gitee 默认分支为 main
```
