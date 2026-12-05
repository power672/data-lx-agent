# Spec: H2 dw 只读账号（约束 A3 落地）

## 需求 1 · 独立只读账号

**Given** MySQL 容器已启动
**When** 执行 `02-dw-reader.sql`
**Then** 存在账号 `dw_reader`，持有 `dw.*` 的 `SELECT`，不持有任何写权限

**Given** `dw_reader` 已创建
**When** 执行 `INSERT / UPDATE / DELETE / CREATE TABLE / DROP`
**Then** 数据库返回 `1142 (42000) command denied`

## 需求 2 · 应用侧切换

- `conf/app_config.yaml` 的 `db_dw.user` = `dw_reader`
- `db_meta.user` 保持 root（构建脚本需 truncate / insert）
- 任何代码不得硬编码 root 连接 dw

## 需求 3 · 双层防御保留

- 应用层白名单 `sql_utils.is_readonly_sql` 不得删除或旁路
- `validate_sql` 仍走 EXPLAIN
- 两层防御的失效互不依赖：应用层漏拦时数据库层仍拒绝

## 需求 4 · 初始化脚本可重放

- `mysql/init/02-dw-reader.sql` 使用 `CREATE USER IF NOT EXISTS`，可重复执行
- 文件按字母序在 `mysql-init.sql` 之后执行（`02-` 前缀保证顺序）

## 验收标准

- [ ] `SELECT COUNT(*) FROM dim_region` 用 `dw_reader` 正常返回
- [ ] `INSERT` 返回 1142
- [ ] `test_agent_e2e.py` 6 个问题全部通过
- [ ] 服务日志中 dw 连接用户为 `dw_reader`

## 已知限制

- Docker 的 `/docker-entrypoint-initdb.d` 仅在数据目录为空时执行；已有容器必须手动执行一次脚本
