"""Context-detail presenter for the guided page-flow TUI."""

from __future__ import annotations

from difflib import unified_diff

from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary
from domain.enums import OnboardingStep, RightPanelMode, ScreenMode
from tui.view_models import ListRow, PendingProblemViewModel, RightPanelViewModel, read_items, read_text_block, read_value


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
    if state.ui.right_panel_mode != RightPanelMode.TASK_LIST:
        return _selection_rows(state)
    return _pending_selection_rows(state)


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
        return str(explicit)
    if state.center_view == ScreenMode.ONBOARDING:
        return "Setup Context"
    if state.center_view == ScreenMode.SETS:
        return "Set Context"
    if state.center_view == ScreenMode.PROBLEMS:
        return "Problem Context"
    if state.center_view == ScreenMode.REVIEW_SELECTION:
        return "Selection Context"
    if state.center_view == ScreenMode.QUEUE:
        return "Queue Context"
    if state.center_view == ScreenMode.ATTEMPTS:
        attempt = _selected_attempt(state)
        return f"Attempt v{attempt.version}" if attempt is not None else "Attempt Context"
    return "Context"


def _supplement_title(state, supplement_snapshot: object | None) -> str:
    explicit = read_value(supplement_snapshot, "title", "supplement_title", default=None)
    if explicit:
        return str(explicit)
    if state.center_view == ScreenMode.ONBOARDING:
        return "Setup Status"
    if state.center_view == ScreenMode.REVIEW_SELECTION:
        return "Review Actions"
    if state.center_view == ScreenMode.QUEUE:
        return "Queue Actions"
    if state.center_view == ScreenMode.ATTEMPTS:
        return "Attempt Modes"
    if state.ui.right_panel_mode == RightPanelMode.TASK_LIST:
        return "Selected Scope"
    return "Selection Summary"


def _present_detail_body(state, detail_snapshot: object | None) -> str:
    explicit = read_text_block(detail_snapshot, "body", "detail_body", "text", "content")
    if explicit:
        return explicit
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
    return "Select a problem set or queue item."


def _onboarding_detail(state) -> str:
    auth_result = read_value(state.onboarding, "auth_result", default=None)
    if state.onboarding.step == OnboardingStep.API_CONFIG:
        return "\n".join(
            [
                "API configuration is required before the solver can run.",
                f"Solver profile: {state.onboarding.solver_profile_input or state.preferences.solver_profile}",
                f"Queue concurrency: {state.onboarding.queue_concurrency_input or state.preferences.queue_concurrency}",
            ]
        )
    if state.onboarding.step == OnboardingStep.PTA_LOGIN:
        lines = [
            "Finish PTA login in the browser, then confirm inside the TUI.",
            f"PTA status: {_health_pta_label(state)}",
        ]
        if auth_result is not None:
            error_kind = str(read_value(auth_result, "error_kind", default="") or "")
            detail = read_text_block(auth_result, "detail", "message", "body")
            browser_label = str(read_value(auth_result, "browser_label", default="") or "")
            next_action = str(read_value(auth_result, "next_action", default="") or "")
            if error_kind:
                lines.append(f"Issue: {error_kind}")
            if browser_label:
                lines.append(f"Browser: {browser_label}")
            if next_action and next_action != "none":
                lines.append(f"Next action: {next_action}")
            if detail:
                lines.append(detail)
            return "\n".join(lines)
        if state.onboarding.last_auth_error_kind:
            lines.extend([f"Issue: {state.onboarding.last_auth_error_kind}", state.onboarding.last_auth_message or "-"])
        return "\n".join(lines)
    return "Setup complete."


