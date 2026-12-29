"""`semantic-slots` 两条需求的 Scenario 级单测（`t1-semantic-slots-tests`）

**为什么需要这个文件**：

`semantic-slots/spec.md` 的两条需求共 9 个 Scenario（组织范围解析 5 个、
相对时间解析 4 个），自 2026-12-10 归档以来**一条实测都没有**。
`spec_verifiers.yaml` 里这两条一直是 UNMAPPED（B 档真欠账）。

已有的 `test_resolve_time_compare.py` 不能顶替：那 7 条测的是 12-18 加的
**双窗口**功能（「11 月比 10 月」「本周比上周」、占比不误判为对比），
本需求 4 个 Scenario（上周 / 本月 / 年初至今 / 未识别）一条都没覆盖。
`detect_org` 更彻底——`tests/` 里 3 处提到它全是给桩数据写注释
（`test_graph_traversal.py:66/153/171`），**没有一条直接调用它**。

**结构**：9 条 1:1 对应 9 个 Scenario，另加 3 条真实行为断言（A / B / C）。
后 3 条的理由都是「代码真的这样，但 spec 里要么没写、要么写成了另一回事」，
不补就会在下一次重构时被无声改掉。

**不启服务、不连库**：`detect_org` / `parse_time` 都是纯函数。
组织树用 `fixtures/dim_org_l2_l4.json`——那是 2026-12-29 从 `dw.dim_org`
**dump 出来的 45 行真实数据**（`SELECT ... WHERE level BETWEEN 2 AND 4
ORDER BY level, org_id`），不是手写的假数据。理由：`/HQ/R01/` 这类 path
如果由我手写，测试与断言就出自同一只手，等于自己证明自己。

**哪些测试守护哪条机制**（2026-12-29 反证结果）：

把 `detect_org` 的排序键从 `(-len, level)` 改成 `(-len, -level)`，
**只有「上海 同名跨 level」那条红，1/2/3 全绿**。

原因：`dim_org` 的 45 行里只有 4 个重名（上海 / 北京 / 天津 / 重庆，
各同时是 level 3 省区与 level 4 城市），而 1/2/3 用的华东 / 湖南 / 长沙
都不重名 —— 排序键的副作用在这 3 个名字上完全不可观测。

所以分工是：

- 1/2/3 守护「层级识别」（大区 / 省区 / 城市各解析到正确的 level）
- **A 单独守护「排序键」** —— 改排序键只有它会红
- 6/7/8 守护时间词的窗口计算，与排序无关

⚠️ 不要把 1/2/3 的例子换成重名组织来「顺便守住排序键」——
那会让它们同时承担两个断言，改一处红两条，反而分不清是哪坏了。
"""

import inspect
import json
import re
from datetime import date
from pathlib import Path

from app.agent.nodes import resolve_org as resolve_org_module
from app.agent.nodes.resolve_org import ORG_QUERY, detect_org
from app.agent.nodes.resolve_time import parse_time

FIXTURE = Path(__file__).parent / "fixtures" / "dim_org_l2_l4.json"

# 与 spec 的「GIVEN as_of=20261209」逐字一致。注意 2026-12-09 是**周三**，
# 所以「上周」是 ISO 2026-W49（11-30 ~ 12-06）而不是 W48。
AS_OF = date(2026, 12, 9)


def _orgs() -> list[dict]:
    with FIXTURE.open(encoding="utf-8") as f:
        return json.load(f)


# ══════════════════ 一、组织范围解析：5 个 Scenario ══════════════════


def test_scenario_大区():
    """Scenario: 大区 —— 含「华东」→ path_prefix="/HQ/R01/"，level=2。

    这是最基础的一条：大区在 dim_org 里是 level=2，path 只有两段。
    若将来 path 构造方式改了（比如加租户前缀），这条会立刻红。
    """
    hit = detect_org("华东的销售额", _orgs())
    assert hit is not None
    assert hit["path_prefix"] == "/HQ/R01/"
    assert hit["level"] == 2
    assert hit["org_name"] == "华东"


def test_scenario_省区():
    """Scenario: 省区 —— 含「湖南」→ path_prefix="/HQ/R03/R03-P07/"，level=3。

    省区的 path 是**三段**，且第二段是「大区-省区」编号（R03-P07），
    不是纯数字。这一层最容易在拼接逻辑改动时错位。
    """
    hit = detect_org("湖南的销售额", _orgs())
    assert hit is not None
    assert hit["path_prefix"] == "/HQ/R03/R03-P07/"
    assert hit["level"] == 3
    assert hit["org_name"] == "湖南"


def test_scenario_城市():
    """Scenario: 城市 —— 含「长沙」→ path_prefix 以 "/R03-P07-长沙/" 结尾，level=4。

    spec 只说「以 ... 结尾」而不是全等，因为城市节点的 path 前缀
    （`/HQ/R03/R03-P07/`）属于实现细节，契约只约束**末段**。
    """
    hit = detect_org("长沙的销售额", _orgs())
    assert hit is not None
    assert hit["level"] == 4
    assert hit["org_name"] == "长沙"
    assert hit["path_prefix"].endswith("/R03-P07-长沙/")


