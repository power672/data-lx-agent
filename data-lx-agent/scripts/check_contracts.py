"""只读契约探针：八条，一次跑完，任一失败 exit 1

1. gitignore 误伤：data-lx-agent/app 下的 .py 被 .gitignore 吃掉 → 代码不会进版本库
2. 向量点数一致：Qdrant 集合点数 == meta 元数据行数
3. L0 条款映射：每份基线的 [L0] 小节都要有登记在案的验证器
4. tasks 完成度：在途变更的 tasks.md 须用复选框且全部勾选
5. proposal 格式：在途变更的 proposal.md 须含 `## Why` 与 `## What Changes`
6. 文档数字一致：AGENTS.md / README.md 的关键数字 == 代码与目录真值（14 组）
7. 证据校验：在途变更的任务证据是否属实；需求映射三态是否断裂
8. 过期断言：文档里不得再出现「已知过期」的陈述原串（黑名单 20 条）

只读：不写任何文件。
运行：cd data-lx-agent && uv run python scripts/check_contracts.py
"""


# ── 为什么是「一个文件」──────────────────────────────────────────────────────
#
# 2026-12-25 评估过是否把它拆成包（probes/ + selftest/ + fixtures/）。
# **结论：不拆。** 这个结论必须写下来——否则下一个人会重新论证一遍，
# 而论证过程要重读这 1700 行。
#
# 支持「不拆」的判据三条：
#
#   1. 规模。8 条规则、1 个使用者（CI + 人手动跑）、1 条 CI 流水线。
#      拆包是给「多人并行开发同一工具」或「按需加载」付的成本。这两个条件
#      都不成立：读者从来是通读全文件，从不 `import checks.probe_l0`。
#
#   2. 耦合。8 条规则共享 20+ 个辅助（`_to_int` / `_write` / `_disp_width` /
#      `_pad` / `_count_*` / `_spec_tristate` / `_check` …）。拆包后要么把它们
#      塞进 `common.py`（于是依赖图变成 8 条规则都依赖一个装杂物的模块），
#      要么各拆一份（同一逻辑多份副本，正是这个仓库反复在治的病）。
#
#   3. 「文件短不是目标」。目标是「错了会被发现」。1721 行里 484 行是自检
#      夹具——那是**证明每条规则真的会红**的成本，不是负债。删掉它文件立刻
#      短 28%，但探针就退化成「写了但从没验证过会不会响」。
#
# 拆分的触发条件（三条任一出现才重开这个讨论；见 `roadmap/11` 待升级项）：
#
#   ① 规则数 ≥ 15（现在 8）——数量到一定程度，通读开始不现实
#   ② 出现第二个使用者（现在只有 1 个）——第二个使用者通常意味着不同的
#      加载方式/输出格式需求，那才是拆分的真实理由
#   ③ 自检夹具 > 700 行（现在 484）——夹具涨到超过源码主体，说明「测工具」
#      本身已成独立工程，该有自己的文件
#
# 被接受的成本四条（都是**知道**而不是**不知道**）：
#
#   · 自检占 28%（484/1721 行）。接受理由见判据 3。
#   · 黑名单用 Python 字面量而非 YAML（`DOC_STALE_BLACKLIST`，171 行含豁免
#     标记与说明）。用 YAML 会让「加一条黑名单」变成改数据文件，看起来更轻，
#     但会失去类型检查与「黑名单与豁免标记写在一起」的可读性。
#   · 无 per-rule 抑制（没有 `# noqa: probe6` 之类）。有抑制就等于允许静默
#     放弃某条规则，而这个工具的整个价值是「不会静默」。要放弃一条规则，
#     就去改代码并说明理由——成本高是对的。
#   · 无 SARIF/JSON 输出。只有人读的终端文本 + exit code。接入 CI 只需要
#     exit code；真要机器可读输出时再谈（那时可能是触发条件 ② 出现）。
#
# ⚠️ 以上四条成本若有一条变得不可接受，先看它是否落在三条触发条件里。
#    不在，说明该改的是这条成本本身，而不是拆文件。
# ─────────────────────────────────────────────────────────────────────────────

import argparse
import asyncio
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

import requests
import yaml
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.conf.app_config import app_config  # noqa: E402

REPO = ROOT.parent

# L0 条款 → 验证器映射（键：<能力>#<标题片段>，宽松匹配：标题含片段即命中）
#
# 值是**人写的说明**。2026-12-25 之前 probe_l0 只校验「键是否登记」、不校验值，
# 因此漂移过 3 次：① 2026-12-14 归属契约实现后仍写「待实现（M1）」（纯文本，
# 机械校验做不到）；② 2026-12-18「eval 13 条复算」过期两代（已在
# doc-baseline-sync 改成不含数字的写法）；③ 2026-12-25 本表「13 条护栏」
# 实际 42 条（l0map-value-check 修掉，并加了自动校验）。
#
# 现在 `_check_l0_value_declarations` 会校验两类数字：`test_xxx(N)` 与
# `N 条护栏`。**改这两类数字时不用手改**——写错会被探针③ 直接判 FAIL。
# 非数字的描述（如「待实现」「eval 全量」）仍无法机械校验，靠人工。
L0_MAP = {
    "sql-security#四道防线": "eval C07 + 单测",
    "sse-protocol#核心字段": "eval 全量 + 前端解析",
    "query-api#鉴权契约": "单测 test_auth(7) + 越权用例 C14/C15/C16",
    "conversation-storage#归属契约": "单测 test_owner_scope(14) + test_route_auth(3) + 404 语义实测",
    "org-scope-auth#行级": "42 条护栏 + 越权 C14/C16 + 注入后 EXPLAIN",
    "retrieval-contract#三路缺一不可": "单测 test_retrieval_contract(13)（节点级+图级降级） + eval C04",
    "metric-governance#唯一来源": "check_meta_yaml（停用指标不入向量库）",
    "metric-governance#口径变更流程": "版本递增 + 变更评审（L2）",
    "metric-governance#口径正确性的证明": "eval 口径类用例复算 + 三轮对照",
    "retrieval-contract#变更规则": "变更提案 + 评审（L2）",
    "sse-protocol#终止帧不变式": "单测 test_silent_termination(3) + eval 全量",
}

