"""OpenAI-compatible AI adapter with retry-aware PTA prompts."""

from __future__ import annotations

import openai

from domain.ai_models import ProblemMaterial, SolverRequest, SolverResponse


_client: openai.OpenAI | None = None


def _get_client() -> openai.OpenAI:
    global _client
    if _client is None:
        from config import AI_API_KEY, AI_BASE_URL

        if not AI_API_KEY:
            raise RuntimeError("Missing API key. Run `python main.py setup` or set `OPENAI_API_KEY`.")
        _client = openai.OpenAI(api_key=AI_API_KEY, base_url=AI_BASE_URL)
    return _client


SolveRequest = SolverRequest


class AISolver:
    def __init__(self) -> None:
        self.client: openai.OpenAI | None = None

    def generate(self, request: SolveRequest) -> SolverResponse:
        from config import AI_MODEL

        if self.client is None:
            self.client = _get_client()
        prompt = self.build_prompt(request)
        response = self.client.chat.completions.create(
            model=AI_MODEL,
            messages=[
                {"role": "system", "content": self._system_prompt(request)},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1 if request.solver_mode == "conservative" else 0.35,
            max_tokens=4096,
        )
        code = self._sanitize_code(response.choices[0].message.content or "")
        return SolverResponse(prompt=prompt, code=code)

    def build_prompt(self, request: SolveRequest) -> str:
        material = request.material
        sections = [
            f"Problem title:\n{request.title.strip()}",
            f"Problem statement:\n{material.statement.strip()}",
            f"Target language:\n{request.language}",
            f"Attempt index:\n{request.attempt_index}",
        ]
        if material.constraints:
            sections.append("Constraints:\n" + "\n".join(f"- {item}" for item in material.constraints))
        if material.examples:
            sections.append("Examples:\n" + "\n\n".join(material.examples))
        if material.notes:
            sections.append("Important notes:\n" + "\n".join(f"- {item}" for item in material.notes))
        if request.previous_code.strip():
            sections.append(f"Previous code:\n{request.previous_code.strip()}")
        if request.judge_feedback.strip():
            sections.append(f"Judge feedback:\n{request.judge_feedback.strip()}")
        if request.edit_summary.strip():
            sections.append(f"Latest change summary:\n{request.edit_summary.strip()}")
        if request.attempt_history:
            sections.append(
                "Recent attempt history:\n"
                + "\n".join(f"- {item}" for item in request.attempt_history if item.strip())
            )

        sections.append(
            self._mode_instruction(
                request.solver_mode,
                request.solver_profile,
                bool(request.previous_code.strip()),
            )
        )
        sections.append("Return only the complete source code.")
        sections.append("Do not include markdown fences, commentary, analysis, or any code comments.")
        return "\n\n".join(sections)

    @staticmethod
    def _system_prompt(request: SolveRequest) -> str:
        if request.previous_code.strip():
            return (
                "You are a programming assistant fixing PTA submissions. "
                "Use the judge feedback to repair the existing solution, keep the I/O contract exact, "
                "and minimize unnecessary changes unless the previous approach is fundamentally wrong."
            )
        return (
            "You are a programming assistant solving PTA problems in C. "
            "Use only the standard library, match the required input/output exactly, "
            "and return a complete program with `main` returning 0."
        )

    @staticmethod
    def _mode_instruction(mode: str, profile: str, has_previous_code: bool) -> str:
        profile_instruction = (
            "Profile: focused.\nUse only information that directly affects solving the problem. "
            "Ignore decorative, navigational, or unrelated page text."
            if profile == "focused"
            else "Profile: balanced.\nUse the provided statement faithfully but still avoid unrelated page chrome."
        )
        if mode == "aggressive":
            if has_previous_code:
                return (
                    profile_instruction
                    + "\n"
                    + "Mode: aggressive.\n"
                    + "If the current approach is weak, replace it decisively. "
                    + "Favor passing quickly, even if the rewritten solution is larger."
                )
            return (
                profile_instruction
                + "\n"
                + "Mode: aggressive.\n"
                + "Favor a solution that is likely to pass quickly. "
                + "Prioritize correctness over elegance."
            )
        if has_previous_code:
            return (
                profile_instruction
                + "\n"
                + "Mode: conservative.\n"
                + "Prefer targeted fixes first. Preserve working logic and improve only the failing parts."
            )
        return (
            profile_instruction
            + "\n"
            + "Mode: conservative.\n"
            + "Prefer a readable, robust solution with clear data handling and careful boundary cases."
        )

    @staticmethod
    def _sanitize_code(content: str) -> str:
        code = content.strip()
        if code.startswith("```"):
            lines = code.splitlines()
            if lines:
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            code = "\n".join(lines).strip()
        if code.endswith("```"):
            code = code[:-3].strip()
        return code


def generate_code(problem_title: str, problem_content: str) -> str:
    request = SolveRequest(
        title=problem_title,
        material=ProblemMaterial(title=problem_title, statement=problem_content),
    )
    return AISolver().generate(request).code
