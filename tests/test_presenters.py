from __future__ import annotations

import unittest

from app.state import AppState
from app_models import AttemptRecord, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from domain.presentation import ApiHealth, BrowserHealth, HealthSnapshot, PtaHealth, RuntimeHealth
from tui.presenters.center_panel_presenter import present_center_panel, present_center_rows
from tui.presenters.hint_presenter import present_hint
from tui.presenters.modal_presenter import present_modal
from tui.presenters.right_panel_presenter import present_detail_body, present_right_panel, present_right_rows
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


def make_health_snapshot(api_state: str = "ready", pta_state: str = "ready") -> HealthSnapshot:
    return HealthSnapshot(
        api=ApiHealth(state=api_state, label=f"API {api_state.title()}", detail="api detail", model="gpt-x"),
        pta=PtaHealth(state=pta_state, label=f"PTA {pta_state.title()}", detail="pta detail"),
        browser=BrowserHealth(state="hidden", label="Hidden Browser", detail="hidden"),
        runtime=RuntimeHealth(
            state="ready" if api_state == "ready" and pta_state == "ready" else "blocked",
            label="Runtime",
            detail="runtime detail",
        ),
    )


class PresenterTests(unittest.TestCase):
    def test_home_without_api_shows_page_menu(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot(api_state="missing", pta_state="missing")

        panel = present_center_panel(state)

        self.assertEqual(panel.title, "先配置 API")
        self.assertEqual([row.row_id for row in panel.rows], ["home-open-api", "home-open-login", "home-open-sets", "home-open-preferences"])
        self.assertEqual(panel.preferred_index, 0)
        self.assertIn("API 配置", panel.rows[0].prompt)

    def test_home_without_pta_prefers_login(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot(api_state="ready", pta_state="missing")

        panel = present_center_panel(state)

        self.assertEqual(panel.title, "先登录 PTA")
        self.assertEqual(panel.preferred_index, 1)

    def test_home_prefers_queue_resume_when_task_exists(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot()
        state.queue.current_task = TaskRun.new(
            mode="single",
            title="Resume Me",
            items=[TaskItem.new(ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a"))],
            preferences=UserPreferences(),
        )
        state.queue.lifecycle = "paused"

        panel = present_center_panel(state)

        self.assertEqual(panel.title, "继续上次任务")
        self.assertEqual([row.row_id for row in panel.rows], ["home-open-api", "home-open-login", "home-open-sets", "home-open-queue", "home-open-preferences"])
        self.assertEqual(panel.preferred_index, 3)

    def test_api_config_page_exposes_inputs(self) -> None:
        state = AppState()
        state.center_view = "api_config"

        panel = present_modal(state)

        self.assertIsNotNone(panel)
        self.assertEqual(panel.title, "API 配置")
        self.assertEqual(panel.input_ids, ("api-key-input", "solver-profile-input", "queue-concurrency-input"))

    def test_preferences_page_exposes_inputs(self) -> None:
        state = AppState()
        state.center_view = "preferences"

        panel = present_modal(state)

        self.assertIsNotNone(panel)
        self.assertEqual(panel.input_ids, ("solver-profile-input", "queue-concurrency-input"))

    def test_right_panel_is_information_only(self) -> None:
        state = AppState()
        state.center_view = "queue"

        rows = present_right_rows(state)
        detail = present_detail_body(state)

        self.assertEqual(rows, [])
        self.assertIn("当前页：队列", detail)
        self.assertIn("仅显示队列运行摘要。", detail)

    def test_attempt_panel_is_information_only(self) -> None:
        state = AppState()
        state.center_view = "attempts"
        state.data.attempts_for_current_item = [
            make_attempt(1, "int main(){return 0;}"),
            make_attempt(2, "int main(){return 1;}"),
        ]
        state.set_center_index("attempts", 1)

        self.assertEqual(present_right_rows(state), [])
        self.assertIn("当前页：尝试记录", present_detail_body(state))
        self.assertNotIn("return 1", present_detail_body(state))

    def test_right_panel_is_non_empty_for_core_pages(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot(api_state="missing", pta_state="missing")

        home_panel = present_right_panel(state)
        self.assertIn("当前页：首页", home_panel.detail_body)
        self.assertIn("API：", home_panel.status_body)

        state.center_view = "api_config"
        api_panel = present_right_panel(state)
        self.assertIn("当前页：API 配置", api_panel.detail_body)
        self.assertIn("模型：gpt-x", api_panel.status_body)

        state.center_view = "pta_login"
        login_panel = present_right_panel(state)
        self.assertIn("当前页：PTA 登录", login_panel.detail_body)
        self.assertIn("提示：pta detail", login_panel.status_body)

        state.center_view = "sets"
        sets_panel = present_right_panel(state)
        self.assertIn("当前页：题集列表", sets_panel.detail_body)
        self.assertIn("已选：0", sets_panel.status_body)

        state.center_view = "problems"
        state.current_problem_set_id = "set-1"
        problems_panel = present_right_panel(state)
        self.assertIn("当前页：题目列表", problems_panel.detail_body)
        self.assertIn("已选：0", problems_panel.status_body)

        state.center_view = "queue"
        queue_panel = present_right_panel(state)
        self.assertIn("当前页：队列", queue_panel.detail_body)
        self.assertIn("队列：空闲", queue_panel.status_body)

        state.center_view = "attempts"
        attempts_panel = present_right_panel(state)
        self.assertIn("当前页：尝试记录", attempts_panel.detail_body)
        self.assertIn("尝试：0", attempts_panel.status_body)

    def test_hint_changes_for_home_and_notice(self) -> None:
        state = AppState()
        self.assertIn("↑↓ 选择", present_hint(state))
        state.center_view = "preferences"
        self.assertIn("Enter 编辑字段", present_hint(state))
        state.center_view = "home"
        state.modal_state = "notice"
        state.ui.modal_payload = {"title": "提示", "body": "内容"}
        self.assertEqual(present_hint(state), "Enter 关闭提示，Esc 取消。")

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

    def test_center_panel_prefers_problem_cards_snapshot(self) -> None:
        state = AppState()
        state.center_view = "problems"
        state.current_problem_set_id = "set-1"
        state.data.problem_cards_by_set["set-1"] = [
            type("ProblemCardModel", (), {"problem_id": "snap-1", "label": "A", "display_title": "Snapshot Title", "display_status": "Accepted", "selected": True})(),
        ]
        rows = present_center_rows(state)
        self.assertEqual(rows[0].row_id, "snap-1")
        self.assertTrue(rows[0].prompt.startswith("[x]"))
        self.assertIn("Snapshot Title", rows[0].prompt)

    def test_status_hint_and_modal_can_read_snapshot_fields(self) -> None:
        state = AppState()
        state.modal_state = "notice"
        state.ui.modal_payload = {}
        state.ui.health_snapshot = make_health_snapshot()
        state.ui.hint_snapshot = type("HintSnapshot", (), {"message": "Snapshot Hint"})()
        state.errors.ui_error = type("UiError", (), {"message": "Snapshot Error"})()

        modal = present_modal(state)
        self.assertIn("PTA", present_status(state))
        self.assertIn("gpt-x", present_status(state))
        self.assertEqual(present_hint(state), "Enter 关闭提示，Esc 取消。")
        self.assertIsNotNone(modal)
        self.assertEqual(modal.body, "Snapshot Error")

    def test_booting_state_renders_loading_screen(self) -> None:
        state = AppState()
        state.startup_phase = "booting"
        rows = present_center_rows(state)
        self.assertEqual(rows[0].row_id, "startup-0")
        self.assertIn("正在启动", rows[0].prompt)


if __name__ == "__main__":
    unittest.main()
