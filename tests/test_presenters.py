from __future__ import annotations

import unittest

from app.state import AppState
from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from tui.presenters.center_panel_presenter import present_center_rows
from tui.presenters.hint_presenter import present_hint
from tui.presenters.right_panel_presenter import present_detail_body, present_right_rows


def make_attempt(version: int, code: str, result_kind: str = "wrong_answer") -> AttemptRecord:
    attempt = AttemptRecord.new(
        task_id="task-1",
        item_id="item-1",
        version=version,
        solver_mode="conservative",
        prompt=f"prompt {version}",
        code=code,
    )
    attempt.submission_result = SubmissionResult(
        kind=result_kind,
        raw_text=result_kind,
        summary=result_kind,
        accepted=result_kind == "accepted",
    )
    attempt.judge_feedback = result_kind
    return attempt


class PresenterTests(unittest.TestCase):
    def test_center_panel_renders_attempt_rows(self) -> None:
        state = AppState()
        state.center_view = "attempts"
        state.data.attempts_for_current_item = [
            make_attempt(1, "int main(){return 0;}"),
            make_attempt(2, "int main(){return 1;}"),
        ]
        state.set_center_index("attempts", 1)
        rows = present_center_rows(state)
        self.assertIn("v2", rows[1].prompt)

    def test_right_panel_lists_selected_subset(self) -> None:
        state = AppState()
        state.right_panel_mode = "task_list"
        state.data.problem_sets = [ProblemSetSummary(problem_set_id="set-1", name="One", url="https://example.com")]
        state.data.problem_cache = {
            "set-1": [
                ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a"),
                ProblemSummary(problem_id="p-2", label="B", title="Beta", url="https://example.com/b"),
            ]
        }
        state.selected_problems_by_set = {"set-1": {"p-2"}}
        rows = present_right_rows(state)
        self.assertEqual([row.row_id for row in rows], ["p-2"])

    def test_attempt_right_panel_lists_modes(self) -> None:
        state = AppState()
        state.center_view = "attempts"
        state.data.attempts_for_current_item = [
            make_attempt(1, "int main(){return 0;}"),
            make_attempt(2, "int main(){return 1;}"),
        ]
        rows = present_right_rows(state)
        self.assertEqual([row.row_id for row in rows[:4]], ["mode-result", "mode-code", "mode-diff", "mode-prompt"])

    def test_attempt_detail_modes_render_code_and_diff(self) -> None:
        state = AppState()
        state.center_view = "attempts"
        state.data.attempts_for_current_item = [
            make_attempt(1, "int main(){return 0;}"),
            make_attempt(2, "int main(){return 1;}"),
        ]
        state.set_center_index("attempts", 1)

        state.ui.attempt_detail_mode = "code"
        self.assertIn("return 1", present_detail_body(state))

        state.ui.attempt_detail_mode = "diff"
        diff = present_detail_body(state)
        self.assertIn("v1", diff)
        self.assertIn("v2", diff)

    def test_queue_detail_shows_review_status(self) -> None:
        state = AppState()
        state.center_view = "queue"
        task = TaskRun.new(
            mode="single",
            title="Demo",
            items=[TaskItem.new(ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a"))],
            preferences=UserPreferences(submission_policy="review_required"),
        )
        task.items[0].status = "review_ready"
        task.items[0].last_attempt_id = "attempt-1"
        state.queue.current_task = task
        body = present_detail_body(state)
        self.assertIn("waiting for review before submit", body)

    def test_onboarding_rows_use_live_preferences(self) -> None:
        state = AppState()
        state.center_view = "onboarding"
        state.onboarding.step = "api_config"
        state.preferences = UserPreferences(solver_profile="balanced", queue_concurrency=3)
        state.sync_onboarding_preferences()
        rows = present_center_rows(state)
        self.assertIn("balanced", rows[1].prompt)
        self.assertIn("3", rows[2].prompt)

    def test_hint_changes_for_onboarding_and_modal(self) -> None:
        state = AppState()
        state.center_view = "onboarding"
        state.onboarding.step = "api_config"
        self.assertIn("API configuration", present_hint(state))
        state.modal_state = "preferences"
        self.assertIn("switch fields", present_hint(state))


if __name__ == "__main__":
    unittest.main()
