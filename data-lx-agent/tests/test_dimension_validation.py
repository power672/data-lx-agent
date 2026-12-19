"""构建期维度声明校验的单测（M4 第 2 步）。

被测：dimension_map.validate_dimensions(repository) —— 声明与物理库不符即 raise。

为什么这一条是**本变更的核心**：声明是人手写的，写错了会怎样？
  - validate_sql 的静态守卫（AST）只查语法/只读/笛卡尔积，**不查列名**
  - 扇出检测（fanout_guard）看的是唯一键，也不看列存在性
  - 只有最后的 EXPLAIN 才会抛 `Unknown column`，转成可重试 error 走 correct_sql
也就是说，声明里写错一个列名，运行期要等到 EXPLAIN、还要浪费三轮重试才发现。
构建期炸掉，比每问一次错一次便宜得多。

做法：用临时 yaml + `load_dimensions.cache_clear()` 换掉声明内容，
**绝不改动 conf/dimension.yaml 真文件**（那是生产声明）。
repository 用桩对象，不连库。
"""

from pathlib import Path

import pytest

from app.agent import dimension_map


class _StubRepo:
    """按表返回列名的桩：模拟 DWMysqlRepository.get_column_types()。

    表名不在 `tables` 里 → 抛异常（与 SQLAlchemy inspect 对不存在的表行为一致）。
    """

    def __init__(self, tables: dict[str, list[str]]):
        self._tables = tables
        self.read: list[str] = []

    async def get_column_types(self, table_name: str) -> dict[str, str]:
        self.read.append(table_name)
        if table_name not in self._tables:
            raise RuntimeError(f"Table '{table_name}' not found")
        return {c: "varchar" for c in self._tables[table_name]}


# 一份合法的最小库结构：只含某条声明会用到的表与列
_GOOD_TABLES = {
    "dim_store": ["store_id", "store_name", "org_id", "city"],
    "dim_org": ["org_id", "org_name", "level", "path"],
    "fact_order": ["order_id", "store_id", "date_id", "order_amount"],
    "dws_store_day": ["store_id", "date_id", "gmv"],
}

# 一份合法的最小声明（与 _GOOD_TABLES 吻合）
_GOOD_YAML = """
dimensions:
  - name: 门店
    dim_table: dim_store
    dim_key: store_id
    value_column: store_id
    label_column: store_name
    fact_key:
      fact_order: store_id
      dws_store_day: store_id
  - name: 城市
    dim_table: dim_store
    dim_key: store_id
    value_column: city
    fact_key:
      fact_order: store_id
metric_overrides: {}
"""


@pytest.fixture
def temp_declaration(tmp_path: Path, monkeypatch):
    """把 DIMENSION_PATH 指到临时文件，并在用完后清缓存还原真实声明。"""

    def _install(text: str) -> Path:
        p = tmp_path / "dimension.yaml"
        p.write_text(text, encoding="utf-8")
        monkeypatch.setattr(dimension_map, "DIMENSION_PATH", p)
        dimension_map.load_dimensions.cache_clear()
        return p

    yield _install
    monkeypatch.undo()
    dimension_map.load_dimensions.cache_clear()


def test_good_declaration_passes(temp_declaration):
    """声明与库一致 → 校验通过，且返回实际列清单供调用方核对。"""
    import asyncio

    temp_declaration(_GOOD_YAML)
    repo = _StubRepo(_GOOD_TABLES)

    actual = asyncio.run(dimension_map.validate_dimensions(repo))

    # 只反射声明里出现过的表：_GOOD_YAML 未引用 dim_org，故不该出现在 read/actual
    assert set(actual) == {"dim_store", "fact_order", "dws_store_day"}
    assert actual["dim_store"] == ["store_id", "store_name", "org_id", "city"]
    assert set(repo.read) == set(actual)


def test_missing_column_raises_with_location(temp_declaration):
    """列名写错 → raise，且错误文案必须指出「哪个维度的哪个用途引用了哪张表的哪一列」。

    一次列出全部缺失项，不逐个试错：修一条跑一次太慢，
    完整清单能让人一次改完。
    """
    import asyncio

    # 两处手误：city 写成 cty（漏字母）、store_id 写成 storeid（漏下划线）
    bad = _GOOD_YAML.replace("value_column: city", "value_column: cty").replace(
        "      dws_store_day: store_id", "      dws_store_day: storeid"
    )
    temp_declaration(bad)

    with pytest.raises(dimension_map.DimensionDeclarationError) as ei:
        asyncio.run(dimension_map.validate_dimensions(_StubRepo(_GOOD_TABLES)))

    msg = str(ei.value)
    assert "共 2 处" in msg, f"应汇总 2 处缺失，实际：{msg}"
    assert "dim_store.cty" in msg and "value_column" in msg and "城市" in msg
    assert "dws_store_day.storeid" in msg and "fact_key" in msg
    # 手误要给候选（子串规则对 cty/storeid 无效，靠相似度匹配）
    assert "是否想写 city" in msg
    assert "是否想写 store_id" in msg
