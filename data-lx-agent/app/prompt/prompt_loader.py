"""提示词加载器

从项目根目录 prompts/ 下加载 .prompt 文件。
位置：app/prompt/prompt_loader.py，parents[2] 指向项目根目录。
"""

from pathlib import Path


def load_prompt(name: str) -> str:
    """按名称加载提示词文件（如 load_prompt("generate_sql")）。"""
    prompt_path = Path(__file__).parents[2] / "prompts" / f"{name}.prompt"
    return prompt_path.read_text(encoding="utf-8")
