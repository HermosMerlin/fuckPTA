"""Textual shell backed by the layered state-driven TUI architecture."""

from __future__ import annotations

import time

import config
from app.actions import action
from app.commands import (
    BootstrapCheckCommand,
    ConfirmManualLoginCommand,
    OpenManualLoginBrowserCommand,
    PrepareRunCommand,
    RefreshProblemSetsCommand,
    SaveApiConfigCommand,
    SavePreferencesCommand,
    StartQueueRunCommand,
    SubmitCurrentAttemptCommand,
)
from app.dispatcher import AppDispatcher
from app.reducer import reduce
from app.selectors import selection_snapshot
from app.state import (
    AppState,
    HealthState,
    QUEUE_IDLE,
    QUEUE_PAUSED,
    QUEUE_PAUSE_REQUESTED,
    QUEUE_RUNNING,
    STARTUP_BLOCKED,
    STARTUP_BOOTING,
    STARTUP_READY,
)
from domain.enums import ModalState, ScreenMode
from infra.background_runner import BackgroundRunner
from infra.config_service import ConfigService
from infra.pta_service import PtaService
from infra.solver_service import SolverService
from infra.task_store import TaskStoreRepository
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option
from app_models import UserPreferences
from local_store import LocalStore
from tui.presenters.center_panel_presenter import present_center_panel
from tui.presenters.hint_presenter import present_hint
from tui.presenters.modal_presenter import present_modal
from tui.presenters.right_panel_presenter import present_right_panel
from tui.presenters.status_presenter import present_status
from tui.ui_text import STATUS_SPINNER_FRAMES, is_queue_preparation_loading_screen, is_startup_loading_screen, status_is_animated
from tui.view_models import (
    ListRow,
    read_value,
    select_health_snapshot,
    select_problem_set_cards,
    select_queue_current_index,
    select_queue_lifecycle,
    select_queue_snapshot,
)
from usecases.auth import AuthUseCase
from usecases.bootstrap import BootstrapUseCase
from usecases.configuration import ConfigurationResult, ConfigurationUseCase
from usecases.problem_sets import ProblemSetUseCase
from usecases.run_queue import QueueUseCase
from usecases.system_health import SystemHealthUseCase
from workflow import WorkflowEngine


STATUS_TICK_SECONDS = 0.25
QUEUE_ACTION_COOLDOWN_SECONDS = 0.35


class KeyboardOptionList(OptionList, can_focus=False):
    """Mouse-ignoring list used by the shell."""

    def _block_mouse(self, event: events.Event) -> None:
        event.stop()
        prevent_default = getattr(event, "prevent_default", None)
        if callable(prevent_default):
            prevent_default()

    async def _on_click(self, event: events.Click) -> None:
        self._block_mouse(event)

    async def _on_mouse_down(self, event: events.MouseDown) -> None:
        self._block_mouse(event)

    async def _on_mouse_up(self, event: events.MouseUp) -> None:
        self._block_mouse(event)

    def _on_mouse_move(self, event: events.MouseMove) -> None:
        self._block_mouse(event)

    def _on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self._block_mouse(event)

    def _on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self._block_mouse(event)


