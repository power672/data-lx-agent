# T10 · 同步脚本入口（build_meta_knowledge.py）

## 目标

提供命令行入口，接受配置路径参数，调用 MetaKnowledgeService.build。

## 契约

```bash
python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml
```

- argparse 解析 `-c / --conf`（必填），传入配置路径
- 初始化客户端 → 组装 repository → 组装 service → 调用 `build(config_path)` → 释放资源

## 资源管理

- 复用全局客户端单例（meta/dw mysql、qdrant、es、embedding）
- `async with session_factory()` 管理 session
- 结束时 close 各客户端

## 验收标准

- [ ] `-c` 参数必填校验
- [ ] 脚本可重复运行（幂等）
- [ ] 结束后资源正常释放
