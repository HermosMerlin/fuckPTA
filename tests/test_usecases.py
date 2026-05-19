from __future__ import annotations

import unittest

from app_models import ProblemSetSummary, ProblemSummary, UserPreferences
from domain.models import SelectionSnapshot
from infra.pta_service import PtaServiceError
from usecases.auth import AuthUseCase
from usecases.bootstrap import BootstrapUseCase
from usecases.configuration import ConfigurationUseCase
from usecases.run_queue import QueueExecutionPlan, QueueUseCase
from workflow import WorkflowEngine


class FakeStore:
    def save_task(self, task):
        return task

    def log(self, level: str, message: str) -> None:
        return None


class FakePtaService:
    def __init__(self) -> None:
        self.rows_by_set = {"set-1": []}

    def fetch_problems(self, set_id: str):
        return self.rows_by_set.get(set_id, [])

    def collect_page_samples(self, set_id: str = "", problem_url: str = ""):
        return {
            "problem_sets": ["sample-1.json"],
            "problem_types": [],
            "problem_tables": ["sample-2.json"] if set_id else [],
            "problem_statements": ["sample-3.json"] if problem_url else [],
            "submission_results": [],
        }

    def workflow_client(self):
        return object()


class FakeAuthPtaService:
    def open_manual_login(self):
        raise PtaServiceError("browser unavailable")

    def confirm_manual_login(self):
        return (False, "still logging in")


class FakeUnreadableAuthPtaService(FakeAuthPtaService):
    def confirm_manual_login(self):
        raise PtaServiceError("session unreadable")


class FakeConfigService:
    def __init__(self) -> None:
        self.saved_api_key = ""
        self.preferences = UserPreferences()

    def save_api_key(self, api_key: str):
        self.saved_api_key = api_key.strip()
        return type("Runtime", (), {"api_key_configured": bool(self.saved_api_key)})()

    def load_user_preferences(self) -> UserPreferences:
        return self.preferences

    def save_user_preferences(self, preferences: UserPreferences) -> UserPreferences:
        self.preferences = preferences.normalized()
        return self.preferences

    def get_runtime_config(self):
        return type("Runtime", (), {"api_key_configured": bool(self.saved_api_key)})()


class FakeWorkflow(WorkflowEngine):
    def __init__(self) -> None:
        super().__init__(FakeStore())

    def step_task(self, task, client):
        task.status = "completed"
        return __import__("workflow").WorkflowEvent("done", task, queue_finished=True)


class BootstrapUseCaseTests(unittest.TestCase):
    def test_missing_api_routes_to_onboarding_api_step(self) -> None:
        result = BootstrapUseCase().evaluate(
            ("missing", "API key missing"),
            ("readable", "PTA ready"),
            model_name="demo",
        )
        self.assertEqual(result.startup_phase, "blocked")
        self.assertTrue(result.onboarding_active)
        self.assertEqual(result.onboarding_step, "api_config")


class AuthUseCaseTests(unittest.TestCase):
    def test_browser_launch_failure_is_classified(self) -> None:
        result = AuthUseCase(FakeAuthPtaService()).open_manual_login_browser("refresh_problem_sets")
        self.assertFalse(result.success)
        self.assertEqual(result.error_kind, "browser_launch_failed")
        self.assertEqual(result.resume_action, "refresh_problem_sets")

    def test_confirm_login_incomplete_is_classified(self) -> None:
        result = AuthUseCase(FakeAuthPtaService()).confirm_manual_login("refresh_problem_sets")
        self.assertFalse(result.success)
        self.assertEqual(result.error_kind, "login_incomplete")
        self.assertEqual(result.resume_action, "refresh_problem_sets")

    def test_confirm_login_session_failure_is_classified(self) -> None:
        result = AuthUseCase(FakeUnreadableAuthPtaService()).confirm_manual_login("refresh_problem_sets")
        self.assertFalse(result.success)
        self.assertEqual(result.error_kind, "session_unreadable")


class ConfigurationUseCaseTests(unittest.TestCase):
    def test_save_api_config_persists_preferences(self) -> None:
        usecase = ConfigurationUseCase(FakeConfigService())
        result = usecase.save_api_config("sk-demo", solver_profile="balanced", queue_concurrency=3)
        self.assertTrue(result.configured)
        self.assertEqual(result.preferences.solver_profile, "balanced")
        self.assertEqual(result.preferences.queue_concurrency, 3)


class QueueUseCaseTests(unittest.TestCase):
    def test_prepare_run_rejects_empty_scope(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = QueueUseCase(workflow, FakePtaService())
        with self.assertRaisesRegex(RuntimeError, "No problems are selected"):
            usecase.prepare_run(
                SelectionSnapshot(full_set_ids=[], subset_problem_ids={}),
                problem_sets=[],
                problem_cache={},
                preferences=UserPreferences(),
            )

    def test_prepare_run_uses_cached_subset(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = QueueUseCase(workflow, FakePtaService())
        problem_set = ProblemSetSummary(problem_set_id="set-1", name="One", url="https://example.com/set-1")
        problems = [
            ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a"),
            ProblemSummary(problem_id="p-2", label="B", title="Beta", url="https://example.com/b"),
        ]
        prepared = usecase.prepare_run(
            SelectionSnapshot(full_set_ids=[], subset_problem_ids={"set-1": ["p-2"]}),
            problem_sets=[problem_set],
            problem_cache={"set-1": problems},
            preferences=UserPreferences(),
        )
        self.assertEqual(prepared.problem_count, 1)
        self.assertEqual(prepared.task.items[0].problem.problem_id, "p-2")

    def test_run_queue_returns_execution_plan_with_concurrency(self) -> None:
        workflow = FakeWorkflow()
        usecase = QueueUseCase(workflow, FakePtaService())
        problem = ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a")
        task = workflow.create_problem_scope_task("Demo", [problem], UserPreferences(queue_concurrency=2))
        plan = usecase.run_queue(
            task,
            preferences=UserPreferences(queue_concurrency=2),
            should_pause=lambda: False,
        )
        self.assertIsInstance(plan, QueueExecutionPlan)
        self.assertEqual(plan.concurrency, 2)
        self.assertEqual(plan.event.message, "done")


class PtaServiceSampleTests(unittest.TestCase):
    def test_fake_service_exposes_sample_collection_shape(self) -> None:
        samples = FakePtaService().collect_page_samples(set_id="set-1", problem_url="https://example.com/problem")
        self.assertEqual(samples["problem_sets"], ["sample-1.json"])
        self.assertEqual(samples["problem_tables"], ["sample-2.json"])
        self.assertEqual(samples["problem_statements"], ["sample-3.json"])


if __name__ == "__main__":
    unittest.main()
