"""Embedding 客户端管理器

使用 langchain_huggingface 的 HuggingFaceEmbeddings 在代码中直接加载本地模型，
不依赖 TEI 服务。模型惰性加载，首次使用时初始化。
"""

from typing import Optional

from langchain_huggingface import HuggingFaceEmbeddings

from app.conf.app_config import EmbeddingConfig


class EmbeddedClientManager:
    def __init__(self, config: EmbeddingConfig):
        self.config = config
        self.client: Optional[HuggingFaceEmbeddings] = None

    def init(self):
        """惰性加载本地 Embedding 模型。"""
        self.client = HuggingFaceEmbeddings(
            model_name=self.config.model_path,
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )

    def get_client(self) -> HuggingFaceEmbeddings:
        """获取客户端实例，未初始化时自动初始化。"""
        if self.client is None:
            self.init()
        return self.client
