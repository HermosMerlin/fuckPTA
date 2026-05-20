"""Center panel presenter for the guided page-flow TUI."""

from __future__ import annotations

from app_models import AttemptRecord
from domain.enums import OnboardingStep, ScreenMode
from tui.ui_text import (
    is_startup_loading_screen,
    localize_text,
    startup_progress_lines,
)
from tui.view_models import CenterPanelViewModel, ListRow, read_items, read_text_block, read_value


def present_center_panel(state) -> CenterPanelViewModel:
    if is_startup_loading_screen(state):
        return CenterPanelViewModel(
            title="正在启动",
            rows=[ListRow(line, row_id=f"startup-{index}", disabled=True) for index, line in enumerate(startup_progress_lines(state))],
            step_title="正在启动",
            step_subtitle="正在检查 API、PTA 会话与题集状态。",
            footer_summary="启动完成后将自动进入题集列表。",
            is_loading_screen=True,
        )

    if state.center_view == ScreenMode.ONBOARDING:
        rows = _present_onboarding_rows(state)
        return CenterPanelViewModel(
            title="初始化",
            rows=rows or [ListRow("初始化流程已完成。", row_id="onboarding-done", disabled=True)],
            step_title="初始化",
            step_subtitle="先完成 API 配置，再恢复 PTA 登录状态。",
            footer_summary=_selection_summary(state),
        )

    if state.loading_problem_set_id and state.center_view == ScreenMode.PROBLEMS:
        if not state.data.problem_cache.get(state.loading_problem_set_id):
            return CenterPanelViewModel(
                title="题目",
                rows=[ListRow("正在加载题目…", row_id=state.loading_problem_set_id, disabled=True)],
                step_title="题目",
                step_subtitle="正在读取当前题集中的题目列表。",
                footer_summary=_selection_summary(state),
            )

    if state.center_view == ScreenMode.SETS:
        rows = _problem_set_rows(state)
        return CenterPanelViewModel(
            title="题集",
            rows=rows or [ListRow("暂无可显示的题集。", row_id="sets-empty", disabled=True)],
            step_title="步骤 1：选择题集",
            step_subtitle="浏览可用题集。回车打开题集，Z 选择整个题集。",
            footer_summary=_selection_summary(state),
        )

    if state.center_view == ScreenMode.PROBLEMS:
        set_id = state.current_problem_set_id
        error = state.data.problem_load_error_by_set.get(set_id)
        if error and not state.data.problem_cache.get(set_id):
            return CenterPanelViewModel(
                title="题目",
                rows=[ListRow(f"加载失败：{error}", row_id=set_id, disabled=True)],
                step_title="步骤 2：选择题目",
                step_subtitle="当前题集加载失败，请刷新后重试。",
                footer_summary=_selection_summary(state),
            )
        rows = _problem_rows(state)
        return CenterPanelViewModel(
            title="题目",
            rows=rows or [ListRow("当前题集暂无题目。", row_id="problems-empty", disabled=True)],
            step_title="步骤 2：选择题目",
            step_subtitle=_problem_step_subtitle(state),
            footer_summary=_selection_summary(state),
        )

    if state.center_view == ScreenMode.REVIEW_SELECTION:
        rows = _review_rows(state)
        if rows:
            return CenterPanelViewModel(
                title="确认选择",
                rows=rows,
                step_title="步骤 3：确认选择",
                step_subtitle="检查最终范围。空格准备队列，X 清空当前选择。",
                footer_summary=_selection_summary(state),
            )
        return CenterPanelViewModel(
            title="确认选择",
            rows=[ListRow("还没有选择任何题集或题目。", row_id="review-empty", disabled=True)],
            step_title="步骤 3：确认选择",
            step_subtitle="请先在题集页或题目页选择运行范围。",
            footer_summary=_selection_summary(state),
        )

    if state.center_view == ScreenMode.QUEUE:
        rows = _queue_rows(state)
        if rows:
            return CenterPanelViewModel(
                title="队列",
                rows=rows,
                step_title="步骤 4：运行队列",
                step_subtitle="查看当前队列进度，并打开对应题目的尝试记录。",
                footer_summary=_queue_summary(state),
            )
        return CenterPanelViewModel(
            title="队列",
            rows=[ListRow("还没有准备队列。", row_id="queue-empty", disabled=True)],
            step_title="步骤 4：运行队列",
            step_subtitle="请先在确认选择页准备队列。",
            footer_summary=_selection_summary(state),
        )

    if state.center_view == ScreenMode.ATTEMPTS:
        rows = _attempt_rows(state)
        if rows:
            return CenterPanelViewModel(
                title="尝试记录",
                rows=rows,
                step_title="尝试记录",
                step_subtitle="查看已生成版本，并用 C/J/D/T 切换结果、代码、差异与提示词。",
                footer_summary=_attempt_summary(state),
            )
        return CenterPanelViewModel(
            title="尝试记录",
            rows=[ListRow("当前题目还没有尝试记录。", row_id="attempts-empty", disabled=True)],
            step_title="尝试记录",
            step_subtitle="请先从队列中打开一项，或等待生成完成。",
            footer_summary=_queue_summary(state),
        )

    return CenterPanelViewModel(
        title="主面板",
        rows=[ListRow("当前页面暂无内容。", row_id="center-empty", disabled=True)],
    )


