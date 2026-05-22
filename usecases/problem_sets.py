"""Problem-set refresh and load use cases."""

from __future__ import annotations

from app_models import ProblemSetSummary
from domain.presentation import (
    ProblemSetCardModel,
    build_problem_set_card,
    problem_set_card_sort_key,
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

    def refresh_problem_set_cards(
        self,
        selected_set_ids: list[str] | None = None,
        problem_sets: list[ProblemSetSummary] | None = None,
    ) -> list[ProblemSetCardModel]:
        selected = set(selected_set_ids or [])
        cards = [
            build_problem_set_card(summary, selected=summary.problem_set_id in selected)
            for summary in (list(problem_sets) if problem_sets is not None else self.refresh_problem_sets())
        ]
        return sorted(cards, key=problem_set_card_sort_key)
