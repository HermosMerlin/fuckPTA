"""Context-detail presenter for the guided page-flow TUI."""

from __future__ import annotations

from difflib import unified_diff

from app_models import AttemptRecord
from domain.enums import OnboardingStep, ScreenMode
from tui.ui_text import (
    format_action_list,
    is_startup_loading_screen,
    localize_action,
    localize_policy,
    localize_text,
    startup_detail_text,
    yes_no,
)
from tui.view_models import ListRow, RightPanelViewModel, read_items, read_text_block, read_value


def present_right_panel(state) -> RightPanelViewModel:
    detail_snapshot = _detail_snapshot(state)
    supplement_snapshot = _supplement_snapshot(state)
    return RightPanelViewModel(
        detail_title=_detail_title(state, detail_snapshot),
        detail_body=_present_detail_body(state, detail_snapshot),
        supplement_title=_supplement_title(state, supplement_snapshot),
        supplement_rows=present_right_rows(state),
    )


def present_right_rows(state) -> list[ListRow]:
    if is_startup_loading_screen(state):
        return [ListRow("启动中，右侧暂无可操作项。", row_id="startup-right", disabled=True)]

    supplement_snapshot = _supplement_snapshot(state)
    snapshot_rows = _rows_from_snapshot(supplement_snapshot)
    if snapshot_rows:
        return snapshot_rows

    if state.center_view == ScreenMode.ONBOARDING:
        return _onboarding_rows(state)
    if state.center_view == ScreenMode.REVIEW_SELECTION:
        return _review_rows(state)
    if state.center_view == ScreenMode.QUEUE:
        return _queue_rows(state)
    if state.center_view == ScreenMode.ATTEMPTS:
        return _attempt_mode_rows(state)
    return []


def present_detail_body(state) -> str:
    return present_right_panel(state).detail_body


def _detail_snapshot(state) -> object | None:
    return read_value(getattr(state, "ui", None), "detail_snapshot", default=None) or read_value(
        state,
        "detail_snapshot",
        default=None,
    )


def _supplement_snapshot(state) -> object | None:
    return read_value(getattr(state, "ui", None), "supplement_snapshot", default=None) or read_value(
        state,
        "supplement_snapshot",
        default=None,
    )


def _detail_title(state, detail_snapshot: object | None) -> str:
    explicit = read_value(detail_snapshot, "title", "detail_title", default=None)
    if explicit:
        return localize_text(explicit)
    if is_startup_loading_screen(state):
        return "启动状态"
    if state.center_view == ScreenMode.ONBOARDING:
        return "初始化说明"
    if state.center_view == ScreenMode.SETS:
        return "题集详情"
    if state.center_view == ScreenMode.PROBLEMS:
        return "题目详情"
    if state.center_view == ScreenMode.REVIEW_SELECTION:
        return "选择详情"
    if state.center_view == ScreenMode.QUEUE:
        return "队列详情"
    if state.center_view == ScreenMode.ATTEMPTS:
        attempt = _selected_attempt(state)
        return f"尝试 v{attempt.version}" if attempt is not None else "尝试详情"
    return "详情"


def _supplement_title(state, supplement_snapshot: object | None) -> str:
    explicit = read_value(supplement_snapshot, "title", "supplement_title", default=None)
    if explicit:
        return localize_text(explicit)
    if is_startup_loading_screen(state):
        return "当前状态"
    if state.center_view == ScreenMode.ONBOARDING:
        return "初始化状态"
    if state.center_view == ScreenMode.REVIEW_SELECTION:
        return "操作"
    if state.center_view == ScreenMode.QUEUE:
        return "操作"
    if state.center_view == ScreenMode.ATTEMPTS:
        return "查看模式"
    return "摘要"


