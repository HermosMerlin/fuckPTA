from __future__ import annotations

import unittest
import threading
import time

from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, TaskItem, TaskRun, UserPreferences
from domain.ai_models import SolverResponse
from domain.models import SelectionSnapshot
from infra.config_service import ConfigService, RuntimeConfig
from infra.pta_service import PtaService, PtaServiceError
from infra.solver_service import ProblemMaterialBuilder
from infra.solver_service import SolverService
from usecases.auth import AuthUseCase
from usecases.bootstrap import BootstrapUseCase
from usecases.configuration import ConfigurationUseCase
from usecases.problem_sets import ProblemSetUseCase
from usecases.run_queue import QueueExecutionPlan, QueueUseCase
from usecases.system_health import SystemHealthUseCase
from local_store import LocalStore
from workflow import WorkflowEngine
from pta_models import ManualLoginOutcome, ProblemContent


class FakeStore(LocalStore):
    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._attempt_records: dict[tuple[str, str], AttemptRecord] = {}

    def save_task(self, task):
        return task

    def save_attempt(self, attempt: AttemptRecord):
        with self._lock:
            self._attempt_records[(attempt.task_id, attempt.attempt_id)] = attempt
        return attempt

    def load_attempt(self, task_id: str, attempt_id: str):
        with self._lock:
            return self._attempt_records.get((task_id, attempt_id))

    def log(self, level: str, message: str) -> None:
        return None

    def load_attempts(self, task_id: str, item_id: str | None = None):
        with self._lock:
            attempts = [attempt for (stored_task_id, _), attempt in self._attempt_records.items() if stored_task_id == task_id]
        if item_id:
            attempts = [attempt for attempt in attempts if attempt.item_id == item_id]
        return sorted(attempts, key=lambda attempt: attempt.version)


class FakePtaService(PtaService):
    def __init__(self) -> None:
        super().__init__()
        self.rows_by_set = {"set-1": []}
        self.fetch_problem_calls: list[str] = []

    def fetch_problem_sets(self):
        return []

    def fetch_problems(self, set_id: str):
        self.fetch_problem_calls.append(set_id)
        return self.rows_by_set.get(set_id, [])

    def workflow_client(self):
        return object()


class FakeAuthPtaService(PtaService):
    def __init__(self) -> None:
        super().__init__()
        self.browser_state = ("visible_login", "chromium / headed")
        self.session_state = ("ready", "PTA 登录状态有效。")

    def open_manual_login(self):
        raise PtaServiceError("browser unavailable")

    def confirm_manual_login(self):
        return ManualLoginOutcome(
            success=False,
            state="logging_in",
            message="still logging in",
            error_kind="login_incomplete",
            browser_state=self.browser_state[0],
            browser_label=self.browser_state[1],
            next_action="confirm_login",
            interrupts_workflow=True,
            can_resume_client=False,
        )

    def probe_browser(self):
        return self.browser_state

    def probe_authenticated_session(self):
        return self.session_state

class FakeUnreadableAuthPtaService(FakeAuthPtaService):
    def confirm_manual_login(self):
        return ManualLoginOutcome(
            success=False,
            state="failed",
            message="session unreadable",
            error_kind="session_unreadable",
            browser_state=self.browser_state[0],
            browser_label=self.browser_state[1],
            next_action="confirm_login",
            interrupts_workflow=True,
            can_resume_client=False,
        )


class FakePageUnavailableAuthPtaService(FakeAuthPtaService):
    def confirm_manual_login(self):
        return ManualLoginOutcome(
            success=False,
            state="failed",
            message="login page is gone",
            error_kind="page_unavailable",
            browser_state=self.browser_state[0],
            browser_label=self.browser_state[1],
            next_action="confirm_login",
            interrupts_workflow=True,
            can_resume_client=False,
        )


class FakeConfirmFailureAuthPtaService(FakeAuthPtaService):
    def confirm_manual_login(self):
        raise PtaServiceError("driver crashed")


