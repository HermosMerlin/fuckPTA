from __future__ import annotations

import unittest

from app.actions import action
from app.commands import LoadProblemSetCommand, PrepareAttemptsViewCommand, PrepareRunCommand, RefreshProblemSetsCommand, StartQueueRunCommand
from app.reducer import reduce
from app.state import AppState, HealthState
from app_models import AttemptRecord, ProblemSummary, TaskItem, TaskRun, UserPreferences
from domain.presentation import (
    ApiHealth,
    AttemptListSnapshot,
    AttemptView,
    BrowserHealth,
    CurrentRunState,
    HealthSnapshot,
    ProblemCardModel,
    ProblemSetCardModel,
    PtaHealth,
    QueueItemView,
    QueueSnapshot,
    QueueSummary,
    RuntimeHealth,
)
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
    return TaskRun.new(
        mode="single",
        title="Demo",
        items=[TaskItem.new(problem) for problem in problems],
        preferences=UserPreferences(),
    )


def make_health_snapshot(api_state: str = "ready", pta_state: str = "ready") -> HealthSnapshot:
    return HealthSnapshot(
        api=ApiHealth(state=api_state, label=f"API {api_state.title()}", detail="api detail", model="demo-model"),
        pta=PtaHealth(state=pta_state, label=f"PTA {pta_state.title()}", detail="pta detail"),
        browser=BrowserHealth(state="hidden", label="Hidden Browser", detail="hidden"),
        runtime=RuntimeHealth(state="ready" if api_state == "ready" and pta_state == "ready" else "blocked", label="Runtime", detail="runtime detail"),
    )


def make_queue_snapshot(
    title: str = "Queue Snapshot",
    *,
    item_count: int = 1,
    current_index: int = 0,
    lifecycle: str = "paused",
) -> QueueSnapshot:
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
        title=title,
        summary=QueueSummary(
            total=item_count,
            accepted=0,
            failed=0,
            skipped=0,
            pending=max(0, item_count - 1),
            running=1 if item_count else 0,
        ),
        current=CurrentRunState(
            item_id=current_item.item_id,
            problem_label=current_item.label,
            problem_title=current_item.title,
            stage="generating",
            stage_label="Generating",
            status="running",
            next_action_label="resume",
            attempt_count=current_item.attempt_count,
        ),
        items=items,
        available_actions=["view_attempts"],
        last_message="queue message",
    )