def _present_detail_body(state, detail_snapshot: object | None) -> str:
    explicit = read_text_block(detail_snapshot, "body", "detail_body", "text", "content")
    if explicit:
        return localize_text(explicit)
    if is_startup_loading_screen(state):
        return startup_detail_text(state)
    if state.center_view == ScreenMode.ONBOARDING:
        return _onboarding_detail(state)
    if state.center_view == ScreenMode.SETS:
        return _selected_set_detail(state)
    if state.center_view == ScreenMode.PROBLEMS:
        return _selected_problem_detail(state)
    if state.center_view == ScreenMode.REVIEW_SELECTION:
        return _review_detail(state)
    if state.center_view == ScreenMode.QUEUE:
        return _queue_detail(state)
    if state.center_view == ScreenMode.ATTEMPTS:
        return _attempt_detail(state)
    return "请选择一个题集、题目或队列项。"


def _onboarding_detail(state) -> str:
    auth_result = read_value(state.onboarding, "auth_result", default=None)
    if state.onboarding.step == OnboardingStep.API_CONFIG:
        return "\n".join(
            [
                "开始运行前需要先完成 API 配置。",
                f"求解配置：{state.onboarding.solver_profile_input or state.preferences.solver_profile}",
                f"并发数：{state.onboarding.queue_concurrency_input or state.preferences.queue_concurrency}",
                "",
                "保存后将继续进行 PTA 登录。",
            ]
        )
    if state.onboarding.step == OnboardingStep.PTA_LOGIN:
        lines = [
            "请先在浏览器中完成 PTA 登录，然后回到终端确认。",
            f"PTA 状态：{_health_pta_label(state)}",
        ]
        if auth_result is not None:
            error_kind = str(read_value(auth_result, "error_kind", default="") or "")
            detail = localize_text(read_text_block(auth_result, "detail", "message", "body"))
            browser_label = localize_text(read_value(auth_result, "browser_label", default=""))
            next_action = localize_action(read_value(auth_result, "next_action", default=""))
            if error_kind:
                lines.append(f"问题：{_auth_issue_label(error_kind)}")
            if browser_label:
                lines.append(f"浏览器：{browser_label}")
            if next_action and next_action != "none":
                lines.append(f"下一步：{next_action}")
            if detail:
                lines.extend(["", detail])
            return "\n".join(lines)
        if state.onboarding.last_auth_error_kind:
            lines.extend(
                [
                    f"问题：{_auth_issue_label(state.onboarding.last_auth_error_kind)}",
                    localize_text(state.onboarding.last_auth_message or "-"),
                ]
            )
        return "\n".join(lines)
    return "初始化流程已完成。"


def _selected_set_detail(state) -> str:
    cards = read_value(getattr(state, "data", None), "problem_set_cards", default=None)
    index = state.center_index(ScreenMode.SETS)
    if isinstance(cards, list) and 0 <= index < len(cards):
        item = cards[index]
        return "\n".join(
            [
                f"标题：{read_value(item, 'display_title', 'raw_name', default='-')}",
                f"课程信息：{localize_text(read_value(item, 'display_subtitle', default='-') or '-')}",
                f"截止时间：{localize_text(read_value(item, 'display_deadline', 'deadline', default='-') or '-')}",
                f"状态：{localize_text(read_value(item, 'display_status', default='-') or '-')}",
                f"题目数量：{localize_text(read_value(item, 'problem_count_label', default='-') or '-')}",
                f"整套已选：{yes_no(bool(read_value(item, 'selected', default=False)))}",
                "",
                "回车打开题集，Z 选择或取消选择整个题集。",
            ]
        )
    if not (0 <= index < len(state.data.problem_sets)):
        return "请选择一个题集。"
    item = state.data.problem_sets[index]
    return "\n".join(
        [
            f"名称：{item.name}",
            f"课程：{item.course_name or '-'}",
            f"教师：{item.teacher_name or '-'}",
            f"截止时间：{item.deadline or '-'}",
            f"题目数量：{item.problem_count if item.problem_count is not None else '-'}",
        ]
    )