def test_scenario_组织优先于门店():
    """Scenario: 组织优先于门店 —— 门店名**不参与**匹配。

    ⚠️ 这条 Scenario 的标题是旧措辞，2026-12-29 重写了它的**正文**（标题改不动，
    见下）。原文只有一句「取 level=4 城市节点，并记日志」，给人的印象是
    「有两个候选（组织、门店），按优先级选了组织」。读代码才发现
    **从来没有门店分支**：`detect_org` 的候选集只来自 `ORG_QUERY`
    （`SELECT ... FROM dim_org WHERE level BETWEEN 2 AND 4`），
    而 `dim_store` 根本不在它的视野里。所以「优先」是空条件——
    不是「比较后选了组织」，是「门店压根没进候选」。

    **标题为什么没改**：`openspec 2.2.0` 的 `MODIFIED` 禁删禁改名
    （丢旧名即报「omits scenario(s)」，`archive` 拒绝；`REMOVED`+`ADDED`
    同名需求报「present in both」；`RENAMED` 只有需求级语法）。
    详见 proposal 的「标题没能改」节与 `roadmap/11` 的待升级项。

    为什么必须测：按旧正文补测试会写出一条「永远绿」的测试——它断言
    「结果是组织」，但无论代码怎么写（哪怕把 dim_store 加进候选）
    结果都还是组织。重写后的正文让断言变成两件可证伪的事：
    ① 命中 `matched_by == "org"`；② 候选集来源里没有 `dim_store`。
    """
    orgs = _orgs()

    # ① 问句里同时含组织名与门店名（「长沙万达广场店」的首段就是城市名），
    #    结果必须是城市节点，且来源标记为 org。
    hit = detect_org("长沙万达广场店的销售额", orgs)
    assert hit is not None
    assert hit["level"] == 4
    assert hit["org_name"] == "长沙"
    assert hit["matched_by"] == "org"

    # ② 门店名不参与匹配：把「长沙」这个组织从候选集里去掉，
    #    同一个问句就必须解析不出来。若 detect_org 真的会查门店，
    #    它仍能从「长沙万达广场店」里认出点什么——这条断言就是防这个。
    orgs_without_changsha = [o for o in orgs if o["org_name"] != "长沙"]
    assert detect_org("长沙万达广场店的销售额", orgs_without_changsha) is None

    # ③ 候选集来源：ORG_QUERY 只查 dim_org，整个模块不出现 dim_store。
    #    纯函数测不到「它到底查了哪张表」，所以这条按源码断言。
    assert "FROM dim_org" in ORG_QUERY
    assert "dim_store" not in ORG_QUERY
    module_src = inspect.getsource(resolve_org_module)
    assert "dim_store" not in module_src, (
        "resolve_org 模块里出现了 dim_store —— 组织名匹配的候选集只应来自 dim_org，"
        "门店不参与匹配（见 semantic-slots 的 Scenario「组织名匹配只在 dim_org 内进行」）"
    )


def test_scenario_组织未识别():
    """Scenario: 未识别 —— 不含组织名 → 返回 None（节点层据此不写 org_scope）。

    断言的是**返回 None**而不是「state 里没有 org_scope」：后者是
    `resolve_org` 节点的行为，属节点层，本文件不碰（也无 mock 价值）。
    """
    assert detect_org("今天天气怎么样", _orgs()) is None


# ══════════════════ 二、相对时间解析：4 个 Scenario ══════════════════


def test_scenario_上周():
    """Scenario: 上周 —— as_of=20261209 → week, "2026-W49", 20261130, 20261206。

    2026-12-09 是周三。本周一是 12-07，上周一是 11-30、上周日是 12-06。
    week_key 取的是**上周一**所在的 ISO 周（W49），不是 as_of 所在的 W50——
    写错一位不会报错，只会让「上周」和「本周」查同一段时间。
    """
    hit = parse_time("上周的销售额", AS_OF)
    assert hit is not None
    assert hit["granularity"] == "week"
    assert hit["week_key"] == "2026-W49"
    assert hit["start"] == 20261130
    assert hit["end"] == 20261206


def test_scenario_本月():
    """Scenario: 本月 —— as_of=20261209 → "2026-12", 20261201, 20261209。

    `end` 是 as_of 本身（月中问「本月」不能查到月末），这条区分了
    「本月」与「2026 年 12 月」——后者的 end 是 12-31。
    """
    hit = parse_time("本月的销售额", AS_OF)
    assert hit is not None
    assert hit["granularity"] == "month"
    assert hit["month_key"] == "2026-12"
    assert hit["start"] == 20261201
    assert hit["end"] == 20261209


