from __future__ import annotations

import importlib.util
import unittest
from unittest.mock import patch

from app.actions import action
from app.state import HealthState
from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from domain.presentation import (
    ApiHealth,
    AttemptListSnapshot,
    AttemptView,
    BrowserHealth,
    CurrentRunState,
    HealthSnapshot,
    ProblemSetCardModel,
    PtaHealth,
    QueueItemView,
    QueueSnapshot,
    QueueSummary,
    RuntimeHealth,
)
from tui.presenters.right_panel_presenter import present_detail_body

TEXTUAL_AVAILABLE = importlib.util.find_spec("textual") is not None
if TEXTUAL_AVAILABLE:
    from tui import AppShell


class FakeStore:
    def __init__(self, problem_sets: list[ProblemSetSummary] | None = None, task: TaskRun | None = None) -> None:
        self.problem_sets = problem_sets or []
        self.task = task
        self.problem_set_cache_cleared = False

    def load_preferences(self) -> UserPreferences:
        return UserPreferences()

    def load_problem_set_cache(self) -> list[ProblemSetSummary]:
        return list(self.problem_sets)

    def latest_unfinished_task(self) -> TaskRun | None:
        return self.task

    def latest_task(self) -> TaskRun | None:
        return self.task

    def list_tasks(self, limit: int = 20) -> list[TaskRun]:
        return [self.task] if self.task else []

    def save_preferences(self, preferences: UserPreferences) -> UserPreferences:
        return preferences

    def save_problem_set_cache(self, items: list[ProblemSetSummary]) -> None:
        self.problem_sets = list(items)

    def clear_problem_set_cache(self) -> None:
        self.problem_sets = []
        self.problem_set_cache_cleared = True

    def save_task(self, task: TaskRun) -> TaskRun:
        self.task = task
        return task

    def save_attempt(self, attempt):
        return attempt

    def load_attempts(self, task_id: str, item_id: str | None = None):
        return []

    def load_attempt(self, task_id: str, attempt_id: str):
        return None

    def log(self, level: str, message: str) -> None:
        return None

    def recent_logs(self, limit: int = 20) -> list[str]:
        return []


class FakeConfigService:
    def __init__(self) -> None:
        self.preferences = UserPreferences()
        self.api_key = ""

    def load_user_preferences(self) -> UserPreferences:
        return self.preferences

    def save_user_preferences(self, preferences: UserPreferences) -> UserPreferences:
        self.preferences = preferences.normalized()
        return self.preferences

    def save_api_key(self, api_key: str):
        self.api_key = api_key.strip()
        return type("Runtime", (), {"api_key_configured": bool(self.api_key)})()

    def get_runtime_config(self):
        return type("Runtime", (), {"api_key_configured": bool(self.api_key)})()

    def load_api_key(self) -> str:
        return self.api_key


class InlineRunner:
    def submit(self, group, work, post_result, *, concurrency: int = 1) -> None:
        result = work()
        if result is None:
            return
        if isinstance(result, (list, tuple)):
            for item in result:
                post_result(item)
            return
        post_result(result)


def make_problem_set(set_id: str, name: str) -> ProblemSetSummary:
    return ProblemSetSummary(
        problem_set_id=set_id,
        name=name,
        url=f"https://example.com/{set_id}",
        source="cache",
        course_name="C1",
        teacher_name="T1",
        deadline="2026-06-01",
        problem_count=2,
        status="active",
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
        problem_count_label="2 problems",
        course_name="C1",
        teacher_name="T1",
        deadline="2026-06-01T09:00:00",
        problem_count=2,
        status="active",
        url=f"https://example.com/{set_id}",
    )


def make_task() -> TaskRun:
    problems = [
        ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a"),
        ProblemSummary(problem_id="p-2", label="B", title="Beta", url="https://example.com/b"),
    ]
    items = [TaskItem.new(problem) for problem in problems]
    return TaskRun.new(mode="single", title="Demo", items=items, preferences=UserPreferences())


def make_attempt(version: int) -> AttemptRecord:
    attempt = AttemptRecord.new(
        task_id="task-1",
        item_id="item-1",
        version=version,
        solver_mode="conservative",
        prompt=f"prompt {version}",
        code=f"int main(){{return {version};}}",
    )
    attempt.submission_result = SubmissionResult(
        kind="wrong_answer",
        raw_text="Wrong Answer",
        summary="Wrong Answer",
        accepted=False,
    )
    return attempt


