"""Center panel presenter."""

from __future__ import annotations

from app_models import AttemptRecord
from domain.enums import OnboardingStep, ScreenMode
from tui.view_models import CenterPanelViewModel, ListRow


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
            title="Problem Sets",
            rows=[ListRow(item.name, payload=item, row_id=item.problem_set_id) for item in state.data.problem_sets],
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
            title="Problems",
            rows=[
                ListRow(
                    f"{item.label} {item.title}".strip(),
                    payload=item,
                    row_id=item.problem_id,
                )
                for item in state.data.problem_cache.get(set_id, [])
            ],
        )

    if state.center_view == ScreenMode.QUEUE:
        task = state.queue.current_task
        if task is None:
            return CenterPanelViewModel(
                title="Queue",
                rows=[ListRow("No queue prepared.", row_id="empty", disabled=True)],
            )
        rows: list[ListRow] = []
        for index, item in enumerate(task.items):
            marker = ">" if index == task.current_index else " "
            rows.append(
                ListRow(
                    f"{marker} [{item.status}] {item.problem.label} {item.problem.title}".strip(),
                    payload=item,
                    row_id=item.item_id,
                )
            )
        return CenterPanelViewModel(title="Queue", rows=rows)

    if state.center_view == ScreenMode.ATTEMPTS:
        attempts = state.data.attempts_for_current_item
        if not attempts:
            return CenterPanelViewModel(
                title="Attempts",
                rows=[ListRow("No attempts for the selected item yet.", row_id="attempts", disabled=True)],
            )
        return CenterPanelViewModel(
            title="Attempts",
            rows=[_present_attempt_row(state, attempt) for attempt in attempts],
        )

    return CenterPanelViewModel(title="Center", rows=[])


def present_center_rows(state) -> list[ListRow]:
    return present_center_panel(state).rows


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
