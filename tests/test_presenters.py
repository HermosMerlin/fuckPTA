from __future__ import annotations

import unittest
from types import SimpleNamespace

from app.state import AppState
from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from domain.presentation import (
    ApiHealth,
    AttemptListSnapshot,
    AttemptView,
    BrowserHealth,
    CurrentRunState,
    HealthSnapshot,
    ProblemCardModel,
    ProblemSetCardModel,
    PtaHealth,
    QueueItemView,
    QueueSnapshot,
    QueueSummary,
    RuntimeHealth,
    UiError,
)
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


def make_health_snapshot(api_state: str = "ready", pta_state: str = "ready", runtime_state: str | None = None) -> HealthSnapshot:
    return HealthSnapshot(
        api=ApiHealth(state=api_state, label=f"API {api_state.title()}", detail="api detail", model="gpt-x"),
        pta=PtaHealth(state=pta_state, label=f"PTA {pta_state.title()}", detail="pta detail"),
        browser=BrowserHealth(state="hidden", label="Hidden Browser", detail="hidden"),
        runtime=RuntimeHealth(
            state=runtime_state or ("ready" if api_state == "ready" and pta_state == "ready" else "blocked"),
            label="Runtime",
            detail="runtime detail",
        ),
    )


def make_problem_set_summary(set_id: str, name: str) -> ProblemSetSummary:
    return ProblemSetSummary(
        problem_set_id=set_id,
        name=name,
        url=f"https://example.com/{set_id}",
        source="cache",
        course_name="Course",
        teacher_name="Teacher",
        deadline="2026-06-01T09:00:00",
        problem_count=3,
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
        problem_count_label="3 problems",
        course_name="Course",
        teacher_name="Teacher",
        deadline="2026-06-01T09:00:00",
        problem_count=3,
        status="active",
        url=f"https://example.com/{set_id}",
        selected=selected,
    )


def make_problem_card(problem_id: str, label: str, title: str, *, selected: bool = False) -> ProblemCardModel:
    return ProblemCardModel(
        problem_id=problem_id,
        label=label,
        raw_title=title,
        display_title=title,
        display_status="Accepted",
        status_badge="accepted",
        accepted=True,
        url=f"https://example.com/{problem_id}",
        row_index=0,
        selected=selected,
    )


def make_queue_snapshot(*, title: str = "Snapshot Queue", lifecycle: str = "paused") -> QueueSnapshot:
    return QueueSnapshot(
        task_id="task-1",
        lifecycle=lifecycle,
        title=title,
        summary=QueueSummary(total=1, accepted=0, failed=0, skipped=0, pending=0, running=1),
        current=CurrentRunState(
            item_id="item-1",
            problem_label="A",
            problem_title="Snapshot Problem",
            stage="generating",
            stage_label="Generating",
            status="running",
            next_action_label="resume",
            attempt_count=2,
        ),
        items=[
            QueueItemView(
                item_id="item-1",
                problem_id="p-1",
                label="A",
                title="Snapshot Problem",
                status="running",
                status_badge="Running",
                stage="generating",
                stage_label="Generating",
                next_action_label="resume",
                attempt_count=2,
                blocking_issue_kind="",
                is_current=True,
                accepted=False,
            )
        ],
        available_actions=["submit_current", "view_attempts"],
        last_message="queue message",
    )


