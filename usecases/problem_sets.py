"""Problem-set refresh and load use cases."""

from __future__ import annotations

from app_models import ProblemSetSummary, ProblemSummary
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
