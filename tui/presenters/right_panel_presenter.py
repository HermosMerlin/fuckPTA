"""Right panel presenter."""

from __future__ import annotations

from difflib import unified_diff

from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, TaskItem
from domain.enums import OnboardingStep, RightPanelMode, ScreenMode
from tui.view_models import ListRow, PendingProblemViewModel, RightPanelViewModel


def present_right_panel(state) -> RightPanelViewModel:
    return RightPanelViewModel(
        detail_title=_detail_title(state),
        detail_body=_present_detail_body(state),
        supplement_title=_supplement_title(state),
        supplement_rows=present_right_rows(state),
    )


def present_right_rows(state) -> list[ListRow]:
    if state.center_view == ScreenMode.ONBOARDING:
        return _onboarding_rows(state)
    if state.center_view == ScreenMode.QUEUE:
        return _queue_rows(state)
    if state.center_view == ScreenMode.ATTEMPTS:
        return _attempt_mode_rows(state)
    if state.ui.right_panel_mode != RightPanelMode.TASK_LIST:
        return []
    if state.center_view not in {ScreenMode.SETS, ScreenMode.PROBLEMS}:
        return []

    rows: list[ListRow] = []
    for problem_set in state.data.problem_sets:
        set_id = problem_set.problem_set_id
        problems = state.data.problem_cache.get(set_id, [])
        if set_id in state.selected_sets:
            for problem in problems:
                rows.append(_pending_problem_row(problem_set, problem))
            continue

        selected_problem_ids = state.selected_problems_by_set.get(set_id, set())
        for problem in problems:
            if problem.problem_id in selected_problem_ids:
                rows.append(_pending_problem_row(problem_set, problem))
    return rows


def present_detail_body(state) -> str:
    return present_right_panel(state).detail_body


def _detail_title(state) -> str:
    if state.center_view == ScreenMode.QUEUE:
        return "Queue Review"
    if state.center_view == ScreenMode.ATTEMPTS:
        attempt = _selected_attempt(state)
        return f"Attempt v{attempt.version}" if attempt is not None else "Attempt Review"
    if state.center_view == ScreenMode.ONBOARDING:
        return "Setup Details"
    return "Details"


def _supplement_title(state) -> str:
    if state.center_view == ScreenMode.ONBOARDING:
        return "Setup Status"
    if state.center_view == ScreenMode.QUEUE:
        return "Queue Actions"
    if state.center_view == ScreenMode.ATTEMPTS:
        return "Attempt Modes"
    if state.right_panel_mode == RightPanelMode.TASK_LIST:
        return "Task List"
    return "Summary"


def _pending_problem_row(problem_set: ProblemSetSummary, problem: ProblemSummary) -> ListRow:
    return ListRow(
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


def _present_detail_body(state) -> str:
    if state.center_view == ScreenMode.ONBOARDING:
        return _onboarding_detail(state)
    if state.center_view == ScreenMode.SETS:
        return _selected_set_detail(state)
    if state.center_view == ScreenMode.PROBLEMS:
        return _selected_problem_detail(state)
    if state.center_view == ScreenMode.QUEUE:
        return _queue_detail(state)
    if state.center_view == ScreenMode.ATTEMPTS:
        return _attempt_detail(state)
    return "Select a problem set or queue item."


def _onboarding_detail(state) -> str:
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
            f"PTA status: {state.health.pta_label()}",
        ]
        if state.onboarding.last_auth_error_kind:
            lines.extend(
                [
                    f"Issue: {state.onboarding.last_auth_error_kind}",
                    state.onboarding.last_auth_message or "-",
                ]
            )
        return "\n".join(lines)
    return "Setup complete."


def _selected_set_detail(state) -> str:
    index = state.center_index(ScreenMode.SETS)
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


def _queue_detail(state) -> str:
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
                f"Review status: {_queue_review_status(task.preferences.submission_policy, item)}",
                f"Manual submit: {'available' if _manual_submit_available(item) else 'not ready'}",
            ]
        )
    if state.queue.last_event_message:
        lines.extend(["", f"Last event: {state.queue.last_event_message}"])
    return "\n".join(lines)


def _attempt_detail(state) -> str:
    attempt = _selected_attempt(state)
    if attempt is None:
        return "No attempts recorded for this queue item yet."
    mode = state.ui.attempt_detail_mode
    if mode == "code":
        return attempt.code or "(empty code)"
    if mode == "prompt":
        return attempt.prompt or "(empty prompt)"
    if mode == "diff":
        return _attempt_diff(state.data.attempts_for_current_item, attempt)
    return "\n".join(
        [
            f"Version: v{attempt.version}",
            f"Result: {attempt.submission_result.kind if attempt.submission_result else 'not submitted'}",
            f"Manual edit: {'yes' if attempt.manually_edited else 'no'}",
            f"Feedback: {attempt.judge_feedback or '-'}",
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
        ListRow(f"API: {state.health.api_label()}", row_id="onboarding-api-status", disabled=True),
        ListRow(f"PTA: {state.health.pta_label()}", row_id="onboarding-pta-status", disabled=True),
    ]
    if state.onboarding.step == OnboardingStep.API_CONFIG:
        rows.append(ListRow("Next: PTA login after saving API settings", row_id="onboarding-next", disabled=True))
    elif state.onboarding.step == OnboardingStep.PTA_LOGIN:
        rows.append(ListRow("Next: refresh problem sets after login", row_id="onboarding-next", disabled=True))
    if state.onboarding.last_auth_error_kind:
        rows.append(
            ListRow(
                f"Issue: {state.onboarding.last_auth_error_kind}",
                row_id="onboarding-issue",
                disabled=True,
            )
        )
    return rows


def _queue_rows(state) -> list[ListRow]:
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
            ListRow(
                f"Current: {item.problem.label} {item.problem.title}".strip(),
                row_id="queue-current-item",
                disabled=True,
            ),
            ListRow(f"Review: {_queue_review_status(task.preferences.submission_policy, item)}", row_id="queue-review", disabled=True),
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
        rows.append(
            ListRow(
                f"Selected: v{attempt.version} / {attempt.submission_result.kind if attempt.submission_result else 'generated'}",
                row_id="attempt-selected",
                disabled=True,
            )
        )
    return rows


def _mode_row(mode: str, current_mode: str, label: str) -> ListRow:
    marker = ">" if mode == current_mode else " "
    return ListRow(f"{marker} {label}", row_id=f"mode-{mode}")


def _queue_review_status(submission_policy: str, item: TaskItem) -> str:
    if item.status == "review_ready":
        if submission_policy == "generate_only":
            return "generated and waiting for optional manual submit"
        if submission_policy == "review_required":
            return "generated and waiting for review before submit"
        return "generated and ready to continue"
    if item.status == "accepted":
        return "already accepted"
    if item.status in {"wrong_answer", "compile_error", "runtime_error", "time_limit", "format_error", "unknown", "failed"}:
        return "last submission failed"
    if item.attempt_count > 0 and item.last_attempt_id:
        return "generated attempt available"
    return "no generated attempt yet"


def _manual_submit_available(item: TaskItem) -> bool:
    return bool(item.last_attempt_id) and item.status not in {"accepted", "skipped"}
