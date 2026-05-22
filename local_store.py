"""Local runtime helpers for in-memory runs, cache cleanup, and logs."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any
import json
import logging

import config
from app_models import (
    AttemptRecord,
    ProblemSetSummary,
    TaskRun,
    UserPreferences,
)


class LocalStore:
    def __init__(self) -> None:
        config.get_data_paths()
        self.data_dir = Path(config.DATA_DIR)
        self.tasks_dir = Path(config.TASKS_DIR)
        self.attempts_dir = Path(config.ATTEMPTS_DIR)
        self.cache_dir = Path(config.CACHE_DIR)
        self.logs_dir = Path(config.LOGS_DIR)
        self._tasks: dict[str, TaskRun] = {}
        self._attempts: dict[tuple[str, str], AttemptRecord] = {}
        self.logger = self._build_logger()

    def _build_logger(self) -> logging.Logger:
        logger = logging.getLogger("fuckpta.app")
        if logger.handlers:
            return logger

        logger.setLevel(logging.INFO)
        log_path = self.logs_dir / "app.log"
        handler = logging.FileHandler(log_path, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
        logger.propagate = False
        return logger

    @staticmethod
    def _read_json(path: Path, default: Any) -> Any:
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default

    @staticmethod
    def _write_json(path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def log(self, level: str, message: str) -> None:
        getattr(self.logger, level.lower(), self.logger.info)(message)

    def load_preferences(self) -> UserPreferences:
        return UserPreferences.from_dict(config.get_user_preferences())

    def save_preferences(self, preferences: UserPreferences) -> UserPreferences:
        normalized = preferences.normalized()
        config.save_user_preferences(asdict(normalized))
        self.log("info", f"preferences updated: {normalized.submission_policy}, retries={normalized.max_retries}")
        return normalized

    def task_path(self, task_id: str) -> Path:
        return self.tasks_dir / f"{task_id}.json"

    def save_task(self, task: TaskRun) -> TaskRun:
        task.touch()
        self._tasks[task.task_id] = TaskRun.from_dict(asdict(task))
        return task

    def load_task(self, task_id: str) -> TaskRun | None:
        task = self._tasks.get(task_id)
        return TaskRun.from_dict(asdict(task)) if task is not None else None

    def list_tasks(self, limit: int = 20) -> list[TaskRun]:
        tasks = sorted(self._tasks.values(), key=lambda task: task.updated_at, reverse=True)
        return [TaskRun.from_dict(asdict(task)) for task in tasks[:limit]]

    def list_unfinished_tasks(self, limit: int = 20) -> list[TaskRun]:
        return [
            task
            for task in self.list_tasks(limit=limit)
            if task.status in {"queued", "running", "paused"}
        ]

    def latest_task(self) -> TaskRun | None:
        tasks = self.list_tasks(limit=1)
        return tasks[0] if tasks else None

    def latest_unfinished_task(self) -> TaskRun | None:
        tasks = self.list_unfinished_tasks(limit=1)
        return tasks[0] if tasks else None

    def attempt_dir(self, task_id: str) -> Path:
        return self.attempts_dir / task_id

    def save_attempt(self, attempt: AttemptRecord) -> AttemptRecord:
        self._attempts[(attempt.task_id, attempt.attempt_id)] = AttemptRecord.from_dict(asdict(attempt))
        return attempt

    def load_attempts(self, task_id: str, item_id: str | None = None) -> list[AttemptRecord]:
        attempts = [attempt for (stored_task_id, _), attempt in self._attempts.items() if stored_task_id == task_id]
        if item_id:
            attempts = [attempt for attempt in attempts if attempt.item_id == item_id]
        return [AttemptRecord.from_dict(asdict(attempt)) for attempt in sorted(attempts, key=lambda attempt: attempt.version)]

    def load_attempt(self, task_id: str, attempt_id: str) -> AttemptRecord | None:
        attempt = self._attempts.get((task_id, attempt_id))
        return AttemptRecord.from_dict(asdict(attempt)) if attempt is not None else None

    def save_problem_set_cache(self, items: list[ProblemSetSummary]) -> None:
        self.clear_problem_set_cache()

    def load_problem_set_cache(self) -> list[ProblemSetSummary]:
        self.clear_problem_set_cache()
        return []

    def clear_problem_set_cache(self) -> None:
        path = self.cache_dir / "problem_sets.json"
        if path.exists():
            path.unlink()

    def recent_logs(self, limit: int = 20) -> list[str]:
        path = self.logs_dir / "app.log"
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return lines[-limit:]
