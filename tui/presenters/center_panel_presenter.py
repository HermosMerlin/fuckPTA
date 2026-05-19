"""Center panel presenter."""

from __future__ import annotations

from app_models import AttemptRecord
from domain.enums import OnboardingStep, ScreenMode
from tui.view_models import CenterPanelViewModel, ListRow, read_items, read_text_block, read_value


def present_center_panel(state) -> CenterPanelViewModel:
    if state.center_view == ScreenMode.ONBOARDING:
        rows = _present_onboarding_rows(state)
        return CenterPanelViewModel(title="Onboarding", rows=rows)

    if state.loading_problem_set_id and state.center_view == ScreenMode.PROBLEMS:
        if not state.data.problem_cache.get(state.loading_problem_set_id):
            return CenterPanelViewModel(
                title="Problems",
                rows=[ListRow("Loading problems...", row_id=state.loading_problem_set_id, disabled=True)],
            )

    if state.center_view == ScreenMode.SETS:
        return CenterPanelViewModel(
            title=_source_title(_problem_set_source(state), "Problem Sets"),
            rows=_problem_set_rows(state),
        )

    if state.center_view == ScreenMode.PROBLEMS:
        set_id = state.current_problem_set_id
        error = state.data.problem_load_error_by_set.get(set_id)
        if error and not state.data.problem_cache.get(set_id):
            return CenterPanelViewModel(
                title="Problems",
                rows=[ListRow(f"Load failed: {error}", row_id=set_id, disabled=True)],
            )
        return CenterPanelViewModel(
            title=_source_title(_problem_source(state), "Problems"),
            rows=_problem_rows(state),
        )

    if state.center_view == ScreenMode.QUEUE:
        rows = _queue_rows(state)
        if rows:
            return CenterPanelViewModel(
                title=_source_title(_queue_source(state), "Queue"),
                rows=rows,
            )
        return CenterPanelViewModel(
            title="Queue",
            rows=[ListRow("No queue prepared.", row_id="empty", disabled=True)],
        )

    if state.center_view == ScreenMode.ATTEMPTS:
        rows = _attempt_rows(state)
        if rows:
            return CenterPanelViewModel(
                title=_source_title(_attempt_source(state), "Attempts"),
                rows=rows,
            )
        return CenterPanelViewModel(
            title="Attempts",
            rows=[ListRow("No attempts for the selected item yet.", row_id="attempts", disabled=True)],
        )

    return CenterPanelViewModel(title="Center", rows=[])


def present_center_rows(state) -> list[ListRow]:
    return present_center_panel(state).rows


def _source_title(source: object | None, fallback: str) -> str:
    return str(read_value(source, "title", "panel_title", default=fallback) or fallback)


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
    if source is not None:
        rows = []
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
    return [ListRow(item.name, payload=item, row_id=item.problem_set_id) for item in state.data.problem_sets]


def _problem_rows(state) -> list[ListRow]:
    source = _problem_source(state)
    if source is not None:
        rows = []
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
        ListRow(
            f"{item.label} {item.title}".strip(),
            payload=item,
            row_id=item.problem_id,
        )
        for item in state.data.problem_cache.get(state.current_problem_set_id, [])
    ]


def _queue_rows(state) -> list[ListRow]:
    source = _queue_source(state)
    if source is None:
        return []
    items = read_items(source, "cards", "rows", "items")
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
    items = read_items(source, "rows", "attempts", "items")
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
            ListRow("Open API and queue configuration", row_id="onboarding-api"),
            ListRow(
                f"Solver profile: {state.onboarding.solver_profile_input or state.preferences.solver_profile}",
                row_id="onboarding-profile",
                disabled=True,
            ),
            ListRow(
                f"Queue concurrency: {state.onboarding.queue_concurrency_input or state.preferences.queue_concurrency}",
                row_id="onboarding-concurrency",
                disabled=True,
            ),
        ]
    if state.onboarding.step == OnboardingStep.PTA_LOGIN:
        return [
            ListRow("Open PTA login browser", row_id="onboarding-login"),
            ListRow("Confirm login after browser auth", row_id="onboarding-confirm"),
            ListRow(
                f"PTA status: {state.health.pta_label()}",
                row_id="onboarding-status",
                disabled=True,
            ),
        ]
    return [ListRow("Setup complete.", row_id="onboarding-done", disabled=True)]


def _present_attempt_row(state, attempt: AttemptRecord) -> ListRow:
    result = attempt.submission_result.kind if attempt.submission_result else "generated"
    edited = " edited" if attempt.manually_edited else ""
    selected_index = state.center_index(ScreenMode.ATTEMPTS)
    selected_attempt_id = ""
    attempts = state.data.attempts_for_current_item
    if 0 <= selected_index < len(attempts):
        selected_attempt_id = attempts[selected_index].attempt_id
    marker = ">" if selected_attempt_id == attempt.attempt_id else " "
    return ListRow(
        f"{marker} v{attempt.version} [{result}]{edited}",
        payload=attempt,
        row_id=attempt.attempt_id,
    )


def _problem_set_prompt(item: object) -> str:
    explicit = read_text_block(item, "display_text", "row_text", "prompt")
    if explicit:
        return explicit
    title = str(read_value(item, "display_title", "name", "title", "label", default="")).strip()
    subtitle = str(read_value(item, "display_subtitle", default="")).strip()
    deadline = str(read_value(item, "display_deadline", default="")).strip()
    status = str(read_value(item, "display_status", default="")).strip()
    count = str(read_value(item, "problem_count_label", default="")).strip()
    parts = [part for part in (title, subtitle, deadline, status, count) if part]
    return " | ".join(parts)


def _problem_prompt(item: object) -> str:
    explicit = read_text_block(item, "display_text", "row_text")
    if explicit:
        return explicit
    label = str(read_value(item, "label", "problem_label", default="")).strip()
    title = str(read_value(item, "display_title", "title", "problem_title", "name", default="")).strip()
    status = str(read_value(item, "display_status", default="")).strip()
    body = f"{label} {title}".strip()
    if status:
        return f"{body} [{status}]".strip()
    return body


def _queue_prompt(item: object, *, is_current: bool) -> str:
    explicit = read_text_block(item, "display_text", "row_text")
    if explicit:
        return explicit

    problem = read_value(item, "problem", default=None)
    label = str(read_value(item, "label", "problem_label", default=read_value(problem, "label", "problem_label", default="")) or "").strip()
    title = str(read_value(item, "title", "display_title", "problem_title", default=read_value(problem, "title", "problem_title", default="")) or "").strip()
    stage = str(read_value(item, "stage_label", default="") or "").strip()
    status = str(read_value(item, "status_badge", "status_label", "status", default="") or "").strip()
    attempts = read_value(item, "attempt_count", default=None)
    body = f"{label} {title}".strip() or str(read_value(item, "name", "id", default="")).strip()
    prefix = ">" if is_current else " "
    detail_parts = [part for part in (status, stage) if part]
    if attempts not in {None, ""}:
        detail_parts.append(f"attempts {attempts}")
    if detail_parts and body:
        return f"{prefix} [{' / '.join(detail_parts)}] {body}".strip()
    return f"{prefix} {body}".strip()


def _attempt_prompt(item: object, *, is_selected: bool) -> str:
    explicit = read_text_block(item, "display_text", "row_text")
    if explicit:
        return explicit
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
        parts.append(f"[{result}]")
    if edited:
        parts.append("edited")
    return " ".join(part for part in parts if part).strip()
