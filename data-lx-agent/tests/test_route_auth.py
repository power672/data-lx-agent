"""路由鉴权结构测试（M1b-3，tasks 3.1）

要防的事：新加一个接口，忘了挂 `get_identity`，从此它就是个匿名可访问的洞。

这类回归**不会让任何现有测试变红**——老测试不知道新路由存在。
`test_owner_scope.py` 测的是已挂鉴权的三个接口行为；
本文件测的是补集：**所有路由**要么挂了鉴权，要么在公开白名单里，
没有第三种状态。两者不重叠：一个管"挂了之后行为对不对"，
一个管"有没有忘挂"。

三点设计：
- 递归遍历依赖链。`get_identity` 可能藏在子依赖里（如某个组合依赖
  内部调它），只看一层会漏。递归代价忽略不计（依赖树很浅）。
- 白名单是 dict 而不是 set：每条都必须写"为什么公开"。
  只写路径的白名单，三个月后就没人敢删——不知道它是漏挂还是有意为之。
- 反向断言白名单每项必须真实存在。否则改名/删路由后，
  白名单条目会永远静默跳过，白名单慢慢烂成一堆死字符串，
  而"所有路由都检查过了"是个假象。
"""

from fastapi.routing import APIRoute

from app.api.dependencies import get_identity
from main import app

# 键 = path，值 = 为什么公开（一句话，必须能说服 reviewer）
PUBLIC_ROUTES: dict[str, str] = {
    "/health": "容器探活，不返回任何业务数据，被 LB 高频调用；要求 token 会让探活失败",
    "/openapi.json": "FastAPI 自动生成的接口清单，本身不含数据；屏蔽它会让 /docs 一起失效",
    "/docs": "开发期交互式文档页，仅在非生产暴露由部署侧控制，不在应用层拦",
    "/docs/oauth2-redirect": "/docs 的 OAuth 回调页，FastAPI 内置，无业务逻辑",
    "/redoc": "开发期文档页（ReDoc 版），与 /docs 同理",
}


def _iter_dependant_names(dependant) -> set[str]:
    """递归收集依赖树里所有 callable 的名字。

    自己写递归而不依赖 dependant 的扁平列表：`get_identity` 可能被包在
    某个组合依赖里（如鉴权 + 辖域一起解），只查第一层会漏判成"没挂鉴权"，
    那会逼着人把它加进白名单——而这是最糟的解法：洞被写成了制度。
    """
    names: set[str] = set()
    stack = [dependant]
    while stack:
        current = stack.pop()
        if current is None:
            continue
        call = getattr(current, "call", None)
        if call is not None:
            names.add(getattr(call, "__name__", ""))
        stack.extend(getattr(current, "dependencies", []) or [])
    return names


def _api_routes() -> list[APIRoute]:
    """取需要做鉴权检查的路由。

    只取 APIRoute 而不是所有 Route：FastAPI 的 /docs、/redoc、/openapi.json
    都是 Starlette 的 Route 而不是 APIRoute，它们没有 dependant、也不受
    依赖注入约束，本来就不可能挂 get_identity。把它们纳入检查范围会让
    "必须挂鉴权"这条规则对一类天生无法满足它的对象生效，只能靠白名单兜住——
    那白名单就从"例外清单"退化成了"一半的实体清单"，失去警示作用。
    """
    return [r for r in app.routes if isinstance(r, APIRoute)]


def _all_paths() -> set[str]:
    """全部路由路径（含 Starlette 内置 Route），供白名单存在性核对。"""
    return {r.path for r in app.routes if getattr(r, "path", None)}


def test_all_api_routes_require_auth():
    """每条 API 路由要么挂了 get_identity，要么明确登记为公开。

    失败时会打印全部违规 path，而不是第一个就停——一次修完比反复跑省事。
    """
    auth_name = get_identity.__name__
    violations: list[str] = []

    for route in _api_routes():
        if route.path in PUBLIC_ROUTES:
            continue
        names = _iter_dependant_names(getattr(route, "dependant", None))
        if auth_name not in names:
            methods = ",".join(sorted(getattr(route, "methods", []) or []))
            violations.append(f"{route.path} [{methods}]")

    assert not violations, (
        "以下路由未挂 get_identity 且不在 PUBLIC_ROUTES 白名单里：\n  "
        + "\n  ".join(violations)
        + "\n\n要么挂鉴权，要么在 PUBLIC_ROUTES 里写明为什么可以公开。"
    )


def test_public_routes_exist():
    """反向断言：白名单里每项都必须真实存在于 app.routes。

    没有这条，白名单会随路由改名慢慢腐化：条目永远匹配不上任何路由，
    测试永远绿，而"公开路由都审过了"是假的。

    这里用 _all_paths 而不是 _api_routes：白名单里有 /docs 这类非 APIRoute，
    若只查 APIRoute，它们会被误判成"不存在"。判存在查全量，
    判鉴权才查 APIRoute——两个问题，两个范围。
    """
    actual = _all_paths()
    stale = sorted(p for p in PUBLIC_ROUTES if p not in actual)

    assert not stale, (
        "PUBLIC_ROUTES 里这些路径在 app.routes 中不存在（路由改名或已删除？）：\n  "
        + "\n  ".join(stale)
    )


def test_public_route_list_is_documented():
    """白名单每条都必须有非空理由。

    空理由等于没说。将来有人想把某个接口加进白名单，
    必须写下"为什么"，这一行就是他被迫做的自我审查。
    """
    undocumented = sorted(p for p, why in PUBLIC_ROUTES.items() if not (why or "").strip())

    assert not undocumented, (
        "PUBLIC_ROUTES 里这些路径缺少公开理由：\n  " + "\n  ".join(undocumented)
    )