def make_attempt_snapshot(*, version: int = 9, title: str = "Snapshot Attempt") -> AttemptListSnapshot:
    return AttemptListSnapshot(
        task_id="task-1",
        item_id="item-1",
        problem_label="A",
        problem_title=title,
        attempts=[
            AttemptView(
                attempt_id="attempt-9",
                version=version,
                solver_mode="focused",
                created_at="2026-05-20T12:00:00",
                verdict="Accepted",
                verdict_badge="accepted",
                judge_feedback="Accepted",
                edit_summary="",
                manually_edited=False,
                code="int main(){return 0;}",
                prompt="prompt",
                selected=True,
            )
        ],
        default_view="result",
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

    def test_home_prefers_queue_resume_when_snapshot_exists(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot()
        state.queue.snapshot = make_queue_snapshot()
        state.queue.lifecycle = "paused"

        panel = present_center_panel(state)

        self.assertEqual(panel.title, "继续上次任务")
        self.assertEqual([row.row_id for row in panel.rows], ["home-open-api", "home-open-login", "home-open-sets", "home-open-queue", "home-open-preferences"])
        self.assertEqual(panel.preferred_index, 3)

    def test_home_title_and_cta_follow_problem_set_cards_not_legacy_problem_sets(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot()
        state.data.problem_sets = [make_problem_set_summary("legacy-set", "Legacy Set")]

        panel = present_center_panel(state)
        self.assertEqual(panel.title, "准备工作区")
        self.assertIn("需先刷新", panel.rows[2].prompt)

        state.data.problem_set_cards = []
        panel = present_center_panel(state)
        self.assertEqual(panel.title, "进入题集列表")
        self.assertEqual(panel.rows[2].prompt, "题集列表")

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
        state.queue.snapshot = make_queue_snapshot()
        queue_panel = present_right_panel(state)
        self.assertIn("Snapshot Queue", queue_panel.detail_body)
        self.assertIn("队列：", queue_panel.status_body)

        state.center_view = "attempts"
        state.data.attempt_list_snapshot = make_attempt_snapshot()
        attempts_panel = present_right_panel(state)
        self.assertIn("当前页：尝试记录", attempts_panel.detail_body)
        self.assertIn("尝试：1", attempts_panel.status_body)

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
        state.data.problem_sets = [make_problem_set_summary("legacy-set", "Legacy Set")]
        state.data.problem_set_cards = [make_problem_set_card("set-9", "Card Nine", selected=True)]

        rows = present_center_rows(state)

        self.assertEqual(rows[0].row_id, "set-9")
        self.assertTrue(rows[0].prompt.startswith("[x]"))
        self.assertIn("Card Nine", rows[0].prompt)
        self.assertNotIn("Legacy Set", rows[0].prompt)

    def test_center_panel_prefers_problem_cards_snapshot(self) -> None:
        state = AppState()
        state.center_view = "problems"
        state.current_problem_set_id = "set-1"
        state.data.problem_cache["set-1"] = [ProblemSummary(problem_id="legacy-1", label="L", title="Legacy Title", url="https://example.com/legacy")]
        state.data.problem_cards_by_set["set-1"] = [make_problem_card("snap-1", "A", "Snapshot Title", selected=True)]

        rows = present_center_rows(state)

        self.assertEqual(rows[0].row_id, "snap-1")
        self.assertTrue(rows[0].prompt.startswith("[x]"))
        self.assertIn("Snapshot Title", rows[0].prompt)
        self.assertNotIn("Legacy Title", rows[0].prompt)

    def test_queue_rows_prefer_queue_snapshot_over_legacy_task(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.ui.health_snapshot = make_health_snapshot()
        state.queue.current_task = TaskRun.new(
            mode="single",
            title="Legacy Queue",
            items=[TaskItem.new(ProblemSummary(problem_id="p-1", label="A", title="Legacy Problem", url="https://example.com/a"))],
            preferences=UserPreferences(),
        )
        state.queue.snapshot = make_queue_snapshot()

        rows = present_center_rows(state)

        self.assertEqual(rows[0].row_id, "item-1")
        self.assertIn("Snapshot Problem", rows[0].prompt)
        self.assertNotIn("Legacy Problem", rows[0].prompt)

    def test_attempt_rows_prefer_attempt_snapshot_over_legacy_attempts(self) -> None:
        state = AppState()
        state.center_view = "attempts"
        state.data.attempts_for_current_item = [make_attempt(1, "legacy 1"), make_attempt(2, "legacy 2")]
        state.data.attempt_list_snapshot = make_attempt_snapshot(version=9)

        rows = present_center_rows(state)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].row_id, "attempt-9")
        self.assertIn("v9", rows[0].prompt)

    def test_status_hint_and_modal_can_read_snapshot_fields(self) -> None:
        state = AppState()
        state.modal_state = "notice"
        state.ui.modal_payload = {}
        state.ui.health_snapshot = make_health_snapshot()
        state.ui.hint_snapshot = {"message": "Snapshot Hint"}
        state.errors.ui_error = UiError(kind="error", title="Snapshot Title", detail="Snapshot Error")

        modal = present_modal(state)

        self.assertIn("PTA", present_status(state))
        self.assertIn("gpt-x", present_status(state))
        self.assertEqual(present_hint(state), "Enter 关闭提示，Esc 取消。")
        self.assertIsNotNone(modal)
        self.assertEqual(modal.title, "Snapshot Title")
        self.assertEqual(modal.body, "Snapshot Error")

    def test_status_ignores_root_level_health_snapshot_compat_shape(self) -> None:
        base = AppState()
        base.health.api_state = "missing"
        base.health.pta_session_state = "missing"
        base.health.model_name = "legacy-model"
        compat_state = SimpleNamespace(
            ui=SimpleNamespace(health_snapshot=None),
            health=base.health,
            health_snapshot=make_health_snapshot(),
        )

        status = present_status(compat_state)

        self.assertIn("legacy-model", status)
        self.assertNotIn("gpt-x", status)

    def test_hint_ignores_root_level_hint_snapshot_compat_shape(self) -> None:
        compat_state = SimpleNamespace(
            modal_state=None,
            onboarding=SimpleNamespace(active=False),
            startup_phase="ready",
            center_view="home",
            ui=SimpleNamespace(hint_snapshot=None, modal_payload={}, notice_content=""),
            errors=SimpleNamespace(refresh_error=""),
            hint_snapshot={"message": "Compat Hint"},
        )

        self.assertIn("↑↓ 选择", present_hint(compat_state))

    def test_modal_ignores_root_level_ui_error_compat_shape(self) -> None:
        compat_state = SimpleNamespace(
            modal_state="notice",
            center_view="home",
            ui=SimpleNamespace(notice_content="Real Notice", modal_payload={}),
            errors=SimpleNamespace(ui_error=None),
            ui_error=UiError(kind="compat", title="Compat", detail="Compat Error"),
        )

        modal = present_modal(compat_state)

        self.assertIsNotNone(modal)
        self.assertEqual(modal.body, "Real Notice")

    def test_loading_screen_ignores_legacy_problem_sets_when_snapshot_is_loading(self) -> None:
        state = AppState()
        state.startup_phase = "ready"
        state.health.api_state = "readable"
        state.health.pta_session_state = "readable"
        state.data.problem_sets = [make_problem_set_summary("legacy-set", "Legacy Set")]
        state.ui.health_snapshot = make_health_snapshot(api_state="checking", pta_state="checking", runtime_state="booting")

        rows = present_center_rows(state)

        self.assertEqual(rows[0].row_id, "startup-0")
        self.assertIn("正在启动", rows[0].prompt)

    def test_booting_state_renders_loading_screen(self) -> None:
        state = AppState()
        state.startup_phase = "booting"

        rows = present_center_rows(state)

        self.assertEqual(rows[0].row_id, "startup-0")
        self.assertIn("正在启动", rows[0].prompt)


if __name__ == "__main__":
    unittest.main()
