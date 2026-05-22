from __future__ import annotations

from collections.abc import Callable
import unittest
from types import SimpleNamespace
from typing import cast

from app.state import AppState
from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, SubmissionResult, TaskItem, TaskRun, UserPreferences
from domain.presentation import ApiHealth, BrowserHealth, CurrentRunState, HealthSnapshot, ProblemSetCardModel, PtaHealth, QueueItemView, QueueSnapshot, QueueSummary, RuntimeHealth, UiError, build_problem_set_card, normalize_problem_set_title, status_badge
from rich.cells import cell_len
from rich.text import Text
from tui.presenters import center_panel_presenter, hint_presenter, modal_presenter, status_presenter
from tui.presenters.right_panel_presenter import STATUS_CARD_WIDTH, present_detail_body, present_right_panel, present_right_rows
from tui.view_models import CenterPanelViewModel, ListRow, ModalViewModel, StyledPrompt


present_center_panel = cast(Callable[[object], CenterPanelViewModel], center_panel_presenter.present_center_panel)
present_center_rows = cast(Callable[[object], list[ListRow]], center_panel_presenter.present_center_rows)
present_hint = cast(Callable[[object], str], hint_presenter.present_hint)
present_modal = cast(Callable[[object], ModalViewModel | None], modal_presenter.present_modal)
present_status = cast(Callable[[object], str], status_presenter.present_status)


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
    pta_label = "" if pta_state == "ready" else f"PTA {pta_state.title()}"
    return HealthSnapshot(
        api=ApiHealth(state=api_state, label=f"API {api_state.title()}", detail="api detail", model="gpt-x"),
        pta=PtaHealth(state=pta_state, label=pta_label, detail="pta detail"),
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
        self.assertTrue(panel.rows[0].prompt.startswith("[x]"))
        self.assertNotIn("☑", panel.rows[0].prompt)
        self.assertIn("Space", panel.footer_summary)
        self.assertNotIn("P 设置", panel.footer_summary)

    def test_home_problem_set_rows_use_compact_metadata(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot()
        state.data.problem_set_cards = [make_problem_set_card("set-1", "Set One")]

        panel = present_center_panel(state)

        prompt = panel.rows[0].prompt
        self.assertEqual(panel.rows[0].row_id, "set-1")
        self.assertIn("Set One", prompt)
        self.assertIn("未交", prompt)
        self.assertRegex(prompt, r"余\d+天")
        self.assertNotIn("D:", prompt)
        self.assertNotIn("P:", prompt)
        self.assertNotIn("3题", prompt)
        self.assertNotIn("3 题", prompt)
        self.assertNotIn("Course / Teacher", prompt)
        self.assertNotIn("\n", prompt)
        self.assertLessEqual(len(prompt), 86)
        self.assertLess(prompt.index("Set One"), prompt.index("未交"))

    def test_problem_set_title_normalization_strips_date_prefix_and_punctuation_only(self) -> None:
        self.assertEqual(normalize_problem_set_title("2026.05：第1、2次练习（基础）－补题"), "第1.2次练习(基础)-补题")
        self.assertEqual(normalize_problem_set_title("2025秋《C语言基础》：综合复习题集"), "2025秋《C语言基础》:综合复习题集")

    def test_home_problem_set_row_uses_explicit_deadline_and_aligns_visual_tags(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot()
        copied_row = "D:余4天    P:未交   0题  2025秋《C语言基础》：综合复习题集  关闭时间:2026-12-31 已开放 成都大学 Tina"
        state.data.problem_set_cards = [
            build_problem_set_card(
                ProblemSetSummary(
                    problem_set_id="set-1",
                    name=copied_row,
                    url="https://example.com/set-1",
                    deadline="D:余4天",
                    problem_count=0,
                    status="active",
                )
            )
        ]

        panel = present_center_panel(state)

        prompt = panel.rows[0].prompt
        self.assertIsInstance(prompt, StyledPrompt)
        styled_prompt = cast(StyledPrompt, prompt)
        visual = cast(Text, styled_prompt.visual)
        self.assertEqual(visual.plain, str(styled_prompt))
        self.assertEqual(cell_len(visual.plain), center_panel_presenter.PROBLEM_SET_ROW_LIMIT)
        self.assertLessEqual(cell_len(str(styled_prompt)), center_panel_presenter.PROBLEM_SET_ROW_LIMIT)
        self.assertIn("2025秋《C语言基础》:综合复习题集", styled_prompt)
        self.assertIn("未交", styled_prompt)
        self.assertRegex(styled_prompt, r"[余逾]\d+天")
        self.assertNotIn("余4天", styled_prompt)
        self.assertNotIn("0题", styled_prompt)
        self.assertTrue(visual.plain.rstrip().endswith("天"))
        self.assertFalse(any("on #" in str(span.style) for span in visual.spans))

    def test_home_raw_problem_set_summary_recomputes_copied_row_deadline(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot()
        copied_row = "D:余4天    P:未交   0题  2025秋《C语言基础》：综合复习题集  关闭时间:2026-12-31 已开放 成都大学 Tina"
        state.data.problem_set_cards = [
            ProblemSetSummary(
                problem_set_id="set-1",
                name=copied_row,
                url="https://example.com/set-1",
                deadline="D:余4天",
                problem_count=0,
                status="active",
            )
        ]

        panel = present_center_panel(state)

        prompt = panel.rows[0].prompt
        self.assertIsInstance(prompt, StyledPrompt)
        styled_prompt = cast(StyledPrompt, prompt)
        visual = cast(Text, styled_prompt.visual)
        self.assertEqual(visual.plain, str(styled_prompt))
        self.assertEqual(cell_len(visual.plain), center_panel_presenter.PROBLEM_SET_ROW_LIMIT)
        self.assertIn("2025秋《C语言基础》:综合复习题集", styled_prompt)
        self.assertIn("未交", styled_prompt)
        self.assertRegex(styled_prompt, r"[余逾]\d+天")
        self.assertNotIn("余4天", styled_prompt)
        self.assertNotIn("0题", styled_prompt)
        self.assertTrue(visual.plain.rstrip().endswith("天"))

    def test_home_problem_set_rows_sort_card_snapshots_by_urgency(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot()
        done = make_problem_set_card("done", "Done")
        done.status = "accepted"
        done.display_status = "Accepted"
        done.deadline_sort_key = "2099-01-01T09:00:00"
        soon = make_problem_set_card("soon", "Soon")
        soon.deadline_sort_key = "2098-01-01T09:00:00"
        none = make_problem_set_card("none", "No Deadline")
        none.deadline_state = "none"
        none.display_deadline = "No deadline"
        state.data.problem_set_cards = [none, done, soon]

        panel = present_center_panel(state)

        self.assertEqual([row.row_id for row in panel.rows], ["soon", "none", "done"])
        self.assertLess(panel.rows[0].prompt.index("Soon"), panel.rows[0].prompt.index("未交"))

    def test_home_without_ready_services_shows_empty_guidance(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot(api_state="missing", pta_state="missing")

        panel = present_center_panel(state)

        self.assertEqual(panel.rows[0].row_id, "home-empty")
        self.assertTrue(panel.rows[0].disabled)
        self.assertIn("API", panel.rows[0].prompt)

    def test_api_and_pta_modals_render_minimal_controls(self) -> None:
        state = AppState()
        state.modal_state = "api_config"
        state.ui.modal_payload = {"title": "API 设置", "body": "只编辑 API。"}

        api_modal = present_modal(state)

        self.assertIsNotNone(api_modal)
        assert api_modal is not None
        self.assertTrue(api_modal.show_api_key_input)
        self.assertFalse(api_modal.show_solver_profile_input)
        self.assertFalse(api_modal.show_queue_concurrency_input)
        self.assertEqual(api_modal.input_ids, ("api-key-input",))
        self.assertIn("API", api_modal.body)
        self.assertNotIn("求解", api_modal.body)
        self.assertNotIn("并发", api_modal.body)
        self.assertIn("Enter 保存", api_modal.hint)

        state.modal_state = "pta_login"
        state.ui.modal_payload = {"title": "PTA 登录", "body": "按 Enter 打开浏览器。", "confirm_action": "auth.open_manual_login.requested"}

        pta_modal = present_modal(state)

        self.assertIsNotNone(pta_modal)
        assert pta_modal is not None
        self.assertFalse(pta_modal.show_api_key_input)
        self.assertIn("打开浏览器", pta_modal.body)
        self.assertIn("Enter 确认", pta_modal.hint)

    def test_api_modal_default_copy_mentions_deepseek(self) -> None:
        state = AppState()
        state.modal_state = "api_config"

        api_modal = present_modal(state)

        self.assertIsNotNone(api_modal)
        assert api_modal is not None
        self.assertIn("DeepSeek", api_modal.body)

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
        queue_prompt = rows[2].prompt
        assert isinstance(queue_prompt, StyledPrompt)
        status_styles = [str(span.style) for span in cast(Text, queue_prompt.visual).spans]
        self.assertTrue(any("#ddb384" in style for style in status_styles))

    def test_queue_running_status_animates_from_status_animation_index(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.current_task = make_task()
        state.queue.current_task.current_index = 2
        state.queue.current_task.items[2].status = "running"

        state.status_animation_index = 0
        first_rows = present_center_rows(state)
        state.status_animation_index = 1
        second_rows = present_center_rows(state)

        self.assertEqual(first_rows[2].row_id, "queue-item:2")
        self.assertEqual(second_rows[2].row_id, "queue-item:2")
        self.assertIn("| 运行中", first_rows[2].prompt)
        self.assertIn("/ 运行中", second_rows[2].prompt)
        self.assertNotEqual(first_rows[2].prompt, second_rows[2].prompt)

    def test_queue_right_panel_shows_execution_status(self) -> None:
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

        self.assertEqual(
            [row.row_id for row in panel.supplement_rows],
            [
                "queue-status",
                "queue-current",
                "queue-stage",
                "queue-progress",
                "queue-next-action",
            ],
        )
        self.assertTrue(all(row.disabled for row in panel.supplement_rows))
        self.assertEqual(panel.supplement_title, "执行状态")
        self.assertEqual(panel.detail_title, "当前任务")
        self.assertIn("当前：C Gamma", panel.detail_body)
        self.assertIn("状态：答案错误", panel.detail_body)
        self.assertEqual(panel.status_title, "队列概览")
        self.assertIn("进度：", panel.status_body)
        self.assertNotIn("right-pta-status", [row.row_id for row in panel.supplement_rows])
        self.assertNotIn("AI 生成片段", panel.detail_body)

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

                label, badge = status_badge(problem.status_text, accepted=problem.accepted, status_text=problem.status_text)

                self.assertEqual(badge, "wrong_answer")
                self.assertEqual(label, "Wrong Answer")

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

        self.assertEqual(panel.status_title, "队列概览")
        self.assertIn("进度：", panel.status_body)
        self.assertIn("通过", panel.status_body)

    def test_queue_right_panel_shows_submit_action_for_review_ready_item(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.lifecycle = "paused"
        state.queue.current_task = make_task()
        state.queue.current_task.current_index = 1
        state.queue.current_task.items[1].last_attempt_id = "attempt-ready"

        panel = present_right_panel(state)

        self.assertEqual(panel.supplement_rows[0].row_id, "queue-status")
        self.assertNotIn("queue-action-submit", [row.row_id for row in panel.supplement_rows])
        self.assertIn("下一步：提交当前版本", panel.detail_body)
        center_panel = present_center_panel(state)
        self.assertIn("提交当前版本", center_panel.footer_summary)
        self.assertNotIn("Space/S", center_panel.footer_summary)
        self.assertNotIn("或 S", center_panel.step_subtitle)

    def test_queue_guidance_prefers_live_ready_lifecycle_over_stale_snapshot(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.lifecycle = "ready"
        state.queue.current_task = make_task()
        state.queue.snapshot = make_queue_snapshot(lifecycle="queued")

        center_panel = present_center_panel(state)
        right_panel = present_right_panel(state)

        self.assertIn("Space 开始队列", center_panel.footer_summary)
        self.assertEqual(right_panel.supplement_rows[0].row_id, "queue-status")
        self.assertIn("队列：就绪", right_panel.status_body)

    def test_queue_right_panel_prefers_selected_task_item_over_stale_snapshot(self) -> None:
        state = AppState()
        state.center_view = "queue"
        state.queue.current_task = make_task()
        state.queue.current_task.current_index = 2
        state.queue.snapshot = make_queue_snapshot(current_index=1)

        panel = present_right_panel(state)

        self.assertIn("当前：C Gamma", panel.detail_body)
        self.assertNotIn("当前：B Problem 2", panel.detail_body)
        self.assertEqual(panel.supplement_rows[0].row_id, "queue-status")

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

    def test_right_panel_home_returns_global_controls(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot(api_state="missing", pta_state="missing")

        rows = present_right_rows(state)
        panel = present_right_panel(state)

        self.assertEqual(
            [row.row_id for row in rows],
            [
                "right-pta-status",
                "right-api-status",
                "right-pref-spacer-1",
                "right-pref-spacer-2",
                "right-pref-skip-accepted",
                "right-pref-auto-retry",
            ],
        )
        self.assertTrue(all(not row.disabled for row in (rows[0], rows[1], rows[4], rows[5])))
        self.assertTrue(all(row.disabled for row in rows[2:4]))
        self.assertIsInstance(rows[0].prompt, StyledPrompt)
        self.assertIsInstance(rows[1].prompt, StyledPrompt)
        for row, label in zip(rows[:2], ("PTA", "API"), strict=True):
            prompt = row.prompt
            assert isinstance(prompt, StyledPrompt)
            card_lines = str(prompt).splitlines()
            self.assertEqual(cast(Text, prompt.visual).plain, str(prompt))
            self.assertEqual(len(card_lines), 3)
            self.assertEqual(str(prompt).count("\n"), 2)
            self.assertIn(label, card_lines[0])
            self.assertTrue(card_lines[0].startswith("╭"))
            self.assertTrue(card_lines[1].startswith("│"))
            self.assertTrue(card_lines[1].endswith("│"))
            self.assertTrue(card_lines[2].startswith("╰"))
            self.assertTrue(card_lines[2].endswith("╯"))
            self.assertEqual([cell_len(line) for line in card_lines], [STATUS_CARD_WIDTH] * 3)
        self.assertIn("PTA", rows[0].prompt)
        self.assertIn("去登录", rows[0].prompt)
        self.assertIn("API", rows[1].prompt)
        self.assertIn("去配置", rows[1].prompt)
        self.assertNotIn("Enter", rows[0].prompt)
        self.assertNotIn("Enter", rows[1].prompt)
        self.assertIn("跳过已通过", rows[4].prompt)
        self.assertIn("[x]", rows[4].prompt)
        self.assertIn("自动重试", rows[5].prompt)
        self.assertIn("[x]", rows[5].prompt)
        self.assertFalse(str(rows[4].prompt).startswith("\n"))
        self.assertNotIn("\n", str(rows[4].prompt))
        self.assertFalse(str(rows[5].prompt).startswith("\n"))
        self.assertNotIn("☑", "".join(row.prompt for row in rows))
        self.assertNotIn("☐", "".join(row.prompt for row in rows))
        self.assertEqual(panel.detail_title, "")
        self.assertEqual(panel.detail_body, "")
        self.assertEqual(panel.status_title, "")
        self.assertEqual(panel.status_body, "")

        state.focus_region = "right"
        focused_rows = present_right_rows(state)
        self.assertIn("Enter 设置", focused_rows[0].prompt)
        self.assertIn("Enter 设置", focused_rows[1].prompt)

    def test_right_panel_uses_pta_account_label_when_available(self) -> None:
        state = AppState()
        state.ui.health_snapshot = HealthSnapshot(
            api=ApiHealth(state="ready", label="API Ready", detail="", model="gpt-x"),
            pta=PtaHealth(state="ready", label="张三", detail=""),
            browser=BrowserHealth(state="hidden", label="Hidden Browser", detail=""),
            runtime=RuntimeHealth(state="ready", label="Runtime", detail=""),
        )

        rows = present_right_rows(state)

        self.assertIn("张三", rows[0].prompt)
        self.assertIn("gpt-x", rows[1].prompt)
        self.assertNotIn("Enter", rows[0].prompt)

    def test_checking_right_status_cards_animate_but_static_states_do_not(self) -> None:
        state = AppState()
        state.ui.health_snapshot = make_health_snapshot(api_state="checking", pta_state="logging_in", runtime_state="booting")

        state.status_animation_index = 0
        first_rows = present_right_rows(state)
        state.status_animation_index = 1
        second_rows = present_right_rows(state)

        self.assertEqual([row.row_id for row in first_rows], ["right-pta-status", "right-api-status", "right-pref-spacer-1", "right-pref-spacer-2", "right-pref-skip-accepted", "right-pref-auto-retry"])
        self.assertIn("PTA |", first_rows[0].prompt)
        self.assertIn("PTA /", second_rows[0].prompt)
        self.assertIn("API |", first_rows[1].prompt)
        self.assertIn("API /", second_rows[1].prompt)
        self.assertNotEqual(first_rows[0].prompt, second_rows[0].prompt)
        self.assertNotEqual(first_rows[1].prompt, second_rows[1].prompt)

        state.ui.health_snapshot = make_health_snapshot(api_state="ready", pta_state="missing", runtime_state="blocked")
        state.status_animation_index = 0
        static_first = present_right_rows(state)
        state.status_animation_index = 1
        static_second = present_right_rows(state)

        self.assertEqual(static_first[0].prompt, static_second[0].prompt)
        self.assertEqual(static_first[1].prompt, static_second[1].prompt)

    def test_hint_matches_new_home_and_queue_contract(self) -> None:
        state = AppState()
        self.assertIn("Space 开始执行", present_hint(state))

        state.center_view = "queue"
        state.queue.lifecycle = "paused"
        self.assertIn("Space 继续队列", present_hint(state))
        self.assertIn("X 暂停", present_hint(state))

        state.queue.current_task = make_task()
        state.queue.current_task.current_index = 1
        state.queue.current_task.items[1].last_attempt_id = "attempt-ready"
        self.assertIn("Space 提交当前版本", present_hint(state))
        self.assertNotIn("Space/S", present_hint(state))

        state.queue.current_task = None
        state.queue.lifecycle = "ready"
        self.assertIn("Space 开始队列", present_hint(state))
        self.assertIn("右侧显示执行状态", present_hint(state))

        state.modal_state = "api_config"
        state.focus_region = "modal"
        self.assertNotIn("→ 右侧控制", present_hint(state))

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
        assert modal is not None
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

    def test_startup_right_focus_uses_right_control_hint(self) -> None:
        state = AppState()
        state.startup_phase = "booting"
        state.focus_region = "right"

        hint = present_hint(state)

        self.assertIn("启动中", hint)
        self.assertIn("↑↓ 切换右侧控制", hint)
        self.assertIn("Enter 执行", hint)
        self.assertIn("← 返回列表", hint)

    def test_loading_screen_still_renders_startup_progress(self) -> None:
        state = AppState()
        state.startup_phase = "booting"

        rows = present_center_rows(state)
        detail = present_detail_body(state)

        self.assertEqual(rows[0].row_id, "startup-0")
        self.assertIn("正在启动", rows[0].prompt)
        self.assertEqual(detail, "")

    def test_queue_preparation_loading_screen_animates_and_clears_home_rows(self) -> None:
        state = AppState()
        state.queue.lifecycle = "preparing"
        state.selected_sets.add("set-1")
        state.status_animation_index = 0

        first_panel = present_center_panel(state)
        first_rows = present_center_rows(state)
        state.status_animation_index = 1
        second_rows = present_center_rows(state)
        right_panel = present_right_panel(state)

        self.assertTrue(first_panel.is_loading_screen)
        self.assertEqual(first_rows[0].row_id, "queue-preparing-0")
        self.assertIn("正在准备执行队列", first_rows[0].prompt)
        self.assertTrue(first_rows[0].prompt.startswith("| "))
        self.assertTrue(second_rows[0].prompt.startswith("/ "))
        self.assertNotEqual(first_rows[0].prompt, second_rows[0].prompt)
        self.assertEqual(right_panel.supplement_rows[0].row_id, "queue-status")
        self.assertTrue(all(row.disabled for row in right_panel.supplement_rows))
        self.assertIn("准备", right_panel.detail_body)

    def test_startup_loading_prompts_animate_from_status_animation_index(self) -> None:
        state = AppState()
        state.startup_phase = "booting"

        state.status_animation_index = 0
        first_rows = present_center_rows(state)
        state.status_animation_index = 1
        second_rows = present_center_rows(state)

        self.assertEqual([row.row_id for row in first_rows], [row.row_id for row in second_rows])
        self.assertEqual(first_rows[0].row_id, "startup-0")
        self.assertTrue(first_rows[0].prompt.startswith("| "))
        self.assertTrue(second_rows[0].prompt.startswith("/ "))
        self.assertNotEqual(first_rows[0].prompt, second_rows[0].prompt)


if __name__ == "__main__":
    _ = unittest.main()
