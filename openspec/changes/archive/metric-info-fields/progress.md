# 执行进度：metric-info-fields（B3）

> 执行者：WorkBuddy（实现方）　执行日期：2026-12-09
> 说明：本文件原先不存在（`Test-Path` 为 False），故此处为新建，「追加」即从 T6 起记录。
> 范围：只改 `data-lx-agent/app/**` 的 6 个声明文件；`app/agent/nodes/**` 零改动。

## T6 meta_config.MetricConfig

- 改动：`data-lx-agent/app/conf/meta_config.py:7`（`from dataclasses import dataclass, field`）、`:34-42`（`MetricConfig` 追加 7 个可选字段，原有 4 字段不动）
- 命令：
```
cd data-lx-agent
uv run python -c "
from omegaconf import OmegaConf
from app.conf.meta_config import MetaConfig

content = OmegaConf.load('conf/meta_config.yaml')
cfg = OmegaConf.to_object(OmegaConf.merge(OmegaConf.structured(MetaConfig), content))
print('type=', type(cfg).__name__, 'tables=', len(cfg.tables), 'metrics=', len(cfg.metrics))
for m in cfg.metrics:
    print(m.name, '| enabled=', m.enabled, '| version=', m.version, '| formula=', m.formula, '| unit=', m.unit, '| effective_from=', m.effective_from, '| visible_roles=', m.visible_roles, '| disabled_reason=', m.disabled_reason)
"
```
- 输出：
```
type= MetaConfig tables= 7 metrics= 6
GMV | enabled= True | version= 1 | formula= None | unit= None | effective_from= None | visible_roles= [] | disabled_reason= None
AOV | enabled= True | version= 1 | formula= None | unit= None | effective_from= None | visible_roles= [] | disabled_reason= None
total_orders | enabled= True | version= 1 | formula= None | unit= None | effective_from= None | visible_roles= [] | disabled_reason= None
customer_count | enabled= True | version= 1 | formula= None | unit= None | effective_from= None | visible_roles= [] | disabled_reason= None
repurchase_rate | enabled= True | version= 1 | formula= None | unit= None | effective_from= None | visible_roles= [] | disabled_reason= None
category_penetration | enabled= True | version= 1 | formula= None | unit= None | effective_from= None | visible_roles= [] | disabled_reason= None
```
- 结果：符合（旧 YAML 不带新键，6 个指标全部走默认值，未报错）
- 附：`effective_from` 类型定为 `Optional[str]`（OmegaConf 拒绝 `date` 注解：`ValidationError Unexpected type annotation: date`），由 T8 在构造实体时显式转换

## T7 _save_metric_info_to_qdrant 过滤停用指标

