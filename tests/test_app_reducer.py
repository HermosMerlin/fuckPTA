from __future__ import annotations

import unittest

from app.actions import action
from app.commands import (
    LoadProblemSetCommand,
    PrepareAttemptsViewCommand,
    PrepareRunCommand,
    RefreshProblemSetsCommand,
    StartQueueRunCommand,
)
from app.reducer import reduce
from app.state import AppState, HealthState
from app_models import AttemptRecord, ProblemSummary, TaskItem, TaskRun, UserPreferences
from domain.presentation import ApiHealth, BrowserHealth, HealthSnapshot, PtaHealth, RuntimeHealth
from usecases.auth import AuthResult
from usecases.configuration import ConfigurationResult


def make_task() -> TaskRun:
    problem = ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a")
    return TaskRun.new(mode="single", title="Demo", items=[TaskItem.new(problem)], preferences=UserPreferences())


def make_health_snapshot(api_state: str = "ready", pta_state: str = "ready") -> HealthSnapshot:
    return HealthSnapshot(
        api=ApiHealth(state=api_state, label=f"API {api_state.title()}", detail="api detail", model="demo-model"),
        pta=PtaHealth(state=pta_state, label=f"PTA {pta_state.title()}", detail="pta detail"),
        browser=BrowserHealth(state="hidden", label="Hidden Browser", detail="hidden"),
        runtime=RuntimeHealth(state="ready" if api_state == "ready" and pta_state == "ready" else "blocked", label="Runtime", detail="runtime detail"),
    )


