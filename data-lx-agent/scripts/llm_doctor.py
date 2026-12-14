#!/usr/bin/env python
"""模型端点体检（切换端点后、跑评测前的第一步）

一条命令回答三个问题：我在用哪个端点、通不通、多快。

    uv run --env-file .env python scripts/llm_doctor.py
    uv run --env-file .env.deepseek python scripts/llm_doctor.py

为什么需要它：

端点切换是"配置错了也不报错"的典型场景——`LLM_BASE_URL` 拼错、
`LLM_MODEL` 填了个不存在名字，`get_llm()` 都能正常返回对象，
直到第一次 invoke 才炸，而那时通常已经在评测跑到第 7 条。
本脚本把这次调用的代价提前到 2 秒。

输出约定：
- 绝不打印 key 值，只打印「已设置（长度 N）」或「未设置」。
  长度本身不是秘密（能被长度反推的 key 本来就不合格），
  而"长度对不对"能一眼看出是不是粘错了——比如复制了带引号的整行。
- 失败时打印异常类型与消息。异常消息里若真带了 key，属于 SDK 的问题；
  这里额外做一次脱敏兜底（见 _scrub）。
"""

import argparse
import sys
import time
from pathlib import Path

# 让脚本能 import app.*（sys.path[0] 是 scripts/，需上溯到项目根）
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.conf.app_config import app_config

# 提示词只要两个字：最小化 token 消耗，同时足以验证「模型真的在回话」
_PROMPT = "回复两个字：成功"


def _mask_key(key: str) -> str:
    """key 只暴露存在性与长度，绝不暴露值。"""
    if not key:
        return "未设置"
    return f"已设置（长度 {len(key)}）"


def _profile(base_url: str) -> str:
    """端点画像：有 base_url 走 OpenAI 兼容，没有则交给 langchain 推断。"""
    return "token-plan" if base_url else "direct"


def _scrub(text: str, key: str) -> str:
    """从任意文本里抹掉 key 原文。

    SDK 与底层 HTTP 库在报错时偶尔会把鉴权头带进异常消息
    （"Invalid header: Bearer sk-xxx"）。这里做一次兜底替换——
    日志是用来贴到对话里的，一旦泄出就等于 key 公开。
    """
    if not key:
        return text
    return text.replace(key, "<已隐去>")


def main(argv: list[str] | None = None) -> int:
    # 本脚本无可配置项，但仍建 argparse：否则 `--help` 会被当成普通参数
    # 忽略并直接执行诊断（退出码 1），tools.py doctor --help 就会假失败。
    parser = argparse.ArgumentParser(
        description="模型端点体检：打印 profile/model/base_url/key 长度/连通性/延迟",
        epilog="退出码：0 连通；1 缺 key、不达或异常。绝不打印 key 值。",
    )
    parser.parse_args(argv)

    llm_cfg = app_config.llm
    base_url = llm_cfg.base_url or ""
    key = llm_cfg.api_key or ""

    print(f"profile   : {_profile(base_url)}")
    print(f"model     : {llm_cfg.model_name}")
    print(f"base_url  : {base_url or '（空，由 langchain 按模型名推断 provider）'}")
    print(f"api_key   : {_mask_key(key)}")
    print("-" * 40)

    # 延迟导入：让上面的端点信息在任何情况下都能先打出来，
    # 即使 langchain 导入本身失败（依赖缺失）也不至于什么都不知道。
    try:
        from app.agent.llm import get_llm
    except Exception as e:  # noqa: BLE001
        print(f"初始化     : FAIL（{type(e).__name__}）")
        print(f"  {_scrub(str(e), key)}")
        return 1

    try:
        model = get_llm()
    except Exception as e:  # noqa: BLE001
        # 缺 key 走这里：RuntimeError 的中文提示直接给出，比堆栈有用
        print("初始化     : FAIL")
        print(f"  {type(e).__name__}: {_scrub(str(e), key)}")
        return 1

    started = time.perf_counter()
    try:
        reply = model.invoke(_PROMPT)
    except Exception as e:  # noqa: BLE001
        elapsed = time.perf_counter() - started
        print("连通性     : FAIL")
        print(f"单次延迟  : {elapsed:.2f}s（失败前耗时）")
        # 只给类型与消息，不打 traceback：调用方要的是结论不是栈
        print(f"异常       : {type(e).__name__}: {_scrub(str(e), key)}")
        return 1

    elapsed = time.perf_counter() - started
    content = (getattr(reply, "content", "") or "").strip()
    # content 理论上不含 key，但它由远端服务生成，过一遍脱敏不亏
    content = _scrub(content, key)

    print("连通性     : OK")
    print(f"单次延迟  : {elapsed:.2f}s")
    print(f"返回      : {content}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
