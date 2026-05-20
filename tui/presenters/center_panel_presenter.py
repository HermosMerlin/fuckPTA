"""Center panel presenter for the page-tree TUI."""

from __future__ import annotations

from app_models import AttemptRecord
from domain.enums import ScreenMode
from tui.ui_text import is_startup_loading_screen, localize_text, startup_progress_lines
from tui.view_models import CenterPanelViewModel, ListRow, read_items, read_text_block, read_value


def present_center_panel(state) -> CenterPanelViewModel:
    if is_startup_loading_screen(state):
        return CenterPanelViewModel(
            title="正在启动",
            rows=[ListRow(line, row_id=f"startup-{index}", disabled=True) for index, line in enumerate(startup_progress_lines(state))],
            step_title="FuckPTA",
            step_subtitle="正在检查环境并准备工作区",
            footer_summary="启动完成后进入首页。",
            is_loading_screen=True,
        )

    if state.center_view == ScreenMode.HOME:
        return _present_home(state)
    if state.center_view == ScreenMode.API_CONFIG:
        return _present_api_config(state)
    if state.center_view == ScreenMode.PTA_LOGIN:
        return _present_pta_login(state)
    if state.center_view == ScreenMode.PREFERENCES:
        return _present_preferences(state)
    if state.center_view == ScreenMode.SETS:
        return _present_sets(state)
    if state.center_view == ScreenMode.PROBLEMS:
        return _present_problems(state)
    if state.center_view == ScreenMode.QUEUE:
        return _present_queue(state)
    if state.center_view == ScreenMode.ATTEMPTS:
        return _present_attempts(state)

    return CenterPanelViewModel(title="首页", rows=[ListRow("暂无内容", row_id="empty", disabled=True)])


def present_center_rows(state) -> list[ListRow]:
    return present_center_panel(state).rows


def _present_home(state) -> CenterPanelViewModel:
    rows: list[ListRow] = []
    api_ready = _api_ready(state)
    pta_ready = _pta_ready(state)

    rows.append(ListRow(_home_api_label(state, api_ready), row_id="home-open-api"))
    rows.append(ListRow(_home_login_label(state, pta_ready), row_id="home-open-login"))
    rows.append(ListRow(_home_sets_label(state, api_ready, pta_ready), row_id="home-open-sets"))
    if state.queue.current_task is not None:
        rows.append(ListRow("恢复上次任务", row_id="home-open-queue"))
    rows.append(ListRow("偏好设置", row_id="home-open-preferences"))

    return CenterPanelViewModel(
        title=_home_title(state, api_ready, pta_ready),
        rows=rows,
        step_title="FuckPTA",
        step_subtitle=_home_subtitle(state, api_ready, pta_ready),
        footer_summary="↑↓ 选择，Enter 进入，Esc 返回。",
        preferred_index=_home_preferred_index(api_ready, pta_ready, state.queue.current_task is not None),
    )


def _present_api_config(state) -> CenterPanelViewModel:
    rows = [
        ListRow(_field_row_text("API Key", _api_key_label(state)), row_id="api-edit-key"),
        ListRow(_field_row_text("求解配置", state.onboarding.solver_profile_input or state.preferences.solver_profile), row_id="api-edit-solver"),
        ListRow(_field_row_text("队列并发", str(state.onboarding.queue_concurrency_input or state.preferences.queue_concurrency)), row_id="api-edit-queue"),
        ListRow("保存配置", row_id="api-save"),
        ListRow("返回", row_id="api-back"),
    ]
    return CenterPanelViewModel(
        title="API 配置",
        rows=rows,
        step_title="API 配置",
        step_subtitle=_api_config_subtitle(state),
        footer_summary="↑↓ 选择字段或操作，Enter 执行，Esc 返回。",
    )


