"""LLM 工厂（约束 L2：依赖注入，测试可替换 Fake LLM）

真实调用由调用方在组装 DataAgentContext 时通过 get_llm() 创建；
集成测试时用 FakeListChatModel 替代，不触发真实模型调用。

provider 不写死：由 conf/app_config.yaml 的 llm 段决定。
- LLM_BASE_URL 非空 → 按 OpenAI 兼容协议直连该地址（可指向任何
  兼容 /v1/chat/completions 的服务，如 DeepSeek、vLLM、OneAPI 网关）
- LLM_BASE_URL 为空 → 交给 init_chat_model 按模型名推断，保持原有行为不变
"""

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.conf.app_config import app_config


def get_llm() -> BaseChatModel:
    """创建 LLM 实例；缺少 API Key 时快速失败（不降级、不静默）。"""
    if not app_config.llm.api_key:
        raise RuntimeError(
            "未设置 LLM_API_KEY 环境变量，无法初始化 LLM。\n"
            "PowerShell: $env:LLM_API_KEY=\"sk-...\"\n"
            "或使用 .env：uv run --env-file .env python ..."
        )

    kwargs = {
        "model": app_config.llm.model_name,
        "api_key": app_config.llm.api_key,
        "temperature": 0,
    }
    # base_url 非空才指定 provider：空串时既不传 model_provider 也不传
    # base_url，让 init_chat_model 回到「按模型名推断」的老路径。
    # 传 model_provider="" 会被当成未知 provider 直接报错。
    if app_config.llm.base_url:
        kwargs["model_provider"] = "openai"
        kwargs["base_url"] = app_config.llm.base_url

    return init_chat_model(**kwargs)