def _selected_problem_detail(state) -> str:
    cards_by_set = read_value(getattr(state, "data", None), "problem_cards_by_set", default=None)
    if isinstance(cards_by_set, dict):
        cards = cards_by_set.get(state.current_problem_set_id)
        index = state.center_index(ScreenMode.PROBLEMS)
        if isinstance(cards, list) and 0 <= index < len(cards):
            item = cards[index]
            return "\n".join(
                [
                    f"题目：{read_value(item, 'label', default='')} {read_value(item, 'display_title', 'raw_title', default='')}".strip(),
                    f"是否通过：{yes_no(bool(read_value(item, 'accepted', default=False)))}",
                    f"状态：{localize_text(read_value(item, 'display_status', default='-') or '-')}",
                    f"单题已选：{yes_no(bool(read_value(item, 'selected', default=False)))}",
                    "",
                    "Z 选择或取消当前题目，R 刷新当前题集。",
                ]
            )
    problems = state.data.problem_cache.get(state.current_problem_set_id, [])
    index = state.center_index(ScreenMode.PROBLEMS)
    if not (0 <= index < len(problems)):
        return "请选择一个题目。"
    item = problems[index]
    return "\n".join(
        [
            f"题目：{item.label} {item.title}".strip(),
            f"是否通过：{yes_no(item.accepted)}",
            f"状态：{localize_text(item.status_text or '-')}",
            f"已缓存内容：{yes_no(bool(item.content_snapshot))}",
        ]
    )


def _review_detail(state) -> str:
    row = _review_selected_row(state)
    if row is None:
        return "\n".join(
            [
                "请在准备队列前确认最终范围。",
                f"已选题集：{len(state.selected_sets)}",
                f"已选题目：{sum(len(items) for items in state.selected_problems_by_set.values())}",
                "",
                f"提交策略：{localize_policy(state.preferences.submission_policy)}",
                f"求解配置：{state.preferences.solver_profile}",
                f"并发数：{state.preferences.queue_concurrency}",
            ]
        )
    if row.row_id.startswith("set:"):
        set_id = row.row_id.split(":", 1)[1]
        return "\n".join(
            [
                "整套题集选择",
                f"题集 ID：{set_id}",
                str(read_value(row.payload, "display_title", "raw_name", default=set_id)),
                "",
                "运行时将包含该题集中的全部题目。",
                "可回到题集页用 Z 切换整套选择，或在这里用 X 清空全部选择。",
            ]
        )
    _, set_id, problem_id = row.row_id.split(":", 2)
    return "\n".join(
        [
            "单题选择",
            f"题集 ID：{set_id}",
            f"题目 ID：{problem_id}",
            str(read_value(row.payload, "display_title", "raw_title", "title", default=problem_id)),
            "",
            "可用 X 清空全部选择，或在题目页用 Z 调整当前范围。",
        ]
    )


