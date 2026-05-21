from __future__ import annotations

from dataclasses import asdict
import json
import logging
from pathlib import Path
import tempfile
import unittest

import config
from app_models import AttemptRecord, ProblemSummary, TaskItem, TaskRun, UserPreferences
from local_store import LocalStore


class LocalStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.original_paths = {
            "DATA_DIR": config.DATA_DIR,
            "SETTINGS_PATH": config.SETTINGS_PATH,
            "SECRETS_PATH": config.SECRETS_PATH,
            "SESSION_PATH": config.SESSION_PATH,
            "TASKS_DIR": config.TASKS_DIR,
            "ATTEMPTS_DIR": config.ATTEMPTS_DIR,
            "CACHE_DIR": config.CACHE_DIR,
            "LOGS_DIR": config.LOGS_DIR,
        }
        config.DATA_DIR = self.root
        config.SETTINGS_PATH = self.root / "settings.json"
        config.SECRETS_PATH = self.root / "secrets.json"
        config.SESSION_PATH = self.root / "pta_session.json"
        config.TASKS_DIR = self.root / "tasks"
        config.ATTEMPTS_DIR = self.root / "attempts"
        config.CACHE_DIR = self.root / "cache"
        config.LOGS_DIR = self.root / "logs"

    def tearDown(self) -> None:
        logger = logging.getLogger("fuckpta.app")
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)
        for name, value in self.original_paths.items():
            setattr(config, name, value)
        self.temp_dir.cleanup()

    def test_tasks_are_session_memory_only(self) -> None:
        store = LocalStore()
        task = self._make_task()

        store.save_task(task)

        self.assertEqual(store.load_task(task.task_id).task_id, task.task_id)
        self.assertEqual(store.latest_task().task_id, task.task_id)
        self.assertEqual(list((self.root / "tasks").glob("*.json")), [])
        self.assertIsNone(LocalStore().latest_task())

    def test_attempts_are_session_memory_only(self) -> None:
        store = LocalStore()
        task = self._make_task()
        item = task.items[0]
        attempt = AttemptRecord.new(task.task_id, item.item_id, 1, "conservative", "prompt", "int main(){return 0;}")

        store.save_attempt(attempt)

        self.assertEqual(store.load_attempt(task.task_id, attempt.attempt_id).code, "int main(){return 0;}")
        self.assertEqual(store.load_attempts(task.task_id, item.item_id)[0].attempt_id, attempt.attempt_id)
        self.assertEqual(list((self.root / "attempts").rglob("*.json")), [])
        self.assertIsNone(LocalStore().load_attempt(task.task_id, attempt.attempt_id))

    def test_stale_disk_run_artifacts_are_ignored_not_deleted(self) -> None:
        task = self._make_task()
        attempt = AttemptRecord.new(task.task_id, task.items[0].item_id, 1, "conservative", "prompt", "saved code")
        task_path = self.root / "tasks" / f"{task.task_id}.json"
        attempt_path = self.root / "attempts" / task.task_id / f"{attempt.attempt_id}.json"
        task_path.parent.mkdir(parents=True, exist_ok=True)
        attempt_path.parent.mkdir(parents=True, exist_ok=True)
        task_path.write_text(json.dumps(asdict(task), ensure_ascii=False), encoding="utf-8")
        attempt_path.write_text(json.dumps(asdict(attempt), ensure_ascii=False), encoding="utf-8")

        store = LocalStore()

        self.assertEqual(store.list_tasks(), [])
        self.assertEqual(store.load_attempts(task.task_id), [])
        self.assertTrue(task_path.exists())
        self.assertTrue(attempt_path.exists())

    @staticmethod
    def _make_task() -> TaskRun:
        problem = ProblemSummary("p-1", "A", "Alpha", "https://example.com/a")
        return TaskRun.new("single", "Demo", [TaskItem.new(problem)], UserPreferences())


if __name__ == "__main__":
    unittest.main()
