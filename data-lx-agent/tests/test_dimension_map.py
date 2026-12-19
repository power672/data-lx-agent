"""维度声明加载与连接写法的单测（M4 第 2 步）。

被测：app/agent/dimension_map.py 的三件事
  1. yaml 加载与规范化（对象缓存、可 cache_clear）
  2. dimensions_for() 的「按指标裁剪」语义（当前无 override → 全量）
  3. _join_hint() 的连接写法**必须按事实表区分**，特别是「该表切不了此维度」

第 3 条是本变更最容易出错的地方，也是实跑抓到过真缺陷的地方：
修前 `_join_hint` 在「事实表不在 fact_key」时兜底成 `table.<dim_key>`，
于是 dws_store_day（无 product_id 列）被写成
`dws_store_day.product_id = dim_product.product_id`，
渠道类型还被写成 `fact_order.channel_id = fact_order.channel_id` 自连接。
兜底会把「该表切不了」这个事实约束伪装成一条看起来合法的 JOIN，
正是本声明要消灭的错误，故用 test_join_hint 系列钉死。

全部为纯函数单测，不连库、不读真实数据。
"""

from app.agent.dimension_map import (
    DIMENSION_PATH,
    dimension_section,
    dimensions_for,
    load_dimensions,
)


def test_load_dimensions_shape():
    """声明能被加载，且每条都具备定位所需的字段（缺任一即为坏声明）。"""
    data = load_dimensions()
    dims = data["dimensions"]

    assert len(dims) == 6, f"应声明 6 个维度，实际 {len(dims)}"
    names = [d["name"] for d in dims]
    assert names == ["门店", "城市", "大区", "省区", "一级品类", "渠道类型"]

    for d in dims:
        assert d["dim_table"], f"维度 {d['name']} 缺 dim_table"
        assert d["dim_key"], f"维度 {d['name']} 缺 dim_key"
        assert d["value_column"], f"维度 {d['name']} 缺 value_column"
        assert d["fact_key"], f"维度 {d['name']} 缺 fact_key（至少声明一张能切的表）"

    # 大区/省区同表同列，只靠 dim_filter 的 level 区分——这是二者的唯一差异
    by_name = {d["name"]: d for d in dims}
    assert by_name["大区"]["dim_filter"] == {"level": 2}
    assert by_name["省区"]["dim_filter"] == {"level": 3}
    assert by_name["大区"]["value_column"] == by_name["省区"]["value_column"]


def test_dimensions_for_returns_all_when_no_override():
    """未声明 override 的指标返回全量维度，未知指标与 None 同样返回全量。

    这是**有意为之**而非漏做裁剪：24 个指标里没有一个只能切部分维度，
    「哪个指标在哪张表上能切哪些维度」已由 fact_key / redundant 逐表表达。
    未知指标给全量比给空清单有用——空清单会让模型放弃 GROUP BY。
    """
    all_names = [d["name"] for d in load_dimensions()["dimensions"]]

    assert [d["name"] for d in dimensions_for("GMV")] == all_names
    assert [d["name"] for d in dimensions_for("一个不存在的指标")] == all_names
    assert [d["name"] for d in dimensions_for(None)] == all_names

    # 返回的是副本：调用方改了不能污染缓存
    got = dimensions_for("GMV")
    got[0]["name"] = "被改坏了"
    assert dimensions_for("GMV")[0]["name"] == all_names[0]


def test_join_hint_prefers_redundant_column():
    """表上有冗余列时直接 GROUP BY，不写 JOIN——少一跳且不会扇出。"""
    text = dimension_section("GMV", "dws_store_cate_day")
    assert "dws_store_cate_day.category_l1 已冗余，直接 GROUP BY" in text
    assert "JOIN dim_product" in text  # 出现在「不必 JOIN」里

    text = dimension_section("GMV", "fact_order_line")
    assert "fact_order_line.category_l1 已冗余" in text


def test_join_hint_reports_unavailable_instead_of_fabricating():
    """表切不了该维度时必须明说「不可切」，**不得编造一个不存在的列**。

    钉死的两个真缺陷：
      - dws_store_day 没有 product_id，修前会写成 dws_store_day.product_id
      - 渠道类型修前在 fact_order 上写成一跳自连接
    """
    text = dimension_section("GMV", "dws_store_day")
    assert "dws_store_day 不可切此维度" in text
    # 渠道类型也切不了汇总表
    assert "渠道类型：**dws_store_day 不可切此维度**" in text
    # 绝不能出现该表上并不存在的列
    assert "dws_store_day.product_id" not in text
    assert "dws_store_day.channel_id" not in text

    text = dimension_section("GMV", "fact_order")
    assert "fact_order 不可切此维度" in text  # fact_order 没有品类列
    assert "fact_order.product_id" not in text


def test_join_hint_builds_two_hop_for_org():
    """大区/省区要两跳（经 dim_store.org_id），且必须带 level 过滤。"""
    text = dimension_section("GMV", "dws_store_day")
    assert "两跳：dws_store_day.store_id = dim_store.store_id AND dim_store.org_id = dim_org.org_id" in text
    assert "GROUP BY dim_org.org_name" in text
    assert "先 WHERE dim_org.level = 2" in text
    assert "先 WHERE dim_org.level = 3" in text


def test_dimension_section_without_fact_table_gives_generic_hint():
    """不知道事实表时给通用入口键，维度清单仍然完整、不丢项。"""
    text = dimension_section("GMV", None)
    assert "【可切维度】" in text
    assert "入口键：" in text
    for name in ("门店", "城市", "大区", "省区", "一级品类", "渠道类型"):
        assert f"- {name}" in text, f"通用写法漏了维度 {name}"
    # 通用写法里不该出现「不可切」——不知道表就无从判断
    assert "不可切此维度" not in text


def test_dimension_path_points_to_existing_file():
    """声明文件必须真实存在且在 conf/ 下（构建期校验读的就是它）。"""
    assert DIMENSION_PATH.exists(), f"声明文件不存在：{DIMENSION_PATH}"
    assert DIMENSION_PATH.parent.name == "conf"