def _queue_detail(state) -> str:
    snapshot = read_value(getattr(state, "queue", None), "snapshot", "queue_snapshot", default=None) or read_value(
        state,
        "queue_snapshot",
        default=None,
    )
    if snapshot is not None:
        explicit = read_text_block(snapshot, "detail", "detail_body", "body")
        if explicit:
            return localize_text(explicit)
        summary = read_value(snapshot, "summary", default=None)
        current = read_value(snapshot, "current", default=None)
        blocking_issue = read_value(snapshot, "blocking_issue", default=None)
        available_actions = read_value(snapshot, "available_actions", default=None) or []
        lines = [
            f"任务：{read_value(snapshot, 'title', default='-')}",
            f"状态：{localize_text(read_value(snapshot, 'lifecycle', default='-'))}",
        ]
        if summary is not None:
            lines.append(
                "通过：{accepted}  |  失败：{failed}  |  等待：{pending}  |  运行中：{running}".format(
                    accepted=read_value(summary, "accepted", default=0),
                    failed=read_value(summary, "failed", default=0),
                    pending=read_value(summary, "pending", default=0),
                    running=read_value(summary, "running", default=0),
                )
            )
        if current is not None and read_value(current, "item_id", default=""):
            lines.extend(
                [
                    "",
                    f"当前题目：{read_value(current, 'problem_label', default='')} {read_value(current, 'problem_title', default='')}".strip(),
                    f"阶段：{localize_text(read_value(current, 'stage_label', 'stage', default='-') or '-')}",
                    f"状态：{localize_text(read_value(current, 'status', default='-') or '-')}",
                    f"下一步：{localize_action(read_value(current, 'next_action_label', default='-') or '-')}",
                    f"尝试次数：{read_value(current, 'attempt_count', default=0)}",
                ]
            )
        if available_actions:
            lines.extend(["", f"可用操作：{format_action_list(list(available_actions))}"])
        if blocking_issue is not None:
            lines.extend(
                [
                    "",
                    f"阻塞原因：{localize_text(read_value(blocking_issue, 'title', default='问题'))}",
                    localize_text(read_text_block(blocking_issue, "detail", "body", "message")),
                ]
            )
        last_message = localize_text(read_value(snapshot, "last_message", default=""))
        if last_message:
            lines.extend(["", f"最近事件：{last_message}"])
        return "\n".join(line for line in lines if line is not None)

    task = state.queue.current_task
    if task is None:
        return "还没有准备队列。"
    counts = task.counts()
    item = task.current_item()
    lines = [
        f"任务：{task.title}",
        f"任务状态：{localize_text(task.status)}",
        f"队列状态：{localize_text(state.queue.lifecycle)}",
        f"提交策略：{localize_policy(task.preferences.submission_policy)}",
        f"通过：{counts['accepted']}  |  失败：{counts['failed']}  |  等待：{counts['pending']}",
    ]
    if item is not None:
        lines.extend(
            [
                "",
                f"当前题目：{item.problem.label} {item.problem.title}".strip(),
                f"题目状态：{localize_text(item.status)}",
                f"尝试次数：{item.attempt_count}",
                f"最近结果：{localize_text(item.last_result.kind) if item.last_result else '-'}",
                f"可手动提交：{'可用' if _manual_submit_available(item) else '不可用'}",
            ]
        )
    if state.queue.last_event_message:
        lines.extend(["", f"最近事件：{localize_text(state.queue.last_event_message)}"])
    return "\n".join(lines)


def _attempt_detail(state) -> str:
    snapshot = read_value(getattr(state, "data", None), "attempt_list_snapshot", default=None) or read_value(
        state,
        "attempt_list_snapshot",
        default=None,
    )
    mode = state.ui.attempt_detail_mode
    if snapshot is not None:
        snapshot_attempt = _selected_attempt_snapshot(state)
        if snapshot_attempt is not None:
            if mode == "code":
                return read_text_block(snapshot_attempt, "code", "body", "content") or "（空代码）"
            if mode == "prompt":
                return read_text_block(snapshot_attempt, "prompt", "body", "content") or "（空提示词）"
            if mode == "diff":
                return _attempt_diff_snapshot(state, snapshot)
            return "\n".join(
                [
                    f"版本：v{read_value(snapshot_attempt, 'version', default='-')}",
                    f"结果：{localize_text(read_value(snapshot_attempt, 'verdict', default='generated'))}",
                    f"手动编辑：{yes_no(bool(read_value(snapshot_attempt, 'manually_edited', default=False)))}",
                    f"反馈：{read_text_block(snapshot_attempt, 'judge_feedback') or '-'}",
                ]
            )
        selected = _selected_attempt(state)
        detail_by_mode = read_value(snapshot, "detail_by_mode", "detail_panels", default=None)
        if selected is not None and isinstance(detail_by_mode, dict):
            explicit = read_text_block(detail_by_mode.get(mode), "body", "text", "content")
            if explicit:
                return localize_text(explicit)
    selected = _selected_attempt(state)
    if selected is None:
        return "当前队列项还没有尝试记录。"
    if mode == "code":
        return selected.code or "（空代码）"
    if mode == "prompt":
        return selected.prompt or "（空提示词）"
    if mode == "diff":
        return _attempt_diff(state.data.attempts_for_current_item, selected)
    return "\n".join(
        [
            f"版本：v{selected.version}",
            f"结果：{localize_text(selected.submission_result.kind if selected.submission_result else 'generated')}",
            f"手动编辑：{yes_no(selected.manually_edited)}",
            f"反馈：{selected.judge_feedback or '-'}",
        ]
    )


