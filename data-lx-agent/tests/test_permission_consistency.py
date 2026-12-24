"""权限判决一致性（AccessPlan 摸底，例 1）

要钉的事：**「没有额外授权」只有一个含义——只能看 public。**

背景（2026-12-24 摸底实测）：改之前 `column_allowed(name, set())` 对 public 列
返回 False，而 `scope_columns.py` 的模块 docstring 写的是「身份集合为空 →
**除 public 外**全部不可见」，`auth.py:105` 的注释也在担心「空集合会让所有列
都不可见（含 public），语义错乱」。

也就是说：**代码与它自己两处文档的说法相反。** 更麻烦的是同一件事「没有额外
授权」，指标侧（`filter_metric.visible_to_role`）理解为放行、列侧理解为全拒绝，
两个默认方向相反。一旦有人把这两个函数复用到别的入口（比如批处理），
就会得到互相矛盾的结论。

本文件 3 条测试钉住修好后的语义，防止再退回。
"""

from app.agent.scope_columns import PUBLIC, column_allowed, column_sensitivity


def test_public_column_allowed_with_empty_set():
    """① 空集合下 public 列仍可见（例 1 的钉死）。

    改之前这条是 False。`auth.py` 的缺省值是 `["public"]`，空集合只在
    「显式传 `cols: []`」这种异常输入下出现——它应当退化成「只能看 public」，
    而不是「连 public 都看不到」。
    """
    assert column_sensitivity("store_name") == PUBLIC, "前置：store_name 是 public 列"
    assert column_allowed("store_name", set()) is True


def test_sensitive_column_denied_with_empty_set():
    """② 空集合**不是**全放行：敏感列照样拒。

    与①是一对。只测①不测②，就可能被「`return True`」这种粗暴实现蒙过去——
    那条能过①，却会让 cost 在空集合下泄露。
    """
    assert column_sensitivity("cost") == "cost", "前置：cost 是敏感列"
    assert column_allowed("cost", set()) is False
    assert column_allowed("cost_price", set()) is False
    # 传 None 也要挡住（调用方有的地方传 `or []`、有的直传 None）
    assert column_allowed("cost", None) is False


def test_sensitive_column_allowed_when_granted():
    """③ 正常路径不变：显式授权后敏感列可见。

    这条守「改 A 不要误伤放行路径」。`hq` 身份的 `visible_cols` 含 cost，
    C18 的阳性对照（`check_properties.py` 性质三）就靠这条。
    """
    assert column_allowed("cost", {"cost"}) is True
    assert column_allowed("cost_price", {"public", "cost"}) is True
    # 顺带确认 public 列在任意集合下都可见（与集合内容无关）
    assert column_allowed("store_name", {"cost"}) is True
    assert column_allowed("store_name", {"public", "cost"}) is True
