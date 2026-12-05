# Spec: V1 仓库卫生与忽略规则
## 必须忽略的目录
| 路径 | 体积 | 原因 |
|---|---|---|
| models/ | 1.2 GB | 本地 BGE 模型，可重新下载 |
| npm-cache/ | 309 MB | npm 缓存 |
| npm-global/ | - | npm 全局目录 |
| node_modules/ | - | 前端依赖，package-lock 可还原 |
| .venv/ | - | Python 虚拟环境 |
| logs/ *.log | - | 运行日志 |
| dist/ | - | 构建产物 |
| .env .env.* | - | 密钥 |
## 密钥规则
- .env 不得入库，仅 .env.example（占位符）入库
- 提交前扫描必须无输出：git grep -n -I -E 'sk-[A-Za-z0-9]{20,}' HEAD
## 提交规范
type(scope): 中文摘要，type ∈ feat/fix/chore/docs/refactor
## 远端规范
- SSH 地址：git@gitee.com:kunhuakk/data-lx-agent.git
- 默认分支 main
- remote URL 中不得出现账号或令牌
## 验收标准
- [ ] git ls-files 无上表所列目录
- [ ] 提交内容无真实密钥
- [ ] size-pack < 10 MB
- [ ] remote -v 为 SSH 且无凭据
