# Spec: T3 配置加载

## 目标

建立基于 OmegaConf 的配置管理系统，定义 `app_config.yaml` 的参数结构，为后续各客户端与业务模块提供统一的配置读取入口。

## 需求

### 1. 配置文件

`conf/app_config.yaml` 包含以下全部参数（与文档 4.2 节一致）：

```yaml
logging:
  file:
    enable: true
    level: INFO
    path: logs
    rotation: "10 MB"
    retention: "7 days"
  console:
    enable: true
    level: INFO

db_meta:          # 元数据中心
  host: localhost
  port: 3306
  user: root
  password: 123456
  database: meta

db_dw:            # 模拟数仓（只读）
  host: localhost
  port: 3306
  user: root
  password: 123456
  database: dw

qdrant:
  host: localhost
  port: 6333
  embedding_size: 1024

embedding:
  model: BAAI/bge-large-zh-v1.5
  model_path: E:/学习/智数/models/BAAI/bge-large-zh-v1___5

es:
  host: localhost
  port: 9200
  index_name: data_agent
```

### 2. 配置结构定义（app/conf/app_config.py）

- 使用 OmegaConf 的 Structured Config（`@dataclass` + `omegaconf.DictConfig`）定义类型约束模板。
- 定义配置实体类，至少包含：`LoggingConfig`、`DBConfig`、`QdrantConfig`、`EmbeddingConfig`、`ESConfig`、顶层 `AppConfig`。
- 提供全局单例 `app_config`，在模块导入时完成加载与合并。

### 3. 加载工具

- 定义配置路径（默认 `conf/app_config.yaml`）。
- **路径寻址强制约束**：必须使用 `pathlib.Path(__file__)` 定位配置文件路径，确保从任意工作目录执行脚本都能正确加载配置，而非依赖当前工作目录（cwd）的相对路径。
- 读取 YAML 数据 → 创建类型约束模板 → 合并模板与实际配置 → 转为强类型配置对象。
- 支持配置缺失/类型错误时抛出清晰异常（不静默失败）。

### 4. 安全约束

- 密码等敏感项在后续迭代应支持从环境变量覆盖（本任务至少预留扩展点，不硬编码到代码逻辑中）。

## 验收标准

**Given** `conf/app_config.yaml` 存在

**When** 导入 `app.conf.app_config` 并访问 `app_config`

**Then**
- [ ] `app_config.db_meta.database == "meta"`
- [ ] `app_config.db_dw.database == "dw"`
- [ ] `app_config.qdrant.embedding_size == 1024`
- [ ] `app_config.embedding.model == "BAAI/bge-large-zh-v1.5"`
- [ ] `app_config.embedding.model_path` 指向本地模型目录且路径存在
- [ ] `app_config.es.index_name == "data_agent"`
- [ ] 配置对象为强类型（`OmegaConf` 合并后可通过属性访问，类型与模板一致）

**When** 传入一个类型错误的配置（如 `port: "abc"`）

**Then**
- [ ] 抛出明确的校验异常，而非静默接受

**When** 从项目根目录以外的任意目录（如 `data-lx-agent/app/scripts/` 或系统临时目录）执行加载配置的脚本

**Then**
- [ ] 仍能正确加载 `conf/app_config.yaml`（配置路径基于 `pathlib.Path(__file__)` 定位，与 cwd 无关）

---

## 明确不在本任务范围

- 不实现日志初始化（由 T4 交付）
- 不实现 `meta_config.yaml`（知识库同步配置，属业务层，后续任务交付）
