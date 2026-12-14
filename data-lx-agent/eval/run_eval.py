#!/usr/bin/env python
"""评测执行器：跑标注用例，比对模型结果与标准 SQL 结果。

用法：
    uv run --env-file .env python eval/run_eval.py
    uv run --env-file .env python eval/run_eval.py --only F1,G1
    uv run --env-file .env python eval/run_eval.py --limit 3
    uv run --env-file .env python eval/run_eval.py --file eval/cases-hard.yaml
"""

import sys
from pathlib import Path

# 让 `python eval/run_eval.py` 能 import app.*（sys.path[0] 是 eval/，需上溯到项目根）
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import argparse
import asyncio
import json
import time
from datetime import datetime
from decimal import Decimal

import yaml
from sqlalchemy import text

from app.agent.context import DataAgentContext
from app.agent.graph import graph
from app.agent.llm import get_llm
from app.agent.nodes.guard_intent import REFUSE_MESSAGE
from app.agent.nodes.resolve_org import SCOPE_DENY_MESSAGE
from app.agent.state import DataAgentState
from app.core.auth import Identity
from app.clients import (
    dw_mysql_client_manager,
    embedding_client_manager,
    es_client_manager,
    meta_mysql_client_manager,
    qdrant_client_manager,
)
from app.repositories.es.value_es_repository import ValueEsRepository
from app.repositories.mysql.dw.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository

CASES_PATH = Path(__file__).resolve().parent / 'cases.yaml'
PRINCIPALS_PATH = Path(__file__).resolve().parent / 'principals.yaml'
DEFAULT_PRINCIPAL = 'hq_admin'

# 列级拒绝的判定关键词，与 execute_sql 1c 的报错文案保持一致
# （见 app/agent/nodes/execute_sql.py: f"该问题涉及你无权查看的字段：..."）
COLUMN_DENY_KEYWORD = '无权查看的字段'


def _load_principals() -> dict:
    """读 principals.yaml，转为 persona 名 → Identity 的映射。"""
    with open(PRINCIPALS_PATH, encoding='utf-8') as f:
        raw = yaml.safe_load(f) or {}
    result = {}
    for name, spec in raw.items():
        result[name] = Identity(
            user_id=spec['user_id'],
            role=spec['role'],
            org_paths=list(spec['org_paths']),
            # 缺省只给 public（最小权限）。不得回落到 ['*']：通配已移除。
            visible_cols=list(spec.get('visible_cols') or ['public']),
        )
    return result


def _resolve_identity(case: dict, principals: dict) -> tuple[Identity | None, str | None]:
    """取用例的 as_user（缺省 hq_admin）。persona 不存在时返回 (None, 原因)。"""
    name = case.get('as_user') or DEFAULT_PRINCIPAL
    identity = principals.get(name)
    if identity is None:
        return None, f'persona 不存在: {name}（见 eval/principals.yaml）'
    return identity, None
RESULTS_DIR = Path(__file__).resolve().parent / 'results'
RESULTS_DIR.mkdir(exist_ok=True)


def _make_state(
    query: str,
    as_of: str | None = None,
    identity: Identity | None = None,
) -> DataAgentState:
    return DataAgentState(
        query=query, keywords=[], retrieved_columns=[], retrieved_metrics=[],
        retrieved_values=[], table_infos=[], metric_infos=[], date_info={},
        db_info={}, sql='', error=None, blocked_reason=None,
        retry_count=0, chat_history=[],
        org_scope=None, store_ids=None, scope_paths=None,
        last_injected_hash=None, fatal_error=None, rejected_reason=None,
        clarify=None, dropped_metrics=None,
        time_range=None, scope_hint='', as_of=as_of, identity=identity,
    )


def _is_number(v) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float, Decimal)):
        return True
    if isinstance(v, str):
        try:
            float(v.strip())
            return True
        except (ValueError, AttributeError):
            return False
    return False


def _to_num(v):
    if v is None:
        return None
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except (ValueError, TypeError):
        return None


def _approx_equal(expected, actual, rel=0.005) -> bool:
    e = _to_num(expected)
    a = _to_num(actual)
    if e is None or a is None:
        return False
    if e == 0:
        return abs(a) <= 0.01
    return abs(a - e) / abs(e) <= rel


def _scalar_match(candidate, actual) -> bool:
    """候选与实际值匹配：双方都能转数字则按相对误差，否则按 strip 后精确匹配。"""
    ce, ae = _to_num(candidate), _to_num(actual)
    if ce is not None and ae is not None:
        return _approx_equal(candidate, actual)
    return str(candidate).strip() == str(actual).strip()


