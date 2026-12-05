"""关键词抽取节点（约束 L5：纯函数，无副作用）

使用 jieba TF-IDF 从用户问题中抽取关键词，供后续三路召回使用。
"""

import jieba.analyse
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger

# 允许保留的词性（名词/动词/形容词/英文/成语/固定短语等）
_ALLOW_POS = (
    "n",     # 普通名词
    "nr",    # 人名
    "ns",    # 地名
    "nt",    # 机构团体名
    "nz",    # 其他专有名词
    "v",     # 动词
    "vn",    # 名动词
    "a",     # 形容词
    "an",    # 名形词
    "eng",   # 英文
    "i",     # 成语
    "l",     # 常用固定短语
)


async def extract_keywords(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """抽取用户问题的关键词。"""
    writer = runtime.stream_writer
    writer({"stage": "提取查询关键词"})

    query = state["query"]

    # jieba TF-IDF 关键词抽取
    extracted = jieba.analyse.extract_tags(query, allowPOS=_ALLOW_POS)

    # 合并原始问题并去重，避免关键词丢失
    keywords = list(set(extracted + [query]))

    logger.info("抽取关键字：{}", keywords)
    return {"keywords": keywords}
