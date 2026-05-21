"""Queue preparation and execution use cases."""

from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Callable

from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, TaskItem, TaskRun, UserPreferences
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
        cache: dict[str, list[ProblemSummary]] = {}
        fetched: dict[str, list[ProblemSummary]] = {}
        for set_id in snapshot.set_ids:
            rows = self.pta_service.fetch_problems(set_id)
            problems = [self.workflow.problem_from_row(row, problem_set_id=set_id) for row in rows]
            cache[set_id] = problems
            fetched[set_id] = problems

        ordered: list[ProblemSummary] = []
        for set_id in snapshot.set_ids:
            if set_id in snapshot.subset_problem_ids:
                selected_ids = set(snapshot.subset_problem_ids[set_id])
                ordered.extend([problem for problem in cache.get(set_id, []) if problem.problem_id in selected_ids])
            else:
                ordered.extend(cache.get(set_id, []))

        if not ordered:
            raise RuntimeError("当前没有选中的题目，无法准备队列。")

        if len(snapshot.set_ids) == 1:
            only_set = next((item for item in problem_sets if item.problem_set_id == snapshot.set_ids[0]), None)
            if only_set is not None:
                task = self.workflow.create_problem_set_task(only_set, ordered, preferences)
            else:
                task = self.workflow.create_problem_scope_task("选中题目队列", ordered, preferences)
        else:
            task = self.workflow.create_problem_scope_task(
                f"{len(snapshot.set_ids)} 个题集 / {len(ordered)} 道题目",
                ordered,
                preferences,
                mode="multi_set",
            )

        return PreparedRun(
            missing_cache=fetched,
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
        concurrency = max(1, task.preferences.queue_concurrency)
        if concurrency > 1 and task.preferences.submission_policy == "auto_submit":
            return self._run_auto_submit_pipeline(task, client, should_pause=should_pause, concurrency=concurrency)

        event = WorkflowEvent("队列已继续。", task, item=task.current_item())
        while True:
            if should_pause():
                task = self.workflow.pause_task(task)
                return QueueExecutionPlan(
                    event=WorkflowEvent("队列已暂停。", task, item=task.current_item()),
                    concurrency=concurrency,
                )
            event = self.workflow.step_task(task, client)
            task = event.task
            if event.requires_review or event.queue_finished:
                return QueueExecutionPlan(event=event, concurrency=concurrency)
            if should_pause():
                task = self.workflow.pause_task(task)
                return QueueExecutionPlan(
                    event=WorkflowEvent("队列已暂停。", task, item=task.current_item()),
                    concurrency=concurrency,
                )
            if task.status in {"paused", "completed", "cancelled", "failed"}:
                return QueueExecutionPlan(event=event, concurrency=concurrency)
            if task.preferences.submission_policy != "auto_submit":
                return QueueExecutionPlan(event=event, concurrency=concurrency)

    def _run_auto_submit_pipeline(
        self,
        task: TaskRun,
        client,
        *,
        should_pause: Callable[[], bool],
        concurrency: int,
    ) -> QueueExecutionPlan:
        task.status = "running"
        event = WorkflowEvent("队列已继续。", task, item=task.current_item())
        active: dict[Future[AttemptRecord], TaskItem] = {}

        def advance() -> None:
            self.workflow._advance_to_next_actionable(task)

        def finish_completed(block: bool = False) -> None:
            if not active:
                return
            done = wait(active.keys(), return_when=FIRST_COMPLETED if block else FIRST_COMPLETED, timeout=None if block else 0).done
            for future in list(done):
                item = active.pop(future)
                future.result()
                message = f"已为 {item.problem.label} 生成 v{item.attempt_count}。"
                self.workflow._set_task_message(task, message)
                self.workflow.store.save_task(task)

        def schedule_ready_items() -> None:
            advance()
            scheduled = {item.item_id for item in active.values()}
            for index in range(task.current_index, len(task.items)):
                if len(active) >= concurrency:
                    return
                item = task.items[index]
                if item.item_id in scheduled or item.status in {"generating", "review_ready", "accepted", "failed", "skipped"}:
                    continue
                if item.problem.accepted and task.preferences.skip_accepted and item.status == "pending":
                    item.status = "skipped"
                    item.skip_reason = "PTA 已标记为通过，已自动跳过。"
                    self.workflow.set_item_stage(item, "skipped", "已跳过已通过题目", next_action="处理下一题")
                    self.workflow.store.save_task(task)
                    advance()
                    continue
                if item.status in {"pending", "retrying"}:
                    self.workflow.prepare_generation(task, item, client)
                    active[executor.submit(self.workflow.generate_prepared_attempt, task, item)] = item

        with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="queue-ai") as executor:
            while True:
                finish_completed(block=False)
                schedule_ready_items()
                advance()

                current = task.current_item()
                if current is None:
                    if active:
                        finish_completed(block=True)
                        continue
                    task.status = "completed"
                    message = "队列已完成。"
                    self.workflow._set_task_message(task, message)
                    self.workflow.store.save_task(task)
                    return QueueExecutionPlan(WorkflowEvent(message, task, queue_finished=True), concurrency)

                if should_pause():
                    while active:
                        finish_completed(block=True)
                    paused = self.workflow.pause_task(task)
                    return QueueExecutionPlan(WorkflowEvent("队列已暂停。", paused, item=paused.current_item()), concurrency)

                if current.status == "review_ready":
                    event = self.workflow.submit_current(task, client)
                    task = event.task
                    if event.queue_finished or task.status in {"paused", "completed", "cancelled", "failed"}:
                        return QueueExecutionPlan(event, concurrency)
                    continue

                if current.status == "generating" or active:
                    finish_completed(block=True)
                    continue

                if task.status in {"paused", "completed", "cancelled", "failed"}:
                    return QueueExecutionPlan(event, concurrency)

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