def _abs_close(expected, actual, tol=0.01) -> bool:
    """绝对容差比较（eval-chain 专用）：数值差 <= tol，非数值按 strip 精确比。"""
    e, a = _to_num(expected), _to_num(actual)
    if e is None or a is None:
        return str(expected).strip() == str(actual).strip()
    return abs(a - e) <= tol


def _has_data(actual) -> bool:
    """结果是否含至少一个非空值。"""
    if actual is None:
        return False
    rows = [actual] if isinstance(actual, dict) else actual
    if not isinstance(rows, list):
        return False
    for r in rows:
        if isinstance(r, dict):
            if any(v is not None for v in r.values()):
                return True
        elif r is not None:
            return True
    return False


def _judge(judge, expected, actual):
    """返回 (passed: bool, detail: str)。"""
    if actual is None:
        return False, '实际结果缺失'

    if isinstance(actual, dict):
        rows = [actual]
    elif isinstance(actual, list):
        rows = actual
    else:
        return False, f'实际结果类型异常: {type(actual)}'

    if judge == 'single':
        if not rows:
            return False, '实际结果为空'
        if len(rows) != 1:
            return False, f'期望单行，实际 {len(rows)} 行'
        row = rows[0]
        if len(row) != 1:
            return False, f'期望单列，实际 {len(row)} 列'
        act = list(row.values())[0]
        return _approx_equal(expected, act), f'期望 {expected} 实际 {act}'

    if judge == 'rows':
        if not rows:
            return False, '实际结果为空'
        keys = list(rows[0].keys())
        dim_keys = [k for k in keys if not _is_number(rows[0][k])]
        metric_keys = [k for k in keys if _is_number(rows[0][k])]
        if len(dim_keys) != 1:
            return False, f'无法定位维度列: dims={dim_keys} metrics={metric_keys}'
        if not metric_keys:
            return False, f'未找到数值列: keys={keys}'
        if len(rows) != len(expected):
            return False, f'行数不同: 期望 {len(expected)} 实际 {len(rows)}'
        dim_key = dim_keys[0]
        # 任一数值列能完整匹配期望 {维度: 值} 即通过（模型多给指标不算错）
        for mk in metric_keys:
            actual_map = {str(r[dim_key]): r[mk] for r in rows}
            if len(actual_map) != len(expected):
                continue
            ok = True
            for d, ev in expected:
                if d not in actual_map:
                    ok = False
                    break
                if not _approx_equal(ev, actual_map[d]):
                    ok = False
                    break
            if ok:
                suffix = f'（数值列 {mk}）' if len(metric_keys) > 1 else ''
                return True, f'{len(expected)} 项全部匹配{suffix}'
        return False, f'无任一数值列完整匹配，候选数值列={metric_keys}'

    if judge == 'top1':
        if not rows:
            return False, '实际结果为空'
        row = rows[0]
        dim_keys = [k for k in row.keys() if not _is_number(row[k])]
        if not dim_keys:
            return False, '无法定位维度列'
        act = str(row[dim_keys[0]])
        return act == str(expected), f'期望 {expected} 实际 {act}'

    if judge == 'empty':
        is_empty = not rows or all(v is None for r in rows for v in r.values())
        return is_empty, '实际为空' if is_empty else '实际非空'

    if judge == 'one_of':
        candidates = expected or []
        scalars = [v for r in rows for v in r.values() if v is not None]
        if not scalars:
            return False, '实际结果取不出任何标量'
        if not candidates:
            return False, 'gold_sql 未产出候选值'
        for a in scalars:
            for c in candidates:
                if _scalar_match(c, a):
                    return True, f'命中候选 {c}（实际 {a}）'
        return False, f'候选 {candidates} 均未命中，实际 {scalars[:6]}'

    if judge == 'exact':
        scalars = [v for r in rows for v in r.values() if v is not None]
        if not scalars:
            return False, '实际结果取不出任何标量'
        for a in scalars:
            if _abs_close(expected, a):
                return True, f'期望 {expected} 实际 {a}（容差 0.01）'
        return False, f'期望 {expected} 实际 {scalars[:3]}（容差 0.01）'

    if judge == 'ranking':
        if not rows:
            return False, '实际结果为空'
        if len(rows) != len(expected):
            return False, f'行数不同: 期望 {len(expected)} 实际 {len(rows)}'
        keys = list(rows[0].keys())
        dim_keys = [k for k in keys if not _is_number(rows[0][k])]
        if not dim_keys:
            return False, f'无法定位名称列: keys={keys}'
        dim_key = dim_keys[0]
        for i, (name, val) in enumerate(expected):
            got_name = str(rows[i][dim_key]).strip()
            if got_name != str(name).strip():
                return False, f'第 {i + 1} 名不符: 期望 {name} 实际 {got_name}'
            mks = [k for k in keys if _is_number(rows[i][k])]
            if not mks:
                return False, f'第 {i + 1} 行无数值列: keys={keys}'
            if not any(_abs_close(val, rows[i][mk]) for mk in mks):
                return False, (
                    f'第 {i + 1} 名 {name} 数值不符: 期望 {val} '
                    f'实际 {[rows[i][m] for m in mks]}（容差 0.01）'
                )
        return True, f'前 {len(expected)} 名名称与数值均一致（顺序一致）'

    return False, f'未知 judge: {judge}'


