from __future__ import annotations

import unittest

from app_models import AttemptRecord, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from domain.ai_models import ProblemMaterial, SolverResponse
from pta_models import ProblemContent
from workflow import WorkflowEngine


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
            content="Read two integers and output their sum.",
            url="https://example.com/problem",
            raw_text="Read two integers and output their sum. raw",
        )

    def find_code_editor_and_fill(self, code: str) -> bool:
        return True

    def find_and_click_submit(self) -> bool:
        return True

    def get_submit_result(self) -> str:
        return "Wrong Answer on sample 2"

    def open_problem_url(self, url: str) -> None:
        return None

    def get_problem_content(self) -> ProblemContent:
        return self.problem_content


class FakeSolverService:
    def __init__(self) -> None:
        self.requests = []

    def build_problem_material(self, *, title: str, content: str, raw_text: str = "") -> ProblemMaterial:
        return ProblemMaterial(title=title, statement=content or raw_text, raw_text=raw_text)

    def solve(self, request) -> SolverResponse:
        self.requests.append(request)
        return SolverResponse(prompt="prompt", code="int main(){return 0;}")


def make_problem(problem_id: str, label: str) -> ProblemSummary:
    return ProblemSummary(problem_id=problem_id, label=label, title=f"Problem {label}", url=f"https://example.com/{problem_id}")


class WorkflowEngineTests(unittest.TestCase):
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
        self.assertEqual(first_item.last_result.kind, "wrong_answer")
        self.assertEqual(attempt.judge_feedback, "Wrong Answer on sample 2")

    def test_step_task_uses_solver_service_and_saves_problem_snapshots(self) -> None:
        store = FakeStore()
        solver_service = FakeSolverService()
        engine = WorkflowEngine(store, solver_service=solver_service)
        preferences = UserPreferences(submission_policy="review_required", solver_profile="focused")
        task = TaskRun.new(mode="single", title="Demo", items=[TaskItem.new(make_problem("p-1", "A"))], preferences=preferences)

        event = engine.step_task(task, FakeClient())

        self.assertTrue(event.requires_review)
        self.assertEqual(task.items[0].problem.content_snapshot, "Read two integers and output their sum.")
        self.assertEqual(task.items[0].problem.raw_content_snapshot, "Read two integers and output their sum. raw")
        request = solver_service.requests[0]
        self.assertEqual(request.solver_profile, "focused")
        self.assertTrue(request.require_no_comments)

    def test_retry_generation_passes_previous_feedback_back_to_solver(self) -> None:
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
        )
        previous.submission_result = SubmissionResult(
            kind="wrong_answer",
            raw_text="Wrong Answer",
            summary="Wrong Answer",
            accepted=False,
        )
        store.save_attempt(previous)
        item.last_attempt_id = previous.attempt_id
        item.attempt_count = 1

        engine.step_task(task, FakeClient())

        request = solver_service.requests[-1]
        self.assertEqual(request.previous_code, "int main(){return 0;}")
        self.assertEqual(request.judge_feedback, "Wrong Answer")
        self.assertTrue(request.require_no_comments)
        self.assertEqual(request.solver_profile, "focused")


if __name__ == "__main__":
    unittest.main()
