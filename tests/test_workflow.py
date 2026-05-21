from __future__ import annotations

import unittest

from app_models import AttemptRecord, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from domain.ai_models import SolverResponse
from infra.solver_service import ProblemMaterialBuilder
from pta_parsing import PTAPageParser
from pta_models import ProblemContent
from workflow import WorkflowEngine, classify_submission_result


class FakeStore:
    def __init__(self) -> None:
        self.tasks: dict[str, TaskRun] = {}
        self.attempts: dict[tuple[str, str], AttemptRecord] = {}

    def save_task(self, task: TaskRun) -> TaskRun:
        self.tasks[task.task_id] = task
        return task

    def save_attempt(self, attempt: AttemptRecord) -> AttemptRecord:
        self.attempts[(attempt.task_id, attempt.attempt_id)] = attempt
        return attempt

    def load_attempt(self, task_id: str, attempt_id: str) -> AttemptRecord | None:
        return self.attempts.get((task_id, attempt_id))

    def load_attempts(self, task_id: str, item_id: str | None = None) -> list[AttemptRecord]:
        attempts = [attempt for (stored_task_id, _), attempt in self.attempts.items() if stored_task_id == task_id]
        if item_id:
            attempts = [attempt for attempt in attempts if attempt.item_id == item_id]
        return sorted(attempts, key=lambda attempt: attempt.version)

    def log(self, level: str, message: str) -> None:
        return None


class FakeClient:
    def __init__(self) -> None:
        self.problem_content = ProblemContent(
            title="A + B",
            content="",
            url="https://example.com/problem",
            raw_text=(
                "Collect\n"
                "A + B\n"
                "Read two integers and output their sum.\n"
                "Sample Input\n"
                "1 2\n"
                "Sample Output\n"
                "3\n"
            ),
        )
        self.submit_result_text = "Wrong Answer on sample 2"
        self.editor_present = True
        self.submit_present = True
        self.raise_on_open = False

    def find_code_editor_and_fill(self, code: str) -> bool:
        return self.editor_present

    def find_and_click_submit(self) -> bool:
        return self.submit_present

    def get_submit_result(self) -> str:
        return self.submit_result_text

    def open_problem_url(self, url: str) -> None:
        if self.raise_on_open:
            raise RuntimeError("open failed")
        return None

    def get_problem_content(self) -> ProblemContent:
        return self.problem_content


class FakeSolverService:
    def __init__(self) -> None:
        self.requests = []
        self.material_builder = ProblemMaterialBuilder()

    def build_problem_material(self, *, title: str, content: str, raw_text: str = ""):
        return self.material_builder.build(title=title, content=content, raw_text=raw_text)

    def solve(self, request) -> SolverResponse:
        self.requests.append(request)
        return SolverResponse(prompt="prompt", code="int main(){return 0;}")


def make_problem(problem_id: str, label: str) -> ProblemSummary:
    return ProblemSummary(problem_id=problem_id, label=label, title=f"Problem {label}", url=f"https://example.com/{problem_id}")