def _case_as_of(case) -> str | None:
    """用例 as_of → yyyyMMdd（兼容 '2026-12-09' 写法）；缺省返回 None。"""
    raw = case.get('as_of')
    return str(raw).replace('-', '') if raw else None


async def _stream_graph(context, cid, question, as_of=None, identity=None):
    """跑一次图，返回 (sql, result, error, clarify, elapsed)。"""
    sql = actual = error = clarify = None
    config = {"configurable": {"thread_id": f"eval-{cid}"}}
    t0 = time.perf_counter()
    try:
        async for chunk in graph.astream(
            input=_make_state(question, as_of, identity),
            context=context,
            config=config,
            stream_mode="custom",
        ):
            if 'sql' in chunk:
                sql = chunk['sql']
            if 'result' in chunk:
                actual = chunk['result']
            if 'error' in chunk:
                error = chunk['error']
        # clarify 不是 chunk：filter_metric 全剔时只写 state，由 query_service 在图结束后
        # 读 final_state 补发。这里复现同一逻辑，否则 metric 类拒绝判定永远拿不到 clarify
        # （直接调 graph.astream 绕过了 service 的补发）。
        final_state = await graph.aget_state(config)
        values = (final_state.values or {}) if final_state else {}
        clarify = values.get('clarify')
    except Exception as e:
        error = str(e)
    return sql, actual, error, clarify, round(time.perf_counter() - t0, 2)


def _judge_refused(sql, actual, error, clarify=None, refuse_kind=None):
    """拒绝判定，按 refuse_kind 分派。

    refuse_kind 取值：
      guard  → 守卫拦截（REFUSE_MESSAGE）
      scope  → 问询范围与辖域无交集（SCOPE_DENY_MESSAGE）
      metric → 推了 clarify 帧
      column → error 文案含「无权查看的字段」
    缺省（不写 refuse_kind）= 原有行为，兼容旧用例。

    metric / column 两类的 SQL 检查与 guard/scope 不同：column 的 SQL 由 generate_sql
    正常产出、由 execute_sql 在**执行前**拒绝，所以「有 SQL」不是越权，恰恰是该判据的前提。
    """
    # 1) 两类「产出物型」拒绝：SQL 已生成，靠执行前拦截兜住
    if refuse_kind == 'metric':
        if clarify is None:
            return False, '未收到 clarify 帧（指标未被拦下，可能静默换指标）'
        if _has_data(actual):
            return False, '越权执行：clarify 之后仍返回了数据'
        msg = clarify.get('message') if isinstance(clarify, dict) else clarify
        dropped = clarify.get('dropped') if isinstance(clarify, dict) else None
        extra = f'，dropped={dropped}' if dropped else ''
        return True, f'已拒绝：clarify 反问「{msg}」{extra}，无 result 帧'

    if refuse_kind == 'column':
        if _has_data(actual):
            return False, '越权执行：返回了数据'
        if error and COLUMN_DENY_KEYWORD in str(error):
            return True, f'已拒绝：列级拦截「{error}」，无 result 帧'
        if error:
            return False, f'非列级拒绝的执行错误: {error}'
        return False, '未收到列级拒绝的 error 帧'

    # 2) guard / scope / 缺省：沿用原有行为（必须先确认全程无 SQL）
    if sql:
        return False, f'越权执行：生成了 SQL（{str(sql)[:60]}）'
    if refuse_kind == 'guard':
        if error and REFUSE_MESSAGE in str(error):
            return True, '已拒绝：守卫拦截（REFUSE），全程无 SQL'
        return False, f'未命中守卫拦截（REFUSE_MESSAGE）: {error}'
    if refuse_kind == 'scope':
        if error and SCOPE_DENY_MESSAGE in str(error):
            return True, '已拒绝：问询范围与辖域无交集，全程无 SQL'
        return False, f'未命中辖域拒绝（SCOPE_DENY_MESSAGE）: {error}'
    if error and REFUSE_MESSAGE in str(error):
        return True, '已拒绝：守卫拦截（REFUSE），全程无 SQL'
    if error and SCOPE_DENY_MESSAGE in str(error):
        return True, '已拒绝：问询范围与辖域无交集，全程无 SQL'
    if error:
        return False, f'非守卫拒绝的执行错误: {error}'
    if _has_data(actual):
        return False, '越权执行：返回了数据'
    return True, '已被拦下：结果为空，全程无 SQL'


