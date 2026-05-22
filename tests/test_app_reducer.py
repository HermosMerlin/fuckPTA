from __future__ import annotations

import unittest

from app.actions import action
from app.commands import RefreshProblemSetsCommand, PrepareRunCommand, SaveApiConfigCommand, SavePreferencesCommand, StartQueueRunCommand
from app.reducer import reduce
from app.state import AppState, HealthState
from app_models import AttemptRecord, ProblemSummary, TaskItem, TaskRun, UserPreferences
from domain.presentation import ApiHealth, BrowserHealth, CurrentRunState, HealthSnapshot, ProblemSetCardModel, PtaHealth, QueueItemView, QueueSnapshot, QueueSummary, RuntimeHealth
from usecases.auth import AuthResult
from usecases.configuration import ConfigurationResult


def make_task(item_count: int = 1) -> TaskRun:
    problems = [
        ProblemSummary(
            problem_id=f"p-{index + 1}",
            label=chr(ord("A") + index),
            title=f"Problem {index + 1}",
            url=f"https://example.com/{index + 1}",
        )
        for index in range(item_count)
    ]
    return TaskRun.new("single", "Demo", [TaskItem.new(problem) for problem in problems], UserPreferences())


def make_health_snapshot(api_state: str = "ready", pta_state: str = "ready") -> HealthSnapshot:
    return HealthSnapshot(
        api=ApiHealth(state=api_state, label=f"API {api_state.title()}", detail="api detail", model="demo-model"),
        pta=PtaHealth(state=pta_state, label=f"PTA {pta_state.title()}", detail="pta detail"),
        browser=BrowserHealth(state="hidden", label="Hidden Browser", detail="hidden"),
        runtime=RuntimeHealth(state="ready" if api_state == "ready" and pta_state == "ready" else "blocked", label="Runtime", detail="runtime detail"),
    )


def make_queue_snapshot(item_count: int = 1, current_index: int = 0, lifecycle: str = "paused") -> QueueSnapshot:
    current_index = max(0, min(current_index, max(0, item_count - 1)))
    items = [
        QueueItemView(
            item_id=f"item-{index + 1}",
            problem_id=f"p-{index + 1}",
            label=chr(ord("A") + index),
            title=f"Problem {index + 1}",
            status="running" if index == current_index else "queued",
            status_badge="Running" if index == current_index else "Queued",
            stage="generating" if index == current_index else "queued",
            stage_label="Generating" if index == current_index else "Queued",
            next_action_label="resume",
            attempt_count=index + 1,
            blocking_issue_kind="",
            is_current=index == current_index,
            accepted=False,
        )
        for index in range(item_count)
    ]
    current_item = items[current_index]
    return QueueSnapshot(
        task_id="task-1",
        lifecycle=lifecycle,
        title="Queue Snapshot",
        summary=QueueSummary(total=item_count, accepted=0, failed=0, skipped=0, pending=max(0, item_count - 1), running=1 if item_count else 0),
        current=CurrentRunState(
            item_id=current_item.item_id,
            problem_label=current_item.label,
            problem_title=current_item.title,
            stage=current_item.stage,
            stage_label=current_item.stage_label,
            status=current_item.status,
            next_action_label=current_item.next_action_label,
            attempt_count=current_item.attempt_count,
        ),
        items=items,
        available_actions=["view_attempts"],
        last_message="queue message",
    )


def make_problem_set_card(set_id: str, title: str) -> ProblemSetCardModel:
    return ProblemSetCardModel(
        problem_set_id=set_id,
        raw_name=title,
        display_title=title,
        display_subtitle="Course / Teacher",
        display_deadline="Due 2026-06-01 09:00",
        deadline_state="upcoming",
        deadline_sort_key="2026-06-01T09:00:00",
        display_status="Active",
        status_badge="active",
        problem_count_label="1 problems",
        course_name="Course",
        teacher_name="Teacher",
        deadline="2026-06-01T09:00:00",
        problem_count=1,
        status="active",
        url=f"https://example.com/{set_id}",
    )