def _selected_set_detail(state) -> str:
    cards = read_value(getattr(state, "data", None), "problem_set_cards", default=None)
    index = state.center_index(ScreenMode.SETS)
    if isinstance(cards, list) and 0 <= index < len(cards):
        item = cards[index]
        selected = "yes" if bool(read_value(item, "selected", default=False)) else "no"
        return "\n".join(
            [
                f"Title: {read_value(item, 'display_title', 'raw_name', default='-')}",
                f"Subtitle: {read_value(item, 'display_subtitle', default='-') or '-'}",
                f"Deadline: {read_value(item, 'display_deadline', 'deadline', default='-') or '-'}",
                f"Status: {read_value(item, 'display_status', default='-') or '-'}",
                f"Problems: {read_value(item, 'problem_count_label', default='-') or '-'}",
                f"Selected whole set: {selected}",
                "",
                "Enter opens the set. Space selects the whole set.",
            ]
        )
    if not (0 <= index < len(state.data.problem_sets)):
        return "Select a problem set."
    item = state.data.problem_sets[index]
    return "\n".join(
        [
            f"Name: {item.name}",
            f"Course: {item.course_name or '-'}",
            f"Teacher: {item.teacher_name or '-'}",
            f"Deadline: {item.deadline or '-'}",
            f"Problems: {item.problem_count if item.problem_count is not None else '-'}",
        ]
    )


def _selected_problem_detail(state) -> str:
    cards_by_set = read_value(getattr(state, "data", None), "problem_cards_by_set", default=None)
    if isinstance(cards_by_set, dict):
        cards = cards_by_set.get(state.current_problem_set_id)
        index = state.center_index(ScreenMode.PROBLEMS)
        if isinstance(cards, list) and 0 <= index < len(cards):
            item = cards[index]
            selected = "yes" if bool(read_value(item, "selected", default=False)) else "no"
            return "\n".join(
                [
                    f"Problem: {read_value(item, 'label', default='')} {read_value(item, 'display_title', 'raw_title', default='')}".strip(),
                    f"Accepted: {'yes' if bool(read_value(item, 'accepted', default=False)) else 'no'}",
                    f"Status: {read_value(item, 'display_status', default='-') or '-'}",
                    f"Selected individually: {selected}",
                    "",
                    "Space toggles this problem. Enter stays in browse mode and refreshes context here.",
                ]
            )
    problems = state.data.problem_cache.get(state.current_problem_set_id, [])
    index = state.center_index(ScreenMode.PROBLEMS)
    if not (0 <= index < len(problems)):
        return "Select a problem."
    item = problems[index]
    return "\n".join(
        [
            f"Problem: {item.label} {item.title}".strip(),
            f"Accepted: {'yes' if item.accepted else 'no'}",
            f"Status: {item.status_text or '-'}",
            f"Cached content: {'yes' if item.content_snapshot else 'no'}",
        ]
    )


