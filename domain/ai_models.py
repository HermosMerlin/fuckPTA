"""Domain models for solver-facing problem material."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class ProblemMaterial:
    title: str
    statement: str
    raw_text: str = ""
    constraints: list[str] = field(default_factory=list)
    examples: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class SolverRequest:
    title: str
    material: ProblemMaterial
    language: str = "C"
    solver_mode: str = "conservative"
    solver_profile: str = "focused"
    previous_code: str = ""
    judge_feedback: str = ""
    edit_summary: str = ""
    attempt_index: int = 1
    attempt_history: list[str] | None = None
    require_no_comments: bool = True


@dataclass(slots=True)
class SolverResponse:
    prompt: str
    code: str