class FakeConfigService(ConfigService):
    def __init__(self) -> None:
        self.saved_api_key = ""
        self.preferences = UserPreferences()

    def save_api_key(self, api_key: str):
        self.saved_api_key = api_key.strip()
        return self.get_runtime_config()

    def load_user_preferences(self) -> UserPreferences:
        return self.preferences

    def save_user_preferences(self, preferences: UserPreferences) -> UserPreferences:
        self.preferences = preferences.normalized()
        return self.preferences

    def get_runtime_config(self):
        return RuntimeConfig(
            api_key_configured=bool(self.saved_api_key),
            api_key_masked="***demo" if self.saved_api_key else "",
            base_url="https://api.example.com",
            model="demo-model",
            session_status="readable",
            secrets_status="readable",
        )


class FakeSolverService(SolverService):
    def __init__(self, state: str = "ready", detail: str = "求解器已就绪") -> None:
        super().__init__()
        self.state = state
        self.detail = detail

    def probe(self):
        return (self.state, self.detail)


class FakeHealthPtaService(PtaService):
    def __init__(self, auth_state: str = "ready", browser_state: str = "hidden") -> None:
        super().__init__()
        self.auth_state = auth_state
        self.browser_state = browser_state

    def probe_session(self):
        return ("readable", "PTA 会话已就绪。")

    def probe_authenticated_session(self):
        return (self.auth_state, "PTA 登录状态有效。" if self.auth_state == "ready" else "需要 PTA 登录。")

    def probe_browser(self):
        detail = {
            "hidden": "chromium / hidden",
            "visible_login": "chromium / headed",
            "detached": "browser disconnected",
            "unavailable": "browser unavailable",
        }[self.browser_state]
        return (self.browser_state, detail)


class FakeWorkflow(WorkflowEngine):
    def __init__(self) -> None:
        super().__init__(FakeStore())

    def step_task(self, task, client):
        task.status = "completed"
        task.last_user_message = "done"
        return __import__("workflow").WorkflowEvent("done", task, queue_finished=True)


class OverlapSolverService(SolverService):
    def __init__(self, target_overlap: int = 2) -> None:
        super().__init__()
        self.material_builder = ProblemMaterialBuilder()
        self.target_overlap = target_overlap
        self.active = 0
        self.max_active = 0
        self.calls = 0
        self._lock = threading.Lock()
        self._all_started = threading.Event()

    def build_problem_material(self, *, title: str, content: str, raw_text: str = ""):
        return self.material_builder.build(title=title, content=content, raw_text=raw_text)

    def solve(self, request):
        with self._lock:
            self.calls += 1
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            if self.active >= self.target_overlap:
                self._all_started.set()
        self._all_started.wait(1.0)
        time.sleep(0.02)
        with self._lock:
            self.active -= 1
        return SolverResponse(prompt="prompt", code="int main(){return 0;}")


class SerialCheckingWorkflowClient:
    def __init__(self) -> None:
        self.active_pta_calls = 0
        self.max_active_pta_calls = 0
        self.thread_ids: list[int] = []
        self.operations: list[str] = []
        self._lock = threading.Lock()

    def _record_pta_call(self, name: str):
        owner = self

        class Guard:
            def __enter__(self):
                with owner._lock:
                    owner.active_pta_calls += 1
                    owner.max_active_pta_calls = max(owner.max_active_pta_calls, owner.active_pta_calls)
                    owner.thread_ids.append(threading.get_ident())
                    owner.operations.append(f"start-{name}")

            def __exit__(self, exc_type, exc, tb):
                with owner._lock:
                    owner.operations.append(f"end-{name}")
                    owner.active_pta_calls -= 1

        return Guard()

    def open_problem_url(self, url: str) -> None:
        with self._record_pta_call("open"):
            time.sleep(0.005)

    def get_problem_content(self) -> ProblemContent:
        with self._record_pta_call("content"):
            time.sleep(0.005)
            return ProblemContent(title="A + B", content="statement", url="https://example.com/problem", raw_text="statement")

    def find_code_editor_and_fill(self, code: str) -> bool:
        with self._record_pta_call("fill"):
            time.sleep(0.005)
            return True

    def find_and_click_submit(self) -> bool:
        with self._record_pta_call("submit"):
            time.sleep(0.005)
            return True

    def get_submit_result(self) -> str:
        with self._record_pta_call("result"):
            time.sleep(0.005)
            return "Accepted"