# ── 探针⑧ 的已知过期串黑名单 ──────────────────────────────────────────────
#
# 为什么是「黑名单」而不是「通用规则」：2026-12-24 的文档体检发现 72 处过期，
# 探针⑥ 的 12 组数字只覆盖了 5 处，其余 67 处（状态断言 17 / 数字 23 / 命令 7 /
# 基线 10 / 其他 10）一处都没有被自动检查发现，其中 6 处「照做会坏」。
# 但「扫状态词」这类通用规则被放弃了：判据本身写错的概率不比被检查内容低
# （见 roadmap/15-AI协作失效模式.md「判据『应为 8 条』，数法本身错」），
# 且误报比漏报更有害——一条天天喊狼来了的探针，两周内就会被 noqa 掉。
#
# 所以这里只登记「**已经真实错过、且已经修掉**」的原串，每条附两个理由。
# 零误报是硬指标。加新条目必须同时回答：为什么过期、该写成什么。
#
# 每条：(过期串, 为什么过期, 该写成什么)
DOC_STALE_BLACKLIST: list[tuple[str, str, str]] = [
    # ── A1 · 照做会坏的命令 / 文件名（6 处里的 5 处）──
    (
        "build_meta_knowledge -c conf/meta_config.yaml",
        "conf/meta_config.yaml 是旧超市模型配置，已作废；拿它重建知识库会"
        "「成功地把旧知识库写回去」，不报错但结果全错",
        "build_meta_knowledge -c conf/meta_config_chain.yaml",
    ),
    (
        "eval/cases-chain.yaml",
        "用例文件名一直是下划线 cases_chain.yaml，横线那个路径不存在，"
        "照抄会直接 FileNotFoundError",
        "eval/cases_chain.yaml",
    ),
    (
        "质量回退（通过数 < 总数 − 1）",
        "该容差已于 2026-12-16 删除。它允许 1 条失败，与「三轮 ≥2 通过」的契约相反，"
        "会让真错误拿到绿灯（eval/run_eval.py 门禁段有注）",
        "质量回退（任一非 known_fail 用例未过即触发，不打折）",
    ),
    # ── A3 · 过期数字（23 处里的 6 处，取最具辨识度的）──
    (
        "15 节点状态图",
        "工作流已从 15 节点扩到 18 节点（add_node 计数），这是简历里的技术栈描述",
        "LangGraph（18 节点状态图）",
    ),
    (
        "**38 条**",
        "评测基线已从 38 条扩到 42 条（查询链路 37 + 权限辖域 5，其中 C13 是 known_fail，"
        "门禁分母 41）。38 条是 18 条 → 29 条 → 37 条 扩容后的中间态，早就过期",
        "**42 条**",
    ),
    # ── A2 · 状态断言反转（17 处里的 3 处）──
    #
    # ⚠️ 这两条的选词是「撞出来的」，记在这里防止后人改回去：
    #   初版写的是「⬜ 未开始」与「80 条场景集」，一跑就误报 6 处——
    #   00:96 的「⬜ 未开始」是真的未开始（M1 网关不在六阶段内）；
    #   「80 条场景集」在 03/04 是**设计口径**，README:44 甚至明写
    #   「目标设计 80 条，实际 42 条」。黑名单只该收「现状断言」，不该收「设计目标」。
    (
        "待你确认范围后转交",
        "M0-5 指标口径与知识库重建已实施并归档为 chain-knowledge-base，"
        "「待你确认范围后转交」是开工前的话术，照它理解会以为这块还没动",
        "已实施并归档为 chain-knowledge-base",
    ),
    (
        "待实施（未开 change）",
        "16 号流式终止/超时的三期工作已全部落地（endpoint-test / fix-silent-termination），"
        "「未开 change」已不成立",
        "✅ 已交付（endpoint-test / fix-silent-termination）",
    ),
    (
        "没有任何自动检查",
        "AGENTS.md / README.md / roadmap 的关键数字已由探针⑥ 守护（现 14 组），"
        "「没有任何自动检查」是 2026-12-11 的事实，已不成立",
        "关键数字已由探针⑥ 守护（14 组），文字描述仍靠人工",
    ),
    # ── 探针自身的条数（每次加探针都会漂，最该守）──
    (
        "六条探针",
        "探针条数一路从 4 → 6 → 7 → 8，任何一次「六条」都是旧值。"
        "这个数写错会让读者以为自检覆盖率也是旧的",
        "八条探针（现行；check_contracts.py 的 docstring 与 --self-test 为准）",
    ),
    (
        "无权限体系",
        "权限四层（网关鉴权 / 行级辖域 / 列级裁剪 / 指标级）已全部落地并由 5 条越权用例"
        "（C14–C18）守着。写「无权限体系」会让人以为要整个重做，"
        "也抹掉了 60 个权限测试函数的工作",
        "权限四层已落地（见 org-scope-auth 基线 + 越权用例 C14–C18）",
    ),
    # ── 基线陈述（B 批 10 处里的 3 处，均已通过 delta 修掉）──
    (
        "13 条护栏用例",
        "基线 eval-contract 的 Purpose 原写 13 条，实际 42 条。"
        "把条数写进契约本身是错的，已改为「以 eval/cases_chain.yaml 为唯一来源」",
        "护栏用例集（由 eval/cases_chain.yaml 定义，当前 42 条）",
    ),
    (
        "10 条越权用例",
        "越权用例数随评测集演进（现 5 条 scope 类 + chain 里若干），"
        "写死条数必然过期。已改为「逐条有用例覆盖，不写条数」",
        "越权形态逐条有用例覆盖（不写条数）",
    ),
    (
        "MemorySaver 持久化每轮 state",
        "chat_history 的唯一来源是 MySQL chat 库的最近 5 轮；"
        "MemorySaver 只是 LangGraph 进程内 checkpointer，不落库、重启即失",
        "chat_history 唯一来源是 MySQL chat 库最近 5 轮（MemorySaver 仅进程内）",
    ),
    (
        "dw 库 10 张链式表",
        "dw 实际 14 张链式表，其中 10 张入元数据。写成「10 张链式表」"
        "会让人以为建表脚本只建 10 张",
        "dw 库 14 张链式表中的 10 张（fact_target / snapshot_inventory / "
        "ads_store_week / dws_store_cate_day 不入元数据）",
    ),
    # ── 元数据与映射（本轮修过的两组真值）──
    (
        "24 个指标（20 个即时启用，4 个待库存数据）",
        "2026-12-24 实查 meta_config_chain.yaml 为 17 启用 / 7 停用，"
        "20/4 是库存数据未到位时的旧口径",
        "24 个指标（17 启用 / 7 停用，以 meta_config_chain.yaml 的 enabled 为准）",
    ),
    (
        "L0_MAP 已映射 10 条",
        "L0_MAP 现有 11 条登记（探针③ 每轮实报），10 条是 2026-12-11 的旧值",
        "L0_MAP 已映射 11 条",
    ),
    # ── 2026-12-25 补：本轮 9 处新过期里可机械化的 4 条 ──
    #
    # 选词的两处刻意收窄，记在这里防止后人「改回更全的写法」：
    #   ① 用「守住 12 组」而非「12 组数字」：后者会命中
    #      roadmap/11:264「探针⑥ 当时守住 12 组（现 14 组）」——那句是**叙述历史**，
    #      本来就该写 12。用更短的串让豁免标记不必上场，是更稳的做法。
    #   ② 用「6 条探针」而非「6 条」：后者会命中 13:135「6 条单测全绿」，
    #      那是 2026-12 M1 阶段 fetch_store_ids 桩数据踩坑的**真实历史**
    #      （当时确实只有 6 条单测、且全绿），改成 8 条等于篡改记录。
    (
        "守住 12 组",
        "探针⑥ 已从 12 组扩到 14 组（doc-drift-guard，2026-12-25）。"
        "写「守住 12 组」会让读者以为覆盖率还是旧的，进而低估已守护的数字范围",
        "探针⑥ 现守 14 组",
    ),
    (
        "6 条探针",
        "探针条数一路 4 → 6 → 7 → 8。与已有的「六条探针」是不同写法（阿拉伯数字 vs 汉字），"
        "两条都要在表里，缺一条就漏一半",
        "8 条探针",
    ),
    (
        "实际 37 条",
        "评测集已从 37 条扩到 42 条（A3 批修过一次，2026-12-25 又在 06:117 复发，"
        "说明这条特别容易漂）。37 是 18→29→37 扩容后的中间态",
        "实际 42 条",
    ),
    (
        "40 有验证",
        "需求映射三态在 doc-contract-restore（2026-12-25）后变为"
        "39 有验证 / 22 显式无验证 / 8 待补（分母 69）。"
        "那条把「列级投影裁剪」从 MAPPED 改判为 no_machine_check，"
        "因为原判据测的是代码常量路径、而契约要求元数据驱动——欠账不该冒充已验证",
        "39 有验证",
    ),
]

# 豁免标记：命中行**同一行**含任一标记即视为「这是历史叙述，不是现状断言」。
#
# ⚠️ 只看同一行，不跨行判断。跨行（比如往上下各看两行找「当时」）会让规则
# 难以预测：同一句话因为上方多了一个空行就从 FAIL 变 PASS，没人能预期。
# 同行的代价是豁免必须写在该行里，但这是可以教会的规则。
#
# 标记选词的理由：
#   当时 / 历史 / 快照 / 曾 —— 明确的时间限定，作者已声明「这不是现状」
#   已解除 / 不再 / 已作废  —— 明确的状态否定
#   （2026-               —— 括号日期，本仓约定用来标注「某次实查/某时点」
#   勿                    —— 警告读者不要照做（如「勿用于构建」）
#   Exempt                —— 留给外部的显式逃生门
DOC_STALE_EXEMPT_MARKS = (
    "当时",
    "历史",
    "快照",
    "已解除",
    "不再",
    "曾",
    "（2026-",
    "已作废",
    "勿",
    "Exempt",
)

# 探针⑧ 的扫描范围（相对 REPO）。刻意**不**递归 openspec/：
#   openspec/changes/archive/** 是归档原文，改它等于篡改历史记录；
#   openspec/specs/** 是基线，由探针⑦（spec_verifiers）另管，两套规则不要混。
DOC_STALE_SCAN_FILES = ("AGENTS.md", "README.md", "openspec/project.md")
DOC_STALE_SCAN_GLOB = ("openspec/roadmap/*.md",)


def _count_enabled_metrics(root: Path) -> int:
    """conf/meta_config_chain.yaml 里 metrics 中 enabled: true 的条数。

    用 yaml 解析而不是 grep：`enabled: true` 在 tables 段不存在，
    但靠文本计数一旦将来 tables 也长出 enabled 字段就会静默多算。
    解析失败返回 -1（与 _count_tests 同约定：拿不到真值宁可报错）。
    """
    cfg = root / "conf" / "meta_config_chain.yaml"
    try:
        data = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return -1
    metrics = data.get("metrics") or []
    return sum(1 for m in metrics if isinstance(m, dict) and m.get("enabled") is True)


def _count_metric_totals(root: Path) -> int:
    """conf/meta_config_chain.yaml 里 metrics 的总条数。"""
    cfg = root / "conf" / "meta_config_chain.yaml"
    try:
        data = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return -1
    return len(data.get("metrics") or [])


def _spec_tristate(root: Path) -> tuple[int, int, int, int] | None:
    """复算需求映射三态，返回 (MAPPED, no_machine_check, UNMAPPED, 总数)。

    为什么不直接 subprocess 调 `check_evidence.py --specs`：
    实测要 **39 秒**——它对 14 条 `pytest_collects` 判据逐条起子进程收集用例。
    把它塞进每轮都跑的探针⑥，等于让探针从 44 秒变成 80 秒，
    而我们要的只是四个分类计数，不需要「判据当前是否成立」的那部分开销。

    代价与边界（必须如实记在这里）：本函数**不执行**判据，只判「登记了什么类型」。
    所以它数出的 MAPPED 包含「登记了判据但当前不成立」的条目——
    那种情况属于 BROKEN，由探针⑦ 的 `--specs` 负责响亮 FAIL。
    两者分工：⑦ 判「成立与否」（慢、全量），⑥ 判「计数是否与文档一致」（快、只看登记）。

    与 check_evidence 的 `check` 字段口径保持一致：
      · 无条 → UNMAPPED
      · check 在 ("no_machine_check", "manual") → no_machine_check（显式无验证）
      · 其余 → MAPPED
    """
    repo = root.parent
    specs = repo / "openspec" / "specs"
    verifiers = repo / "openspec" / "spec_verifiers.yaml"
    try:
        data = yaml.safe_load(verifiers.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return None
    mappings = data.get("mappings")
    if not isinstance(mappings, dict):
        return None

    reqs: list[str] = []
    if not specs.is_dir():
        return None
    for spec_md in sorted(specs.glob("*/spec.md")):
        cap = spec_md.parent.name
        for line in spec_md.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^###\s+Requirement:\s*(.+?)\s*$", line)
            if m:
                reqs.append(f"{cap}#{m.group(1)}")

    mapped = no_machine = unmapped = 0
    for key in reqs:
        check = mappings.get(key)
        if not check:
            unmapped += 1
        elif isinstance(check, dict) and check.get("check") in ("no_machine_check", "manual"):
            no_machine += 1
        else:
            mapped += 1
    return mapped, no_machine, unmapped, len(reqs)


def probe_doc_stale(root: Path | None = None) -> tuple[bool, int, list[str]]:
    """探针⑧：文档里是否还残留「已知过期」的陈述原串。

    设计取舍见 DOC_STALE_BLACKLIST 与 DOC_STALE_EXEMPT_MARKS 的注释。
    一句话：**零误报优先**，只守已经真实咬过人的地方。

    返回 (ok, 检查的文件数, problems)。
    """
    root = root if root is not None else ROOT
    repo = root.parent
    targets: list[Path] = [repo / rel for rel in DOC_STALE_SCAN_FILES]
    for pattern in DOC_STALE_SCAN_GLOB:
        targets.extend(sorted(repo.glob(pattern)))
    targets = [p for p in targets if p.is_file()]

    problems: list[str] = []
    for path in targets:
        rel = path.relative_to(repo).as_posix()
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if any(mark in line for mark in DOC_STALE_EXEMPT_MARKS):
                continue  # 同行有豁免标记：这是历史叙述，不是现状断言
            for stale, why, should_be in DOC_STALE_BLACKLIST:
                if stale in line:
                    problems.append(
                        f"{rel}:{lineno} 命中过期陈述「{stale}」\n"
                        f"         为什么过期：{why}\n"
                        f"         该写成：{should_be}"
                    )
    return (not problems), len(targets), problems


def _db_count(sql: str) -> int:
    """在 meta 库上取单值计数。"""

    async def _run() -> int:
        cfg = app_config.db_meta
        url = (
            f"mysql+asyncmy://{cfg.user}:{cfg.password}"
            f"@{cfg.host}:{cfg.port}/{cfg.database}?charset=utf8mb4"
        )
        engine = create_async_engine(url, pool_pre_ping=True)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text(sql))
                return int(result.scalar_one())
        finally:
            await engine.dispose()

    return asyncio.run(_run())