def _present_pta_login(state) -> CenterPanelViewModel:
    ready = _pta_ready(state)
    rows = [
        ListRow("重新登录" if ready else "启动浏览器登录", row_id="login-open-browser"),
        ListRow("确认已完成登录", row_id="login-confirm"),
        ListRow("返回", row_id="login-back"),
    ]
    return CenterPanelViewModel(
        title="PTA 登录",
        rows=rows,
        step_title="PTA 登录",
        step_subtitle=_pta_login_subtitle(state, ready),
        footer_summary="↑↓ 选择，Enter 执行，Esc 返回。",
        preferred_index=0,
    )


def _present_preferences(state) -> CenterPanelViewModel:
    rows = [
        ListRow(_field_row_text("求解配置", state.onboarding.solver_profile_input or state.preferences.solver_profile), row_id="prefs-edit-solver"),
        ListRow(_field_row_text("队列并发", str(state.onboarding.queue_concurrency_input or state.preferences.queue_concurrency)), row_id="prefs-edit-queue"),
        ListRow("保存偏好", row_id="prefs-save"),
        ListRow("返回", row_id="prefs-back"),
    ]
    return CenterPanelViewModel(
        title="偏好设置",
        rows=rows,
        step_title="偏好设置",
        step_subtitle="只保留会影响后续队列运行的偏好项。",
        footer_summary="↑↓ 选择字段或操作，Enter 执行，Esc 返回。",
    )


def _present_sets(state) -> CenterPanelViewModel:
    rows = _problem_set_rows(state)
    if not rows:
        rows = [ListRow("暂无题集，请先刷新", row_id="sets-empty", disabled=True)]
    return CenterPanelViewModel(
        title="题集列表",
        rows=rows,
        step_title="题集列表",
        step_subtitle="进入某个题集后再选择题目。",
        footer_summary="↑↓ 选择题集，Enter 进入，Esc 返回。",
    )


def _present_problems(state) -> CenterPanelViewModel:
    rows = _problem_rows(state)
    selection_count = state.selection_count()
    if selection_count > 0:
        rows.append(ListRow(f"开始运行（{selection_count} 项）", row_id="problems-start-run"))
        rows.append(ListRow("清空选择", row_id="problems-clear-selection"))
    if not rows:
        rows = [ListRow("当前题集暂无题目", row_id="problems-empty", disabled=True)]
    return CenterPanelViewModel(
        title="题目列表",
        rows=rows,
        step_title="题目列表",
        step_subtitle=_problem_step_subtitle(state),
        footer_summary="Enter 选择或取消，Esc 返回。",
    )


def _present_queue(state) -> CenterPanelViewModel:
    rows = _queue_rows(state)
    if not rows:
        rows = [ListRow("当前队列暂无条目", row_id="queue-empty", disabled=True)]
    return CenterPanelViewModel(
        title="队列",
        rows=rows,
        step_title="队列",
        step_subtitle="查看当前运行进度，进入尝试记录查看细节。",
        footer_summary="↑↓ 选择，Enter 查看，Esc 返回。",
    )


def _present_attempts(state) -> CenterPanelViewModel:
    rows = _attempt_rows(state)
    if not rows:
        rows = [ListRow("当前条目暂无尝试记录", row_id="attempts-empty", disabled=True)]
    return CenterPanelViewModel(
        title="尝试记录",
        rows=rows,
        step_title="尝试记录",
        step_subtitle="当前记录会在右侧展示详细内容。",
        footer_summary="↑↓ 选择记录，Esc 返回。",
    )


def _home_title(state, api_ready: bool, pta_ready: bool) -> str:
    if not api_ready:
        return "先配置 API"
    if not pta_ready:
        return "先登录 PTA"
    if state.queue.current_task is not None:
        return "继续上次任务"
    if state.data.problem_sets or state.data.problem_set_cards:
        return "进入题集列表"
    return "准备工作区"


def _home_subtitle(state, api_ready: bool, pta_ready: bool) -> str:
    if not api_ready:
        return "先保存 API Key 和模型配置。"
    if not pta_ready:
        return "先完成 PTA 登录，再进入题集。"
    if state.queue.current_task is not None:
        return "已有未完成队列，可以直接恢复。"
    if state.data.problem_sets or state.data.problem_set_cards:
        return "环境已就绪，可以进入题集选择题目。"
    return "环境已就绪，先刷新题集。"


