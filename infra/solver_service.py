"""Workflow-oriented solver service boundary."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from domain.ai_models import ProblemMaterial, SolverRequest, SolverResponse

if TYPE_CHECKING:
    from ai_client import AISolver


class ProblemMaterialBuilder:
    NOISE_PATTERNS = (
        r"^\s*(collect|favorite|back|submit)\s*$",
        r"^\s*(code length limit|time limit|memory limit).*$",
        r"^\s*(收藏|返回|提交)\s*$",
        r"^\s*(代码长度限制|时间限制|内存限制).*$",
        r"^\s*(author|source|unit test).*$",
    )
    CONSTRAINT_TOKENS = ("constraint", "constraints", "limit", "limits", "范围", "限制", "约束")
    NOTE_TOKENS = ("note", "notes", "input", "output", "hint", "说明", "提示", "输入", "输出", "注意")
    EXAMPLE_TOKENS = (
        "sample input",
        "sample output",
        "example input",
        "example output",
        "样例输入",
        "样例输出",
        "输入样例",
        "输出样例",
    )

    def build(self, *, title: str, content: str, raw_text: str = "") -> ProblemMaterial:
        normalized = self._normalize(content or raw_text)
        lines = [line.strip() for line in normalized.splitlines() if line.strip()]
        filtered_lines = [line for line in lines if not self._looks_like_noise(line)]

        constraints: list[str] = []
        notes: list[str] = []
        statement_lines: list[str] = []
        examples: list[str] = []
        example_buffer: list[str] = []
        in_example = False

        for line in filtered_lines:
            lowered = line.lower()

            if any(token in lowered for token in self.EXAMPLE_TOKENS):
                if example_buffer:
                    examples.append("\n".join(example_buffer))
                    example_buffer = []
                in_example = True
                example_buffer.append(line)
                continue

            if in_example:
                if self._looks_like_section_header(lowered) and example_buffer:
                    examples.append("\n".join(example_buffer))
                    example_buffer = []
                    in_example = False
                elif len(example_buffer) < 16:
                    example_buffer.append(line)
                    continue

            if any(token in lowered for token in self.CONSTRAINT_TOKENS):
                constraints.append(line)
                statement_lines.append(line)
                continue

            if any(token in lowered for token in self.NOTE_TOKENS) and len(line) <= 200:
                notes.append(line)

            statement_lines.append(line)

        if example_buffer:
            examples.append("\n".join(example_buffer))

        statement = "\n".join(statement_lines).strip() or self._normalize(raw_text)
        return ProblemMaterial(
            title=title.strip(),
            statement=statement,
            raw_text=self._normalize(raw_text),
            constraints=self._dedupe(constraints),
            examples=self._dedupe(examples),
            notes=self._dedupe(notes),
        )

    @staticmethod
    def _normalize(text: str) -> str:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    def _looks_like_noise(self, line: str) -> bool:
        return any(re.match(pattern, line, flags=re.IGNORECASE) for pattern in self.NOISE_PATTERNS)

    def _looks_like_section_header(self, lowered: str) -> bool:
        return any(token in lowered for token in self.CONSTRAINT_TOKENS + self.NOTE_TOKENS)

    @staticmethod
    def _dedupe(items: list[str]) -> list[str]:
        ordered: list[str] = []
        for item in items:
            clean = item.strip()
            if clean and clean not in ordered:
                ordered.append(clean)
        return ordered


class SolverService:
    def __init__(
        self,
        solver: AISolver | None = None,
        material_builder: ProblemMaterialBuilder | None = None,
    ) -> None:
        self.solver = solver
        self.material_builder = material_builder or ProblemMaterialBuilder()

    def solve(self, request: SolverRequest) -> SolverResponse:
        return self._solver().generate(request)

    def build_problem_material(self, *, title: str, content: str, raw_text: str = "") -> ProblemMaterial:
        return self.material_builder.build(title=title, content=content, raw_text=raw_text)

    def _solver(self):
        if self.solver is None:
            from ai_client import AISolver

            self.solver = AISolver()
        return self.solver
