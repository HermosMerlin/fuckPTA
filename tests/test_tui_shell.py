from __future__ import annotations

import importlib.util
import unittest
from unittest.mock import patch
from typing import TYPE_CHECKING, Any, cast

from app.actions import Action, action
from app.state import HealthState
from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from domain.presentation import ApiHealth, BrowserHealth, CurrentRunState, HealthSnapshot, ProblemSetCardModel, PtaHealth, QueueItemView, QueueSnapshot, QueueSummary, RuntimeHealth
from pta_models import ManualLoginOutcome
from rich.text import Text
from tui.view_models import StyledPrompt

TEXTUAL_AVAILABLE = importlib.util.find_spec("textual") is not None
if TEXTUAL_AVAILABLE or TYPE_CHECKING:
    from textual.css.query import NoMatches
    from tui import AppShell
else:
    AppShell = object


class FakeStore:
    def __init__(
        self,
        problem_sets: list[ProblemSetSummary] | None = None,
        task: TaskRun | None = None,
        attempts_by_item: dict[str, list[AttemptRecord]] | None = None,
    ) -> None:
        self.problem_sets = problem_sets or []
        self.task = task
        self.attempts_by_item = attempts_by_item or {}
        self.problem_set_cache_cleared = False
        self.load_attempts_calls: list[tuple[str, str | None]] = []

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
        items = self.attempts_by_item.setdefault(attempt.item_id, [])
        items.append(attempt)
        return attempt

    def load_attempts(self, task_id: str, item_id: str | None = None):
        self.load_attempts_calls.append((task_id, item_id))
        if item_id is None:
            return []
        return list(self.attempts_by_item.get(item_id, []))

    def load_attempt(self, task_id: str, attempt_id: str):
        for attempts in self.attempts_by_item.values():
            for attempt in attempts:
                if attempt.attempt_id == attempt_id:
                    return attempt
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
        return self.get_runtime_config()

    def get_runtime_config(self):
        return type(
            "Runtime",
            (),
            {
                "api_key_configured": bool(self.api_key),
                "api_key_masked": "***demo" if self.api_key else "",
                "base_url": "https://api.example.com",
                "model": "demo-model",
                "session_status": "readable",
                "secrets_status": "readable",
            },
        )()

    def load_api_key(self) -> str:
        return self.api_key


class FakePtaService:
    def __init__(self) -> None:
        pass

    def close(self) -> None:
        return None

    def probe_session(self):
        return ("readable", "PTA 会话已就绪。")

    def probe_authenticated_session(self):
        return ("ready", "PTA 登录状态有效。")

    def probe_browser(self):
        return ("hidden", "hidden browser")

    def open_manual_login(self):
        return ManualLoginOutcome(success=True, state="logging_in", message="浏览器已打开。")

    def confirm_manual_login(self):
        return ManualLoginOutcome(success=True, state="ready", message="PTA 登录已确认。")

    def fetch_problem_sets(self):
        return []

    def fetch_problems(self, set_id: str):
        return []

    def workflow_client(self):
        return object()


class FakeSolverService:
    def probe(self):
        return ("ready", "求解器已就绪")


class InlineRunner:
    def __init__(self) -> None:
        self.submissions: list[dict[str, object]] = []

    def submit(self, group, work, post_result, *, concurrency: int = 1) -> None:
        self.submissions.append({"group": group, "concurrency": concurrency})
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


def make_problem_set_card(set_id: str, title: str, *, selected: bool = False) -> ProblemSetCardModel:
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
        selected=selected,
    )


def make_task() -> TaskRun:
    problems = [
        ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a", problem_set_id="set-1"),
        ProblemSummary(problem_id="p-2", label="B", title="Beta", url="https://example.com/b", problem_set_id="set-1"),
        ProblemSummary(problem_id="p-3", label="C", title="Gamma", url="https://example.com/c", problem_set_id="set-2"),
    ]
    items = [TaskItem.new(problem) for problem in problems]
    items[0].status = "accepted"
    items[1].status = "review_ready"
    items[1].attempt_count = 1
    items[2].status = "wrong_answer"
    items[2].current_stage_label = "Generating"
    items[2].next_action_label = "resume"
    items[2].attempt_count = 2
    return TaskRun.new(mode="single", title="Demo", items=items, preferences=UserPreferences())