def make_health_snapshot(api_state: str = "ready", pta_state: str = "ready") -> HealthSnapshot:
    return HealthSnapshot(
        api=ApiHealth(state=api_state, label=f"API {api_state.title()}", detail="api detail", model="demo-model"),
        pta=PtaHealth(state=pta_state, label=f"PTA {pta_state.title()}", detail="pta detail"),
        browser=BrowserHealth(state="hidden", label="Hidden Browser", detail="hidden"),
        runtime=RuntimeHealth(state="ready" if api_state == "ready" and pta_state == "ready" else "blocked", label="Runtime", detail="runtime detail"),
    )


def make_queue_snapshot(*, current_index: int = 0, lifecycle: str = "paused") -> QueueSnapshot:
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
        for index in range(2)
    ]
    current_item = items[max(0, min(current_index, len(items) - 1))]
    return QueueSnapshot(
        task_id="task-1",
        lifecycle=lifecycle,
        title="Demo Queue",
        summary=QueueSummary(total=2, accepted=0, failed=0, skipped=0, pending=1, running=1),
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


def make_attempt_snapshot(*, selected_index: int = 1) -> AttemptListSnapshot:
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
                code=f"int main(){{return {index + 1};}}",
                prompt=f"prompt {index + 1}",
                selected=index == selected_index,
            )
            for index in range(2)
        ],
    )


