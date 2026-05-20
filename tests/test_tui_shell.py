from __future__ import annotations

import importlib.util
import unittest
from unittest.mock import patch

from app.actions import action
from app.state import HealthState
from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from domain.presentation import ApiHealth, BrowserHealth, HealthSnapshot, PtaHealth, RuntimeHealth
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
            with patch("tui.shell.LocalStore", return_value=store), patch(
                "tui.shell.ConfigService",
                return_value=config_service,
            ):
                app = self.TestShell()
            app.runner = InlineRunner()
            app.test_config_service = config_service
            return app

        async def test_blocked_bootstrap_renders_onboarding(self) -> None:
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
                self.assertEqual(app.state.center_view, "onboarding")
                self.assertEqual(app.center_rows[0].row_id, "onboarding-api")

        async def test_ready_main_view_routes_to_review_selection(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.selected_sets.add("set-1")
                app._rebuild_all()

                app.dispatcher.dispatch(action("run.requested"))
                self.assertEqual(app.state.center_view, "review_selection")

        async def test_startup_does_not_restore_problem_sets_from_cache(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                self.assertTrue(store.problem_set_cache_cleared)
                self.assertEqual(app.state.data.problem_sets, [])
                self.assertEqual(app.state.current_problem_set_id, "")

        async def test_selection_prepare_queue_and_open_attempts(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.selected_sets.add("set-1")
                app._command_prepare_run = lambda: action(
                    "run.prepared",
                    task=make_task(),
                    queue_snapshot=type("QueueSnapshot", (), {"title": "Snapshot Queue", "items": []})(),
                    message="已准备队列。",
                    missing_cache={},
                )
                app._command_start_queue = lambda: action(
                    "queue.event",
                    task=app.state.queue.current_task,
                    queue_snapshot=type("QueueSnapshot", (), {"title": "Snapshot Queue", "items": []})(),
                    message="队列已开始。",
                )
                app._command_prepare_attempts_view = lambda task_id, item_id: action(
                    "attempts.loaded",
                    attempts=[make_attempt(1), make_attempt(2)],
                    attempt_list_snapshot=type("AttemptListSnapshot", (), {"attempts": []})(),
                    message="已加载尝试记录。",
                )
                app._rebuild_all()

                app.dispatcher.dispatch(action("run.requested"))
                self.assertEqual(app.state.center_view, "review_selection")
                app.dispatcher.dispatch(action("run.confirmed"))
                app.dispatcher.dispatch(action("run.prepared", task=make_task(), queue_snapshot=type("QueueSnapshot", (), {"title": "Snapshot Queue", "items": []})(), message="已准备队列。", missing_cache={}))
                self.assertEqual(app.state.center_view, "queue")

                app.dispatcher.dispatch(action("attempts.open", item_index=app.state.center_index("queue")))
                app.dispatcher.dispatch(
                    action(
                        "attempts.loaded",
                        attempts=[make_attempt(1), make_attempt(2)],
                        attempt_list_snapshot=type("AttemptListSnapshot", (), {"attempts": []})(),
                        message="已加载尝试记录。",
                    )
                )
                self.assertEqual(app.state.center_view, "attempts")

                app.dispatcher.dispatch(action("attempts.detail_mode.set", mode="code"))
                self.assertEqual(app.state.ui.attempt_detail_mode, "code")
                self.assertIn("return 2", present_detail_body(app.state))

        async def test_onboarding_api_config_saves_preferences_and_advances(self) -> None:
            app = self.build_app(FakeStore())

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(
                    action(
                        "bootstrap.completed",
                        phase="blocked",
                        health_snapshot=make_health_snapshot(api_state="missing", pta_state="missing"),
                        health=HealthState(api_state="missing", pta_session_state="missing", model_name="demo"),
                        message="缺少 API Key。",
                        onboarding_active=True,
                        onboarding_step="api_config",
                    )
                )
                await pilot.pause()
                app.dispatcher.dispatch(action("onboarding.open_api_config"))
                await pilot.pause()
                app.query_one("#api-key-input").value = "sk-demo"
                app.query_one("#solver-profile-input").value = "balanced"
                app.query_one("#queue-concurrency-input").value = "3"
                app.dispatcher.dispatch(action("onboarding.api_key_input.changed", value="sk-demo"))
                app.dispatcher.dispatch(action("onboarding.solver_profile.changed", value="balanced"))
                app.dispatcher.dispatch(action("onboarding.queue_concurrency.changed", value="3"))
                app.dispatcher.dispatch(
                    action(
                        "config.save_api_config.completed",
                        result=type(
                            "Result",
                            (),
                            {
                                "configured": True,
                                "message": "API 配置已保存。",
                                "preferences": UserPreferences(solver_profile="balanced", queue_concurrency=3),
                            },
                        )(),
                    )
                )
                await pilot.pause()

                self.assertEqual(app.state.preferences.solver_profile, "balanced")
                self.assertEqual(app.state.preferences.queue_concurrency, 3)
                self.assertEqual(app.state.onboarding.step, "pta_login")
                self.assertEqual(app.state.modal_state, "notice")

        async def test_onboarding_login_confirm_refreshes_problem_sets(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)
            app._command_refresh_problem_sets = lambda return_view, return_set_id: action(
                "problem_sets.refresh.completed",
                problem_sets=[make_problem_set("set-1", "One")],
                return_view=return_view,
                current_problem_set_id=return_set_id,
                message="题集已刷新。",
            )

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(
                    action(
                        "bootstrap.completed",
                        phase="blocked",
                        health_snapshot=make_health_snapshot(api_state="ready", pta_state="missing"),
                        health=HealthState(api_state="readable", pta_session_state="missing", model_name="demo"),
                        message="需要 PTA 登录。",
                        onboarding_active=True,
                        onboarding_step="pta_login",
                    )
                )
                await pilot.pause()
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

                self.assertEqual(app.state.center_view, "sets")
                app.dispatcher.dispatch(
                    action(
                        "problem_sets.refresh.completed",
                        problem_sets=[make_problem_set("set-1", "One")],
                        return_view="sets",
                        current_problem_set_id="set-1",
                        message="题集已刷新。",
                    )
                )
                self.assertEqual(app.state.data.problem_sets[0].problem_set_id, "set-1")

        async def test_attempt_modes_can_switch_from_right_panel(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)
            app._command_prepare_run = lambda: action(
                "run.prepared",
                task=make_task(),
                queue_snapshot=type("QueueSnapshot", (), {"title": "Snapshot Queue", "items": []})(),
                message="已准备队列。",
                missing_cache={},
            )
            app._command_start_queue = lambda: action(
                "queue.event",
                task=app.state.queue.current_task,
                queue_snapshot=type("QueueSnapshot", (), {"title": "Snapshot Queue", "items": []})(),
                message="队列已开始。",
            )
            app._command_prepare_attempts_view = lambda task_id, item_id: action(
                "attempts.loaded",
                attempts=[make_attempt(1), make_attempt(2)],
                attempt_list_snapshot=type("AttemptListSnapshot", (), {"attempts": []})(),
                message="已加载尝试记录。",
            )

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.selected_sets.add("set-1")
                app._rebuild_all()

                app.dispatcher.dispatch(
                    action(
                        "run.prepared",
                        task=make_task(),
                        queue_snapshot=type("QueueSnapshot", (), {"title": "Snapshot Queue", "items": []})(),
                        message="已准备队列。",
                        missing_cache={},
                    )
                )
                app.dispatcher.dispatch(action("attempts.open", item_index=0))
                app.dispatcher.dispatch(
                    action(
                        "attempts.loaded",
                        attempts=[make_attempt(1), make_attempt(2)],
                        attempt_list_snapshot=type("AttemptListSnapshot", (), {"attempts": []})(),
                        message="已加载尝试记录。",
                    )
                )
                self.assertEqual(app.state.center_view, "attempts")

                app.action_move_right()
                app.action_move_down()
                app.action_confirm()
                self.assertEqual(app.state.ui.attempt_detail_mode, "code")
                self.assertIn("return 2", present_detail_body(app.state))

        async def test_load_failure_can_retry_with_refresh(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)
            calls = {"count": 0}

            def load_problem_set(set_id: str, open_after: bool):
                calls["count"] += 1
                if calls["count"] == 1:
                    return action("problem_set.load.failed", set_id=set_id, error="boom", open_after=open_after)
                return action(
                    "problem_set.load.completed",
                    set_id=set_id,
                    problems=[ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a")],
                    open_after=open_after,
                )

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.startup_phase = "ready"
                app.state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
                app.state.ui.health_snapshot = make_health_snapshot()
                app.dispatcher.dispatch(action("navigation.open_set", set_id="set-1", cached=False, open_after=True))
                app.dispatcher.dispatch(action("problem_set.load.failed", set_id="set-1", error="boom", open_after=True))
                self.assertIn("加载失败", app.center_rows[0].prompt)

                app.dispatcher.dispatch(action("navigation.open_set", set_id="set-1", cached=False, open_after=True))
                app.dispatcher.dispatch(
                    action(
                        "problem_set.load.completed",
                        set_id="set-1",
                        problems=[ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a")],
                        open_after=True,
                    )
                )
                self.assertEqual(app.center_rows[0].row_id, "p-1")

        async def test_footer_summary_and_step_title_update_with_selection(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.selected_sets.add("set-1")
                app.state.startup_phase = "ready"
                app.state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
                app.state.ui.health_snapshot = make_health_snapshot()
                app._rebuild_all()
                await pilot.pause()
                self.assertIn("步骤 1：选择题集", str(app.query_one("#step-title").render()))
                self.assertIn("已选题集：1", str(app.query_one("#selection-summary").render()))

        async def test_modal_input_order_is_driven_by_presenter(self) -> None:
            app = self.build_app(FakeStore())

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("preferences.open"))
                await pilot.pause()
                self.assertEqual(app._modal_input_ids(), ["solver-profile-input", "queue-concurrency-input"])

                app.dispatcher.dispatch(action("onboarding.open_api_config"))
                await pilot.pause()
                self.assertEqual(
                    app._modal_input_ids(),
                    ["api-key-input", "solver-profile-input", "queue-concurrency-input"],
                )

        def test_command_bootstrap_check_emits_health_snapshot(self) -> None:
            app = self.build_app(FakeStore())
            snapshot = make_health_snapshot(api_state="missing", pta_state="ready")
            app.bootstrap_usecase.evaluate = lambda *args, **kwargs: type(
                "BootstrapResult",
                (),
                {
                    "phase": "blocked",
                    "health_snapshot": snapshot,
                    "health": HealthState(api_state="missing", pta_session_state="readable", model_name="demo-model"),
                    "message": "缺少 API Key。",
                    "onboarding_active": True,
                    "onboarding_step": "api_config",
                    "should_refresh_sets": False,
                },
            )()

            actions = app._command_bootstrap_check()
            self.assertEqual(actions[0].type, "bootstrap.completed")
            self.assertIs(actions[0].payload["health_snapshot"], snapshot)

        def test_command_refresh_problem_sets_emits_cards(self) -> None:
            app = self.build_app(FakeStore())
            app.problem_set_usecase.refresh_problem_sets = lambda: [make_problem_set("set-1", "One")]
            cards = [type("ProblemSetCardModel", (), {"problem_set_id": "set-1", "display_title": "Card One"})()]
            app.problem_set_usecase.refresh_problem_set_cards = lambda selected_set_ids=None, problem_sets=None: cards

            result = app._command_refresh_problem_sets("sets", "")
            self.assertEqual(result.type, "problem_sets.refresh.completed")
            self.assertIs(result.payload["problem_set_cards"], cards)

        def test_command_load_problem_set_emits_problem_cards(self) -> None:
            app = self.build_app(FakeStore())
            problems = [ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a")]
            cards = [type("ProblemCardModel", (), {"problem_id": "p-1", "display_title": "Alpha Card"})()]
            app.problem_set_usecase.load_problem_set = lambda set_id: problems
            app.problem_set_usecase.load_problem_cards = lambda set_id, selected_problem_ids=None, problems=None: cards

            result = app._command_load_problem_set("set-1", True)
            self.assertEqual(result.type, "problem_set.load.completed")
            self.assertIs(result.payload["problem_cards"], cards)

        def test_command_prepare_run_emits_queue_snapshot(self) -> None:
            app = self.build_app(FakeStore())
            task = make_task()
            app.state.selected_sets.add("set-1")
            app.queue_usecase.prepare_run = lambda snapshot, **kwargs: type(
                "PreparedRun",
                (),
                {
                    "task": task,
                    "set_count": 1,
                    "problem_count": 2,
                    "missing_cache": {},
                },
            )()
            queue_snapshot = type("QueueSnapshot", (), {"title": "Prepared Snapshot"})()
            app.queue_usecase.get_queue_snapshot = lambda task, lifecycle=None, last_message="": queue_snapshot

            result = app._command_prepare_run()
            self.assertEqual(result.type, "run.prepared")
            self.assertIs(result.payload["queue_snapshot"], queue_snapshot)

        def test_command_start_queue_emits_queue_snapshot(self) -> None:
            app = self.build_app(FakeStore())
            task = make_task()
            app.state.queue.current_task = task
            queue_snapshot = type("QueueSnapshot", (), {"title": "Event Snapshot"})()
            app.queue_usecase.run_queue = lambda task, **kwargs: type(
                "Plan",
                (),
                {
                    "event": type("Event", (), {"task": task, "message": "队列已暂停。"})(),
                },
            )()
            app.queue_usecase.get_queue_snapshot = lambda task, lifecycle=None, last_message="": queue_snapshot

            result = app._command_start_queue()
            self.assertEqual(result.type, "queue.event")
            self.assertIs(result.payload["queue_snapshot"], queue_snapshot)

        def test_command_prepare_attempts_view_emits_attempt_snapshot(self) -> None:
            app = self.build_app(FakeStore())
            task = make_task()
            app.state.queue.current_task = task
            task.items[0].item_id = "item-1"
            attempts = [make_attempt(1)]
            attempt_snapshot = type("AttemptListSnapshot", (), {"attempts": []})()
            app.workflow.load_attempts_for_item = lambda task, item: attempts
            app.queue_usecase.get_current_attempts = lambda task: attempt_snapshot

            result = app._command_prepare_attempts_view(task.task_id, "item-1")
            self.assertEqual(result.type, "attempts.loaded")
            self.assertIs(result.payload["attempt_list_snapshot"], attempt_snapshot)

        async def test_startup_shows_loading_screen_before_sets_ready(self) -> None:
            app = self.build_app(FakeStore())

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.startup_phase = "booting"
                app.state.health = HealthState(pta_session_state="checking", api_state="checking", model_name="demo")
                app._rebuild_all()
                self.assertEqual(app.center_rows[0].row_id, "startup-0")
                self.assertIn("正在启动", app.center_rows[0].prompt)

        async def test_right_panel_cannot_focus_on_sets_without_actions(self) -> None:
            store = FakeStore(problem_sets=[make_problem_set("set-1", "One")])
            app = self.build_app(store)

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.data.problem_sets = [make_problem_set("set-1", "One")]
                app.state.center_view = "sets"
                app._rebuild_all()
                app.action_move_right()
                self.assertEqual(app.state.focus_region, "center")

        async def test_focus_normalizes_when_right_panel_becomes_empty(self) -> None:
            app = self.build_app(FakeStore())

            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.center_view = "attempts"
                app.state.data.attempts_for_current_item = [make_attempt(1), make_attempt(2)]
                app.state.focus_region = "right"
                app._rebuild_all()
                self.assertEqual(app.state.focus_region, "right")

                app.state.center_view = "sets"
                app.state.data.attempts_for_current_item = []
                app._rebuild_all()
                self.assertEqual(app.state.focus_region, "center")
else:
    class AppShellTests(unittest.TestCase):
        @unittest.skip("textual is not installed")
        def test_textual_not_installed(self) -> None:
            self.fail("skip placeholder")


if __name__ == "__main__":
    unittest.main()