def make_attempt(version: int, item_id: str = "item-3") -> AttemptRecord:
    attempt = AttemptRecord.new(
        task_id="task-1",
        item_id=item_id,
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


def make_queue_snapshot(*, current_index: int = 2, lifecycle: str = "paused") -> QueueSnapshot:
    items = [
        QueueItemView(
            item_id=f"item-{index + 1}",
            problem_id=f"p-{index + 1}",
            label=chr(ord("A") + index),
            title=f"Problem {index + 1}",
            status="accepted" if index == 0 else ("review_ready" if index == 1 else "running"),
            status_badge="Accepted" if index == 0 else ("Ready" if index == 1 else "Running"),
            stage="done" if index == 0 else ("review_ready" if index == 1 else "generating"),
            stage_label="Done" if index == 0 else ("Ready" if index == 1 else "Generating"),
            next_action_label="" if index == 0 else ("submit_current" if index == 1 else "resume"),
            attempt_count=index + 1,
            blocking_issue_kind="",
            is_current=index == current_index,
            accepted=index == 0,
        )
        for index in range(3)
    ]
    current_item = items[current_index]
    return QueueSnapshot(
        task_id="task-1",
        lifecycle=lifecycle,
        title="Demo Queue",
        summary=QueueSummary(total=3, accepted=1, failed=1, skipped=0, pending=1, running=0),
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
        available_actions=["submit_current", "view_attempts"],
        last_message="queue message",
    )


if TEXTUAL_AVAILABLE:
    @unittest.skipUnless(TEXTUAL_AVAILABLE, "textual is not installed")
    class AppShellTests(unittest.IsolatedAsyncioTestCase):
        class TestShell(AppShell):
            def on_mount(self) -> None:
                self.auto_bootstrap = False
                self.title = "Test"
                self._rebuild_all()

        def build_app(self, store: FakeStore) -> Any:
            config_service = FakeConfigService()
            pta_service = FakePtaService()
            solver_service = FakeSolverService()
            with (
                patch("tui.shell.LocalStore", return_value=store),
                patch("tui.shell.ConfigService", return_value=config_service),
                patch("tui.shell.PtaService", return_value=pta_service),
                patch("tui.shell.SolverService", return_value=solver_service),
            ):
                app: Any = self.TestShell()
            app.runner = InlineRunner()
            app.test_config_service = config_service
            app.test_pta_service = pta_service
            return app

        async def test_startup_defaults_to_home(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")

        async def test_startup_ignores_stored_queue_progress(self) -> None:
            task = make_task()
            task.status = "paused"
            task.current_index = 1
            app = self.build_app(FakeStore(task=task))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                self.assertIsNone(app.state.queue.current_task)
                self.assertEqual(app.state.queue_state, "idle")
                self.assertEqual(app.state.data.recent_tasks, [])

        async def test_home_renders_problem_set_cards(self) -> None:
            app = self.build_app(FakeStore(problem_sets=[make_problem_set("set-1", "One")]))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.data.problem_set_cards = [
                    make_problem_set_card("set-1", "One"),
                    make_problem_set_card("set-2", "Two"),
                ]
                app._rebuild_all()
                self.assertEqual(app.center_rows[0].row_id, "set-1")
                self.assertEqual(app.center_rows[1].row_id, "set-2")
                self.assertEqual([row.row_id for row in app.right_rows], ["right-pta-status", "right-api-status", "right-pref-spacer-1", "right-pref-spacer-2", "right-pref-skip-accepted", "right-pref-auto-retry"])

        async def test_home_enter_toggles_full_problem_set_selection(self) -> None:
            app = self.build_app(FakeStore(problem_sets=[make_problem_set("set-1", "One")]))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.data.problem_set_cards = [make_problem_set_card("set-1", "One")]
                app._rebuild_all()

                app.action_confirm()
                await pilot.pause()
                self.assertIn("set-1", app.state.selected_sets)

                app.action_confirm()
                await pilot.pause()
                self.assertNotIn("set-1", app.state.selected_sets)

        async def test_home_right_arrow_focuses_sidebar_without_toggling_selection(self) -> None:
            app = self.build_app(FakeStore(problem_sets=[make_problem_set("set-1", "One")]))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.data.problem_set_cards = [make_problem_set_card("set-1", "One")]
                app._rebuild_all()

                await pilot.press("right")
                await pilot.pause()

                self.assertEqual(app.state.focus_region, "right")
                self.assertNotIn("set-1", app.state.selected_sets)
                self.assertEqual(app.center_rows[0].row_id, "set-1")
                self.assertEqual(app.right_rows[0].row_id, "right-pta-status")

        async def test_left_arrow_from_right_sidebar_returns_to_center_without_back(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.focus_region = "right"
                app._rebuild_all()

                await pilot.press("left")
                await pilot.pause()

                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.state.focus_region, "center")

        async def test_right_sidebar_enter_opens_pta_and_api_modals_over_home(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.focus_region = "right"
                app.right_highlight = 0
                app._rebuild_all()

                await pilot.press("enter")
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.state.modal_state, "pta_login")

                app.dispatcher.dispatch(action("modal.cancel"))
                await pilot.pause()
                app.state.center_view = "home"
                app.state.focus_region = "right"
                app.right_highlight = 1
                app._rebuild_all()
                await pilot.press("enter")
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.state.modal_state, "api_config")
                self.assertFalse(app.query_one("#modal-panel").has_class("hidden"))
                self.assertEqual(app.modal_panel.input_ids, ("api-key-input",))
                with self.assertRaises(NoMatches):
                    app.query_one("#solver-profile-input")
                with self.assertRaises(NoMatches):
                    app.query_one("#queue-concurrency-input")

        async def test_pta_modal_primary_action_follows_login_state(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot(api_state="ready", pta_state="missing")
                app.dispatcher.dispatch(action("navigation.open_pta_login"))
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.state.modal_state, "pta_login")

                await pilot.press("enter")
                await pilot.pause()
                self.assertIn("浏览器已打开", app.state.message)
                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.state.modal_state, "notice")

                app.dispatcher.dispatch(action("modal.close"))
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot(api_state="ready", pta_state="logging_in")
                app.dispatcher.dispatch(action("navigation.open_pta_login"))
                await pilot.pause()
                self.assertEqual(app.state.ui.modal_payload["confirm_action"], "auth.confirm_manual_login.requested")

                await pilot.press("enter")
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")
                self.assertNotEqual(app.state.center_view, "pta_login")

        async def test_api_modal_save_keeps_home_behind_it(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("navigation.open_api_config"))
                await pilot.pause()

                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.state.modal_state, "api_config")
                self.assertEqual(getattr(getattr(app.screen, "focused", None), "id", None), "api-key-input")
                app.query_one("#api-key-input").value = "sk-demo"
                app.action_confirm()
                await pilot.pause()

                self.assertEqual(app.test_config_service.api_key, "sk-demo")
                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.state.modal_state, "notice")

        async def test_right_sidebar_enter_toggles_preferences_silently(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.focus_region = "right"
                app.right_highlight = 4
                app._rebuild_all()

                await pilot.press("enter")
                await pilot.pause()
                self.assertFalse(app.state.preferences.skip_accepted)
                self.assertFalse(app.test_config_service.preferences.skip_accepted)
                self.assertIsNone(app.state.modal_state)
                self.assertEqual(app.state.focus_region, "right")

                app.right_highlight = 5
                app._rebuild_all()
                await pilot.press("enter")
                await pilot.pause()
                self.assertEqual(app.state.preferences.retry_profile, "off")
                self.assertEqual(app.test_config_service.preferences.retry_profile, "off")
                self.assertIsNone(app.state.modal_state)

                await pilot.press("enter")
                await pilot.pause()
                self.assertEqual(app.state.preferences.retry_profile, "retry_3")

        async def test_right_sidebar_movement_skips_disabled_preference_spacers(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.focus_region = "right"
                app.right_highlight = 1
                app._rebuild_all()

                app.action_move_down()
                await pilot.pause()

                self.assertEqual(app.right_rows[2].row_id, "right-pref-spacer-1")
                self.assertTrue(app.right_rows[2].disabled)
                self.assertEqual(app.right_rows[3].row_id, "right-pref-spacer-2")
                self.assertTrue(app.right_rows[3].disabled)
                self.assertEqual(app.right_highlight, 4)
                self.assertEqual(app.right_rows[4].row_id, "right-pref-skip-accepted")

        async def test_home_space_starts_run_when_selection_exists(self) -> None:
            app = self.build_app(FakeStore(problem_sets=[make_problem_set("set-1", "One")]))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
                app.state.data.problem_set_cards = [make_problem_set_card("set-1", "One", selected=True)]
                app.state.selected_sets.add("set-1")
                app._rebuild_all()

                with patch.object(app.queue_usecase, "prepare_run") as prepare_run:
                    prepare_run.return_value = type(
                        "Prepared",
                        (),
                        {
                            "task": make_task(),
                            "set_count": 1,
                            "problem_count": 1,
                        },
                    )()
                    app.action_run_or_resume()
                    await pilot.pause()
                self.assertEqual(app.state.center_view, "queue")
                self.assertEqual(app.state.queue_state, "ready")
                self.assertFalse(app.state.queue.worker_active)

        async def test_queue_space_starts_prepared_queue_after_selection(self) -> None:
            app = self.build_app(FakeStore(problem_sets=[make_problem_set("set-1", "One")]))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
                app.state.data.problem_set_cards = [make_problem_set_card("set-1", "One", selected=True)]
                app.state.selected_sets.add("set-1")
                app._rebuild_all()

                with patch.object(app.queue_usecase, "prepare_run") as prepare_run:
                    task = make_task()
                    prepare_run.return_value = type(
                        "Prepared",
                        (),
                        {
                            "task": task,
                            "set_count": 1,
                            "problem_count": 1,
                        },
                    )()
                    await pilot.press("space")
                    await pilot.pause()

                self.assertEqual(app.state.center_view, "queue")
                self.assertEqual(app.state.queue_state, "ready")
                self.assertFalse(app.state.queue.worker_active)

                with patch.object(app.queue_usecase, "run_queue") as run_queue:
                    run_queue.return_value = type(
                        "Plan",
                        (),
                        {
                            "event": type(
                                "Event",
                                (),
                                {"task": task, "message": "started from queue space", "item": task.items[0], "attempt": None},
                            )(),
                            "concurrency": 1,
                        },
                    )()
                    await pilot.press("space")
                    await pilot.pause()

                run_queue.assert_called_once()
                self.assertEqual(app.state.message, "started from queue space")

        async def test_home_space_opens_queue_when_no_selection_but_queue_exists(self) -> None:
            task = make_task()
            task.status = "paused"
            app = self.build_app(FakeStore(task=task))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.lifecycle = "paused"
                app._rebuild_all()

                app.action_run_or_resume()
                await pilot.pause()
                self.assertEqual(app.state.center_view, "queue")

        async def test_p_is_not_bound_to_settings_page(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                self.assertNotIn("p", [binding.key for binding in app.BINDINGS])
                await pilot.press("p")
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")
                self.assertFalse(hasattr(app, "action_open_preferences"))
                self.assertTrue(app.query_one("#modal-panel").has_class("hidden"))

        async def test_s_is_not_bound_to_submit_current(self) -> None:
            task = make_task()
            task.current_index = 1
            task.items[1].last_attempt_id = "attempt-ready"
            app = self.build_app(FakeStore(task=task))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.snapshot = make_queue_snapshot(current_index=1, lifecycle="paused")
                app.state.center_view = "queue"
                app._rebuild_all()

                self.assertNotIn("s", [binding.key for binding in app.BINDINGS])
                self.assertFalse(hasattr(app, "action_submit_current"))
                with patch.object(app.queue_usecase, "submit_current") as submit_current:
                    await pilot.press("s")
                    await pilot.pause()

                submit_current.assert_not_called()

        async def test_preferences_open_opens_api_modal(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("preferences.open"))
                await pilot.pause()
                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.state.modal_state, "api_config")
                self.assertFalse(app.query_one("#modal-panel").has_class("hidden"))
                self.assertEqual(app.modal_panel.input_ids, ("api-key-input",))

        async def test_login_refresh_and_visual_followup_contract(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.center_view = "pta_login"
                app.state.focus_region = "right"
                app.state.ui.health_snapshot = make_health_snapshot(api_state="ready", pta_state="missing")
                app.dispatcher.dispatch(
                    action(
                        "problem_sets.refresh.completed",
                        problem_sets=[],
                        problem_set_cards=[make_problem_set_card("set-1", "Active / PTA / Noisy Set / Noisy Set / Problem Sets", selected=True)],
                        return_view="home",
                        message="题集已刷新。",
                    )
                )
                await pilot.pause()

                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.state.focus_region, "center")
                self.assertNotIn("login-confirm", [row.row_id for row in app.center_rows])

                app.state.center_view = "home"
                app.state.focus_region = "center"
                app._rebuild_all()
                await pilot.pause()

                prompt = app.center_rows[0].prompt
                self.assertNotIn("\n", prompt)
                self.assertLessEqual(len(prompt), 86)
                self.assertTrue(prompt.startswith("[x]"))
                self.assertIn("未交", prompt)
                self.assertRegex(prompt, r"余\d+天")
                self.assertNotIn("D:", prompt)
                self.assertNotIn("P:", prompt)
                self.assertNotIn("2题", prompt)
                self.assertNotIn("2 题", prompt)
                self.assertNotIn("☑", prompt)
                self.assertNotIn("☐", prompt)
                self.assertEqual(len(app.right_rows), 6)
                self.assertTrue(app.right_rows[0].prompt.startswith("╭─ PTA"))
                self.assertTrue(app.right_rows[1].prompt.startswith("╭─ API"))
                self.assertTrue(app.right_rows[2].disabled)
                self.assertTrue(app.right_rows[3].disabled)
                self.assertFalse(app.right_rows[4].prompt.startswith("\n"))
                self.assertIn("跳过已通过", app.right_rows[4].prompt)

        async def test_confirmed_tui_visual_contract_for_problem_rows_and_right_cards(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot(api_state="missing", pta_state="missing")
                noisy_card = make_problem_set_card(
                    "set-1",
                    "2025秋《C语言基础》：综合复习题集  关闭时间:2026-12-31 已开放 成都大学 Tina",
                )
                noisy_card.problem_count_label = "3 problems"
                noisy_card.problem_count = 3
                noisy_card.deadline = "2099-01-02T09:00:00"
                noisy_card.deadline_sort_key = "2099-01-02T09:00:00"
                app.state.data.problem_set_cards = [noisy_card]
                app._rebuild_all()

                prompt = app.center_rows[0].prompt
                self.assertEqual(app.center_rows[0].row_id, "set-1")
                self.assertIn("2025秋《C语言基础》:综合复习题集", prompt)
                for tail in ("关闭时间", "已开放", "成都大学", "Tina"):
                    self.assertNotIn(tail, prompt)
                self.assertNotIn("3题", prompt)
                self.assertNotIn("3 题", prompt)
                self.assertRegex(prompt, r"余\d+天")
                self.assertLess(prompt.index("2025秋"), prompt.index("未交"))

                self.assertEqual(
                    [row.row_id for row in app.right_rows],
                    ["right-pta-status", "right-api-status", "right-pref-spacer-1", "right-pref-spacer-2", "right-pref-skip-accepted", "right-pref-auto-retry"],
                )
                self.assertIsInstance(app.right_rows[0].prompt, StyledPrompt)
                self.assertIsInstance(app.right_rows[1].prompt, StyledPrompt)
                self.assertEqual(str(app.right_rows[0].prompt).count("\n"), 2)
                self.assertEqual(str(app.right_rows[1].prompt).count("\n"), 2)
                self.assertIn("去登录", app.right_rows[0].prompt)
                self.assertIn("去配置", app.right_rows[1].prompt)
                self.assertNotIn("Enter", app.right_rows[0].prompt)
                self.assertNotIn("Enter", app.right_rows[1].prompt)

                app.state.focus_region = "right"
                app._rebuild_all()
                self.assertIn("Enter 设置", app.right_rows[0].prompt)
                self.assertIn("Enter 设置", app.right_rows[1].prompt)

        async def test_queue_page_highlight_prefers_current_problem_set_group(self) -> None:
            task = make_task()
            task.current_index = 2
            task.items[2].last_attempt_id = "attempt-final"
            attempts = [make_attempt(2, item_id=task.items[2].item_id)]
            attempts[0].attempt_id = "attempt-final"
            store = FakeStore(task=task, attempts_by_item={task.items[2].item_id: attempts})
            app = self.build_app(store)
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.snapshot = make_queue_snapshot(current_index=2, lifecycle="paused")
                app.state.center_view = "queue"
                app._on_state_changed(app.state, None)
                self.assertEqual(app.state.center_index("queue"), 2)
                self.assertEqual(app.query_one("#center-list").highlighted, 2)
                detail_body = str(app.query_one("#detail-body").content)
                self.assertIn("C Gamma", detail_body)
                self.assertNotIn("return 2", detail_body)

        async def test_queue_preview_cache_skips_reloading_current_attempt(self) -> None:
            task = make_task()
            task.current_index = 2
            task.items[2].last_attempt_id = "attempt-final"
            attempts = [make_attempt(2, item_id=task.items[2].item_id)]
            attempts[0].attempt_id = "attempt-final"
            store = FakeStore(task=task, attempts_by_item={task.items[2].item_id: attempts})
            app = self.build_app(store)
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.snapshot = make_queue_snapshot(current_index=2, lifecycle="paused")
                app.state.center_view = "queue"

                app._on_state_changed(app.state, None)
                app._on_state_changed(app.state, None)

                self.assertEqual(store.load_attempts_calls, [(task.task_id, task.items[2].item_id)])
                self.assertEqual(app.state.data.current_attempt_preview_item_id, task.items[2].item_id)
                self.assertEqual(app.state.data.current_attempt_preview_attempt_id, "attempt-final")

        async def test_queue_preview_skips_attempt_load_for_unstarted_item(self) -> None:
            task = make_task()
            task.current_index = 0
            task.items[0].attempt_count = 0
            task.items[0].last_attempt_id = ""
            store = FakeStore(task=task)
            app = self.build_app(store)
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.snapshot = make_queue_snapshot(current_index=0, lifecycle="ready")
                app.state.center_view = "queue"

                app._on_state_changed(app.state, None)

                self.assertEqual(store.load_attempts_calls, [])
                self.assertEqual(app.state.data.current_attempt_preview_item_id, task.items[0].item_id)

        async def test_queue_tick_refreshes_live_worker_progress(self) -> None:
            task = make_task()
            task.current_index = 2
            task.items[2].status = "running"
            task.items[2].attempt_count = 2
            app = self.build_app(FakeStore(task=task))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.snapshot = make_queue_snapshot()
                app.state.queue.worker_active = True
                app.state.queue.lifecycle = "running"
                app.state.center_view = "queue"
                app._rebuild_all()
                self.assertIn("运行中", app.center_rows[2].prompt)
                running_prompt = app.center_rows[2].prompt
                assert isinstance(running_prompt, StyledPrompt)
                self.assertTrue(any("#a8bed3" in str(span.style) for span in cast(Text, running_prompt.visual).spans))

                task.items[2].status = "accepted"
                task.items[2].attempt_count = 3
                app._tick_status_animation()
                await pilot.pause()

                self.assertIn("通过", app.center_rows[2].prompt)
                self.assertIn("尝试 3", app.center_rows[2].prompt)
                accepted_prompt = app.center_rows[2].prompt
                assert isinstance(accepted_prompt, StyledPrompt)
                self.assertTrue(any("#a9cdb2" in str(span.style) for span in cast(Text, accepted_prompt.visual).spans))
                self.assertIn("进度：", str(app.query_one("#right-status-body").content))

        async def test_queue_tick_does_not_rebuild_idle_queue(self) -> None:
            task = make_task()
            task.current_index = 2
            task.items[2].status = "running"
            task.items[2].attempt_count = 2
            app = self.build_app(FakeStore(task=task))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.worker_active = False
                app.state.queue.lifecycle = "paused"
                app.state.center_view = "queue"
                app._rebuild_all()
                self.assertIn("运行中", app.center_rows[2].prompt)

                task.items[2].status = "accepted"
                task.items[2].attempt_count = 3
                app._tick_status_animation()
                await pilot.pause()

                self.assertIn("运行中", app.center_rows[2].prompt)
                self.assertIn("尝试 2", app.center_rows[2].prompt)
                self.assertIn("进度：", str(app.query_one("#right-status-body").content))

        async def test_queue_space_submits_review_ready_item(self) -> None:
            task = make_task()
            task.current_index = 1
            task.items[1].last_attempt_id = "attempt-ready"
            store = FakeStore(task=task)
            app = self.build_app(store)
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.snapshot = make_queue_snapshot(current_index=1, lifecycle="paused")
                app.state.center_view = "queue"
                app._rebuild_all()

                with patch.object(app.queue_usecase, "submit_current") as submit_current:
                    submit_current.return_value = type(
                        "Event",
                        (),
                        {"task": task, "message": "submitted", "item": task.items[1], "attempt": None},
                    )()
                    await pilot.press("space")
                    await pilot.pause()

                submit_current.assert_called_once_with(task)

        async def test_queue_space_starts_queue_when_no_review_ready_item(self) -> None:
            task = make_task()
            task.current_index = 2
            app = self.build_app(FakeStore(task=task))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.snapshot = make_queue_snapshot(current_index=2, lifecycle="paused")
                app.state.center_view = "queue"
                app._rebuild_all()

                with patch.object(app.queue_usecase, "run_queue") as run_queue:
                    run_queue.return_value = type(
                        "Plan",
                        (),
                        {
                            "event": type(
                                "Event",
                                (),
                                {"task": task, "message": "continued", "item": task.items[2], "attempt": None},
                            )(),
                            "concurrency": 1,
                        },
                    )()
                    await pilot.press("space")
                    await pilot.pause()

                run_queue.assert_called_once()

        async def test_queue_selection_keeps_detail_and_space_on_same_item(self) -> None:
            task = make_task()
            task.current_index = 1
            task.items[1].last_attempt_id = "attempt-ready"
            app = self.build_app(FakeStore(task=task))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.snapshot = make_queue_snapshot(current_index=1, lifecycle="paused")
                app.state.center_view = "queue"
                app._on_state_changed(app.state, None)

                app.action_move_down()
                await pilot.pause()
                self.assertEqual(task.current_index, 2)
                self.assertIn("C Gamma", str(app.query_one("#detail-body").content))
                self.assertNotIn("B Problem 2", str(app.query_one("#detail-body").content))

                with patch.object(app.queue_usecase, "run_queue") as run_queue:
                    run_queue.return_value = type(
                        "Plan",
                        (),
                        {
                            "event": type(
                                "Event",
                                (),
                                {"task": task, "message": "continued", "item": task.items[2], "attempt": None},
                            )(),
                            "concurrency": 1,
                        },
                    )()
                    await pilot.press("space")
                    await pilot.pause()

                run_queue.assert_called_once()

        async def test_queue_enter_does_not_open_attempts_page(self) -> None:
            task = make_task()
            app = self.build_app(FakeStore(task=task))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.queue.current_task = task
                app.state.queue.snapshot = make_queue_snapshot()
                app.state.center_view = "queue"
                app._rebuild_all()

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.state.center_view, "queue")

        async def test_api_config_modal_starts_with_input_focus_and_can_save(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("onboarding.open_api_config"))
                await pilot.pause()

                api_input = app.query_one("#api-key-input")
                self.assertEqual(app.state.focus_region, "modal")
                self.assertEqual(app.state.center_view, "home")
                self.assertEqual(app.state.modal_state, "api_config")
                self.assertEqual(getattr(getattr(app.screen, "focused", None), "id", None), "api-key-input")
                self.assertEqual(app.modal_panel.input_ids, ("api-key-input",))
                self.assertTrue(getattr(api_input, "password", False))
                self.assertEqual(api_input.placeholder, "粘贴 DeepSeek API Key")
                with self.assertRaises(NoMatches):
                    app.query_one("#solver-profile-input")
                with self.assertRaises(NoMatches):
                    app.query_one("#queue-concurrency-input")

                api_input.value = "sk-test"
                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.test_config_service.api_key, "sk-test")
                self.assertEqual(app.state.modal_state, "notice")
                self.assertEqual(app.state.onboarding.api_key_input, "")
                self.assertEqual(api_input.value, "")

        async def test_api_config_modal_clears_secret_input_on_cancel(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("navigation.open_api_config"))
                await pilot.pause()

                api_input = app.query_one("#api-key-input")
                self.assertTrue(getattr(api_input, "password", False))
                api_input.value = "sk-cancel"
                await pilot.pause()
                self.assertEqual(app.state.onboarding.api_key_input, "sk-cancel")

                app.action_escape_back()
                await pilot.pause()

                self.assertIsNone(app.state.modal_state)
                self.assertTrue(app.query_one("#modal-panel").has_class("hidden"))
                self.assertEqual(app.state.onboarding.api_key_input, "")
                self.assertEqual(api_input.value, "")

        async def test_api_config_failed_save_clears_secret_input(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("navigation.open_api_config"))
                await pilot.pause()

                api_input = app.query_one("#api-key-input")
                api_input.value = "sk-failed"
                with patch.object(app.solver_service, "probe", return_value=("failed", "bad key")):
                    app.action_confirm()
                    await pilot.pause()

                self.assertEqual(app.test_config_service.api_key, "sk-failed")
                self.assertEqual(app.state.modal_state, "notice")
                self.assertEqual(app.state.onboarding.api_key_input, "")
                self.assertEqual(api_input.value, "")

        async def test_startup_shows_loading_screen_before_sets_ready_stable_text(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.startup_phase = "booting"
                app.state.health = HealthState(pta_session_state="checking", api_state="checking", model_name="demo")
                app._rebuild_all()
                self.assertEqual(app.center_rows[0].row_id, "startup-0")
                self.assertIn("正在启动", app.center_rows[0].prompt)

                await pilot.press("right")
                await pilot.pause()

                self.assertEqual(app.state.focus_region, "right")
                self.assertIn("↑↓ 切换右侧控制", str(app.query_one("#hint-bar").content))

        async def test_tick_refreshes_startup_loading_animation_rows(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.startup_phase = "booting"
                app.state.health = HealthState(pta_session_state="checking", api_state="checking", model_name="demo")
                app.state.status_animation_index = 0
                app._rebuild_all()
                before = app.center_rows[0].prompt

                app._tick_status_animation()
                await pilot.pause()

                self.assertEqual(app.center_rows[0].row_id, "startup-0")
                self.assertNotEqual(before, app.center_rows[0].prompt)
                self.assertTrue(str(before).startswith("| "))
                self.assertTrue(str(app.center_rows[0].prompt).startswith("/ "))

        async def test_queue_right_rows_show_keyboard_actions(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.center_view = "queue"
                app._rebuild_all()
                self.assertEqual(
                    [row.row_id for row in app.right_rows],
                    [
                        "queue-status",
                        "queue-current",
                        "queue-stage",
                        "queue-progress",
                    ],
                )
                self.assertEqual(app.state.focus_region, "center")

        async def test_home_space_shows_queue_preparation_loading_immediately(self) -> None:
            app = self.build_app(FakeStore(problem_sets=[make_problem_set("set-1", "One")]))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
                app.state.data.problem_set_cards = [make_problem_set_card("set-1", "One", selected=True)]
                app.state.selected_sets.add("set-1")
                app._rebuild_all()

                captured: list[Action] = []
                original_dispatch = app.dispatcher.dispatch
                def defer_queue_command(command: object) -> None:
                    app.deferred_command = command

                app.dispatcher.command_handler = defer_queue_command
                with patch.object(app.dispatcher, "dispatch") as dispatch:
                    dispatch.side_effect = lambda next_action: captured.append(next_action) or original_dispatch(next_action)
                    await pilot.press("space")
                    await pilot.pause()

                self.assertEqual(captured[0].type, "run.requested")
                self.assertEqual(app.state.queue_state, "preparing")
                self.assertEqual(app.center_rows[0].row_id, "queue-preparing-0")
                self.assertIn("正在准备执行队列", app.center_rows[0].prompt)
                self.assertEqual(app.right_rows[0].row_id, "queue-status")
                self.assertTrue(all(row.disabled for row in app.right_rows))
else:
    class AppShellTests(unittest.TestCase):
        @unittest.skip("textual is not installed")
        def test_textual_not_installed(self) -> None:
            self.fail("skip placeholder")


if __name__ == "__main__":
    unittest.main()