if TEXTUAL_AVAILABLE:
    @unittest.skipUnless(TEXTUAL_AVAILABLE, "textual is not installed")
    class AppShellTests(unittest.IsolatedAsyncioTestCase):
        class TestShell(AppShell):
            def on_mount(self) -> None:
                self.auto_bootstrap = False
                self.title = "Test"
                self._rebuild_all()

        def build_app(self, store: FakeStore) -> TestShell:
            config_service = FakeConfigService()
            with patch("tui.shell.LocalStore", return_value=store), patch("tui.shell.ConfigService", return_value=config_service):
                app = self.TestShell()
            app.runner = InlineRunner()
            app.test_config_service = config_service
            return app

        async def test_startup_defaults_to_home(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")

        async def test_blocked_bootstrap_keeps_home(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(
                    action(
                        "bootstrap.completed",
                        phase="blocked",
                        health_snapshot=make_health_snapshot(api_state="missing", pta_state="ready"),
                        health=HealthState(api_state="missing", pta_session_state="readable", model_name="demo"),
                        message="缺少 API Key。",
                        onboarding_active=True,
                        onboarding_step="api_config",
                    )
                )
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.center_rows[0].row_id, "home-open-api")

        async def test_home_main_action_can_open_api_page(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot(api_state="missing", pta_state="missing")
                app._rebuild_all()
                app.action_confirm()
                self.assertEqual(app.state.center_view, "api_config")

        async def test_home_main_action_can_open_login_page(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot(api_state="ready", pta_state="missing")
                app._rebuild_all()
                app.action_confirm()
                self.assertEqual(app.state.center_view, "pta_login")

        async def test_home_main_action_can_open_sets(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.data.problem_set_cards = [make_problem_set_card("set-1", "One")]
                app._rebuild_all()
                app.action_confirm()
                self.assertEqual(app.state.center_view, "sets")

        async def test_home_arrow_navigation_keeps_visible_highlight(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot(api_state="missing", pta_state="missing")
                app._rebuild_all()
                self.assertEqual(app.state.center_index("home"), 0)
                self.assertEqual(app.query_one("#center-list").highlighted, 0)
                app.action_move_down()
                self.assertEqual(app.state.center_index("home"), 1)
                self.assertEqual(app.query_one("#center-list").highlighted, 1)
                app.action_move_up()
                self.assertEqual(app.state.center_index("home"), 0)
                self.assertEqual(app.query_one("#center-list").highlighted, 0)

        async def test_home_enter_can_open_queue_when_resumable(self) -> None:
            task = make_task()
            task.status = "paused"
            app = self.build_app(FakeStore(task=task))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.lifecycle = "paused"
                app._rebuild_all()
                app.action_confirm()
                self.assertEqual(app.state.center_view, "queue")

        async def test_home_run_or_resume_prefers_snapshot_queue_over_completed_task(self) -> None:
            task = make_task()
            task.status = "completed"
            task.current_index = 0
            app = self.build_app(FakeStore(task=task))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.lifecycle = "completed"
                app.state.queue.snapshot = make_queue_snapshot(current_index=1, lifecycle="paused")
                app._rebuild_all()
                app.action_run_or_resume()
                await pilot.pause()
                self.assertEqual(app.state.center_view, "queue")
                self.assertEqual(app.state.center_index("queue"), 1)
                self.assertEqual(app.query_one("#center-list").highlighted, 1)

        async def test_work_pages_escape_back_to_home(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("navigation.open_sets"))
                await pilot.pause()
                self.assertEqual(app.state.center_view, "sets")
                app.action_escape_back()
                self.assertEqual(app.state.center_view, "home")

        async def test_run_requested_prepares_queue(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.selected_sets.add("set-1")
                app.state.data.problem_cache["set-1"] = [ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a")]
                app._rebuild_all()
                app.dispatcher.dispatch(action("run.requested"))
                self.assertIn(app.state.center_view, {"queue", "home"})
                self.assertTrue(app.state.queue.current_task is not None or app.state.queue_state in {"preparing", "running"})

        async def test_selection_prepare_queue_and_open_attempts(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                task = make_task()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.center_view = "queue"
                app.state.set_center_index("queue", 0)
                app._rebuild_all()
                app.dispatcher.dispatch(action("attempts.open", item_index=app.state.center_index("queue")))
                app.dispatcher.dispatch(
                    action(
                        "attempts.loaded",
                        attempts=[make_attempt(1), make_attempt(2)],
                        attempt_list_snapshot=AttemptListSnapshot(
                            task_id="task-1",
                            item_id="item-1",
                            problem_label="A",
                            problem_title="Alpha",
                            attempts=[
                                AttemptView(
                                    attempt_id="attempt-2",
                                    version=2,
                                    solver_mode="focused",
                                    created_at="2026-05-20T12:00:00",
                                    verdict="Wrong Answer",
                                    verdict_badge="wrong_answer",
                                    judge_feedback="Wrong Answer",
                                    edit_summary="",
                                    manually_edited=False,
                                    code="int main(){return 2;}",
                                    prompt="prompt",
                                    selected=True,
                                )
                            ],
                        ),
                        message="已加载尝试记录。",
                    )
                )
                self.assertEqual(app.state.center_view, "attempts")
                self.assertIn("当前页：尝试记录", present_detail_body(app.state))

        async def test_queue_page_highlight_prefers_snapshot_current_item(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                task = make_task()
                task.current_index = 0
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.snapshot = make_queue_snapshot(current_index=1, lifecycle="paused")
                app.state.center_view = "queue"
                app._on_state_changed(app.state, None)
                self.assertEqual(app.state.center_index("queue"), 1)
                self.assertEqual(app.query_one("#center-list").highlighted, 1)

        async def test_attempts_page_highlight_prefers_snapshot_selection(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.center_view = "attempts"
                app.state.data.attempts_for_current_item = [make_attempt(1), make_attempt(2)]
                app.state.data.attempt_list_snapshot = make_attempt_snapshot(selected_index=0)
                app._on_state_changed(app.state, None)
                self.assertEqual(app.state.center_index("attempts"), 0)
                self.assertEqual(app.query_one("#center-list").highlighted, 0)

        async def test_login_confirm_success_refreshes_problem_sets_to_home(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
                app.state.ui.health_snapshot = make_health_snapshot()
                app.dispatcher.dispatch(
                    action(
                        "auth.confirm_manual_login.completed",
                        result=type(
                            "Result",
                            (),
                            {
                                "success": True,
                                "session_state": "readable",
                                "message": "PTA 登录已确认。",
                                "resume_action": "refresh_problem_sets",
                                "error_kind": "",
                            },
                        )(),
                    )
                )
                await pilot.pause()
                self.assertEqual(app.state.center_view, "pta_login")
                self.assertEqual(app.state.modal_state, "notice")

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")

        async def test_form_pages_expose_input_order(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("preferences.open"))
                await pilot.pause()
                self.assertEqual(app._modal_input_ids(), ["solver-profile-input", "queue-concurrency-input"])
                app.dispatcher.dispatch(action("onboarding.open_api_config"))
                await pilot.pause()
                self.assertEqual(app._modal_input_ids(), ["api-key-input", "solver-profile-input", "queue-concurrency-input"])

        async def test_api_config_starts_with_list_focus_and_arrow_navigation(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("onboarding.open_api_config"))
                await pilot.pause()

                self.assertEqual(app.state.focus_region, "center")
                self.assertEqual(app.query_one("#center-list").highlighted, 0)
                self.assertIsNone(getattr(getattr(app.screen, "focused", None), "id", None))

                app.action_move_down()
                self.assertEqual(app.query_one("#center-list").highlighted, 1)
                self.assertIsNone(getattr(getattr(app.screen, "focused", None), "id", None))

                app.action_move_down()
                self.assertEqual(app.query_one("#center-list").highlighted, 2)
                self.assertIsNone(getattr(getattr(app.screen, "focused", None), "id", None))

        async def test_preferences_starts_with_list_focus_and_arrow_navigation(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("preferences.open"))
                await pilot.pause()

                self.assertEqual(app.state.focus_region, "center")
                self.assertEqual(app.query_one("#center-list").highlighted, 0)
                self.assertIsNone(getattr(getattr(app.screen, "focused", None), "id", None))

                app.action_move_down()
                self.assertEqual(app.query_one("#center-list").highlighted, 1)
                self.assertIsNone(getattr(getattr(app.screen, "focused", None), "id", None))

                app.action_move_down()
                self.assertEqual(app.query_one("#center-list").highlighted, 2)
                self.assertIsNone(getattr(getattr(app.screen, "focused", None), "id", None))

        async def test_api_config_enter_advances_inputs_and_saves(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("onboarding.open_api_config"))
                await pilot.pause()

                self.assertEqual(app.state.focus_region, "center")
                self.assertIsNone(getattr(getattr(app.screen, "focused", None), "id", None))
                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.state.focus_region, "modal")
                self.assertEqual(getattr(getattr(app.screen, "focused", None), "id", None), "api-key-input")

                app.query_one("#api-key-input").value = "sk-test"
                app.action_confirm()
                await pilot.pause()
                self.assertEqual(getattr(getattr(app.screen, "focused", None), "id", None), "solver-profile-input")

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(getattr(getattr(app.screen, "focused", None), "id", None), "queue-concurrency-input")

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.test_config_service.api_key, "sk-test")
                self.assertEqual(app.state.center_view, "api_config")
                self.assertEqual(app.state.modal_state, "notice")

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.state.center_view, "api_config")
                self.assertEqual(app.state.focus_region, "center")
                self.assertIsNone(getattr(getattr(app.screen, "focused", None), "id", None))

        async def test_api_config_escape_prompts_confirm_then_returns_home(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("onboarding.open_api_config"))
                await pilot.pause()

                app.action_escape_back()
                await pilot.pause()
                self.assertEqual(app.state.modal_state, "api_config")

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")

        async def test_login_escape_prompts_confirm_then_returns_home(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("auth.login_prompt.open"))
                await pilot.pause()

                app.action_escape_back()
                await pilot.pause()
                self.assertEqual(app.state.modal_state, "pta_login_confirm")

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")

        async def test_escape_from_form_returns_to_list_focus(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("preferences.open"))
                await pilot.pause()

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.state.focus_region, "modal")
                self.assertEqual(getattr(getattr(app.screen, "focused", None), "id", None), "solver-profile-input")

                app.action_escape_back()
                await pilot.pause()
                self.assertEqual(app.state.focus_region, "center")
                self.assertNotEqual(getattr(getattr(app.screen, "focused", None), "id", None), "solver-profile-input")

        async def test_leaving_form_page_clears_stale_input_focus(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("preferences.open"))
                await pilot.pause()

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(getattr(getattr(app.screen, "focused", None), "id", None), "solver-profile-input")

                app.dispatcher.dispatch(action("navigation.open_home"))
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.state.focus_region, "center")
                self.assertNotEqual(getattr(getattr(app.screen, "focused", None), "id", None), "solver-profile-input")

        async def test_preferences_save_notice_returns_to_same_page_with_list_focus(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("preferences.open"))
                await pilot.pause()

                app.action_move_down()
                app.action_move_down()
                self.assertEqual(app.query_one("#center-list").highlighted, 2)
                self.assertIsNone(getattr(getattr(app.screen, "focused", None), "id", None))

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.state.center_view, "preferences")
                self.assertEqual(app.state.modal_state, "notice")

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.state.center_view, "preferences")
                self.assertEqual(app.state.focus_region, "center")
                self.assertEqual(app.query_one("#center-list").highlighted, 2)
                self.assertIsNone(getattr(getattr(app.screen, "focused", None), "id", None))

        async def test_startup_shows_loading_screen_before_sets_ready(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.startup_phase = "booting"
                app.state.health = HealthState(pta_session_state="checking", api_state="checking", model_name="demo")
                app._rebuild_all()
                self.assertEqual(app.center_rows[0].row_id, "startup-0")
                self.assertIn("正在启动", app.center_rows[0].prompt)

        async def test_right_rows_stay_empty(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.center_view = "attempts"
                app.state.data.attempts_for_current_item = [make_attempt(1), make_attempt(2)]
                app._rebuild_all()
                self.assertEqual(app.right_rows, [])
                self.assertEqual(app.state.focus_region, "center")
else:
    class AppShellTests(unittest.TestCase):
        @unittest.skip("textual is not installed")
        def test_textual_not_installed(self) -> None:
            self.fail("skip placeholder")


if __name__ == "__main__":
    unittest.main()
