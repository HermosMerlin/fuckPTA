"""Problem-set refresh and load use cases."""

from __future__ import annotations

from app_models import ProblemSetSummary, ProblemSummary
from domain.presentation import (
    ProblemCardModel,
    ProblemSetCardModel,
    build_problem_card,
    build_problem_set_card,
)
from infra.pta_service import PtaService
from workflow import WorkflowEngine


class ProblemSetUseCase:
    def __init__(self, pta_service: PtaService, workflow: WorkflowEngine) -> None:
        self.pta_service = pta_service
        self.workflow = workflow

    def refresh_problem_sets(self) -> list[ProblemSetSummary]:
        return [
            self.workflow.problem_set_from_candidate(candidate)
            for candidate in self.pta_service.fetch_problem_sets()
        ]

    def load_problem_set(self, set_id: str) -> list[ProblemSummary]:
        return [
            self.workflow.problem_from_row(row, problem_set_id=set_id)
            for row in self.pta_service.fetch_problems(set_id)
        ]

    def refresh_problem_set_cards(
        self,
        selected_set_ids: list[str] | None = None,
        problem_sets: list[ProblemSetSummary] | None = None,
    ) -> list[ProblemSetCardModel]:
        selected = set(selected_set_ids or [])
        return [
            build_problem_set_card(summary, selected=summary.problem_set_id in selected)
            for summary in (list(problem_sets) if problem_sets is not None else self.refresh_problem_sets())
        ]

    def load_problem_cards(
        self,
        set_id: str,
        selected_problem_ids: list[str] | None = None,
        problems: list[ProblemSummary] | None = None,
    ) -> list[ProblemCardModel]:
        selected = set(selected_problem_ids or [])
        return [
            build_problem_card(problem, selected=problem.problem_id in selected)
            for problem in (list(problems) if problems is not None else self.load_problem_set(set_id))
        ]
