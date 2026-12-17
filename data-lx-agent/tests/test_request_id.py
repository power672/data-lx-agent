"""request_id 中间件测试（fix-contract-gaps，缺口 #4）

要防的事：中间件为每个请求生成了 `request_id` 并注入日志，但**只进不出**——
`ContextVar` 里的值服务端自己用，客户端拿不到。用户报障时只能说
"我刚才提问失败了"，运维只能按时间去翻日志找。

原基线的「中间件契约」写的是"生成唯一 id 并注入日志"，所以这个缺口
**契约本身也没要求暴露**。本变更同时补了响应头与这两条测试：
写了不回写，等于把排查成本全留给对方。

为什么不测日志：日志是副作用，断言要抓 handler 输出，脆且与实现耦合。
响应头是**对外契约**——它才是客户端能依赖的东西。
"""

import uuid

from fastapi.testclient import TestClient

from main import app


def test_request_id_in_response_header():
    """响应头必须带 X-Request-ID，且是合法 UUID。

    校验格式而不只校验"存在"：`X-Request-ID: None` 或空串也能通过"存在"断言，
    但对报障毫无用处——运维拿一个 "None" 去搜日志，什么也搜不到。
    """
    resp = TestClient(app).get("/health")

    assert resp.status_code == 200
    request_id = resp.headers.get("X-Request-ID")
    assert request_id, "响应头缺少 X-Request-ID"
    # 非法 UUID 会抛 ValueError，等价于断言"格式正确"
    uuid.UUID(request_id)


def test_request_id_unique_per_request():
    """连续两次请求的 id 必须不同。

    这条锁住"每请求生成"而不是"进程启动时生成一次"。
    若把 `uuid.uuid4()` 提到模块级、中间件只读全局变量，
    上面那条测试照样绿（头里确实有合法 UUID），但并发追踪全废——
    所有请求共用一个 id，日志按 id 一搜全是别人的。
    """
    client = TestClient(app)

    first = client.get("/health").headers.get("X-Request-ID")
    second = client.get("/health").headers.get("X-Request-ID")

    assert first and second
    assert first != second