def _qdrant_points(collection: str) -> int:
    cfg = app_config.qdrant
    url = f"http://{cfg.host}:{cfg.port}/collections/{collection}"
    resp = requests.get(url, timeout=5)
    resp.raise_for_status()
    return int(resp.json()["result"]["points_count"])


def probe_gitignore() -> tuple[bool, list[str]]:
    """探针①：app 下的 .py 是否被 .gitignore 误伤。"""
    files = sorted(
        p.relative_to(REPO).as_posix() for p in (ROOT / "app").rglob("*.py")
    )
    proc = subprocess.run(
        ["git", "-C", str(REPO), "check-ignore", "--stdin"],
        input="\n".join(files),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    ignored = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    return (not ignored), ignored


def probe_points() -> tuple[bool, str, list[str]]:
    """探针②：Qdrant 点数与 meta 行数是否一致。"""
    col_actual = _qdrant_points("data-lx-agent-column")
    col_expect = _db_count("SELECT COUNT(*) FROM meta.column_info")
    met_actual = _qdrant_points("data-lx-agent-metric")
    met_expect = _db_count("SELECT COUNT(*) FROM meta.metric_info WHERE enabled = 1")

    detail = f"column {col_actual}/{col_expect}, metric {met_actual}/{met_expect}"
    problems = []
    if col_actual != col_expect:
        problems.append(f"column 实际 {col_actual} ≠ 期望 {col_expect}")
    if met_actual != met_expect:
        problems.append(f"metric 实际 {met_actual} ≠ 期望 {met_expect}")
    return (not problems), detail, problems


def probe_l0(
    root: Path | None = None, l0_map: dict[str, str] | None = None
) -> tuple[bool, int, list[str]]:
    """探针③：每份基线的 [L0] 小节是否都有登记的验证器（并校验值里的数字）。

    两件事：
      1. **键**：每个 `[L0]` 条款是否在 L0_MAP 里登记（原职责，未变）；
      2. **值**：L0_MAP 值里写死的数字是否与真值一致（l0map-value-check 新增）。
         详见 `_check_l0_value_declarations` 的注释。

    l0_map 可注入，供 --self-test 用最小夹具，不依赖真实仓库。
    """
    root = root if root is not None else ROOT
    mapping = L0_MAP if l0_map is None else l0_map
    specs = root.parent / "openspec" / "specs"
    headings: list[tuple[str, str]] = []
    for spec in sorted(specs.glob("*/spec.md")):
        cap = spec.parent.name
        for line in spec.read_text(encoding="utf-8").splitlines():
            if not line.startswith(("## ", "### ")) or "[L0]" not in line:
                continue
            title = line.lstrip("#").strip()
            headings.append((cap, title))

    problems: list[str] = []
    for cap, title in headings:
        hit = any(
            key.split("#", 1)[0] == cap and key.split("#", 1)[1] in title
            for key in mapping
        )
        if not hit:
            problems.append(f"{cap}: {title}")

    # 值校验：即使某个条款没登记，其余已登记的值仍要查——两类问题是独立的。
    problems.extend(_check_l0_value_declarations(root, mapping))

    return (not problems), len(headings), problems


def probe_tasks(root: Path | None = None) -> tuple[bool, int, list[str]]:
    """探针④：在途变更的 tasks.md 是否用复选框且全部完成。

    与探针⑦的职责划分：变更有 `tasks.evidence.yaml` 时，勾选是否属实
    由 ⑦ 判定（它会同时看「勾没勾」与「证据成立不成立」），④ 不再数未勾项，
    只确认复选框格式仍在——否则同一件「没做完」会被两条探针重复报一次。
    """
    root = root if root is not None else ROOT
    changes = root.parent / "openspec" / "changes"
    problems = []
    total = 0
    delegated = 0
    for change_dir in sorted(changes.iterdir()):
        if not change_dir.is_dir() or change_dir.name == "archive":
            continue
        tasks = change_dir / "tasks.md"
        if not tasks.is_file():
            continue
        total += 1
        text = tasks.read_text(encoding="utf-8")
        boxes = [
            line.strip()
            for line in text.splitlines()
            if re.match(r"^\s*[-*] \[", line)
        ]
        if not boxes:
            problems.append(
                f"{change_dir.name}/tasks.md 无复选框，openspec archive 不会校验完成度"
            )
            continue
        # 有证据文件 → 完成度交由 ⑦ 判定，这里只管格式
        if (change_dir / "tasks.evidence.yaml").is_file():
            delegated += 1
            continue
        unchecked = sum(1 for line in boxes if re.match(r"^[-*] \[ \]", line))
        if unchecked:
            problems.append(f"{change_dir.name}/tasks.md 有 {unchecked} 项未完成")
    return (not problems), total, problems, delegated


def probe_evidence(root: Path | None = None) -> tuple[bool, int, list[str]]:
    """探针⑦：在途变更的任务证据是否属实；基线需求映射是否断裂。

    实现方式：**subprocess 调 check_evidence.py**，而非 import 其函数。

    选 subprocess 的理由：
    - check_evidence 会 `asyncio.run()` 建库引擎；本脚本在探针②里已用
      自己的 asyncio.run() 跑过数据库查询，同进程内再嵌套容易踩事件循环
    - 它与本脚本是两个独立工具，通过 exit code 契约解耦，任一方内部重构
      不影响另一方；import 会把两者的模块级副作用（sys.path、配置加载）缠在一起
    - 代价是慢一点（多一次解释器启动，约 0.3s），对每轮一次的探针可接受

    与探针④的分工：④ 在发现 `tasks.evidence.yaml` 时直接跳过该变更
    （报「由 ⑦ 接管」），避免「没做完」被两条探针重复报。
    """
    root = root if root is not None else ROOT
    changes = root.parent / "openspec" / "changes"
    script = root / "scripts" / "check_evidence.py"
    problems: list[str] = []
    scope_count = 0

    if not script.is_file():
        return False, 0, [f"找不到 {script.relative_to(root.parent).as_posix()}"]

    def _run(args: list[str]) -> tuple[bool, str]:
        # 判据 15 两端都要设：encoding= 管父进程解码，env 里的
        # PYTHONIOENCODING 管子进程编码。被调方 check_evidence.py 的输出
        # 含中文（「PASS（无 BROKEN；UNMAPPED 68 条待补齐）」），
        # 只设 encoding 等于赌它不写中文。
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.run(
            [sys.executable, str(script), *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=180,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode == 0, out

    # ── 每个在途变更的任务证据 ──
    for change_dir in sorted(changes.iterdir()):
        if not change_dir.is_dir() or change_dir.name == "archive":
            continue
        if not (change_dir / "tasks.evidence.yaml").is_file():
            continue  # 无证据文件：由探针④ 按未勾项数兜底
        scope_count += 1
        ok, out = _run(["--change", change_dir.name])
        if not ok:
            detail = _summarize_evidence(out)
            problems.append(f"{change_dir.name}/tasks.evidence.yaml {detail}")

    # ── 基线需求映射 ──
    if (root.parent / "openspec" / "spec_verifiers.yaml").is_file():
        scope_count += 1
        ok, out = _run(["--specs"])
        if not ok:
            detail = _summarize_evidence(out)
            problems.append(f"spec_verifiers.yaml {detail}")

    return (not problems), scope_count, problems


def _summarize_evidence(out: str) -> str:
    """从 check_evidence 的输出里摘出有用的一两行，别把整段贴进探针。"""
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    for ln in lines:
        if "FAIL：" in ln:
            return ln.replace("[check_evidence] FAIL：", "")
    for ln in lines:
        if ln.startswith("✗"):
            return ln.lstrip("✗ ")
    return lines[-1] if lines else "无输出"


def probe_proposal(root: Path | None = None) -> tuple[bool, int, list[str]]:
    """探针⑤：在途变更的 proposal.md 是否含 `## Why` 与 `## What Changes`。"""
    root = root if root is not None else ROOT
    changes = root.parent / "openspec" / "changes"
    problems = []
    total = 0
    for change_dir in sorted(changes.iterdir()):
        if not change_dir.is_dir() or change_dir.name == "archive":
            continue
        proposal = change_dir / "proposal.md"
        if not proposal.is_file():
            continue
        total += 1
        heads = [
            line.strip()
            for line in proposal.read_text(encoding="utf-8").splitlines()
            if line.startswith("## ")
        ]
        if not any(h.startswith("## Why") for h in heads):
            problems.append(f"{change_dir.name}/proposal.md 缺 ## Why")
        if not any(h.startswith("## What Changes") for h in heads):
            problems.append(f"{change_dir.name}/proposal.md 缺 ## What Changes")
    return (not problems), total, problems


def _count_add_node(root: Path) -> int:
    """graph.py 里 add_node 的调用次数。"""
    graph_py = root / "app" / "agent" / "graph.py"
    return len(re.findall(r"\badd_node\(", graph_py.read_text(encoding="utf-8")))


def _count_eval_cases(root: Path) -> int:
    """eval/cases_chain.yaml 的用例条数（`- id:` 行数）。"""
    cases = root / "eval" / "cases_chain.yaml"
    return len(
        re.findall(r"^- id:", cases.read_text(encoding="utf-8"), flags=re.MULTILINE)
    )


# ── 探针③ 的值校验（l0map-value-check，2026-12-25）───────────────────────
#
# 背景：L0_MAP 的值是**人写的说明**，probe_l0 原先只校验「键有没有登记」，
# 不校验值属不属实。check_contracts.py:37-39 自注过这一点，并记下
# 2026-12-14 那一次（归属契约实现后表里仍写「待实现（M1）」）。
# 已观测 3 次漂移，其中 2 次是可机械化的数字，本函数守这两类：
#
#   A. `test_xxx(N)` —— N 与 tests/test_xxx.py 里 `def test_` 的函数数比对
#   B. `N 条护栏`    —— N 与 eval/cases_chain.yaml 的 `- id:` 条数比对
#
# ⚠️ 为什么不查反向（tests/ 下每个 test_*.py 是否被某条 L0_MAP 提到）：
#   本表的定义域是「**[L0] 条款**」，不是「测试文件」。仓库里有大量 test_*.py
#   服务于 L1/L2 条款或不直接对应任何基线条目（test_access_plan.py 守的是重构
#   不变量、test_request_id.py 守的是契约违约 #4）。若强查反向，要么把它们全
#   登记进来（L0_MAP 就变成测试清单，不再是「L0 条款映射」），要么给每条加豁免
#   标记（那就成了第二个黑名单，且必然越加越长）。**故意不查。**
#
# ⚠️ 与探针⑧ 的分工：③ 管「这个位置的值对不对」（结构校验，覆盖所有 N 条护栏）；
#   ⑧ 管「那个已知错串有没有在别处复现」（黑名单，只认登记过的原串）。
#   实例：L0_MAP 曾写「13 条护栏」（无「用例」二字），⑧ 的黑名单条目是
#   「13 条护栏用例」，字符串不匹配而漏网；③ 上线后按类型拦住它。
_L0_TEST_DECL_RE = re.compile(r"test_([a-z_0-9]+)\((\d+)\)")
_L0_GUARD_DECL_RE = re.compile(r"(\d+)\s*条护栏")
_L0_EVAL_DECL_RE = re.compile(r"eval\s+(\d+)\s*条")
_L0_TEST_FUNC_RE = re.compile(r"^(?:async\s+)?def\s+test_", flags=re.MULTILINE)


def _count_test_funcs(path: Path) -> int:
    """数测试文件里 `def test_`（含 async）的函数个数。

    ⚠️ 刻意**不**用 `_count_tests`（那个跑 pytest --collect-only）：两者口径不同。
    L0_MAP 写的是「test_auth(7)」这种**函数条数**；collect 数会把 parametrize
    展开成多条用例，与声明值对不上反而制造假报警。两个数都对，对应不同问题。
    """
    return len(_L0_TEST_FUNC_RE.findall(path.read_text(encoding="utf-8")))


def _check_l0_value_declarations(
    root: Path, l0_map: dict[str, str] | None = None
) -> list[str]:
    """校验 L0_MAP 值里写死的数字是否与真值一致（检查 A + 检查 B）。

    l0_map 可注入：自检用它在临时目录里造最小夹具，避免依赖真实仓库
    （否则真仓库一变、自检跟着漂）。
    """
    problems: list[str] = []
    mapping = L0_MAP if l0_map is None else l0_map

    n_cases: int | None = None
    for key, value in mapping.items():
        # 检查 A：test_xxx(N) 与真实函数数
        for name, declared in _L0_TEST_DECL_RE.findall(value):
            test_file = root / "tests" / f"test_{name}.py"
            if not test_file.is_file():
                problems.append(
                    f"{key}: test_{name}({declared}) 指向的文件不存在"
                    f"（应位于 tests/test_{name}.py）"
                )
                continue
            actual = _count_test_funcs(test_file)
            if int(declared) != actual:
                problems.append(
                    f"{key}: test_{name} 声明 {declared} 条，实际 {actual} 条"
                )

        # 检查 B：N 条护栏 与评测用例数
        guard_decls = _L0_GUARD_DECL_RE.findall(value)
        if guard_decls:
            if n_cases is None:
                cases_file = root / "eval" / "cases_chain.yaml"
                n_cases = _count_eval_cases(root) if cases_file.is_file() else -1
            for declared in guard_decls:
                if n_cases < 0:
                    problems.append(
                        f"{key}: 声明 {declared} 条护栏，但 eval/cases_chain.yaml 不存在，"
                        "无法核对真值"
                    )
                elif int(declared) != n_cases:
                    problems.append(
                        f"{key}: 声明 {declared} 条护栏，实际 {n_cases} 条"
                    )

        # 扩展位：`eval N 条`。当前 L0_MAP 里无此写法，留位是因为它和上面两类
        # 同属「把可数的东西写进人写的说明」，下一处漂移很可能长成这个形状。
        for declared in _L0_EVAL_DECL_RE.findall(value):
            if n_cases is None:
                cases_file = root / "eval" / "cases_chain.yaml"
                n_cases = _count_eval_cases(root) if cases_file.is_file() else -1
            if n_cases >= 0 and int(declared) != n_cases:
                problems.append(
                    f"{key}: 声明 eval {declared} 条，实际 {n_cases} 条"
                )

    return problems


def _count_probes() -> int:
    """本文件里 probe_ 开头的探针函数个数。"""
    me = Path(__file__).resolve()
    return len(re.findall(r"^def probe_", me.read_text(encoding="utf-8"), flags=re.MULTILINE))


# ── 三态数字的多副本校验（探针⑥ 第 14 组）─────────────────────────────────
#
# 背景：`roadmap/11` 里三态数（39 / 22 / 8 / 69）写着 **3 处**，格式还不一样：
#   :135  表格行，一行内 4 个数   `MAPPED **39** / ... / BROKEN 0，合计 69`
#   :137  引用块第一行            `... MAPPED **39** /`
#   :138  引用块第二行            `` `no_machine_check` **22** / UNMAPPED **8**，合计 **69** ``
#
# 原来的第 14 组是一条 (file, label, regex, expect) 元组，正则只匹配 :135 那种
# 单行格式，**另两处不守**。于是只改 :137-138 时探针会说「一致」，而文档内部
# 已经自相矛盾。
#
# 这不是「数字从哪来」的问题（那是派生，已由第 14 组算真值解决），是「同一份
# 事实写了几份」的问题——与 2026-12-24 体检发现 72 处的病根同源：**副本越多，
# 改漏一处越难发现，且漏改的那处反而更像权威**。
#
# 所以这里不追求「一条正则抓全部」，而是**逐行扫、两种格式分别试**，并把命中
# 处数报出来：处数变化本身就是要看见的信息（删副本是好事，但不该静默）。

_EXPECT_TRISTATE_COPIES = 3
"""期望的副本处数。

写在常量里而不是散在文案里：处数有意义（少了说明有人合并了副本，多了说明有人
又抄了一份），但它**不是 FAIL 判据**——删副本是好事。处数变化只提示。
"""

# 格式 A：一行内 4 个数（表格行）
_TRISTATE_ONE_LINE_RE = re.compile(
    r"MAPPED \*\*(\d+)\*\* / `no_machine_check` \*\*(\d+)\*\* / "
    r"UNMAPPED \*\*(\d+)\*\* / BROKEN \d+，合计 (\d+)"
)

# 格式 B：拆成两行（引用块）。第一行以 `MAPPED **N** /` 结尾，第二行以
# `` `no_machine_check` **N** `` 开头。刻意不做「跨任意行」的宽松匹配：
# 只允许**紧邻两行**，否则一份文档里隔了 50 行的两段数字会被拼成一处，
# 掩盖真正的错误。
_TRISTATE_L1_RE = re.compile(r"MAPPED \*\*(\d+)\*\*\s*/\s*$")
_TRISTATE_L2_RE = re.compile(
    r"^>?\s*`no_machine_check` \*\*(\d+)\*\* / UNMAPPED \*\*(\d+)\*\*，合计 \*\*(\d+)\*\*"
)


def _check_tristate_copies(
    root: Path, n_mapped: int, n_nomachine: int, n_unmapped: int
) -> tuple[list[str], int]:
    """扫 `roadmap/11` 里所有三态副本，逐个比对；返回 (问题列表, 命中处数)。

    为什么单独成函数而不是继续塞进 `checks` 那张表：
    那张表的语义是「**恰好命中 1 处**」（`len(hits) != 1` 就 FAIL），而这里要的
    恰恰是「命中 N 处、每处都对」。两种语义混在一起，改任何一边都会误伤另一边。

    ── 计数口径：**按行**算一处，不按「逻辑副本」算 ──
    三处副本有两种排版：
      :135  一行装下 4 个数（`MAPPED **39** / … / BROKEN 0，合计 69`）
      :137  只装 MAPPED 一个数（`MAPPED **39** /`）
      :138  装其余三个数（`` `no_machine_check` **22** / UNMAPPED **8**，合计 **69** ``）
    所以按行独立校验、按行计数：:135 一处验 4 个数，:137 一处验 1 个数，
    :138 一处验 3 个数，合计 3 处。

    这个口径不是随便定的，是被「报错要准」逼出来的：若把 :137+:138 合并成一处，
    那么改错 :138 时报的行号只能是 :137（合并段起点），而改的明明是 :138 ——
    用户拿到「:137 错了」还得自己去那一带找，等于把探针该干的活退回给人。

    报错**带行号**：三处副本格式不同、行距不同，「哪一处错了」不写清楚就得靠
    人再 grep 一遍，而这种重复劳动正是探针要消灭的。
    """
    rel = "openspec/roadmap/11-进度总览.md"
    path = root.parent / rel
    total = n_mapped + n_nomachine + n_unmapped

    if not path.is_file():
        return ([f"{rel} 三态副本：文件不存在，无法校验"], 0)

    lines = path.read_text(encoding="utf-8").splitlines()
    problems: list[str] = []
    found = 0

    def _verify(lineno: int, got: tuple, expect: tuple, form: str) -> None:
        nonlocal found
        found += 1
        if got != expect:
            problems.append(
                f"{rel}:{lineno} 三态副本（{form}）期望 {list(expect)} "
                f"实际 {list(got)}"
            )

    for idx, line in enumerate(lines):
        lineno = idx + 1

        one = _TRISTATE_ONE_LINE_RE.search(line)
        if one:
            _verify(lineno, tuple(_to_int(g) for g in one.groups()),
                    (n_mapped, n_nomachine, n_unmapped, total), "整行 4 数")
            continue

        l1 = _TRISTATE_L1_RE.search(line)
        if l1:
            # 必须是「本行只有 MAPPED + 下一行接其余三数」这个组合，才认作
            # 三态引用块。刻意不做「跨任意行」的宽松匹配：隔了几十行的两段
            # 数字被拼成一处，会掩盖真正的错误。
            nxt = lines[idx + 1] if idx + 1 < len(lines) else ''
            if _TRISTATE_L2_RE.search(nxt):
                _verify(lineno, (_to_int(l1.group(1)),), (n_mapped,), "引用块首行")
                continue

        l2 = _TRISTATE_L2_RE.search(line)
        if l2:
            _verify(lineno, tuple(_to_int(g) for g in l2.groups()),
                    (n_nomachine, n_unmapped, total), "引用块续行")

    if found == 0:
        # 一处都没扫到：多半是句式被改得连正则都不认了。这与「只改了数字」
        # 不同，必须 FAIL —— 否则整个校验静默失效，比不装还糟。
        problems.append(
            f"{rel} 三态副本：一处都没找到（两种格式均未命中，"
            f"句式可能被改；期望 {_EXPECT_TRISTATE_COPIES} 处）"
        )
    return problems, found


def _count_tests(root: Path) -> int:
    """跑 `pytest --collect-only -q` 取用例数（「N tests collected」那行）。

    为什么真的去收集而不是数 `def test_`：
    parametrize 会让一个函数展开成多条用例，数函数会少算。收集数是 pytest
    自己的口径，也是「单测 N 条」这句话唯一说得清的真值。

    代价：约 2–3 秒（要 import 整个 app 包）。可接受——这个数字 2026 年内漂过
    多次（14 → 94 → 102 → … → 253），再让它免检才是真贵。

    ⚠️ 此处**不写死当前值**（那个 253 只是「漂到过这里」的记录，不是断言）。
    当前值由本函数自己算，文档里的声明值由探针⑥ 第 6 组比对。
    在注释里写死当前值，本身就是这轮在治的病：同一份事实写两遍，改一处漏一处。

    失败处理：返回 -1 而不是抛异常。拿不到真值时，调用方会把「注释里的数字
    ≠ -1」判成 FAIL，而不是静默通过——宁可报错也不假装一致。
    """
    try:
        # 判据 15 两端都要设。这里解码失败的代价比别处更大：下面只捕
        # OSError / SubprocessError，而 UnicodeDecodeError 是 ValueError 的
        # 子类，**接不住**——一旦乱码，探针⑥ 不是返回 -1，而是直接把整个
        # check_contracts 打崩，六条探针一起失声。errors="replace" + env
        # 两层保险：前者保证不抛，后者保证不乱码。
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests/"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=180,
        )
    except (OSError, subprocess.SubprocessError):
        return -1
    m = re.search(r"(\d+) tests? collected", proc.stdout)
    return int(m.group(1)) if m else -1


_CN_DIGITS = {
    "零": 0, "一": 1, "二": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}


def _to_int(token: str) -> int:
    """把「7」或「七」这类数字写法统一成 int。"""
    if token.isdigit():
        return int(token)
    if token == "十":
        return 10
    if token.startswith("十"):
        return 10 + _CN_DIGITS[token[1]]
    if token.endswith("十"):
        return _CN_DIGITS[token[0]] * 10
    if "十" in token:
        tens, ones = token.split("十", 1)
        return _CN_DIGITS[tens] * 10 + _CN_DIGITS[ones]
    return _CN_DIGITS[token]


def probe_doc_facts(
    root: Path | None = None, n_tests_override: int | None = None
) -> tuple[bool, int, list[str], int]:
    """探针⑥：AGENTS.md / README.md 的关键数字是否与真值一致。

    返回 `(ok, 校验组数, 问题列表, 三态副本处数)`。第 4 项单独返回而不是塞进
    问题列表：处数变化**不是**失败（删副本是好事），但必须让人看见——
    「只扫到 1 处」和「3 处全都一致」在「全部一致」这句话里长得一样，
    而前者意味着另外两处已经被删或改得不认识了。

    每组数字的正则必须恰好命中 1 处：命中 0 处说明句式被改，
    命中多处说明重复表述，两者都按失败处理（无法判定该信哪个）。
    例外是三态那组，它故意有 3 处副本，由 `_check_tristate_copies` 单独处理，
    语义是「命中 N 处、每处都要对、报行号」。

    n_tests_override：仅供自检注入。自检在临时目录里造假仓库，那里没有可收集
    的测试用例，真跑 pytest 只会得到 0；故由夹具显式声明「单测条数」的真值，
    否则合规样本永远 FAIL。生产路径（override=None）始终真跑 pytest。
    """
    root = root if root is not None else ROOT
    specs = root.parent / "openspec" / "specs"
    changes = root.parent / "openspec" / "changes"
    archive = changes / "archive"
    n_nodes = _count_add_node(root)
    n_cases = _count_eval_cases(root)
    n_specs = len([p for p in specs.iterdir() if p.is_dir()])
    n_changes = len([p for p in archive.iterdir() if p.is_dir()])
    n_probes = _count_probes()
    n_tests = n_tests_override if n_tests_override is not None else _count_tests(root)
    n_metrics_on = _count_enabled_metrics(root)
    n_metrics_all = _count_metric_totals(root)
    tristate = _spec_tristate(root)
    n_mapped = tristate[0] if tristate else -1
    n_nomachine = tristate[1] if tristate else -1
    n_unmapped = tristate[2] if tristate else -1

    checks = [
        ("AGENTS.md", "节点数", r"(\d+) 个节点", n_nodes),
        ("AGENTS.md", "护栏数", r"(\d+) 条护栏", n_cases),
        ("AGENTS.md", "基线数", r"(\d+) 份基线", n_specs),
        ("AGENTS.md", "变更数", r"(\d+) 个变更", n_changes),
        ("AGENTS.md", "探针条数", r"check_contracts\.py[ \t]*([0-9一二三四五六七八九十]+)[ \t]*条", n_probes),
        # 单测条数：今年已漂 3 次（14→94→102），纳入探针后不再免检。
        # 真值取自 pytest --collect-only（含 parametrize 展开）。
        ("AGENTS.md", "单测条数", r"# 守卫单测（(\d+) 条）", n_tests),
        ("README.md", "节点数", r"LangGraph（(\d+) 节点）", n_nodes),
        ("README.md", "护栏用例数", r"(\d+) 条护栏用例", n_cases),
        # roadmap/README 的数字都锚定到表格行或标题行，避免宽泛匹配多处命中
        ("openspec/roadmap/README.md", "归档变更数", r"## 二、迭代时间线（(\d+) 个归档变更）", n_changes),
        ("openspec/roadmap/README.md", "节点数", r"\| 节点 \| (\d+) 个 \|", n_nodes),
        ("openspec/roadmap/README.md", "护栏数", r"\| 评测 \| (\d+) 条护栏 \d+/\d+ \|", n_cases),
        # roadmap/11 的「最近归档」也写了一遍归档数，此前无守护：
        # 2026-12-14 归档 housekeeping 时它停在 32，两处都改了才对上。
        # 同一真值副本越多，越要一起纳入，否则改漏一处反而更难发现。
        ("openspec/roadmap/11-进度总览.md", "最近归档数", r"共 (\d+) 个。完整时间线见", n_changes),
        # ── 第 13 组：指标数与启用数 ──
        # 12-09 写「20 启用」，12-24 实查 17 启用；这个数在 roadmap/11、AGENTS.md、
        # 08-设计 里各写一遍，改漏一处就自相矛盾。真值从 meta_config_chain.yaml
        # 的 metrics[].enabled 解析（不用 grep：tables 段将来长出 enabled 会静默多算）。
        #
        # 锚点带上「知识库层」与「字段」：单写 `24 指标（N 启用）` 会同时命中
        # :23 现状表与 :362 历史快照（后者写 20 启用，是 12-09 的真实状态，不许改）。
        # 带上前缀就只剩 1 处，历史快照自然不受影响。
        #
        # ⚠️ 真值一律走捕获组比对，**不嵌进正则**。初版把总指标数写成
        #    str(n_metrics_all) 拼进 pattern，夹具造 3 个指标时正则就变成
        #    「3 指标（」，与文档里写死的 24 对不上 → 命中 0 处。
        #    正则里出现真值，等于让「句式」随「数据」变，是自检抓出来的。
        (
            "openspec/roadmap/11-进度总览.md",
            "指标数与启用数",
            r"知识库层 \| \d+ 表 / \d+ 字段 / (\d+) 指标（(\d+) 启用）",
            (n_metrics_all, n_metrics_on),
        ),
        # ── 第 14 组：需求映射三态 ──
        # ⚠️ 本组**不在**这张表里，由 `_check_tristate_copies` 单独处理。
        # 原因：本表的语义是「恰好命中 1 处」（命中 0 或多处都算 FAIL），而三态
        # 数在 roadmap/11 里有 3 处副本、格式还不统一，需要「命中 N 处、每处都对
        # 也都要对，且报行号」。把两种语义塞进一张表，改哪边都会误伤另一边。
        #
        # 历史：本组曾在这里登记过一条只匹配单行格式的正则（:135），另两处
        # （:137-138 的引用块）不守 —— 只改引用块时探针会说「一致」。
        # 详见 `_check_tristate_copies` 上方的注释。
    ]

    # ── 为什么这三类数字「故意不纳入」──
    # （写在这里而不是 proposal 里，因为下一任维护者只读代码）
    #
    # · 248 单测：已在上面第 6 组（AGENTS.md 的 `# 守卫单测（N 条）`）。
    #   不重复登记——同一真值在同一张表里出现两次，两处口径一旦分叉，
    #   探针自己就成了漂移源。
    # · 41 条 gold_sql：它由「42 条 − 1 条 known_fail」推出，已被第 2 组
    #   （护栏数 = _count_eval_cases）间接约束。写死 41 的话，下次加用例
    #   要同时改文档与探针表两处，反而多一个漏改点。
    # · 60 个权限测试函数：按文件名逐个统计，**新增一个测试文件就变**。
    #   它是「当时有多厚」的度量，不是契约级不变量。体检那次修它用的是
    #   「逐文件 7+6+14+3+21+3+2+4」手工核对——这种事适合一次性追溯，
    #   不适合每轮跑。
    #
    # 判据：探针只守「错了会让人照做坏事」或「契约级不变量」的数字，
    # 不守「越多越好」的度量。

    problems = []
    for rel_path, label, pattern, expect in checks:
        # expect 既可以是单个 int，也可以是元组（多捕获组，如三态那 4 个数）
        expects = expect if isinstance(expect, tuple) else (expect,)
        if any(e < 0 for e in expects):
            # 真值取不到（pytest 收集失败/超时）。不静默放过：这正是
            # 「字段无人解析就会说谎」的场景，宁可报错也不假装一致。
            problems.append(
                f"{rel_path} {label} 真值无法确定（pytest --collect-only 或 "
                f"meta_config_chain.yaml / spec_verifiers.yaml 解析失败），"
                f"无法校验注释里的数字是否属实"
            )
            continue
        text = (root.parent / rel_path).read_text(encoding="utf-8")
        hits = re.findall(pattern, text)
        if len(hits) != 1:
            problems.append(
                f"{rel_path} {label} 正则命中 {len(hits)} 处，期望恰好 1 处"
                f"（句式被改或表述重复）"
            )
            continue
        hit = hits[0]
        actuals = hit if isinstance(hit, tuple) else (hit,)
        # 捕获组个数与 expect 个数不一致 → 句式被改（例如某组被拆到另一行）
        if len(actuals) != len(expects):
            problems.append(
                f"{rel_path} {label} 捕获组 {len(actuals)} 个，期望 {len(expects)} 个"
                f"（句式被改）"
            )
            continue
        actual_nums = tuple(_to_int(a) for a in actuals)
        if actual_nums != expects:
            if len(expects) == 1:
                problems.append(
                    f"{rel_path} {label} 期望 {expects[0]} 实际 {actual_nums[0]}"
                )
            else:
                problems.append(
                    f"{rel_path} {label} 期望 {list(expects)} 实际 {list(actual_nums)}"
                )
    # 三态副本单独扫（语义是「命中 N 处、每处都对」，与上表的「恰好 1 处」不同）
    tri_problems, n_tri = _check_tristate_copies(
        root, n_mapped, n_nomachine, n_unmapped
    )
    problems.extend(tri_problems)

    # 返回值第 2 项是「校验组数」，供终端文案用。三态副本也算一组：
    # 它现在可能命中 3 处，但仍是**一类**校验（题目里叫「14 组」）。
    return (not problems), len(checks) + 1, problems, n_tri


def _tristate_copies_hint(n_found: int) -> str:
    """处数与期望不符时的一句提示；相符返回空串。

    为什么是「提示」而不是 FAIL：删掉一处副本是**好事**（同一份事实写 3 遍本身
    就是病根）。但「只找到 1 处」和「3 处全都一致」在我终端那一行里长得一模一样，
    而前者可能意味着另外两处被删了、或改得连正则都不认了 —— 不该静默。

    文案照抄任务要求的形状：`由上轮的 3 处变为 2 处——若是有意合并，请同步…`。
    """
    if n_found == _EXPECT_TRISTATE_COPIES:
        return ''
    trend = '减少' if n_found < _EXPECT_TRISTATE_COPIES else '增加'
    advice = (
        '若是有意合并，请同步更新 `_EXPECT_TRISTATE_COPIES`'
        if n_found < _EXPECT_TRISTATE_COPIES
        else '多出来的那处是哪来的？同一份事实又多抄了一份'
    )
    return (
        f"三态副本由期望的 {_EXPECT_TRISTATE_COPIES} 处{trend}为 {n_found} 处"
        f"——{advice}"
    )


def _write(path: Path, content: str) -> None:
    """写夹具文件，自动建父目录。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _disp_width(s: str) -> int:
    """按终端显示宽度计字符数（中文/全角算 2）。"""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


def _pad(s: str, width: int) -> str:
    """左侧对齐到指定显示宽度。"""
    return s + " " * max(1, width - _disp_width(s))


# 自检实际覆盖的探针；新增 probe_xxx 却没写自检时，覆盖率检查会红
SELFTEST_ANCHORS = (
    "probe_l0",
    "probe_tasks",
    "probe_proposal",
    "probe_doc_facts",
    "probe_doc_stale",
)

# 自检夹具里「单测条数」的声明值。夹具在临时目录里伪造仓库，那里没有可收集的
# 用例，真跑 pytest 只会得到 0；因此由夹具自己声明真值，经 n_tests_override
# 注入。生产路径始终真跑 pytest --collect-only。
_FIXTURE_N_TESTS = 2

# ⑥ 新增两组（指标启用数 / 需求映射三态）的夹具真值。夹具现造这些数，
# 不引用真实仓库的值——否则真仓库一变，自检就跟着漂。
_FIXTURE_N_METRICS = 3
_FIXTURE_N_METRICS_ON = 2
_FIXTURE_N_MAPPED = 1
_FIXTURE_N_NOMACHINE = 0
_FIXTURE_N_UNMAPPED = 0

# 依赖真实环境（git 状态、Qdrant、MySQL），无法用临时目录造假
# probe_evidence：以 subprocess 跑 check_evidence.py，其路径解析锚定真实仓库根
# （REPO = scripts/.. 的父级），临时夹具目录下找不到 openspec/specs 与
# spec_verifiers.yaml，无法构造自洽的合规样本；改由探针⑦ 自身的三条
# 阳性对照（LIE / STALE / BROKEN，见 tasks.md 与验证记录）人工覆盖。
SELFTEST_EXCLUDED = {"probe_gitignore", "probe_points", "probe_evidence"}


def run_self_test() -> int:
    """自检：给每条文件类探针注入合规与违规夹具，断言 PASS/FAIL 各就其位。

    ① gitignore 依赖真实 git 状态、② 向量点数依赖 Qdrant 与 MySQL，
    两者无法用临时目录造假，不在自检范围，仍靠人工阳性对照。

    合规夹具**不可从被测数据反推**：若标题取自 L0_MAP 首键，那么改了映射键
    夹具会跟着变，自检与探针同步漂移、永远通过。故锚点写死为真实存在的
    sql-security / 四道防线；一旦映射被改坏，合规样本立刻 FAIL。
    """
    all_probes = {
        name for name, obj in globals().items()
        if name.startswith("probe_") and callable(obj)
    }
    covered = set(SELFTEST_ANCHORS)
    uncovered = sorted(all_probes - covered - SELFTEST_EXCLUDED)

    if uncovered:
        print("[self-test] 覆盖率检查 ... FAIL")
        print(f"       - 以下探针未纳入自检也未声明排除：{'、'.join(uncovered)}")
        print("[check_contracts] SELF-TEST FAIL")
        return 1

    anchor_cap, anchor_title = "sql-security", "四道防线"

    results: list[tuple[str, bool, str]] = []

    def _check(name: str, fn, good_root: Path, bad_root: Path, **kwargs) -> None:
        try:
            good_ok = fn(good_root, **kwargs)[0]
        except Exception as e:  # noqa: BLE001
            results.append((name, False, f"合规样本抛异常：{type(e).__name__}: {e}"))
            return
        try:
            bad_ok = fn(bad_root, **kwargs)[0]
        except Exception as e:  # noqa: BLE001
            results.append((name, False, f"违规样本抛异常：{type(e).__name__}: {e}"))
            return

        if good_ok and not bad_ok:
            results.append((name, True, "合规=PASS 违规=FAIL"))
        elif not good_ok and not bad_ok:
            results.append((name, False, "合规样本没 PASS（夹具或探针失效）"))
        elif good_ok and bad_ok:
            results.append((name, False, "违规样本没 FAIL（探针已死）"))
        else:
            results.append((name, False, "合规未 PASS 且违规未 FAIL（探针反转）"))

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)

        # ---- ③ probe_l0 ----
        # 探针取 root.parent/openspec/specs，故 root 是 repo，openspec 与它同级
        #
        # ⚠️ 这里必须注入 l0_map：probe_l0 现在还会校验值里的数字，
        # 而临时夹具里没有 tests/ 与 eval/，若用真实 L0_MAP，
        # 「test_auth(7)」会被判「文件不存在」→ 合规样本误 FAIL。
        # 注入一个**不含数字声明**的映射，本样例只管「键是否登记」这件事。
        l0_key_only = {f"{anchor_cap}#{anchor_title}": "eval C07 + 单测"}
        ok_l0 = t / "l0_ok"
        _write(
            ok_l0 / "openspec" / "specs" / anchor_cap / "spec.md",
            f"### Requirement: {anchor_title} [L0]\n",
        )
        (ok_l0 / "repo").mkdir(parents=True, exist_ok=True)
        bad_l0 = t / "l0_bad"
        _write(
            bad_l0 / "openspec" / "specs" / anchor_cap / "spec.md",
            "### Requirement: 自检未知条款 [L0]\n",
        )
        (bad_l0 / "repo").mkdir(parents=True, exist_ok=True)
        _check("③ L0 条款映射", probe_l0, ok_l0 / "repo", bad_l0 / "repo",
               l0_map=l0_key_only)

        # ---- ③ 的值校验（l0map-value-check 新增，四组样例）----
        #
        # 夹具自造 tests/test_auth.py（7 个函数）与 eval/cases_chain.yaml（42 条），
        # **不引用真实仓库的数字**——否则真仓库一变、自检跟着漂。
        from_l0 = t / "l0_val"
        _write(
            from_l0 / "openspec" / "specs" / anchor_cap / "spec.md",
            f"### Requirement: {anchor_title} [L0]\n",
        )
        val_root = from_l0 / "repo"
        (val_root / "tests").mkdir(parents=True, exist_ok=True)
        (val_root / "eval").mkdir(parents=True, exist_ok=True)
        _write(
            val_root / "tests" / "test_auth.py",
            "".join(f"def test_case_{i}():\n    pass\n\n" for i in range(7)),
        )
        _write(
            val_root / "eval" / "cases_chain.yaml",
            "".join(f"- id: C{i:02d}\n" for i in range(1, 43)),
        )

        def _expect_val(
            name: str,
            value: str,
            want_ok: bool,
            keyword: str = "",
        ) -> None:
            """断言 probe_l0 在给定 value 下 PASS/FAIL，并可核对报错关键词。"""
            l0_map = {f"{anchor_cap}#{anchor_title}": value}
            try:
                ok, _, problems = probe_l0(val_root, l0_map=l0_map)
            except Exception as e:  # noqa: BLE001
                results.append((name, False, f"抛异常：{type(e).__name__}: {e}"))
                return
            joined = " / ".join(problems)
            if ok != want_ok:
                results.append((
                    name, False,
                    f"期望 {'PASS' if want_ok else 'FAIL'}，"
                    f"实际 {'PASS' if ok else 'FAIL'}：{joined or '（无报错）'}",
                ))
            elif keyword and keyword not in joined:
                results.append((
                    name, False, f"FAIL 了但报错不含「{keyword}」：{joined}",
                ))
            else:
                results.append((
                    name, True,
                    f"PASS（{value}）" if want_ok else f"FAIL（{value}）",
                ))

        # 合规：声明 7 条 + 42 条护栏，与夹具一致
        _expect_val("③ 值校验 · 合规", "test_auth(7) + 42 条护栏", True)
        # 违规 A：函数条数声明错
        _expect_val("③ 值校验 · test 条数错", "test_auth(8) + 42 条护栏",
                    False, "声明 8 条，实际 7 条")
        # 违规 B：护栏条数声明错（即 2026-12-25 真实发生的那次）
        _expect_val("③ 值校验 · 护栏数错", "test_auth(7) + 13 条护栏",
                    False, "声明 13 条护栏，实际 42 条")
        # 违规 C：指向不存在的测试文件
        _expect_val("③ 值校验 · 文件不存在", "test_nonexist(3) + 42 条护栏",
                    False, "文件不存在")


        # ---- ④ probe_tasks ----
        ok_tasks = t / "tasks_ok" / "openspec" / "changes" / "foo" / "tasks.md"
        _write(ok_tasks, "# Tasks\n\n- [x] 已完成\n")
        bad_tasks = t / "tasks_bad" / "openspec" / "changes" / "foo" / "tasks.md"
        _write(bad_tasks, "# Tasks\n\n- [ ] 未完成\n")
        (t / "tasks_ok" / "repo").mkdir(parents=True, exist_ok=True)
        (t / "tasks_bad" / "repo").mkdir(parents=True, exist_ok=True)
        _check(
            "④ tasks 完成度",
            probe_tasks,
            t / "tasks_ok" / "repo",
            t / "tasks_bad" / "repo",
        )

        # ---- ④ 的委派分支：有 evidence 文件时，④ 不再数未勾项 ----
        # 夹具刻意做成「有未勾项 + 有 evidence」→ ④ 必须 PASS（让位给 ⑦）。
        # 若这条断言失效（例如 ④ 又去数未勾项），「没做完」会被 ④ 与 ⑦ 重复报。
        delegated = t / "tasks_delegated" / "openspec" / "changes" / "foo"
        _write(delegated / "tasks.md", "# Tasks\n\n- [ ] 未完成但证据由 ⑦ 判\n")
        _write(delegated / "tasks.evidence.yaml", "version: 1\ntasks: {}\n")
        (t / "tasks_delegated" / "repo").mkdir(parents=True, exist_ok=True)
        try:
            ok_d, _, _, n_del = probe_tasks(t / "tasks_delegated" / "repo")
            if ok_d and n_del == 1:
                results.append(("④ 委派给 ⑦", True, "有 evidence 时不再数未勾项"))
            else:
                results.append(
                    ("④ 委派给 ⑦", False, f"应 PASS 且委派 1 个，实际 ok={ok_d} delegated={n_del}")
                )
        except Exception as e:  # noqa: BLE001
            results.append(("④ 委派给 ⑦", False, f"抛异常：{type(e).__name__}: {e}"))

        # ---- ⑤ probe_proposal ----
        ok_prop = t / "prop_ok" / "openspec" / "changes" / "foo" / "proposal.md"
        _write(ok_prop, "# Proposal\n\n## Why\n\n理由。\n\n## What Changes\n\n改动。\n")
        bad_prop = t / "prop_bad" / "openspec" / "changes" / "foo" / "proposal.md"
        _write(bad_prop, "# Proposal\n\n## What Changes\n\n改动。\n")
        (t / "prop_ok" / "repo").mkdir(parents=True, exist_ok=True)
        (t / "prop_bad" / "repo").mkdir(parents=True, exist_ok=True)
        _check(
            "⑤ proposal 格式",
            probe_proposal,
            t / "prop_ok" / "repo",
            t / "prop_bad" / "repo",
        )

        # ---- ⑥ probe_doc_facts ----
        def _build_doc_tree(base: Path, agents_nodes: str) -> Path:
            """真值目录是 base/repo（app/ eval/ 在此），文档与 openspec 在 base。

            与真实布局一致：ROOT=data-lx-agent（app、eval），
            REPO=ROOT.parent（AGENTS.md、README.md、openspec/）。
            """
            repo = base / "repo"
            _write(repo / "app" / "agent" / "graph.py", "a.add_node('x')\nb.add_node('y')\n")
            _write(repo / "eval" / "cases_chain.yaml", "- id: A\n- id: B\n- id: C\n")
            # ⚠️「### Requirement:」与标题之间只能有一个空格，且标题要与
            # spec_verifiers.yaml 的键（cap#x）逐字一致。多写一个 `[L0]` 会让
            # key 变成 `cap#x [L0]`、映射落空 → 三态算成 UNMAPPED，夹具就假失败。
            _write(base / "openspec" / "specs" / "cap" / "spec.md", "### Requirement: x\n")
            (base / "openspec" / "changes" / "archive").mkdir(parents=True, exist_ok=True)
            _write(
                base / "AGENTS.md",
                f"{agents_nodes} 个节点\n3 条护栏\n1 份基线\n0 个变更\n"
                f"scripts/check_contracts.py {_count_probes()} 条\n"
                f"# 守卫单测（{_FIXTURE_N_TESTS} 条）\n",
            )
            _write(base / "README.md", "LangGraph（2 节点）\n3 条护栏用例\n")
            _write(
                base / "openspec" / "roadmap" / "README.md",
                "## 二、迭代时间线（0 个归档变更）\n"
                "| 节点 | 2 个 |\n"
                "| 评测 | 3 条护栏 3/3 |\n",
            )
            # roadmap/11 的「最近归档」：夹具的 archive 目录是空的，真值 0。
            # 另两组（指标启用数 / 需求映射三态）的真值也从夹具里现造，
            # 避免夹具与生产真值耦合——夹具只证明「探针会算、也会比对」。
            #
            # 三态那行必须与正则严格同形（同一行、固定的 `**` 与「合计」），
            # 否则会走「命中 0 处」分支，自检报「合规样本没 PASS」时看不出原因。
            #
            # 三态副本：夹具刻意造满 3 处、两种格式各有一点，与真实文档同构
            # （真实是 1 处格式 A + 1 处格式 B 跨两行 = 3 处副本）。若夹具只写
            # 1 处，`_check_tristate_copies` 仍会 PASS（删副本不算错），那三条
            # 副本断言就白写了。
            _tri = _FIXTURE_N_MAPPED + _FIXTURE_N_NOMACHINE + _FIXTURE_N_UNMAPPED
            _write(
                base / "openspec" / "roadmap" / "11-进度总览.md",
                "见 `openspec/changes/archive/`，共 0 个。完整时间线见 `README.md` §二。\n"
                f"| 知识库层 | 10 表 / 72 字段 / {_FIXTURE_N_METRICS} 指标"
                f"（{_FIXTURE_N_METRICS_ON} 启用） | ✅ |\n"
                # 格式 A：一行 4 个数
                f"MAPPED **{_FIXTURE_N_MAPPED}** / `no_machine_check` "
                f"**{_FIXTURE_N_NOMACHINE}** / UNMAPPED **{_FIXTURE_N_UNMAPPED}** / "
                f"BROKEN 0，合计 {_tri}。\n"
                # 格式 B：跨两行的引用块
                f"> 三态已完成：MAPPED **{_FIXTURE_N_MAPPED}** /\n"
                f"> `no_machine_check` **{_FIXTURE_N_NOMACHINE}** / "
                f"UNMAPPED **{_FIXTURE_N_UNMAPPED}**，合计 **{_tri}**。\n",
            )
            _write(
                repo / "conf" / "meta_config_chain.yaml",
                "tables:\n  - name: t1\nmetrics:\n"
                + "".join(
                    f"  - name: m{i}\n"
                    f"    enabled: {'true' if i < _FIXTURE_N_METRICS_ON else 'false'}\n"
                    for i in range(_FIXTURE_N_METRICS)
                ),
            )
            # spec_verifiers.yaml 只给夹具里那 1 条 Requirement（`cap#x`）登记判据，
            # 故真值恒为 MAPPED 1 / no_machine 0 / UNMAPPED 0，与上面那行文档一致。
            _write(
                base / "openspec" / "spec_verifiers.yaml",
                "mappings:\n  cap#x:\n    check: file_contains\n",
            )
            return repo

        good_repo = _build_doc_tree(t / "doc_ok", "2")
        bad_repo = _build_doc_tree(t / "doc_bad", "3")
        _check(
            "⑥ 文档数字一致",
            probe_doc_facts,
            good_repo,
            bad_repo,
            n_tests_override=_FIXTURE_N_TESTS,
        )

        # ---- ⑥-b 三态副本的三条断言 ----
        # 单独断言而不是只靠上面的「合规=PASS 违规=FAIL」：那一条只证明
        # **整体** PASS/FAIL，证明不了「改的是哪一处、报的是不是那一处」。
        # 三处副本格式不同（一行 vs 跨两行），最可能的失效是「只守住了其中
        # 一种格式」——这种失效在整体 PASS 里完全看不出来。
        #
        # 三条分别守：
        #   (a) 3 处全对 → PASS 且报「3 处」
        #   (b) 3 处里 1 处写错 → FAIL 且**报出那一处的行号**
        #   (c) 只留 1 处 → PASS 但提示「1 处 ≠ 期望 3 处」（删副本不是错，但不该静默）
        _tri_vals = (_FIXTURE_N_MAPPED, _FIXTURE_N_NOMACHINE, _FIXTURE_N_UNMAPPED)

        def _mk_tri_tree(name: str, lines: list[str]) -> Path:
            base = t / name
            (base / "repo").mkdir(parents=True, exist_ok=True)
            _write(
                base / "openspec" / "roadmap" / "11-进度总览.md",
                "\n".join(lines) + "\n",
            )
            return base / "repo"

        def _fmt_a(m, n, u):
            return (f"MAPPED **{m}** / `no_machine_check` **{n}** / "
                    f"UNMAPPED **{u}** / BROKEN 0，合计 {m + n + u}。")

        def _fmt_b_l1(m):
            return f"> 三态已完成：MAPPED **{m}** /"

        def _fmt_b_l2(n, u, total):
            # ⚠️ 合计是**独立参数**，不写成 n+u：真实文档 :138 的合计 69 =
            # 39+22+8（含首行的 MAPPED），而且反证实验里改 22→21 时合计 69
            # **没动**——正是「分项错了、合计还是老数」这种真实错法。
            # 夹具跟着写成独立参数，才测得到这一段。
            return f"> `no_machine_check` **{n}** / UNMAPPED **{u}**，合计 **{total}**。"

        def _run_tri(name: str, lines: list[str]):
            """返回 (ok, problems, n_found)，绕过探针⑥ 的其他组。"""
            root = _mk_tri_tree(name, lines)
            probs, found = _check_tristate_copies(root, *_tri_vals)
            return (not probs), probs, found

        m0, n0, u0 = _tri_vals
        t0 = m0 + n0 + u0
        # (a) 3 处全对（1 处格式 A + 1 处格式 B 跨两行）
        ok_a, probs_a, found_a = _run_tri(
            "tri_ok", [_fmt_a(m0, n0, u0), _fmt_b_l1(m0), _fmt_b_l2(n0, u0, t0)]
        )
        if ok_a and found_a == 3:
            results.append(("⑥ 三态副本 · 3 处全对", True, f"PASS，扫到 {found_a} 处"))
        else:
            results.append((
                "⑥ 三态副本 · 3 处全对", False,
                f"应 PASS 且扫到 3 处，实际 ok={ok_a} found={found_a} {probs_a}",
            ))

        # (b) 3 处里第 3 行（引用块续行 :138 那一处）写错 → 必须 FAIL 且报第 3 行
        ok_b, probs_b, found_b = _run_tri(
            "tri_bad", [_fmt_a(m0, n0, u0), _fmt_b_l1(m0), _fmt_b_l2(n0 + 1, u0, t0)]
        )
        bad_line_reported = any("11-进度总览.md:3 " in p for p in probs_b)
        if (not ok_b) and bad_line_reported and found_b == 3:
            results.append((
                "⑥ 三态副本 · 1 处写错", True,
                f"FAIL 且报对行号（:3），共 {len(probs_b)} 条问题",
            ))
        else:
            results.append((
                "⑥ 三态副本 · 1 处写错", False,
                f"应 FAIL 且报 :3，实际 ok={ok_b} found={found_b} problems={probs_b}",
            ))

        # (c) 只留 1 处 → 仍 PASS，但处数要能被 `_tristate_copies_hint` 提示出来
        ok_c, probs_c, found_c = _run_tri("tri_one", [_fmt_a(m0, n0, u0)])
        hint_c = _tristate_copies_hint(found_c)
        if ok_c and found_c == 1 and hint_c:
            results.append((
                "⑥ 三态副本 · 只留 1 处", True,
                f"PASS（删副本不算错）但提示「{found_c} 处 ≠ 期望 "
                f"{_EXPECT_TRISTATE_COPIES} 处」",
            ))
        else:
            results.append((
                "⑥ 三态副本 · 只留 1 处", False,
                f"应 PASS 且给出处数提示，实际 ok={ok_c} found={found_c} hint={hint_c!r}",
            ))

        # ---- ⑧ probe_doc_stale ----
        # 三条断言，缺一不可：
        #   (a) 写完过期串 → 必须 FAIL
        #   (b) 同一行加「当时」→ 必须豁免（PASS）
        #   (c) 过期串在 openspec/specs/ 或 archive/ 下 → 不在扫描范围，PASS
        #
        # (b) 是这套设计最容易被改坏的地方：一旦有人把「同行豁免」改成
        #     「跨行上下文判断」，(b) 仍会 PASS，但规则变得不可预测。
        #     故 (b) 的夹具刻意写**单行**——上下文里没有任何标记，只有这一行有。
        #
        # (c) 守的是排除范围：基线由探针⑦ 管，归档是历史原文，两者都不该被本探针判 FAIL。
        def _mk_stale_tree(name: str, line: str) -> Path:
            base = t / name
            _write(base / "AGENTS.md", f"# 文档\n{line}\n")
            (base / "repo").mkdir(parents=True, exist_ok=True)
            return base / "repo"

        stale_ok = _mk_stale_tree("stale_ok", "这里一切正常，没有任何过期陈述。")
        stale_bad = _mk_stale_tree(
            "stale_bad", "当前文档写：eval/cases-chain.yaml 是要跑的文件。"
        )
        _check("⑧ 过期断言", probe_doc_stale, stale_ok, stale_bad)

        # (b) 同行豁免
        exempt_repo = _mk_stale_tree(
            "stale_exempt",
            "2026-12-11 当时写的是 eval/cases-chain.yaml，后来改了名。",
        )
        try:
            ok_e, _, _ = probe_doc_stale(exempt_repo)
            results.append(
                (
                    "⑧ 同行豁免",
                    ok_e,
                    "同行有「当时」→ 豁免" if ok_e else "同行有「当时」却仍 FAIL（豁免失效）",
                )
            )
        except Exception as e:  # noqa: BLE001
            results.append(("⑧ 同行豁免", False, f"抛异常：{type(e).__name__}: {e}"))

        # (c) 排除范围（specs/ 与 archive/ 不该被扫）
        excl = t / "stale_excluded"
        _write(
            excl / "openspec" / "specs" / "cap" / "spec.md",
            "### Requirement: x\neval/cases-chain.yaml\n",
        )
        _write(
            excl / "openspec" / "changes" / "archive" / "old" / "proposal.md",
            "eval/cases-chain.yaml\n",
        )
        _write(excl / "AGENTS.md", "# 干净\n")
        (excl / "repo").mkdir(parents=True, exist_ok=True)
        try:
            ok_x, n_x, _ = probe_doc_stale(excl / "repo")
            results.append(
                (
                    "⑧ 排除范围",
                    ok_x and n_x == 1,
                    f"扫 {n_x} 个文件（应 1）；specs/ 与 archive/ 未扫"
                    if ok_x and n_x == 1
                    else f"预期只扫 1 个文件且 PASS，实际 ok={ok_x} files={n_x}",
                )
            )
        except Exception as e:  # noqa: BLE001
            results.append(("⑧ 排除范围", False, f"抛异常：{type(e).__name__}: {e}"))

    failed = False
    for name, ok, detail in results:
        if ok:
            print(f"[self-test] {_pad(name, 30)} {detail}  OK")
        else:
            failed = True
            print(f"[self-test] {_pad(name, 30)} MISMATCH（{detail}）")

    print("（① gitignore 与 ② 向量点数依赖真实环境，不在自检范围，仍靠人工阳性对照）")
    print(
        f"[self-test] 覆盖率检查  已覆盖 {len(covered & all_probes)} 条"
        f" / 排除 {len(SELFTEST_EXCLUDED & all_probes)} 条"
        f" / 未覆盖 {len(uncovered)} 条  OK"
    )
    print(
        "[check_contracts] SELF-TEST "
        + ("FAIL" if failed else "PASS")
    )
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    # argv 由 tools.py 透传；直接运行脚本时回落到 sys.argv[1:]
    parser = argparse.ArgumentParser(
        description="契约探针（八条）+ 自检",
        epilog="示例：check_contracts.py --self-test",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="只跑探针自检（含覆盖率检查）",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    failed = False

    # 探针①
    try:
        ok, ignored = probe_gitignore()
        if ok:
            print("[1/8] gitignore 误伤      ... OK")
        else:
            failed = True
            print("[1/8] gitignore 误伤      ... FAIL")
            for item in ignored:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[1/8] gitignore 误伤      ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针②
    try:
        ok, detail, problems = probe_points()
        if ok:
            print(f"[2/8] 向量点数一致        ... OK（{detail}）")
        else:
            failed = True
            print("[2/8] 向量点数一致        ... FAIL")
            for item in problems:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[2/8] 向量点数一致        ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针③
    try:
        ok, total, unregistered = probe_l0(ROOT)
        if ok:
            print(f"[3/8] L0 条款映射         ... OK（{total} 条已登记）")
        else:
            failed = True
            print("[3/8] L0 条款映射         ... FAIL")
            for item in unregistered:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[3/8] L0 条款映射         ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针④
    try:
        ok, total, problems, delegated = probe_tasks(ROOT)
        if ok:
            extra = f"{delegated} 个由 ⑦ 接管" if delegated else "均已完成"
            print(f"[4/8] tasks 完成度        ... OK（{total} 个在途变更，{extra}）")
        else:
            failed = True
            print("[4/8] tasks 完成度        ... FAIL")
            for item in problems:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[4/8] tasks 完成度        ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针⑤
    try:
        ok, total, problems = probe_proposal(ROOT)
        if ok:
            print(f"[5/8] proposal 格式       ... OK（{total} 个在途变更均合规）")
        else:
            failed = True
            print("[5/8] proposal 格式       ... FAIL")
            for item in problems:
                print(f"       - {item}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[5/8] proposal 格式       ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针⑥
    try:
        ok, total, problems, n_tri = probe_doc_facts(ROOT)
        tri_tail = f"；三态副本 {n_tri} 处全部一致"
        if ok:
            print(f"[6/8] 文档数字一致        ... OK（{total} 组数字与真值一致{tri_tail}）")
        else:
            failed = True
            print("[6/8] 文档数字一致        ... FAIL")
            for item in problems:
                print(f"       - {item}")
            print(f"       （三态副本扫到 {n_tri} 处）")
        print(
            f"       （仅校验上述 {total} 组数字；文档的文字描述不在校验范围，仍靠人工）"
        )
        hint = _tristate_copies_hint(n_tri)
        if hint:
            print(f"       ⚠️ {hint}")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[6/8] 文档数字一致        ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针⑦
    try:
        ok, total, problems = probe_evidence(ROOT)
        if ok:
            print(f"[7/8] 证据校验            ... OK（{total} 个作用域通过）")
        else:
            failed = True
            print("[7/8] 证据校验            ... FAIL")
            for item in problems:
                print(f"       - {item}")
        print("       （LIE/STALE/BROKEN → FAIL；UNMAPPED 不致命，是真欠账，见 roadmap/11）")
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[7/8] 证据校验            ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    # 探针⑧
    try:
        ok, n_files, problems = probe_doc_stale(ROOT)
        if ok:
            print(
                f"[8/8] 过期断言            ... OK（{n_files} 个文件，"
                f"{len(DOC_STALE_BLACKLIST)} 条黑名单无一命中）"
            )
        else:
            failed = True
            print("[8/8] 过期断言            ... FAIL")
            for item in problems:
                print(f"       - {item}")
        print(
            "       （只守已知过错的原串；命中行含「当时/历史/快照/曾/（2026-」等标记即豁免，不跨行）"
        )
    except Exception as e:  # noqa: BLE001
        failed = True
        print("[8/8] 过期断言            ... FAIL")
        print(f"       - 异常：{type(e).__name__}: {e}")

    print(f"[check_contracts] {'FAIL' if failed else 'PASS'}")
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