class AppShell(App[None]):
    """Single-shell TUI that renders from AppState and dispatches actions."""

    ENABLE_COMMAND_PALETTE = False

    CSS = """
    $surface-base: #0b0d10;
    $surface-raised: #11151b;
    $surface-panel: #131821;
    $surface-focus: #151d28;
    $surface-title: #171d26;
    $border-muted: #242a34;
    $accent-blue: #8cc7ff;
    $accent-cyan: #7cc3ff;
    $accent-panel: #1d3b52;
    $text-primary: #f7f9fb;
    $text-secondary: #cfd8e1;
    $text-muted: #9aa6b2;
    $text-disabled: #7b91a3;

    Screen {
        background: $surface-base;
        color: $text-primary;
        layers: chrome overlay;
    }

    #chrome {
        layer: chrome;
        height: 1fr;
        padding: 1;
    }

    #step-bar {
        height: 4;
        border: round $border-muted;
        background: $surface-raised;
        padding: 0 1;
    }

    #step-title {
        height: 1;
        color: $text-primary;
        text-style: bold;
    }

    #step-subtitle {
        height: 1;
        color: $text-muted;
    }

    #workspace {
        layout: horizontal;
        height: 1fr;
        padding-top: 1;
    }

    .panel {
        border: round $border-muted;
        background: $surface-panel;
    }

    .panel.focused {
        border: round $accent-blue;
        background: $surface-focus;
    }

    .panel-title {
        height: 1;
        background: $surface-title;
        color: $text-primary;
        text-style: bold;
        padding: 0 1;
    }

    .card-body {
        padding: 0 1 1 1;
        color: $text-secondary;
    }

    #right-panel {
        padding-top: 1;
    }

    #right-panel .panel-title,
    #detail-body,
    #right-status-body {
        display: none;
    }

    KeyboardOptionList {
        height: 1fr;
        background: transparent;
        border: none;
        padding: 0 1;
    }

    KeyboardOptionList > .option-list--option {
        margin: 0;
        padding: 0 1 1 1;
        background: transparent;
        color: $text-secondary;
        border: none;
    }

    KeyboardOptionList > .option-list--option-highlighted {
        background: $accent-panel;
        color: $text-primary;
    }

    KeyboardOptionList > .option-list--option-disabled {
        color: $text-disabled;
        background: transparent;
        text-style: bold;
    }

    .content-panel {
        width: 2fr;
        min-width: 54;
    }

    .context-panel {
        width: 1fr;
        min-width: 30;
    }

    #detail-body {
        height: auto;
    }

    #right-status-body {
        height: auto;
    }

    #right-actions {
        height: 1fr;
    }

    #footer-bar {
        height: 3;
        border: round $border-muted;
        background: $surface-raised;
        margin-top: 1;
        padding: 0 1;
    }

    #selection-summary {
        height: 1;
        color: $text-primary;
    }

    #modal-panel.hidden {
        display: none;
    }

    #modal-panel {
        layer: overlay;
        dock: top;
        width: 100%;
        height: 100%;
        align: center middle;
        border: none;
        background: transparent;
        padding: 0;
    }

    #modal-card {
        width: 64;
        max-width: 90%;
        height: auto;
        padding-bottom: 1;
    }

    #modal-body {
        padding: 0 1;
    }

    #api-key-input {
        margin: 0 1;
    }

    .modal-field-label {
        padding: 0 1;
        color: $accent-cyan;
        text-style: bold;
    }

    #message-bar {
        height: 1;
        color: $text-secondary;
    }

    #bottom-strip {
        layout: horizontal;
        height: 1;
    }

    #status-bar {
        width: 1fr;
        color: $text-muted;
    }

    #hint-bar {
        width: 1fr;
        color: $accent-blue;
        text-align: right;
    }
    """

    BINDINGS = [
        Binding("q", "quit", show=False),
        Binding("up", "move_up", show=False),
        Binding("down", "move_down", show=False),
        Binding("left", "move_left", show=False),
        Binding("right", "move_right", show=False),
        Binding("space", "run_or_resume", show=False),
        Binding("z", "toggle_selection", show=False),
        Binding("x", "clear_or_queue_control", show=False),
        Binding("r", "context_refresh", show=False),
        Binding("enter", "confirm", show=False),
        Binding("escape", "escape_back", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.auto_bootstrap = True
        self.store = LocalStore()
        self.repo = TaskStoreRepository(self.store)
        self.config_service = ConfigService()
        preferences = self.config_service.load_user_preferences()
        self.workflow = WorkflowEngine(self.store)
        self.pta_service = PtaService()
        self.solver_service = SolverService()
        self.system_health_usecase = SystemHealthUseCase(
            self.config_service,
            self.solver_service,
            self.pta_service,
        )
        self.bootstrap_usecase = BootstrapUseCase(self.system_health_usecase)
        self.auth_usecase = AuthUseCase(self.pta_service)
        self.configuration_usecase = ConfigurationUseCase(self.config_service)
        self.problem_set_usecase = ProblemSetUseCase(self.pta_service, self.workflow)
        self.queue_usecase = QueueUseCase(self.workflow, self.pta_service)
        self.runner = BackgroundRunner()

        self.repo.clear_problem_set_cache()
        self.state = AppState()
        self.state.preferences = preferences
        self.state.sync_onboarding_preferences()
        self.state.data.problem_sets = []
        self.state.data.recent_tasks = []
        self.state.queue.current_task = None
        self.state.health = HealthState(
            pta_session_state="checking",
            api_state="checking",
            model_name=config.AI_MODEL,
        )
        self.state.message = "界面启动中。"

        self.dispatcher: AppDispatcher[AppState] = AppDispatcher(self.state, reduce, command_handler=self._handle_command)
        self.dispatcher.subscribe(self._on_state_changed)

        self.center_rows: list[ListRow] = []
        self.right_rows: list[ListRow] = []
        self.modal_panel = None
        self.active_form_input_id: str | None = None
        self.right_highlight = 0
        self.queue_action_cooldown_until = 0.0
        self.queue_refresh_signature: tuple[object, ...] | None = None
        self.list_signatures: dict[str, tuple[tuple[str, object | None, bool, str], ...]] = {}

    def compose(self) -> ComposeResult:
        with Vertical(id="chrome"):
            with Vertical(id="step-bar"):
                yield Static("", id="step-title")
                yield Static("", id="step-subtitle")
            with Horizontal(id="workspace"):
                with Vertical(id="center-panel", classes="panel focused content-panel"):
                    yield Static("主面板", id="center-title", classes="panel-title")
                    yield KeyboardOptionList(id="center-list")
                with Vertical(id="right-panel", classes="panel context-panel"):
                    yield Static("当前项摘要", id="detail-title", classes="panel-title")
                    yield Static("", id="detail-body", classes="card-body")
                    yield Static("当前页操作", id="right-title", classes="panel-title")
                    yield KeyboardOptionList(id="right-list")
                    yield Static("运行 / 选择状态", id="right-status-title", classes="panel-title")
                    yield Static("", id="right-status-body", classes="card-body")
            with Vertical(id="footer-bar"):
                yield Static("", id="selection-summary")
                yield Static("", id="message-bar")
                with Horizontal(id="bottom-strip"):
                    yield Static("", id="status-bar")
                    yield Static("", id="hint-bar")
        with Vertical(id="modal-panel", classes="panel hidden"):
            with Vertical(id="modal-card", classes="panel"):
                yield Static("", id="modal-title", classes="panel-title")
                yield Static("", id="modal-body")
                yield Static("API Key", id="api-key-label", classes="modal-field-label")
                yield Input(placeholder="粘贴 DeepSeek API Key", password=True, id="api-key-input")

    def on_mount(self) -> None:
        self.title = "FuckPTA"
        self.sub_title = "State-driven TUI"
        self._rebuild_all()
        self.set_interval(STATUS_TICK_SECONDS, self._tick_status_animation)
        if self.auto_bootstrap:
            self.dispatcher.dispatch(action("bootstrap.requested"))

    def on_unmount(self) -> None:
        self.repo.clear_problem_set_cache()
        self.pta_service.close()

    def _handle_command(self, command: object) -> None:
        if isinstance(command, BootstrapCheckCommand):
            self.runner.submit(command.group, self._command_bootstrap_check, self._post_action)
            return
        if isinstance(command, RefreshProblemSetsCommand):
            self.runner.submit(
                command.group,
                lambda: self._command_refresh_problem_sets(command.return_view),
                self._post_action,
            )
            return
        if isinstance(command, OpenManualLoginBrowserCommand):
            self.runner.submit(
                command.group,
                lambda: self._command_open_manual_login_browser(command.resume_action),
                self._post_action,
            )
            return
        if isinstance(command, ConfirmManualLoginCommand):
            self.runner.submit(
                command.group,
                lambda: self._command_confirm_manual_login(command.resume_action),
                self._post_action,
            )
            return
        if isinstance(command, SaveApiConfigCommand):
            self.runner.submit(
                command.group,
                lambda: self._command_save_api_config(
                    command.api_key,
                    solver_profile=command.solver_profile,
                    queue_concurrency=command.queue_concurrency,
                ),
                self._post_action,
            )
            return
        if isinstance(command, SavePreferencesCommand):
            self.runner.submit(
                command.group,
                lambda: self._command_save_preferences(command.preferences, silent=command.silent),
                self._post_action,
            )
            return
        if isinstance(command, PrepareRunCommand):
            self.runner.submit(command.group, self._command_prepare_run, self._post_action)
            return
        if isinstance(command, StartQueueRunCommand):
            self.runner.submit(
                command.group,
                self._command_start_queue,
                self._post_action,
                concurrency=command.concurrency,
            )
            return
        if isinstance(command, SubmitCurrentAttemptCommand):
            self.runner.submit(command.group, self._command_submit_current, self._post_action)

    def _post_action(self, next_action) -> None:
        try:
            self.call_from_thread(self.dispatcher.dispatch, next_action)
        except RuntimeError:
            self.dispatcher.dispatch(next_action)

    def _command_bootstrap_check(self):
        result = self.bootstrap_usecase.evaluate()
        actions = [
            action(
                "bootstrap.completed",
                phase=result.phase,
                health_snapshot=result.health_snapshot,
                health=result.health,
                message=result.message,
                onboarding_active=result.onboarding_active,
                onboarding_step=result.onboarding_step,
            )
        ]
        if result.should_refresh_sets:
            actions.append(action("bootstrap.refresh_sets_requested"))
        return actions

    def _command_refresh_problem_sets(self, return_view: str):
        try:
            problem_sets = self.problem_set_usecase.refresh_problem_sets()
            problem_set_cards = self.problem_set_usecase.refresh_problem_set_cards(
                selected_set_ids=sorted(self.state.selected_sets),
                problem_sets=problem_sets,
            )
        except Exception as exc:
            return action("problem_sets.refresh.failed", error=str(exc))
        resolved_return_view = return_view if return_view == ScreenMode.QUEUE else ScreenMode.HOME
        return action(
            "problem_sets.refresh.completed",
            problem_sets=problem_sets,
            problem_set_cards=problem_set_cards,
            return_view=resolved_return_view,
            message="Problem sets refreshed.",
        )

    def _command_open_manual_login_browser(self, resume_action: str | None):
        result = self.auth_usecase.open_manual_login_browser(resume_action)
        return action("auth.open_manual_login.completed", result=result)

    def _command_confirm_manual_login(self, resume_action: str | None):
        result = self.auth_usecase.confirm_manual_login(resume_action)
        return action("auth.confirm_manual_login.completed", result=result)

    def _command_save_api_config(
        self,
        api_key: str,
        *,
        solver_profile: str,
        queue_concurrency: int,
    ):
        result = self.configuration_usecase.save_api_config(
            api_key,
            solver_profile=solver_profile,
            queue_concurrency=queue_concurrency,
        )
        if result.configured:
            try:
                api_state, api_detail = self.solver_service.probe()
            except Exception as exc:
                api_state, api_detail = "failed", str(exc)
            runtime = self.config_service.get_runtime_config()
            if api_state == "ready":
                result = ConfigurationResult(
                    configured=True,
                    message=f"API 配置已保存，测试通过：{api_detail or runtime.model or '可用'}。",
                    preferences=result.preferences,
                    api_state="ready",
                    api_model=runtime.model,
                )
            else:
                result = ConfigurationResult(
                    configured=False,
                    message=f"API 配置已保存，但测试失败：{api_detail or '连接失败'}。",
                    preferences=result.preferences,
                    api_state="failed",
                    api_model=runtime.model,
                )
        return action("config.save_api_config.completed", result=result)

    def _command_save_preferences(self, preferences, *, silent: bool = False):
        result = self.configuration_usecase.save_preferences(preferences)
        return action("preferences.save.completed", result=result, silent=silent)

    def _command_prepare_run(self):
        snapshot = selection_snapshot(self.state)
        try:
            prepared = self.queue_usecase.prepare_run(
                snapshot,
                problem_sets=self.state.data.problem_sets,
                preferences=self.state.preferences,
            )
        except Exception as exc:
            return action("run.prepare.failed", reason=f"准备队列失败：{exc}")
        queue_snapshot = self.queue_usecase.get_queue_snapshot(
            prepared.task,
            lifecycle=QUEUE_PAUSED if prepared.task.status == "paused" else prepared.task.status,
            last_message=f"已准备队列：{prepared.set_count} 个题集 / {prepared.problem_count} 道题目。",
        )
        return action(
            "run.prepared",
            task=prepared.task,
            queue_snapshot=queue_snapshot,
            message=f"已准备队列：{prepared.set_count} 个题集 / {prepared.problem_count} 道题目。",
        )

    def _command_start_queue(self):
        task = self.state.queue.current_task
        if task is None:
            return action("queue.start.failed", error="当前没有可运行的队列。")
        try:
            plan = self.queue_usecase.run_queue(
                task,
                preferences=self.state.preferences,
                should_pause=lambda: self.state.queue.pause_requested,
            )
        except Exception as exc:
            return action("queue.start.failed", error=f"队列运行失败：{exc}")
        queue_snapshot = self.queue_usecase.get_queue_snapshot(
            plan.event.task,
            lifecycle=plan.event.task.status,
            last_message=plan.event.message,
        )
        return action(
            "queue.event",
            task=plan.event.task,
            queue_snapshot=queue_snapshot,
            message=plan.event.message,
        )

    def _refresh_current_attempt_preview(self) -> None:
        task = self.state.queue.current_task
        if task is None:
            self._set_current_attempt_preview("", item_id="", attempt_id="")
            return

        item = task.current_item()
        if item is None:
            self._set_current_attempt_preview("", item_id="", attempt_id="")
            return

        if self._current_attempt_preview_matches(item):
            return

        if not item.last_attempt_id and not item.attempt_count:
            self._set_current_attempt_preview("", item_id=item.item_id, attempt_id="")
            return

        attempts = self.workflow.load_attempts_for_item(task, item)
        attempt = None
        if item.last_attempt_id:
            attempt = next((candidate for candidate in reversed(attempts) if candidate.attempt_id == item.last_attempt_id), None)
        if attempt is None and attempts:
            attempt = attempts[-1]
        if attempt is None:
            self._set_current_attempt_preview("", item_id=item.item_id, attempt_id="")
            return

        self._set_current_attempt_preview(
            (attempt.code or attempt.judge_feedback or "").strip(),
            item_id=item.item_id,
            attempt_id=attempt.attempt_id,
        )

    def _current_attempt_preview_matches(self, item) -> bool:
        data = self.state.data
        if data.current_attempt_preview_item_id != item.item_id:
            return False
        target_attempt_id = str(getattr(item, "last_attempt_id", "") or "")
        if target_attempt_id:
            return data.current_attempt_preview_attempt_id == target_attempt_id
        return True

    def _set_current_attempt_preview(self, preview: str, *, item_id: str, attempt_id: str) -> None:
        self.state.data.current_attempt_preview = preview
        self.state.data.current_attempt_preview_item_id = item_id
        self.state.data.current_attempt_preview_attempt_id = attempt_id

    def _command_submit_current(self):
        task = self.state.queue.current_task
        if task is None:
            return action("queue.start.failed", error="当前没有可提交的任务。")
        try:
            event = self.queue_usecase.submit_current(task)
        except Exception as exc:
            return action("queue.start.failed", error=f"提交失败：{exc}")
        queue_snapshot = self.queue_usecase.get_queue_snapshot(
            event.task,
            lifecycle=event.task.status,
            last_message=event.message,
        )
        return action(
            "queue.event",
            task=event.task,
            queue_snapshot=queue_snapshot,
            message=event.message,
        )

    def _on_state_changed(self, state: AppState, _) -> None:
        self.state = state
        if self.state.center_view == ScreenMode.QUEUE:
            current_index = select_queue_current_index(self.state)
            if current_index is not None:
                if self.state.queue.current_task is not None and self.state.queue.current_task.items:
                    self.state.queue.current_task.current_index = min(
                        max(current_index, 0),
                        len(self.state.queue.current_task.items) - 1,
                    )
                self.state.set_center_index(ScreenMode.QUEUE, current_index)
            self._refresh_current_attempt_preview()
        if self.is_mounted:
            self._rebuild_all()

    def _rebuild_all(self) -> None:
        try:
            center_panel = present_center_panel(self.state)
            right_panel = present_right_panel(self.state)
            modal_panel = present_modal(self.state)
            self.modal_panel = modal_panel
            self.center_rows = center_panel.rows
            self.right_rows = right_panel.supplement_rows
            self._normalize_navigation_state(center_panel=center_panel)
            if self.state.center_view == ScreenMode.HOME and center_panel.rows:
                current_index = self.state.center_index(self.state.center_view)
                if current_index == 0:
                    self.state.set_center_index(ScreenMode.HOME, center_panel.preferred_index)
            self._refresh_list("center-list", self.center_rows, self.state.center_index(self.state.center_view))
            self._refresh_list("right-list", self.right_rows, self.right_highlight)
            self.query_one("#step-title", Static).update(center_panel.step_title or center_panel.title)
            self.query_one("#step-subtitle", Static).update(center_panel.step_subtitle)
            self.query_one("#center-title", Static).update(center_panel.title)
            self.query_one("#detail-title", Static).update(right_panel.detail_title)
            self.query_one("#detail-body", Static).update(right_panel.detail_body)
            self.query_one("#right-title", Static).update(right_panel.supplement_title)
            self.query_one("#right-status-title", Static).update(right_panel.status_title)
            self.query_one("#right-status-body", Static).update(right_panel.status_body)
            self.query_one("#selection-summary", Static).update(center_panel.footer_summary)
            self.query_one("#message-bar", Static).update(self.state.message)
            self.query_one("#status-bar", Static).update(present_status(self.state))
            self.query_one("#hint-bar", Static).update(present_hint(self.state))
            self._refresh_modal(modal_panel)
            self._refresh_focus_classes()
        except NoMatches:
            return

    def _refresh_modal(self, modal_panel) -> None:
        panel = self.query_one("#modal-panel", Vertical)
        title = self.query_one("#modal-title", Static)
        body = self.query_one("#modal-body", Static)
        api_label = self.query_one("#api-key-label", Static)
        api_input = self.query_one("#api-key-input", Input)
        if modal_panel is None:
            panel.set_class(True, "hidden")
            title.update("")
            body.update("")
            self._clear_api_input_value(api_input)
            for widget in (api_label, api_input):
                widget.display = False
            self._clear_form_input_target()
            self._clear_stale_input_focus()
            return

        panel.set_class(False, "hidden")
        title.update(modal_panel.title)
        body.update(modal_panel.body)
        api_label.display = modal_panel.show_api_key_input
        api_input.display = modal_panel.show_api_key_input
        if modal_panel.show_api_key_input:
            if api_input.value != self.state.onboarding.api_key_input:
                api_input.value = self.state.onboarding.api_key_input
        else:
            self._clear_api_input_value(api_input)
        visible_inputs = [widget for widget in (api_input,) if widget.display]
        focused = getattr(self.screen, "focused", None)
        if not visible_inputs:
            self._clear_form_input_target()
            self._clear_stale_input_focus()
            return
        if not self._is_form_editing():
            if self.state.focus_region == "modal" and self._is_form_page():
                self.state.focus_region = "center"
            self._clear_form_input_target()
            self._clear_stale_input_focus(visible_inputs)
            return
        visible_input_ids = [widget.id for widget in visible_inputs if widget.id]
        if self.active_form_input_id not in visible_input_ids:
            self.active_form_input_id = visible_input_ids[0] if visible_input_ids else None
        if getattr(focused, "id", None) != self.active_form_input_id:
            self._focus_modal_input(self.active_form_input_id or "")

    def _refresh_list(self, widget_id: str, rows: list[ListRow], highlight: int) -> None:
        widget = self.query_one(f"#{widget_id}", KeyboardOptionList)
        signature = tuple((str(row.prompt), getattr(row.prompt, "visual", None), row.disabled, row.row_id) for row in rows)
        if self.list_signatures.get(widget_id) != signature:
            widget.clear_options()
            for row in rows:
                widget.add_option(Option(row.prompt, disabled=row.disabled))
            self.list_signatures[widget_id] = signature
        if not rows:
            widget.highlighted = None
            return
        widget.highlighted = self._normalize_row_index(rows, highlight)

    def _refresh_focus_classes(self) -> None:
        center = self.query_one("#center-panel", Vertical)
        right = self.query_one("#right-panel", Vertical)
        center.set_class(self.state.focus_region == "center", "focused")
        right.set_class(self.state.focus_region == "right", "focused")

    def _modal_input_ids(self) -> list[str]:
        if self.modal_panel is None:
            return []
        return list(self.modal_panel.input_ids)

    def _is_form_page(self) -> bool:
        return self.state.modal_state == ModalState.API_CONFIG_MODAL

    def _is_form_editing(self) -> bool:
        return self.state.modal_state == ModalState.API_CONFIG_MODAL and self.state.focus_region == "modal"

    def _enter_form_edit_mode(self, widget_id: str) -> None:
        if not self._is_form_page():
            return
        self.active_form_input_id = widget_id
        self.dispatcher.dispatch(action("focus.set", focus_region="modal"))
        self._focus_modal_input(widget_id)

    def _restore_form_list_focus(self) -> None:
        self._clear_form_input_target()
        self.dispatcher.dispatch(action("focus.set", focus_region="center"))
        self.set_focus(None)

    def _clear_form_input_target(self) -> None:
        self.active_form_input_id = None

    def _clear_api_input_value(self, api_input: Input) -> None:
        if api_input.value:
            api_input.value = ""

    def _focus_first_modal_input(self) -> None:
        input_ids = self._modal_input_ids()
        if not input_ids:
            return
        self._focus_modal_input(input_ids[0])

    def _focus_modal_input(self, widget_id: str) -> None:
        if not widget_id:
            return
        self.active_form_input_id = widget_id
        try:
            self.query_one(f"#{widget_id}", Input).focus()
        except NoMatches:
            return

    def _focus_next_modal_input(self, reverse: bool = False) -> None:
        input_ids = self._modal_input_ids()
        if not input_ids:
            return
        focused_id = getattr(getattr(self.screen, "focused", None), "id", None) or self.active_form_input_id
        current_index = 0
        for index, widget_id in enumerate(input_ids):
            if focused_id == widget_id:
                current_index = index
                break
        next_index = (current_index - 1 if reverse else current_index + 1) % len(input_ids)
        self._focus_modal_input(input_ids[next_index])

    def _clear_stale_input_focus(self, visible_inputs: list[Input] | None = None) -> None:
        focused = getattr(self.screen, "focused", None)
        if not isinstance(focused, Input):
            return
        if visible_inputs and self.state.focus_region == "modal" and focused in visible_inputs:
            return
        self.set_focus(None)

    def _confirm_modal_input(self) -> None:
        input_ids = self._modal_input_ids()
        if not input_ids or not self._is_form_editing():
            self._restore_form_list_focus()
            return
        focused_id = getattr(getattr(self.screen, "focused", None), "id", None) or self.active_form_input_id
        for index, widget_id in enumerate(input_ids):
            if focused_id == widget_id:
                if index < len(input_ids) - 1:
                    self._focus_modal_input(input_ids[index + 1])
                else:
                    self._save_modal_inputs()
                return
        self._focus_first_modal_input()

    def _save_modal_inputs(self) -> None:
        if self.state.modal_state != ModalState.API_CONFIG_MODAL:
            return
        api_input = self.query_one("#api-key-input", Input)
        api_key = api_input.value
        self._clear_api_input_value(api_input)
        self.dispatcher.dispatch(
            action(
                "onboarding.save_api_config.requested",
                api_key=api_key,
            )
        )

    def _tick_status_animation(self) -> None:
        self.state.status_animation_index = (self.state.status_animation_index + 1) % len(STATUS_SPINNER_FRAMES)
        if self.is_mounted:
            try:
                self.query_one("#status-bar", Static).update(present_status(self.state))
            except NoMatches:
                return
            if self._animated_loading_view_visible():
                self._refresh_animated_surfaces()
                return
            self._refresh_live_queue_view()

    def _refresh_animated_surfaces(self) -> None:
        try:
            center_panel = present_center_panel(self.state)
            right_panel = present_right_panel(self.state)
            self.center_rows = center_panel.rows
            self.right_rows = right_panel.supplement_rows
            self._refresh_list("center-list", self.center_rows, self.state.center_index(self.state.center_view))
            self._refresh_list("right-list", self.right_rows, self.right_highlight)
            self.query_one("#step-title", Static).update(center_panel.step_title or center_panel.title)
            self.query_one("#step-subtitle", Static).update(center_panel.step_subtitle)
            self.query_one("#center-title", Static).update(center_panel.title)
            self.query_one("#detail-title", Static).update(right_panel.detail_title)
            self.query_one("#detail-body", Static).update(right_panel.detail_body)
            self.query_one("#right-title", Static).update(right_panel.supplement_title)
            self.query_one("#right-status-title", Static).update(right_panel.status_title)
            self.query_one("#right-status-body", Static).update(right_panel.status_body)
            self.query_one("#selection-summary", Static).update(center_panel.footer_summary)
        except NoMatches:
            return

    def _animated_loading_view_visible(self) -> bool:
        return bool(
            is_startup_loading_screen(self.state)
            or is_queue_preparation_loading_screen(self.state)
            or self._right_status_animation_visible()
            or self._queue_status_animation_visible()
        )

    def _right_status_animation_visible(self) -> bool:
        snapshot = select_health_snapshot(self.state)
        if snapshot is not None:
            api_state = str(read_value(read_value(snapshot, "api", default=None), "state", default="") or "").strip()
            pta_state = str(read_value(read_value(snapshot, "pta", default=None), "state", default="") or "").strip()
        else:
            api_state = str(getattr(getattr(self.state, "health", None), "api_state", "") or "").strip()
            pta_state = str(getattr(getattr(self.state, "health", None), "pta_session_state", "") or "").strip()
        return api_state == "checking" or pta_state in {"checking", "logging_in"}

    def _queue_status_animation_visible(self) -> bool:
        if self.state.center_view != ScreenMode.QUEUE:
            return False
        task = self.state.queue.current_task
        if task is not None:
            return any(status_is_animated(getattr(item, "status", "")) for item in task.items)
        snapshot = select_queue_snapshot(self.state)
        items = read_value(snapshot, "items", default=[]) if snapshot is not None else []
        if not isinstance(items, list):
            return False
        return any(status_is_animated(read_value(item, "status", "status_badge", default="")) for item in items)

    def _refresh_live_queue_view(self) -> None:
        if not self._live_queue_refresh_enabled():
            self.queue_refresh_signature = None
            return
        signature = self._live_queue_signature()
        if signature == self.queue_refresh_signature:
            return
        self.queue_refresh_signature = signature
        self._rebuild_all()

    def _live_queue_refresh_enabled(self) -> bool:
        return bool(
            self.state.center_view == ScreenMode.QUEUE
            and self.state.queue.worker_active
            and self.state.queue.current_task is not None
        )

    def _live_queue_signature(self) -> tuple[object, ...]:
        task = self.state.queue.current_task
        if task is None:
            return ()
        items = []
        for item in task.items:
            result = getattr(item, "last_result", None)
            items.append(
                (
                    item.item_id,
                    item.status,
                    item.current_stage,
                    item.current_stage_label,
                    item.next_action_label,
                    item.attempt_count,
                    item.last_attempt_id,
                    getattr(result, "kind", ""),
                    getattr(result, "accepted", False),
                    getattr(result, "summary", ""),
                )
            )
        return (task.task_id, task.status, task.current_index, self.state.queue.lifecycle, tuple(items))

    def _current_center_row(self) -> ListRow:
        if not self.center_rows:
            return ListRow("", row_id="")
        index = self._normalize_row_index(self.center_rows, self.state.center_index(self.state.center_view))
        return self.center_rows[index]

    def _current_left_row(self) -> ListRow:
        return ListRow("", row_id="")

    def _current_right_row(self) -> ListRow:
        if not self.right_rows:
            return ListRow("", row_id="")
        index = self._normalize_row_index(self.right_rows, self.right_highlight)
        return self.right_rows[index]

    def _center_row_count(self) -> int:
        return len(self.center_rows)

    def _right_row_count(self) -> int:
        return len(self.right_rows)

    def _queue_action_locked(self) -> bool:
        return time.monotonic() < self.queue_action_cooldown_until

    def _arm_queue_action_cooldown(self) -> None:
        self.queue_action_cooldown_until = time.monotonic() + QUEUE_ACTION_COOLDOWN_SECONDS

    def _set_center_index(self, index: int) -> None:
        self.state.set_center_index(self.state.center_view, index)
        if self.state.center_view == ScreenMode.QUEUE and self.state.queue.current_task is not None:
            self.state.queue.current_task.current_index = min(
                max(index, 0),
                max(0, len(self.state.queue.current_task.items) - 1),
            )

    def _normalize_row_index(self, rows: list[ListRow], index: int) -> int:
        if not rows:
            return 0
        normalized = min(max(index, 0), len(rows) - 1)
        if not rows[normalized].disabled:
            return normalized
        for candidate in range(normalized + 1, len(rows)):
            if not rows[candidate].disabled:
                return candidate
        for candidate in range(normalized - 1, -1, -1):
            if not rows[candidate].disabled:
                return candidate
        return normalized

    def _has_rows(self, region: str) -> bool:
        if region == "center":
            return bool(self.center_rows)
        if region == "right":
            return bool(self.right_rows)
        return False

    def _region_has_real_actions(self, region: str) -> bool:
        if region == "center":
            return bool(self.center_rows)
        if region != "right":
            return False
        return any(not row.disabled for row in self.right_rows)

    def _page_allows_right_focus(self, center_panel=None) -> bool:
        return self.state.modal_state is None and self._region_has_real_actions("right")

    def _normalize_navigation_state(self, *, center_panel=None) -> None:
        self.state.set_center_index(
            self.state.center_view,
            self._normalize_row_index(self.center_rows, self.state.center_index(self.state.center_view)),
        )
        self.right_highlight = self._normalize_row_index(self.right_rows, self.right_highlight) if self.right_rows else 0
        if self.state.focus_region not in {"center", "right", "modal"}:
            self.state.focus_region = "center"
        if self.state.focus_region == "right" and not self._page_allows_right_focus(center_panel=center_panel):
            self.state.focus_region = "center"
        if not self._is_form_page() or (self.state.modal_state is not None and self.state.modal_state != ModalState.API_CONFIG_MODAL):
            self._clear_form_input_target()
            self._clear_stale_input_focus()

    def _move_highlight(self, region: str, delta: int) -> None:
        if region == "center":
            if not self.center_rows:
                return
            current = self._normalize_row_index(self.center_rows, self.state.center_index(self.state.center_view))
            next_index = self._move_to_interactive_row(self.center_rows, current, delta)
            self._set_center_index(next_index)
            return
        if region == "right":
            if not self.right_rows:
                return
            current = self._normalize_row_index(self.right_rows, self.right_highlight)
            self.right_highlight = self._move_to_interactive_row(self.right_rows, current, delta)

    def _move_to_interactive_row(self, rows: list[ListRow], current: int, delta: int) -> int:
        if not rows:
            return 0
        step = -1 if delta < 0 else 1
        candidate = current
        limit = len(rows) - 1
        while True:
            next_candidate = candidate + step
            if next_candidate < 0 or next_candidate > limit:
                return self._normalize_row_index(rows, candidate)
            candidate = next_candidate
            if not rows[candidate].disabled:
                return candidate

    def on_input_submitted(self, event: Input.Submitted) -> None:
        input_ids = self._modal_input_ids()
        if event.input.id not in input_ids:
            return
        self.active_form_input_id = event.input.id
        current_index = input_ids.index(event.input.id)
        if current_index < len(input_ids) - 1:
            self._focus_modal_input(input_ids[current_index + 1])
            return
        self._save_modal_inputs()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "api-key-input":
            self.dispatcher.dispatch(action("onboarding.api_key_input.changed", value=event.value))
        else:
            return

    def action_move_up(self) -> None:
        if self.state.focus_region == "modal":
            if self._is_form_editing():
                self._focus_next_modal_input(reverse=True)
                return
            self._restore_form_list_focus()
        self._normalize_navigation_state()
        self._move_highlight(self.state.focus_region, -1)
        self._rebuild_all()

    def action_move_down(self) -> None:
        if self.state.focus_region == "modal":
            if self._is_form_editing():
                self._focus_next_modal_input()
                return
            self._restore_form_list_focus()
        self._normalize_navigation_state()
        self._move_highlight(self.state.focus_region, 1)
        self._rebuild_all()

    def action_move_left(self) -> None:
        if self.state.modal_state is not None:
            return
        if self.state.focus_region == "right":
            self.dispatcher.dispatch(action("focus.set", focus_region="center"))
            return
        if self.state.focus_region == "modal" and not self._is_form_editing():
            self._restore_form_list_focus()

    def action_move_right(self) -> None:
        if self.state.modal_state is not None:
            return
        if self.state.focus_region == "modal":
            return
        self._normalize_navigation_state()
        if self.state.focus_region == "center" and self._page_allows_right_focus():
            self.dispatcher.dispatch(action("focus.set", focus_region="right"))

    def action_focus_next_region(self) -> None:
        if self.state.modal_state is not None:
            self._focus_next_modal_input()
            return
        self._normalize_navigation_state()
        if self.state.focus_region == "center" and self._page_allows_right_focus():
            self.dispatcher.dispatch(action("focus.set", focus_region="right"))
            return
        self.dispatcher.dispatch(action("focus.set", focus_region="center"))

    def action_focus_previous_region(self) -> None:
        if self.state.modal_state is not None:
            self._focus_next_modal_input(reverse=True)
            return
        self._normalize_navigation_state()
        self.dispatcher.dispatch(action("focus.set", focus_region="center"))

    def action_escape_back(self) -> None:
        if self.state.modal_state is not None:
            self.dispatcher.dispatch(action("modal.cancel"))
            return
        self.dispatcher.dispatch(action("navigation.back"))

    def action_confirm(self) -> None:
        if self.state.modal_state == ModalState.API_CONFIG_MODAL and self._is_form_editing():
            self._confirm_modal_input()
            return
        if self.state.modal_state is not None:
            self.dispatcher.dispatch(action("modal.confirm"))
            return
        self._normalize_navigation_state()
        if self.state.focus_region == "modal" and self._is_form_editing():
            self._confirm_modal_input()
            return
        if self.state.focus_region == "modal":
            self._restore_form_list_focus()
        if self.state.focus_region == "right":
            row = self._current_right_row()
            if not row.disabled:
                self._handle_right_row(row.row_id)
            return
        row = self._current_center_row()
        row_id = row.row_id
        if self.state.center_view == ScreenMode.HOME:
            self._handle_home_row(row_id)
            return
        if self.state.center_view == ScreenMode.QUEUE:
            if row_id == "queue-submit-current":
                self.dispatcher.dispatch(action("queue.submit.requested"))
                return
            if row_id.startswith("queue-item:"):
                try:
                    item_index = int(row_id.split(":", 1)[1])
                except ValueError:
                    return
                self._set_center_index(item_index)
                self._refresh_current_attempt_preview()
                self._rebuild_all()
                return
            return
    def action_run_or_resume(self) -> None:
        if self.state.modal_state is not None:
            return
        if self.state.center_view == ScreenMode.HOME:
            if self.state.selection_count() > 0:
                self.dispatcher.dispatch(action("run.requested"))
            else:
                if select_queue_lifecycle(self.state) in {"paused", "ready", "running", "failed"}:
                    self.dispatcher.dispatch(action("navigation.open_queue"))
            return
        if self.state.center_view == ScreenMode.QUEUE:
            if self.state.queue.current_task is None or self.state.queue.worker_active or self._queue_action_locked():
                return
            self._arm_queue_action_cooldown()
            if self._queue_submit_available():
                self.dispatcher.dispatch(action("queue.submit.requested"))
                return
            self.dispatcher.dispatch(action("queue.start.requested"))
            return
        return

    def action_toggle_selection(self) -> None:
        self._normalize_navigation_state()
        if self.state.focus_region != "center":
            return
        row = self._current_center_row()
        if self.state.center_view == ScreenMode.HOME:
            if row.row_id and not row.disabled and not row.row_id.startswith("home-"):
                self.dispatcher.dispatch(action("selection.toggle_set", set_id=row.row_id))
            return
    def action_toggle_right_panel(self) -> None:
        self._normalize_navigation_state()
        if self._page_allows_right_focus():
            self.dispatcher.dispatch(action("focus.set", focus_region="right"))
            return
        self._rebuild_all()

    def action_clear_or_queue_control(self) -> None:
        if self.state.center_view == ScreenMode.HOME:
            self.dispatcher.dispatch(action("selection.clear"))
            return
        if self.state.center_view == ScreenMode.QUEUE:
            self.dispatcher.dispatch(action("queue.pause.requested"))
            return

    def action_context_refresh(self) -> None:
        if self.state.center_view == ScreenMode.HOME:
            self.dispatcher.dispatch(
                action(
                    "problem_sets.refresh.requested",
                    return_view=ScreenMode.HOME,
                )
            )
            return
        self.dispatcher.dispatch(
            action(
                "problem_sets.refresh.requested",
                return_view=self.state.center_view,
            )
        )

    def action_confirm_login(self) -> None:
        self.dispatcher.dispatch(action("auth.confirm_manual_login.requested"))

    def _handle_home_row(self, row_id: str) -> None:
        if row_id == "home-open-queue":
            self.dispatcher.dispatch(action("navigation.open_queue"))
            return
        if row_id and not row_id.startswith("home-"):
            self.dispatcher.dispatch(action("selection.toggle_set", set_id=row_id))
            return

    def _handle_right_row(self, row_id: str) -> None:
        if row_id == "right-pta-status":
            self.dispatcher.dispatch(action("navigation.open_pta_login"))
            return
        if row_id == "right-api-status":
            self.dispatcher.dispatch(action("navigation.open_api_config"))
            return
        if row_id == "right-pref-skip-accepted":
            self.dispatcher.dispatch(action("preferences.skip_accepted.toggle_requested"))
            return
        if row_id == "right-pref-auto-retry":
            self.dispatcher.dispatch(action("preferences.retry_profile.toggle_requested"))
            return

    def _queue_submit_available(self) -> bool:
        task = self.state.queue.current_task
        if task is not None:
            current_item = task.current_item()
            return bool(current_item is not None and current_item.last_attempt_id and current_item.status == "review_ready")

        snapshot = self.state.queue.snapshot
        current = read_value(snapshot, "current", default=None) if snapshot is not None else None
        status = str(read_value(current, "status", default="") or "")
        next_action = str(read_value(current, "next_action_label", default="") or "")
        return status == "review_ready" or next_action == "submit_current"

    def _api_ready(self) -> bool:
        snapshot = select_health_snapshot(self.state)
        if snapshot is not None:
            return str(read_value(read_value(snapshot, "api", default=None), "state", default="")) == "ready"
        return self.state.health.api_state in {"readable", "ready"}

    def _pta_ready(self) -> bool:
        snapshot = select_health_snapshot(self.state)
        if snapshot is not None:
            return str(read_value(read_value(snapshot, "pta", default=None), "state", default="")) == "ready"
        return self.state.health.pta_session_state in {"readable", "ready"}