- 改动：`data-lx-agent/app/services/meta_knowledge_service.py:305-309`（循环内跳过 `not metric_info.enabled`；MySQL 写入路径 `_save_metric_info_to_meta_db` 不加过滤）
- 命令 1（全量重建，**失败**——环境阻塞，见 T7-附注）：
```
uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml
```
- 输出 1：
```
2026-12-09 13:19:59.358 | INFO ... __main__:main:88 - 开始构建元数据知识库，配置：E:\学习\智数\data-lx-agent\conf\meta_config.yaml
2026-12-09 13:20:05.949 | INFO ... _save_table_info_to_meta_db:96 - 读取 dw 库字段示例值（LIMIT 100）
    raise exc.NoSuchTableError(full_name) from e
sqlalchemy.exc.NoSuchTableError: `dim_region`
```
```
$ docker exec -i data-lx-mysql mysql -uroot -p123456 -N -e "SELECT table_name FROM information_schema.tables WHERE table_schema='dw' ORDER BY table_name;"
ads_store_month ads_store_week dim_channel dim_date dim_member dim_org
dim_product dim_store dws_store_cate_day dws_store_day fact_order
fact_order_line fact_target snapshot_inventory
```
```
事务回滚后 meta 未被破坏：6	6
```
- 命令 2（隔离验证：直接调 `_save_metric_info_to_qdrant`，配置仍从 `conf/meta_config.yaml` 加载，走真实 Qdrant + 真实 embedding）：
```
uv run python - <<'PY'
import asyncio
from pathlib import Path
from app.clients import qdrant_client_manager, embedding_client_manager
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository
from app.services.meta_knowledge_service import MetaKnowledgeService
from app.repositories.mysql.meta.models.metric_info_mysql import MetricInfoMySQL

COLLECTION = "data-lx-agent-metric"


def build_infos(cfg, disabled=()):
    return [
        MetricInfoMySQL(
            id=m.name, name=m.name, description=m.description,
            relevant_columns=m.relevant_columns, alias=m.alias,
            formula=m.formula, unit=m.unit,
            enabled=0 if m.name in disabled else 1,
            version=m.version, effective_from=m.effective_from,
            visible_roles=",".join(m.visible_roles) if m.visible_roles else None,
            disabled_reason=m.disabled_reason,
        )
        for m in cfg.metrics
    ]


async def main():
    qdrant_client_manager.init()
    embedding_client_manager.init()
    repo = MetricQdrantRepository(qdrant_client_manager.client)
    service = MetaKnowledgeService(None, None, embedding_client_manager.get_client(), None, None, repo)
    cfg = service._load_config(Path("conf/meta_config.yaml"))

    for label, disabled in (("全启用", set()), ("AOV 停用", {"AOV"}), ("恢复全启用", set())):
        infos = build_infos(cfg, disabled)
        await service._save_metric_info_to_qdrant(infos)
        count = (await repo.client.get_collection(COLLECTION)).points_count
        print(f"[{label}] 传入 {len(infos)} 个指标 -> Qdrant points_count = {count}")

    await qdrant_client_manager.close()

asyncio.run(main())
PY
```
- 输出 2：
```
2026-12-09 13:19:48.700 | INFO | ... app.services.meta_knowledge_service:_save_metric_info_to_qdrant:304 - 为指标构建向量索引（6 个向量）
[全启用] 传入 6 个指标 -> Qdrant points_count = 6
2026-12-09 13:19:48.938 | INFO | ... app.services.meta_knowledge_service:_save_metric_info_to_qdrant:293 - 跳过停用指标（不向量化）：AOV
2026-12-09 13:19:49.678 | INFO | ... app.services.meta_knowledge_service:_save_metric_info_to_qdrant:304 - 为指标构建向量索引（5 个向量）
[AOV 停用] 传入 6 个指标 -> Qdrant points_count = 5
2026-12-09 13:19:51.285 | INFO | ... app.services.meta_knowledge_service:_save_metric_info_to_qdrant:304 - 为指标构建向量索引（6 个向量）
[恢复全启用] 传入 6 个指标 -> Qdrant points_count = 6
```
- 结果：符合（6 → 5 → 6，停用项被日志确认跳过；测完恢复为 6）

### T7 附注 · 全量重建的环境阻塞

`conf/meta_config.yaml` 的 tables 段仍指向 M0 已删除的 `dim_region`，全量重建在 dw 反射阶段必然失败。该条属 `chain-knowledge-base`（M0-5）范围，本变更内不修；DoD 7「旧配置仍能重建」据此作废，改由上面的隔离验证替代。

## T8 _save_metric_info_to_meta_db 透传新字段 + date 显式转换

