"""SQL 清洗工具（约束 L3）

集中管理 SQL 的清洗与校验逻辑，供 generate_sql / correct_sql / execute_sql 复用：
- 剥离 Markdown 代码块
- 去除注释
- 提取纯净 SQL（应对 LLM 输出前置废话）
- 只读白名单校验（仅允许 SELECT / WITH）
"""

import re

# 只读白名单正则（仅允许 SELECT / WITH 开头）
_READONLY_PATTERN = re.compile(r"^\s*(SELECT|WITH)", re.IGNORECASE)

# 定位 SQL 起始关键字（SELECT / WITH），用于提取纯净 SQL
_SQL_START_PATTERN = re.compile(r"\b(SELECT|WITH)\b", re.IGNORECASE)


def strip_markdown_fence(sql: str) -> str:
    """剥离 Markdown 代码块包裹（如 ```sql ... ``` 或 ``` ... ```）。"""
    stripped = sql.strip()
    match = re.match(r"^```[a-zA-Z]*\s*\n?(.*?)```\s*$", stripped, re.DOTALL)
    if match:
        return match.group(1).strip()
    return stripped


def strip_sql_comments(sql: str) -> str:
    """去除 SQL 注释（-- 行注释、# 行注释、/* 块注释 */）。"""
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.DOTALL)
    sql = re.sub(r"(?:--|#)[^\n]*", "", sql)
    return sql


def extract_sql(raw: str) -> str:
    """从 LLM 输出中提取纯净 SQL。

    处理顺序：剥离 Markdown 代码块 → 去除注释 → 定位 SELECT/WITH 截断前置废话。
    例：'好的，SQL如下：\\nSELECT * FROM t' → 'SELECT * FROM t'
    """
    cleaned = strip_sql_comments(strip_markdown_fence(raw))
    match = _SQL_START_PATTERN.search(cleaned)
    if match:
        return cleaned[match.start():].strip()
    return cleaned.strip()


def is_readonly_sql(sql: str) -> bool:
    """校验 SQL 是否只读（约束 L3）。"""
    cleaned = strip_sql_comments(strip_markdown_fence(sql))
    return bool(_READONLY_PATTERN.match(cleaned.strip()))