class PipelinePtaService(PtaService):
    def __init__(self, client: SerialCheckingWorkflowClient) -> None:
        super().__init__()
        self.client = client

    def workflow_client(self):
        return self.client


class FakeProblemSetPtaService(FakePtaService):
    def fetch_problem_sets(self):
        return [
            type(
                "Candidate",
                (),
                {
                    "id": "set-1",
                    "name": "数据结构作业一 / 算法课 / 李老师",
                    "url": "https://example.com/set-1",
                    "source": "active",
                    "course_name": "算法课",
                    "teacher_name": "李老师",
                    "deadline": "2026-05-20 23:59",
                    "problem_count": 8,
                    "status": "accepted",
                    "context": "",
                },
            )()
        ]


class BootstrapUseCaseTests(unittest.TestCase):
    def test_missing_api_routes_to_onboarding_api_step(self) -> None:
        result = BootstrapUseCase().evaluate(
            ("missing", "缺少 API Key。"),
            ("readable", "PTA 已就绪。"),
            model_name="demo",
        )
        self.assertEqual(result.startup_phase, "blocked")
        self.assertTrue(result.onboarding_active)
        self.assertEqual(result.onboarding_step, "api_config")


class SystemHealthUseCaseTests(unittest.TestCase):
    def test_health_snapshot_maps_ready_states(self) -> None:
        usecase = SystemHealthUseCase(
            FakeConfigService(),
            FakeSolverService(),
            FakeHealthPtaService(auth_state="ready", browser_state="hidden"),
        )
        snapshot = usecase.get_health_snapshot()
        self.assertEqual(snapshot.api.state, "ready")
        self.assertEqual(snapshot.pta.state, "ready")
        self.assertEqual(snapshot.browser.state, "hidden")
        self.assertEqual(snapshot.runtime.state, "ready")

    def test_health_snapshot_marks_login_in_progress(self) -> None:
        usecase = SystemHealthUseCase(
            FakeConfigService(),
            FakeSolverService(),
            FakeHealthPtaService(auth_state="expired", browser_state="visible_login"),
        )
        snapshot = usecase.get_health_snapshot()
        self.assertEqual(snapshot.pta.state, "logging_in")
        self.assertEqual(snapshot.runtime.state, "booting")


class AuthUseCaseTests(unittest.TestCase):
    def test_browser_launch_failure_is_classified(self) -> None:
        result = AuthUseCase(FakeAuthPtaService()).open_manual_login_browser("refresh_problem_sets")
        self.assertFalse(result.success)
        self.assertEqual(result.state, "failed")
        self.assertEqual(result.error_kind, "browser_launch_failed")
        self.assertEqual(result.resume_action, "refresh_problem_sets")

    def test_confirm_login_incomplete_is_classified(self) -> None:
        result = AuthUseCase(FakeAuthPtaService()).confirm_manual_login("refresh_problem_sets")
        self.assertFalse(result.success)
        self.assertEqual(result.state, "logging_in")
        self.assertEqual(result.error_kind, "login_incomplete")
        self.assertEqual(result.resume_action, "refresh_problem_sets")
        self.assertEqual(result.next_action, "confirm_login")

    def test_confirm_login_session_failure_is_classified(self) -> None:
        result = AuthUseCase(FakeUnreadableAuthPtaService()).confirm_manual_login("refresh_problem_sets")
        self.assertFalse(result.success)
        self.assertEqual(result.error_kind, "session_unreadable")
        self.assertEqual(result.state, "failed")

    def test_confirm_login_page_unavailable_is_preserved(self) -> None:
        result = AuthUseCase(FakePageUnavailableAuthPtaService()).confirm_manual_login("refresh_problem_sets")
        self.assertFalse(result.success)
        self.assertEqual(result.error_kind, "page_unavailable")
        self.assertEqual(result.state, "failed")

    def test_confirm_login_exception_is_classified_as_session_confirm_failed(self) -> None:
        result = AuthUseCase(FakeConfirmFailureAuthPtaService()).confirm_manual_login("refresh_problem_sets")
        self.assertFalse(result.success)
        self.assertEqual(result.error_kind, "session_confirm_failed")
        self.assertEqual(result.state, "failed")