def _selected_attempt(state) -> AttemptRecord | None:
    attempts = state.data.attempts_for_current_item
    index = state.center_index(ScreenMode.ATTEMPTS)
    if 0 <= index < len(attempts):
        return attempts[index]
    return attempts[0] if attempts else None


def _attempt_diff(attempts: list[AttemptRecord], attempt: AttemptRecord) -> str:
    previous = None
    for candidate in attempts:
        if candidate.version == attempt.version - 1:
            previous = candidate
            break
    if previous is None:
        return "没有可对比的上一版本。"
    diff = unified_diff(
        previous.code.splitlines(),
        attempt.code.splitlines(),
        fromfile=f"v{previous.version}",
        tofile=f"v{attempt.version}",
        lineterm="",
    )
    output = "\n".join(diff)
    return output or "代码没有变化。"


def _onboarding_rows(state) -> list[ListRow]:
    rows = [
        ListRow(f"API：{_health_api_label(state)}", row_id="onboarding-api-status", disabled=True),
        ListRow(f"PTA：{_health_pta_label(state)}", row_id="onboarding-pta-status", disabled=True),
    ]
    if state.onboarding.step == OnboardingStep.API_CONFIG:
        rows.append(ListRow("下一步：保存 API 配置后进行 PTA 登录", row_id="onboarding-next", disabled=True))
    elif state.onboarding.step == OnboardingStep.PTA_LOGIN:
        rows.append(ListRow("下一步：登录成功后加载题集", row_id="onboarding-next", disabled=True))
    if state.onboarding.last_auth_error_kind:
        rows.append(
            ListRow(
                f"问题：{_auth_issue_label(state.onboarding.last_auth_error_kind)}",
                row_id="onboarding-issue",
                disabled=True,
            )
        )
    return rows


def _review_rows(state) -> list[ListRow]:
    rows: list[ListRow] = []
    if state.selection_count() > 0:
        rows.append(ListRow("准备队列", row_id="review-prepare"))
        rows.append(ListRow("清空选择", row_id="review-clear"))
        rows.append(ListRow(f"当前共选择 {state.selection_count()} 项。", row_id="review-size", disabled=True))
        return rows
    return [ListRow("当前还没有选择任何题集或题目。", row_id="review-empty", disabled=True)]


def _queue_rows(state) -> list[ListRow]:
    snapshot = read_value(getattr(state, "queue", None), "snapshot", "queue_snapshot", default=None) or read_value(
        state,
        "queue_snapshot",
        default=None,
    )
    if snapshot is not None:
        current = read_value(snapshot, "current", default=None)
        actions = [str(item) for item in (read_value(snapshot, "available_actions", default=None) or [])]
        rows = [
            ListRow(f"队列状态：{localize_text(read_value(snapshot, 'lifecycle', default='-'))}", row_id="queue-lifecycle", disabled=True),
            ListRow(
                f"当前题目：{read_value(current, 'problem_label', default='')} {read_value(current, 'problem_title', default='')}".strip()
                or "当前题目：-",
                row_id="queue-current-item",
                disabled=True,
            ),
        ]
        rows.append(ListRow("打开尝试记录", row_id="queue-open-attempts"))
        if "submit_current" in actions:
            rows.append(ListRow("提交当前版本", row_id="queue-submit-current"))
        blocking_issue = read_value(snapshot, "blocking_issue", default=None)
        if blocking_issue is not None:
            rows.append(
                ListRow(
                    f"阻塞原因：{localize_text(read_value(blocking_issue, 'title', default='问题'))}",
                    row_id="queue-blocking-issue",
                    disabled=True,
                )
            )
        last_message = localize_text(read_value(snapshot, "last_message", default=""))
        if last_message:
            rows.append(ListRow(f"最近事件：{last_message}", row_id="queue-last-event", disabled=True))
        return rows

    task = state.queue.current_task
    if task is None:
        return [ListRow("准备好队列后，这里会显示运行操作。", row_id="queue-empty", disabled=True)]
    item = task.current_item()
    rows = [
        ListRow(f"提交策略：{localize_policy(task.preferences.submission_policy)}", row_id="queue-policy", disabled=True),
        ListRow(f"队列状态：{localize_text(state.queue.lifecycle)}", row_id="queue-lifecycle", disabled=True),
    ]
    if item is None:
        rows.append(ListRow("当前没有选中的队列项。", row_id="queue-no-item", disabled=True))
        return rows
    rows.append(ListRow("打开尝试记录", row_id="queue-open-attempts"))
    if _manual_submit_available(item):
        rows.append(ListRow("提交当前版本", row_id="queue-submit-current"))
    if state.queue.last_event_message:
        rows.append(ListRow(f"最近事件：{localize_text(state.queue.last_event_message)}", row_id="queue-last-event", disabled=True))
    return rows