class ReducerTests(unittest.TestCase):
    def test_bootstrap_to_onboarding_routes_screen(self) -> None:
        state = AppState()
        snapshot = make_health_snapshot(api_state="missing", pta_state="ready")
        next_state, commands = reduce(
            state,
            action(
                "bootstrap.completed",
                phase="blocked",
                health_snapshot=snapshot,
                health=HealthState(api_state="missing", pta_session_state="readable", model_name="demo"),
                message="缺少 API Key。",
                onboarding_active=True,
                onboarding_step="api_config",
            ),
        )
        self.assertEqual(next_state.center_view, "onboarding")
        self.assertTrue(next_state.onboarding.active)
        self.assertEqual(next_state.onboarding.step, "api_config")
        self.assertIs(next_state.ui.health_snapshot, snapshot)
        self.assertFalse(commands)

    def test_preferences_open_uses_saved_values(self) -> None:
        state = AppState()
        state.preferences = UserPreferences(solver_profile="balanced", queue_concurrency=4)
        next_state, commands = reduce(state, action("preferences.open"))
        self.assertEqual(next_state.modal_state, "preferences")
        self.assertEqual(next_state.onboarding.solver_profile_input, "balanced")
        self.assertEqual(next_state.onboarding.queue_concurrency_input, "4")
        self.assertFalse(commands)

    def test_open_uncached_set_emits_load_command(self) -> None:
        state = AppState()
        next_state, commands = reduce(
            state,
            action("navigation.open_set", set_id="set-1", cached=False, open_after=True),
        )
        self.assertEqual(next_state.center_view, "problems")
        self.assertEqual(next_state.loading_problem_set_id, "set-1")
        self.assertEqual(len(commands), 1)
        self.assertIsInstance(commands[0], LoadProblemSetCommand)

    def test_run_requested_with_missing_health_opens_execution_lock_modal(self) -> None:
        state = AppState()
        state.selected_sets.add("set-1")
        state.health = HealthState(pta_session_state="readable", api_state="missing", model_name="demo")
        next_state, commands = reduce(state, action("run.requested"))
        self.assertEqual(next_state.modal_state, "execution-locked")
        self.assertFalse(commands)

    def test_run_requested_routes_to_review_selection(self) -> None:
        state = AppState()
        state.selected_sets.add("set-1")
        state.ui.health_snapshot = make_health_snapshot()
        state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
        next_state, commands = reduce(state, action("run.requested"))
        self.assertEqual(next_state.center_view, "review_selection")
        self.assertFalse(commands)

    def test_run_confirmed_then_prepared_auto_starts_queue(self) -> None:
        state = AppState()
        state.selected_sets.add("set-1")
        state.ui.health_snapshot = make_health_snapshot()
        state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
        state, commands = reduce(state, action("run.confirmed"))
        self.assertEqual(state.queue_state, "preparing")
        self.assertIsInstance(commands[0], PrepareRunCommand)

        task = make_task()
        queue_snapshot = type("QueueSnapshot", (), {"title": "Queue Snapshot"})()
        next_state, commands = reduce(
            state,
            action("run.prepared", task=task, queue_snapshot=queue_snapshot, message="Prepared queue.", missing_cache={}),
        )
        self.assertEqual(next_state.center_view, "queue")
        self.assertEqual(next_state.queue_state, "running")
        self.assertEqual(next_state.queue.current_task, task)
        self.assertIs(next_state.queue.snapshot, queue_snapshot)
        self.assertIsInstance(commands[0], StartQueueRunCommand)

    def test_attempts_open_pushes_navigation_and_emits_command(self) -> None:
        state = AppState()
        state.queue.current_task = make_task()
        state.center_view = "queue"
        next_state, commands = reduce(state, action("attempts.open", item_index=0))
        self.assertEqual(next_state.center_view, "attempts")
        self.assertEqual(len(next_state.navigation.stack), 1)
        self.assertIsInstance(commands[0], PrepareAttemptsViewCommand)

    def test_auth_confirmation_success_resumes_problem_set_refresh(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot(api_state="ready", pta_state="missing")
        state.health.api_state = "readable"
        state.onboarding.active = True
        state.onboarding.step = "pta_login"
        state.onboarding.pending_auth_action = "refresh_problem_sets"
        next_state, commands = reduce(
            state,
            action(
                "auth.confirm_manual_login.completed",
                result=AuthResult(
                    success=True,
                    session_state="readable",
                    message="PTA 登录已确认。",
                    resume_action="refresh_problem_sets",
                ),
            ),
        )
        self.assertFalse(next_state.onboarding.active)
        self.assertEqual(next_state.center_view, "sets")
        self.assertIsInstance(commands[0], RefreshProblemSetsCommand)
        self.assertEqual(next_state.ui.health_snapshot.pta.state, "ready")

    def test_auth_open_failure_shows_notice(self) -> None:
        state = AppState()
        state.onboarding.active = True
        state.onboarding.step = "pta_login"
        next_state, commands = reduce(
            state,
            action(
                "auth.open_manual_login.completed",
                result=AuthResult(
                    success=False,
                    session_state="unreadable",
                    message="打开登录浏览器失败。",
                    error_kind="browser_launch_failed",
                ),
            ),
        )
        self.assertEqual(next_state.modal_state, "notice")
        self.assertIn("浏览器", next_state.ui.notice_content)
        self.assertFalse(commands)

    def test_problem_set_refresh_failure_shows_notice(self) -> None:
        state = AppState()
        next_state, commands = reduce(state, action("problem_sets.refresh.failed", error="network down"))
        self.assertEqual(next_state.modal_state, "notice")
        self.assertIn("network down", next_state.ui.notice_content)
        self.assertFalse(commands)

    def test_api_config_save_completed_updates_preferences_and_prompts_login(self) -> None:
        state = AppState()
        state.onboarding.active = True
        state.onboarding.step = "api_config"
        result = ConfigurationResult(
            configured=True,
            message="API 配置已保存。",
            preferences=UserPreferences(solver_profile="balanced", queue_concurrency=3),
        )
        next_state, commands = reduce(state, action("config.save_api_config.completed", result=result))
        self.assertEqual(next_state.preferences.solver_profile, "balanced")
        self.assertEqual(next_state.onboarding.step, "pta_login")
        self.assertEqual(next_state.modal_state, "notice")
        self.assertFalse(commands)

    def test_attempts_loaded_selects_latest_version(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.current_task = make_task()
        attempt_snapshot = type("AttemptListSnapshot", (), {"attempts": []})()
        next_state, _ = reduce(
            state,
            action(
                "attempts.loaded",
                attempts=[
                    AttemptRecord.new("task-1", "item-1", 1, "conservative", "prompt 1", "code 1"),
                    AttemptRecord.new("task-1", "item-1", 2, "conservative", "prompt 2", "code 2"),
                ],
                attempt_list_snapshot=attempt_snapshot,
            ),
        )
        self.assertEqual(next_state.center_index("attempts"), 1)
        self.assertIs(next_state.data.attempt_list_snapshot, attempt_snapshot)

    def test_problem_set_refresh_completed_writes_cards(self) -> None:
        state = AppState()
        cards = [type("ProblemSetCardModel", (), {"problem_set_id": "set-1", "display_title": "Card One", "selected": False})()]
        next_state, _ = reduce(
            state,
            action(
                "problem_sets.refresh.completed",
                problem_sets=[],
                problem_set_cards=cards,
                return_view="sets",
                current_problem_set_id="",
                message="题集已刷新。",
            ),
        )
        self.assertIs(next_state.data.problem_set_cards, cards)

    def test_problem_set_load_completed_writes_problem_cards(self) -> None:
        state = AppState()
        cards = [type("ProblemCardModel", (), {"problem_id": "p-1", "display_title": "Alpha Card", "selected": False})()]
        next_state, _ = reduce(
            state,
            action(
                "problem_set.load.completed",
                set_id="set-1",
                problems=[ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a")],
                problem_cards=cards,
                open_after=True,
            ),
        )
        self.assertIs(next_state.data.problem_cards_by_set["set-1"], cards)

    def test_queue_event_writes_snapshot(self) -> None:
        state = AppState()
        task = make_task()
        queue_snapshot = type("QueueSnapshot", (), {"title": "Event Snapshot"})()
        next_state, _ = reduce(
            state,
            action("queue.event", task=task, queue_snapshot=queue_snapshot, message="已暂停。"),
        )
        self.assertIs(next_state.queue.snapshot, queue_snapshot)

    def test_bootstrap_requested_enters_booting_state(self) -> None:
        state = AppState()
        next_state, commands = reduce(state, action("bootstrap.requested"))
        self.assertEqual(next_state.startup_phase, "booting")
        self.assertEqual(next_state.ui.health_snapshot.runtime.state, "booting")
        self.assertTrue(commands)

    def test_selection_clear_leaves_review_and_returns_to_sets(self) -> None:
        state = AppState()
        state.center_view = "review_selection"
        state.selected_sets.add("set-1")
        next_state, _ = reduce(state, action("selection.clear"))
        self.assertEqual(next_state.center_view, "sets")


if __name__ == "__main__":
    unittest.main()
