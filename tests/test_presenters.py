from __future__ import annotations

import unittest

from app.state import AppState
from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from tui.presenters.center_panel_presenter import present_center_rows
from tui.presenters.hint_presenter import present_hint
from tui.presenters.modal_presenter import present_modal
from tui.presenters.right_panel_presenter import present_detail_body, present_right_rows
from tui.presenters.status_presenter import present_status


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
        state.data.problem_sets = [ProblemSetSummary(problem_set_id="set-1", name="One", url="https://example.com")]
        state.data.problem_cache = {
            "set-1": [
                ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a"),
                ProblemSummary(problem_id="p-2", label="B", title="Beta", url="https://example.com/b"),
            ]
        }
        state.selected_problems_by_set = {"set-1": {"p-2"}}
        rows = present_right_rows(state)
        self.assertEqual(rows, [])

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

    def test_queue_detail_shows_raw_queue_fields(self) -> None:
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
        self.assertIn("提交策略：人工确认后提交", body)
        self.assertIn("题目状态：等待确认", body)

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
        self.assertIn("API 配置", present_hint(state))
        state.modal_state = "preferences"
        self.assertIn("切换字段", present_hint(state))

    def test_center_panel_prefers_problem_set_cards_snapshot(self) -> None:
        state = AppState()
        state.center_view = "sets"
        state.data.problem_set_cards = [
            type(
                "ProblemSetCardModel",
                (),
                {
                    "problem_set_id": "set-9",
                    "display_title": "Card Nine",
                    "display_subtitle": "Course / Teacher",
                    "display_deadline": "Due soon",
                    "display_status": "Active",
                    "problem_count_label": "8 problems",
                    "selected": True,
                },
            )(),
        ]
        rows = present_center_rows(state)
        self.assertEqual(rows[0].row_id, "set-9")
        self.assertTrue(rows[0].prompt.startswith("[x]"))
        self.assertIn("Card Nine", rows[0].prompt)
        self.assertIn("截止", rows[0].prompt)

    def test_center_panel_prefers_problem_cards_snapshot(self) -> None:
        state = AppState()
        state.center_view = "problems"
        state.current_problem_set_id = "set-1"
        state.data.problem_cache["set-1"] = [
            ProblemSummary(problem_id="raw-1", label="R", title="Raw Title", url="https://example.com/raw"),
        ]
        state.data.problem_cards_by_set["set-1"] = [
            type("ProblemCardModel", (), {"problem_id": "snap-1", "label": "A", "display_title": "Snapshot Title", "display_status": "Accepted", "selected": True})(),
        ]
        rows = present_center_rows(state)
        self.assertEqual(rows[0].row_id, "snap-1")
        self.assertTrue(rows[0].prompt.startswith("[x]"))
        self.assertIn("Snapshot Title", rows[0].prompt)

    def test_review_selection_page_lists_final_scope(self) -> None:
        state = AppState()
        state.center_view = "review_selection"
        state.selected_sets.add("set-1")
        state.selected_problems_by_set = {"set-2": {"p-2"}}
        state.data.problem_set_cards = [
            type("ProblemSetCardModel", (), {"problem_set_id": "set-1", "display_title": "Set One"})(),
        ]
        state.data.problem_cards_by_set = {
            "set-2": [
                type("ProblemCardModel", (), {"problem_id": "p-2", "label": "B", "display_title": "Beta"})(),
            ]
        }
        rows = present_center_rows(state)
        self.assertEqual([row.row_id for row in rows[:2]], ["set:set-1", "problem:set-2:p-2"])

    def test_attempt_snapshot_can_drive_modes_and_detail(self) -> None:
        state = AppState()
        state.center_view = "attempts"
        state.data.attempts_for_current_item = [
            make_attempt(1, "int main(){return 0;}"),
        ]
        state.data.attempt_list_snapshot = type(
            "AttemptListSnapshot",
            (),
            {
                "attempts": [
                    type(
                        "AttemptView",
                        (),
                        {
                            "attempt_id": "attempt-1",
                            "version": 3,
                            "verdict": "Accepted",
                            "judge_feedback": "All tests passed",
                            "code": "int main(){return 7;}",
                            "prompt": "snapshot prompt",
                            "manually_edited": True,
                            "selected": True,
                        },
                    )(),
                ],
            },
        )()
        rows = present_right_rows(state)
        self.assertEqual([row.row_id for row in rows[:4]], ["mode-result", "mode-code", "mode-diff", "mode-prompt"])
        detail = present_detail_body(state)
        self.assertIn("版本：v3", detail)
        self.assertIn("通过", detail)

    def test_queue_snapshot_drives_queue_detail_and_rows(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.current_task = TaskRun.new(
            mode="single",
            title="Raw Demo",
            items=[TaskItem.new(ProblemSummary(problem_id="p-1", label="R", title="Raw Alpha", url="https://example.com/a"))],
            preferences=UserPreferences(submission_policy="review_required"),
        )
        state.queue.snapshot = type(
            "QueueSnapshot",
            (),
            {
                "title": "Snapshot Queue",
                "lifecycle": "paused",
                "summary": type("QueueSummary", (), {"accepted": 1, "failed": 0, "pending": 2, "running": 0})(),
                "current": type(
                    "CurrentRunState",
                    (),
                    {
                        "item_id": "item-1",
                        "problem_label": "A",
                        "problem_title": "Snapshot Alpha",
                        "stage_label": "Waiting Review",
                        "status": "paused",
                        "next_action_label": "submit_current",
                        "attempt_count": 2,
                    },
                )(),
                "available_actions": ["resume", "submit_current", "cancel"],
                "last_message": "Snapshot pause",
                "blocking_issue": type("BlockingIssue", (), {"title": "Needs Login", "detail": "Open PTA browser"})(),
                "items": [
                    type(
                        "QueueItemView",
                        (),
                        {
                            "item_id": "item-1",
                            "label": "A",
                            "title": "Snapshot Alpha",
                            "status_badge": "paused",
                            "stage_label": "Waiting Review",
                            "attempt_count": 2,
                        },
                    )(),
                ],
            },
        )()

        rows = present_center_rows(state)
        detail = present_detail_body(state)
        right_rows = present_right_rows(state)
        self.assertIn("Snapshot Alpha", rows[0].prompt)
        self.assertIn("可用操作：继续、提交当前版本、取消", detail)
        self.assertEqual(right_rows[0].row_id, "queue-lifecycle")

    def test_status_hint_and_modal_can_read_snapshot_fields(self) -> None:
        state = AppState()
        state.modal_state = "notice"
        state.ui.modal_payload = {}
        state.ui.health_snapshot = type(
            "HealthSnapshot",
            (),
            {
                "pta": type("PtaHealth", (), {"label": "PTA Ready", "state": "ready"})(),
                "api": type("ApiHealth", (), {"label": "API Ready", "state": "ready", "model": "gpt-x"})(),
            },
        )()
        state.ui.hint_snapshot = type("HintSnapshot", (), {"message": "Snapshot Hint"})()
        state.errors.ui_error = type("UiError", (), {"message": "Snapshot Error"})()

        modal = present_modal(state)
        self.assertEqual(present_status(state), "PTA PTA 已就绪  |  API API 已就绪  |  模型 gpt-x")
        self.assertEqual(present_hint(state), "Esc 关闭提示。")
        self.assertIsNotNone(modal)
        self.assertEqual(modal.body, "Snapshot Error")

    def test_booting_state_renders_loading_screen(self) -> None:
        state = AppState()
        state.startup_phase = "booting"
        rows = present_center_rows(state)
        self.assertEqual(rows[0].row_id, "startup-0")
        self.assertIn("正在启动", rows[0].prompt)

    def test_review_right_panel_exposes_actions_in_chinese(self) -> None:
        state = AppState()
        state.center_view = "review_selection"
        state.selected_sets.add("set-1")
        rows = present_right_rows(state)
        self.assertEqual([row.row_id for row in rows[:2]], ["review-prepare", "review-clear"])
        self.assertEqual(rows[0].prompt, "准备队列")


if __name__ == "__main__":
    unittest.main()