def _home_preferred_index(api_ready: bool, pta_ready: bool, has_queue: bool) -> int:
    if not api_ready:
        return 0
    if not pta_ready:
        return 1
    if has_queue:
        return 3
    return 2


def _home_api_label(state, api_ready: bool) -> str:
    if api_ready:
        return "API 配置"
    return "API 配置（未完成）"


def _home_login_label(state, pta_ready: bool) -> str:
    if pta_ready:
        return "PTA 登录（已完成）"
    return "PTA 登录（未完成）"


def _home_sets_label(state, api_ready: bool, pta_ready: bool) -> str:
    if not api_ready:
        return "题集列表（需先配置 API）"
    if not pta_ready:
        return "题集列表（需先登录 PTA）"
    if state.data.problem_sets or state.data.problem_set_cards:
        return "题集列表"
    return "题集列表（需要刷新）"


def _api_key_label(state) -> str:
    runtime = getattr(state, "ui", None)
    snapshot = read_value(runtime, "health_snapshot", default=None)
    api_state = str(read_value(read_value(snapshot, "api", default=None), "state", default=state.health.api_state))
    if api_state == "ready":
        return "已保存"
    return "未设置"


def _api_config_subtitle(state) -> str:
    snapshot = read_value(getattr(state, "ui", None), "health_snapshot", default=None)
    api_state = localize_text(read_value(read_value(snapshot, "api", default=None), "state", default=state.health.api_state))
    api_detail = localize_text(read_value(read_value(snapshot, "api", default=None), "detail", default=state.health.api_message))
    if api_detail:
        return f"API 状态：{api_state} · {api_detail}"
    return f"API 状态：{api_state}"


def _pta_login_subtitle(state, ready: bool) -> str:
    snapshot = read_value(getattr(state, "ui", None), "health_snapshot", default=None)
    pta_state = localize_text(read_value(read_value(snapshot, "pta", default=None), "state", default=state.health.pta_session_state))
    pta_detail = localize_text(read_value(read_value(snapshot, "pta", default=None), "detail", default=state.health.pta_message))
    if ready:
        return f"当前已登录 · {pta_detail or pta_state}"
    if pta_detail:
        return f"PTA 状态：{pta_state} · {pta_detail}"
    return f"PTA 状态：{pta_state}"


def _field_row_text(label: str, value: object) -> str:
    text = str(value or "").strip()
    return f"{label}：{text or '未设置'}"


def _problem_set_source(state) -> object | None:
    return read_value(getattr(state, "data", None), "problem_set_cards", default=None) or read_value(getattr(state, "data", None), "problem_sets", default=None)


def _problem_source(state) -> object | None:
    problem_cards_by_set = read_value(getattr(state, "data", None), "problem_cards_by_set", default=None)
    if isinstance(problem_cards_by_set, dict):
        return problem_cards_by_set.get(state.current_problem_set_id)
    cache = read_value(getattr(state, "data", None), "problem_cache", default=None)
    if isinstance(cache, dict):
        return cache.get(state.current_problem_set_id)
    return None


def _queue_source(state) -> object | None:
    return read_value(getattr(state, "queue", None), "snapshot", "queue_snapshot", default=None) or state.queue.current_task


def _attempt_source(state) -> object | None:
    return read_value(getattr(state, "data", None), "attempt_list_snapshot", default=None) or read_value(getattr(state, "data", None), "attempts_for_current_item", default=None)


def _problem_set_rows(state) -> list[ListRow]:
    source = _problem_set_source(state)
    rows: list[ListRow] = []
    if source is not None:
        items = read_items(source, "cards", "rows", "items")
        if not items and isinstance(source, list):
            items = list(source)
        for item in items:
            prompt = _problem_set_prompt(item)
            if prompt:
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
            if prompt:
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
    for item in state.data.problem_cache.get(state.current_problem_set_id, []):
        selected = bool(read_value(item, "selected", default=False))
        rows.append(ListRow(_problem_prompt(item, selected=selected), payload=item, row_id=item.problem_id))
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

    rows: list[ListRow] = []
    for index, item in enumerate(items):
        prompt = _queue_prompt(item, is_current=index == selected_index)
        if prompt:
            rows.append(
                ListRow(
                    prompt,
                    payload=item,
                    row_id=str(read_value(item, "row_id", "item_id", "id", default=str(index))),
                    disabled=bool(read_value(item, "disabled", default=False)),
                )
            )

    if _queue_submit_available(source):
        rows.append(ListRow("提交当前版本", row_id="queue-submit-current"))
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
            if prompt:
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


