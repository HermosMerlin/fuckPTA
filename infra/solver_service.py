"""Workflow-oriented solver service boundary."""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.ai_models import ProblemMaterial, SolverRequest, SolverResponse
from pta_parsing import ProblemStatementStructurer, normalize_text

if TYPE_CHECKING:
    from ai_client import AISolver


class ProblemMaterialBuilder:
    def __init__(self, structurer: ProblemStatementStructurer | None = None) -> None:
        self.structurer = structurer or ProblemStatementStructurer()

    def build(self, *, title: str, content: str, raw_text: str = "") -> ProblemMaterial:
        normalized_content = normalize_text(content)
        normalized_raw = normalize_text(raw_text or content)
        primary_sections = self.structurer.split_sections(normalized_content or normalized_raw)
        fallback_sections = self.structurer.split_sections(normalized_raw) if normalized_raw else {}
        sections = self._merge_sections(primary_sections, fallback_sections)

        statement = self._compose_statement(sections) or normalized_raw
        notes = self._compose_notes(sections)
        return ProblemMaterial(
            title=title.strip(),
            statement=statement,
            raw_text=normalized_raw,
            constraints=self._dedupe(sections.get("constraints", [])),
            examples=self._dedupe(sections.get("examples", [])),
            notes=self._dedupe(notes),
        )

    @staticmethod
    def _merge_sections(
        primary: dict[str, list[str]],
        fallback: dict[str, list[str]],
    ) -> dict[str, list[str]]:
        merged: dict[str, list[str]] = {}
        for key in set(primary) | set(fallback):
            primary_items = [item for item in primary.get(key, []) if item.strip()]
            fallback_items = [item for item in fallback.get(key, []) if item.strip()]
            merged[key] = primary_items or fallback_items
            if primary_items and fallback_items and key in {"constraints", "examples", "notes"}:
                merged[key] = primary_items + [item for item in fallback_items if item not in primary_items]
        return merged

    def _compose_statement(self, sections: dict[str, list[str]]) -> str:
        blocks: list[str] = []
        statement_block = normalize_text("\n".join(sections.get("statement", [])))
        if statement_block:
            blocks.append(statement_block)

        input_block = normalize_text("\n".join(sections.get("input", [])))
        if input_block:
            blocks.append(f"Input Specification\n{input_block}")

        output_block = normalize_text("\n".join(sections.get("output", [])))
        if output_block:
            blocks.append(f"Output Specification\n{output_block}")
        return normalize_text("\n\n".join(blocks))

    def _compose_notes(self, sections: dict[str, list[str]]) -> list[str]:
        notes = list(sections.get("notes", []))
        for key in ("input", "output"):
            block = normalize_text("\n".join(sections.get(key, [])))
            if block:
                notes.append(block)
        return notes

    @staticmethod
    def _dedupe(items: list[str]) -> list[str]:
        ordered: list[str] = []
        for item in items:
            clean = normalize_text(item)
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

    def probe(self) -> tuple[str, str]:
        try:
            from config import AI_API_KEY
        except Exception as exc:
            return ("failed", f"Solver configuration could not be loaded: {exc}")
        if not AI_API_KEY:
            return ("missing", "API key is missing.")
        return ("ready", "Solver configuration is ready.")

    def _solver(self):
        if self.solver is None:
            from ai_client import AISolver

            self.solver = AISolver()
        return self.solver
