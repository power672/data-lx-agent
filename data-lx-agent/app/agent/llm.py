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

# LLM 单次请求的 HTTP 层超时（秒）。
#
# 为什么必须设（2026-12-29）：`ChatOpenAI.request_timeout` 默认 None =
# **无限等待**。唯一兜底是 query_service._TOTAL_TIMEOUT = 180（整次查询的
# wall-clock 上限），粒度太粗——一次端点抖动就把 180 秒全烧光，那条用例既没
# 答案也没诊断，只留一行 outcome=timeout。实测 C18/C40 各有一轮这样：
# 审计 sql_hash=null，SQL 从未生成，卡在 filter_table 的 LLM 调用上 175 秒。
#
# 为什么是 90（三条约束夹出来的区间）：
#   ① 不能误杀慢但正常的调用：历史 generate_sql 有 71s、correct_sql 有 44s 的
#      正常调用 → 必须 > 71；
#   ② 不能超过进程总预算 180 → 必须 < 180，否则护栏永不触发；
#   ③ 要给后续节点留余量：本链正常 P50 27.5s / P90 60.3s，90s 用掉一半预算，
#      剩 90s ≥ P90，后续节点跑得完。
# 71 < 90 < 180，且 90 恰是 180 的一半，是这三条的交点。
LLM_REQUEST_TIMEOUT_S = 90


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
        # 让 HTTP 层自己超时，而不是等 180 秒的进程级兜底。见上方常量注释。
        "request_timeout": LLM_REQUEST_TIMEOUT_S,
        # ⚠️ 必须显式设 0：不传时 `max_retries=None`，OpenAI SDK 的默认值是
        # **重试 2 次**（= 共 3 次尝试）。实测（2026-12-29）：request_timeout=5
        # 对着一个永不响应的端点，实际 16.5 秒才抛 OpenAITimeoutError
        # （3 × 5s + 指数退避）。换算到 90 秒就是 **约 270 秒**，
        # 比 180 秒的进程总预算还长——护栏会彻底失效，退化成原来那个
        # 「烧满 180 秒、整轮无结果」的状态。
        #
        # 而且重试本身就是错的方向：端点抖动时连试 3 次只会把一次抖动放大成
        # 三倍耗时。超时要**快速失败**，让上游（节点降级 / 评测 DEGRADED）
        # 拿到确定的信息，而不是「多试几次总有一次成」。
        "max_retries": 0,
    }
    # base_url 非空才指定 provider：空串时既不传 model_provider 也不传
    # base_url，让 init_chat_model 回到「按模型名推断」的老路径。
    # 传 model_provider="" 会被当成未知 provider 直接报错。
    if app_config.llm.base_url:
        kwargs["model_provider"] = "openai"
        kwargs["base_url"] = app_config.llm.base_url

    return init_chat_model(**kwargs)
