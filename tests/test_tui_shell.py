from __future__ import annotations

import importlib.util
import unittest
from unittest.mock import patch

from app.actions import action
from app.state import HealthState
from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from domain.presentation import ApiHealth, BrowserHealth, CurrentRunState, HealthSnapshot, ProblemSetCardModel, PtaHealth, QueueItemView, QueueSnapshot, QueueSummary, RuntimeHealth

TEXTUAL_AVAILABLE = importlib.util.find_spec("textual") is not None
if TEXTUAL_AVAILABLE:
    from tui import AppShell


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
        return type("Runtime", (), {"api_key_configured": bool(self.api_key)})()

    def get_runtime_config(self):
        return type("Runtime", (), {"api_key_configured": bool(self.api_key)})()

    def load_api_key(self) -> str:
        return self.api_key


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

        async def test_home_space_starts_run_when_selection_exists(self) -> None:
            app = self.build_app(FakeStore(problem_sets=[make_problem_set("set-1", "One")]))
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.ui.health_snapshot = make_health_snapshot()
                app.state.health = HealthState(pta_session_state="readable", api_state="readable", model_name="demo")
                app.state.data.problem_set_cards = [make_problem_set_card("set-1", "One", selected=True)]
                app.state.selected_sets.add("set-1")
                app.state.data.problem_cache["set-1"] = [
                    ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a", problem_set_id="set-1")
                ]
                app._rebuild_all()

                with patch.object(app.queue_usecase, "prepare_run") as prepare_run:
                    prepare_run.return_value = type(
                        "Prepared",
                        (),
                        {
                            "missing_cache": {},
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
                app.state.data.problem_cache["set-1"] = [
                    ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a", problem_set_id="set-1")
                ]
                app._rebuild_all()

                with patch.object(app.queue_usecase, "prepare_run") as prepare_run:
                    task = make_task()
                    prepare_run.return_value = type(
                        "Prepared",
                        (),
                        {
                            "missing_cache": {},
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

        async def test_p_opens_settings_page(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.action_open_preferences()
                await pilot.pause()
                self.assertEqual(app.state.center_view, "preferences")
                self.assertEqual([row.row_id for row in app.center_rows], ["settings-open-api", "settings-open-login", "settings-back"])

        async def test_settings_enter_opens_api_page(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("preferences.open"))
                await pilot.pause()
                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.state.center_view, "api_config")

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
                self.assertIn("return 2", str(app.query_one("#detail-body").content))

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

                task.items[2].status = "accepted"
                task.items[2].attempt_count = 3
                app._tick_status_animation()
                await pilot.pause()

                self.assertIn("通过", app.center_rows[2].prompt)
                self.assertIn("尝试 3", app.center_rows[2].prompt)
                status_body = str(app.query_one("#right-status-body").content)
                self.assertIn("进度：2/3 通过", status_body)
                self.assertIn("0 未过", status_body)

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

        async def test_api_config_starts_with_list_focus_and_can_save(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.dispatcher.dispatch(action("onboarding.open_api_config"))
                await pilot.pause()

                self.assertEqual(app.state.focus_region, "center")
                self.assertEqual(app.query_one("#center-list").highlighted, 0)

                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.state.focus_region, "modal")
                self.assertEqual(getattr(getattr(app.screen, "focused", None), "id", None), "api-key-input")

                app.query_one("#api-key-input").value = "sk-test"
                app.action_confirm()
                await pilot.pause()
                app.action_confirm()
                await pilot.pause()
                app.action_confirm()
                await pilot.pause()
                self.assertEqual(app.test_config_service.api_key, "sk-test")
                self.assertEqual(app.state.modal_state, "notice")

        @unittest.skip("legacy mojibake assertion replaced by stable prompt check")
        async def test_startup_shows_loading_screen_before_sets_ready(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.startup_phase = "booting"
                app.state.health = HealthState(pta_session_state="checking", api_state="checking", model_name="demo")
                app._rebuild_all()
                self.assertEqual(app.center_rows[0].row_id, "startup-0")
                self.assertIn("姝ｅ湪鍚姩", app.center_rows[0].prompt)

        async def test_startup_shows_loading_screen_before_sets_ready_stable_text(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.startup_phase = "booting"
                app.state.health = HealthState(pta_session_state="checking", api_state="checking", model_name="demo")
                app._rebuild_all()
                self.assertEqual(app.center_rows[0].row_id, "startup-0")
                self.assertIn("正在启动", app.center_rows[0].prompt)

        async def test_queue_right_rows_show_keyboard_actions(self) -> None:
            app = self.build_app(FakeStore())
            async with app.run_test(size=(120, 36)) as pilot:
                await pilot.pause()
                app.state.center_view = "queue"
                app._rebuild_all()
                self.assertEqual([row.row_id for row in app.right_rows], ["queue-action-run"])
                self.assertEqual(app.state.focus_region, "center")
else:
    class AppShellTests(unittest.TestCase):
        @unittest.skip("textual is not installed")
        def test_textual_not_installed(self) -> None:
            self.fail("skip placeholder")


if __name__ == "__main__":
    unittest.main()
