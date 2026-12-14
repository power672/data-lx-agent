"""LLM 工厂单测（M1b-3 端点切换配套）

证明的是「kwargs 怎么组装」，不是「模型能不能用」：
真实调用由 scripts/llm_doctor.py 与评测负责，单测绝不联网。

三条断言的来由：
- 缺 key 必须立刻 RuntimeError。若放任 init_chat_model 拿空 key 去创建，
  对象能造出来，直到第一次 invoke 才 401——错误被推迟到最不方便的位置。
- base_url 非空 → 必须显式给 model_provider="openai"。不给的话
  init_chat_model 会按模型名猜 provider，像 deepseek-v4.1-flash-1017
  这种自定义名字猜不出来，直接报错。
- base_url 空 → kwargs 里**不能出现** model_provider/base_url 这两个键。
  传 model_provider="" 会被当成未知 provider；传 base_url=None 也会
  让 OpenAI 客户端走非法分支。必须是"键不存在"，而不是"键存在但值为空"。
"""

import pytest

from app.agent import llm as llm_module
from app.conf.app_config import app_config


@pytest.fixture()
def captured(monkeypatch):
    """把 init_chat_model 换成只记录 kwargs 的桩，并返回记录容器。

    同时替换 model_provider 的注册表检查——真实实现里 init_chat_model
    会校验 provider 名是否已注册，桩不校验，所以这里只关心传了什么。
    """
    calls: list[dict] = []

    def _fake_init_chat_model(**kwargs):
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(llm_module, "init_chat_model", _fake_init_chat_model)
    return calls


def test_missing_api_key_raises(monkeypatch):
    """api_key 为空 → RuntimeError，且提示里给的是 LLM_API_KEY（不是旧变量名）。"""
    monkeypatch.setattr(app_config.llm, "api_key", "")

    with pytest.raises(RuntimeError) as exc:
        llm_module.get_llm()

    msg = str(exc.value)
    assert "LLM_API_KEY" in msg, f"提示必须指向新变量名，实际：{msg}"
    assert "DEEPSEEK_API_KEY" not in msg, "不得再提示已被替换的旧变量名"


def test_base_url_set_uses_openai_provider(monkeypatch, captured):
    """base_url 非空 → 走 OpenAI 兼容，kwargs 带 model_provider 与 base_url。"""
    monkeypatch.setattr(app_config.llm, "api_key", "sk-test-not-real")
    monkeypatch.setattr(app_config.llm, "model_name", "some-custom-model")
    monkeypatch.setattr(app_config.llm, "base_url", "https://example.invalid/v1")

    llm_module.get_llm()

    assert len(captured) == 1
    kwargs = captured[0]
    assert kwargs["model_provider"] == "openai"
    assert kwargs["base_url"] == "https://example.invalid/v1"
    assert kwargs["model"] == "some-custom-model"
    assert kwargs["api_key"] == "sk-test-not-real"
    assert kwargs["temperature"] == 0


def test_base_url_empty_omits_provider(monkeypatch, captured):
    """base_url 为空 → kwargs 里连键都没有，回到 langchain 自行推断的老路径。"""
    monkeypatch.setattr(app_config.llm, "api_key", "sk-test-not-real")
    monkeypatch.setattr(app_config.llm, "model_name", "deepseek-chat")
    monkeypatch.setattr(app_config.llm, "base_url", "")

    llm_module.get_llm()

    assert len(captured) == 1
    kwargs = captured[0]
    assert "model_provider" not in kwargs, "空 base_url 不得传 model_provider"
    assert "base_url" not in kwargs, "空 base_url 不得传 base_url（哪怕是空串）"
    assert kwargs["model"] == "deepseek-chat"
