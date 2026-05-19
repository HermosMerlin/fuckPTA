"""Queue preparation and execution use cases."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app_models import ProblemSetSummary, ProblemSummary, TaskRun, UserPreferences
from domain.models import SelectionSnapshot
from domain.presentation import AttemptListSnapshot, QueueSnapshot, build_attempt_list_snapshot, build_queue_snapshot
from infra.pta_service import PtaService
from workflow import WorkflowEngine, WorkflowEvent


@dataclass(slots=True)
class PreparedRun:
    missing_cache: dict[str, list[ProblemSummary]]
    task: TaskRun
    set_count: int
    problem_count: int


@dataclass(slots=True)
class QueueExecutionPlan:
    event: WorkflowEvent
    concurrency: int


class QueueUseCase:
    def __init__(self, workflow: WorkflowEngine, pta_service: PtaService) -> None:
        self.workflow = workflow
        self.pta_service = pta_service

    def prepare_run(
        self,
        snapshot: SelectionSnapshot,
        *,
        problem_sets: list[ProblemSetSummary],
        problem_cache: dict[str, list[ProblemSummary]],
        preferences: UserPreferences,
    ) -> PreparedRun:
        cache: dict[str, list[ProblemSummary]] = {key: list(value) for key, value in problem_cache.items()}
        missing: dict[str, list[ProblemSummary]] = {}
        for set_id in snapshot.set_ids:
            if set_id in cache:
                continue
            rows = self.pta_service.fetch_problems(set_id)
            problems = [self.workflow.problem_from_row(row, problem_set_id=set_id) for row in rows]
            cache[set_id] = problems
            missing[set_id] = problems

        ordered: list[ProblemSummary] = []
        for set_id in snapshot.set_ids:
            if set_id in snapshot.subset_problem_ids:
                selected_ids = set(snapshot.subset_problem_ids[set_id])
                ordered.extend([problem for problem in cache.get(set_id, []) if problem.problem_id in selected_ids])
            else:
                ordered.extend(cache.get(set_id, []))

        if not ordered:
            raise RuntimeError("No problems are selected for queue preparation.")

        if len(snapshot.set_ids) == 1:
            only_set = next((item for item in problem_sets if item.problem_set_id == snapshot.set_ids[0]), None)
            if only_set is not None:
                task = self.workflow.create_problem_set_task(only_set, ordered, preferences)
            else:
                task = self.workflow.create_problem_scope_task("Scoped queue", ordered, preferences)
        else:
            task = self.workflow.create_problem_scope_task(
                f"{len(snapshot.set_ids)} set(s) / {len(ordered)} problem(s)",
                ordered,
                preferences,
                mode="multi_set",
            )

        return PreparedRun(
            missing_cache=missing,
            task=task,
            set_count=len(snapshot.set_ids),
            problem_count=len(ordered),
        )

    def run_queue(
        self,
        task: TaskRun,
        *,
        preferences: UserPreferences,
        should_pause: Callable[[], bool],
    ) -> QueueExecutionPlan:
        client = self.pta_service.workflow_client()
        task.preferences = preferences.normalized()
        event = WorkflowEvent("Queue resumed.", task, item=task.current_item())
        while True:
            if should_pause():
                task = self.workflow.pause_task(task)
                return QueueExecutionPlan(
                    event=WorkflowEvent("Queue paused.", task, item=task.current_item()),
                    concurrency=max(1, preferences.queue_concurrency),
                )
            event = self.workflow.step_task(task, client)
            task = event.task
            if event.requires_review or event.queue_finished:
                return QueueExecutionPlan(event=event, concurrency=max(1, preferences.queue_concurrency))
            if should_pause():
                task = self.workflow.pause_task(task)
                return QueueExecutionPlan(
                    event=WorkflowEvent("Queue paused.", task, item=task.current_item()),
                    concurrency=max(1, preferences.queue_concurrency),
                )
            if task.status in {"paused", "completed", "cancelled", "failed"}:
                return QueueExecutionPlan(event=event, concurrency=max(1, preferences.queue_concurrency))
            if task.preferences.submission_policy != "auto_submit":
                return QueueExecutionPlan(event=event, concurrency=max(1, preferences.queue_concurrency))

    def submit_current(self, task: TaskRun) -> WorkflowEvent:
        client = self.pta_service.workflow_client()
        return self.workflow.submit_current(task, client)

    def pause_run(self, task: TaskRun) -> QueueSnapshot:
        paused = self.workflow.pause_task(task)
        return self.get_queue_snapshot(paused, lifecycle="paused", last_message=paused.last_user_message)

    def cancel_run(self, task: TaskRun, reason: str = "用户取消了剩余任务。") -> WorkflowEvent:
        return self.workflow.cancel_remaining(task, reason=reason)

    def get_queue_snapshot(
        self,
        task: TaskRun,
        lifecycle: str | None = None,
        last_message: str = "",
    ) -> QueueSnapshot:
        return build_queue_snapshot(task, lifecycle=lifecycle, last_message=last_message)

    def get_current_attempts(self, task: TaskRun) -> AttemptListSnapshot:
        item = task.current_item()
        attempts = self.workflow.load_attempts_for_item(task, item)
        return build_attempt_list_snapshot(task, item, attempts)