def _attempt_mode_rows(state) -> list[ListRow]:
    snapshot = read_value(getattr(state, "data", None), "attempt_list_snapshot", default=None) or read_value(
        state,
        "attempt_list_snapshot",
        default=None,
    )
    selected_snapshot = _selected_attempt_snapshot(state)
    if snapshot is not None and selected_snapshot is not None:
        diff_label = "差异"
        if _selected_attempt_snapshot_index(state) <= 0:
            diff_label = "差异（需要上一版本）"
        return [
            _mode_row("result", state.ui.attempt_detail_mode, "结果"),
            _mode_row("code", state.ui.attempt_detail_mode, "代码"),
            _mode_row("diff", state.ui.attempt_detail_mode, diff_label),
            _mode_row("prompt", state.ui.attempt_detail_mode, "提示词"),
            ListRow(
                f"当前选择：v{read_value(selected_snapshot, 'version', default='-')} / {localize_text(read_value(selected_snapshot, 'verdict', default='generated'))}",
                row_id="attempt-selected",
                disabled=True,
            ),
        ]
    if snapshot is not None:
        mode_rows = _rows_from_snapshot(read_value(snapshot, "modes", "mode_rows", default=None))
        if mode_rows:
            return mode_rows

    attempt = _selected_attempt(state)
    diff_label = "差异"
    if attempt is None or attempt.version <= 1:
        diff_label = "差异（需要上一版本）"
    rows = [
        _mode_row("result", state.ui.attempt_detail_mode, "结果"),
        _mode_row("code", state.ui.attempt_detail_mode, "代码"),
        _mode_row("diff", state.ui.attempt_detail_mode, diff_label),
        _mode_row("prompt", state.ui.attempt_detail_mode, "提示词"),
    ]
    if attempt is None:
        rows.append(ListRow("当前还没有选中任何尝试记录。", row_id="attempt-empty", disabled=True))
    else:
        verdict = attempt.submission_result.kind if attempt.submission_result else "generated"
        rows.append(
            ListRow(
                f"当前选择：v{attempt.version} / {localize_text(verdict)}",
                row_id="attempt-selected",
                disabled=True,
            )
        )
    return rows


def _mode_row(mode: str, current_mode: str, label: str) -> ListRow:
    marker = ">" if mode == current_mode else " "
    return ListRow(f"{marker} {label}", row_id=f"mode-{mode}")


def _manual_submit_available(item) -> bool:
    return bool(read_value(item, "last_attempt_id", default="")) and str(read_value(item, "status", default="")) not in {"accepted", "skipped"}


def _rows_from_snapshot(snapshot: object | None) -> list[ListRow]:
    if snapshot is None:
        return []
    rows: list[ListRow] = []
    for item in read_items(snapshot, "rows", "items", "actions", "cards"):
        prompt = read_text_block(item, "prompt", "label", "title", "display_text", "row_text")
        if not prompt:
            continue
        rows.append(
            ListRow(
                localize_text(prompt),
                payload=item,
                row_id=str(read_value(item, "row_id", "id", "action_id", default="")),
                disabled=bool(read_value(item, "disabled", default=False)),
            )
        )
    return rows


