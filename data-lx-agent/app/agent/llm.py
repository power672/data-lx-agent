"""LLM 工厂（约束 L2：依赖注入，测试可替换 Fake LLM）

真实调用由调用方在组装 DataAgentContext 时通过 get_llm() 创建；
集成测试时用 FakeListChatModel 替代，不触发真实 DeepSeek 调用。
"""

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.conf.app_config import app_config


def get_llm() -> BaseChatModel:
    """创建 DeepSeek LLM 实例；缺少 API Key 时快速失败。"""
    if not app_config.llm.api_key:
        raise RuntimeError(
            "未设置 DEEPSEEK_API_KEY 环境变量，无法初始化 LLM。\n"
            "PowerShell: $env:DEEPSEEK_API_KEY=\"sk-...\"\n"
            "或使用 .env：uv run --env-file .env python ..."
        )
    return init_chat_model(
        model=app_config.llm.model_name,
        api_key=app_config.llm.api_key,
        temperature=0,
    )