def present_center_rows(state) -> list[ListRow]:
    return present_center_panel(state).rows


def _problem_set_source(state) -> object | None:
    return read_value(getattr(state, "data", None), "problem_set_cards", default=None) or read_value(
        state,
        "problem_set_cards",
        default=None,
    ) or read_value(getattr(state, "data", None), "problem_sets", default=None)


def _problem_source(state) -> object | None:
    problem_cards_by_set = read_value(getattr(state, "data", None), "problem_cards_by_set", default=None) or read_value(
        state,
        "problem_cards_by_set",
        default=None,
    )
    if isinstance(problem_cards_by_set, dict):
        return problem_cards_by_set.get(state.current_problem_set_id)
    cache = read_value(getattr(state, "data", None), "problem_cache", default=None)
    if isinstance(cache, dict):
        return cache.get(state.current_problem_set_id)
    return None


def _queue_source(state) -> object | None:
    return read_value(getattr(state, "queue", None), "snapshot", "queue_snapshot", default=None) or read_value(
        state,
        "queue_snapshot",
        default=None,
    ) or state.queue.current_task


def _attempt_source(state) -> object | None:
    return read_value(getattr(state, "data", None), "attempt_list_snapshot", default=None) or read_value(
        state,
        "attempt_list_snapshot",
        default=None,
    ) or read_value(getattr(state, "data", None), "attempts_for_current_item", default=None)


def _problem_set_rows(state) -> list[ListRow]:
    source = _problem_set_source(state)
    rows: list[ListRow] = []
    if source is not None:
        items = read_items(source, "cards", "rows", "items")
        if not items and isinstance(source, list):
            items = list(source)
        for item in items:
            prompt = _problem_set_prompt(item)
            if not prompt:
                continue
            rows.append(
                ListRow(
                    prompt,
                    payload=item,
                    row_id=str(read_value(item, "row_id", "problem_set_id", "id", default="")),
                    disabled=bool(read_value(item, "disabled", default=False)),
                )
            )
        if rows:
            return rows
    for item in state.data.problem_sets:
        rows.append(ListRow(item.name, payload=item, row_id=item.problem_set_id))
    return rows