def _selected_attempt_snapshot(state) -> object | None:
    snapshot = read_value(getattr(state, "data", None), "attempt_list_snapshot", default=None) or read_value(
        state,
        "attempt_list_snapshot",
        default=None,
    )
    if snapshot is None:
        return None
    attempts = read_items(snapshot, "attempts", "rows", "items")
    if not attempts:
        return None
    index = _selected_attempt_snapshot_index(state)
    if 0 <= index < len(attempts):
        return attempts[index]
    for item in attempts:
        if bool(read_value(item, "selected", default=False)):
            return item
    return attempts[-1]


def _selected_attempt_snapshot_index(state) -> int:
    snapshot = read_value(getattr(state, "data", None), "attempt_list_snapshot", default=None) or read_value(
        state,
        "attempt_list_snapshot",
        default=None,
    )
    attempts = read_items(snapshot, "attempts", "rows", "items")
    if not attempts:
        return 0
    index = state.center_index(ScreenMode.ATTEMPTS)
    if 0 <= index < len(attempts):
        return index
    for idx, item in enumerate(attempts):
        if bool(read_value(item, "selected", default=False)):
            return idx
    return max(0, len(attempts) - 1)


def _attempt_diff_snapshot(state, snapshot: object) -> str:
    attempts = read_items(snapshot, "attempts", "rows", "items")
    index = _selected_attempt_snapshot_index(state)
    if not (0 <= index < len(attempts)) or index == 0:
        return "没有可对比的上一版本。"
    current = attempts[index]
    previous = attempts[index - 1]
    diff = unified_diff(
        read_text_block(previous, "code").splitlines(),
        read_text_block(current, "code").splitlines(),
        fromfile=f"v{read_value(previous, 'version', default='-')}",
        tofile=f"v{read_value(current, 'version', default='-')}",
        lineterm="",
    )
    output = "\n".join(diff)
    return output or "代码没有变化。"


def _health_api_label(state) -> str:
    snapshot = read_value(getattr(state, "ui", None), "health_snapshot", default=None)
    if snapshot is not None:
        label = read_value(read_value(snapshot, "api", default=None), "label", "state", default=None)
        if label:
            return localize_text(label)
    return localize_text(state.health.api_label())


def _health_pta_label(state) -> str:
    snapshot = read_value(getattr(state, "ui", None), "health_snapshot", default=None)
    if snapshot is not None:
        label = read_value(read_value(snapshot, "pta", default=None), "label", "state", default=None)
        if label:
            return localize_text(label)
    return localize_text(state.health.pta_label())


def _auth_issue_label(error_kind: str) -> str:
    return {
        "browser_launch_failed": "登录浏览器打开失败",
        "login_incomplete": "登录尚未完成",
        "session_unreadable": "会话无法读取",
        "auth_probe_failed": "登录验证失败",
    }.get(error_kind, localize_text(error_kind))


def _review_selected_row(state):
    rows = _review_selection_rows(state)
    if not rows:
        return None
    index = min(max(state.center_index(ScreenMode.REVIEW_SELECTION), 0), len(rows) - 1)
    return rows[index]


def _review_selection_rows(state) -> list[ListRow]:
    rows: list[ListRow] = []
    problem_set_cards = read_value(getattr(state, "data", None), "problem_set_cards", default=None)
    if isinstance(problem_set_cards, list):
        for card in problem_set_cards:
            set_id = str(read_value(card, "problem_set_id", default=""))
            if set_id in state.selected_sets:
                rows.append(ListRow("", payload=card, row_id=f"set:{set_id}"))
    cards_by_set = read_value(getattr(state, "data", None), "problem_cards_by_set", default=None) or {}
    if isinstance(cards_by_set, dict):
        for set_id, selected_ids in sorted(state.selected_problems_by_set.items()):
            cards = cards_by_set.get(set_id)
            if isinstance(cards, list):
                for card in cards:
                    problem_id = str(read_value(card, "problem_id", default=""))
                    if problem_id in selected_ids:
                        rows.append(ListRow("", payload=card, row_id=f"problem:{set_id}:{problem_id}"))
    return rows
