"""配置加载模块

使用 OmegaConf.structured 合并类型约束模板与实际 YAML 配置，
导出强类型的全局单例 app_config。

路径寻址：使用 pathlib.Path(__file__).parents[2] 定位配置文件，
确保从任意工作目录执行脚本都能正确加载。
"""

from dataclasses import dataclass
from pathlib import Path

from omegaconf import OmegaConf


# 日志配置
@dataclass
class FileConfig:
    enable: bool
    level: str
    path: str
    rotation: str
    retention: str


@dataclass
class ConsoleConfig:
    enable: bool
    level: str


@dataclass
class LoggingConfig:
    file: FileConfig
    console: ConsoleConfig


# 数据库配置
@dataclass
class DBConfig:
    host: str
    port: int
    user: str
    password: str
    database: str


@dataclass
class QdrantConfig:
    host: str
    port: int
    embedding_size: int


@dataclass
class EmbeddingConfig:
    model: str
    model_path: str


@dataclass
class ESConfig:
    host: str
    port: int
    index_name: str


@dataclass
class LLMConfig:
    model_name: str
    api_key: str
    # 空串 = 未配置，走 langchain 默认 provider 推断；非空 = OpenAI 兼容接口
    base_url: str = ""


@dataclass
class AuthConfig:
    jwt_secret: str


@dataclass
class AppConfig:
    logging: LoggingConfig
    db_meta: DBConfig
    db_dw: DBConfig
    db_dw_admin: DBConfig
    db_chat: DBConfig
    qdrant: QdrantConfig
    embedding: EmbeddingConfig
    es: ESConfig
    llm: LLMConfig
    auth: AuthConfig


# 配置文件路径：基于本文件定位，与当前工作目录无关
config_file = Path(__file__).parents[2] / "conf" / "app_config.yaml"

# 加载 YAML 配置
content = OmegaConf.load(config_file)

# 创建类型约束模板
schema = OmegaConf.structured(AppConfig)

# 合并模板与实际配置，转为强类型对象
app_config: AppConfig = OmegaConf.to_object(OmegaConf.merge(schema, content))
