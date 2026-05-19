"""Repository-style adapter over the existing LocalStore."""

from __future__ import annotations

from typing import Any

from app_models import AttemptRecord, ProblemSetSummary, TaskRun, UserPreferences


class TaskStoreRepository:
    def __init__(self, store: Any) -> None:
        self.store = store

    def load_preferences(self) -> UserPreferences:
        return self.store.load_preferences()

    def save_preferences(self, preferences: UserPreferences) -> UserPreferences:
        return self.store.save_preferences(preferences)

    def load_problem_set_cache(self) -> list[ProblemSetSummary]:
        return self.store.load_problem_set_cache()

    def save_problem_set_cache(self, items: list[ProblemSetSummary]) -> None:
        self.store.save_problem_set_cache(items)

    def clear_problem_set_cache(self) -> None:
        if hasattr(self.store, "clear_problem_set_cache"):
            self.store.clear_problem_set_cache()

    def latest_unfinished_task(self) -> TaskRun | None:
        return self.store.latest_unfinished_task()

    def latest_task(self) -> TaskRun | None:
        return self.store.latest_task()

    def list_tasks(self, limit: int = 20) -> list[TaskRun]:
        return self.store.list_tasks(limit=limit)

    def save_task(self, task: TaskRun) -> TaskRun:
        return self.store.save_task(task)

    def save_attempt(self, attempt: AttemptRecord) -> AttemptRecord:
        return self.store.save_attempt(attempt)

    def load_attempts(self, task_id: str, item_id: str | None = None) -> list[AttemptRecord]:
        return self.store.load_attempts(task_id, item_id)

    def load_attempt(self, task_id: str, attempt_id: str) -> AttemptRecord | None:
        return self.store.load_attempt(task_id, attempt_id)

    def log(self, level: str, message: str) -> None:
        self.store.log(level, message)

    def recent_logs(self, limit: int = 20) -> list[str]:
        return self.store.recent_logs(limit=limit)