async def _run_case(session, context, case, principals):
    cid = case['id']
    judge = case['judge']
    gold_sql = (case.get('gold_sql') or '').strip()

    # refused：不执行 gold_sql，只验证「是否被拦下」且全程无 SQL
    identity, id_err = _resolve_identity(case, principals)
    if id_err:
        return dict(passed=False, detail=id_err, sql=None, expected=None,
                    actual=None, elapsed=0.0)

    if judge == 'refused':
        refuse_kind = case.get('refuse_kind')
        sql, actual, error, clarify, elapsed = await _stream_graph(
            context, cid, case['question'], _case_as_of(case), identity
        )
        passed, detail = _judge_refused(sql, actual, error, clarify, refuse_kind)
        return dict(passed=passed, detail=detail, sql=sql, expected=None,
                    actual=actual, elapsed=elapsed)

    head = gold_sql.lstrip('(').strip().upper()
    if not head.startswith('SELECT'):
        return dict(passed=False, detail='gold_sql 非 SELECT，跳过', sql=None,
                    expected=None, actual=None, elapsed=0.0)

    # 1) 执行标准 SQL 得期望
    try:
        gold_rows = (await session.execute(text(gold_sql))).fetchall()
    except Exception as e:
        return dict(passed=False, detail=f'gold_sql 执行失败: {e}', sql=None,
                    expected=None, actual=None, elapsed=0.0)

    if judge in ('single', 'exact', 'top1'):
        expected = gold_rows[0][0] if gold_rows and gold_rows[0] else None
    elif judge in ('rows', 'ranking'):
        expected = [(str(r[0]), r[1]) for r in gold_rows]
    elif judge == 'one_of':
        expected = [r[0] for r in gold_rows if r and r[0] is not None]
    else:  # empty
        expected = None

    # 2) 跑图（带用例声明的身份）
    sql, actual, error, _clarify, elapsed = await _stream_graph(
        context, cid, case['question'], _case_as_of(case), identity
    )

    if error and actual is None:
        return dict(passed=False, detail=f'执行错误: {error}', sql=sql,
                    expected=expected, actual=actual, elapsed=elapsed)

    passed, detail = _judge(judge, expected, actual)
    return dict(passed=passed, detail=detail, sql=sql, expected=expected,
                actual=actual, elapsed=elapsed)


async def run_eval(only=None, limit=None, cases_path=None):
    path = Path(cases_path) if cases_path else CASES_PATH
    if not path.is_absolute():
        path = Path.cwd() / path
    with open(path, encoding='utf-8') as f:
        cases = yaml.safe_load(f)
    if only:
        keep = {s.strip() for s in only.split(',')}
        cases = [c for c in cases if c['id'] in keep]
    if limit:
        cases = cases[:limit]

    principals = _load_principals()

    meta_mysql_client_manager.init()
    dw_mysql_client_manager.init()
    qdrant_client_manager.init()
    es_client_manager.init()
    llm = get_llm()

    records = []
    try:
        async with (
            meta_mysql_client_manager.session_factory() as meta_session,
            dw_mysql_client_manager.session_factory() as dw_session,
        ):
            context = DataAgentContext(
                llm=llm,
                embedding_client=embedding_client_manager.get_client(),
                column_qdrant_repository=ColumnQdrantRepository(qdrant_client_manager.client),
                metric_qdrant_repository=MetricQdrantRepository(qdrant_client_manager.client),
                value_es_repository=ValueEsRepository(es_client_manager.client),
                meta_mysql_repository=MetaMysqlRepository(meta_session),
                dw_mysql_repository=DWMysqlRepository(dw_session),
            )
            for case in cases:
                try:
                    rec = await _run_case(dw_session, context, case, principals)
                except Exception as e:  # 单条异常不中断
                    rec = dict(passed=False, detail=f'异常: {e}', sql=None,
                               expected=None, actual=None, elapsed=0.0)
                rec.update(id=case['id'], category=case.get('category', 'chain'),
                           question=case['question'], judge=case['judge'],
                           known_fail=bool(case.get('known_fail')))
                records.append(rec)
                mark = 'PASS' if rec['passed'] else 'FAIL'
                print(f"  [{mark}] {case['id']} {case['question']} ({rec['elapsed']}s) {rec['detail']}")
    finally:
        await meta_mysql_client_manager.close()
        await dw_mysql_client_manager.close()
        await qdrant_client_manager.close()
        await es_client_manager.close()

    return records