class WorkflowEngineTests(unittest.TestCase):
    def test_classify_submission_result_uses_normalizer(self) -> None:
        result = classify_submission_result("Compile Error: missing semicolon")
        self.assertEqual(result.kind, "compile_error")
        self.assertFalse(result.accepted)

    def test_classify_submission_result_rejects_partial_or_not_passed(self) -> None:
        for text in ("部分正确 得分: 15/20", "未通过", "Partially Accepted"):
            with self.subTest(text=text):
                result = classify_submission_result(text)
                self.assertEqual(result.kind, "wrong_answer")
                self.assertFalse(result.accepted)

    def test_classify_submission_result_accepts_full_pass_only(self) -> None:
        for text in ("答案正确", "Accepted", "满分"):
            with self.subTest(text=text):
                result = classify_submission_result(text)
                self.assertEqual(result.kind, "accepted")
                self.assertTrue(result.accepted)

    def test_problem_row_accepted_detection_rejects_partial_or_not_passed(self) -> None:
        for text in ("部分正确 得分: 15/20", "未通过", "得分: 100/150", "Partially Accepted"):
            with self.subTest(text=text):
                self.assertFalse(PTAPageParser.text_looks_accepted(text))

    def test_problem_row_accepted_detection_accepts_full_pass(self) -> None:
        for text in ("答案正确", "Accepted", "满分"):
            with self.subTest(text=text):
                self.assertTrue(PTAPageParser.text_looks_accepted(text))

    def test_submit_failure_continues_to_next_item(self) -> None:
        store = FakeStore()
        engine = WorkflowEngine(store)
        preferences = UserPreferences(submission_policy="auto_submit", retry_profile="off")
        items = [TaskItem.new(make_problem("p-1", "A")), TaskItem.new(make_problem("p-2", "B"))]
        task = TaskRun.new(mode="problem_set", title="Demo", items=items, preferences=preferences)
        task.status = "running"

        first_item = task.items[0]
        first_item.status = "review_ready"
        attempt = AttemptRecord.new(
            task_id=task.task_id,
            item_id=first_item.item_id,
            version=1,
            solver_mode=preferences.solver_mode,
            prompt="prompt",
            code="int main() { return 0; }",
        )
        store.save_attempt(attempt)
        first_item.last_attempt_id = attempt.attempt_id
        first_item.attempt_count = 1

        event = engine.submit_current(task, FakeClient())

        self.assertFalse(event.queue_finished)
        self.assertEqual(event.task.current_index, 1)
        self.assertEqual(event.task.current_item(), task.items[1])
        self.assertEqual(first_item.status, "failed")
        self.assertEqual(first_item.current_stage, "failed")
        self.assertEqual(first_item.last_result.kind, "wrong_answer")
        self.assertEqual(attempt.judge_feedback, "Wrong Answer on sample 2")
        self.assertIn("失败", event.message)

    def test_step_task_uses_solver_service_and_saves_problem_snapshots(self) -> None:
        store = FakeStore()
        solver_service = FakeSolverService()
        engine = WorkflowEngine(store, solver_service=solver_service)
        preferences = UserPreferences(submission_policy="review_required", solver_profile="focused")
        task = TaskRun.new(mode="single", title="Demo", items=[TaskItem.new(make_problem("p-1", "A"))], preferences=preferences)

        event = engine.step_task(task, FakeClient())

        self.assertTrue(event.requires_review)
        self.assertEqual(task.items[0].problem.content_snapshot, "")
        self.assertIn("Read two integers and output their sum.", task.items[0].problem.raw_content_snapshot)
        self.assertEqual(task.items[0].current_stage, "paused")
        self.assertEqual(task.items[0].next_action_label, "提交当前版本")
        request = solver_service.requests[0]
        self.assertEqual(request.material.statement.splitlines()[0], "A + B")
        self.assertEqual(request.solver_profile, "focused")
        self.assertTrue(request.require_no_comments)

    def test_problem_content_is_refetched_even_when_snapshot_exists(self) -> None:
        store = FakeStore()
        solver_service = FakeSolverService()
        engine = WorkflowEngine(store, solver_service=solver_service)
        preferences = UserPreferences(submission_policy="review_required")
        task = TaskRun.new(mode="single", title="Demo", items=[TaskItem.new(make_problem("p-1", "A"))], preferences=preferences)
        item = task.items[0]
        item.problem.content_snapshot = "Old cached content"
        item.problem.raw_content_snapshot = "Old cached raw"

        engine.step_task(task, FakeClient())

        self.assertEqual(item.problem.content_snapshot, "")
        self.assertIn("Read two integers and output their sum.", item.problem.raw_content_snapshot)

    def test_retry_generation_passes_history_feedback_and_edit_summary_back_to_solver(self) -> None:
        store = FakeStore()
        solver_service = FakeSolverService()
        engine = WorkflowEngine(store, solver_service=solver_service)
        preferences = UserPreferences(submission_policy="review_required", solver_profile="focused")
        task = TaskRun.new(mode="single", title="Demo", items=[TaskItem.new(make_problem("p-1", "A"))], preferences=preferences)
        item = task.items[0]
        item.problem.content_snapshot = "Statement"
        item.problem.raw_content_snapshot = "Raw"
        item.status = "retrying"

        previous = AttemptRecord.new(
            task_id=task.task_id,
            item_id=item.item_id,
            version=1,
            solver_mode=preferences.solver_mode,
            prompt="prompt",
            code="int main(){return 0;}",
            judge_feedback="WA on sample 2",
            edit_summary="Changed loop bounds",
            manually_edited=True,
        )
        previous.submission_result = SubmissionResult(
            kind="wrong_answer",
            raw_text="Wrong Answer on sample 2",
            summary="Wrong Answer on sample 2",
            accepted=False,
        )
        store.save_attempt(previous)
        item.last_attempt_id = previous.attempt_id
        item.attempt_count = 1

        engine.step_task(task, FakeClient())

        request = solver_service.requests[-1]
        self.assertEqual(request.previous_code, "int main(){return 0;}")
        self.assertEqual(request.judge_feedback, "Wrong Answer on sample 2")
        self.assertEqual(request.edit_summary, "Changed loop bounds")
        self.assertIn("v1: verdict=wrong_answer; edited=manual", request.attempt_history[0])
        self.assertIn("feedback=Wrong Answer on sample 2", request.attempt_history[0])

    def test_problem_content_falls_back_to_raw_text_for_solver_material(self) -> None:
        store = FakeStore()
        solver_service = FakeSolverService()
        engine = WorkflowEngine(store, solver_service=solver_service)
        preferences = UserPreferences(submission_policy="review_required")
        task = TaskRun.new(mode="single", title="Demo", items=[TaskItem.new(make_problem("p-1", "A"))], preferences=preferences)

        engine.step_task(task, FakeClient())

        request = solver_service.requests[-1]
        self.assertTrue(request.material.statement.startswith("A + B"))
        self.assertTrue(any("Sample Input" in example for example in request.material.examples))

    def test_editor_missing_sets_blocking_issue(self) -> None:
        store = FakeStore()
        engine = WorkflowEngine(store)
        client = FakeClient()
        client.editor_present = False
        task = TaskRun.new(mode="single", title="Demo", items=[TaskItem.new(make_problem("p-1", "A"))], preferences=UserPreferences())
        item = task.items[0]
        item.status = "review_ready"
        attempt = AttemptRecord.new(task.task_id, item.item_id, 1, "conservative", "prompt", "code")
        store.save_attempt(attempt)
        item.last_attempt_id = attempt.attempt_id
        item.attempt_count = 1

        event = engine.submit_current(task, client)

        self.assertEqual(item.blocking_issue_kind, "editor_missing")
        self.assertEqual(item.current_stage, "paused")
        self.assertIn("未找到代码编辑器", event.message)

    def test_pause_and_cancel_write_explicit_stages(self) -> None:
        store = FakeStore()
        engine = WorkflowEngine(store)
        paused_task = TaskRun.new(
            mode="problem_set",
            title="Demo",
            items=[TaskItem.new(make_problem("p-1", "A")), TaskItem.new(make_problem("p-2", "B"))],
            preferences=UserPreferences(),
        )
        cancelled_task = TaskRun.new(
            mode="problem_set",
            title="Demo",
            items=[TaskItem.new(make_problem("p-1", "A")), TaskItem.new(make_problem("p-2", "B"))],
            preferences=UserPreferences(),
        )

        paused = engine.pause_task(paused_task)
        cancelled = engine.cancel_remaining(cancelled_task)

        self.assertEqual(paused.status, "paused")
        self.assertEqual(paused.items[0].current_stage, "paused")
        self.assertEqual(cancelled.task.status, "cancelled")
        self.assertEqual(cancelled.task.items[0].current_stage, "skipped")
        self.assertIn("已取消", cancelled.message)

    def test_problem_load_failure_sets_blocking_issue(self) -> None:
        store = FakeStore()
        solver_service = FakeSolverService()
        engine = WorkflowEngine(store, solver_service=solver_service)
        client = FakeClient()
        client.raise_on_open = True
        task = TaskRun.new(mode="single", title="Demo", items=[TaskItem.new(make_problem("p-1", "A"))], preferences=UserPreferences())

        with self.assertRaisesRegex(RuntimeError, "Problem content could not be loaded"):
            engine.step_task(task, client)

        item = task.items[0]
        self.assertEqual(item.blocking_issue_kind, "problem_load_failed")
        self.assertEqual(item.current_stage, "failed")
        self.assertIn("题面加载失败", task.last_error)


if __name__ == "__main__":
    unittest.main()