- 改动：`data-lx-agent/app/services/meta_knowledge_service.py:16`（`from datetime import date`）、`:44-46`（`_parse_date`：`date.fromisoformat(v) if v else None`）、`:266-274`（构造 `MetricInfoMySQL` 时透传 7 字段，`enabled=1 if metric.enabled else 0`、`visible_roles` 列表转 CSV、`effective_from=_parse_date(...)`）
- 临时 YAML（`.tmp_b3_metric.yaml`，用后已删）：
```
metrics:
  - name: TMP_DATE
    description: 临时用例：验证 effective_from 落库与读回类型
    relevant_columns: []
    alias: [ 临时日期 ]
    formula: "SUM(fact_order.order_amount)"
    unit: 元
    enabled: true
    version: 2
    effective_from: "2026-12-01"
    visible_roles: [ hq, region ]
    disabled_reason: null

  - name: TMP_OFF
    description: 临时用例：验证停用指标 enabled=0 与 disabled_reason
    relevant_columns: []
    alias: [ 临时停用 ]
    formula: null
    unit: null
    enabled: false
    version: 1
    effective_from: null
    visible_roles: []
    disabled_reason: 缺库存快照
```
- 命令 1（直接调 `_save_metric_info_to_meta_db`，不跑表段）：
```
uv run python - <<'PY'
import asyncio
from pathlib import Path
from app.clients import meta_mysql_client_manager
from app.repositories.mysql.meta.meta_mysql_repository import MetaMysqlRepository
from app.services.meta_knowledge_service import MetaKnowledgeService


async def main():
    meta_mysql_client_manager.init()
    async with meta_mysql_client_manager.session_factory() as session:
        repo = MetaMysqlRepository(session)
        service = MetaKnowledgeService(repo, None, None, None, None, None)
        cfg = service._load_config(Path(".tmp_b3_metric.yaml"))
        infos = await service._save_metric_info_to_meta_db(cfg)
        for i in infos:
            print(f"[写入] id={i.id} enabled={i.enabled} version={i.version} "
                  f"effective_from={i.effective_from!r} ({type(i.effective_from).__name__}) "
                  f"visible_roles={i.visible_roles!r} reason={i.disabled_reason!r}")
    await meta_mysql_client_manager.close()

asyncio.run(main())
PY
```
- 输出 1：
```
2026-12-09 13:21:55.186 | INFO | ... app.services.meta_knowledge_service:_save_metric_info_to_meta_db:290 - 保存指标信息到 meta 数据库（metric_info=2, column_metric=0）
[写入] id=TMP_DATE enabled=1 version=2 effective_from=datetime.date(2026, 12, 1) (date) visible_roles='hq,region' reason=None
[写入] id=TMP_OFF enabled=0 version=1 effective_from=None (NoneType) visible_roles=None reason='缺库存快照'
```
- 命令 2（查库）：
```
docker exec -i data-lx-mysql mysql -uroot -p123456 -e "SELECT id, enabled, version, formula, unit, effective_from, visible_roles, disabled_reason FROM meta.metric_info WHERE id IN ('TMP_DATE','TMP_OFF');"
```
- 输出 2：
```
id	enabled	version	formula	unit	effective_from	visible_roles	disabled_reason
TMP_DATE	1	2	SUM(fact_order.order_amount)	?	2026-12-01	hq,region	NULL
TMP_OFF	0	1	NULL	NULL	NULL	NULL	?????
```
- 命令 3（列类型）：
```
docker exec -i data-lx-mysql mysql -uroot -p123456 -N -e "SELECT column_name, data_type FROM information_schema.columns WHERE table_schema='meta' AND table_name='metric_info' AND column_name IN ('effective_from','enabled','version') ORDER BY column_name;"
```
- 输出 3：
```
effective_from	date
enabled	tinyint
version	int
```
- 命令 4（读回类型）：
```
uv run python - <<'PY'
import asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.conf.app_config import app_config
from app.repositories.mysql.meta.models.metric_info_mysql import MetricInfoMySQL
from app.repositories.mysql.meta.mappers.metric_info_mapper import to_model


async def main():
    c = app_config.db_meta
    url = f"mysql+asyncmy://{c.user}:{c.password}@{c.host}:{c.port}/{c.database}?charset=utf8mb4"
    engine = create_async_engine(url)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as s:
        rows = (await s.execute(
            select(MetricInfoMySQL).where(MetricInfoMySQL.id.in_(["TMP_DATE", "TMP_OFF"]))
        )).scalars().all()
        for row in rows:
            m = to_model(row)
            print(f"[to_model] id={m.id} enabled={m.enabled} version={m.version} "
                  f"unit={m.unit!r} reason={m.disabled_reason!r} roles={m.visible_roles!r}")
            print(f"           effective_from={m.effective_from!r} -> {type(m.effective_from)}")
    await engine.dispose()

asyncio.run(main())
PY
```
- 输出 4：
```
[to_model] id=TMP_DATE enabled=True version=2 unit='元' reason=None roles=['hq', 'region']
           effective_from=datetime.date(2026, 12, 1) -> <class 'datetime.date'>
[to_model] id=TMP_OFF enabled=False version=1 unit=None reason='缺库存快照' roles=[]
           effective_from=None -> <class 'NoneType'>
```
> 命令 2 输出里的 `?` / `?????` 是 Windows 控制台编码所致，实际存储为 `元` / `缺库存快照`（命令 4 读回为真值）。

