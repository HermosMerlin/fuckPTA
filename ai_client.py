"""兼容 OpenAI 接口的代码生成客户端。"""

from __future__ import annotations

import openai


_client: openai.OpenAI | None = None


def _get_client() -> openai.OpenAI:
    global _client
    if _client is None:
        from config import AI_API_KEY, AI_BASE_URL

        if not AI_API_KEY:
            raise RuntimeError(
                "缺少 API Key。请运行 `python main.py setup`，或在环境变量中设置 `OPENAI_API_KEY`。"
            )

        _client = openai.OpenAI(api_key=AI_API_KEY, base_url=AI_BASE_URL)
    return _client


def generate_code(problem_title: str, problem_content: str) -> str:
    """为当前 PTA 题目生成 C 语言代码。"""
    from config import AI_MODEL

    client = _get_client()
    prompt = _build_prompt(problem_title, problem_content)
    response = client.chat.completions.create(
        model=AI_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "你是一名擅长处理 PTA 题目的 C 语言编程助手。"
                    "请只返回完整、可运行的 C 代码，不要包含 Markdown 代码块、解释或多余说明。"
                    "只能使用标准库，严格遵守题目的输入输出要求，并确保 main 返回 0。"
                ),
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0.1,
        max_tokens=4096,
    )
    code = (response.choices[0].message.content or "").strip()
    if code.startswith("```"):
        code = code.split("\n", 1)[1] if "\n" in code else code[3:]
        if code.endswith("```"):
            code = code.rsplit("```", 1)[0]
    return code.strip()


def _build_prompt(title: str, content: str) -> str:
    return (
        f"题目标题：\n{title}\n\n"
        f"题目描述：\n{content}\n\n"
        "请写出完整的 C 语言解答。"
    )
