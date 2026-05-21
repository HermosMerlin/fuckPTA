from __future__ import annotations

import unittest
from types import SimpleNamespace

from app.state import AppState
from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from domain.presentation import ApiHealth, BrowserHealth, CurrentRunState, HealthSnapshot, ProblemSetCardModel, PtaHealth, QueueItemView, QueueSnapshot, QueueSummary, RuntimeHealth, UiError, build_problem_card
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


def make_task() -> TaskRun:
    problems = [
        ProblemSummary(problem_id="p-1", label="A", title="Alpha", url="https://example.com/a", problem_set_id="set-1"),
        ProblemSummary(problem_id="p-2", label="B", title="Beta", url="https://example.com/b", problem_set_id="set-1"),
        ProblemSummary(problem_id="p-3", label="C", title="Gamma", url="https://example.com/c", problem_set_id="set-2"),
    ]
    items = [TaskItem.new(problem) for problem in problems]
    items[0].status = "accepted"
    items[1].status = "review_ready"
    items[2].status = "wrong_answer"
    items[2].current_stage_label = "Generating"
    items[2].next_action_label = "resume"
    items[2].attempt_count = 2
    return TaskRun.new(mode="single", title="Demo", items=items, preferences=UserPreferences())


def make_queue_snapshot(current_index: int = 2, lifecycle: str = "paused") -> QueueSnapshot:
    items = [
        QueueItemView(
            item_id="item-1",
            problem_id="p-1",
            label="A",
            title="Alpha",
            status="accepted",
            status_badge="Accepted",
            stage="done",
            stage_label="Done",
            next_action_label="",
            attempt_count=1,
            blocking_issue_kind="",
            is_current=current_index == 0,
            accepted=True,
        ),
        QueueItemView(
            item_id="item-2",
            problem_id="p-2",
            label="B",
            title="Beta",
            status="review_ready",
            status_badge="Ready",
            stage="review_ready",
            stage_label="Ready",
            next_action_label="submit_current",
            attempt_count=1,
            blocking_issue_kind="",
            is_current=current_index == 1,
            accepted=False,
        ),
        QueueItemView(
            item_id="item-3",
            problem_id="p-3",
            label="C",
            title="Gamma",
            status="running",
            status_badge="Running",
            stage="generating",
            stage_label="Generating",
            next_action_label="resume",
            attempt_count=2,
            blocking_issue_kind="",
            is_current=current_index == 2,
            accepted=False,
        ),
    ]
    current_item = items[max(0, min(current_index, len(items) - 1))]
    return QueueSnapshot(
        task_id="task-1",
        lifecycle=lifecycle,
        title="Snapshot Queue",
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


class PresenterTests(unittest.TestCase):
    def test_home_uses_problem_set_cards_as_primary_list(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot()
        state.data.problem_set_cards = [
            make_problem_set_card("set-1", "Set One", selected=True),
            make_problem_set_card("set-2", "Set Two"),
        ]
        state.selected_sets.add("set-1")

        panel = present_center_panel(state)

        self.assertEqual(panel.title, "题单首页")
        self.assertEqual([row.row_id for row in panel.rows], ["set-1", "set-2"])
        self.assertIn("Set One", panel.rows[0].prompt)
        self.assertIn("[x]", panel.rows[0].prompt)
        self.assertIn("Space", panel.footer_summary)

    def test_home_without_ready_services_shows_empty_guidance(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot(api_state="missing", pta_state="missing")

        panel = present_center_panel(state)

        self.assertEqual(panel.rows[0].row_id, "home-empty")
        self.assertTrue(panel.rows[0].disabled)
        self.assertIn("API", panel.rows[0].prompt)

    def test_settings_page_only_keeps_api_and_login_entries(self) -> None:
        state = AppState()
        state.center_view = "preferences"

        panel = present_center_panel(state)
        modal = present_modal(state)

        self.assertEqual([row.row_id for row in panel.rows], ["settings-open-api", "settings-open-login", "settings-back"])
        self.assertIsNotNone(modal)
        self.assertEqual(modal.title, "设置")
        self.assertEqual(modal.input_ids, ())

    def test_queue_panel_lists_items_directly(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.current_task = make_task()
        state.queue.current_task.current_index = 2
        state.queue.snapshot = make_queue_snapshot()

        rows = present_center_rows(state)

        self.assertEqual([row.row_id for row in rows], ["queue-item:0", "queue-item:1", "queue-item:2"])
        self.assertIn("A Alpha", rows[0].prompt)
        self.assertIn("> C Gamma", rows[2].prompt)
        self.assertNotIn("Generating", rows[2].prompt)

    def test_queue_right_panel_shows_summary_and_ai_preview(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.lifecycle = "paused"
        state.ui.health_snapshot = make_health_snapshot()
        state.queue.current_task = make_task()
        state.queue.current_task.current_index = 2
        state.queue.snapshot = make_queue_snapshot()
        state.data.current_attempt_preview = "int main(){return 42;}"
        state.data.current_attempt_preview_item_id = state.queue.current_task.items[2].item_id

        panel = present_right_panel(state)

        self.assertEqual([row.row_id for row in panel.supplement_rows], ["queue-action-run"])
        self.assertEqual(panel.supplement_title, "快捷操作")
        self.assertIn("Space", panel.supplement_rows[0].prompt)
        self.assertIn("当前题目：C Gamma", panel.detail_body)
        self.assertIn("AI 生成片段", panel.detail_body)
        self.assertIn("return 42", panel.detail_body)
        self.assertIn("进度：1/3 通过", panel.status_body)
        self.assertIn("1 未过", panel.status_body)

    def test_problem_card_does_not_render_partial_accepted_as_accepted(self) -> None:
        for status_text in ("Partially Accepted", "Not Accepted", "部分正确", "未通过"):
            with self.subTest(status_text=status_text):
                problem = ProblemSummary(
                    problem_id="p-1",
                    label="A",
                    title="Alpha",
                    url="https://example.com/p-1",
                    status_text=status_text,
                    accepted=False,
                )

                card = build_problem_card(problem)

                self.assertEqual(card.status_badge, "wrong_answer")
                self.assertEqual(card.display_status, "Wrong Answer")

    def test_queue_right_panel_uses_live_progress_while_worker_active(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.lifecycle = "running"
        state.queue.worker_active = True
        state.ui.health_snapshot = make_health_snapshot()
        task = make_task()
        task.current_index = 2
        task.items[2].status = "accepted"
        state.queue.current_task = task
        state.queue.snapshot = make_queue_snapshot()

        panel = present_right_panel(state)

        self.assertIn("进度：2/3 通过", panel.status_body)
        self.assertIn("0 未过", panel.status_body)

    def test_queue_right_panel_shows_submit_action_for_review_ready_item(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.lifecycle = "paused"
        state.queue.current_task = make_task()
        state.queue.current_task.current_index = 1
        state.queue.current_task.items[1].last_attempt_id = "attempt-ready"

        panel = present_right_panel(state)

        self.assertEqual([row.row_id for row in panel.supplement_rows], ["queue-action-submit"])
        center_panel = present_center_panel(state)
        self.assertIn("提交当前版本", center_panel.footer_summary)

    def test_queue_guidance_prefers_live_ready_lifecycle_over_stale_snapshot(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.lifecycle = "ready"
        state.queue.current_task = make_task()
        state.queue.snapshot = make_queue_snapshot(lifecycle="queued")

        center_panel = present_center_panel(state)
        right_panel = present_right_panel(state)

        self.assertIn("Space 开始队列", center_panel.footer_summary)
        self.assertEqual([row.row_id for row in right_panel.supplement_rows], ["queue-action-start"])
        self.assertIn("队列：就绪", right_panel.status_body)

    def test_queue_right_panel_prefers_selected_task_item_over_stale_snapshot(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.current_task = make_task()
        state.queue.current_task.current_index = 2
        state.queue.snapshot = make_queue_snapshot(current_index=1)

        panel = present_right_panel(state)

        self.assertIn("当前题目：C Gamma", panel.detail_body)
        self.assertNotIn("当前题目：B Problem 2", panel.detail_body)
        self.assertEqual([row.row_id for row in panel.supplement_rows], ["queue-action-run"])

    def test_queue_right_panel_does_not_show_stale_attempt_preview(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.current_task = make_task()
        state.queue.current_task.current_index = 2
        state.data.current_attempt_preview = "stale code from another item"
        state.data.current_attempt_preview_item_id = state.queue.current_task.items[1].item_id
        state.data.current_attempt_preview_attempt_id = "attempt-other"

        panel = present_right_panel(state)

        self.assertNotIn("stale code from another item", panel.detail_body)

    def test_queue_right_panel_does_not_show_stale_attempt_list_preview(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.current_task = make_task()
        state.queue.current_task.current_index = 0
        stale_attempt = make_attempt(1, "STALE_OTHER_ITEM_CODE")
        stale_attempt.item_id = state.queue.current_task.items[2].item_id
        state.data.current_attempt_preview = ""
        state.data.current_attempt_preview_item_id = state.queue.current_task.items[0].item_id
        state.data.current_attempt_preview_attempt_id = ""
        state.data.attempts_for_current_item = [stale_attempt]

        panel = present_right_panel(state)

        self.assertNotIn("STALE_OTHER_ITEM_CODE", panel.detail_body)

    def test_right_panel_home_is_information_only(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot(api_state="missing", pta_state="missing")

        rows = present_right_rows(state)
        panel = present_right_panel(state)

        self.assertEqual(rows, [])
        self.assertIn("步骤 1", panel.detail_body)
        self.assertIn("按 P 打开设置", panel.status_body)

    def test_hint_matches_new_home_and_queue_contract(self) -> None:
        state = AppState()
        self.assertIn("Space 开始执行", present_hint(state))

        state.center_view = "queue"
        state.queue.lifecycle = "paused"
        self.assertIn("Space 继续队列", present_hint(state))
        self.assertIn("X 暂停", present_hint(state))

        state.queue.lifecycle = "ready"
        self.assertIn("Space 开始队列", present_hint(state))

        state.center_view = "preferences"
        self.assertIn("Enter 打开", present_hint(state))

    def test_status_and_modal_still_read_snapshot_fields(self) -> None:
        state = AppState()
        state.modal_state = "notice"
        state.ui.modal_payload = {}
        state.ui.health_snapshot = make_health_snapshot()
        state.errors.ui_error = UiError(kind="error", title="Snapshot Title", detail="Snapshot Error")

        modal = present_modal(state)

        self.assertIn("PTA", present_status(state))
        self.assertIn("模型", present_status(state))
        self.assertIn("gpt-x", present_status(state))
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

        self.assertIn("Space", present_hint(compat_state))

    def test_loading_screen_still_renders_startup_progress(self) -> None:
        state = AppState()
        state.startup_phase = "booting"

        rows = present_center_rows(state)
        detail = present_detail_body(state)

        self.assertEqual(rows[0].row_id, "startup-0")
        self.assertIn("正在启动", rows[0].prompt)
        self.assertIn("正在启动", detail)


if __name__ == "__main__":
    unittest.main()