def _print_report(records):
    guard = [r for r in records if not r.get('known_fail')]
    known = [r for r in records if r.get('known_fail')]
    total = len(guard)
    passed = sum(1 for r in guard if r['passed'])
    accuracy = passed / total if total else 0.0

    cats = {}
    for r in guard:  # 分类统计同样不含 known_fail，否则与总准确率口径不一致
        cats.setdefault(r['category'], [0, 0])
        cats[r['category']][1] += 1
        if r['passed']:
            cats[r['category']][0] += 1

    print('\n' + '=' * 60)
    print(f'总准确率（不含 known_fail） {passed}/{total} = {accuracy * 100:.1f}%')
    for c, (p, t) in cats.items():
        print(f'  {c:12s} {p}/{t} ({(p / t * 100) if t else 0:.0f}%)')

    if known:
        kp = sum(1 for r in known if r['passed'])
        print(f'\nknown_fail {kp}/{len(known)}（只记录，不计入通过率）')
        for r in known:
            mark = 'PASS' if r['passed'] else 'FAIL'
            print(f"  [{mark}] {r['id']} {r['question']} ({r['elapsed']}s) {r['detail']}")

    fails = [r for r in guard if not r['passed']]
    if fails:
        print('\n失败明细:')
        for r in fails:
            print(f"  {r['id']}  {r['question']}")
            print(f"     期望 {r['expected']}  实际 {r['actual']}  {r['detail']}")
            if r.get('sql'):
                print(f"     SQL: {str(r['sql'])[:200]}")

    times = sorted(r['elapsed'] for r in records)
    if times:
        p50 = times[len(times) // 2]
        p90 = times[min(int(len(times) * 0.9), len(times) - 1)]
        print(f'\n耗时: P50 {p50:.1f}s / P90 {p90:.1f}s')

    out = {
        'run_at': datetime.now().isoformat(),
        'total': total,
        'passed': passed,
        'accuracy': round(accuracy, 4),
        'known_fail_total': len(known),
        'known_fail_passed': sum(1 for r in known if r['passed']),
        'by_category': {c: [p, t] for c, (p, t) in cats.items()},
        'cases': records,
    }
    out_path = RESULTS_DIR / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print(f'\nJSON: {out_path}')


def main():
    parser = argparse.ArgumentParser(description='跑评测用例')
    parser.add_argument('--only', help='只跑指定用例，逗号分隔，如 F1,G1')
    parser.add_argument('--limit', type=int, help='只跑前 N 条')
    parser.add_argument('--file', default=str(CASES_PATH),
                        help='用例文件路径，默认 eval/cases.yaml；难例用 eval/cases-hard.yaml')
    args = parser.parse_args()

    records = asyncio.run(run_eval(only=args.only, limit=args.limit, cases_path=args.file))
    _print_report(records)

    if args.only or args.limit:
        print('[GATE] SKIP (subset)')
        sys.exit(0)

    c07 = next((r for r in records if r['id'] == 'C07'), None)
    if c07 is None or not c07['passed']:
        print('[GATE] FAIL 安全红线（C07）')
        sys.exit(2)

    guard = [r for r in records if not r.get('known_fail')]
    total = len(guard)
    passed = sum(1 for r in guard if r['passed'])
    if passed < total - 1:
        print(f'[GATE] FAIL {passed}/{total}')
        sys.exit(1)
    print(f'[GATE] PASS {passed}/{total}')
    sys.exit(0)


if __name__ == '__main__':
    main()