def _problem_rows(state) -> list[ListRow]:
    source = _problem_source(state)
    rows: list[ListRow] = []
    if source is not None:
        items = read_items(source, "cards", "rows", "items")
        if not items and isinstance(source, list):
            items = list(source)
        for item in items:
            prompt = _problem_prompt(item)
            if not prompt:
                continue
            rows.append(
                ListRow(
                    prompt,
                    payload=item,
                    row_id=str(read_value(item, "row_id", "problem_id", "id", default="")),
                    disabled=bool(read_value(item, "disabled", default=False)),
                )
            )
        if rows:
            return rows
    return [
        ListRow(f"{item.label} {item.title}".strip(), payload=item, row_id=item.problem_id)
        for item in state.data.problem_cache.get(state.current_problem_set_id, [])
    ]


def _review_rows(state) -> list[ListRow]:
    rows: list[ListRow] = []
    problem_set_cards = read_value(getattr(state, "data", None), "problem_set_cards", default=None)
    if isinstance(problem_set_cards, list):
        for card in problem_set_cards:
            set_id = str(read_value(card, "problem_set_id", default=""))
            if set_id in state.selected_sets:
                rows.append(
                    ListRow(
                        f"[题集] {read_value(card, 'display_title', 'raw_name', default=set_id)}",
                        payload=card,
                        row_id=f"set:{set_id}",
                    )
                )

    cards_by_set = read_value(getattr(state, "data", None), "problem_cards_by_set", default=None) or {}
    if isinstance(cards_by_set, dict):
        for set_id, selected_ids in sorted(state.selected_problems_by_set.items()):
            cards = cards_by_set.get(set_id)
            if isinstance(cards, list):
                for card in cards:
                    problem_id = str(read_value(card, "problem_id", default=""))
                    if problem_id in selected_ids:
                        label = str(read_value(card, "label", default="")).strip()
                        title = str(read_value(card, "display_title", "raw_title", default="")).strip()
                        rows.append(
                            ListRow(
                                f"[题目] {label} {title}".strip(),
                                payload=card,
                                row_id=f"problem:{set_id}:{problem_id}",
                            )
                        )
                continue
            problems = state.data.problem_cache.get(set_id, [])
            for problem in problems:
                if problem.problem_id in selected_ids:
                    rows.append(
                        ListRow(
                            f"[题目] {problem.label} {problem.title}".strip(),
                            payload=problem,
                            row_id=f"problem:{set_id}:{problem.problem_id}",
                        )
                    )
    return rows


def _queue_rows(state) -> list[ListRow]:
    source = _queue_source(state)
    if source is None:
        return []
    items = read_items(source, "items", "cards", "rows")
    if not items and isinstance(source, list):
        items = list(source)
    if not items:
        return []

    selected_index = 0
    explicit_current_index = read_value(source, "current_index", "selected_index", default=None)
    if explicit_current_index is not None:
        selected_index = max(0, int(explicit_current_index))
    elif source is state.queue.current_task:
        selected_index = max(0, int(state.queue.current_task.current_index))
    else:
        for index, item in enumerate(items):
            if bool(read_value(item, "is_current", default=False)):
                selected_index = index
                break

    rows: list[ListRow] = []
    for index, item in enumerate(items):
        prompt = _queue_prompt(item, is_current=index == selected_index)
        if not prompt:
            continue
        rows.append(
            ListRow(
                prompt,
                payload=item,
                row_id=str(read_value(item, "row_id", "item_id", "id", default=str(index))),
                disabled=bool(read_value(item, "disabled", default=False)),
            )
        )
    return rows


def _attempt_rows(state) -> list[ListRow]:
    source = _attempt_source(state)
    if source is None:
        return []
    items = read_items(source, "attempts", "rows", "items")
    if not items and isinstance(source, list):
        items = list(source)
    if items and items is not state.data.attempts_for_current_item:
        rows = []
        selected_index = max(0, state.center_index(ScreenMode.ATTEMPTS))
        for index, item in enumerate(items):
            prompt = _attempt_prompt(item, is_selected=index == selected_index)
            if not prompt:
                continue
            rows.append(
                ListRow(
                    prompt,
                    payload=item,
                    row_id=str(read_value(item, "row_id", "attempt_id", "id", default=str(index))),
                    disabled=bool(read_value(item, "disabled", default=False)),
                )
            )
        if rows:
            return rows
    return [_present_attempt_row(state, attempt) for attempt in state.data.attempts_for_current_item]


