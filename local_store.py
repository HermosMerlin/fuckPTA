"""Persistence helpers for task runs, attempts, cache, and logs."""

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
        self._write_json(self.task_path(task.task_id), asdict(task))
        return task

    def load_task(self, task_id: str) -> TaskRun | None:
        payload = self._read_json(self.task_path(task_id), None)
        if not isinstance(payload, dict):
            return None
        return TaskRun.from_dict(payload)

    def list_tasks(self, limit: int = 20) -> list[TaskRun]:
        tasks: list[TaskRun] = []
        for path in sorted(self.tasks_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
            payload = self._read_json(path, None)
            if isinstance(payload, dict):
                tasks.append(TaskRun.from_dict(payload))
            if len(tasks) >= limit:
                break
        return tasks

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
        target = self.attempt_dir(attempt.task_id) / f"{attempt.attempt_id}.json"
        self._write_json(target, asdict(attempt))
        return attempt

    def load_attempts(self, task_id: str, item_id: str | None = None) -> list[AttemptRecord]:
        target_dir = self.attempt_dir(task_id)
        attempts: list[AttemptRecord] = []
        for path in sorted(target_dir.glob("*.json"), key=lambda item: item.stat().st_mtime):
            payload = self._read_json(path, None)
            if not isinstance(payload, dict):
                continue
            attempt = AttemptRecord.from_dict(payload)
            if item_id and attempt.item_id != item_id:
                continue
            attempts.append(attempt)
        return attempts

    def load_attempt(self, task_id: str, attempt_id: str) -> AttemptRecord | None:
        path = self.attempt_dir(task_id) / f"{attempt_id}.json"
        payload = self._read_json(path, None)
        if not isinstance(payload, dict):
            return None
        return AttemptRecord.from_dict(payload)

    def save_problem_set_cache(self, items: list[ProblemSetSummary]) -> None:
        payload = {
            "cached_at": items[0].cached_at if items else "",
            "items": [asdict(item) for item in items],
        }
        self._write_json(self.cache_dir / "problem_sets.json", payload)

    def load_problem_set_cache(self) -> list[ProblemSetSummary]:
        payload = self._read_json(self.cache_dir / "problem_sets.json", {})
        if not isinstance(payload, dict):
            return []
        return [ProblemSetSummary.from_dict(item) for item in payload.get("items", []) if isinstance(item, dict)]

    def recent_logs(self, limit: int = 20) -> list[str]:
        path = self.logs_dir / "app.log"
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return lines[-limit:]