def test_scenario_年初至今():
    """Scenario: 年初至今 —— 「今年」或「年初至今」→ 2026, 20260101, 20261209。

    两个词必须落到同一个结果：它们在 `TIME_WORDS` 里是两个元素，
    但 `_parse` 里同走一个分支。只测一个的话，另一个被删掉不会有人知道。
    """
    for query in ("今年的销售额", "年初至今的销售额"):
        hit = parse_time(query, AS_OF)
        assert hit is not None, f"{query} 未解析出时间范围"
        assert hit["granularity"] == "year_ytd", query
        assert hit["year_key"] == 2026, query
        assert hit["start"] == 20260101, query
        assert hit["end"] == 20261209, query


def test_scenario_时间未识别():
    """Scenario: 未识别 —— 不含时间词 → 返回 None（节点层据此不写 time_range）。

    ⚠️ 这条断言比看上去容易写错：「11 月」不算相对时间词，但**会被
    `_ABS_MONTH_RE` 认成绝对月份**（12-18 加的能力）。所以这里必须用
    真正不含任何时间指称的问句，否则测的就不是「未识别」。
    """
    assert parse_time("各品类的销售额排名", AS_OF) is None


# ══════════════════ 三、3 条真实行为（spec 未写或写得不够）══════════════════


def test_同名组织跨level取level小者_上海():
    """A · 「上海」同时是 level=3 省区与 level=4 城市，返回**省区**。

    `dim_org` 里 `上海 / 北京 / 天津 / 重庆` 四个名字各自出现两次
    （level 3 的省区 + level 4 的城市），去掉直辖市后缀之后完全同名、
    长度也相同。排序键是 `(-len(org_name), level)`，长度打平后取
    level 小者 → 省区。

    为什么必须加：spec 的三个 Scenario 都用**不重名**的例子
    （华东 / 湖南 / 长沙），完全没有约束这个歧义。而这是一个
    **用户可观测**的选择：问「上海的销售额」得到的是省区口径还是
    城市口径，数字不一样（城市节点下只有该城市门店）。改 level 的比较方向、
    或把排序改成稳定排序依赖插入顺序，都会静默改变答案。
    已在 roadmap/11 登记为待升级项（当前无 spec 依据）。
    """
    hit = detect_org("上海的销售额", _orgs())
    assert hit is not None
    assert hit["org_name"] == "上海"
    assert hit["level"] == 3, "同名跨 level 时应取 level 小者（省区），当前取到了城市"
    assert hit["org_type"] == "省区"
    assert hit["path_prefix"] == "/HQ/R01/R01-P01/"


def test_多组织只解析第一个_华东华南():
    """B · 「华东和华南的对比」只解析出「华东」，华南被静默丢弃。

    `detect_org` 命中即 `return`（只有第一个候选），签名也只返回单个
    `OrgScopeState | None`——它没有能力表达两个组织。后果：跨大区对比
    的问句会被**静默收窄**成单区，用户看到的是「华东 vs 华南」的标题
    加「只有华东」的数，且没有任何提示。

    为什么必须加：这是当前实现的真实行为，spec 里一个字都没有。
    登记它有两个作用：① 谁改动 `detect_org` 想「顺手支持多组织」时，
       会先看见这条测试红，从而知道这是**行为变更**而非 bug 修复；
    ② 它把「只返回第一个」从「没人知道的实现细节」变成「被钉住的已知限制」。
    已在 roadmap/11 登记为待升级项。
    """
    hit = detect_org("华东和华南的销售额对比", _orgs())
    assert hit is not None
    assert hit["org_name"] == "华东", "当前实现只返回第一个命中项"
    # 华南确实是候选之一，只是在排序里排在华东后面。这不是「没匹配上」，
    # 是「匹配上了但被丢弃」——两者的区别决定了它算不算缺陷。
    assert any(o["org_name"] == "华南" for o in _orgs())


def test_上个月不是上月_词表不含上个月():
    """C · 「上个月」不识别（词表里是「上月」），返回 None。

    `TIME_WORDS` 是精确词表匹配（`re.finditer(re.escape(word), query)`），
    不是模糊/近义匹配。「上个月」比「上月」多一个「个」，因此**不命中**。
    `_ABS_MONTH_RE` 也救不了它——那个正则要求「数字 + 月」，「上个月」没有数字。

    为什么必须加：这是最容易让人以为「系统坏了」的一类输入。
    「上个月」是中文里比「上月」更常见的说法，用户问「上个月卖得怎么样」
    会得到**完全没有时间约束**的查询（返回全部历史累计），
    而不是「没听懂，请换一种说法」。spec 只列了 4 个正向词，
    没有一条负向边界——这条把「不认」钉成已知行为而不是偶发故障。
    若将来要把「上个月」加进词表，这条会红，提醒同时更新 spec。
    """
    assert parse_time("上个月的销售额", AS_OF) is None
    # 对照：词表里的正式写法是「上月」，它必须是认的。
    # 没有这个对照，上面那条断言在「整个词表被删空」时也会通过。
    hit = parse_time("上月的销售额", AS_OF)
    assert hit is not None
    assert hit["month_key"] == "2026-11"
    assert hit["start"] == 20261101
    assert hit["end"] == 20261130