def make_attempt_snapshot(*, selected_index: int = 1, attempt_count: int = 2) -> AttemptListSnapshot:
    selected_index = max(0, min(selected_index, max(0, attempt_count - 1)))
    return AttemptListSnapshot(
        task_id="task-1",
        item_id="item-1",
        problem_label="A",
        problem_title="Alpha",
        attempts=[
            AttemptView(
                attempt_id=f"attempt-{index + 1}",
                version=index + 1,
                solver_mode="focused",
                created_at=f"2026-05-20T12:0{index}:00",
                verdict="Wrong Answer",
                verdict_badge="wrong_answer",
                judge_feedback="Wrong Answer",
                edit_summary="",
                manually_edited=False,
                code=f"code {index + 1}",
                prompt=f"prompt {index + 1}",
                selected=index == selected_index,
            )
            for index in range(attempt_count)
        ],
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


def make_problem_card(problem_id: str, title: str) -> ProblemCardModel:
    return ProblemCardModel(
        problem_id=problem_id,
        label="A",
        raw_title=title,
        display_title=title,
        display_status="Accepted",
        status_badge="accepted",
        accepted=True,
        url=f"https://example.com/{problem_id}",
        row_index=0,
    )


class ReducerTests(unittest.TestCase):
    def test_default_state_starts_on_home(self) -> None:
        state = AppState()
        self.assertEqual(state.center_view, "home")

    def test_bootstrap_blocked_stays_on_home(self) -> None:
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
        self.assertEqual(next_state.center_view, "home")
        self.assertTrue(next_state.onboarding.active)
        self.assertEqual(next_state.onboarding.step, "api_config")
        self.assertIs(next_state.ui.health_snapshot, snapshot)
        self.assertFalse(commands)

    def test_bootstrap_ready_lands_on_home(self) -> None:
        state = AppState()
        next_state, _ = reduce(
            state,
            action(
                "bootstrap.completed",
                phase="ready",
                health_snapshot=make_health_snapshot(),
                health=HealthState(api_state="readable", pta_session_state="readable", model_name="demo"),
                message="环境已就绪。",
                onboarding_active=False,
                onboarding_step="done",
            ),
        )
        self.assertEqual(next_state.center_view, "home")

    def test_open_login_prompt_opens_page(self) -> None:
        state = AppState()
        next_state, _ = reduce(state, action("auth.login_prompt.open"))
        self.assertEqual(next_state.center_view, "pta_login")
        self.assertIsNone(next_state.modal_state)

    def test_preferences_open_uses_saved_values(self) -> None:
        state = AppState()
        state.preferences = UserPreferences(solver_profile="balanced", queue_concurrency=4)
        next_state, commands = reduce(state, action("preferences.open"))
        self.assertEqual(next_state.center_view, "preferences")
        self.assertEqual(next_state.onboarding.solver_profile_input, "balanced")
        self.assertEqual(next_state.onboarding.queue_concurrency_input, "4")
        self.assertFalse(commands)

    def test_open_uncached_set_emits_load_command(self) -> None:
        state = AppState()
        next_state, commands = reduce(state, action("navigation.open_set", set_id="set-1", cached=False, open_after=True))
        self.assertEqual(next_state.center_view, "problems")
        self.assertEqual(next_state.loading_problem_set_id, "set-1")
        self.assertEqual(len(commands), 1)
        self.assertIsInstance(commands[0], LoadProblemSetCommand)

    def test_navigation_open_sets_and_queue(self) -> None:
        state = AppState()
        state.queue.current_task = make_task()
        next_state, _ = reduce(state, action("navigation.open_sets"))
        self.assertEqual(next_state.center_view, "sets")
        next_state, _ = reduce(next_state, action("navigation.open_queue"))
        self.assertEqual(next_state.center_view, "queue")

    def test_navigation_open_queue_allows_snapshot_only_state(self) -> None:
        state = AppState()
        state.queue.snapshot = make_queue_snapshot(item_count=2, current_index=1)
        next_state, _ = reduce(state, action("navigation.open_queue"))
        self.assertEqual(next_state.center_view, "queue")
        self.assertEqual(next_state.center_index("queue"), 1)

    def test_run_requested_with_missing_health_opens_api_config_page(self) -> None:
        state = AppState()
        state.selected_sets.add("set-1")
        state.health = HealthState(pta_session_state="readable", api_state="missing", model_name="demo")
        next_state, commands = reduce(state, action("run.requested"))
        self.assertEqual(next_state.center_view, "api_config")
        self.assertFalse(commands)

    def test_run_requested_routes_directly_to_prepare(self) -> None:
        state = AppState()
        state.selected_sets.add("set-1")
        state.ui.health_snapshot = make_health_snapshot()
        state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
        next_state, commands = reduce(state, action("run.requested"))
        self.assertEqual(next_state.queue_state, "preparing")
        self.assertIsInstance(commands[0], PrepareRunCommand)

    def test_run_confirmed_then_prepared_waits_for_queue_space(self) -> None:
        state = AppState()
        state.selected_sets.add("set-1")
        state.ui.health_snapshot = make_health_snapshot()
        state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
        state, commands = reduce(state, action("run.confirmed"))
        self.assertEqual(state.queue_state, "preparing")
        self.assertIsInstance(commands[0], PrepareRunCommand)

        task = make_task()
        queue_snapshot = make_queue_snapshot()
        next_state, commands = reduce(
            state,
            action("run.prepared", task=task, queue_snapshot=queue_snapshot, message="Prepared queue.", missing_cache={}),
        )
        self.assertEqual(next_state.center_view, "queue")
        self.assertEqual(next_state.queue_state, "ready")
        self.assertFalse(next_state.queue.worker_active)
        self.assertEqual(next_state.queue.current_task, task)
        self.assertIs(next_state.queue.snapshot, queue_snapshot)
        self.assertFalse(commands)

        next_state, commands = reduce(next_state, action("queue.start.requested"))
        self.assertEqual(next_state.queue_state, "running")
        self.assertTrue(next_state.queue.worker_active)
        self.assertIsInstance(commands[0], StartQueueRunCommand)

    def test_attempts_open_pushes_navigation_and_emits_command(self) -> None:
        state = AppState()
        state.queue.current_task = make_task(item_count=2)
        state.center_view = "queue"
        next_state, commands = reduce(state, action("attempts.open", item_index=0))
        self.assertEqual(next_state.center_view, "queue")
        self.assertEqual(len(next_state.navigation.stack), 0)
        self.assertEqual(next_state.queue.current_task.current_index, 0)
        self.assertIsInstance(commands[0], PrepareAttemptsViewCommand)

    def test_auth_confirmation_success_resumes_problem_set_refresh_to_home(self) -> None:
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
        self.assertTrue(next_state.onboarding.active)
        self.assertEqual(next_state.center_view, "pta_login")
        self.assertEqual(next_state.modal_state, "notice")
        self.assertFalse(commands)

        ack_state, ack_commands = reduce(next_state, action("modal.confirm"))
        self.assertFalse(ack_state.onboarding.active)
        self.assertEqual(ack_state.center_view, "home")
        self.assertIsInstance(ack_commands[0], RefreshProblemSetsCommand)
        self.assertEqual(ack_commands[0].return_view, "home")

    def test_auth_open_failure_shows_notice(self) -> None:
        state = AppState()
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

    def test_api_config_save_completed_moves_to_login_page(self) -> None:
        state = AppState()
        state.center_view = "api_config"
        state.onboarding.active = True
        state.onboarding.step = "api_config"
        state.ui.health_snapshot = make_health_snapshot(api_state="missing", pta_state="missing")
        result = ConfigurationResult(
            configured=True,
            message="API 配置已保存。",
            preferences=UserPreferences(solver_profile="balanced", queue_concurrency=3),
        )
        next_state, commands = reduce(state, action("config.save_api_config.completed", result=result))
        self.assertEqual(next_state.preferences.solver_profile, "balanced")
        self.assertEqual(next_state.center_view, "api_config")
        self.assertEqual(next_state.onboarding.step, "pta_login")
        self.assertEqual(next_state.modal_state, "notice")
        self.assertFalse(commands)

    def test_preferences_save_completed_stays_on_page_and_shows_notice(self) -> None:
        state = AppState()
        state.center_view = "preferences"
        result = ConfigurationResult(
            configured=True,
            message="偏好设置已保存。",
            preferences=UserPreferences(solver_profile="balanced", queue_concurrency=3),
        )
        next_state, commands = reduce(state, action("preferences.save.completed", result=result))
        self.assertEqual(next_state.preferences.solver_profile, "balanced")
        self.assertEqual(next_state.center_view, "preferences")
        self.assertEqual(next_state.modal_state, "notice")
        self.assertEqual(next_state.focus_region, "modal")
        self.assertIn("偏好设置已保存", next_state.ui.notice_content)
        self.assertFalse(commands)

    def test_navigation_back_from_api_config_prompts_confirm(self) -> None:
        state = AppState()
        state.center_view = "api_config"
        next_state, commands = reduce(state, action("navigation.back"))
        self.assertEqual(next_state.modal_state, "api_config")
        self.assertEqual(next_state.focus_region, "modal")
        self.assertEqual(next_state.ui.modal_payload["confirm_action"], "navigation.back.confirmed")
        self.assertFalse(commands)

    def test_navigation_back_from_pta_login_prompts_confirm(self) -> None:
        state = AppState()
        state.center_view = "pta_login"
        next_state, commands = reduce(state, action("navigation.back"))
        self.assertEqual(next_state.modal_state, "pta_login_confirm")
        self.assertEqual(next_state.focus_region, "modal")
        self.assertEqual(next_state.ui.modal_payload["confirm_action"], "navigation.back.confirmed")
        self.assertFalse(commands)

    def test_attempts_loaded_selects_latest_version(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.current_task = make_task()
        attempt_snapshot = make_attempt_snapshot()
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
        self.assertEqual(next_state.center_view, "queue")
        self.assertIs(next_state.data.attempt_list_snapshot, attempt_snapshot)

    def test_attempts_loaded_prefers_snapshot_selected_index(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.current_task = make_task()
        attempt_snapshot = make_attempt_snapshot(selected_index=0)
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
        self.assertEqual(next_state.center_view, "queue")
        self.assertIs(next_state.data.attempt_list_snapshot, attempt_snapshot)

    def test_attempts_open_from_compat_page_returns_to_queue_and_refreshes_data(self) -> None:
        state = AppState()
        state.queue.current_task = make_task(item_count=2)
        state.center_view = "attempts"

        next_state, commands = reduce(state, action("attempts.open", item_index=1))

        self.assertEqual(next_state.center_view, "queue")
        self.assertEqual(next_state.queue.current_task.current_index, 1)
        self.assertIsInstance(commands[0], PrepareAttemptsViewCommand)

    def test_problem_set_refresh_completed_returns_to_home(self) -> None:
        state = AppState()
        cards = [make_problem_set_card("set-1", "Card One")]
        next_state, _ = reduce(
            state,
            action(
                "problem_sets.refresh.completed",
                problem_sets=[],
                problem_set_cards=cards,
                return_view="home",
                current_problem_set_id="",
                message="题集已刷新。",
            ),
        )
        self.assertEqual(next_state.center_view, "home")
        self.assertIs(next_state.data.problem_set_cards, cards)

    def test_problem_set_refresh_completed_prefers_card_ids_for_current_selection(self) -> None:
        state = AppState()
        cards = [make_problem_set_card("set-1", "Card One")]
        next_state, _ = reduce(
            state,
            action(
                "problem_sets.refresh.completed",
                problem_sets=[],
                problem_set_cards=cards,
                return_view="problems",
                current_problem_set_id="missing",
                message="refreshed",
            ),
        )
        self.assertEqual(next_state.center_view, "problems")
        self.assertEqual(next_state.current_problem_set_id, "set-1")

    def test_problem_set_load_completed_writes_problem_cards(self) -> None:
        state = AppState()
        cards = [make_problem_card("p-1", "Alpha Card")]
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
        queue_snapshot = make_queue_snapshot("Event Snapshot")
        next_state, _ = reduce(state, action("queue.event", task=task, queue_snapshot=queue_snapshot, message="已暂停。"))
        self.assertIs(next_state.queue.snapshot, queue_snapshot)

    def test_queue_event_prefers_snapshot_current_index(self) -> None:
        state = AppState()
        task = make_task(item_count=2)
        task.current_index = 0
        queue_snapshot = make_queue_snapshot("Event Snapshot", item_count=2, current_index=1)
        next_state, _ = reduce(state, action("queue.event", task=task, queue_snapshot=queue_snapshot, message="paused"))
        self.assertEqual(next_state.center_index("queue"), 1)
        self.assertEqual(next_state.queue.current_task.current_index, 1)

    def test_bootstrap_requested_enters_booting_state(self) -> None:
        state = AppState()
        next_state, commands = reduce(state, action("bootstrap.requested"))
        self.assertEqual(next_state.startup_phase, "booting")
        self.assertEqual(next_state.ui.health_snapshot.runtime.state, "booting")
        self.assertTrue(commands)

    def test_selection_clear_stays_on_current_page(self) -> None:
        state = AppState()
        state.center_view = "problems"
        state.selected_sets.add("set-1")
        next_state, _ = reduce(state, action("selection.clear"))
        self.assertEqual(next_state.center_view, "problems")
        self.assertEqual(next_state.selection_count(), 0)

    def test_navigation_back_from_work_pages_returns_home(self) -> None:
        state = AppState()
        state.center_view = "problems"
        next_state, _ = reduce(state, action("navigation.back"))
        self.assertEqual(next_state.center_view, "home")

    def test_queue_event_clears_stale_attempt_buffers(self) -> None:
        state = AppState()
        state.data.attempts_for_current_item = [
            AttemptRecord.new("task-1", "item-1", 1, "conservative", "prompt", "code")
        ]
        state.data.attempt_list_snapshot = make_attempt_snapshot(selected_index=0, attempt_count=1)
        task = make_task()
        queue_snapshot = make_queue_snapshot("Event Snapshot")

        next_state, _ = reduce(state, action("queue.event", task=task, queue_snapshot=queue_snapshot, message="paused"))

        self.assertEqual(next_state.data.attempts_for_current_item, [])
        self.assertIsNone(next_state.data.attempt_list_snapshot)


if __name__ == "__main__":
    unittest.main()
