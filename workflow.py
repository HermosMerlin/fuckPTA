"""Workflow engine for queue-based PTA solving."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import unified_diff
from typing import Any, Iterable

from app_models import (
    AttemptRecord,
    ProblemSetSummary,
    ProblemSummary,
    SubmissionResult,
    TaskItem,
    TaskRun,
    UserPreferences,
)
from domain.ai_models import SolverRequest
from infra.solver_service import SolverService
from local_store import LocalStore
from pta_models import ProblemRow, ProblemSetCandidate
from pta_parsing import SubmissionResultNormalizer


TERMINAL_ITEM_STATUSES = {
    "accepted",
    "failed",
    "skipped",
}


@dataclass(slots=True)
class WorkflowEvent:
    message: str
    task: TaskRun
    item: TaskItem | None = None
    attempt: AttemptRecord | None = None
    requires_review: bool = False
    queue_finished: bool = False


def classify_submission_result(text: str) -> SubmissionResult:
    verdict = SubmissionResultNormalizer().normalize(text)
    return SubmissionResult(
        kind=verdict.kind,
        raw_text=verdict.raw_text,
        summary=verdict.summary,
        accepted=verdict.accepted,
    )


class WorkflowEngine:
    def __init__(
        self,
        store: LocalStore,
        solver: Any | None = None,
        solver_service: SolverService | None = None,
    ) -> None:
        self.store = store
        self.solver = solver
        self.solver_service = solver_service

    @staticmethod
    def problem_set_from_candidate(candidate: ProblemSetCandidate) -> ProblemSetSummary:
        return ProblemSetSummary(
            problem_set_id=candidate.id,
            name=candidate.name,
            url=candidate.url,
            source=candidate.source,
            course_name=candidate.course_name,
            teacher_name=candidate.teacher_name,
            deadline=candidate.deadline,
            problem_count=candidate.problem_count,
            status=candidate.status,
            context=candidate.context,
        )

    @staticmethod
    def problem_from_row(row: ProblemRow, problem_set_id: str = "") -> ProblemSummary:
        problem_id = row.url or f"{problem_set_id}:{row.label}:{row.row_index}"
        return ProblemSummary(
            problem_id=problem_id,
            label=row.label,
            title=row.title,
            url=row.url,
            problem_set_id=problem_set_id,
            row_index=row.row_index,
            status_text=row.status_text,
            accepted=row.accepted,
        )

    def create_single_problem_task(
        self,
        problem: ProblemSummary,
        preferences: UserPreferences,
        problem_set: ProblemSetSummary | None = None,
    ) -> TaskRun:
        task = TaskRun.new(
            mode="single",
            title=f"{problem.label} {problem.title}".strip(),
            items=[TaskItem.new(problem)],
            preferences=preferences,
            problem_set=problem_set,
        )
        self.store.save_task(task)
        self.store.log("info", f"created single task {task.task_id} for {problem.title}")
        return task

    def create_problem_set_task(
        self,
        problem_set: ProblemSetSummary,
        problems: list[ProblemSummary],
        preferences: UserPreferences,
    ) -> TaskRun:
        items = [TaskItem.new(problem) for problem in problems]
        task = TaskRun.new(
            mode="problem_set",
            title=problem_set.name,
            items=items,
            preferences=preferences,
            problem_set=problem_set,
        )
        self.store.save_task(task)
        self.store.log("info", f"created problem-set task {task.task_id} with {len(items)} items")
        return task

    def create_problem_scope_task(
        self,
        title: str,
        problems: list[ProblemSummary],
        preferences: UserPreferences,
        *,
        mode: str = "problem_scope",
    ) -> TaskRun:
        items = [TaskItem.new(problem) for problem in problems]
        task = TaskRun.new(
            mode=mode,
            title=title,
            items=items,
            preferences=preferences,
            problem_set=None,
        )
        self.store.save_task(task)
        self.store.log("info", f"created scoped task {task.task_id} with {len(items)} items")
        return task

    def step_task(self, task: TaskRun, client) -> WorkflowEvent:
        task.status = "running"
        self._advance_to_next_actionable(task)
        self.store.save_task(task)

        while True:
            item = task.current_item()
            if item is None:
                task.status = "completed"
                self.store.save_task(task)
                return WorkflowEvent("队列已完成。", task, queue_finished=True)

            if item.problem.accepted and task.preferences.skip_accepted and item.status == "pending":
                item.status = "skipped"
                item.skip_reason = "PTA 已标记为通过。"
                item.touch()
                self.store.save_task(task)
                self._advance_to_next_actionable(task)
                continue

            if item.status in TERMINAL_ITEM_STATUSES:
                self._advance_to_next_actionable(task)
                continue

            if item.status in {"pending", "retrying"}:
                attempt = self._generate_attempt(task, item, client)
                event = WorkflowEvent(
                    message=f"已为 {item.problem.label} 生成 v{attempt.version}。",
                    task=task,
                    item=item,
                    attempt=attempt,
                    requires_review=task.preferences.submission_policy != "auto_submit",
                )
                self.store.save_task(task)
                if task.preferences.submission_policy != "auto_submit":
                    task.status = "paused"
                    self.store.save_task(task)
                return event

            if item.status == "review_ready":
                if task.preferences.submission_policy == "generate_only":
                    task.status = "paused"
                    self.store.save_task(task)
                    return WorkflowEvent(
                        "代码已生成，当前策略为仅生成。",
                        task,
                        item=item,
                        requires_review=True,
                    )
                if task.preferences.submission_policy == "review_required":
                    task.status = "paused"
                    self.store.save_task(task)
                    return WorkflowEvent(
                        "提交前需要人工审阅。",
                        task,
                        item=item,
                        requires_review=True,
                    )
                return self.submit_current(task, client)

            task.status = "paused"
            self.store.save_task(task)
            return WorkflowEvent(
                f"队列在 {item.problem.label} 暂停，当前状态为 {item.status}。",
                task,
                item=item,
            )

    def continue_task(self, task: TaskRun, client) -> WorkflowEvent:
        event = WorkflowEvent(message="队列已恢复。", task=task, item=task.current_item())
        while True:
            event = self.step_task(task, client)
            task = event.task
            if event.requires_review or event.queue_finished:
                return event
            if task.status in {"paused", "completed", "failed", "cancelled"}:
                return event
            if task.preferences.submission_policy != "auto_submit":
                return event

    def submit_current(self, task: TaskRun, client) -> WorkflowEvent:
        item = task.current_item()
        if item is None:
            task.status = "completed"
            self.store.save_task(task)
            return WorkflowEvent("队列已完成。", task, queue_finished=True)

        attempt = self.store.load_attempt(task.task_id, item.last_attempt_id)
        if attempt is None:
            return WorkflowEvent("当前题目没有可提交的生成版本。", task, item=item)

        self._ensure_problem_page(task, item, client)
        if not client.find_code_editor_and_fill(attempt.code):
            task.status = "paused"
            task.last_error = f"{item.problem.label} 未找到代码编辑器。"
            self.store.save_task(task)
            return WorkflowEvent("PTA 页面中未找到代码编辑器。", task, item=item, attempt=attempt)

        if not client.find_and_click_submit():
            task.status = "paused"
            task.last_error = f"{item.problem.label} 未找到提交按钮。"
            self.store.save_task(task)
            return WorkflowEvent("PTA 页面中未找到提交按钮。", task, item=item, attempt=attempt)

        result = classify_submission_result(client.get_submit_result())
        attempt.judge_feedback = result.raw_text
        attempt.submission_result = result
        self.store.save_attempt(attempt)

        item.last_result = result
        item.status = "accepted" if result.accepted else result.kind
        item.touch()

        if result.accepted:
            self.store.log("info", f"{task.task_id}:{item.problem.label} accepted")
            self.store.save_task(task)
            self._advance_to_next_actionable(task)
            if task.current_item() is None:
                task.status = "completed"
                self.store.save_task(task)
                return WorkflowEvent(
                    f"{item.problem.label} 已通过，队列已完成。",
                    task,
                    item=item,
                    attempt=attempt,
                    queue_finished=True,
                )
            return WorkflowEvent(
                f"{item.problem.label} 已通过。",
                task,
                item=item,
                attempt=attempt,
            )

        if self._should_retry(task, item):
            item.status = "retrying"
            item.notes.append(f"判题结果为 {result.kind}，已安排重试。")
            self.store.log("warning", f"{task.task_id}:{item.problem.label} retry scheduled ({result.kind})")
            self.store.save_task(task)
            generated = self._generate_attempt(task, item, client)
            if task.preferences.submission_policy == "auto_submit":
                task.status = "running"
                self.store.save_task(task)
                return WorkflowEvent(
                    f"{item.problem.label} 判题为 {result.kind}，已生成重试版本 v{generated.version}。",
                    task,
                    item=item,
                    attempt=generated,
                    requires_review=False,
                )
            task.status = "paused"
            self.store.save_task(task)
            return WorkflowEvent(
                f"{item.problem.label} 判题为 {result.kind}，已生成重试版本 v{generated.version}。",
                task,
                item=item,
                attempt=generated,
                requires_review=True,
            )

        item.status = "failed"
        item.notes.append(f"已在 {item.attempt_count} 次尝试后失败：{result.kind}。")
        task.last_error = f"{item.problem.label} 失败：{result.summary}"
        self.store.log("warning", f"{task.task_id}:{item.problem.label} failed after {item.attempt_count} attempts")
        self.store.save_task(task)

        self._advance_to_next_actionable(task)
        if task.current_item() is None:
            task.status = "completed"
            self.store.save_task(task)
            return WorkflowEvent(
                f"{item.problem.label} 失败。全部题目已至少执行一遍，队列结束。",
                task,
                item=item,
                attempt=attempt,
                queue_finished=True,
            )
        return WorkflowEvent(
            f"{item.problem.label} 失败，继续处理下一题。",
            task,
            item=item,
            attempt=attempt,
        )

    def pause_task(self, task: TaskRun) -> TaskRun:
        task.status = "paused"
        self.store.save_task(task)
        return task

    def cancel_remaining(self, task: TaskRun, reason: str = "用户取消了剩余任务。") -> WorkflowEvent:
        cancelled = 0
        for item in task.items:
            if item.status in TERMINAL_ITEM_STATUSES:
                continue
            if item.status == "accepted":
                continue
            item.status = "skipped"
            item.skip_reason = reason
            item.notes.append(reason)
            item.touch()
            cancelled += 1
        task.status = "cancelled"
        self._advance_to_next_actionable(task)
        self.store.save_task(task)
        return WorkflowEvent(f"已取消剩余 {cancelled} 项任务。", task, queue_finished=True)

    def skip_current(self, task: TaskRun, reason: str = "用户跳过了当前题目。") -> WorkflowEvent:
        item = task.current_item()
        if item is None:
            return WorkflowEvent("当前没有可跳过的题目。", task)
        item.status = "skipped"
        item.skip_reason = reason
        item.touch()
        self._advance_to_next_actionable(task)
        task.status = "paused" if task.current_item() else "completed"
        self.store.save_task(task)
        return WorkflowEvent(f"{item.problem.label} 已跳过。", task, item=item, queue_finished=task.status == "completed")

    def rerun_failed(self, task: TaskRun) -> WorkflowEvent:
        rerun_count = 0
        for item in task.items:
            if item.status == "failed":
                item.status = "pending"
                item.last_result = None
                item.last_attempt_id = ""
                item.attempt_count = 0
                item.notes.append("已重置为失败题重跑。")
                item.touch()
                rerun_count += 1
        task.current_index = 0
        task.status = "queued"
        self._advance_to_next_actionable(task)
        self.store.save_task(task)
        return WorkflowEvent(f"已重置 {rerun_count} 个失败题目，准备重跑。", task)

    def load_attempts_for_item(self, task: TaskRun, item: TaskItem | None) -> list[AttemptRecord]:
        if item is None:
            return []
        return sorted(self.store.load_attempts(task.task_id, item.item_id), key=lambda attempt: attempt.version)

    def diff_attempt_versions(
        self,
        attempts: Iterable[AttemptRecord],
        left_version: int,
        right_version: int,
    ) -> str:
        version_map = {attempt.version: attempt for attempt in attempts}
        left = version_map.get(left_version)
        right = version_map.get(right_version)
        if left is None or right is None:
            return "未找到请求比较的版本。"
        diff = unified_diff(
            left.code.splitlines(),
            right.code.splitlines(),
            fromfile=f"v{left.version}",
            tofile=f"v{right.version}",
            lineterm="",
        )
        result = "\n".join(diff)
        return result or "版本间没有代码差异。"

    def _generate_attempt(self, task: TaskRun, item: TaskItem, client) -> AttemptRecord:
        self._ensure_problem_content(task, item, client)
        attempts = self.store.load_attempts(task.task_id, item.item_id)
        previous_attempt = attempts[-1] if attempts else None
        previous_feedback = self._latest_feedback(previous_attempt)
        history = self._summarize_attempt_history(attempts)
        request = SolverRequest(
            title=item.problem.title,
            material=self._solver_service().build_problem_material(
                title=item.problem.title,
                content=item.problem.content_snapshot,
                raw_text=item.problem.raw_content_snapshot,
            ),
            solver_mode=task.preferences.solver_mode,
            solver_profile=task.preferences.solver_profile,
            previous_code=previous_attempt.code if previous_attempt and previous_feedback else "",
            judge_feedback=previous_feedback,
            edit_summary=self._latest_edit_summary(previous_attempt),
            attempt_index=item.attempt_count + 1,
            attempt_history=history,
            require_no_comments=True,
        )
        response = self._solver_service().solve(request)
        attempt = AttemptRecord.new(
            task_id=task.task_id,
            item_id=item.item_id,
            version=item.attempt_count + 1,
            solver_mode=task.preferences.solver_mode,
            prompt=response.prompt,
            code=response.code,
            judge_feedback=previous_feedback,
            edit_summary="由 AI 求解器生成。",
        )
        self.store.save_attempt(attempt)
        item.attempt_count = attempt.version
        item.last_attempt_id = attempt.attempt_id
        item.status = "review_ready"
        if not item.started_at:
            item.started_at = attempt.created_at
        item.touch()
        return attempt

    @staticmethod
    def _summarize_history(history: Iterable[str], limit: int = 5) -> list[str]:
        items = [item.strip() for item in history if item and item.strip()]
        return items[-limit:]

    def _summarize_attempt_history(self, attempts: Iterable[AttemptRecord], limit: int = 5) -> list[str]:
        history: list[str] = []
        for attempt in attempts:
            verdict = attempt.submission_result.kind if attempt.submission_result else "generated"
            manual = "manual" if attempt.manually_edited else "ai"
            feedback = self._truncate_feedback(
                attempt.submission_result.raw_text if attempt.submission_result else attempt.judge_feedback
            )
            summary = f"v{attempt.version}: verdict={verdict}; edited={manual}"
            if feedback:
                summary += f"; feedback={feedback}"
            history.append(summary)
        return self._summarize_history(history, limit=limit)

    @staticmethod
    def _latest_feedback(attempt: AttemptRecord | None) -> str:
        if attempt is None:
            return ""
        if attempt.submission_result and attempt.submission_result.raw_text.strip():
            return attempt.submission_result.raw_text.strip()
        return attempt.judge_feedback.strip()

    @staticmethod
    def _latest_edit_summary(attempt: AttemptRecord | None) -> str:
        if attempt is None:
            return ""
        summary = attempt.edit_summary.strip()
        if summary:
            return summary
        if attempt.manually_edited:
            return "User edited the previous attempt before retry."
        return ""

    @staticmethod
    def _truncate_feedback(text: str, limit: int = 120) -> str:
        compact = " ".join((text or "").split())
        if len(compact) <= limit:
            return compact
        return compact[: limit - 3] + "..."

    def _solver_service(self) -> SolverService:
        if self.solver_service is None:
            self.solver_service = SolverService(solver=self.solver)
        return self.solver_service

    def _ensure_problem_content(self, task: TaskRun, item: TaskItem, client) -> None:
        self._ensure_problem_page(task, item, client)
        problem = client.get_problem_content()
        item.problem.title = problem.title or item.problem.title
        item.problem.content_snapshot = problem.content
        item.problem.raw_content_snapshot = problem.raw_text
        item.problem.url = problem.url or item.problem.url
        item.touch()
        self.store.save_task(task)

    def _ensure_problem_page(self, task: TaskRun, item: TaskItem, client) -> None:
        if item.problem.url:
            client.open_problem_url(item.problem.url)
            return
        if task.problem_set and task.problem_set.problem_set_id:
            client.enter_problem_set(task.problem_set.problem_set_id)
            client.goto_preferred_problem_type()
            client.click_problem_row(item.problem.row_index)
            problem = client.get_problem_content()
            item.problem.url = problem.url
            item.problem.content_snapshot = problem.content
            item.problem.raw_content_snapshot = problem.raw_text
            item.touch()
            self.store.save_task(task)

    def _should_retry(self, task: TaskRun, item: TaskItem) -> bool:
        if not task.preferences.auto_retry_enabled:
            return False
        retry_count = max(0, item.attempt_count - 1)
        return retry_count < task.preferences.max_retries

    def _advance_to_next_actionable(self, task: TaskRun) -> None:
        while task.current_index < len(task.items):
            item = task.items[task.current_index]
            if item.status in TERMINAL_ITEM_STATUSES:
                task.current_index += 1
                continue
            break
        task.touch()