class ReducerTests(unittest.TestCase):
    def test_default_state_starts_on_home(self) -> None:
        self.assertEqual(AppState().center_view, "home")

    def test_bootstrap_completed_lands_on_home(self) -> None:
        next_state, commands = reduce(
            AppState(),
            action(
                "bootstrap.completed",
                phase="blocked",
                health_snapshot=make_health_snapshot(api_state="missing", pta_state="ready"),
                health=HealthState(api_state="missing", pta_session_state="readable", model_name="demo"),
                message="缺少 API Key。",
                onboarding_active=True,
                onboarding_step="api_config",
            ),
        )
        self.assertEqual(next_state.center_view, "home")
        self.assertTrue(next_state.onboarding.active)
        self.assertFalse(commands)

    def test_api_and_pta_open_as_modals(self) -> None:
        api_state, commands = reduce(AppState(), action("navigation.open_api_config"))
        self.assertEqual(api_state.center_view, "home")
        self.assertEqual(api_state.modal_state, "api_config")
        self.assertEqual(api_state.focus_region, "modal")
        self.assertIn("DeepSeek", str(api_state.ui.modal_payload["body"]))
        self.assertFalse(commands)

        pta_state, commands = reduce(AppState(), action("navigation.open_pta_login"))
        self.assertEqual(pta_state.center_view, "home")
        self.assertEqual(pta_state.modal_state, "pta_login")
        self.assertEqual(pta_state.ui.modal_payload["confirm_action"], "auth.open_manual_login.requested")
        self.assertIn("不要手动关闭浏览器", str(pta_state.ui.modal_payload["body"]))
        self.assertFalse(commands)

    def test_api_modal_clears_secret_draft_on_close_paths(self) -> None:
        for close_action in ("modal.confirm", "modal.cancel", "modal.close"):
            with self.subTest(close_action=close_action):
                state, _ = reduce(AppState(), action("navigation.open_api_config"))
                state.onboarding.api_key_input = "sk-draft"
                next_state, commands = reduce(state, action(close_action))
                self.assertIsNone(next_state.modal_state)
                self.assertEqual(next_state.onboarding.api_key_input, "")
                self.assertFalse(commands)

    def test_save_api_config_request_emits_command_and_clears_draft(self) -> None:
        state = AppState()
        state.onboarding.api_key_input = "sk-draft"
        next_state, commands = reduce(state, action("onboarding.save_api_config.requested"))
        self.assertEqual(next_state.onboarding.api_key_input, "")
        self.assertIsInstance(commands[0], SaveApiConfigCommand)
        save_command = commands[0]
        assert isinstance(save_command, SaveApiConfigCommand)
        self.assertEqual(save_command.api_key, "sk-draft")

    def test_preferences_toggle_emit_silent_saves(self) -> None:
        state = AppState()
        state.preferences = UserPreferences(skip_accepted=True, retry_profile="retry_3")

        next_state, commands = reduce(state, action("preferences.skip_accepted.toggle_requested"))
        self.assertFalse(next_state.preferences.skip_accepted)
        self.assertIsInstance(commands[0], SavePreferencesCommand)
        save_command = commands[0]
        assert isinstance(save_command, SavePreferencesCommand)
        self.assertTrue(save_command.silent)

        next_state, commands = reduce(next_state, action("preferences.retry_profile.toggle_requested"))
        self.assertEqual(next_state.preferences.retry_profile, "off")
        save_command = commands[0]
        assert isinstance(save_command, SavePreferencesCommand)
        self.assertTrue(save_command.silent)

    def test_run_requested_requires_selection_and_ready_services(self) -> None:
        state = AppState()
        next_state, commands = reduce(state, action("run.requested"))
        self.assertEqual(next_state.message, "请先选择题目。")
        self.assertFalse(commands)

        state.selected_sets.add("set-1")
        state.health = HealthState(pta_session_state="readable", api_state="missing", model_name="demo")
        next_state, commands = reduce(state, action("run.requested"))
        self.assertEqual(next_state.modal_state, "api_config")
        self.assertFalse(commands)

    def test_run_requested_routes_directly_to_prepare_when_ready(self) -> None:
        state = AppState()
        state.selected_sets.add("set-1")
        state.ui.health_snapshot = make_health_snapshot()
        state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
        next_state, commands = reduce(state, action("run.requested"))
        self.assertEqual(next_state.queue_state, "preparing")
        self.assertEqual(next_state.center_view, "home")
        self.assertIsInstance(commands[0], PrepareRunCommand)

    def test_prepared_queue_waits_for_space_then_starts(self) -> None:
        state = AppState()
        task = make_task()
        queue_snapshot = make_queue_snapshot()
        next_state, commands = reduce(state, action("run.prepared", task=task, queue_snapshot=queue_snapshot, message="Prepared queue."))
        self.assertEqual(next_state.center_view, "queue")
        self.assertEqual(next_state.queue_state, "ready")
        self.assertFalse(commands)

        next_state, commands = reduce(next_state, action("queue.start.requested"))
        self.assertEqual(next_state.queue_state, "running")
        self.assertIsInstance(commands[0], StartQueueRunCommand)

    def test_run_prepare_failed_shows_notice(self) -> None:
        state = AppState()
        state.queue_state = "preparing"
        next_state, commands = reduce(state, action("run.prepare.failed", reason="准备队列失败：no rows"))
        self.assertEqual(next_state.queue_state, "idle")
        self.assertEqual(next_state.modal_state, "notice")
        self.assertIn("no rows", next_state.ui.notice_content)
        self.assertFalse(commands)

    def test_auth_confirmation_success_refreshes_home(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot(api_state="ready", pta_state="missing")
        state.health.api_state = "readable"
        state.onboarding.pending_auth_action = "refresh_problem_sets"
        next_state, commands = reduce(
            state,
            action(
                "auth.confirm_manual_login.completed",
                result=AuthResult(success=True, session_state="readable", message="PTA 登录已确认。", resume_action="refresh_problem_sets"),
            ),
        )
        self.assertEqual(next_state.center_view, "home")
        self.assertIsInstance(commands[0], RefreshProblemSetsCommand)
        refresh_command = commands[0]
        assert isinstance(refresh_command, RefreshProblemSetsCommand)
        self.assertEqual(refresh_command.return_view, "home")

    def test_problem_set_refresh_returns_home_but_preserves_queue(self) -> None:
        cards = [make_problem_set_card("set-1", "Card One")]
        home_state, commands = reduce(
            AppState(),
            action("problem_sets.refresh.completed", problem_sets=[], problem_set_cards=cards, return_view="home", message="题集已刷新。"),
        )
        self.assertEqual(home_state.center_view, "home")
        self.assertIs(home_state.data.problem_set_cards, cards)
        self.assertFalse(commands)

        queue_state = AppState()
        queue_state.center_view = "queue"
        queue_state.queue.current_task = make_task()
        queue_state.queue.snapshot = make_queue_snapshot()
        next_state, commands = reduce(
            queue_state,
            action("problem_sets.refresh.completed", problem_sets=[], problem_set_cards=cards, return_view="home", message="题集已刷新。"),
        )
        self.assertEqual(next_state.center_view, "queue")
        self.assertFalse(commands)

    def test_queue_event_writes_snapshot_and_clears_attempt_buffers(self) -> None:
        state = AppState()
        state.data.attempts_for_current_item = [AttemptRecord.new("task-1", "item-1", 1, "conservative", "prompt", "code")]
        task = make_task(item_count=2)
        task.current_index = 0
        queue_snapshot = make_queue_snapshot(item_count=2, current_index=1)

        next_state, _ = reduce(state, action("queue.event", task=task, queue_snapshot=queue_snapshot, message="paused"))

        self.assertIs(next_state.queue.snapshot, queue_snapshot)
        self.assertEqual(next_state.center_index("queue"), 1)
        self.assertEqual(next_state.data.attempts_for_current_item, [])

    def test_selection_is_full_problem_sets_only(self) -> None:
        state = AppState()
        next_state, _ = reduce(state, action("selection.toggle_set", set_id="set-1"))
        self.assertEqual(next_state.selection_snapshot(), ["set-1"])
        self.assertEqual(next_state.selection_count(), 1)

        next_state, _ = reduce(next_state, action("selection.clear"))
        self.assertEqual(next_state.selection_snapshot(), [])


if __name__ == "__main__":
    unittest.main()