class ConfigurationUseCaseTests(unittest.TestCase):
    def test_save_api_config_persists_preferences(self) -> None:
        usecase = ConfigurationUseCase(FakeConfigService())
        result = usecase.save_api_config("sk-demo", solver_profile="balanced", queue_concurrency=3)
        self.assertTrue(result.configured)
        self.assertEqual(result.preferences.solver_profile, "balanced")
        self.assertEqual(result.preferences.queue_concurrency, 3)

class ProblemSetUseCaseTests(unittest.TestCase):
    def test_refresh_problem_set_cards_builds_display_contract(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = ProblemSetUseCase(FakeProblemSetPtaService(), workflow)
        cards = usecase.refresh_problem_set_cards(selected_set_ids=["set-1"])
        self.assertEqual(cards[0].problem_set_id, "set-1")
        self.assertEqual(cards[0].display_title, "数据结构作业一")
        self.assertEqual(cards[0].display_subtitle, "算法课 / 李老师")
        self.assertTrue(cards[0].selected)

    def test_refresh_problem_set_cards_strips_noisy_deadline_fragments_from_title(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = ProblemSetUseCase(FakePtaService(), workflow)
        cards = usecase.refresh_problem_set_cards(
            problem_sets=[
                ProblemSetSummary(
                    problem_set_id="set-1",
                    name="数据结构作业一（截止 2026-05-20 23:59） / 算法课 / 李老师",
                    url="https://example.com/set-1",
                    deadline="2026-05-20T23:59:00",
                    problem_count=8,
                    status="active",
                )
            ]
        )

        self.assertEqual(cards[0].display_title, "数据结构作业一")
        self.assertIn("05/20", cards[0].display_deadline)

    def test_refresh_problem_set_cards_strips_pasted_junk_and_repeated_context_noise(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = ProblemSetUseCase(FakePtaService(), workflow)

        cards = usecase.refresh_problem_set_cards(
            problem_sets=[
                ProblemSetSummary(
                    problem_set_id="set-1",
                    name="进行中 / [Pasted ~4 lines] / PTA / 数据结构作业一 / 数据结构作业一 / 全部题集",
                    url="https://example.com/set-1",
                    deadline="2026-05-20T23:59:00",
                    problem_count=8,
                    status="active",
                )
            ]
        )

        self.assertEqual(cards[0].display_title, "数据结构作业一")

    def test_refresh_problem_set_cards_strips_inline_row_metadata_noise(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = ProblemSetUseCase(FakePtaService(), workflow)

        cards = usecase.refresh_problem_set_cards(
            problem_sets=[
                ProblemSetSummary(
                    problem_set_id="set-1",
                    name="Active Problem Sets 数据结构作业一 8 problems Due 05/20 23:59 Accepted",
                    url="https://example.com/set-1",
                    deadline="2026-05-20T23:59:00",
                    problem_count=8,
                    status="accepted",
                )
            ]
        )

        self.assertEqual(cards[0].display_title, "数据结构作业一")

    def test_refresh_problem_set_cards_strips_confirmed_tail_metadata_from_title(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = ProblemSetUseCase(FakePtaService(), workflow)

        cards = usecase.refresh_problem_set_cards(
            problem_sets=[
                ProblemSetSummary(
                    problem_set_id="set-1",
                    name="2025秋《C语言基础》：综合复习题集  关闭时间:2026-12-31 已开放 成都大学 Tina",
                    url="https://example.com/set-1",
                    deadline="2026-12-31T23:59:00",
                    problem_count=3,
                    status="active",
                )
            ]
        )

        self.assertEqual(cards[0].display_title, "2025秋《C语言基础》:综合复习题集")
        self.assertNotIn("关闭时间", cards[0].display_title)
        self.assertNotIn("已开放", cards[0].display_title)
        self.assertNotIn("成都大学", cards[0].display_title)
        self.assertNotIn("Tina", cards[0].display_title)

    def test_refresh_problem_set_cards_strips_copied_row_prefix_metadata(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = ProblemSetUseCase(FakePtaService(), workflow)

        cards = usecase.refresh_problem_set_cards(
            problem_sets=[
                ProblemSetSummary(
                    problem_set_id="set-1",
                    name="D:余4天    P:未交   0题  2025秋《C语言基础》：综合复习题集  关闭时间:2026-12-31 已开放 成都大学 Tina",
                    url="https://example.com/set-1",
                    deadline="D:余4天",
                    problem_count=0,
                    status="active",
                )
            ]
        )

        self.assertEqual(cards[0].display_title, "2025秋《C语言基础》:综合复习题集")
        self.assertEqual(cards[0].deadline, "2026-12-31")
        self.assertTrue(cards[0].deadline_sort_key.startswith("2026-12-31"))
        self.assertIn("12/31", cards[0].display_deadline)
        self.assertNotIn("余4天", cards[0].display_deadline)
        self.assertEqual(cards[0].problem_count_label, "")

    def test_refresh_problem_set_cards_prefers_row_deadline_over_stale_summary_deadline(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = ProblemSetUseCase(FakePtaService(), workflow)

        cards = usecase.refresh_problem_set_cards(
            problem_sets=[
                ProblemSetSummary(
                    problem_set_id="set-1",
                    name="2025秋《C语言基础》：综合复习题集 关闭时间:2026-12-31 23:59 已开放 成都大学 Tina",
                    url="https://example.com/set-1",
                    deadline="2026-05-24 23:59",
                    problem_count=0,
                    status="active",
                )
            ]
        )

        self.assertEqual(cards[0].deadline, "2026-12-31 23:59")
        self.assertIn("12/31", cards[0].display_deadline)
        self.assertNotIn("05/24", cards[0].display_deadline)

    def test_refresh_problem_set_cards_cleans_course_metadata_noise(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = ProblemSetUseCase(FakePtaService(), workflow)

        cards = usecase.refresh_problem_set_cards(
            problem_sets=[
                ProblemSetSummary(
                    problem_set_id="set-1",
                    name="数据结构作业一 / 算法课 / 李老师",
                    url="https://example.com/set-1",
                    course_name="Toggle Sidebar / 算法课 / PTA",
                    teacher_name="[Pasted ~4 lines] 李老师 / 收藏",
                    deadline="2026-05-20T23:59:00",
                    problem_count=8,
                    status="active",
                )
            ]
        )

        self.assertEqual(cards[0].display_subtitle, "算法课 / 李老师")
        self.assertNotIn("Toggle Sidebar", cards[0].display_subtitle)
        self.assertNotIn("Pasted", cards[0].display_subtitle)

    def test_refresh_problem_set_cards_sorts_due_unfinished_sets_first(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = ProblemSetUseCase(FakePtaService(), workflow)
        problem_sets = [
            ProblemSetSummary("done", "Done / Course", "https://example.com/done", deadline="2099-01-01T10:00:00", problem_count=5, status="accepted"),
            ProblemSetSummary("later", "Later / Course", "https://example.com/later", deadline="2099-02-01T10:00:00", problem_count=6, status="active"),
            ProblemSetSummary("none", "No Deadline / Course", "https://example.com/none", deadline="", problem_count=7, status="active"),
            ProblemSetSummary("soon", "Soon / Course", "https://example.com/soon", deadline="2099/01/02 09:00", problem_count=4, status="due"),
        ]

        cards = usecase.refresh_problem_set_cards(problem_sets=problem_sets)

        self.assertEqual([card.problem_set_id for card in cards[:2]], ["soon", "later"])
        self.assertEqual({card.problem_set_id for card in cards[2:]}, {"none", "done"})
        self.assertEqual(cards[0].display_title, "Soon")
        self.assertIn("01/02", cards[0].display_deadline)
        self.assertNotIn("2099", cards[0].display_deadline)
        self.assertEqual(cards[0].display_status, "截止中")
        self.assertEqual(cards[0].problem_count_label, "")

class QueueUseCaseTests(unittest.TestCase):
    def test_prepare_run_rejects_empty_scope(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = QueueUseCase(workflow, FakePtaService())
        with self.assertRaisesRegex(RuntimeError, "当前没有选中的题目"):
            usecase.prepare_run(
                SelectionSnapshot(set_ids=[]),
                problem_sets=[],
                preferences=UserPreferences(),
            )

    def test_prepare_run_refetches_selected_sets_and_uses_fresh_status(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        service = FakePtaService()
        service.rows_by_set["set-1"] = [
            type(
                "Row",
                (),
                {
                    "label": "A",
                    "title": "Fresh Alpha",
                    "row_index": 0,
                    "url": "p-1",
                    "status_text": "Accepted",
                    "accepted": True,
                },
            )(),
            type(
                "Row",
                (),
                {
                    "label": "B",
                    "title": "Fresh Beta",
                    "row_index": 1,
                    "url": "p-2",
                    "status_text": "Accepted",
                    "accepted": True,
                },
            )(),
        ]
        usecase = QueueUseCase(workflow, service)
        problem_set = ProblemSetSummary(problem_set_id="set-1", name="One", url="https://example.com/set-1")
        prepared = usecase.prepare_run(
            SelectionSnapshot(set_ids=["set-1"]),
            problem_sets=[problem_set],
            preferences=UserPreferences(),
        )
        self.assertEqual(prepared.problem_count, 2)
        self.assertEqual(service.fetch_problem_calls, ["set-1"])
        self.assertEqual(prepared.task.items[1].problem.problem_id, "p-2")
        self.assertEqual(prepared.task.items[1].problem.title, "Fresh Beta")
        self.assertTrue(prepared.task.items[0].problem.accepted)

    def test_run_queue_returns_execution_plan_with_concurrency(self) -> None:
        workflow = FakeWorkflow()
        usecase = QueueUseCase(workflow, FakePtaService())
        problem = ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a")
        task = workflow.create_problem_scope_task(
            "Demo",
            [problem],
            UserPreferences(queue_concurrency=2, submission_policy="review_required"),
        )
        plan = usecase.run_queue(
            task,
            preferences=UserPreferences(queue_concurrency=2, submission_policy="review_required"),
            should_pause=lambda: False,
        )
        self.assertIsInstance(plan, QueueExecutionPlan)
        self.assertEqual(plan.concurrency, 2)
        self.assertEqual(plan.event.message, "done")

    def test_auto_submit_pipeline_overlaps_ai_generation_but_serializes_pta_calls(self) -> None:
        store = FakeStore()
        solver = OverlapSolverService(target_overlap=2)
        workflow = WorkflowEngine(store, solver_service=solver)
        client = SerialCheckingWorkflowClient()
        usecase = QueueUseCase(workflow, PipelinePtaService(client))
        preferences = UserPreferences(queue_concurrency=2, submission_policy="auto_submit", retry_profile="off")
        problems = [
            ProblemSummary(problem_id=f"p-{index}", label=label, title=f"Problem {label}", url=f"https://example.com/{index}")
            for index, label in enumerate(["A", "B", "C"], start=1)
        ]
        task = workflow.create_problem_scope_task("Demo", problems, preferences)

        plan = usecase.run_queue(task, preferences=preferences, should_pause=lambda: False)

        self.assertTrue(plan.event.queue_finished)
        self.assertEqual(task.status, "completed")
        self.assertTrue(all(item.status == "accepted" for item in task.items))
        self.assertGreaterEqual(solver.max_active, 2)
        self.assertEqual(solver.calls, 3)
        self.assertEqual(client.max_active_pta_calls, 1)
        self.assertEqual(set(client.thread_ids), {threading.get_ident()})

    def test_queue_snapshot_is_render_ready(self) -> None:
        workflow = WorkflowEngine(FakeStore())
        usecase = QueueUseCase(workflow, FakePtaService())
        problem = ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a")
        task = workflow.create_problem_scope_task("Demo", [problem], UserPreferences())
        item = task.items[0]
        item.current_stage = "paused"
        item.current_stage_label = "等待人工确认"
        item.next_action_label = "提交当前版本"
        snapshot = usecase.get_queue_snapshot(task, lifecycle="paused", last_message="队列已暂停。")
        self.assertEqual(snapshot.lifecycle, "paused")
        self.assertEqual(snapshot.current.stage, "paused")
        self.assertIn("resume", snapshot.available_actions)
        self.assertEqual(snapshot.last_message, "队列已暂停。")

if __name__ == "__main__":
    unittest.main()