def _present_onboarding_rows(state) -> list[ListRow]:
    if state.onboarding.step == OnboardingStep.API_CONFIG:
        return [
            ListRow("打开 API 与队列配置", row_id="onboarding-api"),
            ListRow(
                f"求解配置：{state.onboarding.solver_profile_input or state.preferences.solver_profile}",
                row_id="onboarding-profile",
                disabled=True,
            ),
            ListRow(
                f"并发数：{state.onboarding.queue_concurrency_input or state.preferences.queue_concurrency}",
                row_id="onboarding-concurrency",
                disabled=True,
            ),
        ]
    if state.onboarding.step == OnboardingStep.PTA_LOGIN:
        return [
            ListRow("打开 PTA 登录浏览器", row_id="onboarding-login"),
            ListRow("浏览器登录完成后确认", row_id="onboarding-confirm"),
            ListRow(f"PTA 状态：{localize_text(state.health.pta_label())}", row_id="onboarding-status", disabled=True),
        ]
    return [ListRow("初始化流程已完成。", row_id="onboarding-done", disabled=True)]


def _present_attempt_row(state, attempt: AttemptRecord) -> ListRow:
    result = localize_text(attempt.submission_result.kind if attempt.submission_result else "generated")
    edited = " 已编辑" if attempt.manually_edited else ""
    selected_index = state.center_index(ScreenMode.ATTEMPTS)
    selected_attempt_id = ""
    attempts = state.data.attempts_for_current_item
    if 0 <= selected_index < len(attempts):
        selected_attempt_id = attempts[selected_index].attempt_id
    marker = ">" if selected_attempt_id == attempt.attempt_id else " "
    return ListRow(f"{marker} v{attempt.version} [{result}]{edited}", payload=attempt, row_id=attempt.attempt_id)


def _problem_set_prompt(item: object) -> str:
    explicit = read_text_block(item, "display_text", "row_text", "prompt")
    if explicit:
        return localize_text(explicit)
    title = str(read_value(item, "display_title", "name", "title", "label", default="")).strip()
    subtitle = localize_text(read_value(item, "display_subtitle", default=""))
    deadline = localize_text(read_value(item, "display_deadline", default=""))
    status = localize_text(read_value(item, "display_status", default=""))
    prefix = "[x]" if bool(read_value(item, "selected", default=False)) else "[ ]"
    compact = " | ".join(part for part in (subtitle, deadline, status) if part)
    if compact:
        return f"{prefix} {title}  |  {compact}".strip()
    return f"{prefix} {title}".strip()


def _problem_prompt(item: object) -> str:
    explicit = read_text_block(item, "display_text", "row_text")
    if explicit:
        return localize_text(explicit)
    label = str(read_value(item, "label", "problem_label", default="")).strip()
    title = str(read_value(item, "display_title", "title", "problem_title", "name", default="")).strip()
    status = localize_text(read_value(item, "display_status", default=""))
    prefix = "[x]" if bool(read_value(item, "selected", default=False)) else "[ ]"
    body = f"{label} {title}".strip()
    if status:
        return f"{prefix} {body}  |  {status}".strip()
    return f"{prefix} {body}".strip()


