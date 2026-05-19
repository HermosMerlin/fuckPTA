from __future__ import annotations

import unittest

from app_models import UserPreferences


class UserPreferencesTests(unittest.TestCase):
    def test_retry_profile_compatibility_from_legacy_fields(self) -> None:
        disabled = UserPreferences.from_dict({"auto_retry_enabled": False, "max_retries": 10})
        self.assertEqual(disabled.retry_profile, "off")
        self.assertFalse(disabled.auto_retry_enabled)
        self.assertEqual(disabled.max_retries, 0)

        aggressive = UserPreferences.from_dict({"auto_retry_enabled": True, "max_retries": 12})
        self.assertEqual(aggressive.retry_profile, "retry_10")
        self.assertEqual(aggressive.max_retries, 10)

    def test_skip_accepted_is_forced_true(self) -> None:
        preferences = UserPreferences.from_dict({"retry_profile": "retry_3", "skip_accepted": False})
        self.assertTrue(preferences.skip_accepted)

    def test_solver_profile_and_queue_concurrency_are_normalized(self) -> None:
        preferences = UserPreferences.from_dict({"solver_profile": "invalid", "queue_concurrency": 0})
        self.assertEqual(preferences.solver_profile, "focused")
        self.assertEqual(preferences.queue_concurrency, 1)

    def test_legacy_stop_on_first_failure_field_is_ignored(self) -> None:
        preferences = UserPreferences.from_dict({"retry_profile": "retry_3", "stop_on_first_failure": True})
        self.assertFalse(hasattr(preferences, "stop_on_first_failure"))


if __name__ == "__main__":
    unittest.main()