- 命令 5（坏值 `2026/12/01`，临时 YAML `.tmp_b3_bad.yaml`）：
```
uv run python - <<'PY'
import asyncio
import traceback
from pathlib import Path
from app.clients import meta_mysql_client_manager
from app.repositories.mysql.meta.meta_mysql_repository import MetaMysqlRepository
from app.services.meta_knowledge_service import MetaKnowledgeService


async def main():
    meta_mysql_client_manager.init()
    async with meta_mysql_client_manager.session_factory() as session:
        repo = MetaMysqlRepository(session)
        service = MetaKnowledgeService(repo, None, None, None, None, None)
        cfg = service._load_config(Path(".tmp_b3_bad.yaml"))
        try:
            await service._save_metric_info_to_meta_db(cfg)
            print("[坏值] 未抛异常 —— 不符合预期")
        except ValueError as e:
            print("[坏值] 抛 ValueError：", repr(e))
            print("[坏值] traceback 末行：", traceback.format_exc().strip().splitlines()[-1])
    await meta_mysql_client_manager.close()

asyncio.run(main())
PY
```
- 输出 5：
```
[坏值] 抛 ValueError： ValueError("Invalid isoformat string: '2026/12/01'")
[坏值] traceback 末行： ValueError: Invalid isoformat string: '2026/12/01'
```
- 命令 6（清理）：
```
docker exec -i data-lx-mysql mysql -uroot -p123456 -e "DELETE FROM meta.metric_info WHERE id IN ('TMP_DATE','TMP_OFF');"
rm -f data-lx-agent/.tmp_b3_metric.yaml data-lx-agent/.tmp_b3_bad.yaml
```
- 输出 6：
```
临时文件:
ls: cannot access 'data-lx-agent/.tmp_b3_*': No such file or directory
--- 恢复后库状态 ---
6	6	6
AOV,category_penetration,customer_count,GMV,repurchase_rate,total_orders
```
- 结果：符合（入库 DATE、读回 `datetime.date`、停用项 enabled=0 且带 reason、坏值抛 ValueError 且未写库、临时物已清理）

## T9 验收汇总

- 命令 ①：
```
docker exec -i data-lx-mysql mysql -uroot -p123456 -N -e "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='meta' AND table_name='metric_info';"
```
- 输出 ①：`12`
- 命令 ②：
```
docker exec -i data-lx-mysql mysql -uroot -p123456 -N -e "SELECT COUNT(*),SUM(enabled=1),SUM(version=1) FROM meta.metric_info;"
```
- 输出 ②：`6	6	6`
- 命令 ③：
```
uv run --directory data-lx-agent python -m app.scripts.migrate_metric_info_fields
```
- 输出 ③：
```
[migrate] 新增 0 列：无
[migrate] 迁移前已存在 7 列：formula, unit, enabled, version, effective_from, visible_roles, disabled_reason
[migrate] 迁移后目标列 7/7 齐全
[migrate] 回填 0 行（UPDATE enabled/version 的 NULL 行）
[migrate] 表内共 6 行
[migrate] 完成：新增 0 列，7 列已存在，回填 0 行
```
- 命令 ④：
```
git diff --stat
git status --short
git status --short -- data-lx-agent/app/agent/nodes
git diff --stat -- data-lx-agent/app/agent/nodes
```
- 输出 ④：
```
 data-lx-agent/app/conf/meta_config.py                | 11 ++++++++++-
 data-lx-agent/app/services/meta_knowledge_service.py | 19 +++++++++++++++++++
 2 files changed, 29 insertions(+), 1 deletion(-)

 M data-lx-agent/app/conf/meta_config.py
 M data-lx-agent/app/services/meta_knowledge_service.py

nodes 专项：status=[]  diff=[]
```
- 结果：符合（12 列 / 6-6-6 / 幂等 / 改动仅在声明文件，`app/agent/nodes/**` 零改动）
