from __future__ import annotations

import unittest
from dataclasses import asdict

from app_models import ProblemSummary, TaskItem, TaskRun, UserPreferences


def make_problem(problem_id: str = "p-1") -> ProblemSummary:
    return ProblemSummary(
        problem_id=problem_id,
        label="A",
        title="Alpha",
        url=f"https://example.com/{problem_id}",
    )


class UserPreferencesTests(unittest.TestCase):
    def test_defaults_use_new_submission_strategy(self) -> None:
        preferences = UserPreferences()
        self.assertEqual(preferences.submission_policy, "auto_submit")
        self.assertEqual(preferences.retry_profile, "retry_3")
        self.assertTrue(preferences.skip_accepted)
        self.assertEqual(preferences.queue_concurrency, 1)

    def test_retry_profile_compatibility_from_legacy_fields(self) -> None:
        disabled = UserPreferences.from_dict({"auto_retry_enabled": False, "max_retries": 10})
        self.assertEqual(disabled.retry_profile, "off")
        self.assertFalse(disabled.auto_retry_enabled)
        self.assertEqual(disabled.max_retries, 0)

        aggressive = UserPreferences.from_dict({"auto_retry_enabled": True, "max_retries": 12})
        self.assertEqual(aggressive.retry_profile, "retry_10")
        self.assertEqual(aggressive.max_retries, 10)

    def test_skip_accepted_false_can_persist(self) -> None:
        preferences = UserPreferences.from_dict({"retry_profile": "retry_3", "skip_accepted": False})
        self.assertFalse(preferences.skip_accepted)
        self.assertFalse(preferences.normalized().skip_accepted)

    def test_solver_profile_and_queue_concurrency_are_normalized(self) -> None:
        preferences = UserPreferences.from_dict({"solver_profile": "invalid", "queue_concurrency": 0})
        self.assertEqual(preferences.solver_profile, "focused")
        self.assertEqual(preferences.queue_concurrency, 1)


class PersistenceRoundTripTests(unittest.TestCase):
    def test_task_item_round_trip_preserves_stage_fields(self) -> None:
        item = TaskItem.new(make_problem())
        item.current_stage = "generating"
        item.current_stage_label = "正在生成"
        item.next_action_label = "等待生成完成"
        item.blocking_issue_kind = "auth_required"

        restored = TaskItem.from_dict(asdict(item))

        self.assertEqual(restored.current_stage, "generating")
        self.assertEqual(restored.current_stage_label, "正在生成")
        self.assertEqual(restored.next_action_label, "等待生成完成")
        self.assertEqual(restored.blocking_issue_kind, "auth_required")

    def test_task_run_round_trip_preserves_last_user_message(self) -> None:
        task = TaskRun.new(
            mode="single",
            title="Demo",
            items=[TaskItem.new(make_problem())],
            preferences=UserPreferences(),
        )
        task.last_user_message = "队列已暂停。"

        restored = TaskRun.from_dict(asdict(task))

        self.assertEqual(restored.last_user_message, "队列已暂停。")
        self.assertEqual(restored.preferences.submission_policy, "auto_submit")


if __name__ == "__main__":
    unittest.main()