def _present_attempt_row(state, attempt: AttemptRecord) -> ListRow:
    result = localize_text(attempt.submission_result.kind if attempt.submission_result else "generated")
    edited = " 已编辑" if attempt.manually_edited else ""
    selected_index = state.center_index(ScreenMode.ATTEMPTS)
    attempts = state.data.attempts_for_current_item
    selected_attempt_id = attempts[selected_index].attempt_id if 0 <= selected_index < len(attempts) else ""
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
    return f"{prefix} {title}" + (f"  |  {compact}" if compact else "")


def _problem_prompt(item: object, *, selected: bool = False) -> str:
    explicit = read_text_block(item, "display_text", "row_text")
    if explicit:
        return localize_text(explicit)
    label = str(read_value(item, "label", "problem_label", default="")).strip()
    title = str(read_value(item, "display_title", "title", "problem_title", "name", default="")).strip()
    status = localize_text(read_value(item, "display_status", default=""))
    prefix = "[x]" if selected or bool(read_value(item, "selected", default=False)) else "[ ]"
    body = f"{prefix} {label} {title}".strip()
    return body + (f"  |  {status}" if status else "")


def _queue_prompt(item: object, *, is_current: bool) -> str:
    explicit = read_text_block(item, "display_text", "row_text")
    if explicit:
        return localize_text(explicit)
    problem = read_value(item, "problem", default=None)
    label = str(read_value(item, "label", "problem_label", default=read_value(problem, "label", "problem_label", default="")) or "").strip()
    title = str(read_value(item, "title", "display_title", "problem_title", default=read_value(problem, "title", "problem_title", default="")) or "").strip()
    stage = localize_text(read_value(item, "stage_label", default=""))
    status = localize_text(read_value(item, "status_badge", "status_label", "status", default=""))
    attempts = read_value(item, "attempt_count", default=None)
    body = f"{label} {title}".strip() or str(read_value(item, "name", "id", default="")).strip()
    prefix = ">" if is_current else " "
    suffix_parts = [part for part in (status, stage) if part]
    if attempts not in {None, ""}:
        suffix_parts.append(f"尝试 {attempts}")
    return f"{prefix} {body}" + (f"  |  {' | '.join(suffix_parts)}" if suffix_parts else "")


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


def _problem_step_subtitle(state) -> str:
    set_card = _current_problem_set_card(state)
    title = ""
    if set_card is not None:
        title = str(read_value(set_card, "display_title", "raw_name", default="")).strip()
    elif state.current_problem_set_id:
        title = state.current_problem_set_id
    if title:
        return f"当前题集：{title}"
    return "在当前题集中选择题目。"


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


def _api_ready(state) -> bool:
    snapshot = read_value(getattr(state, "ui", None), "health_snapshot", default=None)
    return str(read_value(read_value(snapshot, "api", default=None), "state", default=state.health.api_state)) == "ready"


def _pta_ready(state) -> bool:
    snapshot = read_value(getattr(state, "ui", None), "health_snapshot", default=None)
    return str(read_value(read_value(snapshot, "pta", default=None), "state", default=state.health.pta_session_state)) == "ready"


def _queue_submit_available(source: object | None) -> bool:
    if source is None:
        return False
    actions = read_value(source, "available_actions", default=None) or []
    if isinstance(actions, (list, tuple)) and "submit_current" in [str(item) for item in actions]:
        return True
    current = read_value(source, "current", default=None) or source
    return bool(read_value(current, "last_attempt_id", default="")) and str(read_value(current, "status", default="")) not in {"accepted", "skipped"}