def _review_detail(state) -> str:
    row = _review_selected_row(state)
    if row is None:
        return "\n".join(
            [
                "Review the final queue scope before preparation.",
                f"Selected sets: {len(state.selected_sets)}",
                f"Selected problems: {sum(len(items) for items in state.selected_problems_by_set.values())}",
                "",
                f"Submission policy: {state.preferences.submission_policy}",
                f"Solver profile: {state.preferences.solver_profile}",
                f"Queue concurrency: {state.preferences.queue_concurrency}",
            ]
        )
    if row.row_id.startswith("set:"):
        set_id = row.row_id.split(":", 1)[1]
        return "\n".join(
            [
                "Whole-set selection",
                f"Set id: {set_id}",
                str(read_value(row.payload, "display_title", "raw_name", default=set_id)),
                "",
                "This will enqueue every problem from the selected set.",
                "Use Z on the set page to toggle the whole set, or X here to clear all.",
            ]
        )
    _, set_id, problem_id = row.row_id.split(":", 2)
    return "\n".join(
        [
            "Problem selection",
            f"Set id: {set_id}",
            f"Problem id: {problem_id}",
            str(read_value(row.payload, "display_title", "raw_title", "title", default=problem_id)),
            "",
            "Use X here to clear all, or remove this problem from the selected scope with Space.",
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
            return explicit
        summary = read_value(snapshot, "summary", default=None)
        current = read_value(snapshot, "current", default=None)
        blocking_issue = read_value(snapshot, "blocking_issue", default=None)
        available_actions = read_value(snapshot, "available_actions", default=None) or []
        lines = [
            f"Task: {read_value(snapshot, 'title', default='-')}",
            f"Lifecycle: {read_value(snapshot, 'lifecycle', default='-')}",
        ]
        if summary is not None:
            lines.append(
                "Accepted: {accepted}  Failed: {failed}  Pending: {pending}  Running: {running}".format(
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
                    f"Current item: {read_value(current, 'problem_label', default='')} {read_value(current, 'problem_title', default='')}".strip(),
                    f"Stage: {read_value(current, 'stage_label', 'stage', default='-') or '-'}",
                    f"Status: {read_value(current, 'status', default='-') or '-'}",
                    f"Next action: {read_value(current, 'next_action_label', default='-') or '-'}",
                    f"Attempts: {read_value(current, 'attempt_count', default=0)}",
                ]
            )
        if available_actions:
            lines.extend(["", f"Actions: {', '.join(str(item) for item in available_actions)}"])
        if blocking_issue is not None:
            lines.extend(
                [
                    "",
                    f"Blocked: {read_value(blocking_issue, 'title', default='Issue')}",
                    read_text_block(blocking_issue, "detail", "body", "message"),
                ]
            )
        last_message = str(read_value(snapshot, "last_message", default="") or "")
        if last_message:
            lines.extend(["", f"Last event: {last_message}"])
        return "\n".join(line for line in lines if line is not None)

    task = state.queue.current_task
    if task is None:
        return "No queue prepared."
    counts = task.counts()
    item = task.current_item()
    lines = [
        f"Task: {task.title}",
        f"Task status: {task.status}",
        f"Queue lifecycle: {state.queue.lifecycle}",
        f"Submission policy: {task.preferences.submission_policy}",
        f"Accepted: {counts['accepted']}  Failed: {counts['failed']}  Pending: {counts['pending']}",
    ]
    if item is not None:
        lines.extend(
            [
                "",
                f"Current item: {item.problem.label} {item.problem.title}".strip(),
                f"Item status: {item.status}",
                f"Attempts: {item.attempt_count}",
                f"Last result: {item.last_result.kind if item.last_result else '-'}",
                f"Manual submit: {'available' if _manual_submit_available(item) else 'not ready'}",
            ]
        )
    if state.queue.last_event_message:
        lines.extend(["", f"Last event: {state.queue.last_event_message}"])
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
                return read_text_block(snapshot_attempt, "code", "body", "content") or "(empty code)"
            if mode == "prompt":
                return read_text_block(snapshot_attempt, "prompt", "body", "content") or "(empty prompt)"
            if mode == "diff":
                return _attempt_diff_snapshot(state, snapshot)
            return "\n".join(
                [
                    f"Version: v{read_value(snapshot_attempt, 'version', default='-')}",
                    f"Verdict: {read_value(snapshot_attempt, 'verdict', default='generated')}",
                    f"Manual edit: {'yes' if bool(read_value(snapshot_attempt, 'manually_edited', default=False)) else 'no'}",
                    f"Feedback: {read_text_block(snapshot_attempt, 'judge_feedback') or '-'}",
                ]
            )
        selected = _selected_attempt(state)
        detail_by_mode = read_value(snapshot, "detail_by_mode", "detail_panels", default=None)
        if selected is not None and isinstance(detail_by_mode, dict):
            explicit = read_text_block(detail_by_mode.get(mode), "body", "text", "content")
            if explicit:
                return explicit
    selected = _selected_attempt(state)
    if selected is None:
        return "No attempts recorded for this queue item yet."
    if mode == "code":
        return selected.code or "(empty code)"
    if mode == "prompt":
        return selected.prompt or "(empty prompt)"
    if mode == "diff":
        return _attempt_diff(state.data.attempts_for_current_item, selected)
    return "\n".join(
        [
            f"Version: v{selected.version}",
            f"Result: {selected.submission_result.kind if selected.submission_result else 'not submitted'}",
            f"Manual edit: {'yes' if selected.manually_edited else 'no'}",
            f"Feedback: {selected.judge_feedback or '-'}",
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
        return "No previous attempt to diff against."
    diff = unified_diff(
        previous.code.splitlines(),
        attempt.code.splitlines(),
        fromfile=f"v{previous.version}",
        tofile=f"v{attempt.version}",
        lineterm="",
    )
    output = "\n".join(diff)
    return output or "No code changes."


def _onboarding_rows(state) -> list[ListRow]:
    rows = [
        ListRow(f"API: {_health_api_label(state)}", row_id="onboarding-api-status", disabled=True),
        ListRow(f"PTA: {_health_pta_label(state)}", row_id="onboarding-pta-status", disabled=True),
    ]
    if state.onboarding.step == OnboardingStep.API_CONFIG:
        rows.append(ListRow("Next: PTA login after saving API settings", row_id="onboarding-next", disabled=True))
    elif state.onboarding.step == OnboardingStep.PTA_LOGIN:
        rows.append(ListRow("Next: refresh problem sets after login", row_id="onboarding-next", disabled=True))
    if state.onboarding.last_auth_error_kind:
        rows.append(ListRow(f"Issue: {state.onboarding.last_auth_error_kind}", row_id="onboarding-issue", disabled=True))
    return rows


def _selection_rows(state) -> list[ListRow]:
    return [
        ListRow(f"Selected sets: {len(state.selected_sets)}", row_id="selected-sets", disabled=True),
        ListRow(
            f"Selected problems: {sum(len(items) for items in state.selected_problems_by_set.values())}",
            row_id="selected-problems",
            disabled=True,
        ),
        ListRow("Open preferences", row_id="preferences"),
    ]


def _pending_selection_rows(state) -> list[ListRow]:
    rows: list[ListRow] = []
    for problem_set in state.data.problem_sets:
        set_id = problem_set.problem_set_id
        problems = state.data.problem_cache.get(set_id, [])
        if set_id in state.selected_sets:
            rows.append(
                ListRow(
                    f"[Set] {problem_set.name}",
                    payload=PendingProblemViewModel(set_id=set_id, set_title=problem_set.name),
                    row_id=f"set:{set_id}",
                )
            )
            continue
        selected_problem_ids = state.selected_problems_by_set.get(set_id, set())
        for problem in problems:
            if problem.problem_id in selected_problem_ids:
                rows.append(
                    ListRow(
                        f"{problem.label} {problem.title}",
                        payload=PendingProblemViewModel(
                            set_id=problem_set.problem_set_id,
                            set_title=problem_set.name,
                            problem_id=problem.problem_id,
                            problem_label=problem.label,
                            problem_title=problem.title,
                        ),
                        row_id=problem.problem_id,
                    )
                )
    return rows


def _review_rows(state) -> list[ListRow]:
    rows = [
        ListRow("Space prepares the queue", row_id="review-prepare"),
        ListRow("X clears the full selection", row_id="review-clear"),
    ]
    if state.selection_count() == 0:
        rows.append(ListRow("Nothing selected yet.", row_id="review-empty", disabled=True))
    else:
        rows.append(ListRow(f"Selection size: {state.selection_count()}", row_id="review-size", disabled=True))
    return rows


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
            ListRow(f"Lifecycle: {read_value(snapshot, 'lifecycle', default='-')}", row_id="queue-lifecycle", disabled=True),
            ListRow(
                f"Current: {read_value(current, 'problem_label', default='')} {read_value(current, 'problem_title', default='')}".strip() or "Current: -",
                row_id="queue-current-item",
                disabled=True,
            ),
        ]
        submit_available = "submit_current" in actions
        rows.append(
            ListRow(
                "Enter opens attempts. S submits current version." if submit_available else "Enter opens attempts for review history.",
                row_id="queue-open-attempts",
            )
        )
        blocking_issue = read_value(snapshot, "blocking_issue", default=None)
        if blocking_issue is not None:
            rows.append(ListRow(f"Blocked: {read_value(blocking_issue, 'title', default='Issue')}", row_id="queue-blocking-issue", disabled=True))
        last_message = str(read_value(snapshot, "last_message", default="") or "")
        if last_message:
            rows.append(ListRow(f"Last event: {last_message}", row_id="queue-last-event", disabled=True))
        return rows

    task = state.queue.current_task
    if task is None:
        return [ListRow("Prepare a queue to review run state.", row_id="queue-empty", disabled=True)]
    item = task.current_item()
    rows = [
        ListRow(f"Policy: {task.preferences.submission_policy}", row_id="queue-policy", disabled=True),
        ListRow(f"Lifecycle: {state.queue.lifecycle}", row_id="queue-lifecycle", disabled=True),
    ]
    if item is None:
        rows.append(ListRow("No current queue item.", row_id="queue-no-item", disabled=True))
        return rows
    rows.extend(
        [
            ListRow(f"Current: {item.problem.label} {item.problem.title}".strip(), row_id="queue-current-item", disabled=True),
            ListRow(
                "Enter opens attempts. S submits current version." if _manual_submit_available(item) else "Enter opens attempts for review history.",
                row_id="queue-open-attempts",
            ),
        ]
    )
    if state.queue.last_event_message:
        rows.append(ListRow(f"Last event: {state.queue.last_event_message}", row_id="queue-last-event", disabled=True))
    return rows


def _attempt_mode_rows(state) -> list[ListRow]:
    snapshot = read_value(getattr(state, "data", None), "attempt_list_snapshot", default=None) or read_value(
        state,
        "attempt_list_snapshot",
        default=None,
    )
    selected_snapshot = _selected_attempt_snapshot(state)
    if snapshot is not None and selected_snapshot is not None:
        diff_label = "Diff"
        if _selected_attempt_snapshot_index(state) <= 0:
            diff_label = "Diff (needs previous version)"
        return [
            _mode_row("result", state.ui.attempt_detail_mode, "Result"),
            _mode_row("code", state.ui.attempt_detail_mode, "Code"),
            _mode_row("diff", state.ui.attempt_detail_mode, diff_label),
            _mode_row("prompt", state.ui.attempt_detail_mode, "Prompt"),
            ListRow(f"Selected: v{read_value(selected_snapshot, 'version', default='-')} / {read_value(selected_snapshot, 'verdict', default='generated')}", row_id="attempt-selected", disabled=True),
        ]
    if snapshot is not None:
        mode_rows = _rows_from_snapshot(read_value(snapshot, "modes", "mode_rows", default=None))
        if mode_rows:
            return mode_rows

    attempt = _selected_attempt(state)
    diff_label = "Diff"
    if attempt is None or attempt.version <= 1:
        diff_label = "Diff (needs previous version)"
    rows = [
        _mode_row("result", state.ui.attempt_detail_mode, "Result"),
        _mode_row("code", state.ui.attempt_detail_mode, "Code"),
        _mode_row("diff", state.ui.attempt_detail_mode, diff_label),
        _mode_row("prompt", state.ui.attempt_detail_mode, "Prompt"),
    ]
    if attempt is None:
        rows.append(ListRow("No attempt selected yet.", row_id="attempt-empty", disabled=True))
    else:
        rows.append(ListRow(f"Selected: v{attempt.version} / {attempt.submission_result.kind if attempt.submission_result else 'generated'}", row_id="attempt-selected", disabled=True))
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
                prompt,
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
        return "No previous attempt to diff against."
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
    return output or "No code changes."


def _health_api_label(state) -> str:
    snapshot = read_value(getattr(state, "ui", None), "health_snapshot", default=None)
    if snapshot is not None:
        label = read_value(read_value(snapshot, "api", default=None), "label", "state", default=None)
        if label:
            return str(label)
    return state.health.api_label()


def _health_pta_label(state) -> str:
    snapshot = read_value(getattr(state, "ui", None), "health_snapshot", default=None)
    if snapshot is not None:
        label = read_value(read_value(snapshot, "pta", default=None), "label", "state", default=None)
        if label:
            return str(label)
    return state.health.pta_label()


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