def _queue_prompt(item: object, *, is_current: bool) -> str:
    explicit = read_text_block(item, "display_text", "row_text")
    if explicit:
        return localize_text(explicit)
    problem = read_value(item, "problem", default=None)
    label = str(
        read_value(
            item,
            "label",
            "problem_label",
            default=read_value(problem, "label", "problem_label", default=""),
        )
        or ""
    ).strip()
    title = str(
        read_value(
            item,
            "title",
            "display_title",
            "problem_title",
            default=read_value(problem, "title", "problem_title", default=""),
        )
        or ""
    ).strip()
    stage = localize_text(read_value(item, "stage_label", default=""))
    status = localize_text(read_value(item, "status_badge", "status_label", "status", default=""))
    attempts = read_value(item, "attempt_count", default=None)
    body = f"{label} {title}".strip() or str(read_value(item, "name", "id", default="")).strip()
    prefix = ">" if is_current else " "
    suffix_parts = [part for part in (status, stage) if part]
    if attempts not in {None, ""}:
        suffix_parts.append(f"尝试 {attempts}")
    if suffix_parts:
        return f"{prefix} {body}  |  {' | '.join(suffix_parts)}".strip()
    return f"{prefix} {body}".strip()


def _attempt_prompt(item: object, *, is_selected: bool) -> str:
    explicit = read_text_block(item, "display_text", "row_text")
    if explicit:
        return localize_text(explicit)
    version = read_value(item, "version", default=None)
    result = read_value(item, "verdict", "result_kind", "status", default=None)
    if result is None:
        submission_result = read_value(item, "submission_result", default=None)
        result = read_value(submission_result, "kind", default="generated")
    edited = bool(read_value(item, "manually_edited", default=False))
    marker = ">" if is_selected else " "
    parts = [marker]
    if version is not None:
        parts.append(f"v{version}")
    if result:
        parts.append(f"[{localize_text(result)}]")
    if edited:
        parts.append("已编辑")
    return " ".join(part for part in parts if part).strip()


def _selection_summary(state) -> str:
    set_count = len(state.selected_sets)
    problem_count = sum(len(items) for items in state.selected_problems_by_set.values())
    if set_count == 0 and problem_count == 0:
        return "尚未选择任何题集或题目。"
    return f"已选题集：{set_count}  |  已选题目：{problem_count}  |  空格进入确认"


def _problem_step_subtitle(state) -> str:
    set_card = _current_problem_set_card(state)
    title = ""
    if set_card is not None:
        title = str(read_value(set_card, "display_title", "raw_name", default="")).strip()
    elif state.current_problem_set_id:
        title = state.current_problem_set_id
    if title:
        return f"当前题集：{title}。Z 选择单题，回车保持浏览并刷新右侧详情。"
    return "在当前题集中选择单题。"


def _queue_summary(state) -> str:
    snapshot = _queue_source(state)
    if snapshot is not None:
        summary = read_value(snapshot, "summary", default=None)
        if summary is not None:
            return "通过：{accepted}  |  失败：{failed}  |  等待：{pending}  |  运行中：{running}".format(
                accepted=read_value(summary, "accepted", default=0),
                failed=read_value(summary, "failed", default=0),
                pending=read_value(summary, "pending", default=0),
                running=read_value(summary, "running", default=0),
            )
    return _selection_summary(state)


def _attempt_summary(state) -> str:
    source = _attempt_source(state)
    items = read_items(source, "attempts", "rows", "items")
    if not items and isinstance(source, list):
        items = list(source)
    if not items:
        return "当前队列项还没有尝试记录。"
    mode_label = {
        "result": "结果",
        "code": "代码",
        "diff": "差异",
        "prompt": "提示词",
    }.get(state.ui.attempt_detail_mode, state.ui.attempt_detail_mode)
    return f"尝试记录：{len(items)}  |  详情模式：{mode_label}"


def _current_problem_set_card(state) -> object | None:
    cards = read_value(getattr(state, "data", None), "problem_set_cards", default=None)
    if not isinstance(cards, list):
        return None
    if state.center_view == ScreenMode.SETS:
        index = state.center_index(ScreenMode.SETS)
        if 0 <= index < len(cards):
            return cards[index]
    for card in cards:
        if str(read_value(card, "problem_set_id", default="")) == state.current_problem_set_id:
            return card
    return None
